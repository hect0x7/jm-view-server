"""Comic metadata reader, bounded LRU cache, and JM backfill helpers."""
from __future__ import annotations

from collections import OrderedDict
import datetime
import json
import os
import re
import tempfile
import threading
import xml.etree.ElementTree as ET
from urllib.parse import urlparse
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple


METADATA_CANDIDATES: Tuple[Tuple[str, str], ...] = (
    ('meta_jm.yml', 'yaml'),
    ('meta_jm.json', 'json'),
    ('metadata.json', 'json'),
    ('ComicInfo.xml', 'comicinfo'),
    ('metadata.opf', 'opf'),
)

METADATA_FILENAME_TO_FMT: Dict[str, str] = {
    name.lower(): fmt for name, fmt in METADATA_CANDIDATES
}
METADATA_FILENAMES_LOWER = frozenset(METADATA_FILENAME_TO_FMT)

_ID_JM_TAG_RE = re.compile(r'(?:^|[\[\(【\s_\-])JM(\d{4,9})(?:[\]\)】\s_\-]|$)', re.IGNORECASE)
_ID_BRACKET_RE = re.compile(r'[\[\(【](\d{5,9})[\]\)】]')
_ID_PURE_RE = re.compile(r'^(\d{4,9})$')
_ID_PREFIX_RE = re.compile(r'^(\d{5,9})(?:[\s_\-：:\.]+|$)')
_URL_ALBUM_ID_RE = re.compile(r'/album/(\d+)', re.IGNORECASE)
_NOTES_ALBUM_ID_RE = re.compile(r'album_id\s*=\s*(\d+)', re.IGNORECASE)
_NOTES_PHOTO_ID_RE = re.compile(r'photo_id\s*=\s*(\d+)', re.IGNORECASE)
_OPF_JM_ID_RE = re.compile(r'jmcomic:(\d+)', re.IGNORECASE)


def is_metadata_filename(name: str) -> bool:
    if not name:
        return False
    return os.path.basename(name).lower() in METADATA_FILENAMES_LOWER


def infer_jm_id_from_dirname(name: str) -> Optional[str]:
    """从目录名推断可能的 JM 本子/章节 ID（高置信度规则）。"""
    text = (name or '').strip()
    if not text:
        return None
    for pattern in (_ID_JM_TAG_RE, _ID_BRACKET_RE, _ID_PURE_RE, _ID_PREFIX_RE):
        match = pattern.search(text)
        if match:
            return match.group(1)
    return None


def _get_jmcomic_attr(name: str):
    try:
        import jmcomic
    except ImportError:
        return None
    return getattr(jmcomic, name, None)


def _detect_format(filepath: str) -> Optional[str]:
    return METADATA_FILENAME_TO_FMT.get(os.path.basename(filepath).lower())


def _is_jm_web_url(web: str) -> bool:
    if not web:
        return False
    parsed_web = urlparse(web)
    labels = [p for p in (parsed_web.hostname or '').lower().split('.') if p]
    domain_label = labels[-2] if len(labels) >= 2 else (labels[0] if labels else '')
    return domain_label.startswith(('18comic', 'jmcomic', 'jm-comic'))


def _normalize_pub_date(value: Any) -> str:
    s = _as_str(value)
    if re.match(r'^\d{4}-\d{2}-\d{2}T', s):
        return s[:10]
    return s


def _get_yaml_safe_loader():
    import yaml
    return getattr(yaml, 'CSafeLoader', yaml.SafeLoader)


def _get_yaml_safe_dumper():
    import yaml
    return getattr(yaml, 'CSafeDumper', yaml.SafeDumper)


def _as_str(value: Any) -> str:
    if value is None:
        return ''
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return str(value).strip()


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_str_list(value: Any) -> List[str]:
    if not value:
        return []
    if isinstance(value, str):
        parts = re.split(r'[,，、;；]+', value)
        return [p.strip() for p in parts if p.strip()]
    if isinstance(value, (list, tuple, set)):
        out = []
        for item in value:
            s = _as_str(item)
            if s:
                out.append(s)
        return out
    s = _as_str(value)
    return [s] if s else []


def _normalize_episodes(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, dict):
            pid = _as_str(item.get('photo_id') or item.get('id'))
            out.append({
                'photo_id': pid,
                'index': _as_int(item.get('index', 1), 1),
                'title': _as_str(item.get('title') or item.get('name')),
            })
    return out


def _normalize_structured_metadata(raw: Dict[str, Any], fmt: str, filename: str) -> Dict[str, Any]:
    album_id = _as_str(raw.get('album_id'))
    stats_raw = raw.get('stats') if isinstance(raw.get('stats'), dict) else {}
    stats = {}
    if stats_raw:
        likes = _as_str(stats_raw.get('likes'))
        views = _as_str(stats_raw.get('views'))
        comment_count = _as_int(stats_raw.get('comment_count'), 0) if 'comment_count' in stats_raw else 0
        if likes or views or 'comment_count' in stats_raw:
            stats = {
                'likes': likes,
                'views': views,
                'comment_count': comment_count,
            }

    photo_raw = raw.get('photo') if isinstance(raw.get('photo'), dict) else {}
    photo = {
        'photo_id': _as_str(photo_raw.get('photo_id')),
        'index': _as_int(photo_raw.get('index', 1), 1) if photo_raw else 0,
        'title': _as_str(photo_raw.get('title')),
        'page_count': _as_int(photo_raw.get('page_count', 0), 0),
    } if photo_raw else {}

    episodes = _normalize_episodes(raw.get('episodes'))
    episode_count = max(
        len(episodes),
        _as_int(raw.get('episode_count'), 0),
        _as_int(raw.get('episodes_count'), 0),
        _as_int(raw.get('count'), 0),
    )

    source_url = _as_str(raw.get('source_url') or raw.get('web'))
    if source_url and not re.match(r'^https?://', source_url, re.IGNORECASE):
        source_url = ''
    if not source_url and album_id:
        source_url = f'https://18comic.vip/album/{album_id}/'

    default_source = 'jmcomic' if fmt in ('yaml', 'json') else fmt
    raw_page_count = raw.get('page_count')
    if raw_page_count is None:
        raw_page_count = raw.get('pages', 0)
    raw_authors = raw.get('authors')
    if not raw_authors:
        raw_authors = raw.get('author') or raw.get('artist') or raw.get('writer')
    return {
        'schema_version': _as_int(raw.get('schema_version', 1), 1),
        'source': _as_str(raw.get('source')) or default_source,
        'format': fmt,
        'filename': filename,
        'scope': _as_str(raw.get('scope')) or 'album',
        'album_id': album_id,
        'series_id': _as_str(raw.get('series_id')) or '0',
        'name': _as_str(raw.get('name') or raw.get('title')),
        'authors': _as_str_list(raw_authors),
        'tags': _as_str_list(raw.get('tags')),
        'works': _as_str_list(raw.get('works')),
        'actors': _as_str_list(raw.get('actors')),
        'description': _as_str(raw.get('description') or raw.get('summary')),
        'page_count': _as_int(raw_page_count, 0),
        'episode_count': episode_count,
        'pub_date': _normalize_pub_date(raw.get('pub_date')),
        'update_date': _normalize_pub_date(raw.get('update_date')),
        'stats': stats,
        'episodes': episodes,
        'photo': photo,
        'downloaded_at': _as_str(raw.get('downloaded_at')),
        'source_url': source_url,
    }


def _parse_comicinfo_xml(raw: Any, filename: str) -> Optional[Dict[str, Any]]:
    root = ET.fromstring(raw)
    by_local_name: Dict[str, str] = {}
    for child in list(root):
        local = child.tag.rsplit('}', 1)[-1]
        if local not in by_local_name and child.text:
            by_local_name[local] = _as_str(child.text)

    def find_text(tag: str) -> str:
        return by_local_name.get(tag, '')

    title = find_text('Title')
    series = find_text('Series')
    summary = find_text('Summary')
    writers = _as_str_list(find_text('Writer'))
    tags = _as_str_list(find_text('Tags'))
    actors = _as_str_list(find_text('Characters'))
    page_count = _as_int(find_text('PageCount'), 0)
    episode_count = _as_int(find_text('Count'), 0)
    web = find_text('Web')
    notes = find_text('Notes')

    year, month, day = find_text('Year'), find_text('Month'), find_text('Day')
    pub_date = ''
    if year and month and day:
        pub_date = f'{year.zfill(4)}-{month.zfill(2)}-{day.zfill(2)}'
    elif year:
        pub_date = year

    album_id = ''
    photo_id = ''
    if notes:
        m_a = _NOTES_ALBUM_ID_RE.search(notes)
        if m_a:
            album_id = m_a.group(1)
        m_p = _NOTES_PHOTO_ID_RE.search(notes)
        if m_p:
            photo_id = m_p.group(1)
    if not album_id and _is_jm_web_url(web):
        m_u = _URL_ALBUM_ID_RE.search(urlparse(web).path or '')
        if m_u:
            album_id = m_u.group(1)

    number = find_text('Number')
    photo = {'photo_id': photo_id, 'index': _as_int(number, 1), 'title': title} if (photo_id or number) else {}
    return _normalize_structured_metadata({
        'source': 'comicinfo',
        'scope': 'album',
        'album_id': album_id,
        'name': series if (series and number) else (title or series),
        'authors': writers,
        'tags': tags,
        'works': [series] if (series and not number) else [],
        'actors': actors,
        'description': summary,
        'page_count': page_count,
        'episode_count': episode_count,
        'pub_date': pub_date,
        'photo': photo,
        'source_url': web,
    }, fmt='comicinfo', filename=filename)


def _parse_opf_xml(raw: Any, filename: str) -> Optional[Dict[str, Any]]:
    root = ET.fromstring(raw)
    dc_ns = '{http://purl.org/dc/elements/1.1/}'
    opf_ns = '{http://www.idpf.org/2007/opf}'

    titles, creators, subjects, descriptions, dates, works = [], [], [], [], [], []
    album_id = ''
    for elem in root.iter():
        tag = elem.tag
        if tag in (f'{opf_ns}meta', 'meta'):
            meta_name = (elem.attrib.get('name') or '').strip().lower()
            meta_content = _as_str(elem.attrib.get('content'))
            if meta_name == 'calibre:series' and meta_content:
                works.append(meta_content)
            continue
        val = _as_str(elem.text)
        if not val:
            continue
        if tag in (f'{dc_ns}title', 'title'):
            titles.append(val)
        elif tag in (f'{dc_ns}creator', 'creator'):
            creators.append(val)
        elif tag in (f'{dc_ns}subject', 'subject'):
            subjects.append(val)
        elif tag in (f'{dc_ns}description', 'description'):
            descriptions.append(val)
        elif tag in (f'{dc_ns}date', 'date'):
            dates.append(val[:10] if re.match(r'^\d{4}-\d{2}-\d{2}T', val) else val)
        elif tag in (f'{dc_ns}identifier', 'identifier') and not album_id:
            m = _OPF_JM_ID_RE.search(val)
            if m:
                album_id = m.group(1)
            else:
                scheme = (elem.attrib.get(f'{opf_ns}scheme') or elem.attrib.get('scheme') or '').strip().lower()
                if scheme in ('jmcomic', 'jm') and val.isdigit():
                    album_id = val

    return _normalize_structured_metadata({
        'source': 'opf',
        'scope': 'album',
        'album_id': album_id,
        'name': titles[0] if titles else '',
        'authors': creators,
        'tags': subjects,
        'works': works,
        'description': '\n'.join(descriptions),
        'pub_date': dates[0] if dates else '',
    }, fmt='opf', filename=filename)


def _postprocess_comicinfo(raw: Dict[str, Any]) -> Dict[str, Any]:
    """对齐 ComicInfo.xml 的 JM 来源判定与单话 photo 字段语义。"""
    data = dict(raw)
    notes = _as_str(data.get('notes'))
    web = _as_str(data.get('web') or data.get('source_url'))
    has_notes_jm = bool(
        _NOTES_ALBUM_ID_RE.search(notes)
        or re.search(r'source\s*=\s*jmcomic\b', notes, re.IGNORECASE)
    )
    if not has_notes_jm and not _is_jm_web_url(web):
        data['album_id'] = ''
        data['source'] = 'comicinfo'

    episode_count = max(
        _as_int(data.get('episode_count'), 0),
        _as_int(data.get('episodes_count'), 0),
        _as_int(data.get('count'), 0),
    )
    photo = data.get('photo') if isinstance(data.get('photo'), dict) else {}
    if (
        photo
        and not _as_str(photo.get('photo_id'))
        and episode_count <= 1
        and _as_int(photo.get('index', 1), 1) <= 1
        and _as_str(photo.get('title')) == _as_str(data.get('name'))
    ):
        data['photo'] = {}
    return data


def _supplement_opf_fields(raw: Dict[str, Any], filepath: str) -> Dict[str, Any]:
    """补充提取 Calibre OPF 中的 calibre:series 与 jmcomic:<id> 标识。"""
    data = dict(raw)
    need_works = not data.get('works')
    need_album_id = not _as_str(data.get('album_id'))
    if not need_works and not need_album_id:
        return data

    try:
        with open(filepath, 'rb') as f:
            root = ET.fromstring(f.read())
    except Exception:
        return data

    dc_ns = '{http://purl.org/dc/elements/1.1/}'
    opf_ns = '{http://www.idpf.org/2007/opf}'
    works: List[str] = []
    album_id = _as_str(data.get('album_id'))
    for elem in root.iter():
        tag = elem.tag
        if need_works and tag in (f'{opf_ns}meta', 'meta'):
            meta_name = (elem.attrib.get('name') or '').strip().lower()
            meta_content = _as_str(elem.attrib.get('content'))
            if meta_name == 'calibre:series' and meta_content:
                works.append(meta_content)
        elif need_album_id and not album_id and tag in (f'{dc_ns}identifier', 'identifier'):
            val = _as_str(elem.text)
            m = _OPF_JM_ID_RE.search(val)
            if m:
                album_id = m.group(1)

    if works:
        data['works'] = works
    if album_id and not _as_str(data.get('album_id')):
        data['album_id'] = album_id
        data['source'] = 'jmcomic'
    return data


def parse_metadata_bytes(raw_bytes: bytes, fmt: str, filename: str) -> Optional[Dict[str, Any]]:
    """Parse comic metadata directly from in-memory bytes (used for disk files and archives)."""
    try:
        if fmt == 'yaml':
            text = raw_bytes.decode('utf-8-sig')
            jm_parse_yaml = _get_jmcomic_attr('parse_metadata_yaml')
            if jm_parse_yaml is not None:
                loaded = jm_parse_yaml(text)
            else:
                import yaml
                loaded = yaml.load(text, Loader=_get_yaml_safe_loader())
            if not isinstance(loaded, dict) or not loaded:
                return None
            return _normalize_structured_metadata(loaded, fmt='yaml', filename=filename)
        if fmt == 'json':
            text = raw_bytes.decode('utf-8-sig')
            jm_parse_json = _get_jmcomic_attr('parse_metadata_json')
            loaded = jm_parse_json(text) if jm_parse_json is not None else json.loads(text)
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


def parse_metadata_file(filepath: str, fmt: str) -> Optional[Dict[str, Any]]:
    filename = os.path.basename(filepath)
    jm_read = _get_jmcomic_attr('read_metadata_file')
    if jm_read is not None and filename.lower() != 'metadata.json':
        try:
            loaded = jm_read(filepath)
        except Exception:
            loaded = None
        if not isinstance(loaded, dict) or not loaded:
            return None
        if fmt == 'comicinfo':
            loaded = _postprocess_comicinfo(loaded)
        elif fmt == 'opf':
            loaded = _supplement_opf_fields(loaded, filepath)
        return _normalize_structured_metadata(loaded, fmt=fmt, filename=filename)

    try:
        with open(filepath, 'rb') as f:
            raw_bytes = f.read()
    except OSError:
        return None

    return parse_metadata_bytes(raw_bytes, fmt=fmt, filename=filename)


def build_display_title(meta: Optional[Dict[str, Any]], dirname: str = '') -> str:
    """生成目录卡片/列表的主标题：优先正式漫画名，多话时附带章节区分，避免重复文件夹名。"""
    fallback = (dirname or '').strip()
    if not meta:
        return fallback
    title = _as_str(meta.get('name'))
    if not title:
        return fallback

    episodes = meta.get('episodes') or []
    episode_count = max(len(episodes), _as_int(meta.get('episode_count', 0), 0))
    photo = meta.get('photo') if isinstance(meta.get('photo'), dict) else {}
    if episode_count > 1 and photo:
        photo_title = _as_str(photo.get('title'))
        photo_index = _as_int(photo.get('index', 0), 0)
        if photo_title and photo_title != title and photo_title not in title:
            return f'{title} · {photo_title}'
        if photo_index > 0:
            return f'{title} · 第{photo_index}话'
    return title


def decode_metadata_bytes(raw: bytes) -> str:
    """稳健解码 UTF-8 / UTF-16 元数据文件字节，兼容带/不带 BOM。"""
    if not raw:
        return ''
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        try:
            return raw.decode('utf-16')
        except UnicodeDecodeError:
            pass
    if raw.startswith(b'\xef\xbb\xbf'):
        try:
            return raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            pass
    # 无 BOM 的 UTF-16LE/BE（含纯 ASCII 文本）在 UTF-8 中同样合法但充满 \x00，须在 UTF-8 解码前识别
    sample = raw[:64]
    if len(sample) >= 2 and b'\x00' in sample and len(raw) % 2 == 0:
        even_nulls = sum(1 for b in sample[0::2] if b == 0)
        odd_nulls = sum(1 for b in sample[1::2] if b == 0)
        if odd_nulls > even_nulls:
            try:
                return raw.decode('utf-16-le')
            except UnicodeDecodeError:
                pass
        elif even_nulls > odd_nulls:
            try:
                return raw.decode('utf-16-be')
            except UnicodeDecodeError:
                pass
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        pass
    return raw.decode('utf-8', errors='replace')


def format_meta_stats_label(meta: Optional[Dict[str, Any]], local_image_count: int = 0) -> str:
    """生成紧凑的页数/话数标签（多话统一为 '第1话 · 28P' / '第2话 · 32P'，本地张数不一致时展示 '4张 / 50P'）。"""
    if not meta:
        return ''
    parts: List[str] = []
    episodes = meta.get('episodes') or []
    photo = meta.get('photo') if isinstance(meta.get('photo'), dict) else {}
    album_page_count = _as_int(meta.get('page_count', 0), 0)
    photo_page_count = _as_int(photo.get('page_count', 0), 0)
    episode_count = max(len(episodes), _as_int(meta.get('episode_count', 0), 0))
    photo_index = _as_int(photo.get('index', 0), 0)
    local_count = _as_int(local_image_count, 0)

    display_pages = photo_page_count if (episode_count > 1 and photo_page_count > 0) else album_page_count
    if episode_count > 1 and photo_index >= 1:
        parts.append(f'第{photo_index}话')
    if display_pages > 0:
        if local_count > 0 and local_count != display_pages:
            parts.append(f'{local_count}张 / {display_pages}P')
        else:
            parts.append(f'{display_pages}P')
    elif local_count > 0:
        parts.append(f'{local_count}张')
    if episode_count > 1 and photo_index < 1:
        parts.append(f'{episode_count}话')
    return ' · '.join(parts)


def summarize_metadata(
    meta: Optional[Dict[str, Any]],
    dirname: str = '',
    local_image_count: int = 0,
) -> Optional[Dict[str, Any]]:
    if not meta:
        return None
    photo = meta.get('photo') if isinstance(meta.get('photo'), dict) else {}
    episodes = meta.get('episodes') or []
    episode_count = max(len(episodes), _as_int(meta.get('episode_count', 0), 0))
    album_page_count = _as_int(meta.get('page_count', 0), 0)
    photo_page_count = _as_int(photo.get('page_count', 0), 0)
    display_pages = photo_page_count if (episode_count > 1 and photo_page_count > 0) else album_page_count
    local_count = _as_int(local_image_count, 0)
    fmt = meta.get('format', '')
    album_id = meta.get('album_id', '')
    source = meta.get('source', '')
    is_jm_source = bool(album_id) or fmt in ('yaml', 'json') or source == 'jmcomic'
    fmt_short_map = {'yaml': 'YAML', 'json': 'JSON', 'comicinfo': 'XML', 'opf': 'OPF'}
    fmt_short = fmt_short_map.get(fmt, 'META')
    stamp_label = 'JM' if is_jm_source else fmt_short
    # 默认主格式 meta_jm.yml 保持干净；JM 非默认格式在旁轻提示 JSON/XML/OPF；非 JM 外部元数据印章本身即 XML/OPF
    format_badge = fmt_short if (is_jm_source and fmt not in ('', 'yaml')) else ''
    return {
        'album_id': album_id,
        'photo_id': photo.get('photo_id', ''),
        'photo_index': _as_int(photo.get('index', 0), 0),
        'photo_title': _as_str(photo.get('title')),
        'episode_count': episode_count,
        'name': meta.get('name', ''),
        'display_title': build_display_title(meta, dirname=dirname),
        'stats_label': format_meta_stats_label(meta, local_image_count=local_count),
        'authors': meta.get('authors', []),
        'tags': meta.get('tags', []),
        'works': meta.get('works', []),
        'page_count': album_page_count,
        'display_page_count': display_pages,
        'local_image_count': local_count,
        'format': fmt,
        'filename': meta.get('filename', ''),
        'is_jm_source': is_jm_source,
        'stamp_label': stamp_label,
        'format_badge': format_badge,
        'source_url': meta.get('source_url', ''),
    }


_CHAPTER_INDEX_CN_RE = re.compile(r'第\s*(\d{1,4})\s*[话話章回卷册集节篇]')
_CHAPTER_INDEX_EN_RE = re.compile(
    r'(?:^|[\s_\-\[\(【])(?:ch|chap|chapter|ep|episode|vol|volume|part)\s*[._\-]?\s*(\d{1,4})(?:$|[\s_\-\]\)】\D])',
    re.IGNORECASE,
)
_CHAPTER_INDEX_LEAD_RE = re.compile(r'^(\d{1,4})(?:[\s_\-\.：:]|$)')


def _infer_chapter_index_from_dirname(name: str) -> int:
    text = (name or '').strip()
    if not text:
        return 0
    for pattern in (_CHAPTER_INDEX_CN_RE, _CHAPTER_INDEX_EN_RE, _CHAPTER_INDEX_LEAD_RE):
        m = pattern.search(text)
        if m:
            idx = _as_int(m.group(1), 0)
            if idx > 0:
                return idx
    return 0


def _dir_has_images(dir_path: str) -> bool:
    try:
        for entry in os.listdir(dir_path):
            if _is_image_filename(entry) and os.path.isfile(os.path.join(dir_path, entry)):
                return True
    except OSError:
        return False
    return False


def attach_episode_local_paths(
    meta: Optional[Dict[str, Any]],
    current_dir: str,
    metadata_store: Optional[MetadataStore] = None,
) -> Optional[Dict[str, Any]]:
    """为 meta['episodes'] 匹配本地已下载的同级（或当前）章节目录，附加 local_path 与 downloaded。"""
    if not meta:
        return meta

    out = dict(meta)
    raw_episodes = meta.get('episodes')
    if not isinstance(raw_episodes, list) or not raw_episodes:
        return out

    if not current_dir:
        out['episodes'] = [dict(ep, local_path=None, downloaded=False) for ep in raw_episodes if isinstance(ep, dict)]
        return out

    from .archives import InvalidArchivePathError, parse_archive_path
    try:
        if parse_archive_path(current_dir) is not None:
            out['episodes'] = [dict(ep, local_path=None, downloaded=False) for ep in raw_episodes if isinstance(ep, dict)]
            return out
    except InvalidArchivePathError:
        out['episodes'] = [dict(ep, local_path=None, downloaded=False) for ep in raw_episodes if isinstance(ep, dict)]
        return out

    abs_current = os.path.abspath(current_dir)
    current_norm = os.path.normcase(abs_current)
    parent_dir = os.path.dirname(abs_current)
    store = metadata_store or MetadataStore()

    candidate_paths: List[str] = []
    seen_norms = set()

    def _add_candidate(path_str: str) -> None:
        if not path_str or not os.path.isdir(path_str):
            return
        abs_p = os.path.abspath(path_str)
        norm_p = os.path.normcase(abs_p)
        if norm_p in seen_norms:
            return
        seen_norms.add(norm_p)
        candidate_paths.append(abs_p)

    _add_candidate(abs_current)
    if parent_dir and os.path.isdir(parent_dir) and os.path.normcase(parent_dir) != current_norm:
        try:
            for entry in sorted(os.listdir(parent_dir)):
                if entry.startswith('.'):
                    continue
                sub = os.path.join(parent_dir, entry)
                if os.path.isdir(sub):
                    _add_candidate(sub)
        except OSError:
            pass
    # 若 current_dir 本身是合集根目录（无直接图片），也检查其直接子目录
    if os.path.isdir(abs_current) and not _dir_has_images(abs_current):
        try:
            for entry in sorted(os.listdir(abs_current)):
                if entry.startswith('.'):
                    continue
                sub = os.path.join(abs_current, entry)
                if os.path.isdir(sub):
                    _add_candidate(sub)
        except OSError:
            pass

    meta_album_id = _as_str(meta.get('album_id'))
    meta_album_name = _as_str(meta.get('name'))

    candidates: List[Dict[str, Any]] = []
    for cand_dir in candidate_paths:
        cand_norm = os.path.normcase(cand_dir)
        is_current = cand_norm == current_norm
        cand_name = os.path.basename(cand_dir)
        cand_meta = meta if is_current else store.read_dir_metadata(cand_dir)
        cand_album_id = _as_str(cand_meta.get('album_id')) if cand_meta else ''
        if not is_current and meta_album_id and cand_album_id and cand_album_id != meta_album_id:
            continue
        cand_has_images = _dir_has_images(cand_dir)
        if not cand_has_images:
            continue
        cand_photo = (cand_meta.get('photo') if isinstance(cand_meta, dict) and isinstance(cand_meta.get('photo'), dict) else {})
        candidates.append({
            'path': cand_dir,
            'norm': cand_norm,
            'name': cand_name,
            'name_lower': cand_name.lower(),
            'is_current': is_current,
            'has_images': cand_has_images,
            'meta_photo_id': _as_str(cand_photo.get('photo_id')),
            'dir_jm_id': infer_jm_id_from_dirname(cand_name) or '',
            'meta_photo_idx': _as_int(cand_photo.get('index', 0), 0),
            'dir_ch_idx': _infer_chapter_index_from_dirname(cand_name),
            'meta_photo_title': _as_str(cand_photo.get('title')),
            'meta_photo_title_lower': _as_str(cand_photo.get('title')).lower(),
        })

    # 优先当前目录与含图目录，保证匹配稳定
    candidates.sort(key=lambda c: (not c['is_current'], not c['has_images'], c['name_lower']))

    used_norms = set()
    ep_entries: List[Dict[str, Any]] = [ep for ep in raw_episodes if isinstance(ep, dict)]
    total_eps = len(ep_entries)
    matched_by_pos: List[Optional[Dict[str, Any]]] = [None] * total_eps

    def _pick(predicate):
        for c in candidates:
            if c['norm'] in used_norms:
                continue
            if predicate(c):
                return c
        return None

    def _conflicts_with_episode(c, ep_pid, ep_idx):
        if c['meta_photo_id'] and ep_pid and c['meta_photo_id'] != ep_pid:
            return True
        if c['meta_photo_idx'] > 0 and ep_idx > 0 and c['meta_photo_idx'] != ep_idx:
            return True
        return False

    # 第一阶段：先对全部章节执行精确匹配（ID / 话数 / 精确标题），防止前面未下载章节的模糊子串抢占后续精确目录
    for pos, ep in enumerate(ep_entries):
        ep_pid = _as_str(ep.get('photo_id') or ep.get('id'))
        ep_idx = _as_int(ep.get('index', 0), 0)
        ep_title = _as_str(ep.get('title') or ep.get('name'))
        ep_title_lower = ep_title.lower()

        matched = None
        if ep_pid:
            matched = _pick(lambda c: c['meta_photo_id'] == ep_pid)
        if matched is None and ep_pid:
            matched = _pick(
                lambda c: c['dir_jm_id'] == ep_pid and not _conflicts_with_episode(c, ep_pid, ep_idx)
            )
        if matched is None and ep_idx > 0:
            matched = _pick(lambda c: c['meta_photo_idx'] == ep_idx)
        if matched is None and ep_idx > 0:
            matched = _pick(lambda c: c['meta_photo_idx'] == 0 and c['dir_ch_idx'] == ep_idx)
        if matched is None and ep_title_lower and ep_title != meta_album_name:
            matched = _pick(
                lambda c: not _conflicts_with_episode(c, ep_pid, ep_idx) and (
                    (c['meta_photo_title_lower'] and c['meta_photo_title_lower'] == ep_title_lower)
                    or c['name_lower'] == ep_title_lower
                )
            )
        if matched is not None:
            used_norms.add(matched['norm'])
            matched_by_pos[pos] = matched

    # 第二阶段：仅对尚未匹配的章节执行模糊标题子串与单话回退，并排除已知 ID/话数冲突的候选目录
    for pos, ep in enumerate(ep_entries):
        if matched_by_pos[pos] is not None:
            continue
        ep_pid = _as_str(ep.get('photo_id') or ep.get('id'))
        ep_idx = _as_int(ep.get('index', 0), 0)
        ep_title = _as_str(ep.get('title') or ep.get('name'))
        ep_title_lower = ep_title.lower()

        matched = None
        if ep_title_lower and ep_title != meta_album_name:
            matched = _pick(
                lambda c: not _conflicts_with_episode(c, ep_pid, ep_idx) and (ep_title_lower in c['name_lower'])
            )
        if matched is None and total_eps == 1 and os.path.isdir(abs_current):
            matched = _pick(lambda c: c['is_current'])
        if matched is not None:
            used_norms.add(matched['norm'])
            matched_by_pos[pos] = matched

    enriched: List[Dict[str, Any]] = []
    for pos, ep in enumerate(ep_entries):
        matched = matched_by_pos[pos]
        local_path = matched['path'] if matched is not None else None
        downloaded = bool(local_path and os.path.isdir(local_path))
        enriched.append({
            **ep,
            'local_path': local_path,
            'downloaded': downloaded,
        })

    out['episodes'] = enriched
    return out


class MetadataStore:
    """带 (mtime_ns, size) 校验的有界内存 LRU 元数据读取缓存。"""

    def __init__(self, max_entries: int = 4096):
        self.max_entries = max(64, int(max_entries))
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, Tuple[Tuple[int, int], Optional[Dict[str, Any]]]] = OrderedDict()

    @staticmethod
    def is_metadata_filename(name: str) -> bool:
        return is_metadata_filename(name)

    @staticmethod
    def find_metadata_files(dir_path: str) -> List[str]:
        if not dir_path or not os.path.isdir(dir_path):
            return []
        jm_find = _get_jmcomic_attr('find_metadata_files')
        if jm_find is not None:
            return list(jm_find(dir_path))
        found = []
        for fname, _ in METADATA_CANDIDATES:
            candidate = os.path.abspath(os.path.join(dir_path, fname))
            if os.path.isfile(candidate):
                found.append(candidate)
        return found

    def _read_archive_dir_metadata(self, archive_path: str, inner_path: str) -> Optional[Dict[str, Any]]:
        from .archives import (
            ArchiveError,
            ArchivePasswordRequiredError,
            ArchiveWrongPasswordError,
            archive_manager,
        )

        try:
            index = archive_manager.get_index(archive_path)
        except ArchiveError:
            return None

        files_in_dir = index.children_files.get(inner_path, ())
        if not files_in_dir:
            return None

        by_lower = {entry.name.lower(): entry for entry in files_in_dir}
        archive_norm = os.path.normcase(os.path.abspath(archive_path))
        for fname, fmt in METADATA_CANDIDATES:
            entry = by_lower.get(fname.lower())
            if entry is None:
                continue
            if entry.encrypted and not archive_manager.has_password(archive_path):
                continue

            stamp = (index.mtime_ns, index.size, entry.crc, entry.size)
            key = f'{archive_norm}::{entry.inner_path}'
            with self._lock:
                cached = self._cache.get(key)
                if cached is not None and cached[0] == stamp:
                    self._cache.move_to_end(key)
                    if cached[1] is not None:
                        return cached[1]
                    continue

            try:
                raw_bytes = archive_manager.read_entry_bytes(archive_path, entry.inner_path)
            except (ArchivePasswordRequiredError, ArchiveWrongPasswordError):
                continue
            except ArchiveError:
                continue

            parsed = parse_metadata_bytes(raw_bytes, fmt=fmt, filename=entry.name)
            with self._lock:
                self._cache[key] = (stamp, parsed)
                self._cache.move_to_end(key)
                while len(self._cache) > self.max_entries:
                    self._cache.popitem(last=False)

            if parsed is not None:
                return parsed
        return None

    def read_dir_metadata(self, dir_path: str) -> Optional[Dict[str, Any]]:
        if not dir_path:
            return None

        from .archives import InvalidArchivePathError, parse_archive_path
        try:
            parsed_archive = parse_archive_path(dir_path)
        except InvalidArchivePathError:
            return None
        if parsed_archive is not None:
            return self._read_archive_dir_metadata(*parsed_archive)

        if not os.path.isdir(dir_path):
            return None

        for candidate in self.find_metadata_files(dir_path):
            fmt = _detect_format(candidate)
            if fmt is None:
                continue
            try:
                st = os.stat(candidate)
            except OSError:
                continue
            if not os.path.isfile(candidate):
                continue

            stamp = (st.st_mtime_ns, st.st_size)
            key = os.path.normcase(os.path.abspath(candidate))
            with self._lock:
                cached = self._cache.get(key)
                if cached is not None and cached[0] == stamp:
                    self._cache.move_to_end(key)
                    if cached[1] is not None:
                        return cached[1]
                    continue

            parsed = parse_metadata_file(candidate, fmt)
            with self._lock:
                self._cache[key] = (stamp, parsed)
                self._cache.move_to_end(key)
                while len(self._cache) > self.max_entries:
                    self._cache.popitem(last=False)

            if parsed is not None:
                return parsed
        return None

    def invalidate(self, dir_path: str) -> None:
        if not dir_path:
            return
        from .archives import InvalidArchivePathError, is_virtual_archive_path, split_virtual_path
        archive_prefix = None
        if is_virtual_archive_path(dir_path):
            try:
                archive_path, _, _ = split_virtual_path(dir_path)
                archive_prefix = os.path.normcase(os.path.abspath(archive_path)) + '::'
            except InvalidArchivePathError:
                return
        elif dir_path.lower().endswith(('.zip', '.cbz')):
            archive_prefix = os.path.normcase(os.path.abspath(dir_path)) + '::'

        with self._lock:
            if archive_prefix:
                stale = [k for k in self._cache if k.startswith(archive_prefix)]
                for k in stale:
                    self._cache.pop(k, None)
                return
            for fname, _ in METADATA_CANDIDATES:
                key = os.path.normcase(os.path.abspath(os.path.join(dir_path, fname)))
                self._cache.pop(key, None)


def _atomic_write_text(filepath: str, content: str) -> None:
    parent = os.path.dirname(os.path.abspath(filepath))
    os.makedirs(parent, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w',
            encoding='utf-8',
            newline='\n',
            dir=parent,
            prefix='.tmp_jms_meta_',
            delete=False,
        ) as handle:
            tmp_path = handle.name
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, filepath)
        tmp_path = None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _write_yaml_fallback(target_dir: str, photo, album=None) -> List[str]:
    import yaml

    now_iso = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    photo_id = _as_str(getattr(photo, 'photo_id', ''))
    photo_index = _as_int(getattr(photo, 'album_index', getattr(photo, 'index', 1)), 1)
    photo_title = _as_str(getattr(photo, 'name', ''))
    photo_page_count = len(getattr(photo, 'page_arr', None) or [])
    photo_entry = {
        'photo_id': photo_id,
        'index': photo_index,
        'title': photo_title,
        'page_count': photo_page_count,
    }

    if album is not None:
        episodes = [
            {'photo_id': _as_str(ep[0]), 'index': _as_int(ep[1], 1), 'title': _as_str(ep[2])}
            for ep in (getattr(album, 'episode_list', None) or []) if len(ep) >= 3
        ] or [dict(photo_entry)]
        data = {
            'schema_version': 1,
            'source': 'jmcomic',
            'scope': 'album',
            'album_id': _as_str(getattr(album, 'album_id', '')),
            'series_id': _as_str(getattr(album, 'series_id', '0')) or '0',
            'name': _as_str(getattr(album, 'name', '')),
            'authors': _as_str_list(getattr(album, 'authors', None)),
            'tags': _as_str_list(getattr(album, 'tags', None)),
            'works': _as_str_list(getattr(album, 'works', None)),
            'actors': _as_str_list(getattr(album, 'actors', None)),
            'description': _as_str(getattr(album, 'description', '')),
            'page_count': _as_int(getattr(album, 'page_count', 0), 0),
            'pub_date': _as_str(getattr(album, 'pub_date', '')),
            'update_date': _as_str(getattr(album, 'update_date', '')),
            'stats': {
                'likes': _as_str(getattr(album, 'likes', '')),
                'views': _as_str(getattr(album, 'views', '')),
                'comment_count': _as_int(getattr(album, 'comment_count', 0), 0),
            },
            'episodes': episodes,
            'photo': photo_entry,
            'downloaded_at': now_iso,
        }
    else:
        author = _as_str(getattr(photo, 'author', ''))
        data = {
            'schema_version': 1,
            'source': 'jmcomic',
            'scope': 'photo',
            'album_id': _as_str(getattr(photo, 'album_id', photo_id)),
            'series_id': _as_str(getattr(photo, '_series_id', '0')) or '0',
            'name': photo_title,
            'authors': [author] if author else [],
            'tags': _as_str_list(getattr(photo, 'tags', None)),
            'works': [],
            'actors': [],
            'description': '',
            'page_count': photo_page_count,
            'pub_date': '',
            'update_date': '',
            'stats': {},
            'episodes': [dict(photo_entry)],
            'photo': photo_entry,
            'downloaded_at': now_iso,
        }

    filepath = os.path.abspath(os.path.join(target_dir, 'meta_jm.yml'))
    content = yaml.dump(
        data,
        Dumper=_get_yaml_safe_dumper(),
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        indent=2,
    )
    _atomic_write_text(filepath, content)
    return [filepath]


def _fetch_album_and_photo(client, jm_id: str):
    """按 JM ID 拉取 (album, photo)。先尝试本子详情，失败时回退单章详情。"""
    album = None
    photo = None
    try:
        album = client.get_album_detail(jm_id)
    except Exception:
        album = None

    if album is not None:
        matched = None
        for idx in range(len(album)):
            ep = album[idx]
            if str(ep.photo_id) == str(jm_id):
                matched = ep
                break
        photo = matched if matched is not None else album[0]
        return album, photo

    photo = client.get_photo_detail(jm_id, fetch_album=True)
    album = getattr(photo, 'from_album', None)
    return album, photo


_ALLOWED_BACKFILL_TARGETS = ('jms', 'comicinfo', 'calibre')


def _normalize_backfill_targets(targets: Any) -> List[str]:
    if targets is None:
        return ['jms']
    if isinstance(targets, str):
        raw_items = [targets]
    elif isinstance(targets, (list, tuple)):
        raw_items = list(targets)
    else:
        raise ValueError('targets 须为目标名称字符串或非空列表')

    normalized: List[str] = []
    seen = set()
    for item in raw_items:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f'无效的目标名称: {item!r}')
        key = item.strip().lower()
        if key not in _ALLOWED_BACKFILL_TARGETS:
            raise ValueError(f'不支持的元数据目标: {item!r}，可选: {", ".join(_ALLOWED_BACKFILL_TARGETS)}')
        if key not in seen:
            seen.add(key)
            normalized.append(key)
    if not normalized:
        raise ValueError('targets 不能为空，至少指定一个目标（jms / comicinfo / calibre）')
    return normalized


def backfill_dir_metadata(
    dir_path: str,
    jm_id: Optional[str] = None,
    jm_option=None,
    targets: Any = None,
    overwrite: bool = True,
    client=None,
    metadata_store: Optional[MetadataStore] = None,
) -> Dict[str, Any]:
    """为单个本地漫画目录拉取 JM 元数据并落盘。"""
    from .archives import ARCHIVE_READONLY_ERROR, is_archive_file, is_virtual_archive_path
    if is_virtual_archive_path(dir_path) or is_archive_file(dir_path):
        raise ValueError(ARCHIVE_READONLY_ERROR)

    abs_dir = os.path.abspath(dir_path)
    if not os.path.isdir(abs_dir):
        raise FileNotFoundError(f'目录不存在: {abs_dir}')

    store = metadata_store or MetadataStore()
    if not overwrite and store.find_metadata_files(abs_dir):
        existing = attach_episode_local_paths(
            store.read_dir_metadata(abs_dir),
            abs_dir,
            metadata_store=store,
        )
        return {
            'status': 'skipped',
            'reason': 'exists',
            'path': abs_dir,
            'jm_id': existing.get('album_id', '') if existing else '',
            'written': [],
            'metadata': existing,
            'summary': summarize_metadata(existing, dirname=os.path.basename(abs_dir)),
        }

    resolved_id = _as_str(jm_id)
    if resolved_id.lower().startswith('jm'):
        resolved_id = resolved_id[2:].strip()
    if not resolved_id:
        resolved_id = infer_jm_id_from_dirname(os.path.basename(abs_dir)) or ''
    if not resolved_id or not resolved_id.isdigit():
        raise ValueError('无法从目录名识别有效的 JM ID，请手动输入纯数字 ID')

    if client is None:
        import jmcomic
        op = jm_option if jm_option is not None else jmcomic.JmOption.default()
        client = op.build_jm_client()

    targets_list = _normalize_backfill_targets(targets)
    album, photo = _fetch_album_and_photo(client, resolved_id)

    written: List[str]
    try:
        import jmcomic
        writer = getattr(jmcomic, 'write_photo_metadata_files', None)
    except ImportError:
        writer = None

    if writer is not None:
        written = writer(
            target_dir=abs_dir,
            photo=photo,
            album=album,
            targets=targets_list,
        )
    else:
        if targets_list != ['jms']:
            unsupported = ', '.join(t for t in targets_list if t != 'jms')
            raise ValueError(f'当前 jmcomic 版本不支持导出 {unsupported} 元数据，请升级 jmcomic 后重试')
        written = _write_yaml_fallback(abs_dir, photo=photo, album=album)

    store.invalidate(abs_dir)
    meta = attach_episode_local_paths(
        store.read_dir_metadata(abs_dir),
        abs_dir,
        metadata_store=store,
    )
    return {
        'status': 'ok',
        'path': abs_dir,
        'jm_id': resolved_id,
        'written': written,
        'metadata': meta,
        'summary': summarize_metadata(meta, dirname=os.path.basename(abs_dir)),
    }


def _is_image_filename(name: str) -> bool:
    if '.' not in name:
        return False
    ext = name.rsplit('.', 1)[-1].lower()
    return ext in ('jpg', 'jpeg', 'png', 'gif', 'bmp', 'tiff', 'webp', 'avif')


def discover_comic_dirs(root_dir: str, recursive: bool = True) -> List[str]:
    """扫描包含图片文件的漫画目录（按路径自然排序）。"""
    abs_root = os.path.abspath(root_dir)
    if not os.path.isdir(abs_root):
        raise FileNotFoundError(f'目录不存在: {abs_root}')

    results: List[str] = []
    if not recursive:
        candidates = [abs_root]
        for name in sorted(os.listdir(abs_root)):
            if name.startswith('.'):
                continue
            sub = os.path.join(abs_root, name)
            if os.path.isdir(sub):
                candidates.append(sub)
        for d in candidates:
            try:
                if any(_is_image_filename(f) and os.path.isfile(os.path.join(d, f)) for f in os.listdir(d)):
                    results.append(d)
            except OSError:
                continue
        return results

    for current, dirs, files in os.walk(abs_root):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
        if any(_is_image_filename(f) for f in files):
            results.append(os.path.abspath(current))
    return results


def backfill_tree_metadata(
    root_dir: str,
    recursive: bool = True,
    overwrite: bool = False,
    dry_run: bool = False,
    targets: Any = None,
    jm_option=None,
    client=None,
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    metadata_store: Optional[MetadataStore] = None,
) -> Dict[str, Any]:
    """批量扫描目录树，为存量漫画目录提取 JM ID 并补写元数据。"""
    from .archives import ARCHIVE_READONLY_ERROR, is_archive_file, is_virtual_archive_path
    if is_virtual_archive_path(root_dir) or is_archive_file(root_dir):
        raise ValueError(ARCHIVE_READONLY_ERROR)

    store = metadata_store or MetadataStore()
    comic_dirs = discover_comic_dirs(root_dir, recursive=recursive)
    targets_list = _normalize_backfill_targets(targets)

    abs_root = os.path.abspath(root_dir)
    report: Dict[str, Any] = {
        'root': abs_root,
        'total_dirs': len(comic_dirs),
        'dry_run': bool(dry_run),
        'planned': [],
        'succeeded': [],
        'skipped_exists': [],
        'skipped_no_id': [],
        'no_id_dirs': [],
        'failed': [],
    }

    shared_client = client
    for comic_dir in comic_dirs:
        if not overwrite and store.find_metadata_files(comic_dir):
            item = {'path': comic_dir, 'status': 'skipped_exists'}
            report['skipped_exists'].append(item)
            if on_progress:
                on_progress(item)
            continue

        jm_id = infer_jm_id_from_dirname(os.path.basename(comic_dir))
        if not jm_id:
            rel_label = os.path.relpath(comic_dir, abs_root).replace('\\', '/')
            if rel_label in ('.', ''):
                rel_label = os.path.basename(comic_dir)
            item = {'path': comic_dir, 'status': 'skipped_no_id'}
            report['skipped_no_id'].append(item)
            report['no_id_dirs'].append(rel_label)
            if on_progress:
                on_progress(item)
            continue

        if dry_run:
            item = {'path': comic_dir, 'jm_id': jm_id, 'status': 'planned'}
            report['planned'].append(item)
            if on_progress:
                on_progress(item)
            continue

        if shared_client is None:
            import jmcomic
            op = jm_option if jm_option is not None else jmcomic.JmOption.default()
            shared_client = op.build_jm_client()

        try:
            res = backfill_dir_metadata(
                comic_dir,
                jm_id=jm_id,
                jm_option=jm_option,
                targets=targets_list,
                overwrite=overwrite,
                client=shared_client,
                metadata_store=store,
            )
            item = {'path': comic_dir, 'jm_id': jm_id, 'status': 'ok', 'written': res['written']}
            report['succeeded'].append(item)
            if on_progress:
                on_progress(item)
        except Exception as e:
            item = {'path': comic_dir, 'jm_id': jm_id, 'status': 'failed', 'error': str(e)}
            report['failed'].append(item)
            if on_progress:
                on_progress(item)

    return report
