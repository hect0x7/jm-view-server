"""桌面模式控制接口：``/api/desktop/*``，全部仅限本机回环访问。

- 非桌面模式（普通 ``jms`` 命令行）下 ``GET /api/desktop/status`` 仍返回只读的基础
  信息（``desktop: false``），设置页据此隐藏桌面专属控件；修改类接口返回 409。
- ``activate`` 由第二个桌面实例调用，用 ``instance.json`` 中的随机令牌认证，
  不依赖登录会话。
"""
import hmac
import os

from flask import abort, jsonify, request

from .. import __version__, runtime, security, updater
from ..desktop.instance import CONTROL_HEADER

OPEN_PATH_TARGETS = ('logs', 'data', 'root')


def register(server):
    app = server.app

    def guard():
        security.require_loopback()
        if not server.verify():
            abort(401)

    def desktop_app():
        if server.desktop_app is None:
            abort(409, description='仅桌面版支持此操作')
        return server.desktop_app

    def json_body() -> dict:
        body = request.get_json(silent=True)
        if body is None:
            body = {}
        if not isinstance(body, dict):
            abort(400, description='需要 JSON 对象')
        return body

    def error(message: str, code: int = 400):
        return jsonify({'ok': False, 'error': message}), code

    def basic_status() -> dict:
        from ..desktop import winshell
        port = server.extra.get('port')
        return {
            'desktop': False,
            'version': __version__,
            'mode': runtime.install_kind(),
            'root': app.config.get('ROOT_DIR'),
            'port': port,
            'preferred_port': port,
            'lan_url': '{}://{}:{}'.format(request.scheme, server.get_display_host(), port),
            'log_dir': str(runtime.logs_dir()),
            'data_dir': str(runtime.data_home()),
            'autostart_supported': False,
            'pick_folder_supported': winshell.autostart_supported(),
            'autostart': False,
            'open_browser': False,
            'check_update': bool(updater.get_settings()['auto_check']),
            'password_set': bool(server.password),
            'started_at': None,
        }

    def api_desktop_status():
        guard()
        if server.desktop_app is None:
            return jsonify(basic_status())
        return jsonify(server.desktop_app.status())

    def api_desktop_config():
        guard()
        target = desktop_app()
        try:
            return jsonify(target.update_config(json_body()))
        except (ValueError, OSError) as e:
            return error(str(e))

    def api_desktop_pick_folder():
        guard()
        from ..desktop import winshell
        if os.name != 'nt':
            return error('当前系统不支持弹出文件夹选择框', 409)
        current = server.desktop_app.cfg['root'] if server.desktop_app is not None else None
        return jsonify({'path': winshell.pick_folder('选择要共享的漫画文件夹', current)})

    def api_desktop_open_path():
        guard()
        from ..desktop import winshell
        target = json_body().get('target')
        if target not in OPEN_PATH_TARGETS:
            return error('target 必须是 {}'.format('/'.join(OPEN_PATH_TARGETS)))
        if target == 'logs':
            path = runtime.logs_dir()
        elif target == 'data':
            path = runtime.data_home()
        else:
            path = app.config.get('ROOT_DIR')
        os.makedirs(str(path), exist_ok=True)
        winshell.open_path(str(path))
        return jsonify({'ok': True, 'path': str(path)})

    def api_desktop_shutdown():
        guard()
        runtime.request_shutdown(0.5)
        return jsonify({'ok': True})

    def api_desktop_activate():
        security.require_loopback()
        target = desktop_app()
        token = request.headers.get(CONTROL_HEADER, '')
        if not token or not hmac.compare_digest(token, target.token):
            abort(403)
        root = json_body().get('root')
        if root is not None and not isinstance(root, str):
            return error('root 必须是字符串')
        try:
            return jsonify(target.activate(root))
        except (ValueError, OSError) as e:
            return error(str(e))

    app.add_url_rule('/api/desktop/status', 'api_desktop_status', api_desktop_status,
                     methods=['GET'])
    app.add_url_rule('/api/desktop/config', 'api_desktop_config', api_desktop_config,
                     methods=['PUT'])
    app.add_url_rule('/api/desktop/pick-folder', 'api_desktop_pick_folder',
                     api_desktop_pick_folder, methods=['POST'])
    app.add_url_rule('/api/desktop/open-path', 'api_desktop_open_path', api_desktop_open_path,
                     methods=['POST'])
    app.add_url_rule('/api/desktop/shutdown', 'api_desktop_shutdown', api_desktop_shutdown,
                     methods=['POST'])
    app.add_url_rule('/api/desktop/activate', 'api_desktop_activate', api_desktop_activate,
                     methods=['POST'])
