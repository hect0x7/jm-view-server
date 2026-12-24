"""Runtime contract: install kind, platform keys, internal dispatch, shutdown, cleanup."""
import json
import sys
import threading

import pytest

from flask import Flask

from jm_view_server import runtime, security


@pytest.fixture(autouse=True)
def data_home(tmp_path, monkeypatch):
    home = tmp_path / 'data-home'
    monkeypatch.setenv('JMV_DATA_HOME', str(home))
    monkeypatch.setattr(runtime, '_shutdown_callbacks', [])
    return home


def test_data_dirs_follow_override(data_home):
    assert runtime.data_home() == data_home
    assert runtime.logs_dir() == data_home / 'logs'
    assert runtime.updates_dir() == data_home / 'updates'


def test_data_home_defaults_to_user_dir(monkeypatch, tmp_path):
    monkeypatch.delenv('JMV_DATA_HOME')
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('USERPROFILE', str(tmp_path))
    assert runtime.data_home() == tmp_path / '.jm_view_server'


def test_install_kind_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(runtime, 'exe_dir', lambda: tmp_path)
    monkeypatch.setattr(sys, 'platform', 'win32')
    assert runtime.is_frozen()
    assert runtime.install_kind() == 'portable'
    (tmp_path / 'unins000.exe').write_bytes(b'')
    assert runtime.install_kind() == 'setup'
    monkeypatch.setattr(sys, 'platform', 'darwin')
    assert runtime.install_kind() == 'frozen'


def test_install_kind_not_frozen(monkeypatch, tmp_path):
    monkeypatch.delattr(sys, 'frozen', raising=False)
    assert runtime.install_kind() == 'source'  # tests run from the checkout

    site_pkg = tmp_path / 'lib' / 'site-packages' / 'jm_view_server'
    site_pkg.mkdir(parents=True)
    monkeypatch.setattr(runtime, '_package_dir', lambda: site_pkg)
    assert runtime.install_kind() == 'pip'

    repo_pkg = tmp_path / 'repo' / 'src' / 'jm_view_server'
    repo_pkg.mkdir(parents=True)
    monkeypatch.setattr(runtime, '_package_dir', lambda: repo_pkg)
    assert runtime.install_kind() == 'pip'
    (tmp_path / 'repo' / '.git').mkdir()
    assert runtime.install_kind() == 'source'


@pytest.mark.parametrize('plat, machine, expected', [
    ('win32', 'AMD64', 'windows-x64'),
    ('win32', 'ARM64', None),
    ('darwin', 'arm64', 'macos-arm64'),
    ('darwin', 'x86_64', None),
    ('linux', 'x86_64', 'linux-x64'),
    ('linux', 'aarch64', None),
])
def test_platform_asset_key(monkeypatch, plat, machine, expected):
    monkeypatch.setattr(sys, 'platform', plat)
    monkeypatch.setattr(runtime.platform, 'machine', lambda: machine)
    assert runtime.platform_asset_key() == expected


def test_internal_argv(monkeypatch):
    monkeypatch.delattr(sys, 'frozen', raising=False)
    assert runtime.internal_argv('thumb', 'x') == [
        sys.executable, '-m', 'jm_view_server', '--jmv-internal', 'thumb', 'x']
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    assert runtime.internal_argv('thumb') == [sys.executable, '--jmv-internal', 'thumb']


def test_dispatch_internal_ignores_normal_argv():
    assert runtime.dispatch_internal([]) is False
    assert runtime.dispatch_internal(['D:/comics', '-p', '8080']) is False


def test_dispatch_internal_apply_update(monkeypatch):
    from jm_view_server import updater
    calls = []

    def fake_helper(args):
        calls.append(args)
        return 0 if len(calls) == 1 else 3

    monkeypatch.setattr(updater, 'run_apply_helper', fake_helper)
    assert runtime.dispatch_internal(['--jmv-internal', 'apply-update', 'target', '42']) is True
    assert calls == [['target', '42']]
    with pytest.raises(SystemExit) as exc:
        runtime.dispatch_internal(['--jmv-internal', 'apply-update', 'target', '42'])
    assert exc.value.code == 3


def test_dispatch_internal_thumb(monkeypatch):
    from jm_view_server import windows_thumbnail
    monkeypatch.setattr(windows_thumbnail, '_cli_main', lambda: 0, raising=False)
    assert runtime.dispatch_internal(['--jmv-internal', 'thumb']) is True


def test_dispatch_internal_rejects_unknown():
    with pytest.raises(SystemExit):
        runtime.dispatch_internal(['--jmv-internal'])
    with pytest.raises(SystemExit):
        runtime.dispatch_internal(['--jmv-internal', 'nope'])


def test_request_shutdown_runs_callbacks():
    fired = threading.Event()

    def bad():
        raise RuntimeError('ignored')

    runtime.register_shutdown_callback(bad)
    runtime.register_shutdown_callback(fired.set)
    runtime.register_shutdown_callback(fired.set)  # duplicates are ignored
    assert runtime._shutdown_callbacks == [bad, fired.set]
    assert runtime.request_shutdown(delay=0) is True
    assert fired.wait(5)
    runtime.unregister_shutdown_callback(bad)
    assert runtime._shutdown_callbacks == [fired.set]


def test_request_shutdown_without_callback_exits(monkeypatch):
    exited = threading.Event()
    monkeypatch.setattr(runtime, '_hard_exit', exited.set)
    assert runtime.request_shutdown(delay=0) is False
    assert exited.wait(5)


def test_cleanup_removes_only_listed_backup_dirs(tmp_path):
    b1 = tmp_path / '.jmv-backup-1000-42'
    (b1 / '_internal').mkdir(parents=True)
    (b1 / '_internal' / 'lib.dll').write_bytes(b'x')
    b_unlisted = tmp_path / '.jmv-backup-9999-99'
    b_unlisted.mkdir()
    (tmp_path / 'jms.exe.old').write_bytes(b'user old file')
    (tmp_path / 'notes.old').write_text('user file', encoding='utf-8')
    (tmp_path / runtime.OLD_ENTRIES_MANIFEST).write_text(
        json.dumps({'old_entries': ['.jmv-backup-1000-42', 'jms.exe.old',
                                    '../.jmv-backup-escape']}),
        encoding='utf-8')
    runtime.cleanup_old_update_files(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        '.jmv-backup-9999-99', 'jms.exe.old', 'notes.old']


def test_cleanup_without_manifest_deletes_nothing(tmp_path):
    (tmp_path / '_internal.old').mkdir()
    (tmp_path / 'jm-view-server.exe.old').write_bytes(b'x')
    (tmp_path / '.jmv-backup-1000-42').mkdir()
    (tmp_path / 'notes.old').write_text('user file', encoding='utf-8')
    runtime.cleanup_old_update_files(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        '.jmv-backup-1000-42', '_internal.old', 'jm-view-server.exe.old', 'notes.old']


def test_cleanup_skips_exe_dir_when_not_frozen(monkeypatch, tmp_path):
    monkeypatch.delattr(sys, 'frozen', raising=False)
    monkeypatch.setattr(runtime, 'exe_dir', lambda: tmp_path)
    (tmp_path / '.jmv-backup-1000-42').mkdir()
    (tmp_path / runtime.OLD_ENTRIES_MANIFEST).write_text(
        json.dumps({'old_entries': ['.jmv-backup-1000-42']}), encoding='utf-8')
    runtime.cleanup_old_update_files()
    assert (tmp_path / '.jmv-backup-1000-42').exists()


def test_is_within_data_home(data_home, tmp_path):
    (data_home / 'updates' / '0.4.1').mkdir(parents=True)
    sibling = tmp_path / 'data-home-extra'
    sibling.mkdir()
    assert security.is_within_data_home(data_home) is True
    assert security.is_within_data_home(str(data_home / 'update_settings.json')) is True
    assert security.is_within_data_home(data_home / 'updates' / '0.4.1' / 'pkg.zip') is True
    assert security.is_within_data_home(sibling) is False
    assert security.is_within_data_home(tmp_path / 'library') is False
    assert security.is_within_data_home('') is False
    assert security.is_within_data_home(None) is False


def test_require_loopback_blocks_non_loopback_and_cross_site():
    app = Flask(__name__)

    @app.route('/priv', methods=['POST'])
    def priv():
        security.require_loopback()
        return 'ok'

    client = app.test_client()
    assert client.post('/priv', environ_base={'REMOTE_ADDR': '127.0.0.1'}).status_code == 200
    assert client.post('/priv', environ_base={'REMOTE_ADDR': '::1'},
                       headers={'Sec-Fetch-Site': 'same-origin'}).status_code == 200
    assert client.post('/priv', environ_base={'REMOTE_ADDR': '192.0.2.5'}).status_code == 403
    assert client.post('/priv', environ_base={'REMOTE_ADDR': '127.0.0.1'},
                       headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403


def test_cleanup_removes_outdated_downloads(data_home):
    updates = data_home / 'updates'
    for name in ('0.0.1', '99.0.0', 'notes'):
        (updates / name).mkdir(parents=True)
    (updates / 'install.log').write_text('log', encoding='utf-8')
    runtime.cleanup_old_update_files()
    assert sorted(p.name for p in updates.iterdir()) == ['99.0.0', 'install.log', 'notes']
