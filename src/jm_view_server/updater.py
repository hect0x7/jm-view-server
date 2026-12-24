"""Update check, download/verification and user-initiated apply.

Sources: frozen builds read the GitHub ``releases/latest`` API, pip installs
read the PyPI JSON API, source checkouts never check. Feed precedence:
``JMV_UPDATE_FEED`` env (local E2E tests; the only way to use plain HTTP, and
only from loopback) > user ``custom_feed_url`` (HTTPS mirror, stored in
``update_settings.json``) > the official default.

Nothing here runs on an HTTP request path except reading the cache, the
explicit loopback ``force`` check and starting the apply worker thread.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from . import runtime

logger = logging.getLogger(__name__)

GITHUB_LATEST_URL = 'https://api.github.com/repos/hect0x7/jm-view-server/releases/latest'
PYPI_JSON_URL = 'https://pypi.org/pypi/jm-view-server/json'
RELEASES_PAGE_URL = 'https://github.com/hect0x7/jm-view-server/releases'
PYPI_PROJECT_URL = 'https://pypi.org/project/jm-view-server/'
PIP_COMMAND = 'python -m pip install -U jm-view-server'

FEED_ENV = 'JMV_UPDATE_FEED'
NO_CHECK_ENV = 'JMV_NO_UPDATE_CHECK'

DOWNLOAD_HOSTS = frozenset({
    'github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com',
})
LOCAL_HOSTS = frozenset({'127.0.0.1', 'localhost'})

APPLY_KINDS = ('setup', 'portable', 'frozen')
BUSY_STATES = ('downloading', 'verifying', 'applying')
CACHE_TTL = 24 * 3600
PENDING_ASSETS_CACHE_TTL = 15 * 60
APPLY_LOCK_NAME = '.apply.lock'
CLI_SETUP_RELAUNCH_NOTE = '安装程序启动后将关闭当前命令行服务；安装完成后请使用原命令行参数重新启动 jms。'
SUMS_NAME = 'SHA256SUMS.txt'
PACKAGE_DIR_NAME = 'jm-view-server'

MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_SUMS_BYTES = 256 * 1024
MAX_ASSET_BYTES = 1024 * 1024 * 1024
MAX_NOTES_CHARS = 20000
CHUNK_SIZE = 256 * 1024
API_TIMEOUT = 20
DOWNLOAD_TIMEOUT = 60

KIND_LABELS = {
    'setup': 'Windows 安装版', 'portable': 'Windows 便携版', 'frozen': '独立版',
    'pip': 'pip 安装', 'source': '源码模式',
}

ProgressCallback = Callable[[int, int], None]


class UpdateError(Exception):
    """A user-presentable update failure."""


# ---------------------------------------------------------------- versions

_SEMVER = re.compile(r'v?(\d+)\.(\d+)\.(\d+)')


def parse_version(text) -> Optional[Tuple[int, int, int]]:
    """``'v1.2.3'`` / ``'1.2.3'`` -> ``(1, 2, 3)``; anything else -> None."""
    if not isinstance(text, str):
        return None
    m = _SEMVER.fullmatch(text.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def is_newer(latest, current) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


def current_version() -> str:
    from . import __version__
    return __version__


# ---------------------------------------------------------------- URL policy

def _feed_override() -> Optional[str]:
    value = os.environ.get(FEED_ENV, '').strip()
    return value or None


def default_feed_url(kind: str) -> Optional[str]:
    if kind in APPLY_KINDS:
        return GITHUB_LATEST_URL
    if kind == 'pip':
        return PYPI_JSON_URL
    return None


def feed_url(kind: str) -> Optional[str]:
    """Active feed: env override > user custom feed > official default."""
    default = default_feed_url(kind)
    if default is None:
        return None
    return _feed_override() or _load_settings()['custom_feed_url'] or default


def _custom_feed_host() -> Optional[str]:
    """Host of the user's custom feed while it is the active one."""
    if _feed_override():
        return None
    custom = _load_settings()['custom_feed_url']
    if not custom:
        return None
    return (urlsplit(custom).hostname or '').lower() or None


def _is_local_test_url(parts) -> bool:
    return (_feed_override() is not None and parts.scheme in ('http', 'https')
            and (parts.hostname or '').lower() in LOCAL_HOSTS)


def check_feed_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme == 'https' and parts.hostname:
        return
    if _is_local_test_url(parts):
        return
    raise UpdateError(f'拒绝不安全的更新源地址：{url}')


def check_download_url(url: str) -> None:
    parts = urlsplit(url)
    host = (parts.hostname or '').lower()
    if parts.scheme == 'https' and host and (host in DOWNLOAD_HOSTS or host == _custom_feed_host()):
        return
    if _is_local_test_url(parts):
        return
    raise UpdateError(f'拒绝非 GitHub 官方或自定义更新源地址的下载：{url}')


def _safe_page_url(url, fallback: str) -> str:
    if isinstance(url, str) and urlsplit(url).scheme == 'https':
        return url
    return fallback


# ---------------------------------------------------------------- HTTP

def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


class _GuardedRedirect(urllib.request.HTTPRedirectHandler):
    """Re-applies the URL policy to every redirect hop."""

    def __init__(self, validator: Callable[[str], None]):
        super().__init__()
        self._validator = validator

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._validator(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, validator: Callable[[str], None], headers: Optional[dict] = None,
          timeout: float = API_TIMEOUT):
    validator(url)
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=_ssl_context()), _GuardedRedirect(validator))
    all_headers = {'User-Agent': f'jm-view-server/{current_version()}'}
    all_headers.update(headers or {})
    return opener.open(urllib.request.Request(url, headers=all_headers), timeout=timeout)


def _read_limited(resp, limit: int) -> bytes:
    data = resp.read(limit + 1)
    if len(data) > limit:
        raise UpdateError('更新服务器响应过大')
    return data


def _http_error_message(code: int) -> str:
    if code in (403, 429):
        return '更新服务器拒绝访问（可能触发了 GitHub 频率限制），请稍后再试'
    if code == 404:
        return '尚未找到已发布的版本'
    return f'检查更新失败：HTTP {code}'


# ---------------------------------------------------------------- release parsing

def _asset_entries(raw) -> List[dict]:
    assets = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        name, url, size = item.get('name'), item.get('browser_download_url'), item.get('size')
        if isinstance(name, str) and isinstance(url, str):
            valid_size = isinstance(size, int) and not isinstance(size, bool) and size >= 0
            assets.append({'name': name, 'url': url, 'size': size if valid_size else None})
    return assets


def _normalized_version(text) -> Optional[str]:
    ver = parse_version(text)
    return '%d.%d.%d' % ver if ver else None


def parse_github_release(data) -> dict:
    if not isinstance(data, dict):
        raise UpdateError('更新信息格式错误')
    body = data.get('body')
    published = data.get('published_at')
    return {
        'latest': _normalized_version(data.get('tag_name')),
        'notes': body[:MAX_NOTES_CHARS] if isinstance(body, str) else '',
        'html_url': _safe_page_url(data.get('html_url'), RELEASES_PAGE_URL),
        'published_at': published if isinstance(published, str) else None,
        'assets': _asset_entries(data.get('assets')),
    }


def parse_pypi_release(data) -> dict:
    info = data.get('info') if isinstance(data, dict) else None
    if not isinstance(info, dict):
        raise UpdateError('更新信息格式错误')
    latest = _normalized_version(info.get('version'))
    published = None
    files = data.get('urls')
    if isinstance(files, list) and files and isinstance(files[0], dict):
        stamp = files[0].get('upload_time_iso_8601')
        published = stamp if isinstance(stamp, str) else None
    return {
        'latest': latest,
        'notes': '',
        'html_url': f'{PYPI_PROJECT_URL}{latest}/' if latest else PYPI_PROJECT_URL,
        'published_at': published,
        'assets': [],
    }


def fetch_release(kind: str, etag: Optional[str] = None,
                  url: Optional[str] = None) -> Tuple[Optional[dict], Optional[str]]:
    """Return ``(release, etag)``; ``release`` is None on 304 Not Modified."""
    if url is None:
        url = feed_url(kind)
    if url is None:
        raise UpdateError('当前运行模式不支持检查更新')
    headers = {'Accept': 'application/vnd.github+json' if kind in APPLY_KINDS else 'application/json'}
    if etag:
        headers['If-None-Match'] = etag
    try:
        with _open(url, check_feed_url, headers) as resp:
            payload = _read_limited(resp, MAX_JSON_BYTES)
            new_etag = resp.headers.get('ETag')
    except urllib.error.HTTPError as e:
        e.close()
        if e.code == 304:
            return None, etag
        raise UpdateError(_http_error_message(e.code)) from None
    except urllib.error.URLError as e:
        raise UpdateError(f'无法连接更新服务器：{e.reason}') from None
    except OSError as e:
        raise UpdateError(f'无法连接更新服务器：{e}') from None
    try:
        data = json.loads(payload.decode('utf-8'))
    except ValueError:
        raise UpdateError('更新信息格式错误') from None
    release = parse_github_release(data) if kind in APPLY_KINDS else parse_pypi_release(data)
    return release, new_etag


# ---------------------------------------------------------------- assets

def asset_name(kind: str, version: str, platform_key: Optional[str] = None) -> Optional[str]:
    key = platform_key if platform_key is not None else runtime.platform_asset_key()
    if kind == 'setup' and key == 'windows-x64':
        return f'jm-view-server-{version}-windows-x64-setup.exe'
    if kind == 'portable' and key == 'windows-x64':
        return f'jm-view-server-{version}-windows-x64-portable.zip'
    if kind == 'frozen' and key in ('macos-arm64', 'linux-x64'):
        return f'jm-view-server-{version}-{key}.tar.gz'
    return None


def _find_asset(release: dict, name: Optional[str]) -> Optional[dict]:
    if not name:
        return None
    for asset in release.get('assets') or []:
        if asset.get('name') == name:
            return asset
    return None


def _resolve_assets(kind: str, release: Optional[dict]) -> Tuple[Optional[dict], Optional[dict]]:
    if not release or kind not in APPLY_KINDS or not release.get('latest'):
        return None, None
    package = _find_asset(release, asset_name(kind, release['latest']))
    sums = _find_asset(release, SUMS_NAME)
    return package, sums


def parse_sha256sums(text: str) -> Dict[str, str]:
    """``sha256sum`` output -> ``{basename: lowercase hex}``."""
    digests = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        m = re.fullmatch(r'([0-9a-fA-F]{64})\s+\*?(.+)', line)
        if m:
            digests[PurePosixPath(m.group(2).strip().replace('\\', '/')).name] = m.group(1).lower()
    return digests


# ---------------------------------------------------------------- settings

_settings_lock = threading.Lock()
MAX_FEED_URL_CHARS = 2048


def _settings_path() -> Path:
    return runtime.data_home() / 'update_settings.json'


def validate_custom_feed_url(url: str) -> str:
    """'' resets to the official feed; anything else must be a plain https URL."""
    if not isinstance(url, str):
        raise ValueError('更新地址必须是字符串')
    url = url.strip()
    if not url:
        return ''
    parts = urlsplit(url)
    if (len(url) > MAX_FEED_URL_CHARS or parts.scheme != 'https' or not parts.hostname
            or parts.username or parts.password or any(c.isspace() for c in url)):
        raise ValueError('自定义更新地址必须是以 https:// 开头的完整网址')
    return url


def _load_settings() -> dict:
    try:
        data = json.loads(_settings_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    auto_check = data.get('auto_check')
    custom = data.get('custom_feed_url')
    try:
        custom = validate_custom_feed_url(custom) if isinstance(custom, str) else ''
    except ValueError:
        custom = ''
    return {'auto_check': auto_check if isinstance(auto_check, bool) else True,
            'custom_feed_url': custom}


def get_settings() -> dict:
    """``{auto_check, custom_feed_url, active_feed_url, default_feed_url, env_override}``."""
    stored = _load_settings()
    kind = runtime.install_kind()
    return {
        'auto_check': stored['auto_check'],
        'custom_feed_url': stored['custom_feed_url'],
        'active_feed_url': feed_url(kind),
        'default_feed_url': default_feed_url(kind),
        'env_override': _feed_override() is not None,
    }


def save_settings(*, auto_check: Optional[bool] = None,
                  custom_feed_url: Optional[str] = None) -> dict:
    """Persist the given fields (None = unchanged). Raises ValueError if invalid."""
    if auto_check is not None and not isinstance(auto_check, bool):
        raise ValueError('auto_check 必须是布尔值')
    custom = validate_custom_feed_url(custom_feed_url) if custom_feed_url is not None else None
    with _settings_lock:
        stored = _load_settings()
        if auto_check is not None:
            stored['auto_check'] = auto_check
        if custom is not None:
            stored['custom_feed_url'] = custom
        path = _settings_path()
        tmp = path.with_name(path.name + '.tmp')
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(tmp, path)
    return get_settings()


# ---------------------------------------------------------------- cache

def _cache_path() -> Path:
    return runtime.data_home() / 'update_cache.json'


def _load_cache() -> dict:
    try:
        data = json.loads(_cache_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_cache(cache: dict) -> None:
    path = _cache_path()
    tmp = path.with_name(path.name + '.tmp')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(tmp, path)
    except OSError:
        logger.warning('cannot write update cache %s', path)


def _usable_cache(kind: str, feed: Optional[str] = None) -> Optional[dict]:
    cache = _load_cache()
    checked = cache.get('checked_at')
    expected_feed = feed_url(kind) if feed is None else feed
    if (cache.get('kind') == kind and cache.get('feed') == expected_feed
            and isinstance(cache.get('release'), dict)
            and isinstance(checked, (int, float)) and not isinstance(checked, bool)):
        return cache
    return None


def _cache_ttl(cache: dict) -> int:
    kind = cache.get('kind')
    release = cache.get('release')
    if kind in APPLY_KINDS and isinstance(release, dict):
        result = _build_result(kind, release, cache.get('checked_at'), None,
                               feed=cache.get('feed'))
        if result['available'] and not result['can_apply']:
            return PENDING_ASSETS_CACHE_TTL
    return CACHE_TTL


def _is_fresh(cache: Optional[dict]) -> bool:
    if not cache:
        return False
    age = time.time() - cache['checked_at']
    return 0 <= age < _cache_ttl(cache)


def _iso(ts: Optional[float]) -> Optional[str]:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(ts)) if ts is not None else None


# ---------------------------------------------------------------- check

_check_lock = threading.Lock()


def _build_result(kind: str, release: Optional[dict], checked_at: Optional[float],
                  error: Optional[str], feed: Optional[str] = None) -> dict:
    current = current_version()
    latest = release.get('latest') if release else None
    available = bool(latest) and is_newer(latest, current)
    asset = None
    can_apply = False
    if available and kind in APPLY_KINDS:
        package, sums = _resolve_assets(kind, release)
        if package and sums:
            asset = {'name': package['name'], 'size': package['size'],
                     'download_url': package['url']}
            can_apply = True
            if kind in ('portable', 'frozen') and not os.access(str(runtime.exe_dir()), os.W_OK):
                can_apply = False
                error = error or f'程序目录不可写，请手动下载新版本：{runtime.exe_dir()}'
    default_page = PYPI_PROJECT_URL if kind == 'pip' else RELEASES_PAGE_URL
    settings = _load_settings()
    active_feed = feed_url(kind) if feed is None else feed
    return {
        'current': current,
        'latest': latest,
        'available': available,
        'kind': kind,
        'can_apply': can_apply,
        'notes': (release.get('notes') or '') if release else '',
        'html_url': (release.get('html_url') or default_page) if release else default_page,
        'published_at': release.get('published_at') if release else None,
        'asset': asset,
        'download_url': asset['download_url'] if asset else None,
        'sha256_verified_required': kind in APPLY_KINDS,
        'feed_url': active_feed,
        'default_feed_url': default_feed_url(kind),
        'custom_feed_url': settings['custom_feed_url'],
        'auto_check': settings['auto_check'],
        'checked_at': _iso(checked_at),
        'error': error,
        'pip_command': PIP_COMMAND if kind == 'pip' else None,
    }


def check(force: bool = False) -> dict:
    """Check for a newer release (network unless the cache is fresh)."""
    kind = runtime.install_kind()
    if feed_url(kind) is None:
        return _build_result(kind, None, None, None)
    with _check_lock:
        feed = feed_url(kind)
        if feed is None:
            return _build_result(kind, None, None, None)
        cache = _usable_cache(kind, feed=feed)
        if not force and _is_fresh(cache):
            return _build_result(kind, cache['release'], cache['checked_at'], None, feed=feed)
        try:
            release, etag = fetch_release(kind, cache.get('etag') if cache else None, url=feed)
        except UpdateError as e:
            if cache and feed_url(kind) == feed:
                return _build_result(kind, cache['release'], cache['checked_at'], str(e), feed=feed)
            return _build_result(kind, None, None, str(e), feed=feed)
        if release is None:  # 304: only possible when we sent the cached ETag
            release = cache['release']
        now = time.time()
        if feed_url(kind) == feed:
            _save_cache({'kind': kind, 'feed': feed, 'etag': etag,
                         'checked_at': now, 'release': release})
        return _build_result(kind, release, now, None, feed=feed)


def cached_result(refresh_if_stale: bool = False) -> dict:
    """The last check result from the cache; never touches the network."""
    kind = runtime.install_kind()
    if feed_url(kind) is None:
        return _build_result(kind, None, None, None)
    cache = _usable_cache(kind)
    if refresh_if_stale and not _is_fresh(cache):
        start_background_check()
    if not cache:
        return _build_result(kind, None, None, None)
    return _build_result(kind, cache['release'], cache['checked_at'], None)


def cached_summary() -> dict:
    """``{'available', 'latest'}`` for ``/api/info``; cache only, never raises."""
    try:
        result = cached_result()
    except Exception:
        logger.exception('cannot read update cache')
        return {'available': False, 'latest': None}
    return {'available': result['available'], 'latest': result['latest']}


_bg_lock = threading.Lock()
_bg_thread: Optional[threading.Thread] = None


def _background_disabled() -> bool:
    return os.environ.get(NO_CHECK_ENV, '').strip().lower() in ('1', 'true', 'yes', 'on')


def is_auto_check_enabled() -> bool:
    """True when automatic background update checks are permitted."""
    return not _background_disabled() and bool(get_settings().get('auto_check', True))


def _background_run(force: bool) -> None:
    try:
        result = check(force)
        if result['error']:
            logger.info('update check failed: %s', result['error'])
    except Exception:
        logger.exception('background update check crashed')


def start_background_check(force: bool = False) -> bool:
    """Refresh the cache on a daemon thread; False when skipped.

    Automatic checks (``force=False``) honour ``JMV_NO_UPDATE_CHECK`` and the
    ``auto_check`` setting; ``force=True`` is a user action and always runs.
    """
    global _bg_thread
    if feed_url(runtime.install_kind()) is None:
        return False
    if not force and not is_auto_check_enabled():
        return False
    with _bg_lock:
        if _bg_thread is not None and _bg_thread.is_alive():
            return True
        _bg_thread = threading.Thread(target=_background_run, args=(force,),
                                      name='jmv-update-check', daemon=True)
        _bg_thread.start()
    return True


# ---------------------------------------------------------------- status

_status_lock = threading.Lock()
_apply_lock = threading.Lock()


def _idle_status() -> dict:
    return {'state': 'idle', 'progress': 0, 'downloaded': 0, 'total': 0,
            'version': None, 'error': None, 'relaunch_manual': False, 'message': None}


_status = _idle_status()


def _set_status(**changes) -> None:
    with _status_lock:
        _status.update(changes)


def status() -> dict:
    with _status_lock:
        return dict(_status)


def _status_progress(downloaded: int, total: int) -> None:
    percent = int(downloaded * 100 / total) if total else 0
    _set_status(downloaded=downloaded, total=total, progress=min(percent, 100))


class _ApplyFileLock:
    """Cross-process exclusive lock on ``updates_dir() / '.apply.lock'``."""

    def __init__(self, fh):
        self._fh = fh

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()

    def release(self) -> None:
        fh, self._fh = self._fh, None
        if fh is None:
            return
        try:
            fd = fh.fileno()
            if os.name == 'nt':
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                fh.close()
            except OSError:
                pass


def _acquire_apply_lock() -> _ApplyFileLock:
    lock_dir = runtime.updates_dir()
    try:
        lock_dir.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(lock_dir / APPLY_LOCK_NAME), os.O_CREAT | os.O_RDWR, 0o600)
    except OSError as e:
        raise UpdateError(f'无法创建更新锁文件：{e}') from None
    fh = os.fdopen(fd, 'r+b')
    try:
        if os.name == 'nt':
            import msvcrt
            if os.fstat(fd).st_size == 0:
                os.write(fd, b'0')
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        try:
            fh.close()
        except OSError:
            pass
        raise UpdateError('另一个更新任务正在进行中，请稍后再试') from None
    return _ApplyFileLock(fh)


# ---------------------------------------------------------------- download & verify

def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(CHUNK_SIZE), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _remove_quietly(path: Path) -> None:
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
    except OSError:
        pass


def _fetch_expected_digest(sums: dict, name: str) -> str:
    try:
        with _open(sums['url'], check_download_url, timeout=API_TIMEOUT) as resp:
            text = _read_limited(resp, MAX_SUMS_BYTES).decode('utf-8', errors='replace')
    except urllib.error.HTTPError as e:
        e.close()
        raise UpdateError(f'下载 {SUMS_NAME} 失败：HTTP {e.code}') from None
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(f'下载 {SUMS_NAME} 失败：{e}') from None
    digest = parse_sha256sums(text).get(name)
    if not digest:
        raise UpdateError(f'{SUMS_NAME} 中没有 {name} 的校验值，已取消更新')
    return digest


def _stream_to(url: str, part: Path, expected_size: Optional[int],
               progress: Optional[ProgressCallback]) -> str:
    try:
        resp = _open(url, check_download_url, {'Accept': 'application/octet-stream'},
                     timeout=DOWNLOAD_TIMEOUT)
    except urllib.error.HTTPError as e:
        e.close()
        raise UpdateError(f'下载更新包失败：HTTP {e.code}') from None
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(f'下载更新包失败：{e}') from None
    digest = hashlib.sha256()
    received = 0
    with resp:
        header = resp.headers.get('Content-Length')
        length = int(header) if header and header.isdigit() else None
        if expected_size is not None and length is not None and length != expected_size:
            raise UpdateError('更新包大小与发布信息不一致，已取消更新')
        total = expected_size if expected_size is not None else (length or 0)
        limit = expected_size if expected_size is not None else MAX_ASSET_BYTES
        with open(part, 'wb') as f:
            while True:
                try:
                    chunk = resp.read(CHUNK_SIZE)
                except OSError as e:
                    raise UpdateError(f'下载更新包中断：{e}') from None
                if not chunk:
                    break
                received += len(chunk)
                if received > limit:
                    raise UpdateError('更新包大小超出预期，已取消更新')
                f.write(chunk)
                digest.update(chunk)
                if progress:
                    progress(received, total)
    if expected_size is not None and received != expected_size:
        raise UpdateError('更新包下载不完整，已取消更新')
    return digest.hexdigest()


def download_and_verify(version: str, package: dict, sums: dict,
                        progress: Optional[ProgressCallback] = None,
                        redownload: bool = False) -> Path:
    """Download ``package`` into ``updates/<version>/`` and verify SHA-256."""
    name = package['name']
    if PurePosixPath(name).name != name or Path(name).name != name or name in ('.', '..'):
        raise UpdateError(f'更新包文件名不合法：{name}')
    if parse_version(version) is None:
        raise UpdateError(f'版本号不合法：{version}')
    dest_dir = runtime.updates_dir() / version
    final = dest_dir / name
    part = dest_dir / f'{name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.part'
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise UpdateError(f'无法创建下载目录：{e}') from None

    expected = _fetch_expected_digest(sums, name)
    if not redownload and final.is_file():
        if _sha256_file(final) == expected:
            if progress:
                progress(final.stat().st_size, final.stat().st_size)
            return final
        _remove_quietly(final)

    try:
        actual = _stream_to(package['url'], part, package.get('size'), progress)
        if status()['state'] == 'downloading':
            _set_status(state='verifying')
        if actual != expected:
            raise UpdateError('更新包 SHA-256 校验失败，文件可能已损坏或被篡改，已取消更新')
        os.replace(part, final)
    except UpdateError:
        _remove_quietly(part)
        raise
    except OSError as e:
        _remove_quietly(part)
        raise UpdateError(f'保存更新包失败：{e}') from None
    return final


# ---------------------------------------------------------------- safe extraction

def _inside(root: str, rel: str) -> str:
    rel = rel.replace('\\', '/')
    if not rel or rel.startswith('/') or re.match(r'^[A-Za-z]:', rel) or '..' in rel.split('/'):
        raise UpdateError(f'更新包包含不安全的路径：{rel}')
    target = os.path.normpath(os.path.join(root, *rel.split('/')))
    if os.path.commonpath([root, target]) != root:
        raise UpdateError(f'更新包包含不安全的路径：{rel}')
    return target


def safe_extract(archive: Path, dest: Path) -> None:
    """Extract a .zip/.tar.gz, rejecting path traversal, unsafe links and devices."""
    dest.mkdir(parents=True, exist_ok=True)
    root = os.path.normpath(str(dest.resolve()))
    if archive.name.endswith('.zip'):
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                _inside(root, info.filename)
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise UpdateError(f'更新包包含不支持的符号链接：{info.filename}')
            zf.extractall(root)
        return
    if not archive.name.endswith(('.tar.gz', '.tgz')):
        raise UpdateError(f'不支持的更新包格式：{archive.name}')
    with tarfile.open(archive, 'r:gz') as tf:
        members = tf.getmembers()
        for m in members:
            target = _inside(root, m.name)
            if m.issym():
                link = m.linkname.replace('\\', '/')
                if link.startswith('/') or re.match(r'^[A-Za-z]:', link):
                    raise UpdateError(f'更新包包含不安全的链接：{m.name}')
                resolved = os.path.normpath(os.path.join(os.path.dirname(target), *link.split('/')))
                if os.path.commonpath([root, resolved]) != root:
                    raise UpdateError(f'更新包包含不安全的链接：{m.name}')
            elif m.islnk():
                _inside(root, m.linkname)
            elif not (m.isfile() or m.isdir()):
                raise UpdateError(f'更新包包含不支持的文件类型：{m.name}')
        if hasattr(tarfile, 'data_filter'):
            tf.extractall(root, members=members, filter='data')
        else:
            tf.extractall(root, members=members)


# ---------------------------------------------------------------- process helpers

def _spawn_detached(argv: List[str], cwd: Optional[str] = None,
                    new_console: bool = False) -> subprocess.Popen:
    kwargs = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL, close_fds=True, cwd=cwd)
    if os.name != 'nt':
        return subprocess.Popen(argv, start_new_session=True, **kwargs)
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | (
        subprocess.CREATE_NEW_CONSOLE if new_console else subprocess.DETACHED_PROCESS)
    try:
        return subprocess.Popen(argv, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                                **kwargs)
    except OSError:  # the parent job may forbid breakaway
        return subprocess.Popen(argv, creationflags=flags, **kwargs)


def _executable_name(stem: str) -> str:
    return stem + '.exe' if os.name == 'nt' else stem


def _ensure_writable(directory: Path) -> None:
    probe = directory / f'.jmv-write-test-{os.getpid()}'
    try:
        probe.write_bytes(b'')
        probe.unlink()
    except OSError:
        raise UpdateError(f'程序目录不可写，请手动下载新版本替换：{directory}') from None


# ---------------------------------------------------------------- apply

def _launch_installer(installer: Path, relaunch: bool, interactive: bool) -> None:
    log_path = runtime.updates_dir() / 'install.log'
    argv = [str(installer), '/SILENT' if interactive else '/VERYSILENT',
            '/SUPPRESSMSGBOXES', '/NORESTART', '/CLOSEAPPLICATIONS']
    if relaunch:
        argv.append('/RELAUNCH=1')
    argv.append(f'/LOG={log_path}')
    try:
        _spawn_detached(argv, cwd=str(installer.parent))
    except OSError as e:
        raise UpdateError(f'无法启动安装程序：{e}') from None


def _launch_portable(version: str, archive: Path, relaunch: bool) -> None:
    target = runtime.exe_dir()
    _ensure_writable(target)
    staged_root = runtime.updates_dir() / version / 'staged'
    _remove_quietly(staged_root)
    try:
        safe_extract(archive, staged_root)
    except (OSError, zipfile.BadZipFile, tarfile.TarError) as e:
        raise UpdateError(f'解压更新包失败：{e}') from None
    package_dir = staged_root / PACKAGE_DIR_NAME
    helper = package_dir / _executable_name('jms')
    if not helper.is_file():
        raise UpdateError('更新包结构不正确：缺少 jms 可执行文件')
    if os.name != 'nt':
        helper.chmod(helper.stat().st_mode | 0o755)
    argv = [str(helper), runtime.INTERNAL_FLAG, 'apply-update', str(target), str(os.getpid()),
            '--staged-dir', str(package_dir)]
    if relaunch:
        argv += ['--relaunch-exe', Path(sys.executable).name,
                 '--relaunch-cwd', os.getcwd(), '--', *sys.argv[1:]]
    try:
        _spawn_detached(argv, cwd=str(package_dir))
    except OSError as e:
        raise UpdateError(f'无法启动更新助手：{e}') from None


def launch_update(kind: str, version: str, package_path: Path, relaunch: bool,
                  interactive: bool = False) -> None:
    """Hand over to the installer / apply helper. The caller must then exit."""
    if kind == 'setup':
        _launch_installer(package_path, relaunch, interactive)
    elif kind in ('portable', 'frozen'):
        _launch_portable(version, package_path, relaunch)
    else:
        raise UpdateError('当前运行模式不支持自动安装更新')


def _current_plan() -> Tuple[str, str, dict, dict]:
    """``(kind, version, package, sums)`` from the cached check result."""
    result = cached_result()
    if not result['can_apply']:
        if result['kind'] == 'pip':
            raise UpdateError(f'pip 安装请运行：{PIP_COMMAND}')
        if not result['available']:
            raise UpdateError(result['error'] or '当前没有可安装的新版本，请先检查更新')
        raise UpdateError(result['error'] or '新版本安装包尚未就绪，请稍后再试或前往发布页下载')
    cache = _usable_cache(result['kind'])
    package, sums = _resolve_assets(result['kind'], cache['release'])
    return result['kind'], result['latest'], package, sums


def _apply_worker(kind: str, version: str, package: dict, sums: dict,
                  relaunch: bool, file_lock: _ApplyFileLock) -> None:
    try:
        path = download_and_verify(version, package, sums, progress=_status_progress)
        _set_status(state='ready', progress=100)
        _set_status(state='applying')
        launch_update(kind, version, path, relaunch=relaunch)
        runtime.request_shutdown(delay=0.5)
    except UpdateError as e:
        _set_status(state='error', error=str(e))
    except Exception as e:
        logger.exception('update apply failed')
        _set_status(state='error', error=f'更新失败：{e}')
    finally:
        file_lock.release()


def begin_apply(*, desktop_mode: bool = True) -> dict:
    """Start downloading + applying the cached check result (user action only).

    When ``kind == 'setup'`` and ``desktop_mode`` is False (CLI ``jms.exe``
    serving web UI with custom flags), ``/RELAUNCH=1`` is omitted so the
    installer never replaces a hardened CLI session with the default GUI.
    Raises UpdateError when nothing can be applied; returns the status.
    """
    with _apply_lock:
        current = status()
        if current['state'] in BUSY_STATES:
            return current
        kind, version, package, sums = _current_plan()
        file_lock = _acquire_apply_lock()
        relaunch_manual = (kind == 'setup' and not desktop_mode)
        manual_msg = CLI_SETUP_RELAUNCH_NOTE if relaunch_manual else None
        with _status_lock:
            _status.clear()
            _status.update(_idle_status())
            _status.update(state='downloading', version=version, total=package['size'] or 0,
                           relaunch_manual=relaunch_manual, message=manual_msg)
        try:
            threading.Thread(
                target=_apply_worker,
                args=(kind, version, package, sums, not relaunch_manual, file_lock),
                name='jmv-update-apply', daemon=True,
            ).start()
        except BaseException:
            file_lock.release()
            raise
        return status()


# ---------------------------------------------------------------- apply helper (new version)

RETRY_ATTEMPTS = 10
RETRY_DELAY = 0.5


def _helper_logger() -> logging.Logger:
    log = logging.getLogger('jm_view_server.updater.helper')
    if not log.handlers:
        log.setLevel(logging.INFO)
        try:
            runtime.updates_dir().mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(runtime.updates_dir() / 'apply-update.log', encoding='utf-8')
            handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
            log.addHandler(handler)
        except OSError:
            log.addHandler(logging.NullHandler())
    return log


def _wait_pid_exit(pid: int, timeout: float) -> bool:
    import psutil
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True
    try:
        proc.wait(timeout=timeout)
    except psutil.TimeoutExpired:
        return False
    except psutil.NoSuchProcess:
        pass
    return True


def _retry(action: Callable[[], None]) -> None:
    for attempt in range(RETRY_ATTEMPTS):
        try:
            action()
            return
        except OSError:
            if attempt == RETRY_ATTEMPTS - 1:
                raise
            time.sleep(RETRY_DELAY)


def _remove_entry(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def _copy_entry(src: Path, dst: Path) -> None:
    if src.is_symlink():
        os.symlink(os.readlink(src), dst)
    elif src.is_dir():
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst)


def _allocate_backup_dir(target: Path) -> Tuple[str, Path]:
    base = f'{runtime.BACKUP_DIR_PREFIX}{int(time.time() * 1000)}-{os.getpid()}'
    candidate = target / base
    if not (candidate.exists() or candidate.is_symlink()):
        return base, candidate
    unique = f'{base}-{uuid.uuid4().hex[:6]}'
    return unique, target / unique


def _record_backup_manifest(target: Path, backup_name: str) -> None:
    manifest = target / runtime.OLD_ENTRIES_MANIFEST
    existing: List[str] = []
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding='utf-8'))
            raw = data.get('old_entries') if isinstance(data, dict) else None
            if isinstance(raw, list):
                existing = [n for n in raw if runtime._is_valid_backup_entry(n)
                            and (target / n).exists()]
        except (OSError, ValueError):
            existing = []
    if backup_name not in existing:
        existing.append(backup_name)
    try:
        manifest.write_text(json.dumps({'old_entries': existing}), encoding='utf-8')
    except OSError:
        pass


def swap_directories(target: Path, staged: Path) -> List[str]:
    """Replace the entries of ``target`` that the new package ships.

    Every replaced entry is moved into a unique ``.jmv-backup-<ts>-<pid>/``
    directory inside ``target`` (never touching pre-existing ``*.old`` files)
    and recorded in ``.jmv-update-old.json``; new entries are copied. Any
    failure restores ``target`` exactly. Returns the created backup dir name(s).
    """
    names = sorted(p.name for p in staged.iterdir()
                   if p.name not in ('updates', runtime.OLD_ENTRIES_MANIFEST)
                   and not p.name.startswith(runtime.BACKUP_DIR_PREFIX))
    if not names:
        raise UpdateError('更新包为空')
    backup_name, backup_dir = _allocate_backup_dir(target)
    backup_created = False
    renamed: List[Tuple[Path, Path]] = []
    installed: List[Path] = []
    try:
        for name in names:
            current = target / name
            if current.exists() or current.is_symlink():
                if not backup_created:
                    backup_dir.mkdir()
                    backup_created = True
                backup = backup_dir / name
                _retry(lambda c=current, b=backup: os.replace(c, b))
                renamed.append((current, backup))
        for name in names:
            destination = target / name
            installed.append(destination)
            _copy_entry(staged / name, destination)
    except BaseException:
        for destination in reversed(installed):
            try:
                _remove_entry(destination)
            except OSError:
                pass
        for current, backup in reversed(renamed):
            _retry(lambda c=current, b=backup: os.replace(b, c))
        if backup_created:
            try:
                backup_dir.rmdir()
            except OSError:
                pass
        raise
    if not backup_created:
        return []
    _record_backup_manifest(target, backup_name)
    return [backup_name]


def _relaunch(target: Path, exe_name: str, args: List[str], log: logging.Logger,
              relaunch_cwd: Optional[str] = None) -> None:
    exe = target / exe_name
    if Path(exe_name).name != exe_name or not exe.is_file():
        log.error('relaunch target missing: %s', exe_name)
        return
    cwd = relaunch_cwd if (relaunch_cwd and os.path.isdir(relaunch_cwd)) else str(target)
    try:
        _spawn_detached([str(exe), *args], cwd=cwd,
                        new_console=(os.name == 'nt' and exe_name.lower() == 'jms.exe'))
        log.info('relaunched %s (cwd=%s)', exe_name, cwd)
    except OSError:
        log.exception('relaunch failed')


def run_apply_helper(args: List[str]) -> int:
    """``--jmv-internal apply-update <target_dir> <pid> [--staged-dir D]
    [--relaunch-exe NAME [--relaunch-cwd CWD] [-- ARGS...]]``."""
    log = _helper_logger()
    relaunch_args: List[str] = []
    if '--' in args:
        split = args.index('--')
        args, relaunch_args = args[:split], args[split + 1:]
    parser = argparse.ArgumentParser(prog='jms --jmv-internal apply-update', add_help=False)
    parser.add_argument('target_dir')
    parser.add_argument('pid', type=int)
    parser.add_argument('--staged-dir')
    parser.add_argument('--relaunch-exe')
    parser.add_argument('--relaunch-cwd')
    parser.add_argument('--wait-timeout', type=float, default=30.0)
    try:
        ns = parser.parse_args(args)
    except SystemExit:
        log.error('invalid apply-update arguments: %r', args)
        return 2

    target = Path(ns.target_dir)
    staged = Path(ns.staged_dir) if ns.staged_dir else runtime.exe_dir()
    if not (target.is_absolute() and target.is_dir() and staged.is_dir()):
        log.error('invalid directories: target=%s staged=%s', target, staged)
        return 2
    if os.path.normcase(str(target.resolve())) == os.path.normcase(str(staged.resolve())):
        log.error('staged dir equals target dir')
        return 2
    if not (target / _executable_name('jms')).is_file():
        log.error('target does not look like a jm-view-server install: %s', target)
        return 2

    log.info('waiting for pid %s to exit', ns.pid)
    if not _wait_pid_exit(ns.pid, ns.wait_timeout):
        log.error('pid %s did not exit within %.0fs; update aborted', ns.pid, ns.wait_timeout)
        return 3
    try:
        old = swap_directories(target, staged)
    except Exception:
        log.exception('update failed; previous version restored')
        if ns.relaunch_exe:
            _relaunch(target, ns.relaunch_exe, relaunch_args, log, ns.relaunch_cwd)
        return 1
    log.info('update applied to %s (old entries: %s)', target, old)
    if ns.relaunch_exe:
        _relaunch(target, ns.relaunch_exe, relaunch_args, log, ns.relaunch_cwd)
    return 0


# ---------------------------------------------------------------- CLI

def _print_progress(downloaded: int, total: int) -> None:
    if total:
        sys.stderr.write(f'\r下载中 {downloaded * 100 // total:3d}%  '
                         f'{downloaded / 1048576:.1f}/{total / 1048576:.1f} MB')
    else:
        sys.stderr.write(f'\r下载中 {downloaded / 1048576:.1f} MB')
    sys.stderr.flush()


def run_update_cli(argv: List[str]) -> int:
    """``jms update``. Exit codes: 0 ok/up to date, 10 update available, 1 error."""
    parser = argparse.ArgumentParser(prog='jms update', description='检查并安装 jm-view-server 新版本')
    parser.add_argument('--check', action='store_true', help='只检查：0=已是最新，10=有新版本，1=出错')
    parser.add_argument('-y', '--yes', action='store_true', help='不询问，直接下载并安装')
    parser.add_argument('--force', action='store_true', help='忽略已下载的安装包，重新下载')
    ns = parser.parse_args(argv)

    kind = runtime.install_kind()
    if feed_url(kind) is None:
        print('当前为源码模式运行，不支持自动更新，请使用 git pull 更新。')
        return 0
    result = check(force=True)
    print(f'当前版本：v{result["current"]}（{KIND_LABELS.get(kind, kind)}）')
    if result['error'] and not result['available']:
        print(result['error'], file=sys.stderr)
        return 1
    if not result['available']:
        print('已是最新版本。')
        return 0
    print(f'发现新版本：v{result["latest"]}  {result["html_url"]}')
    notes = result['notes'].strip()
    if notes:
        lines = notes.splitlines()
        print('\n'.join(lines[:20]) + ('\n…' if len(lines) > 20 else ''))
    if ns.check:
        return 10
    if kind == 'pip':
        print(f'请运行以下命令更新：\n  {PIP_COMMAND}')
        return 10
    if not result['can_apply']:
        print(result['error'] or '新版本安装包尚未就绪，请稍后再试或前往发布页下载。', file=sys.stderr)
        return 1
    if not ns.yes:
        if not sys.stdin or not sys.stdin.isatty():
            print('非交互环境请加 -y 确认安装。')
            return 10
        try:
            answer = input('是否立即下载并安装？[y/N] ').strip().lower()
        except EOFError:
            answer = ''
        if answer not in ('y', 'yes'):
            print('已取消。')
            return 10
    try:
        with _acquire_apply_lock():
            _, version, package, sums = _current_plan()
            path = download_and_verify(version, package, sums, progress=_print_progress,
                                       redownload=ns.force)
            sys.stderr.write('\n')
            launch_update(kind, version, path, relaunch=False, interactive=True)
    except UpdateError as e:
        sys.stderr.write('\n')
        print(f'更新失败：{e}', file=sys.stderr)
        return 1
    if kind == 'setup':
        print('安装程序已启动，会自动关闭正在运行的 jm-view-server 并完成安装。')
    else:
        print('更新助手已启动，本命令退出后将替换程序文件；日志见 '
              f'{runtime.updates_dir() / "apply-update.log"}')
    return 0
