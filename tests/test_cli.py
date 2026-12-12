import os

import pytest

from jm_view_server import cli


def parse(argv):
    return cli.build_parser().parse_args(argv)


def test_invalid_env_stops_before_listening(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr('flask.Flask.run', lambda *a, **kw: pytest.fail('server started'))
    with pytest.raises(SystemExit) as error:
        cli.main([str(tmp_path), '-e', 'NOEQUALS'])
    assert error.value.code == 2
    assert 'KEY=VALUE' in capsys.readouterr().err


@pytest.mark.parametrize('flags,debug,reload,ssl', [
    ([], False, True, None),
    (['-s', '--no-debug', '--no-reload'], False, False, 'adhoc'),
    (['--debug', '--no-reload'], True, False, None),
])
def test_cli_passes_independent_settings_to_flask(tmp_path, monkeypatch, flags, debug, reload, ssl):
    calls = []
    monkeypatch.setattr(cli, 'print_banner', lambda args: None)
    monkeypatch.setattr('flask.Flask.run', lambda app, **kwargs: calls.append(kwargs))
    cli.main([str(tmp_path), *flags])
    kwargs, = calls
    assert kwargs['debug'] is debug
    assert kwargs['use_reloader'] is reload
    assert kwargs.get('ssl_context') == ssl


@pytest.mark.parametrize('configured_key', [None, 'fixture-configured-key'])
def test_reloader_keeps_login_cookie_valid(tmp_path, monkeypatch, configured_key):
    if configured_key is not None:
        monkeypatch.setenv('FLASK_SECRET_KEY', configured_key)
    args = parse([str(tmp_path), '-P', 'fixture-password'])
    parent = cli.build_server(args)
    monkeypatch.setattr(parent.app, 'run', lambda **kwargs: None)
    parent.run(**cli.build_run_kwargs(args))
    with parent.app.test_request_context():
        cookie = parent.app.session_interface.get_signing_serializer(parent.app).dumps({'password': args.password})
    child = cli.build_server(args)
    assert child.app.session_interface.get_signing_serializer(child.app).loads(cookie)['password'] == args.password
    assert child.app.debug is False


def test_explicit_env_secret_applies_to_parent_and_reloader_child(tmp_path, monkeypatch):
    monkeypatch.setenv('FLASK_SECRET_KEY', 'previous-fixture-key')
    args = parse([str(tmp_path), '-e', 'FLASK_SECRET_KEY=selected-fixture-key'])
    parent = cli.build_server(args)
    assert parent.app.secret_key == 'selected-fixture-key'
    monkeypatch.setattr(parent.app, 'run', lambda **kwargs: None)
    parent.run(**cli.build_run_kwargs(args))
    assert cli.build_server(args).app.secret_key == parent.app.secret_key


def test_templates_refresh_without_debug_or_process_restart(tmp_path):
    from jinja2 import FileSystemLoader
    template = tmp_path / 'live.html'
    template.write_text('Before', encoding='utf-8')
    server = cli.build_server(parse([str(tmp_path)]))
    server.app.jinja_loader = FileSystemLoader(str(tmp_path))
    assert server.app.jinja_env.get_template('live.html').render() == 'Before'
    before = template.stat().st_mtime
    template.write_text('After', encoding='utf-8')
    os.utime(template, (before + 2, before + 2))
    assert server.app.jinja_env.get_template('live.html').render() == 'After'
    assert server.app.debug is False
