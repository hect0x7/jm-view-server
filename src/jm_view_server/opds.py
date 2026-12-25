"""OPDS 1.2 + OPDS-PSE XML catalog builders, archive helpers, and settings store."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
from urllib.parse import quote
import xml.etree.ElementTree as ET
import zipfile

from . import runtime
from .archives import (
    ArchiveEntryNotFoundError,
    ArchiveEntryTooLargeError,
    ArchiveError,
    ArchivePasswordRequiredError,
    ArchiveWrongPasswordError,
    archive_manager,
)
from .files import FileManager
from .metadata import (
    METADATA_CANDIDATES,
    _as_str,
    _get_yaml_safe_loader,
    _normalize_structured_metadata,
    _parse_comicinfo_xml,
    _parse_opf_xml,
    build_display_title,
)

ATOM_NS = 'http://www.w3.org/2005/Atom'
OPDS_NS = 'http://opds-spec.org/2010/catalog'
PSE_NS = 'http://vaemendis.net/opds-pse/ns'
DCTERMS_NS = 'http://purl.org/dc/terms/'
OPENSEARCH_NS = 'http://a9.com/-/spec/opensearch/1.1/'

OPDS_NAV_TYPE = 'application/atom+xml;profile=opds-catalog;kind=navigation'
OPDS_ACQ_TYPE = 'application/atom+xml;profile=opds-catalog;kind=acquisition'
OPDS_NAV_CONTENT_TYPE = f'{OPDS_NAV_TYPE};charset=utf-8'
OPDS_ACQ_CONTENT_TYPE = f'{OPDS_ACQ_TYPE};charset=utf-8'
OPENSEARCH_TYPE = 'application/opensearchdescription+xml'
OPENSEARCH_CONTENT_TYPE = f'{OPENSEARCH_TYPE};charset=utf-8'
CBZ_MIME_TYPE = 'application/vnd.comicbook+zip'

REL_IMAGE = 'http://opds-spec.org/image'
REL_THUMBNAIL = 'http://opds-spec.org/image/thumbnail'
REL_ACQUISITION = 'http://opds-spec.org/acquisition'
REL_PSE_STREAM = 'http://vaemendis.net/opds-pse/stream'

ARCHIVE_EXTENSIONS = frozenset({'.zip', '.cbz'})
IMAGE_MIME_BY_EXT: dict[str, str] = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.gif': 'image/gif',
    '.bmp': 'image/bmp',
    '.tiff': 'image/tiff',
    '.tif': 'image/tiff',
    '.webp': 'image/webp',
    '.avif': 'image/avif',
}
MAX_ARCHIVE_IMAGE_BYTES = 80 * 1024 * 1024
MAX_ARCHIVE_META_BYTES = 2 * 1024 * 1024

_XML_ILLEGAL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f]')
_SETTINGS_LOCKS: dict[str, threading.Lock] = {}
_SETTINGS_LOCKS_GUARD = threading.Lock()


ET.register_namespace('', ATOM_NS)
ET.register_namespace('opds', OPDS_NS)
ET.register_namespace('pse', PSE_NS)
ET.register_namespace('dcterms', DCTERMS_NS)


def _xml_safe(text: str | None) -> str:
    """移除 XML 1.0 不允许的控制字符，避免非法字符破坏客户端解析。"""
    if not text:
        return ''
    return _XML_ILLEGAL_RE.sub('', str(text))


def format_rfc3339(timestamp: float | None = None) -> str:
    """将 Unix 时间戳格式化为 Atom 要求的 UTC RFC 3339 时间字符串。"""
    if timestamp is None:
        dt = datetime.now(timezone.utc)
    else:
        try:
            dt = datetime.fromtimestamp(float(timestamp), tz=timezone.utc)
        except (OSError, OverflowError, ValueError, TypeError):
            dt = datetime.now(timezone.utc)
    return dt.replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def make_urn(kind: str, key: str) -> str:
    """为 Atom Feed / Entry 生成稳定且合法的 URN 标识。"""
    digest = hashlib.sha1(key.encode('utf-8', errors='replace')).hexdigest()
    return f'urn:jm-view-server:opds:{kind}:{digest}'


def is_opds_image_file(filename: str) -> bool:
    """判断文件名是否为 OPDS 可直接提供的漫画图片格式（含 AVIF）。"""
    if not filename:
        return False
    _, ext = os.path.splitext(filename)
    return ext.lower() in IMAGE_MIME_BY_EXT


def guess_image_mime(filename: str) -> str:
    """根据图片扩展名返回 MIME 类型，未知扩展名回退为 image/jpeg。"""
    _, ext = os.path.splitext(filename or '')
    return IMAGE_MIME_BY_EXT.get(ext.lower(), 'image/jpeg')


def is_archive_file(path: str) -> bool:
    """判断路径是否为支持直读的 .zip / .cbz 压缩包文件。"""
    if not path:
        return False
    _, ext = os.path.splitext(path)
    return ext.lower() in ARCHIVE_EXTENSIONS


def opds_settings_path() -> Path:
    """返回 OPDS 设置文件路径（位于 ``runtime.data_home()`` 内）。"""
    return runtime.data_home() / 'opds_settings.json'


def _settings_lock_for(path: Path) -> threading.Lock:
    """按规范化路径获取进程内互斥锁，防止并发覆盖写入。"""
    key = os.path.normcase(os.path.abspath(str(path)))
    with _SETTINGS_LOCKS_GUARD:
        return _SETTINGS_LOCKS.setdefault(key, threading.Lock())


def load_opds_settings() -> dict[str, bool]:
    """
    读取 OPDS 配置。

    文件不存在时返回默认配置（``enabled=True``、``expose_drives=False``）；
    已落盘配置若仅包含 ``enabled``，缺失键补默认值。
    """
    path = opds_settings_path()
    defaults = {'enabled': True, 'expose_drives': False}
    with _settings_lock_for(path):
        try:
            raw = path.read_text(encoding='utf-8')
        except (FileNotFoundError, OSError, UnicodeDecodeError):
            return defaults
    try:
        parsed = json.loads(raw)
    except ValueError:
        return defaults
    if not isinstance(parsed, dict):
        return defaults
    enabled = parsed.get('enabled')
    expose_drives = parsed.get('expose_drives')
    return {
        'enabled': enabled if type(enabled) is bool else True,
        'expose_drives': expose_drives if type(expose_drives) is bool else False,
    }


def save_opds_settings(
    *,
    enabled: bool | None = None,
    expose_drives: bool | None = None,
) -> dict[str, bool]:
    """
    以临时文件 + ``os.replace`` 原子持久化 OPDS 配置。

    仅接受严格的 ``bool`` 开关值，非布尔输入抛出 ``ValueError``。
    """
    if enabled is not None and type(enabled) is not bool:
        raise ValueError('enabled 必须为布尔值')
    if expose_drives is not None and type(expose_drives) is not bool:
        raise ValueError('expose_drives 必须为布尔值')

    path = opds_settings_path()
    lock = _settings_lock_for(path)
    with lock:
        current = {'enabled': True, 'expose_drives': False}
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                raise ValueError(f'现有 OPDS 配置文件损坏，已保留原文件：{exc}') from exc
            if not isinstance(existing, dict):
                raise ValueError('现有 OPDS 配置文件格式错误，已保留原文件')
            if type(existing.get('enabled')) is bool:
                current['enabled'] = existing['enabled']
            if type(existing.get('expose_drives')) is bool:
                current['expose_drives'] = existing['expose_drives']

        if enabled is not None:
            current['enabled'] = enabled
        if expose_drives is not None:
            current['expose_drives'] = expose_drives

        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode='w',
                encoding='utf-8',
                dir=path.parent,
                prefix='.opds_settings_',
                suffix='.tmp',
                delete=False,
            ) as handle:
                tmp_name = handle.name
                json.dump(current, handle, ensure_ascii=False, indent=2)
                handle.write('\n')
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
        finally:
            if tmp_name and os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
    return current


def _decode_zip_member_name(info: zipfile.ZipInfo) -> str:
    """兼容未置 UTF-8 标志位的旧版压缩包文件名（UTF-8 -> GBK -> CP932 回退）。"""
    name = info.filename
    if info.flag_bits & 0x800:
        return name
    try:
        raw = name.encode('cp437')
    except UnicodeEncodeError:
        return name
    for enc in ('utf-8', 'gbk', 'cp932'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return name


def _normalize_zip_relpath(raw_name: str) -> str | None:
    """规范化压缩包内部相对路径，过滤绝对路径、Zip Slip 与隐藏/系统项。"""
    cleaned = raw_name.replace('\\', '/').strip()
    if not cleaned or cleaned.endswith('/') or cleaned.startswith('/'):
        return None
    parts = [p for p in cleaned.split('/') if p and p != '.']
    if not parts:
        return None
    if any(p == '..' or p.startswith('.') or p == '__MACOSX' for p in parts):
        return None
    return '/'.join(parts)


def _archive_member_sort_key(relpath: str):
    """按目录层级自然排序 + 文件名漫画页序排序。"""
    parts = relpath.split('/')
    folder_keys = tuple(tuple(FileManager.natural_sort_key(seg)) for seg in parts[:-1])
    return (folder_keys, FileManager.image_sort_key(parts[-1]))


def _read_zip_member_bounded(zf: zipfile.ZipFile, info: zipfile.ZipInfo, max_bytes: int) -> bytes:
    """有界读取单个压缩包成员字节流，防止 Zip Bomb 耗尽内存。"""
    if info.file_size > max_bytes:
        raise ValueError('压缩包内单文件体积超出安全上限')
    with zf.open(info, 'r') as stream:
        data = stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError('压缩包内单文件解压体积超出安全上限')
    return data


def _parse_metadata_bytes(raw_bytes: bytes, fmt: str, filename: str) -> dict | None:
    """从内存字节流解析嵌入压缩包的漫画元数据。"""
    try:
        if fmt == 'yaml':
            import yaml
            loaded = yaml.load(raw_bytes.decode('utf-8-sig'), Loader=_get_yaml_safe_loader())
            if not isinstance(loaded, dict) or not loaded:
                return None
            return _normalize_structured_metadata(loaded, fmt='yaml', filename=filename)
        if fmt == 'json':
            loaded = json.loads(raw_bytes.decode('utf-8-sig'))
            if not isinstance(loaded, dict) or not loaded:
                return None
            return _normalize_structured_metadata(loaded, fmt='json', filename=filename)
        if fmt == 'comicinfo':
            return _parse_comicinfo_xml(raw_bytes, filename=filename)
        if fmt == 'opf':
            return _parse_opf_xml(raw_bytes, filename=filename)
    except Exception:
        return None
    return None


@dataclass
class ArchiveInspectResult:
    """只读检查 .zip / .cbz 压缩包后的精简摘要。"""

    members: list[str] = field(default_factory=list)
    first_mime: str = 'image/jpeg'
    locked: bool = False
    corrupt: bool = False
    metadata: dict | None = None
    encrypted: bool = False


def inspect_archive(archive_path: str, *, include_metadata: bool = True) -> ArchiveInspectResult:
    """
    安全只读检查 `.zip` / `.cbz` 压缩包，复用 ``archive_manager`` 索引缓存与解锁态。

    返回有序图片内部路径、加密/锁定状态与内嵌元数据；任何损坏或 IO 异常都不会向外抛出。
    """
    try:
        index = archive_manager.get_index(archive_path)
        locked = archive_manager.is_locked(archive_path)
    except ArchiveError:
        return ArchiveInspectResult(corrupt=True)

    if locked:
        return ArchiveInspectResult(locked=True, encrypted=index.is_encrypted)

    images: list[str] = []
    meta_entries: dict[str, tuple[int, str]] = {}

    for entry in index.entries_by_path.values():
        relpath = entry.inner_path
        basename = entry.name
        if is_opds_image_file(basename):
            images.append(relpath)
        elif include_metadata:
            depth = relpath.count('/')
            if depth <= 1:
                lower_name = basename.lower()
                prev = meta_entries.get(lower_name)
                if prev is None or depth < prev[0] or (depth == prev[0] and relpath < prev[1]):
                    meta_entries[lower_name] = (depth, relpath)

    images.sort(key=_archive_member_sort_key)
    first_mime = guess_image_mime(images[0]) if images else 'image/jpeg'

    metadata: dict | None = None
    if include_metadata and meta_entries:
        for candidate_name, fmt in METADATA_CANDIDATES:
            hit = meta_entries.get(candidate_name.lower())
            if hit is None:
                continue
            _, meta_inner = hit
            try:
                raw_meta = archive_manager.read_entry_bytes(
                    archive_path,
                    meta_inner,
                    max_bytes=MAX_ARCHIVE_META_BYTES,
                )
            except (ArchivePasswordRequiredError, ArchiveWrongPasswordError):
                return ArchiveInspectResult(locked=True, encrypted=True)
            except (ArchiveError, OSError, ValueError):
                continue
            metadata = _parse_metadata_bytes(raw_meta, fmt, candidate_name)
            if metadata:
                break

    return ArchiveInspectResult(
        members=images,
        first_mime=first_mime,
        locked=False,
        corrupt=False,
        metadata=metadata,
        encrypted=index.is_encrypted,
    )


def read_archive_member(
    archive_path: str,
    inner_path: str,
    *,
    max_bytes: int = MAX_ARCHIVE_IMAGE_BYTES,
) -> tuple[bytes, str, str] | None:
    """复用 ``archive_manager`` 按需解密并有界读取压缩包内单个成员。"""
    try:
        data = archive_manager.read_entry_bytes(archive_path, inner_path, max_bytes=max_bytes)
    except (ArchivePasswordRequiredError, ArchiveWrongPasswordError) as exc:
        raise PermissionError('加密压缩包尚未解锁，请先在网页端解锁') from exc
    except ArchiveEntryNotFoundError:
        return None
    except ArchiveEntryTooLargeError as exc:
        raise ValueError(str(exc)) from exc
    except ArchiveError as exc:
        raise ValueError(str(exc)) from exc
    return data, guess_image_mime(inner_path), os.path.basename(inner_path)


def collect_archive_cbz_entries(
    archive_path: str,
    inspected: ArchiveInspectResult,
) -> tuple[list[str], list[str], int]:
    """收集重打无密码 CBZ 所需的有序图片路径、元数据路径与估算总字节数。"""
    index = archive_manager.get_index(archive_path)
    image_members = list(inspected.members)
    candidate_names = {name.lower() for name, _ in METADATA_CANDIDATES}
    meta_by_name: dict[str, tuple[int, str]] = {}
    for entry in index.entries_by_path.values():
        depth = entry.inner_path.count('/')
        if depth > 1:
            continue
        lower_name = entry.name.lower()
        if lower_name not in candidate_names:
            continue
        prev = meta_by_name.get(lower_name)
        if prev is None or depth < prev[0] or (depth == prev[0] and entry.inner_path < prev[1]):
            meta_by_name[lower_name] = (depth, entry.inner_path)

    meta_members: list[str] = []
    for candidate_name, _ in METADATA_CANDIDATES:
        hit = meta_by_name.get(candidate_name.lower())
        if hit is not None:
            meta_members.append(hit[1])

    total_bytes = 0
    for inner in image_members + meta_members:
        entry = index.entries_by_path.get(inner)
        if entry is not None:
            total_bytes += max(0, int(entry.size))
    return image_members, meta_members, total_bytes


def read_archive_image(archive_path: str, page_index: int) -> tuple[bytes, str, str] | None:
    """
    复用 ``archive_manager`` 读取指定页码（0-based）图片并支持已解锁加密包。

    返回 ``(image_bytes, mime_type, member_name)``；越界返回 ``None``；
    未解锁的加密压缩包抛出 ``PermissionError``。
    """
    inspected = inspect_archive(archive_path, include_metadata=False)
    if inspected.locked:
        raise PermissionError('加密压缩包尚未解锁，请先在网页端解锁')
    if inspected.corrupt or not inspected.members:
        return None
    if page_index < 0 or page_index >= len(inspected.members):
        return None
    return read_archive_member(archive_path, inspected.members[page_index])


@dataclass
class OpdsNavEntry:
    """OPDS 导航条目（指向子目录或分类入口）。"""

    entry_id: str
    title: str
    href: str
    updated: str
    summary: str = ''
    feed_type: str = OPDS_NAV_TYPE
    cover_href: str = ''
    cover_mime: str = 'image/jpeg'


@dataclass
class OpdsBookEntry:
    """OPDS 漫画条目（含整本 CBZ 下载与 OPDS-PSE 逐页流式链接）。"""

    entry_id: str
    title: str
    updated: str
    path: str
    page_count: int = 0
    first_page_mime: str = 'image/jpeg'
    authors: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    summary: str = ''
    issued: str = ''
    cover_href: str = ''
    cover_mime: str = 'image/jpeg'
    locked: bool = False


def build_book_summary(
    meta: dict | None,
    *,
    page_count: int = 0,
    locked: bool = False,
) -> str:
    """拼装漫画条目的可读摘要（简介 + 页数或加密提示）。"""
    if locked:
        return '加密压缩包，请先在网页端输入密码解锁后阅读。'
    parts: list[str] = []
    if meta:
        desc = _as_str(meta.get('description'))
        if desc:
            parts.append(desc)
    if page_count > 0:
        parts.append(f'共 {page_count} 页')
    return '\n'.join(parts)


def make_book_entry_from_metadata(
    *,
    path: str,
    fallback_name: str,
    mtime: float | None,
    meta: dict | None,
    page_count: int,
    first_page_mime: str = 'image/jpeg',
    cover_href: str = '',
    cover_mime: str = 'image/jpeg',
    locked: bool = False,
) -> OpdsBookEntry:
    """结合元数据与本地文件信息构建 ``OpdsBookEntry``。"""
    title = build_display_title(meta, dirname=fallback_name) if meta else fallback_name
    authors = list(meta.get('authors') or []) if meta else []
    tags = list(meta.get('tags') or []) if meta else []
    issued = _as_str(meta.get('pub_date')) if meta else ''
    return OpdsBookEntry(
        entry_id=make_urn('book', os.path.normcase(os.path.abspath(path))),
        title=title or fallback_name,
        updated=format_rfc3339(mtime),
        path=path,
        page_count=0 if locked else max(0, int(page_count)),
        first_page_mime=first_page_mime or 'image/jpeg',
        authors=authors,
        tags=tags,
        summary=build_book_summary(meta, page_count=page_count, locked=locked),
        issued=issued,
        cover_href='' if locked else cover_href,
        cover_mime=cover_mime or 'image/jpeg',
        locked=locked,
    )


def _sub(parent: ET.Element, ns: str, tag: str, text: str | None = None, **attrib: str) -> ET.Element:
    elem = ET.SubElement(parent, f'{{{ns}}}{tag}', {k: _xml_safe(v) for k, v in attrib.items() if v != ''})
    if text is not None:
        elem.text = _xml_safe(text)
    return elem


def build_opds_feed_xml(
    *,
    feed_id: str,
    title: str,
    self_href: str,
    kind: str,
    entries: list[OpdsNavEntry | OpdsBookEntry],
    updated: str | None = None,
    up_href: str = '',
) -> str:
    """
    渲染标准 OPDS 1.2 + OPDS-PSE Atom XML 文档。

    ``kind`` 为 ``'navigation'`` 或 ``'acquisition'``。
    """
    feed_type = OPDS_ACQ_TYPE if kind == 'acquisition' else OPDS_NAV_TYPE
    feed = ET.Element(f'{{{ATOM_NS}}}feed')

    _sub(feed, ATOM_NS, 'id', feed_id)
    _sub(feed, ATOM_NS, 'title', title)
    _sub(feed, ATOM_NS, 'updated', updated or format_rfc3339())

    author_el = _sub(feed, ATOM_NS, 'author')
    _sub(author_el, ATOM_NS, 'name', 'jm-view-server')

    _sub(feed, ATOM_NS, 'link', rel='self', href=self_href, type=feed_type)
    _sub(feed, ATOM_NS, 'link', rel='start', href='/opds', type=OPDS_NAV_TYPE)
    _sub(feed, ATOM_NS, 'link', rel='search', href='/opds/opensearch.xml', type=OPENSEARCH_TYPE, title='搜索书库')
    if up_href:
        _sub(feed, ATOM_NS, 'link', rel='up', href=up_href, type=OPDS_NAV_TYPE)

    for item in entries:
        entry_el = _sub(feed, ATOM_NS, 'entry')
        _sub(entry_el, ATOM_NS, 'id', item.entry_id)
        _sub(entry_el, ATOM_NS, 'title', item.title)
        _sub(entry_el, ATOM_NS, 'updated', item.updated)

        if isinstance(item, OpdsNavEntry):
            if item.summary:
                _sub(entry_el, ATOM_NS, 'content', item.summary, type='text')
            if item.cover_href:
                _sub(entry_el, ATOM_NS, 'link', rel=REL_IMAGE, href=item.cover_href, type=item.cover_mime)
                _sub(entry_el, ATOM_NS, 'link', rel=REL_THUMBNAIL, href=item.cover_href, type=item.cover_mime)
            _sub(entry_el, ATOM_NS, 'link', rel='subsection', href=item.href, type=item.feed_type)
            continue

        # OpdsBookEntry
        for author in item.authors:
            a_el = _sub(entry_el, ATOM_NS, 'author')
            _sub(a_el, ATOM_NS, 'name', author)
        for tag in item.tags:
            _sub(entry_el, ATOM_NS, 'category', term=tag, label=tag)
        if item.issued:
            _sub(entry_el, DCTERMS_NS, 'issued', item.issued)
        if item.summary:
            _sub(entry_el, ATOM_NS, 'summary', item.summary, type='text')

        if item.cover_href:
            _sub(entry_el, ATOM_NS, 'link', rel=REL_IMAGE, href=item.cover_href, type=item.cover_mime)
            _sub(entry_el, ATOM_NS, 'link', rel=REL_THUMBNAIL, href=item.cover_href, type=item.cover_mime)

        if not item.locked and item.page_count > 0:
            quoted_path = quote(item.path, safe='')
            _sub(
                entry_el,
                ATOM_NS,
                'link',
                rel=REL_ACQUISITION,
                href=f'/opds/download?path={quoted_path}',
                type=CBZ_MIME_TYPE,
            )
            pse_link = ET.SubElement(
                entry_el,
                f'{{{ATOM_NS}}}link',
                {
                    'rel': REL_PSE_STREAM,
                    'href': f'/opds/page?path={quoted_path}&page={{pageNumber}}',
                    'type': _xml_safe(item.first_page_mime),
                    f'{{{PSE_NS}}}count': str(item.page_count),
                },
            )
            _ = pse_link

    xml_body = ET.tostring(feed, encoding='utf-8', xml_declaration=True)
    return xml_body.decode('utf-8')


def build_opensearch_xml() -> str:
    """渲染标准 OpenSearch 描述文档，供 OPDS 客户端发现搜索入口。"""
    root = ET.Element('OpenSearchDescription', {'xmlns': OPENSEARCH_NS})
    ET.SubElement(root, 'ShortName').text = 'jm-view-server'
    ET.SubElement(root, 'Description').text = '搜索 jm-view-server 漫画书库'
    ET.SubElement(root, 'InputEncoding').text = 'UTF-8'
    ET.SubElement(root, 'OutputEncoding').text = 'UTF-8'
    ET.SubElement(
        root,
        'Url',
        {
            'type': OPDS_ACQ_TYPE,
            'template': '/opds/search?q={searchTerms}',
        },
    )
    return ET.tostring(root, encoding='utf-8', xml_declaration=True).decode('utf-8')
