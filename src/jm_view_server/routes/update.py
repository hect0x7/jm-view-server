"""Update APIs: read-only check/status/settings for logged-in clients;
apply and settings changes for loopback only."""
from flask import jsonify, request

from .. import updater
from ..security import is_loopback_request, require_loopback


def _settings_payload():
    settings = updater.get_settings()
    settings['editable'] = is_loopback_request()
    return settings


def register(server):
    """Mount ``/api/update/*`` on ``server.app`` (idempotent)."""
    app = server.app
    if 'api_update_check' in app.view_functions:
        return

    def api_update_check():
        if not server.verify():
            return jsonify({'error': 'Unauthorized'}), 401
        if request.args.get('force') == '1' and is_loopback_request():
            return jsonify(updater.check(force=True))
        return jsonify(updater.cached_result(refresh_if_stale=True))

    def api_update_apply():
        require_loopback()
        if not server.verify():
            return jsonify({'error': 'Unauthorized'}), 401
        # The body is ignored on purpose: only the cached check result is applied.
        try:
            current = updater.begin_apply(desktop_mode=(server.desktop_app is not None))
        except updater.UpdateError as e:
            return jsonify({'ok': False, 'error': str(e)}), 409
        return jsonify({'ok': True, **current}), 202

    def api_update_status():
        if not server.verify():
            return jsonify({'error': 'Unauthorized'}), 401
        return jsonify(updater.status())

    def api_update_settings():
        if request.method == 'PUT':
            require_loopback()
        if not server.verify():
            return jsonify({'error': 'Unauthorized'}), 401
        if request.method == 'GET':
            return jsonify(_settings_payload())
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({'ok': False, 'error': '请求格式错误'}), 400
        try:
            updater.save_settings(auto_check=body.get('auto_check'),
                                  custom_feed_url=body.get('custom_feed_url'))
        except ValueError as e:
            return jsonify({'ok': False, 'error': str(e)}), 400
        except OSError as e:
            return jsonify({'ok': False, 'error': f'保存设置失败：{e}'}), 500
        return jsonify({'ok': True, **_settings_payload()})

    app.add_url_rule('/api/update/check', 'api_update_check', api_update_check, methods=['GET'])
    app.add_url_rule('/api/update/apply', 'api_update_apply', api_update_apply, methods=['POST'])
    app.add_url_rule('/api/update/status', 'api_update_status', api_update_status, methods=['GET'])
    app.add_url_rule('/api/update/settings', 'api_update_settings', api_update_settings,
                     methods=['GET', 'PUT'])
