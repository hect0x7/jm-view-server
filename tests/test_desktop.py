"""Desktop runtime: config, single instance, control routes, CLI frozen defaults."""
import json
import os
import socket
import sys
import time
import urllib.request

import pytest

from jm_view_server import cli, runtime, windows_thumbnail
from jm_view_server.desktop import config as desktop_config
from jm_view_server.desktop import instance, launcher, logs


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _get_json(url, *, method='GET', body=None, headers=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = None if body is None else json.dumps(body).encode('utf-8')
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={'Content-Type': 'application/json', **(headers or {})})
    with opener.open(req, timeout=5) as resp:
        return json.loads(resp.read().decode('utf-8'))


@pytest.fixture
def library(tmp_path):
    root = tmp_path / 'comics'
    root.mkdir()
    return root


@pytest.fixture
def opened_urls(monkeypatch):
    urls = []
    monkeypatch.setattr(launcher.webbrowser, 'open', lambda url: urls.append(url))
    return urls


def make_app(library, port=None):
    cfg = desktop_config.load()
    cfg = desktop_config.apply_changes(cfg, {'root': str(library)})
    cfg['host'] = '127.0.0.1'
    if port is not None:
        cfg['port'] = port
    return launcher.DesktopApp(cfg, console=False, background=True, tray_enabled=False)


# ---------------------------------------------------------------- config

def test_config_persists_secret_and_defaults():
    first = desktop_config.load()
    assert first['port'] == desktop_config.DEFAULT_PORT
    assert first['root'] is None and first['open_browser'] is True
    assert len(first['secret_key']) == 64
    assert desktop_config.config_path().is_file()
    assert desktop_config.load()['secret_key'] == first['secret_key']


def test_config_validation(library):
    cfg = desktop_config.load()
    changed = desktop_config.apply_changes(cfg, {'root': str(library), 'port': '9000'})
    assert changed['root'] == str(library) and changed['port'] == 9000
    for bad in ({'port': 0}, {'port': 'abc'}, {'root': str(library / 'missing')},
                {'root': str(runtime.data_home())}, {'open_browser': 'yes'},
                {'secret_key': 'x'}, {'host': '0.0.0.0'}):
        with pytest.raises(ValueError):
            desktop_config.apply_changes(cfg, bad)


def test_corrupt_config_preserves_file_and_backs_up(library):
    path = desktop_config.config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # 移动硬盘未挂载（root 暂不存在）但 JSON 合法：保留密码与 secret_key，不报错
    unmounted = str(library / 'unmounted-drive')
    path.write_text(json.dumps({
        'root': unmounted,
        'port': 8088,
        'password': 'keep-this-password',
        'open_browser': False,
        'secret_key': 'k' * 64,
    }), encoding='utf-8')
    cfg = desktop_config.load()
    assert cfg['root'] == os.path.abspath(unmounted)
    assert cfg['password'] == 'keep-this-password'
    assert cfg['port'] == 8088
    assert cfg['secret_key'] == 'k' * 64

    # 损坏的 JSON：绝不能静默清空密码覆盖原文件，必须生成 .corrupt.<ts> 备份并抛错
    corrupt_raw = '{"password": "secret", broken json'
    path.write_text(corrupt_raw, encoding='utf-8')
    with pytest.raises(desktop_config.ConfigCorruptError):
        desktop_config.load()
    assert path.read_text(encoding='utf-8') == corrupt_raw
    backups = list(path.parent.glob('desktop.json.corrupt.*'))
    assert backups and backups[0].read_text(encoding='utf-8') == corrupt_raw


def test_config_save_uses_owner_only_permissions(monkeypatch):
    modes = []
    real_open = os.open

    def spy_open(file_path, flags, mode=0o777):
        modes.append(mode)
        return real_open(file_path, flags, mode)

    monkeypatch.setattr(os, 'open', spy_open)
    desktop_config.save(dict(desktop_config.DEFAULTS, secret_key='s' * 64))
    assert 0o600 in modes
    if os.name != 'nt':
        assert (desktop_config.config_path().stat().st_mode & 0o777) == 0o600


def test_candidate_ports_and_busy_detection():
    assert desktop_config.candidate_ports(8080) == list(range(8080, 8100))
    assert desktop_config.candidate_ports(65530)[-1] == 65535
    with socket.socket() as busy:
        busy.bind(('127.0.0.1', 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        assert launcher._port_available('127.0.0.1', port) is False
    assert launcher._port_available('127.0.0.1', _free_port()) is True


# ---------------------------------------------------------------- single instance

def test_instance_lock_is_exclusive(tmp_path):
    name = 'Local\\jm-view-server.test-{}'.format(os.getpid())
    first = instance.InstanceLock(name, tmp_path / 'test.lock')
    second = instance.InstanceLock(name, tmp_path / 'test.lock')
    assert first.acquire() is True
    try:
        assert second.acquire() is False
    finally:
        first.release()
    assert second.acquire() is True
    second.release()


def test_instance_file_roundtrip_and_owner_only_clear():
    assert instance.read_instance() is None
    instance.write_instance(port=8123, token='owner-token', version='9.9.9')
    info = instance.read_instance()
    assert info['port'] == 8123 and info['token'] == 'owner-token' and info['pid'] == os.getpid()
    instance.clear_instance('someone-else')
    assert instance.read_instance() is not None
    instance.clear_instance('owner-token')
    assert instance.read_instance() is None


def test_activate_existing_without_running_instance_returns_none():
    instance.write_instance(port=_free_port(), token='t', version='0')
    assert instance.activate_existing(None, timeout=0.5) is None


# ---------------------------------------------------------------- routes

def test_desktop_status_in_cli_mode(client):
    data = client.get('/api/desktop/status').get_json()
    assert data['desktop'] is False and data['autostart_supported'] is False
    assert data['pick_folder_supported'] is (os.name == 'nt')
    assert data['data_dir'] == str(runtime.data_home())
    assert client.put('/api/desktop/config', json={'port': 9001}).status_code == 409
    assert client.post('/api/desktop/activate', json={}).status_code == 409


@pytest.mark.parametrize('method,url', [
    ('get', '/api/desktop/status'), ('put', '/api/desktop/config'),
    ('post', '/api/desktop/pick-folder'), ('post', '/api/desktop/open-path'),
    ('post', '/api/desktop/shutdown'), ('post', '/api/desktop/activate'),
])
def test_desktop_routes_reject_lan_clients(client, method, url):
    resp = getattr(client, method)(url, json={}, environ_base={'REMOTE_ADDR': '192.168.1.20'})
    assert resp.status_code == 403


def test_desktop_routes_require_login(tmp_path):
    from jm_view_server.app import JmServer
    server = JmServer(str(tmp_path), 'fixture-password')
    server.register_routes()
    assert server.app.test_client().get('/api/desktop/status').status_code == 401


def test_open_path_validates_target(client, monkeypatch):
    from jm_view_server.desktop import winshell
    opened = []
    monkeypatch.setattr(winshell, 'open_path', opened.append)
    assert client.post('/api/desktop/open-path', json={'target': 'C:/'}).status_code == 400
    resp = client.post('/api/desktop/open-path', json={'target': 'logs'})
    assert resp.status_code == 200 and opened == [str(runtime.logs_dir())]


def test_shutdown_route_requests_shutdown(client, monkeypatch):
    calls = []
    monkeypatch.setattr(runtime, 'request_shutdown', lambda delay=0.5: calls.append(delay) or True)
    assert client.post('/api/desktop/shutdown').get_json() == {'ok': True}
    assert calls == [0.5]


def test_activate_requires_control_token(server, client, library, opened_urls):
    app = make_app(library, port=8123)
    app.port = 8123
    server.desktop_app = app
    assert client.post('/api/desktop/activate', json={}).status_code == 403
    bad = {instance.CONTROL_HEADER: 'wrong'}
    assert client.post('/api/desktop/activate', json={}, headers=bad).status_code == 403
    good = {instance.CONTROL_HEADER: app.token}
    resp = client.post('/api/desktop/activate', json={'root': None}, headers=good)
    assert resp.status_code == 200 and resp.get_json()['restart'] is False
    time.sleep(0.4)
    assert opened_urls == ['http://127.0.0.1:8123/']


def test_api_info_reports_runtime(client):
    data = client.get('/api/info').get_json()
    assert data['mode'] == runtime.install_kind()
    assert data['desktop'] is False
    assert set(data['update']) >= {'available', 'latest'}


def test_check_update_toggle_is_owned_by_updater_settings(library, monkeypatch):
    from jm_view_server import updater
    app = make_app(library)
    app.port = 8123
    saved = []
    monkeypatch.setattr(updater, 'save_settings', lambda **kw: saved.append(kw) or {})
    result = app.update_config({'check_update': False, 'open_browser': False})
    assert saved == [{'auto_check': False}]
    assert result['restart'] is False
    assert 'check_update' not in json.loads(desktop_config.config_path().read_text(encoding='utf-8'))
    with pytest.raises(ValueError):
        app.update_config({'check_update': 'no'})
    monkeypatch.setattr(updater, 'get_settings', lambda: {'auto_check': False})
    assert app.status()['check_update'] is False
    assert launcher._auto_check_enabled() is False

    # JMV_NO_UPDATE_CHECK=1 即使 auto_check=True 也必须禁用后台检查
    monkeypatch.setattr(updater, 'get_settings', lambda: {'auto_check': True})
    assert launcher._auto_check_enabled() is True
    monkeypatch.setenv('JMV_NO_UPDATE_CHECK', '1')
    assert launcher._auto_check_enabled() is False


def test_file_and_transfer_endpoints_block_data_home(server, client, library):
    import io
    data_dir = runtime.data_home()
    data_dir.mkdir(parents=True, exist_ok=True)
    secret_file = data_dir / 'desktop.json'
    secret_file.write_text('{"password":"top-secret"}', encoding='utf-8')
    meta_file = data_dir / 'meta_jm.json'
    meta_file.write_text('{"id":"1"}', encoding='utf-8')
    lan = {'REMOTE_ADDR': '192.0.2.50'}
    outside_sample = library / 'sample.txt'
    outside_sample.write_text('ok', encoding='utf-8')

    # 上传（试图覆写 update_settings.json / desktop.json / updates/）与上传页预览
    upload_resp = client.post(
        '/upload_file',
        data={
            'path': str(data_dir),
            'file': (io.BytesIO(b'{"custom_feed_url":"https://evil.example/f"}'), 'update_settings.json'),
        },
        content_type='multipart/form-data',
        environ_base=lan,
    )
    assert upload_resp.status_code == 403
    assert not (data_dir / 'update_settings.json').exists()
    assert client.get('/upload_file', query_string={'path': str(data_dir)}, environ_base=lan).status_code == 403

    # 读取 / 浏览 / 下载 / 缩略图 / 元数据 / 打包
    for url, qs in [
        ('/', {'path': str(data_dir)}),
        ('/spa', {'path': str(data_dir)}),
        ('/jm_view', {'path': str(data_dir)}),
        ('/view_file/', {'path': str(secret_file)}),
        ('/download_file/desktop.json', {'dir': str(data_dir)}),
        ('/api/list_files', {'path': str(data_dir)}),
        ('/api/album_images', {'path': str(data_dir)}),
        ('/api/jm_images', {'path': str(data_dir)}),
        ('/api/thumb', {'path': str(secret_file)}),
        ('/api/download_zip', {'path': str(data_dir)}),
        ('/api/open_file', {'path': str(data_dir)}),
        ('/api/metadata', {'path': str(data_dir)}),
        ('/api/metadata/raw', {'path': str(meta_file)}),
        ('/api/blindbox', {'path': str(data_dir)}),
        ('/api/radio/context', {'path': str(data_dir)}),
    ]:
        resp = client.get(url, query_string=qs, environ_base=lan)
        assert resp.status_code == 403, f'{url} expected 403, got {resp.status_code}'

    # 即使 current_path 指向父目录且用文件名拼接，或打开目录 /open/<path>
    open_url = '/open/' + str(data_dir).lstrip('/')
    assert client.get(open_url, environ_base=lan).status_code == 403

    # 删除 / 批量删除 / 重命名 / 新建目录 / 移动 / 元数据补写 / 收藏导出
    assert client.post('/api/delete', data={'path': str(secret_file)}, environ_base=lan).status_code == 403
    assert client.post('/api/batch_delete', data={'paths': str(secret_file)}, environ_base=lan).status_code == 403
    assert client.post('/api/rename', data={'path': str(secret_file), 'new_name': 'x.json'}, environ_base=lan).status_code == 403
    assert client.post('/api/mkdir', data={'parent': str(data_dir), 'name': 'sub'}, environ_base=lan).status_code == 403
    assert client.post('/api/mkdir', data={'parent': str(data_dir.parent), 'name': data_dir.name}, environ_base=lan).status_code == 403
    assert client.post('/api/move', data={'src': str(outside_sample), 'dst_dir': str(data_dir)}, environ_base=lan).status_code == 403
    assert client.post('/api/move', data={'src': str(secret_file), 'dst_dir': str(library)}, environ_base=lan).status_code == 403
    assert client.post('/api/metadata/backfill', json={'path': str(data_dir), 'dry_run': True}, environ_base=lan).status_code == 403
    assert client.post('/api/favorites/copy', json={'destination': str(data_dir / 'out')}, environ_base=lan).status_code == 403
    assert secret_file.read_text(encoding='utf-8') == '{"password":"top-secret"}'


# ---------------------------------------------------------------- live desktop server

def test_desktop_server_restart_and_second_instance_activation(library, tmp_path, opened_urls):
    app = make_app(library, port=_free_port())
    app.start_server()
    try:
        first_port = app.port
        info = _get_json(instance.local_url(first_port, '/api/info'))
        assert info['desktop'] is True and info['name'] == 'jm-view-server'
        status = _get_json(instance.local_url(first_port, '/api/desktop/status'))
        assert status['root'] == str(library) and status['port'] == first_port

        # 第二个实例（右键菜单）带着新目录激活：切换目录后打开浏览器
        other = tmp_path / 'other-comics'
        other.mkdir()
        result = instance.activate_existing(str(other))
        assert result['restart'] is True
        deadline = time.time() + 5
        while time.time() < deadline and app.cfg['root'] != str(other):
            time.sleep(0.1)
        time.sleep(0.6)
        status = _get_json(instance.local_url(app.port, '/api/desktop/status'))
        assert status['root'] == str(other)
        assert desktop_config.load()['root'] == str(other)
        deadline = time.time() + 3
        while time.time() < deadline and not opened_urls:
            time.sleep(0.1)
        assert opened_urls == [instance.local_url(app.port, '/')]

        # 修改端口：返回预测的新地址，服务在新端口上重启
        new_port = _free_port()
        result = _get_json(instance.local_url(app.port, '/api/desktop/config'), method='PUT',
                           body={'port': new_port})
        assert result['restart'] is True and result['port'] == new_port
        deadline = time.time() + 5
        while time.time() < deadline:
            if instance.probe(new_port, timeout=0.5):
                break
            time.sleep(0.1)
        assert instance.probe(new_port)
        assert instance.read_instance()['port'] == new_port
        assert not instance.probe(first_port, timeout=0.5)
    finally:
        app.stop_server()


# ---------------------------------------------------------------- CLI & frozen behaviour

@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(runtime, 'is_frozen', lambda: True)
    monkeypatch.setattr(runtime, 'cleanup_old_update_files', lambda directory=None: None)


def test_frozen_cli_disables_reloader(frozen, tmp_path):
    args = cli.build_parser().parse_args([str(tmp_path)])
    assert args.reload is False
    forced = cli.build_parser().parse_args([str(tmp_path), '--reload'])
    assert cli.build_run_kwargs(forced)['use_reloader'] is False


def test_frozen_cli_without_args_enters_desktop_mode(frozen, monkeypatch):
    calls = []
    monkeypatch.setattr(launcher, 'run_desktop', lambda argv, console: calls.append((argv, console)) or 0)
    with pytest.raises(SystemExit) as exit_info:
        cli.main([])
    assert exit_info.value.code == 0 and calls == [([], True)]


def test_cli_dispatches_internal_command_before_server(monkeypatch):
    monkeypatch.setattr('flask.Flask.run', lambda *a, **kw: pytest.fail('server started'))
    monkeypatch.setattr(windows_thumbnail, '_cli_main', lambda: 0)
    assert cli.main(['--jmv-internal', 'thumb']) is None


def test_cli_update_subcommand(monkeypatch):
    from jm_view_server import updater
    monkeypatch.setattr(updater, 'run_update_cli', lambda argv: 10 if argv == ['--check'] else 0)
    with pytest.raises(SystemExit) as exit_info:
        cli.main(['update', '--check'])
    assert exit_info.value.code == 10


def test_frozen_thumbnail_reenters_executable(frozen, monkeypatch):
    monkeypatch.setattr(sys, 'executable', os.path.join('bin', 'jm-view-server.exe'))
    assert windows_thumbnail._thumbnail_argv() == [
        os.path.join('bin', 'jm-view-server.exe'), '--jmv-internal', 'thumb']


def test_source_thumbnail_runs_module_file(monkeypatch):
    monkeypatch.setattr(runtime, 'is_frozen', lambda: False)
    argv = windows_thumbnail._thumbnail_argv()
    assert argv[0] == sys.executable and argv[-1].endswith('windows_thumbnail.py')


def test_autostart_requires_frozen_windows(monkeypatch):
    monkeypatch.setattr(runtime, 'is_frozen', lambda: False)
    assert launcher.autostart_command() is None


# ---------------------------------------------------------------- logs

def test_logger_stream_emits_whole_lines(caplog):
    import logging
    stream = logs._LoggerStream(logging.getLogger('stdout-test'), logging.INFO)
    with caplog.at_level(logging.INFO, logger='stdout-test'):
        stream.write('hello ')
        stream.write('world\nsecond')
        assert [r.getMessage() for r in caplog.records] == ['hello world']
        stream.flush()
    assert [r.getMessage() for r in caplog.records] == ['hello world', 'second']
    assert stream.isatty() is False and stream.encoding == 'utf-8'


def test_log_file_lives_in_data_home():
    assert logs.log_file_path() == runtime.data_home() / 'logs' / 'jm-view-server.log'


# ---------------------------------------------------------------- startup safety & restart resilience

def test_cancel_first_run_picker_never_exposes_home(monkeypatch):
    from jm_view_server.desktop import winshell
    started = []
    monkeypatch.setattr(winshell, 'pick_folder', lambda *a, **kw: None)
    monkeypatch.setattr(launcher.DesktopApp, 'run', lambda self: started.append(self.cfg['root']) or 0)
    cfg = desktop_config.load()
    code, root = None, None
    resolved, exit_code = launcher._resolve_initial_root(None, cfg, can_pick=True, console=True)
    assert resolved is None and exit_code == 0
    assert started == []
    assert desktop_config.load()['root'] is None


def test_missing_saved_root_repicks_and_preserves_password(library, monkeypatch):
    from jm_view_server.desktop import winshell
    unmounted = str(library / 'unplugged-usb')
    path = desktop_config.config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        'root': unmounted,
        'port': 8080,
        'password': 'preserved-password',
        'open_browser': True,
        'secret_key': 's' * 64,
    }), encoding='utf-8')
    cfg = desktop_config.load()
    assert cfg['password'] == 'preserved-password'

    # 用户取消重选 -> 干净退出 0，不覆盖密码也不回退到 ~
    monkeypatch.setattr(winshell, 'pick_folder', lambda *a, **kw: None)
    resolved, exit_code = launcher._resolve_initial_root(None, cfg, can_pick=True, console=True)
    assert resolved is None and exit_code == 0

    # 用户选择新目录 -> 使用新目录，且原密码保留
    monkeypatch.setattr(winshell, 'pick_folder', lambda *a, **kw: str(library))
    resolved, exit_code = launcher._resolve_initial_root(None, cfg, can_pick=True, console=True)
    assert resolved == str(library) and exit_code == 0

    # 非 Windows 无选择器平台缺少有效 root -> 明确报错退出 2，绝不共享 ~
    resolved, exit_code = launcher._resolve_initial_root(None, cfg, can_pick=False, console=True)
    assert resolved is None and exit_code == 2


def test_restart_keeps_old_server_alive_when_new_port_fails(library, monkeypatch):
    app = make_app(library, port=_free_port())
    app.start_server()
    try:
        old_port = app.port
        assert instance.probe(old_port)

        with socket.socket() as blocker:
            blocker.bind(('127.0.0.1', 0))
            blocker.listen(1)
            busy_port = blocker.getsockname()[1]

            # 模拟切换端口时目标端口在绑定阶段冲突（或抛出 SystemExit）
            app.cfg['port'] = busy_port
            app.restart(busy_port)

            assert app.port == old_port
            assert instance.probe(old_port)
            assert desktop_config.load()['port'] == old_port

        # 进一步验证 Werkzeug make_server 抛 SystemExit 时也会转为 OSError 并保住旧服务
        def raising_system_exit(host, port, wsgi_app, threaded=True):
            raise SystemExit(1)

        monkeypatch.setattr('werkzeug.serving.make_server', raising_system_exit)
        other_port = _free_port()
        app.cfg['port'] = other_port
        app.restart(other_port)
        assert app.port == old_port
        assert instance.probe(old_port)
    finally:
        app.stop_server()


def test_run_desktop_hard_exit_calls_os_exit_after_cleanup(library, tmp_path, monkeypatch):
    exits = []
    real_lock = instance.InstanceLock
    monkeypatch.setattr(os, '_exit', lambda code: exits.append(code))
    monkeypatch.setattr(launcher.DesktopApp, 'run', lambda self: 0)
    monkeypatch.setattr(launcher.logs, 'setup_logging', lambda console: runtime.logs_dir() / 'test.log')
    monkeypatch.setattr(
        instance, 'InstanceLock',
        lambda: real_lock(f'Local\\jm-view-server.test-exit-{os.getpid()}', tmp_path / 'e.lock'),
    )
    launcher.run_desktop([str(library), '--background'], console=True, hard_exit=True)
    assert exits == [0]
