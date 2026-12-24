"""Updater: versions, cache/ETag, URL policy, SHA-256, safe extraction, swap/rollback, routes.

All network traffic goes to an in-process fake release server on loopback,
enabled through ``JMV_UPDATE_FEED`` exactly like the local E2E procedure.
"""
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from jm_view_server import runtime, updater
from jm_view_server.routes import update as update_routes

JMS = updater._executable_name('jms')
DOC_ADDR = '192.0.2.10'  # TEST-NET-1, never a real client


# ---------------------------------------------------------------- fixtures

@pytest.fixture(autouse=True)
def update_env(tmp_path, monkeypatch):
    monkeypatch.setenv('JMV_DATA_HOME', str(tmp_path / 'data-home'))
    for name in ('JMV_UPDATE_FEED', 'JMV_NO_UPDATE_CHECK', 'HTTP_PROXY', 'http_proxy',
                 'HTTPS_PROXY', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('NO_PROXY', '127.0.0.1,localhost')
    monkeypatch.setattr(runtime, 'platform_asset_key', lambda: 'windows-x64')
    monkeypatch.setattr(updater, 'RETRY_DELAY', 0.01)
    updater._set_status(**updater._idle_status())
    yield
    updater._set_status(**updater._idle_status())


def set_kind(monkeypatch, kind):
    monkeypatch.setattr(runtime, 'install_kind', lambda: kind)


class FakeFeed:
    def __init__(self, base):
        self.base = base
        self.routes = {}
        self.requests = []

    def hits(self, path):
        return [headers for p, headers in self.requests if p == path]

    def publish(self, version, files, sums=None, include_sums=True, etag='"r1"'):
        assets = []
        for name, data in files.items():
            self.routes['/dl/' + name] = (200, {}, data)
            assets.append({'name': name, 'browser_download_url': f'{self.base}/dl/{name}',
                           'size': len(data)})
        if include_sums:
            if sums is None:
                sums = ''.join(f'{hashlib.sha256(d).hexdigest()}  {n}\n' for n, d in files.items())
            self.routes['/dl/SHA256SUMS.txt'] = (200, {}, sums.encode('utf-8'))
            assets.append({'name': 'SHA256SUMS.txt', 'size': len(sums),
                           'browser_download_url': f'{self.base}/dl/SHA256SUMS.txt'})
        release = {
            'tag_name': f'v{version}', 'body': f'Release {version}\n- fixes',
            'html_url': f'https://github.com/hect0x7/jm-view-server/releases/tag/v{version}',
            'published_at': '2026-01-01T00:00:00Z', 'assets': assets,
        }
        self.routes['/releases/latest'] = (
            200, {'ETag': etag, 'Content-Type': 'application/json'}, json.dumps(release).encode())


@pytest.fixture
def feed(monkeypatch):
    holder = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            fake = holder['feed']
            fake.requests.append((self.path, dict(self.headers)))
            route = fake.routes.get(self.path)
            if route is None:
                self.send_response(404)
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            code, headers, body = route
            etag = headers.get('ETag')
            if etag and self.headers.get('If-None-Match') == etag:
                self.send_response(304)
                self.send_header('ETag', etag)
                self.end_headers()
                return
            self.send_response(code)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    fake = FakeFeed(f'http://127.0.0.1:{httpd.server_address[1]}')
    holder['feed'] = fake
    monkeypatch.setenv('JMV_UPDATE_FEED', fake.base + '/releases/latest')
    yield fake
    httpd.shutdown()
    httpd.server_close()


def portable_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        for rel, data in files.items():
            zf.writestr('jm-view-server/' + rel, data)
    return buf.getvalue()


def make_install(root, version_text):
    root.mkdir(parents=True, exist_ok=True)
    (root / JMS).write_text(version_text, encoding='utf-8')
    (root / '_internal').mkdir()
    (root / '_internal' / 'old_only.txt').write_text(version_text, encoding='utf-8')
    (root / 'my-comic-list.txt').write_text('user data', encoding='utf-8')
    return root


def make_staged(root, version_text):
    root.mkdir(parents=True, exist_ok=True)
    (root / JMS).write_text(version_text, encoding='utf-8')
    (root / '_internal').mkdir()
    (root / '_internal' / 'new_only.txt').write_text(version_text, encoding='utf-8')
    return root


def wait_for(predicate, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def update_client(server):
    update_routes.register(server)
    update_routes.register(server)  # idempotent
    return server.app.test_client()


# ---------------------------------------------------------------- versions & parsing

@pytest.mark.parametrize('text, expected', [
    ('1.2.3', (1, 2, 3)), ('v0.4.0', (0, 4, 0)), (' v10.20.30 ', (10, 20, 30)),
    ('1.2', None), ('1.2.3rc1', None), ('V1.2.3', None), ('1.2.3.4', None), (None, None),
])
def test_parse_version(text, expected):
    assert updater.parse_version(text) == expected


def test_is_newer():
    assert updater.is_newer('0.4.10', '0.4.9')
    assert updater.is_newer('v1.0.0', '0.99.99')
    assert not updater.is_newer('0.4.0', '0.4.0')
    assert not updater.is_newer('0.3.0', '0.4.0')
    assert not updater.is_newer('nightly', '0.4.0')


def test_parse_sha256sums():
    a, b = 'a' * 64, 'B' * 64
    sums = updater.parse_sha256sums(f'# comment\n{a}  one.zip\n{b} *dist/two.exe\nbroken line\n')
    assert sums == {'one.zip': a, 'two.exe': 'b' * 64}


def test_asset_names():
    assert updater.asset_name('setup', '0.4.1', 'windows-x64') == \
        'jm-view-server-0.4.1-windows-x64-setup.exe'
    assert updater.asset_name('portable', '0.4.1', 'windows-x64') == \
        'jm-view-server-0.4.1-windows-x64-portable.zip'
    assert updater.asset_name('frozen', '0.4.1', 'macos-arm64') == \
        'jm-view-server-0.4.1-macos-arm64.tar.gz'
    assert updater.asset_name('frozen', '0.4.1', 'linux-x64') == \
        'jm-view-server-0.4.1-linux-x64.tar.gz'
    assert updater.asset_name('setup', '0.4.1', 'linux-x64') is None
    assert updater.asset_name('pip', '0.4.1', 'windows-x64') is None


# ---------------------------------------------------------------- URL policy

def test_download_host_allowlist(monkeypatch):
    for ok in ('https://github.com/hect0x7/jm-view-server/releases/download/v1.0.0/a.zip',
               'https://objects.githubusercontent.com/x', 'https://release-assets.githubusercontent.com/x'):
        updater.check_download_url(ok)
    for bad in ('http://github.com/x', 'https://evil.example.com/x', 'https://github.com.evil.example/x',
                'file:///etc/passwd', 'http://127.0.0.1:9/x', 'http://localhost/x'):
        with pytest.raises(updater.UpdateError):
            updater.check_download_url(bad)
    with pytest.raises(updater.UpdateError):
        updater.check_feed_url('http://127.0.0.1:9/releases/latest')

    monkeypatch.setenv('JMV_UPDATE_FEED', 'http://127.0.0.1:9/releases/latest')
    updater.check_download_url('http://127.0.0.1:9/x')
    updater.check_download_url('http://localhost:9/x')
    updater.check_feed_url('http://127.0.0.1:9/releases/latest')
    with pytest.raises(updater.UpdateError):
        updater.check_download_url('http://192.0.2.1/x')
    with pytest.raises(updater.UpdateError):
        updater.check_download_url('https://evil.example.com/x')


def test_redirect_to_foreign_host_is_rejected(monkeypatch, feed):
    set_kind(monkeypatch, 'portable')
    data = portable_zip({JMS: b'new'})
    name = 'jm-view-server-99.0.0-windows-x64-portable.zip'
    feed.publish('99.0.0', {name: data})
    feed.routes['/dl/' + name] = (302, {'Location': 'https://evil.example.com/payload.zip'}, b'')
    assert updater.check()['can_apply']
    _, version, package, sums = updater._current_plan()
    with pytest.raises(updater.UpdateError, match='拒绝'):
        updater.download_and_verify(version, package, sums)
    assert not list((runtime.updates_dir() / '99.0.0').iterdir())


# ---------------------------------------------------------------- check & cache

def test_check_cache_and_etag(monkeypatch, feed):
    set_kind(monkeypatch, 'portable')
    feed.publish('99.0.0', {'jm-view-server-99.0.0-windows-x64-portable.zip': b'zip'})

    first = updater.check()
    assert first['available'] and first['can_apply'] and first['latest'] == '99.0.0'
    assert first['kind'] == 'portable' and first['error'] is None
    assert first['notes'].startswith('Release 99.0.0')
    assert first['asset']['name'] == 'jm-view-server-99.0.0-windows-x64-portable.zip'
    assert first['download_url'] == first['asset']['download_url'] == \
        f'{feed.base}/dl/jm-view-server-99.0.0-windows-x64-portable.zip'
    assert first['feed_url'] == feed.base + '/releases/latest'
    assert first['default_feed_url'] == updater.GITHUB_LATEST_URL
    assert first['custom_feed_url'] == '' and first['auto_check'] is True
    assert first['sha256_verified_required'] is True
    assert first['pip_command'] is None
    assert set(first) == {'current', 'latest', 'available', 'kind', 'can_apply', 'notes', 'html_url',
                          'published_at', 'asset', 'download_url', 'sha256_verified_required',
                          'feed_url', 'default_feed_url', 'custom_feed_url', 'auto_check',
                          'checked_at', 'error', 'pip_command'}
    assert len(feed.hits('/releases/latest')) == 1

    assert updater.check() == first  # fresh cache, no request
    assert len(feed.hits('/releases/latest')) == 1

    cache_path = runtime.data_home() / 'update_cache.json'
    cache = json.loads(cache_path.read_text(encoding='utf-8'))
    assert cache['etag'] == '"r1"'
    cache['checked_at'] -= 2 * updater.CACHE_TTL
    cache_path.write_text(json.dumps(cache), encoding='utf-8')

    refreshed = updater.check()
    hits = feed.hits('/releases/latest')
    assert len(hits) == 2 and hits[1].get('If-None-Match') == '"r1"'  # answered 304
    assert refreshed['latest'] == '99.0.0' and refreshed['can_apply']
    new_cache = json.loads(cache_path.read_text(encoding='utf-8'))
    assert time.time() - new_cache['checked_at'] < 60

    assert updater.cached_summary() == {'available': True, 'latest': '99.0.0'}


def test_check_up_to_date_and_missing_assets(monkeypatch, feed):
    set_kind(monkeypatch, 'portable')
    assert updater.cached_summary() == {'available': False, 'latest': None}
    feed.publish('0.0.1', {})
    result = updater.check(force=True)
    assert not result['available'] and not result['can_apply']

    feed.publish('99.0.0', {'jm-view-server-99.0.0-linux-x64.tar.gz': b'x'}, etag='"r2"')
    result = updater.check(force=True)
    assert result['available'] and not result['can_apply'] and result['asset'] is None

    feed.publish('99.0.0', {'jm-view-server-99.0.0-windows-x64-portable.zip': b'x'},
                 include_sums=False, etag='"r3"')
    assert not updater.check(force=True)['can_apply']


def test_pending_assets_use_15min_cache_ttl(monkeypatch, feed):
    set_kind(monkeypatch, 'portable')
    feed.publish('99.0.0', {}, include_sums=False, etag='"pending"')
    first = updater.check()
    assert first['available'] is True and first['can_apply'] is False
    assert len(feed.hits('/releases/latest')) == 1

    # Fresh within 15m -> served from cache without hitting the feed.
    assert updater.check()['can_apply'] is False
    assert len(feed.hits('/releases/latest')) == 1

    # Aged past 15m (still well below 24h) -> stale because assets were missing!
    cache_path = runtime.data_home() / 'update_cache.json'
    cache = json.loads(cache_path.read_text(encoding='utf-8'))
    cache['checked_at'] -= updater.PENDING_ASSETS_CACHE_TTL + 5
    cache_path.write_text(json.dumps(cache), encoding='utf-8')

    feed.publish('99.0.0', {'jm-view-server-99.0.0-windows-x64-portable.zip': b'zip'},
                 etag='"ready"')
    refreshed = updater.check()
    assert len(feed.hits('/releases/latest')) == 2
    assert refreshed['available'] is True and refreshed['can_apply'] is True


def test_inflight_check_skips_saving_when_feed_changed(monkeypatch):
    set_kind(monkeypatch, 'portable')
    monkeypatch.delenv('JMV_UPDATE_FEED', raising=False)

    def switching_fetch(kind, etag=None, url=None):
        assert url == updater.GITHUB_LATEST_URL
        updater.save_settings(custom_feed_url='https://mirror.example.com/latest')
        return ({'latest': '99.0.0', 'notes': 'old feed', 'html_url': updater.RELEASES_PAGE_URL,
                 'published_at': None, 'assets': []}, '"e1"')

    monkeypatch.setattr(updater, 'fetch_release', switching_fetch)
    res = updater.check(force=True)
    assert res['latest'] == '99.0.0'
    # The cache for the newly saved custom feed must NOT be poisoned.
    assert not (runtime.data_home() / 'update_cache.json').exists()
    assert updater.cached_result()['latest'] is None


def test_check_error_keeps_last_result(monkeypatch, feed):
    set_kind(monkeypatch, 'setup')
    feed.routes['/releases/latest'] = (500, {}, b'boom')
    result = updater.check()
    assert result['error'] and not result['available'] and result['checked_at'] is None

    feed.publish('99.0.0', {'jm-view-server-99.0.0-windows-x64-setup.exe': b'exe'})
    assert updater.check()['can_apply']
    feed.routes['/releases/latest'] = (403, {}, b'rate limited')
    result = updater.check(force=True)
    assert '频率' in result['error'] and result['available'] and result['latest'] == '99.0.0'


def test_pip_kind_uses_pypi_format(monkeypatch, feed):
    set_kind(monkeypatch, 'pip')
    feed.routes['/releases/latest'] = (200, {}, json.dumps({
        'info': {'version': '99.0.0'},
        'urls': [{'upload_time_iso_8601': '2026-01-01T00:00:00Z'}],
    }).encode())
    result = updater.check()
    assert result['available'] and not result['can_apply']
    assert result['pip_command'] == updater.PIP_COMMAND
    assert result['html_url'] == 'https://pypi.org/project/jm-view-server/99.0.0/'
    with pytest.raises(updater.UpdateError, match='pip'):
        updater.begin_apply()
    assert updater.run_update_cli([]) == 10


def test_source_kind_never_checks(monkeypatch, feed):
    set_kind(monkeypatch, 'source')
    result = updater.check(force=True)
    assert result['kind'] == 'source' and not result['available'] and not result['can_apply']
    assert updater.start_background_check() is False
    assert updater.run_update_cli(['--check']) == 0
    assert feed.requests == []


def test_background_check(monkeypatch, feed):
    set_kind(monkeypatch, 'portable')
    feed.publish('99.0.0', {'jm-view-server-99.0.0-windows-x64-portable.zip': b'zip'})
    assert updater.is_auto_check_enabled() is True
    monkeypatch.setenv('JMV_NO_UPDATE_CHECK', '1')
    assert updater.is_auto_check_enabled() is False
    assert updater.start_background_check() is False
    monkeypatch.delenv('JMV_NO_UPDATE_CHECK')
    updater.save_settings(auto_check=False)
    assert updater.is_auto_check_enabled() is False
    assert updater.start_background_check() is False
    assert updater.cached_result(refresh_if_stale=True)['available'] is False
    assert feed.requests == []
    assert updater.start_background_check(force=True) is True  # user action ignores the switch
    assert wait_for(lambda: updater.cached_summary()['available'])


def test_cli_check_exit_codes(monkeypatch, feed):
    set_kind(monkeypatch, 'portable')
    feed.routes['/releases/latest'] = (500, {}, b'')
    assert updater.run_update_cli(['--check']) == 1
    feed.publish('0.0.1', {})
    assert updater.run_update_cli(['--check']) == 0
    feed.publish('99.0.0', {'jm-view-server-99.0.0-windows-x64-portable.zip': b'zip'}, etag='"r2"')
    assert updater.run_update_cli(['--check']) == 10


# ---------------------------------------------------------------- download & verify

def _plan(monkeypatch, feed, files, **publish_kwargs):
    set_kind(monkeypatch, 'portable')
    feed.publish('99.0.0', files, **publish_kwargs)
    assert updater.check(force=True)['can_apply']
    return updater._current_plan()


def test_download_verifies_sha256(monkeypatch, feed):
    data = portable_zip({JMS: b'new'})
    name = 'jm-view-server-99.0.0-windows-x64-portable.zip'
    _, version, package, sums = _plan(monkeypatch, feed, {name: data})
    seen = []
    path = updater.download_and_verify(version, package, sums, progress=lambda d, t: seen.append((d, t)))
    assert path == runtime.updates_dir() / '99.0.0' / name
    assert path.read_bytes() == data and seen[-1] == (len(data), len(data))
    assert not (path.parent / (name + '.part')).exists()

    downloads = len(feed.hits('/dl/' + name))
    assert updater.download_and_verify(version, package, sums) == path  # verified copy reused
    assert len(feed.hits('/dl/' + name)) == downloads


def test_tampered_sha256_is_rejected(monkeypatch, feed):
    data = portable_zip({JMS: b'new'})
    name = 'jm-view-server-99.0.0-windows-x64-portable.zip'
    digest = hashlib.sha256(data).hexdigest()
    tampered = ('0' if digest[0] != '0' else '1') + digest[1:]
    _, version, package, sums = _plan(monkeypatch, feed, {name: data}, sums=f'{tampered}  {name}\n')
    with pytest.raises(updater.UpdateError, match='SHA-256'):
        updater.download_and_verify(version, package, sums)
    assert list((runtime.updates_dir() / '99.0.0').iterdir()) == []


def test_missing_checksum_entry_is_rejected(monkeypatch, feed):
    name = 'jm-view-server-99.0.0-windows-x64-portable.zip'
    _, version, package, sums = _plan(monkeypatch, feed, {name: b'zip'},
                                      sums=f'{"a" * 64}  other-file.zip\n')
    with pytest.raises(updater.UpdateError, match='校验值'):
        updater.download_and_verify(version, package, sums)
    assert feed.hits('/dl/' + name) == []


def test_size_mismatch_is_rejected(monkeypatch, feed):
    name = 'jm-view-server-99.0.0-windows-x64-portable.zip'
    _, version, package, sums = _plan(monkeypatch, feed, {name: b'zip-bytes'})
    package = dict(package, size=package['size'] + 5)
    with pytest.raises(updater.UpdateError):
        updater.download_and_verify(version, package, sums)
    assert list((runtime.updates_dir() / '99.0.0').iterdir()) == []


# ---------------------------------------------------------------- safe extraction

@pytest.mark.parametrize('evil', ['../evil.txt', 'jm-view-server/../../evil.txt',
                                  '/abs-evil.txt', 'C:/evil.txt', '..\\evil.txt'])
def test_zip_slip_is_rejected(tmp_path, evil):
    archive = tmp_path / 'bad.zip'
    with zipfile.ZipFile(archive, 'w') as zf:
        zf.writestr('jm-view-server/ok.txt', b'ok')
        zf.writestr(evil, b'evil')
    dest = tmp_path / 'out' / 'staged'
    with pytest.raises(updater.UpdateError):
        updater.safe_extract(archive, dest)
    assert not (tmp_path / 'out' / 'evil.txt').exists()
    assert not (tmp_path / 'evil.txt').exists()
    assert not (dest / 'jm-view-server' / 'ok.txt').exists()


def _tar(tmp_path, members):
    archive = tmp_path / 'pkg.tar.gz'
    with tarfile.open(archive, 'w:gz') as tf:
        for info, data in members:
            tf.addfile(info, io.BytesIO(data) if data is not None else None)
    return archive


def test_tar_extracts_and_rejects_unsafe_links(tmp_path):
    good = tarfile.TarInfo('jm-view-server/jms')
    good.size, good.mode = 3, 0o755
    inner = tarfile.TarInfo('jm-view-server/_internal/link')
    inner.type, inner.linkname = tarfile.SYMTYPE, '../jms'
    archive = _tar(tmp_path, [(good, b'new'), (inner, None)])
    if os.name != 'nt':
        updater.safe_extract(archive, tmp_path / 'ok')
        assert (tmp_path / 'ok' / 'jm-view-server' / 'jms').read_bytes() == b'new'
        assert os.access(tmp_path / 'ok' / 'jm-view-server' / 'jms', os.X_OK)

    for linkname in ('../../../outside', '/etc/passwd'):
        evil = tarfile.TarInfo('jm-view-server/evil')
        evil.type, evil.linkname = tarfile.SYMTYPE, linkname
        bad = _tar(tmp_path, [(good, b'new'), (evil, None)])
        with pytest.raises(updater.UpdateError):
            updater.safe_extract(bad, tmp_path / 'bad')

    device = tarfile.TarInfo('jm-view-server/dev')
    device.type = tarfile.CHRTYPE
    with pytest.raises(updater.UpdateError):
        updater.safe_extract(_tar(tmp_path, [(device, None)]), tmp_path / 'dev')


# ---------------------------------------------------------------- apply helper

def test_swap_replaces_package_entries_only(tmp_path):
    target = make_install(tmp_path / 'app', 'old')
    (target / (JMS + '.old')).write_text('user pre-existing .old', encoding='utf-8')
    staged = make_staged(tmp_path / 'staged' / 'jm-view-server', 'new')
    backups = updater.swap_directories(target, staged)
    assert len(backups) == 1 and backups[0].startswith(runtime.BACKUP_DIR_PREFIX)
    backup_dir = target / backups[0]
    assert sorted(p.name for p in backup_dir.iterdir()) == sorted([JMS, '_internal'])
    assert (target / JMS).read_text(encoding='utf-8') == 'new'
    assert (target / '_internal' / 'new_only.txt').exists()
    assert not (target / '_internal' / 'old_only.txt').exists()
    assert (target / 'my-comic-list.txt').read_text(encoding='utf-8') == 'user data'
    assert (target / (JMS + '.old')).read_text(encoding='utf-8') == 'user pre-existing .old'
    assert (staged / JMS).exists()  # staged tree copied, not moved

    runtime.cleanup_old_update_files(target)
    assert sorted(p.name for p in target.iterdir()) == sorted([
        JMS, JMS + '.old', '_internal', 'my-comic-list.txt'])


def test_swap_rolls_back_on_failure(monkeypatch, tmp_path):
    target = make_install(tmp_path / 'app', 'old')
    staged = make_staged(tmp_path / 'staged' / 'jm-view-server', 'new')
    real_copy = updater._copy_entry

    def failing_copy(src, dst):
        if src.name == JMS:  # sorted after '_internal', so one entry is already copied
            dst.write_text('partial', encoding='utf-8')
            raise OSError('disk full')
        real_copy(src, dst)

    monkeypatch.setattr(updater, '_copy_entry', failing_copy)
    with pytest.raises(OSError):
        updater.swap_directories(target, staged)
    assert sorted(p.name for p in target.iterdir()) == sorted([JMS, '_internal', 'my-comic-list.txt'])
    assert (target / JMS).read_text(encoding='utf-8') == 'old'
    assert sorted(p.name for p in (target / '_internal').iterdir()) == ['old_only.txt']


def test_run_apply_helper_success_and_relaunch(monkeypatch, tmp_path):
    target = make_install(tmp_path / 'app', 'old')
    staged = make_staged(tmp_path / 'staged' / 'jm-view-server', 'new')
    orig_cwd = tmp_path / 'user-workdir'
    orig_cwd.mkdir()
    spawned = []
    monkeypatch.setattr(updater, '_wait_pid_exit', lambda pid, timeout: True)
    monkeypatch.setattr(updater, '_spawn_detached', lambda argv, cwd=None, new_console=False:
                        spawned.append((argv, cwd)))
    code = updater.run_apply_helper([str(target), '4242', '--staged-dir', str(staged),
                                     '--relaunch-exe', JMS, '--relaunch-cwd', str(orig_cwd),
                                     '--', './comics'])
    assert code == 0
    assert (target / JMS).read_text(encoding='utf-8') == 'new'
    assert spawned == [([str(target / JMS), './comics'], str(orig_cwd))]
    assert (runtime.updates_dir() / 'apply-update.log').is_file()


def test_run_apply_helper_rollback_relaunches_old(monkeypatch, tmp_path):
    target = make_install(tmp_path / 'app', 'old')
    staged = make_staged(tmp_path / 'staged' / 'jm-view-server', 'new')
    spawned = []
    monkeypatch.setattr(updater, '_wait_pid_exit', lambda pid, timeout: True)
    monkeypatch.setattr(updater, '_spawn_detached', lambda argv, cwd=None, new_console=False:
                        spawned.append(argv))

    def broken_copy(src, dst):
        raise OSError('locked')

    monkeypatch.setattr(updater, '_copy_entry', broken_copy)
    code = updater.run_apply_helper([str(target), '4242', '--staged-dir', str(staged),
                                     '--relaunch-exe', JMS])
    assert code == 1
    assert (target / JMS).read_text(encoding='utf-8') == 'old'
    assert not any(p.name.endswith('.old') for p in target.iterdir())
    assert spawned == [[str(target / JMS)]]


def test_run_apply_helper_guards(monkeypatch, tmp_path):
    target = make_install(tmp_path / 'app', 'old')
    staged = make_staged(tmp_path / 'staged' / 'jm-view-server', 'new')
    monkeypatch.setattr(updater, '_spawn_detached', lambda *a, **k: pytest.fail('no relaunch'))

    monkeypatch.setattr(updater, '_wait_pid_exit', lambda pid, timeout: False)
    assert updater.run_apply_helper([str(target), '1', '--staged-dir', str(staged)]) == 3
    assert (target / JMS).read_text(encoding='utf-8') == 'old'

    monkeypatch.setattr(updater, '_wait_pid_exit', lambda pid, timeout: True)
    not_install = tmp_path / 'random-folder'
    not_install.mkdir()
    assert updater.run_apply_helper([str(not_install), '1', '--staged-dir', str(staged)]) == 2
    assert updater.run_apply_helper(['relative/dir', '1', '--staged-dir', str(staged)]) == 2
    assert updater.run_apply_helper([str(target), 'not-a-pid']) == 2
    assert updater.run_apply_helper([str(target), '1', '--staged-dir', str(target)]) == 2


def test_wait_pid_exit():
    proc = subprocess.Popen([sys.executable, '-c', 'pass'])
    proc.wait()
    assert updater._wait_pid_exit(proc.pid, 5) is True
    assert updater._wait_pid_exit(os.getpid(), 0.1) is False


def test_setup_installer_arguments(monkeypatch, tmp_path):
    spawned = []
    monkeypatch.setattr(updater, '_spawn_detached', lambda argv, cwd=None, new_console=False:
                        spawned.append(argv))
    installer = tmp_path / 'jm-view-server-99.0.0-windows-x64-setup.exe'
    log = runtime.updates_dir() / 'install.log'
    updater.launch_update('setup', '99.0.0', installer, relaunch=True)
    updater.launch_update('setup', '99.0.0', installer, relaunch=False, interactive=True)
    assert spawned == [
        [str(installer), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CLOSEAPPLICATIONS',
         '/RELAUNCH=1', f'/LOG={log}'],
        [str(installer), '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CLOSEAPPLICATIONS',
         f'/LOG={log}'],
    ]
    with pytest.raises(updater.UpdateError):
        updater.launch_update('pip', '99.0.0', installer, relaunch=False)


# ---------------------------------------------------------------- settings

def test_settings_defaults_and_validation(monkeypatch):
    set_kind(monkeypatch, 'setup')
    assert updater.get_settings() == {
        'auto_check': True, 'custom_feed_url': '', 'active_feed_url': updater.GITHUB_LATEST_URL,
        'default_feed_url': updater.GITHUB_LATEST_URL, 'env_override': False}
    for bad in ('http://mirror.example.com/latest', 'ftp://mirror.example.com/x', 'mirror.example.com',
                'https://user:pw@mirror.example.com/x', 'https://mirror.example.com/a b', 42):
        with pytest.raises(ValueError):
            updater.save_settings(custom_feed_url=bad)
    with pytest.raises(ValueError):
        updater.save_settings(auto_check='no')
    assert not (runtime.data_home() / 'update_settings.json').exists()

    saved = updater.save_settings(auto_check=False, custom_feed_url=' https://mirror.example.com/latest ')
    assert saved['auto_check'] is False
    assert saved['custom_feed_url'] == saved['active_feed_url'] == 'https://mirror.example.com/latest'
    assert updater.save_settings(auto_check=True)['custom_feed_url'] == 'https://mirror.example.com/latest'
    assert updater.save_settings(custom_feed_url='')['active_feed_url'] == updater.GITHUB_LATEST_URL

    (runtime.data_home() / 'update_settings.json').write_text('{broken', encoding='utf-8')
    assert updater.get_settings()['auto_check'] is True


def test_custom_feed_host_allowed_for_downloads(monkeypatch):
    set_kind(monkeypatch, 'portable')
    with pytest.raises(updater.UpdateError):
        updater.check_download_url('https://mirror.example.com/pkg.zip')
    updater.save_settings(custom_feed_url='https://mirror.example.com/api/latest')
    assert updater.feed_url('portable') == 'https://mirror.example.com/api/latest'
    assert updater.feed_url('source') is None
    updater.check_download_url('https://mirror.example.com/pkg.zip')
    updater.check_download_url('https://github.com/hect0x7/jm-view-server/releases/download/v1.0.0/a.zip')
    for bad in ('http://mirror.example.com/pkg.zip', 'https://other.example.com/pkg.zip'):
        with pytest.raises(updater.UpdateError):
            updater.check_download_url(bad)

    monkeypatch.setenv('JMV_UPDATE_FEED', 'http://127.0.0.1:9/releases/latest')
    assert updater.get_settings()['active_feed_url'] == 'http://127.0.0.1:9/releases/latest'
    assert updater.get_settings()['env_override'] is True
    with pytest.raises(updater.UpdateError):
        updater.check_download_url('https://mirror.example.com/pkg.zip')


def test_custom_feed_switch_invalidates_cache(monkeypatch, feed):
    set_kind(monkeypatch, 'portable')
    feed.publish('99.0.0', {'jm-view-server-99.0.0-windows-x64-portable.zip': b'zip'})
    assert updater.check()['available']
    monkeypatch.delenv('JMV_UPDATE_FEED')
    updater.save_settings(custom_feed_url='https://mirror.example.com/latest')
    result = updater.cached_result()
    assert result['latest'] is None and result['feed_url'] == 'https://mirror.example.com/latest'


def test_settings_routes(monkeypatch, update_client):
    set_kind(monkeypatch, 'setup')
    local = update_client.get('/api/update/settings').get_json()
    assert local['editable'] is True and local['auto_check'] is True
    remote = update_client.get('/api/update/settings', environ_base={'REMOTE_ADDR': DOC_ADDR})
    assert remote.status_code == 200 and remote.get_json()['editable'] is False

    resp = update_client.put('/api/update/settings', json={'auto_check': False},
                             environ_base={'REMOTE_ADDR': DOC_ADDR})
    assert resp.status_code == 403 and updater.get_settings()['auto_check'] is True
    resp = update_client.put('/api/update/settings', json={'custom_feed_url': 'http://evil.example.com'})
    assert resp.status_code == 400 and resp.get_json()['ok'] is False
    assert update_client.put('/api/update/settings', data='nope').status_code == 400

    resp = update_client.put('/api/update/settings', json={
        'auto_check': False, 'custom_feed_url': 'https://mirror.example.com/latest'})
    body = resp.get_json()
    assert resp.status_code == 200 and body['ok'] and body['auto_check'] is False
    assert body['active_feed_url'] == 'https://mirror.example.com/latest'
    check = update_client.get('/api/update/check').get_json()
    assert check['auto_check'] is False and check['custom_feed_url'] == 'https://mirror.example.com/latest'


# ---------------------------------------------------------------- routes & local feed E2E

def test_apply_is_loopback_only(monkeypatch, feed, update_client):
    set_kind(monkeypatch, 'portable')
    calls = []

    def fake_begin_apply(*, desktop_mode=True):
        calls.append(desktop_mode)
        raise updater.UpdateError('nothing cached')

    monkeypatch.setattr(updater, 'begin_apply', fake_begin_apply)
    resp = update_client.post('/api/update/apply', environ_base={'REMOTE_ADDR': DOC_ADDR})
    assert resp.status_code == 403 and calls == []
    resp = update_client.post('/api/update/apply', environ_base={'REMOTE_ADDR': '127.0.0.1'},
                              headers={'Sec-Fetch-Site': 'cross-site'})
    assert resp.status_code == 403 and calls == []
    resp = update_client.put('/api/update/settings', json={'auto_check': False},
                             environ_base={'REMOTE_ADDR': '127.0.0.1'},
                             headers={'Sec-Fetch-Site': 'cross-site'})
    assert resp.status_code == 403
    resp = update_client.post('/api/update/apply', environ_base={'REMOTE_ADDR': '::1'},
                              json={'url': 'https://evil.example.com/x.zip'})
    assert resp.status_code == 409 and calls == [False]


def test_apply_without_update_is_conflict(monkeypatch, feed, update_client):
    set_kind(monkeypatch, 'portable')
    feed.publish('0.0.1', {})
    assert update_client.get('/api/update/check?force=1').get_json()['available'] is False
    resp = update_client.post('/api/update/apply')
    assert resp.status_code == 409 and resp.get_json()['ok'] is False


def test_force_check_only_from_loopback(monkeypatch, feed, update_client):
    set_kind(monkeypatch, 'portable')
    feed.publish('99.0.0', {'jm-view-server-99.0.0-windows-x64-portable.zip': b'zip'})
    assert update_client.get('/api/update/check?force=1').get_json()['available']
    assert len(feed.hits('/releases/latest')) == 1
    remote = update_client.get('/api/update/check?force=1', environ_base={'REMOTE_ADDR': DOC_ADDR})
    assert remote.status_code == 200 and remote.get_json()['latest'] == '99.0.0'
    assert len(feed.hits('/releases/latest')) == 1
    status = update_client.get('/api/update/status', environ_base={'REMOTE_ADDR': DOC_ADDR})
    assert set(status.get_json()) == {
        'state', 'progress', 'downloaded', 'total', 'version', 'error',
        'relaunch_manual', 'message'}


def test_routes_require_login(monkeypatch, server):
    server.password = 'secret'
    update_routes.register(server)
    client = server.app.test_client()
    assert client.get('/api/update/check').status_code == 401
    assert client.get('/api/update/status').status_code == 401
    assert client.post('/api/update/apply').status_code == 401


def test_portable_update_end_to_end(monkeypatch, tmp_path, feed, update_client):
    """Local feed -> check -> apply -> helper argv -> helper swaps the install dir."""
    set_kind(monkeypatch, 'portable')
    target = make_install(tmp_path / 'app', 'old')
    monkeypatch.setattr(runtime, 'exe_dir', lambda: target)
    name = 'jm-view-server-99.0.0-windows-x64-portable.zip'
    feed.publish('99.0.0', {name: portable_zip({JMS: b'new', '_internal/new_only.txt': b'new'})})
    spawned, shutdowns = [], []
    monkeypatch.setattr(updater, '_spawn_detached', lambda argv, cwd=None, new_console=False:
                        spawned.append(argv))
    monkeypatch.setattr(runtime, 'request_shutdown', lambda delay=0.5: shutdowns.append(delay) or True)

    check = update_client.get('/api/update/check?force=1').get_json()
    assert check['can_apply'] and check['latest'] == '99.0.0'
    resp = update_client.post('/api/update/apply', json={'version': '0.0.0'})
    assert resp.status_code == 202 and resp.get_json()['version'] == '99.0.0'
    assert wait_for(lambda: shutdowns)
    final = update_client.get('/api/update/status').get_json()
    assert final['state'] == 'applying' and final['error'] is None and final['progress'] == 100
    assert shutdowns == [0.5]

    helper_argv = spawned[0]
    staged_dir = runtime.updates_dir() / '99.0.0' / 'staged' / 'jm-view-server'
    assert helper_argv[:5] == [str(staged_dir / JMS), '--jmv-internal', 'apply-update',
                               str(target), str(os.getpid())]
    assert helper_argv[5:7] == ['--staged-dir', str(staged_dir)]
    assert helper_argv[7] == '--relaunch-exe'
    assert helper_argv[9:11] == ['--relaunch-cwd', os.getcwd()]

    monkeypatch.setattr(updater, '_wait_pid_exit', lambda pid, timeout: True)
    assert runtime.dispatch_internal(helper_argv[1:]) is True
    assert (target / JMS).read_bytes() == b'new'
    assert (target / '_internal' / 'new_only.txt').exists()
    assert (target / 'my-comic-list.txt').exists()

    runtime.cleanup_old_update_files(target)
    assert not any(p.name.startswith(runtime.BACKUP_DIR_PREFIX) for p in target.iterdir())
    assert not (target / runtime.OLD_ENTRIES_MANIFEST).exists()


def test_setup_cli_vs_desktop_web_apply_relaunch(monkeypatch, feed, server):
    set_kind(monkeypatch, 'setup')
    name = 'jm-view-server-99.0.0-windows-x64-setup.exe'
    feed.publish('99.0.0', {name: b'installer-bytes'})
    spawned, shutdowns = [], []
    monkeypatch.setattr(updater, '_spawn_detached', lambda argv, cwd=None, new_console=False:
                        spawned.append(argv))
    monkeypatch.setattr(runtime, 'request_shutdown',
                        lambda delay=0.5: shutdowns.append(delay) or True)

    update_routes.register(server)
    client = server.app.test_client()
    assert client.get('/api/update/check?force=1').get_json()['can_apply']

    # CLI mode (server.desktop_app is None): must NOT pass /RELAUNCH=1!
    server.desktop_app = None
    resp = client.post('/api/update/apply')
    body = resp.get_json()
    assert resp.status_code == 202
    assert body['relaunch_manual'] is True and body['message'] == updater.CLI_SETUP_RELAUNCH_NOTE
    assert wait_for(lambda: len(shutdowns) == 1)
    assert '/RELAUNCH=1' not in spawned[0]
    assert client.get('/api/update/status').get_json()['relaunch_manual'] is True

    # Desktop mode (server.desktop_app is set): passes /RELAUNCH=1!
    updater._set_status(**updater._idle_status())
    server.desktop_app = object()
    resp = client.post('/api/update/apply')
    assert resp.status_code == 202 and resp.get_json()['relaunch_manual'] is False
    assert wait_for(lambda: len(shutdowns) == 2)
    assert '/RELAUNCH=1' in spawned[1]


def test_cross_process_apply_lock_blocks_concurrent_update(monkeypatch, tmp_path, feed, update_client):
    set_kind(monkeypatch, 'setup')
    name = 'jm-view-server-99.0.0-windows-x64-setup.exe'
    feed.publish('99.0.0', {name: b'installer-bytes'})
    assert update_client.get('/api/update/check?force=1').get_json()['can_apply']

    src_dir = str(runtime._package_dir().parent)
    holder_script = tmp_path / 'hold_lock.py'
    holder_script.write_text(
        'import os, sys\n'
        f'sys.path.insert(0, {src_dir!r})\n'
        'from jm_view_server import updater\n'
        'lk = updater._acquire_apply_lock()\n'
        'sys.stdout.write("LOCKED\\n"); sys.stdout.flush()\n'
        'sys.stdin.readline()\n'
        'lk.release()\n',
        encoding='utf-8',
    )
    env = dict(os.environ, JMV_DATA_HOME=str(runtime.data_home()))
    proc = subprocess.Popen([sys.executable, str(holder_script)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=env)
    try:
        assert proc.stdout.readline().strip() == 'LOCKED'
        resp = update_client.post('/api/update/apply')
        assert resp.status_code == 409 and '正在进行' in resp.get_json()['error']
        assert updater.run_update_cli(['-y']) == 1
    finally:
        proc.stdin.write('\n')
        proc.stdin.flush()
        proc.wait(timeout=10)

    # Once the other process releases the lock, acquiring succeeds again.
    lk = updater._acquire_apply_lock()
    lk.release()


def test_apply_failure_reports_error(monkeypatch, tmp_path, feed, update_client):
    set_kind(monkeypatch, 'portable')
    target = make_install(tmp_path / 'app', 'old')
    monkeypatch.setattr(runtime, 'exe_dir', lambda: target)
    name = 'jm-view-server-99.0.0-windows-x64-portable.zip'
    feed.publish('99.0.0', {name: portable_zip({JMS: b'new'})}, sums=f'{"0" * 64}  {name}\n')
    monkeypatch.setattr(runtime, 'request_shutdown', lambda delay=0.5: pytest.fail('no shutdown'))
    assert update_client.get('/api/update/check?force=1').get_json()['can_apply']
    assert update_client.post('/api/update/apply').status_code == 202
    assert wait_for(lambda: updater.status()['state'] == 'error')
    assert 'SHA-256' in updater.status()['error']
