"""On-demand page context and bounded, metadata-only album sampling."""
import os
import random
import stat
import threading
import time
from urllib.parse import urlencode

from flask import jsonify, redirect, render_template, request

from ..files import FileManager
from ..metadata import summarize_metadata


_SCAN_SLOTS = threading.BoundedSemaphore(2)
_MAX_DIRECTORIES = 128
_MAX_ENTRIES = 12000
_MAX_DEPTH = 5
_MAX_ALBUMS = 48
_MAX_SECONDS = 1.5


def _absolute(path):
    if not path or '\x00' in path or not os.path.isabs(path):
        return None
    try:
        return os.path.abspath(path)
    except (ValueError, OSError):
        return None


def _skip_entry(entry):
    if (entry.name.startswith('.') or
            entry.name.lower() in ('$recycle.bin', 'system volume information', '@eadir') or
            entry.is_symlink()):
        return True
    if os.name == 'nt':
        # Windows junctions and mount points are not necessarily symlinks.
        flags = entry.stat(follow_symlinks=False).st_file_attributes
        return bool(flags & (stat.FILE_ATTRIBUTE_REPARSE_POINT |
                             stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))
    return False


def _excluded_indexes(raw):
    """Convert at most four positive page numbers to zero-based offsets."""
    pages = raw.split(',', 4) if raw else []
    digits = len(str(_MAX_ENTRIES))
    if len(pages) > 4 or any(len(p) > digits or not p.isascii() or not p.isdecimal() for p in pages):
        return None
    indexes = {int(p) - 1 for p in pages}
    return None if -1 in indexes else indexes


def _album_preview(directory, names, exclude=None):
    # Match the reader's initial filename ordering for natural-sort ties.
    names.sort(key=lambda name: (FileManager.image_sort_key(name), name))
    if exclude is None:
        indexes = [0] + sorted(random.sample(range(1, len(names)), min(3, len(names) - 1)))
    else:
        # The book may have shrunk since the last draw. Ignore obsolete page numbers.
        count = min(4, len(names))
        fresh = [i for i in range(len(names)) if i not in exclude]
        indexes = random.sample(fresh, min(count, len(fresh)))
        if len(indexes) < count:
            old = [i for i in exclude if i < len(names)]
            indexes.extend(random.sample(old, count - len(indexes)))
        indexes.sort()
    album = {
        'path': directory,
        'title': os.path.basename(directory),
        'count': len(names),
        'previews': [{'page': i + 1, 'path': os.path.join(directory, names[i])} for i in indexes],
    }
    if exclude is not None:
        album['cover'] = os.path.join(directory, names[0])
    return album


def _sample_albums(root, *, refresh_exclude=None):
    """Randomize the frontier so repeated samples reach different subtrees.

    Never open/decode pictures or write an index. A partial directory cannot
    supply a trustworthy cover or page numbers, so skip it on exhaustion.
    A refresh uses the same budget but never queues any child directories.
    """
    single = refresh_exclude is not None
    pending = [(root, 0)]
    books, singles = [], []
    examined = scanned = 0
    deadline = time.monotonic() + _MAX_SECONDS
    limited = False
    while pending and len(books) < _MAX_ALBUMS:
        if scanned >= _MAX_DIRECTORIES or examined >= _MAX_ENTRIES or time.monotonic() >= deadline:
            break
        index = random.randrange(len(pending))
        pending[index], pending[-1] = pending[-1], pending[index]
        directory, depth = pending.pop()
        scanned += 1
        names = []
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    examined += 1
                    if examined > _MAX_ENTRIES or (examined % 32 == 0 and time.monotonic() >= deadline):
                        limited = True
                        names.clear()
                        break
                    try:
                        is_image = FileManager.is_image_file(entry.name)
                        if (single and not is_image) or _skip_entry(entry):
                            continue
                        if not single and entry.is_dir(follow_symlinks=False):
                            if depth < _MAX_DEPTH:
                                pending.append((entry.path, depth + 1))
                            else:
                                limited = True
                        elif is_image and entry.is_file(follow_symlinks=False):
                            names.append(entry.name)
                    except OSError:
                        if single:
                            raise
                        limited = True
        except OSError:
            if depth == 0:
                raise
            limited = True
            continue
        if single and time.monotonic() >= deadline:
            limited = True
            break
        if names:
            # A shelf often has a loose cover beside its actual albums.
            (books if len(names) > 1 else singles).append(_album_preview(directory, names, refresh_exclude))
    albums = books or singles
    random.shuffle(albums)
    return {'albums': albums[:_MAX_ALBUMS],
            'limited': bool(limited or pending or len(albums) > _MAX_ALBUMS)}


def _reply(payload, status=200):
    response = jsonify(payload)
    response.headers['Cache-Control'] = 'no-store'
    return response, status


class DiscoveryRoutesMixin:
    def radio(self):
        if not self.verify():
            return redirect('/login')
        return render_template('radio.html', randomArg=self.url_random_arg())

    def api_radio_context(self):
        if not self.verify():
            return _reply({'error': '请先登录'}, 401)
        path = _absolute(request.args.get('path'))
        if not path or not self.file_manager.is_image_file(path):
            return _reply({'error': '请选择有效的收藏图片'}, 400)
        if not os.path.isfile(path):
            return _reply({'error': '这张原图已移动或删除'}, 404)
        directory = os.path.dirname(path)
        images = self.file_manager.album_page_paths(directory)
        target = os.path.normcase(path)
        index = next((i for i, image in enumerate(images) if os.path.normcase(image) == target), None)
        if index is None:
            return _reply({'error': '无法读取原本目录'}, 404)
        return _reply({'path': directory, 'title': os.path.basename(directory) or directory,
                       'index': index, 'images': images})

    def blindbox(self):
        if not self.verify():
            return redirect('/login')
        # Keep old bookmarks working without accepting a navigation URL from the client.
        source = request.args.get('path') or os.path.abspath(self.file_manager.default_path)
        query = {'path': request.args.get('openFromDir') or source, 'blindbox': source}
        if request.args.get('later') == '1':
            query['later'] = '1'
        return redirect('/?' + urlencode(query))

    def _enrich_blindbox_album(self, album):
        """若目录存在漫画元数据，则补充正式书名、作者、标签与编号，兼容无元数据目录。"""
        if not isinstance(album, dict) or not album.get('path'):
            return album
        raw_meta = self.file_manager.metadata_store.read_dir_metadata(album['path'])
        if not raw_meta:
            return album
        summary = summarize_metadata(
            raw_meta,
            dirname=album.get('title', ''),
            local_image_count=album.get('count', 0),
        )
        if not summary:
            return album
        album['display_title'] = summary['display_title']
        if summary.get('name'):
            album['album_title'] = summary['name']
        album['authors'] = summary['authors']
        album['tags'] = summary['tags']
        album['album_id'] = summary['album_id']
        if summary.get('stats_label'):
            album['stats_label'] = summary['stats_label']
        return album

    def api_blindbox(self):
        if not self.verify():
            return _reply({'error': '请先登录'}, 401)
        refresh = request.args.getlist('refresh') == ['1']
        exclude = None
        if refresh:
            exclude = _excluded_indexes(request.args.get('exclude'))
            if exclude is None or len(request.args.getlist('exclude')) > 1:
                return _reply({'error': '请提供最多四个有效页码'}, 400)
        elif 'refresh' in request.args or 'exclude' in request.args:
            return _reply({'error': '请选择有效的刷新方式'}, 400)
        default = None if refresh else os.path.abspath(self.file_manager.default_path)
        path = _absolute(request.args.get('path', default))
        if not path:
            return _reply({'error': '请选择有效的漫画目录'}, 400)
        if not _SCAN_SLOTS.acquire(blocking=False):
            return _reply({'error': '正在抽取其他书架，请稍后重试'}, 503)
        try:
            resolved = os.path.realpath(path)
            if (os.path.ismount(resolved) or resolved in
                    ('/storage', '/storage/emulated', '/storage/emulated/0', '/sdcard')):
                return _reply({'error': '请选择具体的漫画目录，盲盒不会扫描整块磁盘'}, 400)
            if not os.path.isdir(path):
                return _reply({'error': '找不到该目录，请重新选择'}, 404)
            if refresh:
                result = _sample_albums(path, refresh_exclude=exclude)
                if result['limited']:
                    return _reply({'error': '本书文件过多或读取超时，请稍后重试'}, 503)
                if not result['albums']:
                    return _reply({'error': '本书没有可试读的图片，请换一本'}, 404)
                return _reply(self._enrich_blindbox_album(result['albums'][0]))
            result = _sample_albums(path)
            for album in result.get('albums', []):
                self._enrich_blindbox_album(album)
            return _reply(result)
        except OSError:
            return _reply({'error': '无法读取目录，请检查访问权限'}, 403)
        finally:
            _SCAN_SLOTS.release()
