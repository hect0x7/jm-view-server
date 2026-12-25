"""Read-only OPDS 1.2 + OPDS-PSE catalog routes and settings API."""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import os
import tempfile
from urllib.parse import quote
import zipfile

from flask import Response, abort, jsonify, request, send_file, session

from .. import common
from ..archives import ArchiveError
from ..files import FileManager
from ..metadata import build_display_title
from ..opds import (
    CBZ_MIME_TYPE,
    MAX_ARCHIVE_META_BYTES,
    OPDS_ACQ_CONTENT_TYPE,
    OPDS_NAV_CONTENT_TYPE,
    OPDS_NAV_TYPE,
    OPENSEARCH_CONTENT_TYPE,
    OpdsBookEntry,
    OpdsNavEntry,
    build_opds_feed_xml,
    build_opensearch_xml,
    collect_archive_cbz_entries,
    format_rfc3339,
    guess_image_mime,
    inspect_archive,
    is_archive_file,
    is_opds_image_file,
    load_opds_settings,
    make_book_entry_from_metadata,
    make_urn,
    read_archive_image,
    read_archive_member,
    save_opds_settings,
)
from ..security import is_loopback_request, require_loopback
from .files import is_protected_data_path
from .qr import lan_url


_OPDS_AUTH_HEADER = 'Basic realm="jm-view-server OPDS"'
_OPDS_DISABLED_MSG = 'OPDS 订阅源已关闭'
_OPDS_LOCKED_MSG = '加密压缩包尚未解锁，请先在网页端解锁'
_OPDS_CBZ_MEMORY_THRESHOLD = 100 * 1024 * 1024  # 100MB


def _content_disposition_attachment(filename: str) -> str:
    """构造同时兼容 ASCII 回退与 RFC 5987 UTF-8 文件名的下载头。"""
    safe_name = os.path.basename(filename or 'comic.cbz').replace('\r', '').replace('\n', '')
    ascii_stem = ''.join(ch if 32 <= ord(ch) < 127 and ch not in '"\\;' else '_' for ch in safe_name).strip(' .')
    if not ascii_stem:
        ascii_stem = 'comic.cbz'
    encoded = quote(safe_name, safe='')
    return f'attachment; filename="{ascii_stem}"; filename*=UTF-8\'\'{encoded}'


def _parse_basic_auth_password(auth_header: str) -> str | None:
    """从 Authorization: Basic 请求头提取密码（用户名任意，支持冒号与 UTF-8）。"""
    if not auth_header:
        return None
    parts = auth_header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != 'basic':
        return None
    token = parts[1].strip()
    if not token:
        return None
    try:
        raw = base64.b64decode(token, validate=True)
    except (ValueError, TypeError):
        return None
    try:
        decoded = raw.decode('utf-8')
    except UnicodeDecodeError:
        decoded = raw.decode('latin-1')
    if ':' not in decoded:
        return None
    _, password = decoded.split(':', 1)
    return password


def _resolve_page_index(raw_page: str | None, total: int, zero_based_param: str | None) -> int | None:
    """
    解析 OPDS-PSE 页码参数，默认按规范 0-based (0..N-1)，同时安全兼容 1-based 客户端。

    - ``zero_based=true/1``：严格 0-based (``0 <= page < total``)
    - ``zero_based=false/0``：严格 1-based (``1 <= page <= total``)
    - 未指定 ``zero_based``：默认 0-based (``0 <= page < total``)，
      并安全兼容 ``page == total``（1-based 末页边界映射到 ``total - 1``）。
    """
    if total <= 0 or raw_page is None:
        return None
    try:
        page = int(raw_page)
    except (TypeError, ValueError):
        return None

    flag = (zero_based_param or '').strip().lower()
    if flag in ('false', '0', 'no'):
        if 1 <= page <= total:
            return page - 1
        return None
    if flag in ('true', '1', 'yes'):
        if 0 <= page < total:
            return page
        return None

    if 0 <= page < total:
        return page
    if page == total:
        return total - 1
    return None


def _pillow_supports_webp() -> bool:
    try:
        from PIL import features
        return bool(features.check('webp'))
    except Exception:
        return False


def _pillow_supports_avif() -> bool:
    try:
        from PIL import features
        return bool(features.check('avif'))
    except Exception:
        return False


def _predict_opds_thumb_mime(source_mime: str, *, is_archive: bool) -> str:
    """对齐 Feed 中声明的封面 MIME 与 ``opds_thumb`` 实际输出的响应格式。"""
    from .. import thumbnail as _thumb_mod

    if not _thumb_mod.HAS_PILLOW:
        return source_mime or 'image/jpeg'
    if source_mime == 'image/avif' and not _pillow_supports_avif():
        return source_mime
    if is_archive:
        return 'image/jpeg'
    return 'image/webp' if _pillow_supports_webp() else 'image/jpeg'


def _make_archive_thumbnail(image_bytes: bytes, mime_type: str, width: int, height: int) -> tuple[bytes, str]:
    """尝试用 Pillow 缩放压缩包封面；未安装 Pillow 或失败时回退原图。"""
    try:
        from PIL import Image
        with Image.open(io.BytesIO(image_bytes)) as img:
            if img.mode in ('RGBA', 'LA', 'P'):
                img = img.convert('RGB')
            elif img.mode != 'RGB':
                img = img.convert('RGB')
            img.thumbnail((max(32, width), max(32, height)))
            out = io.BytesIO()
            img.save(out, format='JPEG', quality=82)
            return out.getvalue(), 'image/jpeg'
    except Exception:
        return image_bytes, mime_type


class OpdsRoutesMixin:
    """
    OPDS 1.2 + OPDS-PSE 只读订阅源与设置接口 Mixin。

    可混入 ``JmServer`` 或通过 ``register_opds_routes(app, server)`` 直接挂载。
    """

    OPDS_CBZ_MEMORY_THRESHOLD = _OPDS_CBZ_MEMORY_THRESHOLD

    def _opds_check_ip_whitelist(self) -> None:
        """复用服务 IP 白名单校验，未命中返回 404。"""
        if self.ip_whitelist is not None and request.remote_addr not in self.ip_whitelist:
            abort(404)

    def _opds_authorize(self) -> Response | None:
        """
        执行 OPDS 路由准入检查：IP 白名单 -> 开关状态 -> Session 或 HTTP Basic Auth。

        通过返回 ``None``，否则直接返回对应错误响应。
        """
        self._opds_check_ip_whitelist()

        settings = load_opds_settings()
        if not settings['enabled']:
            return Response(_OPDS_DISABLED_MSG, status=404, mimetype='text/plain; charset=utf-8')

        if not self.password:
            return None

        expected_bytes = self.password.encode('utf-8')
        session_pwd = session.get('password')
        if isinstance(session_pwd, str) and hmac.compare_digest(session_pwd.encode('utf-8'), expected_bytes):
            return None

        basic_pwd = _parse_basic_auth_password(request.headers.get('Authorization', ''))
        if basic_pwd is not None and hmac.compare_digest(basic_pwd.encode('utf-8'), expected_bytes):
            return None

        return Response(
            'Unauthorized',
            status=401,
            mimetype='text/plain; charset=utf-8',
            headers={'WWW-Authenticate': _OPDS_AUTH_HEADER},
        )

    @staticmethod
    def _opds_resolve_safe_path(raw_path: str | None) -> str:
        """校验路径不指向应用内部数据目录并返回规范绝对路径。"""
        if not raw_path or not isinstance(raw_path, str) or '\x00' in raw_path:
            raise ValueError('Invalid path')
        if is_protected_data_path(raw_path):
            raise PermissionError('Protected data directory')
        resolved = os.path.realpath(os.path.abspath(raw_path))
        if is_protected_data_path(resolved):
            raise PermissionError('Protected data directory')
        if not os.path.exists(resolved):
            raise FileNotFoundError(resolved)
        return resolved

    @staticmethod
    def _opds_dir_images(dir_path: str) -> list[str]:
        """按漫画页序返回目录下的全部图片绝对路径（含 AVIF，排除受保护路径）。"""
        files = [
            f for f in FileManager.files_of_dir_safe(dir_path)
            if os.path.isfile(f)
            and is_opds_image_file(common.of_file_name(f))
            and not common.of_file_name(f).startswith('.')
            and not is_protected_data_path(f)
        ]
        files.sort(key=lambda f: FileManager.image_sort_key(common.of_file_name(f)))
        return files

    def _opds_list_child_targets(self, dir_path: str) -> list[str]:
        """枚举目录下可见的子目录与 .zip/.cbz 压缩包（自然升序，过滤隐藏项与数据目录）。"""
        items: list[tuple[str, str]] = []
        for entry in FileManager.files_of_dir_safe(dir_path):
            name = common.of_file_name(entry)
            if not name or name.startswith('.'):
                continue
            if is_protected_data_path(entry):
                continue
            try:
                resolved = os.path.realpath(os.path.abspath(entry))
            except OSError:
                continue
            if is_protected_data_path(resolved) or not os.path.exists(resolved):
                continue
            if os.path.isdir(resolved) or (os.path.isfile(resolved) and is_archive_file(resolved)):
                items.append((name, entry))
        items.sort(key=lambda pair: (FileManager.natural_sort_key(pair[0]), pair[0].lower()))
        return [entry for _, entry in items]

    def _opds_find_dir_cover(self, dir_path: str) -> tuple[str, str]:
        """为导航目录寻找首个可读封面链接（自身首图 -> 首个可读子目录/压缩包）。"""
        direct = self._opds_dir_images(dir_path)
        if direct:
            quoted = quote(direct[0], safe='')
            return (
                f'/opds/thumb?path={quoted}',
                _predict_opds_thumb_mime(guess_image_mime(direct[0]), is_archive=False),
            )
        for child in self._opds_list_child_targets(dir_path):
            if os.path.isdir(child):
                child_imgs = self._opds_dir_images(child)
                if child_imgs:
                    quoted = quote(child_imgs[0], safe='')
                    return (
                        f'/opds/thumb?path={quoted}',
                        _predict_opds_thumb_mime(guess_image_mime(child_imgs[0]), is_archive=False),
                    )
            elif is_archive_file(child):
                info = inspect_archive(child, include_metadata=False)
                if not info.locked and not info.corrupt and info.members:
                    quoted = quote(child, safe='')
                    return (
                        f'/opds/thumb?path={quoted}',
                        _predict_opds_thumb_mime(info.first_mime, is_archive=True),
                    )
        return '', 'image/jpeg'

    def _opds_build_dir_book_entry(self, dir_path: str, images: list[str]) -> OpdsBookEntry:
        """将可直接阅读的散图目录构造为 OPDS Acquisition 条目。"""
        name = common.of_file_name(dir_path) or dir_path
        try:
            mtime = os.path.getmtime(dir_path)
        except OSError:
            mtime = None
        meta = self.file_manager.metadata_store.read_dir_metadata(dir_path)
        first_img = images[0]
        cover_href = f'/opds/thumb?path={quote(first_img, safe="")}'
        first_mime = guess_image_mime(first_img)
        return make_book_entry_from_metadata(
            path=dir_path,
            fallback_name=name,
            mtime=mtime,
            meta=meta,
            page_count=len(images),
            first_page_mime=first_mime,
            cover_href=cover_href,
            cover_mime=_predict_opds_thumb_mime(first_mime, is_archive=False),
        )

    def _opds_build_archive_entry(self, archive_path: str) -> OpdsBookEntry | None:
        """将 .zip/.cbz 压缩包构造为 OPDS 条目；加密包输出解锁提示，损坏或无图包跳过。"""
        inspected = inspect_archive(archive_path, include_metadata=True)
        if inspected.corrupt:
            return None
        filename = common.of_file_name(archive_path)
        stem = os.path.splitext(filename)[0] or filename
        try:
            mtime = os.path.getmtime(archive_path)
        except OSError:
            mtime = None

        if inspected.locked:
            return make_book_entry_from_metadata(
                path=archive_path,
                fallback_name=stem,
                mtime=mtime,
                meta=None,
                page_count=0,
                locked=True,
            )

        if not inspected.members:
            return None

        cover_href = f'/opds/thumb?path={quote(archive_path, safe="")}'
        return make_book_entry_from_metadata(
            path=archive_path,
            fallback_name=stem,
            mtime=mtime,
            meta=inspected.metadata,
            page_count=len(inspected.members),
            first_page_mime=inspected.first_mime,
            cover_href=cover_href,
            cover_mime=_predict_opds_thumb_mime(inspected.first_mime, is_archive=True),
        )

    def _opds_build_entry_for_item(self, item_path: str) -> OpdsNavEntry | OpdsBookEntry | None:
        """自动判断条目应输出为导航 subsection 还是可阅读漫画 acquisition。"""
        if is_protected_data_path(item_path):
            return None
        try:
            resolved = os.path.realpath(os.path.abspath(item_path))
        except OSError:
            return None
        if is_protected_data_path(resolved) or not os.path.exists(resolved):
            return None

        if os.path.isfile(resolved):
            if is_archive_file(resolved):
                return self._opds_build_archive_entry(item_path)
            return None

        # 目录条目：直接含图片且无子目录/子压缩包 -> acquisition；否则 -> subsection
        direct_images = self._opds_dir_images(item_path)
        child_targets = self._opds_list_child_targets(item_path)
        if direct_images and not child_targets:
            return self._opds_build_dir_book_entry(item_path, direct_images)

        name = common.of_file_name(item_path) or item_path
        meta = self.file_manager.metadata_store.read_dir_metadata(item_path)
        title = build_display_title(meta, dirname=name) if meta else name
        try:
            mtime = os.path.getmtime(item_path)
        except OSError:
            mtime = None
        cover_href, cover_mime = self._opds_find_dir_cover(item_path)
        summary_parts: list[str] = []
        if meta and meta.get('description'):
            summary_parts.append(str(meta['description']))
        if child_targets:
            summary_parts.append(f'共 {len(child_targets)} 个子项')
        elif direct_images:
            summary_parts.append(f'共 {len(direct_images)} 页')
        return OpdsNavEntry(
            entry_id=make_urn('dir', os.path.normcase(os.path.abspath(item_path))),
            title=title or name,
            href=f'/opds/browse?path={quote(item_path, safe="")}',
            updated=format_rfc3339(mtime),
            summary='\n'.join(summary_parts),
            feed_type=OPDS_NAV_TYPE,
            cover_href=cover_href,
            cover_mime=cover_mime,
        )

    def _opds_bookmarked_paths(self) -> list[str]:
        """提取服务端同步记录中仍然存在且合法的已收藏目录/压缩包路径。"""
        try:
            state = self.sync_manager.get_state()
        except Exception:
            return []
        entries = state.get('entries') if isinstance(state, dict) else None
        if not isinstance(entries, dict):
            return []

        records: list[tuple[str, str]] = []
        for key, item in entries.items():
            if not isinstance(key, str) or not key.startswith('bookmark:'):
                continue
            value = item.get('value') if isinstance(item, dict) else None
            if not isinstance(value, dict):
                continue
            path = value.get('path')
            stamp = str(value.get('timestamp') or '')
            if not isinstance(path, str) or not path or is_protected_data_path(path):
                continue
            try:
                resolved = os.path.realpath(os.path.abspath(path))
            except OSError:
                continue
            if is_protected_data_path(resolved) or not os.path.exists(resolved):
                continue
            if os.path.isdir(resolved) or (os.path.isfile(resolved) and is_archive_file(resolved)):
                records.append((stamp, path))

        records.sort(key=lambda pair: pair[0], reverse=True)
        unique: list[str] = []
        seen: set[str] = set()
        for _, path in records:
            norm = os.path.normcase(os.path.realpath(os.path.abspath(path)))
            if norm not in seen:
                seen.add(norm)
                unique.append(path)
        return unique

    @staticmethod
    def _opds_xml_response(xml_text: str, *, kind: str) -> Response:
        content_type = OPDS_ACQ_CONTENT_TYPE if kind == 'acquisition' else OPDS_NAV_CONTENT_TYPE
        resp = Response(xml_text, status=200, content_type=content_type)
        resp.headers['Cache-Control'] = 'no-cache'
        return resp

    def opds_root(self):
        """GET /opds：根导航 Feed（默认书库、已收藏目录、可选本地磁盘与 OpenSearch）。"""
        denied = self._opds_authorize()
        if denied is not None:
            return denied

        default_path = os.path.abspath(self.file_manager.default_path)
        if is_protected_data_path(default_path):
            abort(403)

        settings = load_opds_settings()
        now = format_rfc3339()
        root_name = common.of_file_name(default_path) or default_path
        entries: list[OpdsNavEntry | OpdsBookEntry] = [
            OpdsNavEntry(
                entry_id='urn:jm-view-server:opds:section:library',
                title='默认书库目录',
                href=f'/opds/browse?path={quote(default_path, safe="")}',
                updated=now,
                summary=f'浏览共享目录：{root_name}',
                feed_type=OPDS_NAV_TYPE,
            ),
        ]

        bookmarks = self._opds_bookmarked_paths()
        if bookmarks:
            entries.append(
                OpdsNavEntry(
                    entry_id='urn:jm-view-server:opds:section:bookmarks',
                    title='已收藏目录',
                    href='/opds/bookmarks',
                    updated=now,
                    summary=f'共 {len(bookmarks)} 个已收藏目录',
                    feed_type=OPDS_NAV_TYPE,
                )
            )

        if settings['expose_drives']:
            drives = [d for d in self.file_manager.DRIVERS_LIST if not is_protected_data_path(d)]
            if drives:
                entries.append(
                    OpdsNavEntry(
                        entry_id='urn:jm-view-server:opds:section:drives',
                        title='本地磁盘',
                        href='/opds/drives',
                        updated=now,
                        summary=f'共 {len(drives)} 个可用磁盘根路径',
                        feed_type=OPDS_NAV_TYPE,
                    )
                )

        xml_text = build_opds_feed_xml(
            feed_id='urn:jm-view-server:opds:root',
            title='jm-view-server',
            self_href='/opds',
            kind='navigation',
            entries=entries,
            updated=now,
        )
        return self._opds_xml_response(xml_text, kind='navigation')

    def opds_bookmarks(self):
        """GET /opds/bookmarks：列出已收藏目录与压缩包。"""
        denied = self._opds_authorize()
        if denied is not None:
            return denied

        entries: list[OpdsNavEntry | OpdsBookEntry] = []
        for path in self._opds_bookmarked_paths():
            entry = self._opds_build_entry_for_item(path)
            if entry is not None:
                entries.append(entry)

        kind = 'acquisition' if any(isinstance(e, OpdsBookEntry) for e in entries) else 'navigation'
        xml_text = build_opds_feed_xml(
            feed_id='urn:jm-view-server:opds:bookmarks',
            title='已收藏目录',
            self_href='/opds/bookmarks',
            kind=kind,
            entries=entries,
            up_href='/opds',
        )
        return self._opds_xml_response(xml_text, kind=kind)

    def opds_drives(self):
        """GET /opds/drives：仅在开启 expose_drives 时列出本地磁盘入口。"""
        denied = self._opds_authorize()
        if denied is not None:
            return denied

        if not load_opds_settings()['expose_drives']:
            return Response('本地磁盘入口未开启', status=404, mimetype='text/plain; charset=utf-8')

        now = format_rfc3339()
        entries: list[OpdsNavEntry | OpdsBookEntry] = []
        for drive in self.file_manager.DRIVERS_LIST:
            if is_protected_data_path(drive):
                continue
            entries.append(
                OpdsNavEntry(
                    entry_id=make_urn('drive', os.path.normcase(drive)),
                    title=drive,
                    href=f'/opds/browse?path={quote(drive, safe="")}',
                    updated=now,
                    summary=f'浏览磁盘 {drive}',
                    feed_type=OPDS_NAV_TYPE,
                )
            )
        xml_text = build_opds_feed_xml(
            feed_id='urn:jm-view-server:opds:drives',
            title='本地磁盘',
            self_href='/opds/drives',
            kind='navigation',
            entries=entries,
            updated=now,
            up_href='/opds',
        )
        return self._opds_xml_response(xml_text, kind='navigation')

    def opds_browse(self):
        """GET /opds/browse?path=...：浏览指定目录下的子目录、漫画与压缩包。"""
        denied = self._opds_authorize()
        if denied is not None:
            return denied

        raw_path = request.args.get('path') or self.file_manager.default_path
        try:
            target = self._opds_resolve_safe_path(raw_path)
        except PermissionError:
            abort(403)
        except ValueError:
            abort(400)
        except FileNotFoundError:
            abort(404)

        if not os.path.isdir(target):
            if os.path.isfile(target) and is_archive_file(target):
                archive_entry = self._opds_build_archive_entry(target)
                entries: list[OpdsNavEntry | OpdsBookEntry] = [archive_entry] if archive_entry else []
                parent = os.path.dirname(target)
                up_href = (
                    f'/opds/browse?path={quote(parent, safe="")}'
                    if parent and parent != target and not is_protected_data_path(parent)
                    else '/opds'
                )
                xml_text = build_opds_feed_xml(
                    feed_id=make_urn('browse', os.path.normcase(target)),
                    title=common.of_file_name(target) or target,
                    self_href=f'/opds/browse?path={quote(target, safe="")}',
                    kind='acquisition',
                    entries=entries,
                    up_href=up_href,
                )
                return self._opds_xml_response(xml_text, kind='acquisition')
            abort(404)

        entries = []
        direct_images = self._opds_dir_images(target)
        if direct_images:
            entries.append(self._opds_build_dir_book_entry(target, direct_images))

        for child in self._opds_list_child_targets(target):
            entry = self._opds_build_entry_for_item(child)
            if entry is not None:
                entries.append(entry)

        meta = self.file_manager.metadata_store.read_dir_metadata(target)
        dir_name = common.of_file_name(target) or target
        feed_title = build_display_title(meta, dirname=dir_name) if meta else dir_name

        default_abs = os.path.realpath(os.path.abspath(self.file_manager.default_path))
        if os.path.normcase(target) == os.path.normcase(default_abs):
            up_href = '/opds'
        else:
            parent = os.path.dirname(target)
            if parent and parent != target and not is_protected_data_path(parent):
                up_href = f'/opds/browse?path={quote(parent, safe="")}'
            else:
                up_href = '/opds'

        kind = 'acquisition' if any(isinstance(e, OpdsBookEntry) for e in entries) else 'navigation'
        xml_text = build_opds_feed_xml(
            feed_id=make_urn('browse', os.path.normcase(target)),
            title=feed_title,
            self_href=f'/opds/browse?path={quote(target, safe="")}',
            kind=kind,
            entries=entries,
            up_href=up_href,
        )
        return self._opds_xml_response(xml_text, kind=kind)

    def _opds_item_matches_terms(self, item_path: str, entry: OpdsNavEntry | OpdsBookEntry, terms: list[str]) -> bool:
        """检查目录/压缩包的名称、正式标题、作者、标签与作品字段是否命中全部关键词。"""
        haystacks: list[str] = [
            common.of_file_name(item_path),
            entry.title,
        ]
        if isinstance(entry, OpdsBookEntry):
            haystacks.extend(entry.authors)
            haystacks.extend(entry.tags)
            haystacks.append(entry.summary)
        else:
            haystacks.append(entry.summary)

        if os.path.isdir(item_path):
            meta = self.file_manager.metadata_store.read_dir_metadata(item_path)
            if meta:
                for field_name in ('name', 'album_id', 'description'):
                    val = meta.get(field_name)
                    if val:
                        haystacks.append(str(val))
                for list_field in ('authors', 'tags', 'works', 'actors'):
                    vals = meta.get(list_field) or []
                    haystacks.extend(str(v) for v in vals if v)

        combined = ' '.join(haystacks).lower()
        return all(term in combined for term in terms)

    def opds_search(self):
        """GET /opds/search?q=<keyword>：扫描共享根目录及一层子目录筛选匹配条目。"""
        denied = self._opds_authorize()
        if denied is not None:
            return denied

        query = (request.args.get('q') or '').strip()
        root_path = os.path.abspath(self.file_manager.default_path)
        if is_protected_data_path(root_path):
            abort(403)

        terms = [t.lower() for t in query.split() if t]
        entries: list[OpdsNavEntry | OpdsBookEntry] = []

        if terms and os.path.isdir(root_path):
            candidates: list[str] = []
            seen: set[str] = set()

            def _add_candidate(path: str) -> None:
                norm = os.path.normcase(os.path.realpath(os.path.abspath(path)))
                if norm not in seen:
                    seen.add(norm)
                    candidates.append(path)

            for child in self._opds_list_child_targets(root_path):
                _add_candidate(child)
                if os.path.isdir(child):
                    for grand_child in self._opds_list_child_targets(child):
                        _add_candidate(grand_child)

            for item_path in candidates:
                entry = self._opds_build_entry_for_item(item_path)
                if entry is None:
                    continue
                if self._opds_item_matches_terms(item_path, entry, terms):
                    entries.append(entry)

        kind = 'acquisition' if any(isinstance(e, OpdsBookEntry) for e in entries) else 'navigation'
        title = f'搜索：{query}' if query else '搜索结果'
        xml_text = build_opds_feed_xml(
            feed_id=make_urn('search', f'{os.path.normcase(root_path)}::{query.lower()}'),
            title=title,
            self_href=f'/opds/search?q={quote(query, safe="")}',
            kind=kind,
            entries=entries,
            up_href='/opds',
        )
        return self._opds_xml_response(xml_text, kind=kind)

    def opds_opensearch(self):
        """GET /opds/opensearch.xml：返回标准 OpenSearch 描述文档。"""
        denied = self._opds_authorize()
        if denied is not None:
            return denied

        xml_text = build_opensearch_xml()
        resp = Response(xml_text, status=200, content_type=OPENSEARCH_CONTENT_TYPE)
        resp.headers['Cache-Control'] = 'public, max-age=3600'
        return resp

    def opds_download(self):
        """
        GET /opds/download?path=...：整本 CBZ 流式下载。

        - 若目标为 `.zip`/`.cbz` 文件：直接流式返回原压缩包；
        - 若目标为散图目录：按阅读顺序打包为 `application/vnd.comicbook+zip` 流式返回。
        """
        denied = self._opds_authorize()
        if denied is not None:
            return denied

        raw_path = request.args.get('path')
        try:
            target = self._opds_resolve_safe_path(raw_path)
        except PermissionError:
            abort(403)
        except ValueError:
            abort(400)
        except FileNotFoundError:
            abort(404)

        if os.path.isfile(target):
            if not is_archive_file(target):
                abort(404)
            inspected = inspect_archive(target, include_metadata=False)
            if inspected.locked:
                return Response(_OPDS_LOCKED_MSG, status=423, mimetype='text/plain; charset=utf-8')
            if inspected.corrupt:
                abort(404)
            base_name = common.of_file_name(target)
            stem, _ = os.path.splitext(base_name)
            cbz_name = f'{stem or base_name}.cbz'

            if not inspected.encrypted:
                resp = send_file(target, mimetype=CBZ_MIME_TYPE, conditional=True)
                resp.headers['Content-Disposition'] = _content_disposition_attachment(cbz_name)
                return resp

            # 已解锁的加密压缩包：按自然页序重打一份无密码 CBZ 流，供原生 OPDS 客户端直读
            if not inspected.members:
                abort(404)
            try:
                image_members, meta_members, total_bytes = collect_archive_cbz_entries(target, inspected)
            except ArchiveError:
                abort(404)

            def _write_unlocked_cbz(zf: zipfile.ZipFile) -> int:
                added = 0
                for inner in image_members:
                    res = read_archive_member(target, inner)
                    if res is None:
                        continue
                    data, _, _ = res
                    zf.writestr(inner, data)
                    added += 1
                if added:
                    for meta_inner in meta_members:
                        try:
                            meta_res = read_archive_member(target, meta_inner, max_bytes=MAX_ARCHIVE_META_BYTES)
                        except (OSError, ValueError):
                            continue
                        if meta_res is not None:
                            zf.writestr(meta_inner, meta_res[0])
                return added

            if total_bytes < self.OPDS_CBZ_MEMORY_THRESHOLD:
                buf = io.BytesIO()
                try:
                    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_STORED) as zf:
                        added = _write_unlocked_cbz(zf)
                except PermissionError:
                    return Response(_OPDS_LOCKED_MSG, status=423, mimetype='text/plain; charset=utf-8')
                except (OSError, ValueError):
                    abort(404)
                if not added:
                    abort(404)
                resp = Response(buf.getvalue(), status=200, mimetype=CBZ_MIME_TYPE)
                resp.headers['Content-Disposition'] = _content_disposition_attachment(cbz_name)
                return resp

            tmp_file = tempfile.TemporaryFile()
            try:
                with zipfile.ZipFile(tmp_file, 'w', compression=zipfile.ZIP_STORED) as zf:
                    added = _write_unlocked_cbz(zf)
            except PermissionError:
                tmp_file.close()
                return Response(_OPDS_LOCKED_MSG, status=423, mimetype='text/plain; charset=utf-8')
            except ValueError:
                tmp_file.close()
                abort(404)
            except OSError:
                tmp_file.close()
                abort(500)

            if not added:
                tmp_file.close()
                abort(404)

            tmp_file.seek(0)
            resp = send_file(tmp_file, mimetype=CBZ_MIME_TYPE, conditional=False)
            resp.headers['Content-Disposition'] = _content_disposition_attachment(cbz_name)
            return resp

        if not os.path.isdir(target):
            abort(404)

        images = self._opds_dir_images(target)
        if not images:
            abort(404)

        meta_files = [
            mf for mf in self.file_manager.metadata_store.find_metadata_files(target)
            if not is_protected_data_path(mf)
        ]

        total_bytes = 0
        for f in images + meta_files:
            try:
                total_bytes += os.path.getsize(f)
            except OSError:
                continue

        cbz_name = f'{common.of_file_name(target) or "comic"}.cbz'

        def _write_cbz(zf: zipfile.ZipFile) -> int:
            added = 0
            for img in images:
                try:
                    zf.write(img, arcname=common.of_file_name(img))
                    added += 1
                except OSError:
                    continue
            if added:
                for mf in meta_files:
                    try:
                        zf.write(mf, arcname=common.of_file_name(mf))
                    except OSError:
                        continue
            return added

        if total_bytes < self.OPDS_CBZ_MEMORY_THRESHOLD:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_STORED) as zf:
                added = _write_cbz(zf)
            if not added:
                abort(404)
            resp = Response(buf.getvalue(), status=200, mimetype=CBZ_MIME_TYPE)
            resp.headers['Content-Disposition'] = _content_disposition_attachment(cbz_name)
            return resp

        tmp_file = tempfile.TemporaryFile()
        try:
            with zipfile.ZipFile(tmp_file, 'w', compression=zipfile.ZIP_STORED) as zf:
                added = _write_cbz(zf)
        except OSError:
            tmp_file.close()
            abort(500)

        if not added:
            tmp_file.close()
            abort(404)

        tmp_file.seek(0)
        resp = send_file(tmp_file, mimetype=CBZ_MIME_TYPE, conditional=False)
        resp.headers['Content-Disposition'] = _content_disposition_attachment(cbz_name)
        return resp

    def opds_page(self):
        """GET /opds/page?path=...&page={pageNumber}：OPDS-PSE 逐页流式返回单张漫画图片。"""
        denied = self._opds_authorize()
        if denied is not None:
            return denied

        raw_path = request.args.get('path')
        raw_page = request.args.get('page')
        if raw_page is None:
            abort(400)

        try:
            target = self._opds_resolve_safe_path(raw_path)
        except PermissionError:
            abort(403)
        except ValueError:
            abort(400)
        except FileNotFoundError:
            abort(404)

        zero_based_param = request.args.get('zero_based')

        if os.path.isdir(target):
            images = self._opds_dir_images(target)
            idx = _resolve_page_index(raw_page, len(images), zero_based_param)
            if idx is None:
                abort(404)
            img_path = os.path.realpath(os.path.abspath(images[idx]))
            if is_protected_data_path(img_path) or not os.path.isfile(img_path):
                abort(403 if is_protected_data_path(img_path) else 404)
            resp = send_file(img_path, mimetype=guess_image_mime(img_path), conditional=True)
            resp.headers['Cache-Control'] = 'private, max-age=86400'
            return resp

        if os.path.isfile(target) and is_archive_file(target):
            inspected = inspect_archive(target, include_metadata=False)
            if inspected.locked:
                return Response(_OPDS_LOCKED_MSG, status=423, mimetype='text/plain; charset=utf-8')
            if inspected.corrupt or not inspected.members:
                abort(404)
            idx = _resolve_page_index(raw_page, len(inspected.members), zero_based_param)
            if idx is None:
                abort(404)
            try:
                result = read_archive_member(target, inspected.members[idx])
            except PermissionError:
                return Response(_OPDS_LOCKED_MSG, status=423, mimetype='text/plain; charset=utf-8')
            except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
                abort(404)
            if result is None:
                abort(404)
            data, mime_type, _ = result
            etag = f'"{hashlib.sha1(data).hexdigest()}"'
            if request.headers.get('If-None-Match') == etag:
                return Response(status=304)
            resp = Response(data, status=200, mimetype=mime_type)
            resp.headers['Cache-Control'] = 'private, max-age=86400'
            resp.headers['ETag'] = etag
            return resp

        abort(404)

    def opds_thumb(self):
        """GET /opds/thumb?path=...：兼容 Basic Auth 的封面/缩略图接口（支持单图、目录与压缩包）。"""
        denied = self._opds_authorize()
        if denied is not None:
            return denied

        raw_path = request.args.get('path')
        try:
            target = self._opds_resolve_safe_path(raw_path)
        except PermissionError:
            abort(403)
        except ValueError:
            abort(400)
        except FileNotFoundError:
            abort(404)

        width = request.args.get('w', 360, type=int) or 360
        height = request.args.get('h', 480, type=int) or 480

        if os.path.isdir(target):
            images = self._opds_dir_images(target)
            if not images:
                abort(404)
            target = os.path.realpath(os.path.abspath(images[0]))
            if is_protected_data_path(target):
                abort(403)

        if os.path.isfile(target) and is_archive_file(target):
            try:
                result = read_archive_image(target, 0)
            except PermissionError:
                return Response(_OPDS_LOCKED_MSG, status=423, mimetype='text/plain; charset=utf-8')
            except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
                abort(404)
            if result is None:
                abort(404)
            raw_bytes, mime_type, _ = result
            thumb_bytes, thumb_mime = _make_archive_thumbnail(raw_bytes, mime_type, width, height)
            etag = f'"{hashlib.sha1(thumb_bytes).hexdigest()}"'
            if request.headers.get('If-None-Match') == etag:
                return Response(status=304)
            resp = Response(thumb_bytes, status=200, mimetype=thumb_mime)
            resp.headers['Cache-Control'] = 'private, max-age=86400'
            resp.headers['ETag'] = etag
            return resp

        if not os.path.isfile(target) or not is_opds_image_file(target):
            abort(404)

        from ..thumbnail import ThumbnailBusyError, thumbnail_cache
        try:
            thumb_res = thumbnail_cache.get_thumbnail(target, max_width=width, max_height=height)
        except ThumbnailBusyError:
            return Response(status=503, headers={'Retry-After': '1', 'Cache-Control': 'no-store'})
        if thumb_res:
            data, mime_type, _, etag = thumb_res
            if request.headers.get('If-None-Match') == etag:
                return Response(status=304)
            resp = Response(data, status=200, mimetype=mime_type)
            resp.headers['Cache-Control'] = 'private, max-age=86400'
            resp.headers['ETag'] = etag
            return resp

        resp = send_file(target, mimetype=guess_image_mime(target), conditional=True)
        resp.headers['Cache-Control'] = 'private, max-age=86400'
        return resp

    def _opds_config_payload(self, settings: dict[str, bool] | None = None) -> dict:
        """构建设置页展示所需的 OPDS 配置载荷。"""
        current = settings if settings is not None else load_opds_settings()
        base_url = lan_url(self).rstrip('/')
        return {
            'enabled': bool(current['enabled']),
            'expose_drives': bool(current['expose_drives']),
            'opds_url': f'{base_url}/opds',
            'requires_password': bool(self.password),
            'editable': is_loopback_request(),
        }

    def api_opds_config(self):
        """
        GET/POST/PUT /api/opds/config：查询或切换 OPDS 订阅源开关。

        读取需已登录；修改仅限服务器本机（``require_loopback()``）。
        """
        if request.method in ('POST', 'PUT'):
            require_loopback()
        if not self.verify():
            return jsonify({'error': 'Unauthorized'}), 401

        if request.method == 'GET':
            resp = jsonify(self._opds_config_payload())
            resp.headers['Cache-Control'] = 'no-store'
            return resp

        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({'error': '需要有效的 JSON 对象'}), 400
        if 'enabled' not in body and 'expose_drives' not in body:
            return jsonify({'error': '至少提供 enabled 或 expose_drives 字段'}), 400

        try:
            saved = save_opds_settings(
                enabled=body.get('enabled') if 'enabled' in body else None,
                expose_drives=body.get('expose_drives') if 'expose_drives' in body else None,
            )
        except ValueError as exc:
            return jsonify({'error': str(exc)}), 400
        except OSError as exc:
            return jsonify({'error': f'保存 OPDS 配置失败：{exc}'}), 500

        resp = jsonify(self._opds_config_payload(saved))
        resp.headers['Cache-Control'] = 'no-store'
        return resp


def register_opds_routes(app, server) -> None:
    """
    将全部 `/opds*` 与 `/api/opds/config` 路由幂等挂载到 Flask ``app``。

    同时兼容 ``server`` 已继承 ``OpdsRoutesMixin`` 与尚未继承的直接挂载场景。
    """
    if 'opds_root' in app.view_functions:
        return

    if isinstance(server, OpdsRoutesMixin):
        target = server
    else:
        class OpdsServerAdapter(OpdsRoutesMixin):
            def __init__(self, wrapped):
                self._wrapped = wrapped

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

        target = OpdsServerAdapter(server)

    app.add_url_rule('/opds', 'opds_root', target.opds_root, methods=['GET'], strict_slashes=False)
    app.add_url_rule('/opds/browse', 'opds_browse', target.opds_browse, methods=['GET'])
    app.add_url_rule('/opds/bookmarks', 'opds_bookmarks', target.opds_bookmarks, methods=['GET'])
    app.add_url_rule('/opds/drives', 'opds_drives', target.opds_drives, methods=['GET'])
    app.add_url_rule('/opds/search', 'opds_search', target.opds_search, methods=['GET'])
    app.add_url_rule('/opds/opensearch.xml', 'opds_opensearch', target.opds_opensearch, methods=['GET'])
    app.add_url_rule('/opds/download', 'opds_download', target.opds_download, methods=['GET'])
    app.add_url_rule('/opds/page', 'opds_page', target.opds_page, methods=['GET'])
    app.add_url_rule('/opds/thumb', 'opds_thumb', target.opds_thumb, methods=['GET'])
    app.add_url_rule('/api/opds/config', 'api_opds_config', target.api_opds_config, methods=['GET', 'POST', 'PUT'])
