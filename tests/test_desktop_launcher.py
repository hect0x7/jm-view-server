"""桌面启动器默认端口 80、特权端口优雅回退与 URL 省略 `:80` 测试。"""
import socket
import webbrowser

import pytest

from jm_view_server import cli, runtime
from jm_view_server.app import JmServer
from jm_view_server.desktop import config as desktop_config
from jm_view_server.desktop import instance, launcher


@pytest.fixture(autouse=True)
def isolated_data_home(tmp_path, monkeypatch):
    monkeypatch.setenv('JMV_DATA_DIR', str(tmp_path / 'data-home'))
    monkeypatch.setattr(runtime, 'is_frozen', lambda: False)
    return tmp_path / 'data-home'


@pytest.fixture
def library(tmp_path):
    root = tmp_path / 'comics'
    root.mkdir()
    return root


def _make_app(library, port=None):
    cfg = desktop_config.load()
    cfg = desktop_config.apply_changes(cfg, {'root': str(library)})
    cfg['host'] = '127.0.0.1'
    if port is not None:
        cfg['port'] = port
    return launcher.DesktopApp(cfg, console=False, background=True, tray_enabled=False)


def test_desktop_default_port_is_80():
    assert desktop_config.DEFAULT_PORT == 80
    cfg = desktop_config.load()
    assert cfg['port'] == 80


def test_candidate_ports_port80_skips_privileged_ports():
    cands = desktop_config.candidate_ports(80)
    assert cands == [80] + list(range(8080, 8100))
    assert all(p == 80 or p >= 8080 for p in cands)
    assert 81 not in cands and 1023 not in cands

    # 显式指定其他端口仍保持连续顺延回退
    assert desktop_config.candidate_ports(8080) == list(range(8080, 8100))
    assert desktop_config.candidate_ports(9000) == list(range(9000, 9020))
    assert desktop_config.candidate_ports(65530) == list(range(65530, 65536))


def test_local_url_omits_default_port_80():
    assert instance.local_url(80) == 'http://127.0.0.1/'
    assert instance.local_url(80, '') == 'http://127.0.0.1'
    assert instance.local_url(80, '/api/info') == 'http://127.0.0.1/api/info'
    assert instance.local_url(80, '/settings#about') == 'http://127.0.0.1/settings#about'
    assert instance.local_url(8080) == 'http://127.0.0.1:8080/'
    assert instance.local_url(8080, '') == 'http://127.0.0.1:8080'
    assert instance.local_url(8080, '/api/info') == 'http://127.0.0.1:8080/api/info'


def test_desktop_app_port80_urls_tray_and_banner(library, monkeypatch, capsys):
    app = _make_app(library, port=80)
    server = JmServer(str(library), '', host='0.0.0.0', port=80)
    monkeypatch.setattr(server, 'get_display_host', lambda: '192.0.2.42')
    app.server = server
    app.port = 80

    assert app.lan_url == 'http://192.0.2.42'
    assert app.local_url() == 'http://127.0.0.1/'
    assert app.local_url('') == 'http://127.0.0.1'
    assert app.status()['lan_url'] == 'http://192.0.2.42'
    assert 'http://192.0.2.42' in app._tooltip()
    assert ':80' not in app._tooltip()

    opened = []
    monkeypatch.setattr(webbrowser, 'open', opened.append)
    app.open_browser()
    assert opened == ['http://127.0.0.1/']

    monkeypatch.setattr(launcher, 'terminal_qr', lambda url: None)
    launcher.print_banner(app)
    out = capsys.readouterr().out
    assert '本机访问 : http://127.0.0.1\n' in out
    assert '局域网访问: http://192.0.2.42\n' in out
    assert ':80' not in out

    # 非 80 端口保留 :port
    app.port = 8080
    assert app.lan_url == 'http://192.0.2.42:8080'
    assert app.local_url('') == 'http://127.0.0.1:8080'
    assert 'http://192.0.2.42:8080' in app._tooltip()


def test_port_available_catches_permission_error(monkeypatch):
    def refuse_connect(*args, **kwargs):
        raise ConnectionRefusedError()

    def deny_bind(self, addr):
        raise PermissionError(13, 'Permission denied')

    monkeypatch.setattr(socket, 'create_connection', refuse_connect)
    monkeypatch.setattr(socket.socket, 'bind', deny_bind)
    assert launcher._port_available('0.0.0.0', 80) is False


def test_start_server_port80_permission_error_falls_back_to_8080(library, monkeypatch):
    """80 端口无权限（如 Linux/macOS 非 root）或绑定失败时，跳过 81..1023 直接回退到 8080。"""
    app = _make_app(library, port=80)
    probed = []
    bound = []

    # 场景 1：探测阶段 80 不可用，直接回退到 8080
    def fake_available(host, port):
        probed.append(port)
        return port != 80

    def fake_bind(host, port, wsgi_app):
        bound.append(port)

        class _StubHttpd:
            def serve_forever(self):
                pass

            def shutdown(self):
                pass

            def server_close(self):
                pass

        return _StubHttpd()

    monkeypatch.setattr(launcher, '_port_available', fake_available)
    monkeypatch.setattr(launcher, '_bind_http_server', fake_bind)

    app.start_server()
    try:
        assert probed == [80, 8080]
        assert bound == [8080]
        assert app.port == 8080
    finally:
        app.stop_server()

    # 场景 2：探测通过但 make_server 阶段抛 PermissionError（TOCTOU / 特权端口），仍无感回退 8080
    app2 = _make_app(library, port=80)
    bound2 = []

    def bind_deny_80(host, port, wsgi_app):
        bound2.append(port)
        if port == 80:
            raise PermissionError(13, 'Permission denied')
        return fake_bind(host, port, wsgi_app)

    monkeypatch.setattr(launcher, '_port_available', lambda host, port: True)
    monkeypatch.setattr(launcher, '_bind_http_server', bind_deny_80)

    app2.start_server()
    try:
        assert bound2 == [80, 8080]
        assert app2.port == 8080
    finally:
        app2.stop_server()


def test_pick_port_error_message_formats_port80_fallback_cleanly(library, monkeypatch):
    app = _make_app(library, port=80)
    monkeypatch.setattr(launcher, '_port_available', lambda host, port: False)
    with pytest.raises(OSError, match='80 及 8080-8099'):
        app._pick_port(80)


def test_cli_print_banner_omits_default_ports(library, monkeypatch, capsys):
    from jm_view_server import driver
    monkeypatch.setattr(driver, 'get_lan_ip', lambda: '192.0.2.55')
    monkeypatch.setattr(launcher, 'terminal_qr', lambda url: None)

    # HTTP 80 省略 :80
    args_80 = cli.build_parser().parse_args([str(library), '-p', '80'])
    cli.print_banner(args_80)
    out_80 = capsys.readouterr().out
    assert '本机访问 : http://127.0.0.1\n' in out_80
    assert '局域网访问: http://192.0.2.55\n' in out_80
    assert ':80' not in out_80

    # HTTP 8080 保留 :8080
    args_8080 = cli.build_parser().parse_args([str(library), '-p', '8080'])
    cli.print_banner(args_8080)
    out_8080 = capsys.readouterr().out
    assert '本机访问 : http://127.0.0.1:8080\n' in out_8080
    assert '局域网访问: http://192.0.2.55:8080\n' in out_8080

    # HTTPS 443 省略 :443；HTTPS 80 保留 :80
    args_443 = cli.build_parser().parse_args([str(library), '-s', '-p', '443'])
    cli.print_banner(args_443)
    out_443 = capsys.readouterr().out
    assert '本机访问 : https://127.0.0.1\n' in out_443
    assert '局域网访问: https://192.0.2.55\n' in out_443

    args_https_80 = cli.build_parser().parse_args([str(library), '-s', '-p', '80'])
    cli.print_banner(args_https_80)
    out_https_80 = capsys.readouterr().out
    assert '本机访问 : https://127.0.0.1:80\n' in out_https_80
    assert '局域网访问: https://192.0.2.55:80\n' in out_https_80
