from urllib.parse import quote
import os
import time
import re

from . import common
from .archives import (
    ArchiveError,
    InvalidArchivePathError,
    archive_manager,
    is_archive_extension,
    is_archive_file,
    is_virtual_archive_path,
    join_virtual_path,
    parse_archive_path,
    split_virtual_path,
)
from .metadata import MetadataStore, infer_jm_id_from_dirname, summarize_metadata


class FileManager:
    def __init__(self, default_path, current_path, metadata_store=None):
        self.default_path = default_path
        self.current_path = current_path
        self.metadata_store = metadata_store or MetadataStore()

    @property
    def DRIVERS_LIST(self):
        # 判断如果是windows系统
        if os.name == 'nt':
            from .driver import get_winDriver
            return get_winDriver()
        else:
            from .driver import is_android, get_android_drivers
            return get_android_drivers() if is_android() else ['/']

    @staticmethod
    def _entry_basename(path: str) -> str:
        if not path:
            return ''
        if is_virtual_archive_path(path):
            try:
                archive_path, inner_path, _ = split_virtual_path(path)
            except InvalidArchivePathError:
                return common.of_file_name(path)
            if inner_path:
                return inner_path.rsplit('/', 1)[-1]
            return common.of_file_name(archive_path)
        return common.of_file_name(path)

    def _ordered_image_files(self, directory):
        try:
            parsed = parse_archive_path(directory)
        except InvalidArchivePathError:
            return []
        if parsed is not None:
            archive_path, inner_path = parsed
            try:
                if archive_manager.is_locked(archive_path):
                    return []
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return []
            entries = [
                e for e in index.children_files.get(inner_path, ())
                if self.is_image_file(e.name)
            ]
            entries.sort(key=lambda e: self.image_sort_key(e.name))
            return [join_virtual_path(archive_path, e.inner_path) for e in entries]

        files = (f for f in self.files_of_dir_safe(directory) if self.is_image_file(f))
        return sorted(files, key=lambda f: self.image_sort_key(common.of_file_name(f)))

    def album_page_paths(self, directory):
        """Native paths in reader order, without constructing per-page URLs."""
        ordered = self._ordered_image_files(directory)
        try:
            if parse_archive_path(directory) is not None:
                return ordered
        except InvalidArchivePathError:
            return []
        return [os.path.join(directory, common.of_file_name(f)) for f in ordered]

    def get_jm_view_images(self, path):
        images = []
        for f in self._ordered_image_files(path):
            quoted_f = quote(f)
            name = self._entry_basename(f)
            images.append({
                'filename': name,
                'data_original': f'/view_file?path={quoted_f}',
                'data_thumb': f'/api/thumb?path={quoted_f}',
            })

        return images

    _CHAPTER_DIR_RE = re.compile(
        r'(?:第\s*\d+\s*[话話章回卷册集节篇]|'
        r'(?:^|[\s_\-\[\(【])(?:ch|chap|chapter|ep|episode|vol|volume|part)\s*[._\-]?\s*\d+(?:$|[\s_\-\]\)】\D]))',
        re.IGNORECASE,
    )

    @staticmethod
    def natural_sort_key(name: str):
        return [
            (0, int(text)) if text.isdigit() else (1, text.lower())
            for text in re.split(r'(\d+)', name or '')
        ]

    @staticmethod
    def image_sort_key(filename):
        """Shared by the reader and the bounded discovery preview."""
        stem, ext = os.path.splitext(filename)
        stem_parts = [int(text) if text.isdigit() else text.lower()
                      for text in re.split(r'(\d+)', stem)]
        return (stem_parts, ext.lower())

    METADATA_FILENAMES = frozenset({
        'comicinfo.xml',
        'meta_jm.yml',
        'meta_jm.json',
        'metadata.json',
        'metadata.opf',
    })

    @staticmethod
    def is_image_file(filename):
        if not isinstance(filename, str) or not filename:
            return False
        base = filename.rsplit('::', 1)[-1] if '::' in filename else filename
        base = base.rsplit('/', 1)[-1].rsplit('\\', 1)[-1]
        if '.' not in base:
            return False
        file_extension = base.rsplit('.', 1)[-1].lower()
        image_extensions = ('jpg', 'jpeg', 'png', 'gif', 'bmp', 'tiff', 'webp', 'avif')
        return file_extension in image_extensions

    @classmethod
    def is_metadata_file(cls, filename):
        if not isinstance(filename, str) or not filename:
            return False
        base = filename.rsplit('::', 1)[-1] if '::' in filename else filename
        base = base.rsplit('/', 1)[-1].rsplit('\\', 1)[-1]
        return base.strip().lower() in cls.METADATA_FILENAMES

    @staticmethod
    def _classify_dir_taxonomy(jm_view, chapter_count, first_readable_path, cover_thumb, has_meta=False):
        if jm_view:
            return ('comic_dir' if has_meta else 'folder'), ('comic' if cover_thumb else 'none')
        if (chapter_count and chapter_count > 0) or bool(first_readable_path):
            return 'series_dir', ('comic' if cover_thumb else 'none')
        return 'folder', 'none'

    def _dir_direct_size_bytes(self, dirpath: str) -> int:
        """单层目录直接文件体积字节总和（Windows scandir 零额外系统调用）。"""
        total = 0
        try:
            with os.scandir(dirpath) as entries:
                for entry in entries:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            return 0
        return total

    def _dir_direct_size_str(self, dirpath: str) -> str:
        """单层含图目录直接文件体积之和（Windows scandir 零额外系统调用）。"""
        total = self._dir_direct_size_bytes(dirpath)
        return self.file_size_format(total, 'file') if total > 0 else ''

    @classmethod
    def _classify_file_taxonomy(cls, filename, has_thumb=False):
        if cls.is_image_file(filename):
            return 'image', ('image' if has_thumb else 'none')
        from .windows_thumbnail import is_video_file
        if is_video_file(filename):
            return 'video', ('video' if has_thumb else 'none')
        if cls.is_metadata_file(filename):
            return 'metadata', 'none'
        return 'file', 'none'

    @staticmethod
    def files_of_dir_safe(dir_path):
        try:
            parsed = parse_archive_path(dir_path)
        except InvalidArchivePathError:
            return []
        if parsed is not None:
            archive_path, inner_path = parsed
            try:
                if archive_manager.is_locked(archive_path):
                    return []
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return []
            if inner_path not in index.dirs:
                return []
            child_dirs = [join_virtual_path(archive_path, d) for d in index.children_dirs.get(inner_path, ())]
            child_files = [
                join_virtual_path(archive_path, e.inner_path)
                for e in index.children_files.get(inner_path, ())
            ]
            return child_dirs + child_files
        try:
            return common.files_of_dir(dir_path)
        except OSError:
            return []

    def check_dir_can_open_jm_view(self, dirpath):
        try:
            parsed = parse_archive_path(dirpath)
        except InvalidArchivePathError:
            return False
        if parsed is not None:
            archive_path, inner_path = parsed
            try:
                if archive_manager.is_locked(archive_path):
                    return False
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return False
            return any(self.is_image_file(e.name) for e in index.children_files.get(inner_path, ()))
        return any(f for f in self.files_of_dir_safe(dirpath) if self.is_image_file(f))

    def count_dir_images(self, dirpath):
        try:
            parsed = parse_archive_path(dirpath)
        except InvalidArchivePathError:
            return 0
        if parsed is not None:
            archive_path, inner_path = parsed
            try:
                if archive_manager.is_locked(archive_path):
                    return 0
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return 0
            return sum(1 for e in index.children_files.get(inner_path, ()) if self.is_image_file(e.name))
        return sum(1 for f in self.files_of_dir_safe(dirpath) if self.is_image_file(f))

    def find_first_readable_archive_dir(self, archive_path: str, inner_dir: str = '') -> str:
        """在已解锁压缩包内按自然顺序找到首个含图片的虚拟目录路径。"""
        try:
            if archive_manager.is_locked(archive_path):
                return ''
            index = archive_manager.get_index(archive_path)
        except ArchiveError:
            return ''
        if inner_dir not in index.dirs:
            return ''
        if any(self.is_image_file(e.name) for e in index.children_files.get(inner_dir, ())):
            return join_virtual_path(archive_path, inner_dir)

        child_dirs = sorted(
            index.children_dirs.get(inner_dir, ()),
            key=lambda d: (self.natural_sort_key(d.rsplit('/', 1)[-1]), d.lower()),
        )
        for child in child_dirs:
            found = self.find_first_readable_archive_dir(archive_path, child)
            if found:
                return found
        return ''

    def _list_readable_child_dirs(self, dirpath):
        """返回直接子目录中含图片的章节目录列表（按名称自然升序）。"""
        try:
            parsed = parse_archive_path(dirpath)
        except InvalidArchivePathError:
            return []
        if parsed is not None:
            archive_path, inner_path = parsed
            try:
                if archive_manager.is_locked(archive_path):
                    return []
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return []
            readable = []
            for child_inner in index.children_dirs.get(inner_path, ()):
                sub_name = child_inner.rsplit('/', 1)[-1]
                if any(self.is_image_file(e.name) for e in index.children_files.get(child_inner, ())):
                    readable.append((sub_name, join_virtual_path(archive_path, child_inner)))
            readable.sort(key=lambda pair: (self.natural_sort_key(pair[0]), pair[0].lower()))
            return [entry for _, entry in readable]

        readable = []
        for entry in self.files_of_dir_safe(dirpath):
            sub_name = common.of_file_name(entry)
            if not sub_name or sub_name.startswith('.'):
                continue
            if os.path.isdir(entry) and self.check_dir_can_open_jm_view(entry):
                readable.append((sub_name, entry))
        readable.sort(key=lambda pair: (self.natural_sort_key(pair[0]), pair[0].lower()))
        return [entry for _, entry in readable]

    def _resolve_archive_password_flags(
        self,
        archive_path: str,
        is_encrypted: bool,
        pwd_status_cache: dict | None = None,
    ) -> tuple[bool, bool]:
        if not is_encrypted:
            return False, False
        cache_key = os.path.normcase(os.path.abspath(archive_path))
        if pwd_status_cache is not None and cache_key in pwd_status_cache:
            return pwd_status_cache[cache_key]
        status = archive_manager.get_password_status(archive_path, is_encrypted=True)
        if pwd_status_cache is not None:
            pwd_status_cache[cache_key] = status
        return status

    def _build_virtual_archive_item_info(self, file_path, pwd_status_cache=None):
        try:
            archive_path, inner_path, _ = split_virtual_path(file_path)
            index = archive_manager.get_index(archive_path)
        except ArchiveError:
            return None

        archive_ext = os.path.splitext(archive_path)[1].lstrip('.').upper() or 'ZIP'
        quoted_path = quote(file_path)
        has_password, has_remembered_password = self._resolve_archive_password_flags(
            archive_path, index.is_encrypted, pwd_status_cache
        )

        if inner_path in index.dirs:
            name = inner_path.rsplit('/', 1)[-1] if inner_path else os.path.basename(archive_path)
            mtime_raw = index.dir_mtime.get(inner_path, index.mtime_ns / 1e9)
            time_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mtime_raw))
            imgs = self.get_jm_view_images(file_path)
            jm_view = bool(imgs)
            local_image_count = len(imgs)
            first_img_url = imgs[0] if imgs else ''
            cover_thumb = imgs[0]['data_thumb'] if imgs else ''
            first_readable_path = ''
            first_readable_quoted_path = ''
            chapter_count = 0
            if not jm_view:
                readable_children = self._list_readable_child_dirs(file_path)
                if readable_children:
                    chapter_count = len(readable_children)
                    first_readable_path = readable_children[0]
                else:
                    first_readable_path = self.find_first_readable_archive_dir(archive_path, inner_path)
                if first_readable_path:
                    first_readable_quoted_path = quote(first_readable_path)
                    first_imgs = self.get_jm_view_images(first_readable_path)
                    if first_imgs:
                        cover_thumb = first_imgs[0]['data_thumb']
            meta_summary = summarize_metadata(
                self.metadata_store.read_dir_metadata(file_path),
                dirname=name,
                local_image_count=local_image_count,
            )
            inferred_jm_id = infer_jm_id_from_dirname(name) if (jm_view and meta_summary is None) else None
            item_kind, cover_kind = self._classify_dir_taxonomy(
                jm_view, chapter_count, first_readable_path, cover_thumb, has_meta=bool(meta_summary)
            )
            vdir_bytes = sum(e.size for e in index.children_files.get(inner_path, ()))
            if vdir_bytes == 0 and chapter_count > 0:
                for sub_name in index.children_dirs.get(inner_path, ())[:64]:
                    sub_inner = f'{inner_path}/{sub_name}' if inner_path else sub_name
                    vdir_bytes += sum(e.size for e in index.children_files.get(sub_inner, ()))
            content_size = self.file_size_format(vdir_bytes, 'file') if vdir_bytes > 0 else ''
            return {
                'name': name,
                'path': file_path,
                'quoted_path': quoted_path,
                'href': f'/?path={quoted_path}',
                'download_href': '',
                'size': '<DIR>',
                'content_size': content_size,
                'ctime': time_str,
                'mtime': mtime_raw,
                'type': 'dir',
                'target_type': 'dir',
                'item_kind': item_kind,
                'cover_kind': cover_kind,
                'shortcut_target_kind': '',
                'is_link': False,
                'link_broken': False,
                'link_path': '',
                'manage_quoted_path': quoted_path,
                'target_path': '',
                'jm_view': jm_view,
                'first_img_url': first_img_url,
                'local_image_count': local_image_count,
                'cover_thumb': cover_thumb,
                'first_readable_path': first_readable_path,
                'first_readable_quoted_path': first_readable_quoted_path,
                'chapter_count': chapter_count,
                'meta': meta_summary,
                'inferred_jm_id': inferred_jm_id,
                'is_archive': True,
                'is_archive_entry': True,
                'is_read_only': True,
                'archive_format': archive_ext,
                'archive_path': archive_path,
                'archive_encrypted': index.is_encrypted,
                'archive_is_encrypted': bool(index.is_encrypted),
                'archive_locked': False,
                'archive_has_password': has_password,
                'archive_has_remembered_password': has_remembered_password,
            }

        entry = index.entries_by_path.get(inner_path)
        if entry is None:
            return None

        time_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(entry.mtime))
        parent_virtual = join_virtual_path(archive_path, entry.parent_dir)
        jm_view = self.check_dir_can_open_jm_view(parent_virtual)
        first_img_url = ''
        if self.is_image_file(entry.name):
            first_img_url = {
                'filename': entry.name,
                'data_original': f'/view_file?path={quoted_path}',
                'data_thumb': f'/api/thumb?path={quoted_path}',
                'index': None,
            }
        item_kind, cover_kind = self._classify_file_taxonomy(entry.name, has_thumb=bool(first_img_url))
        file_size = self.file_size_format(entry.size, 'file')
        return {
            'name': entry.name,
            'path': file_path,
            'quoted_path': quoted_path,
            'href': f'/view_file?path={quoted_path}',
            'download_href': f'/view_file?path={quoted_path}',
            'size': file_size,
            'content_size': file_size,
            'ctime': time_str,
            'mtime': entry.mtime,
            'type': 'file',
            'target_type': 'file',
            'item_kind': item_kind,
            'cover_kind': cover_kind,
            'shortcut_target_kind': '',
            'is_link': False,
            'link_broken': False,
            'link_path': '',
            'manage_quoted_path': quoted_path,
            'target_path': '',
            'jm_view': jm_view,
            'first_img_url': first_img_url,
            'local_image_count': 0,
            'cover_thumb': '',
            'first_readable_path': '',
            'first_readable_quoted_path': '',
            'chapter_count': 0,
            'meta': None,
            'inferred_jm_id': None,
            'is_archive': True,
            'is_archive_entry': True,
            'is_read_only': True,
            'archive_format': archive_ext,
            'archive_path': archive_path,
            'archive_encrypted': index.is_encrypted,
            'archive_is_encrypted': bool(index.is_encrypted),
            'archive_locked': False,
            'archive_has_password': has_password,
            'archive_has_remembered_password': has_remembered_password,
        }

    def _build_archive_file_info(self, file_path, dtype='', pwd_status_cache=None):
        try:
            index = archive_manager.get_index(file_path)
            raw_size = os.path.getsize(file_path)
            mtime_raw = os.path.getmtime(file_path)
        except (ArchiveError, OSError):
            return None

        archive_abs = index.archive_path
        name = common.of_file_name(archive_abs)
        stem = os.path.splitext(name)[0]
        archive_ext = os.path.splitext(name)[1].lstrip('.').upper() or 'ZIP'
        time_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mtime_raw))
        size = dtype if dtype != '' else self.file_size_format(raw_size, 'file')
        quoted_path = quote(archive_abs)
        quoted_name = quote(name)
        dir_path = os.path.dirname(archive_abs).replace('\\', '/')
        quoted_dir = quote(dir_path)

        locked = archive_manager.is_locked(archive_abs)
        jm_view = False
        first_img_url = ''
        local_image_count = 0
        cover_thumb = ''
        first_readable_path = ''
        first_readable_quoted_path = ''
        chapter_count = 0
        meta_summary = None
        inferred_jm_id = None

        if not locked:
            imgs = self.get_jm_view_images(archive_abs)
            if imgs:
                jm_view = True
                local_image_count = len(imgs)
                first_img_url = imgs[0]
                cover_thumb = imgs[0]['data_thumb']
            else:
                readable_children = self._list_readable_child_dirs(archive_abs)
                if readable_children:
                    chapter_count = len(readable_children)
                    first_readable_path = readable_children[0]
                else:
                    first_readable_path = self.find_first_readable_archive_dir(archive_abs, '')
                if first_readable_path:
                    first_readable_quoted_path = quote(first_readable_path)
                    first_imgs = self.get_jm_view_images(first_readable_path)
                    if first_imgs:
                        cover_thumb = first_imgs[0]['data_thumb']

            raw_meta = self.metadata_store.read_dir_metadata(archive_abs)
            if raw_meta is None and first_readable_path and len(index.children_dirs.get('', ())) == 1:
                raw_meta = self.metadata_store.read_dir_metadata(first_readable_path)
            meta_summary = summarize_metadata(
                raw_meta,
                dirname=stem,
                local_image_count=local_image_count,
            )
            if meta_summary is None:
                inferred_jm_id = infer_jm_id_from_dirname(stem)
        else:
            inferred_jm_id = infer_jm_id_from_dirname(stem)

        has_password, has_remembered_password = self._resolve_archive_password_flags(
            archive_abs, index.is_encrypted, pwd_status_cache
        )
        item_kind = 'archive_encrypted' if locked else 'archive'
        cover_kind = 'none' if locked else ('comic' if cover_thumb else 'none')
        return {
            'name': name,
            'path': archive_abs,
            'quoted_path': quoted_path,
            'href': f'/?path={quoted_path}',
            'download_href': f'/download_file/{quoted_name}?dir={quoted_dir}&download=1',
            'size': size,
            'content_size': size if size not in ('<DIR>', 'Link') else '',
            'ctime': time_str,
            'mtime': mtime_raw,
            'type': 'dir',
            'target_type': 'dir',
            'item_kind': item_kind,
            'cover_kind': cover_kind,
            'shortcut_target_kind': '',
            'is_link': False,
            'link_broken': False,
            'link_path': '',
            'manage_quoted_path': quoted_path,
            'target_path': '',
            'jm_view': jm_view,
            'first_img_url': first_img_url,
            'local_image_count': local_image_count,
            'cover_thumb': cover_thumb,
            'first_readable_path': first_readable_path,
            'first_readable_quoted_path': first_readable_quoted_path,
            'chapter_count': chapter_count,
            'meta': meta_summary,
            'inferred_jm_id': inferred_jm_id,
            'is_archive': True,
            'is_archive_entry': False,
            'is_read_only': False,
            'archive_format': archive_ext,
            'archive_path': archive_abs,
            'archive_encrypted': index.is_encrypted,
            'archive_is_encrypted': bool(index.is_encrypted),
            'archive_locked': locked,
            'archive_has_password': has_password,
            'archive_has_remembered_password': has_remembered_password,
        }

    def build_one_path_info(self, file_path, dtype='', visited_links=None, pwd_status_cache=None):
        if is_virtual_archive_path(file_path):
            return self._build_virtual_archive_item_info(file_path, pwd_status_cache=pwd_status_cache)

        if is_archive_file(file_path):
            archive_info = self._build_archive_file_info(file_path, dtype=dtype, pwd_status_cache=pwd_status_cache)
            if archive_info is not None:
                return archive_info

        jm_view, the_type = self.get_file_type(file_path)

        name = common.of_file_name(file_path)

        try:
            size = os.path.getsize(file_path)
        except OSError:
            return

        size = dtype if dtype != '' else self.file_size_format(size, the_type)

        try:
            mtime_raw = os.path.getmtime(file_path)
            mtime_local = time.localtime(mtime_raw)
            time_str = time.strftime("%Y-%m-%d %H:%M:%S", mtime_local)
        except OSError:
            return

        if name.lower().endswith('.lnk'):
            target_path = self.get_target_path(file_path)
            quoted_link_path = quote(file_path)
            visited_links = set() if visited_links is None else set(visited_links)
            normalized_link_path = os.path.abspath(file_path)
            visited_links.add(normalized_link_path)

            target_is_cycle = (
                target_path and os.path.abspath(target_path) in visited_links
            )
            if target_path and not target_is_cycle and os.path.exists(target_path):
                target_info = self.build_one_path_info(
                    target_path, 'Link', visited_links, pwd_status_cache=pwd_status_cache
                )
                if target_info and not target_info.get('link_broken'):
                    target_kind = target_info.get('item_kind', 'file')
                    target_info.update({
                        'name': name,
                        'is_link': True,
                        'link_broken': False,
                        'link_path': file_path,
                        'manage_quoted_path': quoted_link_path,
                        'target_path': target_path,
                        'target_type': target_info['type'],
                        'shortcut_target_kind': target_kind,
                        'ctime': time_str,
                        'mtime': mtime_raw,
                    })
                    return target_info

            return {
                'name': name,
                'path': file_path,
                'quoted_path': quoted_link_path,
                'manage_quoted_path': quoted_link_path,
                'href': 'javascript:void(0)',
                'download_href': '',
                'size': 'Link',
                'content_size': '',
                'ctime': time_str,
                'mtime': mtime_raw,
                'type': 'file',
                'target_type': 'missing',
                'item_kind': 'file',
                'cover_kind': 'none',
                'shortcut_target_kind': 'missing',
                'is_link': True,
                'link_broken': True,
                'link_path': file_path,
                'target_path': (
                    '检测到循环链接' if target_is_cycle
                    else target_path or '无法解析目标'
                ),
                'jm_view': False,
                'first_img_url': '',
                'local_image_count': 0,
                'cover_thumb': '',
                'first_readable_path': '',
                'first_readable_quoted_path': '',
                'chapter_count': 0,
                'meta': None,
                'inferred_jm_id': None,
                'is_archive': False,
                'is_archive_entry': False,
                'is_read_only': False,
                'archive_format': '',
                'archive_path': '',
                'archive_encrypted': False,
                'archive_is_encrypted': False,
                'archive_locked': False,
                'archive_has_password': False,
                'archive_has_remembered_password': False,
            }

        quoted_path = quote(file_path)
        quoted_name = quote(name)

        first_img_url = ''
        meta_summary = None
        inferred_jm_id = None
        local_image_count = 0
        cover_thumb = ''
        first_readable_path = ''
        first_readable_quoted_path = ''
        chapter_count = 0
        content_size = ''
        if jm_view and the_type == 'dir':
            imgs = self.get_jm_view_images(file_path)
            local_image_count = len(imgs)
            if imgs:
                first_img_url = imgs[0]
                cover_thumb = imgs[0]['data_thumb']
            content_size = self._dir_direct_size_str(file_path)
            meta_summary = summarize_metadata(
                self.metadata_store.read_dir_metadata(file_path),
                dirname=name,
                local_image_count=local_image_count,
            )
            if meta_summary is None:
                inferred_jm_id = infer_jm_id_from_dirname(name)
        elif the_type == 'dir':
            readable_children = self._list_readable_child_dirs(file_path)
            if readable_children:
                chapter_count = len(readable_children)
                first_readable_path = readable_children[0]
                first_readable_quoted_path = quote(first_readable_path)
                first_imgs = self.get_jm_view_images(first_readable_path)
                if first_imgs:
                    cover_thumb = first_imgs[0]['data_thumb']
                series_bytes = self._dir_direct_size_bytes(file_path)
                for child_dir in readable_children[:64]:
                    series_bytes += self._dir_direct_size_bytes(child_dir)
                if series_bytes > 0:
                    content_size = self.file_size_format(series_bytes, 'file')
            else:
                content_size = self._dir_direct_size_str(file_path)
            meta_summary = summarize_metadata(
                self.metadata_store.read_dir_metadata(file_path),
                dirname=name,
            )
        elif the_type == 'file' and self.is_image_file(name):
            first_img_url = {
                'filename': name,
                'data_original': f'/view_file?path={quoted_path}',
                'data_thumb': f'/api/thumb?path={quoted_path}',
                'index': None
            }
        elif the_type == 'file':
            from .windows_thumbnail import is_video_file
            if is_video_file(name):
                first_img_url = {
                    'filename': name,
                    'data_thumb': f'/api/thumb?path={quoted_path}&source=system',
                    'thumbnail_source': 'system',
                    'index': None,
                }

        # 针对文件类型，提前计算其所在的父文件夹目录并 quote，供后端精确下载使用
        dir_path = os.path.dirname(file_path).replace('\\', '/')
        quoted_dir = quote(dir_path)

        if the_type == 'dir':
            item_kind, cover_kind = self._classify_dir_taxonomy(
                jm_view, chapter_count, first_readable_path, cover_thumb, has_meta=bool(meta_summary)
            )
        else:
            item_kind, cover_kind = self._classify_file_taxonomy(name, has_thumb=bool(first_img_url))
            content_size = size if size not in ('<DIR>', 'Link') else ''

        return {
            "name": name,
            'path': file_path,
            'quoted_path': quoted_path,
            'href': f'/?path={quoted_path}' if the_type == 'dir' else f'/download_file/{quoted_name}?dir={quoted_dir}',
            'download_href': '' if the_type == 'dir' else f'/download_file/{quoted_name}?dir={quoted_dir}&download=1',
            "size": size,
            "content_size": content_size,
            "ctime": time_str,
            "mtime": mtime_raw,
            "type": the_type,
            'target_type': the_type,
            'item_kind': item_kind,
            'cover_kind': cover_kind,
            'shortcut_target_kind': '',
            'is_link': False,
            'link_broken': False,
            'link_path': '',
            'manage_quoted_path': quoted_path,
            'target_path': '',
            'jm_view': jm_view,
            'first_img_url': first_img_url,
            'local_image_count': local_image_count,
            'cover_thumb': cover_thumb,
            'first_readable_path': first_readable_path,
            'first_readable_quoted_path': first_readable_quoted_path,
            'chapter_count': chapter_count,
            'meta': meta_summary,
            'inferred_jm_id': inferred_jm_id,
            'is_archive': False,
            'is_archive_entry': False,
            'is_read_only': False,
            'archive_format': '',
            'archive_path': '',
            'archive_encrypted': False,
            'archive_is_encrypted': False,
            'archive_locked': False,
            'archive_has_password': False,
            'archive_has_remembered_password': False,
        }

    def detect_default_sort(self, path, files=None):
        """
        判断目录默认排序：
        - 含图片的漫画目录，或包含章节子目录的多话合集目录 -> ('name', 'asc')
        - 通用顶层书架/混合目录 -> ('date', 'desc')
        """
        if self.check_dir_can_open_jm_view(path):
            return 'name', 'asc'

        items = files if files is not None else list(
            filter(bool, map(self.build_one_path_info, self.files_of_dir_safe(path)))
        )
        dir_items = [f for f in items if f.get('type') == 'dir']
        image_dirs = [f for f in dir_items if f.get('jm_view')]
        other_dirs = [f for f in dir_items if not f.get('jm_view')]
        if not image_dirs or other_dirs:
            return 'date', 'desc'

        album_ids = {
            f['meta']['album_id']
            for f in image_dirs
            if isinstance(f.get('meta'), dict) and f['meta'].get('album_id')
        }
        inferred_ids = {
            f['inferred_jm_id']
            for f in image_dirs
            if f.get('inferred_jm_id')
        }
        if len(album_ids) > 1 or len(album_ids | inferred_ids) > 1:
            return 'date', 'desc'

        has_multi_ep_meta = any(
            isinstance(f.get('meta'), dict) and (f['meta'].get('episode_count') or 0) > 1
            for f in image_dirs
        )
        if has_multi_ep_meta and len(album_ids) <= 1:
            return 'name', 'asc'

        chapter_named_count = sum(
            1 for f in image_dirs if self._CHAPTER_DIR_RE.search(f.get('name', ''))
        )
        if len(image_dirs) >= 2 and chapter_named_count >= (len(image_dirs) + 1) // 2:
            return 'name', 'asc'

        is_default_root = (
            not is_virtual_archive_path(path)
            and os.path.normcase(os.path.abspath(path))
            == os.path.normcase(os.path.abspath(self.default_path))
        )
        if not is_default_root and len(image_dirs) >= 2 and not inferred_ids and len(album_ids) <= 1:
            return 'name', 'asc'

        return 'date', 'desc'

    def get_files_data_with_sort(self, path, update_current=True):
        pwd_status_cache = {}
        files = [
            info for info in (
                self.build_one_path_info(entry, pwd_status_cache=pwd_status_cache)
                for entry in self.files_of_dir_safe(path)
            )
            if info
        ]
        if update_current:
            self.current_path = path
        sort_field, sort_dir = self.detect_default_sort(path, files)
        files = self.sort_files(files, sort_field=sort_field, sort_dir=sort_dir)
        return files, sort_field, sort_dir

    def get_files_data(self, path, update_current=True):
        files, _, _ = self.get_files_data_with_sort(path, update_current=update_current)
        return files

    def sort_files(self, files: list, sort_field: str = 'date', sort_dir: str = 'desc'):
        if sort_field == 'name':
            reverse = (sort_dir == 'desc')

            def item_name_key(item):
                name = item.get('name', '')
                if item.get('type') == 'file':
                    stem, ext = os.path.splitext(name)
                    return (self.natural_sort_key(stem), ext.lower(), name.lower())
                return (self.natural_sort_key(name), '', name.lower())

            jm_dirs = []
            other_dirs = []
            other_files = []
            for f in files:
                if f.get('type') == 'dir':
                    if f.get('jm_view'):
                        jm_dirs.append(f)
                    else:
                        other_dirs.append(f)
                else:
                    other_files.append(f)

            jm_dirs.sort(key=item_name_key, reverse=reverse)
            other_dirs.sort(key=item_name_key, reverse=reverse)
            other_files.sort(key=item_name_key, reverse=reverse)
            return jm_dirs + other_dirs + other_files

        # Split into groups (default date sort preserves existing ordering)
        jm_albums = []
        other_dirs = []
        other_files = []

        for f in files:
            if f['jm_view']:
                jm_albums.append(f)
            elif f['type'] == 'dir':
                other_dirs.append(f)
            else:
                other_files.append(f)

        # Sort each group
        reverse = (sort_dir != 'asc')
        jm_albums.sort(key=lambda x: x['mtime'], reverse=reverse)
        other_dirs.sort(key=lambda x: x['mtime'], reverse=reverse)
        other_files.sort(key=lambda x: x['mtime'], reverse=reverse)

        return jm_albums + other_dirs + other_files

    def get_file_type(self, file_path):
        if os.path.isfile(file_path):
            the_type = 'file'
            jm_view = self.check_dir_can_open_jm_view(common.of_dir_path(file_path))
        else:
            the_type = 'dir'
            jm_view = self.check_dir_can_open_jm_view(file_path)
        return jm_view, the_type

    @staticmethod
    def get_target_path(lnk_path: str) -> str:
        from .shortcuts import read_link_info_path

        location_path = read_link_info_path(lnk_path)
        if location_path:
            location_path = os.path.abspath(os.path.expandvars(location_path)).replace('\\', '/')
            if os.path.exists(location_path):
                return location_path
        try:
            import pylnk3
            lnk = pylnk3.parse(lnk_path)
            raw_path = getattr(lnk, 'path', None)
            relative_path = getattr(lnk, 'relative_path', None)
            working_dir = getattr(lnk, 'working_dir', None)

            candidates = []
            if location_path:
                candidates.append(location_path)
            if raw_path:
                candidates.append(raw_path)
            if relative_path:
                candidates.append(os.path.join(
                    os.path.dirname(lnk_path), relative_path
                ))
                if working_dir:
                    candidates.append(os.path.join(working_dir, relative_path))
            if working_dir and relative_path:
                relative_name = os.path.basename(os.path.normpath(relative_path))
                working_name = os.path.basename(os.path.normpath(working_dir))
                if relative_name == working_name:
                    candidates.append(working_dir)

            normalized_candidates = []
            for candidate in candidates:
                normalized = os.path.abspath(os.path.expandvars(candidate))
                normalized = normalized.replace("\\", '/')
                if normalized not in normalized_candidates:
                    normalized_candidates.append(normalized)

            for candidate in normalized_candidates:
                if os.path.exists(candidate):
                    return candidate
            return normalized_candidates[0] if normalized_candidates else None
        except Exception:
            if location_path:
                return location_path
            return None

    @staticmethod
    def file_size_format(size, the_type):
        if the_type == 'dir':
            return '<DIR>'
        else:
            if size < 1024:
                return '%i' % size + ' B'
            elif 1024 < size <= 1048576:
                return '%.1f' % float(size / 1024) + ' KB'
            elif 1048576 < size <= 1073741824:
                return '%.1f' % float(size / 1048576) + ' MB'
            elif 1073741824 < size <= 1099511627776:
                return '%.1f' % float(size / 1073741824) + ' GB'

    def get_current_path(self):
        return self.current_path

    def _collect_readable_siblings(self, parent_dir: str):
        """收集父目录中所有可直接阅读的子目录与已解锁/未加密的 .zip/.cbz 压缩包。"""
        candidates = []
        try:
            names = os.listdir(parent_dir)
        except OSError:
            return []

        for name in names:
            if name.startswith('.'):
                continue
            path = os.path.join(parent_dir, name).replace('\\', '/')
            if os.path.isdir(path):
                if self.check_dir_can_open_jm_view(path):
                    candidates.append({'name': name, 'sort_name': name, 'key_path': path, 'target_path': path})
            elif is_archive_extension(name) and os.path.isfile(path):
                target = self.find_first_readable_archive_dir(path, '')
                if target:
                    stem = os.path.splitext(name)[0]
                    candidates.append({'name': name, 'sort_name': stem, 'key_path': path, 'target_path': target})

        candidates.sort(key=lambda item: (self.natural_sort_key(item['sort_name']), item['name'].lower()))
        return candidates

    def _find_next_readable_archive_dir(self, archive_path: str, inner_path: str):
        """在嵌套压缩包内逐层向上寻找后续自然序可读子目录，遍历完整个压缩包返回 None。"""
        try:
            if archive_manager.is_locked(archive_path):
                return None
            index = archive_manager.get_index(archive_path)
        except ArchiveError:
            return None

        cur = inner_path
        while cur:
            parent = cur.rsplit('/', 1)[0] if '/' in cur else ''
            child_dirs = sorted(
                index.children_dirs.get(parent, ()),
                key=lambda d: (self.natural_sort_key(d.rsplit('/', 1)[-1]), d.lower()),
            )
            try:
                cur_idx = child_dirs.index(cur)
            except ValueError:
                cur_idx = -1
            if cur_idx >= 0:
                for next_sib in child_dirs[cur_idx + 1:]:
                    found = self.find_first_readable_archive_dir(archive_path, next_sib)
                    if found:
                        return found
            cur = parent
        return None

    def get_next_dir(self, current_dir_path):
        """
        获取按文件夹/压缩包名字自然排序（从小到大）的下一个可读路径
        """
        try:
            parsed = parse_archive_path(current_dir_path)
        except InvalidArchivePathError:
            return None

        if parsed is not None:
            archive_path, inner_path = parsed
            if inner_path:
                next_inner = self._find_next_readable_archive_dir(archive_path, inner_path)
                if next_inner:
                    return next_inner
            # Archive root or end of all chapters inside archive: advance to next readable sibling in parent folder.
            current_norm = os.path.normcase(os.path.abspath(archive_path))
            parent_dir = os.path.dirname(archive_path)
        else:
            current_dir_path = os.path.abspath(current_dir_path).replace('\\', '/')
            current_norm = os.path.normcase(os.path.abspath(current_dir_path))
            parent_dir = os.path.dirname(current_dir_path)

        if not os.path.exists(parent_dir):
            return None

        candidates = self._collect_readable_siblings(parent_dir)
        if not candidates:
            return None

        for idx, item in enumerate(candidates):
            if os.path.normcase(os.path.abspath(item['key_path'])) == current_norm:
                if idx < len(candidates) - 1:
                    return candidates[idx + 1]['target_path']
                return None
        return None
