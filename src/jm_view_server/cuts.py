"""Personal editions. A clip is a snapshot of page paths, never a directory slice."""
import hashlib
import io
import json
import math
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path
from urllib.parse import quote

from .files import FileManager


class CutError(Exception):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


def _image_path(path):
    return (isinstance(path, str) and '\x00' not in path and os.path.isabs(path)
            and FileManager.is_image_file(path))


def available(path):
    """Do not follow a renamed link to a non-image when assembling an edition."""
    return (_image_path(path) and os.path.isfile(path)
            and FileManager.is_image_file(os.path.realpath(path)))


def _digest(value):
    return hashlib.sha256(json.dumps(value).encode('ascii')).hexdigest()[:20]


def source_album(file_manager, source):
    """Use the reader's natural order, including e.g. 20-1 between 20 and 21."""
    if not _image_path(source) or not available(source):
        raise CutError('找不到这张原图，请检查来源目录')
    source = os.path.abspath(source)
    folder = os.path.dirname(source)
    paths = file_manager.album_page_paths(folder)
    index = next((i for i, path in enumerate(paths)
                  if os.path.normcase(path) == os.path.normcase(source)), None)
    if index is None:
        raise CutError('原图未出现在来源目录中，请重新打开')
    return {'title': os.path.basename(folder) or folder, 'paths': paths,
            'current': index + 1, 'version': _digest(paths)}


def make_clip(file_manager, data):
    if not isinstance(data, dict):
        raise CutError('请先选择原图')
    album = source_album(file_manager, data.get('source'))
    if 'version' in data and data['version'] != album['version']:
        raise CutError('原本的页序已改变，请重新选择片段', 409)
    start = data.get('start', album['current'])
    end = data.get('end', start)
    if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(album['paths']):
        raise CutError('请检查片段的起止页码')
    paths = album['paths'][start - 1:end]
    if not all(available(path) for path in paths):
        raise CutError('片段中有失效的图片，请重新选择')
    return {'type': 'clip', 'id': uuid.uuid4().hex, 'start': start, 'paths': paths}


def _check_title(title):
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 64 or not title.isprintable():
        raise CutError('请填写 1 至 64 个可见字符作为选集名称')
    return title.strip()


def _valid_id(item):
    return (isinstance(item, dict) and isinstance(item.get('id'), str)
            and re.fullmatch('[a-f0-9]{32}', item['id']))


def _pages(cut):
    return (path for item in cut['items'] for path in item.get('paths', ()))


def _valid_cut(cut):
    if (not _valid_id(cut) or _check_title(cut.get('title')) != cut['title']
            or type(cut.get('revision')) is not int or cut['revision'] < 1
            or type(cut.get('updated_at')) not in (float, int) or not math.isfinite(cut['updated_at'])
            or not isinstance(cut.get('items'), list)):
        return False
    ids = set()
    for item in cut['items']:
        if not _valid_id(item) or item['id'] in ids:
            return False
        ids.add(item['id'])
        if item.get('type') == 'blank':
            if 'paths' in item:
                return False
        elif (item.get('type') != 'clip' or type(item.get('start')) is not int or item['start'] < 1
              or not isinstance(item.get('paths'), list) or not item['paths']
              or not all(_image_path(path) for path in item['paths'])):
            return False
    return 'cover' in cut and (cut['cover'] is None or cut['cover'] in _pages(cut))


class CutManager:
    """Serialize disk writes across server instances, reject edits from stale clients."""
    _lock = threading.Lock()

    def __init__(self, data_file=None):
        self.data_file = Path(data_file) if data_file else Path.home() / '.jm_view_server' / 'cuts.json'

    def _load(self):
        try:
            with self.data_file.open(encoding='utf-8') as handle:
                data = json.load(handle)
            if (isinstance(data, dict) and type(data.get('schema')) is int and data['schema'] == 1
                    and isinstance(data.get('cuts'), list) and all(_valid_cut(cut) for cut in data['cuts'])
                    and len({cut['id'] for cut in data['cuts']}) == len(data['cuts'])):
                return data['cuts']
        except FileNotFoundError:
            return []
        except (ValueError, OverflowError, CutError, RecursionError):
            pass
        raise CutError('选集文件损坏或版本不兼容，已保留原文件', 500)

    def _save(self, cuts):
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.data_file.parent,
                                             delete=False) as handle:
                name = handle.name
                json.dump({'schema': 1, 'cuts': cuts}, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.data_file)
        finally:
            if name and os.path.exists(name):
                os.unlink(name)

    def list_cuts(self):
        with self._lock:
            return self._load()

    @staticmethod
    def _find(cuts, cut_id):
        for cut in cuts:
            if cut['id'] == cut_id:
                return cut
        raise CutError('未找到选集，可能已从其他设备删除', 404)

    def get(self, cut_id):
        return self._find(self.list_cuts(), cut_id)

    @staticmethod
    def _title(cuts, title, current=None):
        title = _check_title(title)
        if any(c is not current and c['title'] == title for c in cuts):
            raise CutError('已有同名选集，请换个名称')
        return title

    def create(self, title, clip=None):
        with self._lock:
            cuts = self._load()
            cut = {'id': uuid.uuid4().hex, 'title': self._title(cuts, title), 'cover': None,
                   'items': [clip] if clip else [], 'revision': 1, 'updated_at': time.time()}
            self._save([cut] + cuts)
            return cut

    def edit(self, cut_id, data, clip=None, delete=False):
        with self._lock:
            cuts = self._load()
            cut = self._find(cuts, cut_id)
            if type(data.get('revision')) is not int or data['revision'] != cut['revision']:
                raise CutError('选集已在别处修改，请刷新后再试', 409)
            if delete:
                cuts.remove(cut)
                self._save(cuts)
                return
            items = cut['items']
            action = data.get('action')
            if action == 'rename':
                cut['title'] = self._title(cuts, data.get('title'), cut)
            elif action == 'cover':
                path = data.get('path')
                if path is not None and (path not in _pages(cut) or not available(path)):
                    raise CutError('请从选集中选择可用的图片作为封面')
                cut['cover'] = path
            elif action == 'append' and clip:
                items.append(clip)
            elif action == 'blank':
                index = data.get('index', len(items))
                if type(index) is not int or not 0 <= index <= len(items):
                    raise CutError('插页位置无效')
                items.insert(index, {'id': uuid.uuid4().hex, 'type': 'blank'})
            elif action in ('remove', 'move', 'replace'):
                item = next((x for x in items if x['id'] == data.get('item')), None)
                if item is None:
                    raise CutError('未找到片段')
                if action == 'move':
                    index = data.get('index')
                    if type(index) is not int or not 0 <= index < len(items):
                        raise CutError('移动位置无效')
                    items.remove(item)
                    items.insert(index, item)
                elif action == 'remove':
                    items.remove(item)
                else:
                    if not clip or item['type'] != 'clip':
                        raise CutError('请选择要修改的片段')
                    items[items.index(item)] = dict(clip, id=item['id'])
                if cut['cover'] and cut['cover'] not in _pages(cut):
                    cut['cover'] = None
            else:
                raise CutError('未知的选集操作')
            cut['revision'] += 1
            cut['updated_at'] = time.time()
            cuts.remove(cut)
            self._save([cut] + cuts)
            return cut


def describe_cut(cut, detail=False):
    """The library listing needs no per-page stat calls or paths beyond its cover."""
    clips = [item for item in cut['items'] if item['type'] == 'clip']
    cover = cut['cover'] or next(_pages(cut), None)
    result = {'id': cut['id'], 'title': cut['title'], 'revision': cut['revision'],
              'updated_at': cut['updated_at'], 'pages': sum(len(item['paths']) for item in clips),
              'clips': len(clips), 'cover': '/api/thumb?strict=1&path=' + quote(cover) if cover else ''}
    if detail:
        result['items'] = []
        result['missing'] = 0
        result['cover_path'] = cover
        for item in cut['items']:
            if item['type'] == 'blank':
                result['items'].append(item)
                continue
            folder = os.path.dirname(item['paths'][0])
            missing = [i for i, path in enumerate(item['paths']) if not available(path)]
            result['items'].append(dict(item, title=os.path.basename(folder) or folder, missing=missing))
            result['missing'] += len(missing)
    return result


def reader_data(cut):
    images, blanks = [], []
    for item in cut['items']:
        if item['type'] == 'blank':
            blanks.append({'at': len(images) + len(blanks), 'id': item['id']})
            continue
        for path in item['paths']:
            if available(path):
                images.append({'data_original': '/view_file?path=' + quote(path)})
    # Reusing a remembered page number after the sequence changed can open the wrong original.
    identity = 'cut:' + cut['id'] + ':' + _digest([images, blanks])
    return {'cut': cut['id'], 'title': cut['title'], 'full_path': identity,
            'cut_missing': sum(1 for _ in _pages(cut)) - len(images),
            'cut_blanks': blanks, 'images': images, 'openFromDir': '', 'next_dir_path': ''}


def build_cbz(cut):
    """Assemble a complete file before starting a download. Never silently skip a missing page."""
    from PIL import Image

    if not next(_pages(cut), None):
        raise CutError('选集中还没有原图')
    formats = {'JPEG': 'jpg', 'PNG': 'png', 'GIF': 'gif', 'WEBP': 'webp',
               'TIFF': 'tiff', 'BMP': 'bmp'}
    output = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    try:
        with zipfile.ZipFile(output, 'w') as archive:
            index = 0
            blank = None
            for item in cut['items']:
                if item['type'] == 'blank':
                    if blank is None:
                        blank = io.BytesIO()
                        Image.new('L', (800, 1200), 255).save(blank, format='PNG')
                    index += 1
                    archive.writestr(f'{index:06d}.png', blank.getvalue())
                    continue
                for path in item['paths']:
                    index += 1
                    if not available(path):
                        raise CutError('选集中有失效的原图，请先修复或移除片段', 409)
                    with open(path, 'rb') as handle:
                        before = os.fstat(handle.fileno())
                        try:
                            with Image.open(handle, formats=list(formats)) as image:
                                suffix = formats[image.format]
                                if image.format == 'JPEG':
                                    # JPEG verify() stops at the header. Decode the scan at
                                    # libjpeg's smallest scale and copy the original bytes below.
                                    image.draft('RGB', (1, 1))
                                    image.load()
                                else:
                                    image.verify()
                        except (OSError, KeyError, ValueError, SyntaxError, Image.DecompressionBombError):
                            raise CutError(f'选集第 {index} 页不是可用图片，无法导出', 409)
                        handle.seek(0)
                        info = zipfile.ZipInfo(f'{index:06d}.{suffix}')
                        info.file_size = before.st_size
                        with archive.open(info, 'w') as target:
                            shutil.copyfileobj(handle, target, length=1024 * 1024)
                        if (handle.tell() != before.st_size
                                or os.fstat(handle.fileno()).st_mtime_ns != before.st_mtime_ns):
                            raise CutError('打包期间原图有变化，请重新导出', 409)
        output.seek(0)
        return output
    except Exception:
        output.close()
        raise
