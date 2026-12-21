from urllib.parse import quote
import os
import time
import re

from . import common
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

    def _ordered_image_files(self, directory):
        files = (f for f in self.files_of_dir_safe(directory) if self.is_image_file(f))
        return sorted(files, key=lambda f: self.image_sort_key(common.of_file_name(f)))

    def album_page_paths(self, directory):
        """Native paths in reader order, without constructing per-page URLs."""
        return [os.path.join(directory, common.of_file_name(f))
                for f in self._ordered_image_files(directory)]

    def get_jm_view_images(self, path):
        images = []
        for f in self._ordered_image_files(path):
            quoted_f = quote(f)
            name = common.of_file_name(f)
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

    @staticmethod
    def is_image_file(filename):
        file_extension = filename.lower().split('.')[-1]
        image_extensions = ['jpg', 'jpeg', 'png', 'gif', 'bmp', 'tiff', 'webp']
        return file_extension in image_extensions

    @staticmethod
    def files_of_dir_safe(dir_path):
        try:
            return common.files_of_dir(dir_path)
        except OSError:
            return []

    def check_dir_can_open_jm_view(self, dirpath):
        return any(f for f in self.files_of_dir_safe(dirpath) if self.is_image_file(f))

    def count_dir_images(self, dirpath):
        return sum(1 for f in self.files_of_dir_safe(dirpath) if self.is_image_file(f))

    def _list_readable_child_dirs(self, dirpath):
        """返回直接子目录中含图片的章节目录列表（按名称自然升序）。"""
        readable = []
        for entry in self.files_of_dir_safe(dirpath):
            sub_name = common.of_file_name(entry)
            if not sub_name or sub_name.startswith('.'):
                continue
            if os.path.isdir(entry) and self.check_dir_can_open_jm_view(entry):
                readable.append((sub_name, entry))
        readable.sort(key=lambda pair: (self.natural_sort_key(pair[0]), pair[0].lower()))
        return [entry for _, entry in readable]

    def build_one_path_info(self, file_path, dtype='', visited_links=None):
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
                    target_path, 'Link', visited_links
                )
                if target_info and not target_info.get('link_broken'):
                    target_info.update({
                        'name': name,
                        'is_link': True,
                        'link_broken': False,
                        'link_path': file_path,
                        'manage_quoted_path': quoted_link_path,
                        'target_path': target_path,
                        'target_type': target_info['type'],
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
                'size': 'Link',
                'ctime': time_str,
                'mtime': mtime_raw,
                'type': 'file',
                'target_type': 'missing',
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
        if jm_view and the_type == 'dir':
            imgs = self.get_jm_view_images(file_path)
            local_image_count = len(imgs)
            if imgs:
                first_img_url = imgs[0]
                cover_thumb = imgs[0]['data_thumb']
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

        return {
            "name": name,
            'path': file_path,
            'quoted_path': quoted_path,
            'href': f'/?path={quoted_path}' if the_type == 'dir' else f'/download_file/{quoted_name}?dir={quoted_dir}',
            "size": size,
            "ctime": time_str,
            "mtime": mtime_raw,
            "type": the_type,
            'target_type': the_type,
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
            os.path.normcase(os.path.abspath(path))
            == os.path.normcase(os.path.abspath(self.default_path))
        )
        if not is_default_root and len(image_dirs) >= 2 and not inferred_ids and len(album_ids) <= 1:
            return 'name', 'asc'

        return 'date', 'desc'

    def get_files_data_with_sort(self, path, update_current=True):
        files = list(filter(bool, map(self.build_one_path_info, self.files_of_dir_safe(path))))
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

    def get_next_dir(self, current_dir_path):
        """
        获取按文件夹名字自然排序（从小到大）的下一个文件夹绝对路径
        """
        current_dir_path = os.path.abspath(current_dir_path).replace('\\', '/')
        parent_dir = os.path.dirname(current_dir_path)
        if not os.path.exists(parent_dir):
            return None

        sub_dirs = []
        try:
            for name in os.listdir(parent_dir):
                if name.startswith('.'):
                    continue
                path = os.path.join(parent_dir, name).replace('\\', '/')
                if os.path.isdir(path) and self.check_dir_can_open_jm_view(path):
                    sub_dirs.append({'name': name, 'path': path})
        except OSError:
            return None

        if not sub_dirs:
            return None

        # 自然键升序排序（从小到大）
        def natural_key(item):
            return [int(text) if text.isdigit() else text.lower()
                    for text in re.split(r'(\d+)', item['name'])]
        sub_dirs.sort(key=natural_key)

        current_idx = -1
        for idx, item in enumerate(sub_dirs):
            if item['path'] == current_dir_path:
                current_idx = idx
                break

        if current_idx != -1 and current_idx < len(sub_dirs) - 1:
            return sub_dirs[current_idx + 1]['path']
        return None
