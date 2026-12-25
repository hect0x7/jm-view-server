"""局域网访问二维码：只编码服务器自己的局域网地址，不接受任何用户输入。"""
from flask import Response, jsonify, request

from ..qr import to_svg

_LOOPBACK_DISPLAY_HOSTS = ('127.0.0.1', '[::1]', 'localhost')


def lan_url(server, scheme=None, host=None):
    """服务器自身的局域网访问地址，例如 ``http://192.0.2.8`` 或 ``http://192.0.2.8:8080``。

    scheme 缺省取当前请求的协议（`--ssl` 时为 https）；项目没有反向代理场景，
    请求协议即服务监听协议。HTTP 80 端口与 HTTPS 443 端口省略默认端口。
    """
    if scheme is None:
        scheme = request.scheme if request else 'http'
    scheme = 'https' if str(scheme).lower() == 'https' else 'http'
    if host is None:
        host = server.get_display_host()
    port = server.extra.get('port', server.DEFAULT_PORT)
    try:
        port_num = int(port)
    except (TypeError, ValueError):
        port_num = None
    if (scheme == 'http' and port_num == 80) or (scheme == 'https' and port_num == 443):
        return '{}://{}'.format(scheme, host)
    return '{}://{}:{}'.format(scheme, host, port)


def register(server):
    """挂载 ``GET /api/lan_qr.svg``。重复调用安全（已注册时直接返回）。"""
    app = server.app
    if 'api_lan_qr' in app.view_functions:
        return

    def api_lan_qr():
        if not server.verify():
            return jsonify(error='请先登录'), 401
        host = server.get_display_host()
        url = lan_url(server, host=host)
        resp = Response(to_svg(url), mimetype='image/svg+xml')
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['X-Content-Type-Options'] = 'nosniff'
        # 前端据此显示与二维码完全一致的地址，并提示“仅本机监听时手机无法访问”。
        resp.headers['X-JMV-LAN-URL'] = url
        resp.headers['X-JMV-LAN-Reachable'] = '0' if host in _LOOPBACK_DISPLAY_HOSTS else '1'
        return resp

    app.add_url_rule('/api/lan_qr.svg', 'api_lan_qr', api_lan_qr, methods=['GET'])
