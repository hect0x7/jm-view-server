import ipaddress
import os
import re
import secrets
import gzip
from typing import Optional
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, request, session

from .files import FileManager
from .message import MessageManager
from .favorites import FavoriteManager
from .cuts import CutManager
from .sync import SyncManager
from .routes import (FileRoutesMixin, PageRoutesMixin, ServiceRoutesMixin, TransferRoutesMixin,
                     SyncRoutesMixin, CutRoutesMixin, DiscoveryRoutesMixin)


# noinspection PyMethodMayBeStatic
class JmServer(FileRoutesMixin, PageRoutesMixin, TransferRoutesMixin, ServiceRoutesMixin,
               SyncRoutesMixin, CutRoutesMixin, DiscoveryRoutesMixin):
    DEFAULT_PORT = 80
    # 匹配移动端设备的正则表达式
    MATCH_EXP = 'Android|webOS|iPhone|iPad|iPod|BlackBerry'
    _STATE_CHANGING_METHODS = frozenset({'POST', 'PUT', 'DELETE', 'PATCH'})
    _CROSS_SITE_BLOCKED_PREFIXES = (
        '/api/',
        '/view_file',
        '/open/',
        '/stream',
        '/download_file/',
        '/opds',
    )
    _INVALID_HOST_CHARS = re.compile(r'[\s/@\\,?#]')

    def __init__(self,
                 default_path,
                 password,
                 *,
                 jm_option=None,
                 ip_whitelist=None,
                 current_path=None,
                 img_overwrite: Optional[dict] = None,
                 env=None,
                 **extra,
                 ):
        """
        创建一个共享文件服务器

        :param default_path: 默认路径
        :param password: 登录密码
        :param current_path: 当前路径
        :param extra: 额外配置
        """
        if current_path is None:
            current_path = default_path

        # 自定义背景图片，采用覆盖文件的方式
        self.handle_img_overwrite(img_overwrite or {})

        # 创建项目以及初始化一些关键信息
        self.app = Flask(__name__,
                         template_folder='templates',
                         static_folder='static',
                         static_url_path='/static',
                         )
        # Template edits take effect on the next request without restarting Python.
        # Frozen packages never change on disk, so skip the per-request mtime checks.
        from . import runtime
        self.app.config['TEMPLATES_AUTO_RELOAD'] = not runtime.is_frozen()
        self.app.before_request(self._validate_request_origin)
        self.app.before_request(self._guard_data_home_request)
        @self.app.after_request
        def finalize_response(response):
            # 文件列表会同时携带列表/网格两套响应式 DOM，目录名较长时 HTML
            # 可超过 200 KB。移动 Chrome 在频繁刷新这种未压缩响应时会偶发
            # 收到截断正文并报 ERR_CONTENT_LENGTH_MISMATCH，导致解析永远停在
            # loading，所有 defer 脚本也就完全不执行。只压缩普通 HTML 响应，
            # set_data 会按压缩后的真实字节数重算 Content-Length。
            content_type = response.headers.get('Content-Type', '')
            accepts_gzip = 'gzip' in request.headers.get('Accept-Encoding', '').lower()
            if (request.method != 'HEAD' and accepts_gzip and
                    content_type.startswith('text/html') and
                    not response.direct_passthrough and
                    'Content-Encoding' not in response.headers):
                data = response.get_data()
                if len(data) >= 1024:
                    response.set_data(gzip.compress(data, compresslevel=5))
                    response.headers['Content-Encoding'] = 'gzip'
                    response.headers['Vary'] = 'Accept-Encoding'
            return response

        # 使用安全随机值作为 secret_key，避免可预测的 session 签名
        self.app.secret_key = (env or {}).get('FLASK_SECRET_KEY') or os.environ.get('FLASK_SECRET_KEY') or secrets.token_hex(32)
        # 设置登录密钥
        self.password = password
        self.file_manager = FileManager(default_path, current_path)
        self.app.config['ROOT_DIR'] = os.path.abspath(default_path)
        self.extra = extra
        self.ip_whitelist = ip_whitelist
        # 桌面启动器（desktop.launcher.DesktopApp）在桌面模式下注入，命令行模式为 None
        self.desktop_app = None
        self._routes_registered = False

        @self.app.context_processor
        def inject_template_flags():
            return {
                'auth_enabled': bool(self.password),
            }
        self.jm_option = jm_option
        if jm_option is not None:
            import queue
            self.jm_log_msg_queue = queue.Queue()
            self.__hook_jm_logging()
        if env:
            for k, v in env.items():
                os.environ[k] = v

        # 初始化消息管理器
        self.message_manager = MessageManager()
        self.favorite_manager = FavoriteManager()
        self.cut_manager = CutManager()
        self.sync_manager = SyncManager()

    @classmethod
    def _parse_host_header(cls, raw_host: str):
        """解析 Host 头，返回 (normalized_hostname, explicit_port) 或 (None, None)。"""
        if not raw_host or cls._INVALID_HOST_CHARS.search(raw_host):
            return None, None
        try:
            parsed = urlsplit(f'//{raw_host}')
            port = parsed.port
        except ValueError:
            return None, None
        if (parsed.username is not None or parsed.password is not None or
                parsed.path or parsed.query or parsed.fragment or not parsed.hostname):
            return None, None
        hostname = parsed.hostname.lower().rstrip('.')
        if not hostname:
            return None, None
        return hostname, port

    @classmethod
    def _extra_allowed_hosts(cls):
        """读取 JM_ALLOWED_HOSTS 环境变量中显式放行的自定义域名（逗号分隔）。"""
        raw = os.environ.get('JM_ALLOWED_HOSTS', '')
        allowed = set()
        for item in raw.split(','):
            item = item.strip()
            if not item:
                continue
            hostname, _ = cls._parse_host_header(item)
            if hostname:
                allowed.add(hostname)
        return allowed

    def _is_allowed_host(self, hostname: str) -> bool:
        """
        仅放行本机与局域网直连 Host（防 DNS Rebinding）：
        - localhost / *.localhost / *.local
        - 任意合法 IP 字面量（IPv4/IPv6，不受 DNS 重绑定影响）
        - JM_ALLOWED_HOSTS 显式声明的自定义主机名
        """
        if not hostname or hostname.startswith('.'):
            return False
        if hostname == 'localhost' or hostname.endswith('.localhost'):
            return True
        if hostname.endswith('.local'):
            return True
        ip_candidate = hostname.split('%', 1)[0] if ':' in hostname else hostname
        try:
            ipaddress.ip_address(ip_candidate)
            return True
        except ValueError:
            pass
        return hostname in self._extra_allowed_hosts()

    @classmethod
    def _origin_matches_request(
        cls,
        raw_origin: str,
        req_scheme: str,
        req_hostname: str,
        req_port,
        *,
        strict_origin: bool = False,
    ) -> bool:
        """校验 Origin / Referer 与当前请求的 (scheme, host, port) 是否同源。"""
        if not raw_origin or raw_origin.strip().lower() == 'null':
            return False
        try:
            parsed = urlsplit(raw_origin.strip())
            origin_port = parsed.port
        except ValueError:
            return False
        origin_scheme = (parsed.scheme or '').lower()
        origin_host = (parsed.hostname or '').lower().rstrip('.')
        if origin_scheme not in ('http', 'https') or not origin_host:
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        if strict_origin and (parsed.path not in ('', '/') or parsed.query or parsed.fragment):
            return False
        req_scheme = (req_scheme or 'http').lower()
        effective_req_port = req_port if req_port is not None else (443 if req_scheme == 'https' else 80)
        effective_origin_port = origin_port if origin_port is not None else (443 if origin_scheme == 'https' else 80)
        return (origin_scheme == req_scheme and
                origin_host == req_hostname and
                effective_origin_port == effective_req_port)

    def _validate_request_origin(self):
        """
        防 DNS Rebinding 与跨站浏览器请求（CWE-346）：
        1. 校验 Host 头，拒绝外部陌生域名。
        2. 若携带 Origin 头，必须与当前 Host 同源。
        3. 对状态变更方法及数据/动作接口，拦截 cross-site 浏览器请求与跨源 Referer。
        """
        raw_host = request.headers.get('Host', '').strip()
        req_hostname, req_port = self._parse_host_header(raw_host)
        if not req_hostname or not self._is_allowed_host(req_hostname):
            abort(403)

        req_scheme = request.scheme
        origin = request.headers.get('Origin')
        if origin is not None:
            if not self._origin_matches_request(
                origin, req_scheme, req_hostname, req_port, strict_origin=True
            ):
                abort(403)

        is_state_changing = request.method in self._STATE_CHANGING_METHODS
        path = request.path or ''
        is_sensitive_endpoint = (
            path == '/logout' or
            any(path.startswith(prefix) for prefix in self._CROSS_SITE_BLOCKED_PREFIXES)
        )
        if is_state_changing or is_sensitive_endpoint:
            fetch_site = (request.headers.get('Sec-Fetch-Site') or '').strip().lower()
            if fetch_site == 'cross-site':
                abort(403)
            referer = request.headers.get('Referer')
            if referer is not None and origin is None:
                if not self._origin_matches_request(referer, req_scheme, req_hostname, req_port):
                    abort(403)

    _QUERY_PATH_ENDPOINTS = frozenset({
        'index', 'explore', 'jm_view', 'view_file', 'api_thumbnail', 'api_jm_images',
        'spa_view', 'api_list_files', 'api_album_images', 'api_open_file',
        'api_delete_path', 'api_download_zip', 'api_metadata', 'api_metadata_raw',
        'api_radio_context', 'blindbox', 'api_blindbox', 'api_cuts', 'upload',
        'file_content',
    })
    _DEFAULT_ROOT_FALLBACK_ENDPOINTS = frozenset({
        'index', 'spa_view', 'api_list_files', 'blindbox', 'api_blindbox',
    })
    _JSON_PATH_ENDPOINTS = frozenset({
        'api_metadata_backfill', 'api_favorites', 'api_copy_favorites',
        'api_cuts', 'api_cut',
    })

    @staticmethod
    def _deny_data_home():
        if (request.path or '').startswith('/api/'):
            return jsonify({
                'error': 'Permission denied: Cannot access internal application data directory.',
            }), 403
        abort(403)

    def _guard_data_home_request(self):
        """禁止所有文件/图片/下载/元数据接口读写 ``runtime.data_home()`` 及其子目录。"""
        from .routes.files import is_protected_data_path

        endpoint = request.endpoint or ''
        if endpoint in self._QUERY_PATH_ENDPOINTS:
            for key in ('path', 'dir', 'openFromDir', 'blindbox', 'source'):
                for value in request.args.getlist(key):
                    if is_protected_data_path(value):
                        return self._deny_data_home()
            if (endpoint in self._DEFAULT_ROOT_FALLBACK_ENDPOINTS and
                    'path' not in request.args and
                    is_protected_data_path(self.file_manager.default_path)):
                return self._deny_data_home()
            if endpoint == 'file_content':
                directory = request.args.get('dir') or self.file_manager.get_current_path()
                filename = (request.view_args or {}).get('filename') or ''
                candidate = os.path.join(os.path.abspath(directory), filename) if filename else directory
                if is_protected_data_path(directory) or is_protected_data_path(candidate):
                    return self._deny_data_home()

        if (endpoint in self._JSON_PATH_ENDPOINTS and
                request.method in self._STATE_CHANGING_METHODS):
            body = request.get_json(silent=True)
            if isinstance(body, dict):
                for key in ('path', 'destination', 'source'):
                    if is_protected_data_path(body.get(key)):
                        return self._deny_data_home()
                items = body.get('items')
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict) and is_protected_data_path(item.get('path')):
                            return self._deny_data_home()

    def __hook_jm_logging(self):
        import jmcomic
        def executor_log(topic: str, msg, e=None):
            from .common import format_ts, current_thread
            if isinstance(msg, BaseException):
                msg = str(msg)
            elif e is not None:
                msg = f'{msg}: {e}'
            msg = '[{}] [{}]:【{}】{}\n'.format(format_ts(), current_thread().name, topic, msg)
            self.jm_log_msg_queue.put(msg)

        jmcomic.JmModuleConfig.EXECUTOR_LOG = executor_log

    def verify(self):
        ip_whitelist = self.ip_whitelist
        if ip_whitelist is not None and request.remote_addr not in ip_whitelist:
            abort(404)

        """
        验证登录状态
        """
        if (self.password == '') or session.get('password', None) == self.password:
            return True
        else:
            return False

    def mobile_check(self):
        # 主模板已响应式。保留兼容判断，但设备类型与登录会话无关。
        return bool(re.search(self.MATCH_EXP, request.headers.get('User-Agent', '')))

    def url_format(self, device_isMobile, default_load_url):
        """
        返回 PC/移动端共用的响应式模板。

        保留 device_isMobile 参数以兼容现有调用点；旧 m_ 模板已经移除。
        """
        return default_load_url

    def url_random_arg(self):
        """
        url添加一个随机参数，防止浏览器缓存
        """
        from random import randint
        return randint(100000, 1000000)

    def register_routes(self):
        # 添加路由
        self.app.add_url_rule('/jm_view', 'jm_view', self.jm_view, methods=['GET'])
        self.app.add_url_rule('/explore', 'explore', self.explore, methods=['GET'])
        self.app.add_url_rule('/radio', 'radio', self.radio, methods=['GET'])
        self.app.add_url_rule('/blindbox', 'blindbox', self.blindbox, methods=['GET'])
        self.app.add_url_rule('/api/radio/context', 'api_radio_context', self.api_radio_context, methods=['GET'])
        self.app.add_url_rule('/api/blindbox', 'api_blindbox', self.api_blindbox, methods=['GET'])
        self.app.add_url_rule('/cuts', 'cuts_page', self.cuts_page, methods=['GET'])
        self.app.add_url_rule('/api/cuts', 'api_cuts', self.api_cuts, methods=['GET', 'POST'])
        self.app.add_url_rule('/api/cuts/<cut_id>', 'api_cut', self.api_cut, methods=['GET', 'PUT', 'DELETE'])
        self.app.add_url_rule('/api/cuts/<cut_id>/cbz', 'api_cut_cbz', self.api_cut_cbz, methods=['GET'])
        self.app.add_url_rule("/view_file/", 'view_file', self.view_file, methods=['GET'], strict_slashes=False)
        self.app.add_url_rule('/', 'index', self.index, methods=['GET'])
        self.app.add_url_rule('/login', 'login', self.login, methods=['GET', 'POST'])
        self.app.add_url_rule('/logout', 'logout', self.logout, methods=['GET', 'POST'])
        self.app.add_url_rule("/download_file/<filename>", 'file_content', self.file_content)
        self.app.add_url_rule('/open/<path:directory>', 'open_directory', self.open_directory)
        self.app.add_url_rule("/upload_file", 'upload', self.upload, methods=['GET', 'POST'])
        self.app.add_url_rule("/settings", 'settings_page', self.settings_page, methods=['GET'])
        self.app.add_url_rule("/stream", 'stream', self.stream, methods=['GET', 'POST'])

        # [New] SPA Routes
        self.app.add_url_rule("/spa", 'spa_view', self.spa_view, methods=['GET'])
        self.app.add_url_rule("/api/list_files", 'api_list_files', self.api_list_files, methods=['GET'])
        self.app.add_url_rule("/api/album_images", 'api_album_images', self.api_album_images, methods=['GET'])
        self.app.add_url_rule("/api/jm_images", 'api_jm_images', self.api_jm_images, methods=['GET'])
        self.app.add_url_rule("/api/thumb", 'api_thumbnail', self.api_thumbnail, methods=['GET'])
        self.app.add_url_rule("/api/open_file", 'api_open_file', self.api_open_file, methods=['GET'])
        self.app.add_url_rule("/api/delete", 'api_delete_path', self.api_delete_path, methods=['GET', 'POST'])
        self.app.add_url_rule("/api/download_zip", 'api_download_zip', self.api_download_zip, methods=['GET'])
        self.app.add_url_rule("/api/rename", 'api_rename', self.api_rename, methods=['POST'])
        self.app.add_url_rule("/api/mkdir", 'api_mkdir', self.api_mkdir, methods=['POST'])
        self.app.add_url_rule("/api/move", 'api_move', self.api_move, methods=['POST'])
        self.app.add_url_rule("/api/batch_delete", 'api_batch_delete', self.api_batch_delete, methods=['POST'])
        self.app.add_url_rule("/api/archive/unlock", 'api_archive_unlock', self.api_archive_unlock, methods=['POST'])
        self.app.add_url_rule("/api/archive/forget", 'api_archive_forget', self.api_archive_forget, methods=['POST'])

        # PWA：从根路径提供 sw / manifest（控制整站作用域）
        self.app.add_url_rule('/sw.js', 'pwa_service_worker', self.pwa_service_worker, methods=['GET'])
        self.app.add_url_rule('/manifest.webmanifest', 'pwa_manifest', self.pwa_manifest, methods=['GET'])

        # 自定义背景图路由
        self.app.add_url_rule("/api/upload_bg", 'api_upload_bg', self.api_upload_bg, methods=['POST'])
        self.app.add_url_rule("/api/background", 'api_background', self.api_background, methods=['GET'])
        self.app.add_url_rule("/api/background/clear", 'api_background_clear', self.api_background_clear,
                              methods=['POST', 'DELETE'])

        # 消息功能路由
        self.app.add_url_rule("/message", 'message_page', self.message_page, methods=['GET'])
        self.app.add_url_rule("/api/messages", 'api_get_messages', self.api_get_messages, methods=['GET'])
        self.app.add_url_rule("/api/messages", 'api_send_message', self.api_send_message, methods=['POST'])
        self.app.add_url_rule("/api/messages", 'api_delete_message', self.api_delete_message, methods=['DELETE'])

        # 获取服务器基础信息
        self.app.add_url_rule("/api/info", 'api_info', self.api_info, methods=['GET'])
        self.app.add_url_rule('/favorites', 'favorites_page', self.favorites_page, methods=['GET'])
        self.app.add_url_rule('/api/favorites', 'api_favorites', self.api_favorites,
                              methods=['GET', 'PUT', 'DELETE'])
        self.app.add_url_rule('/api/favorites/copy', 'api_copy_favorites', self.api_copy_favorites,
                              methods=['POST'])
        self.app.add_url_rule('/api/sync/config', 'api_sync_config', self.api_sync_config,
                              methods=['GET', 'PUT'])
        self.app.add_url_rule('/api/sync/state', 'api_sync_state', self.api_sync_state,
                              methods=['GET', 'POST'])

        # 漫画元数据读取与存量补写
        self.app.add_url_rule('/api/metadata', 'api_metadata', self.api_metadata,
                              methods=['GET'])
        self.app.add_url_rule('/api/metadata/raw', 'api_metadata_raw', self.api_metadata_raw,
                              methods=['GET'])
        self.app.add_url_rule('/api/metadata/backfill', 'api_metadata_backfill',
                              self.api_metadata_backfill, methods=['POST'])

        # 自动更新、桌面控制、局域网二维码与 OPDS 订阅源
        from .routes import desktop as desktop_routes, opds as opds_routes, qr as qr_routes, update as update_routes
        update_routes.register(self)
        desktop_routes.register(self)
        qr_routes.register(self)
        opds_routes.register_opds_routes(self.app, self)

    @staticmethod
    def format_server_addr(host: str, port) -> str:
        """格式化页眉/局域网展示地址；默认 80 端口省略 `:80`。"""
        try:
            port_num = int(port)
        except (TypeError, ValueError):
            port_num = None
        if port_num == 80:
            return str(host)
        return f'{host}:{port}'

    @classmethod
    def format_http_url(cls, host: str, port) -> str:
        """格式化 HTTP 访问链接；默认 80 端口省略 `:80`。"""
        return f'http://{cls.format_server_addr(host, port)}'

    def get_display_host(self, lan_ip_getter=None) -> str:
        """
        返回页眉/消息页展示的访问主机名（可直接拼 `:port`）：
        - 显式绑定 `127.0.0.1` / `localhost` -> `127.0.0.1`
        - 显式绑定 IPv6 回环 `::1` -> `[::1]`（保持 IPv6 可达）
        - 其他情况返回局域网 IP（若为 IPv6 字面量同样加方括号）。
        """
        raw_host = self.extra.get('host') or self.app.config.get('SERVER_BIND_HOST') or ''
        configured_host = str(raw_host).strip().lower()
        stripped_host = configured_host.strip('[]')
        if stripped_host in ('127.0.0.1', 'localhost'):
            return '127.0.0.1'
        if stripped_host == '::1':
            return '[::1]'
        if lan_ip_getter is not None:
            host = lan_ip_getter()
        else:
            from .driver import get_lan_ip
            host = get_lan_ip()
        if isinstance(host, str) and ':' in host and not host.startswith('['):
            return f'[{host}]'
        return host

    def prepare(self, host=None, port=None):
        """记录监听地址并注册路由（幂等）。桌面启动器用 make_server 自行服务时调用。"""
        if host:
            self.extra['host'] = host
        if port:
            self.extra['port'] = port
        if not self._routes_registered:
            self.register_routes()
            self._routes_registered = True

    def run(self, **kwargs):
        kwargs.setdefault('port', self.DEFAULT_PORT)
        from . import runtime
        if runtime.is_frozen():
            # werkzeug 的 reloader 会用 sys.executable 重新拉起自身，冻结版不可用
            kwargs['use_reloader'] = False
        if kwargs.get('use_reloader', kwargs.get('debug', self.app.debug)):
            # The child inherits this process-local key so reloads keep login cookies valid.
            if not os.environ.get('FLASK_SECRET_KEY'):
                os.environ['FLASK_SECRET_KEY'] = self.app.secret_key
        self.prepare(kwargs.get('host'), kwargs.get('port'))
        # 监听在所有 IP 地址上
        self.app.run(**kwargs)

    def api_info(self):
        from . import __version__, runtime, updater
        return jsonify({
            'version': __version__,
            'name': 'jm-view-server',
            'auth_enabled': bool(self.password),
            'mode': runtime.install_kind(),
            'desktop': self.desktop_app is not None,
            # 只读本地缓存，请求处理路径上绝不发网络请求
            'update': updater.cached_summary(),
        })

    def handle_img_overwrite(self, img_overwrite: dict):
        if not img_overwrite:
            return
        bg_dir = os.path.abspath(__file__ + '/../static/img/')
        for orig_filename, overwrite_filepath in img_overwrite.items():
            orig_filepath = os.path.join(bg_dir, orig_filename)

            # copy overwrite_filepath to orig_filepath
            if os.path.exists(overwrite_filepath):
                with open(overwrite_filepath, 'rb') as f:
                    with open(orig_filepath, 'wb') as f2:
                        f2.write(f.read())
                        print(f'overwrite img [{orig_filename}] -> [{overwrite_filepath}]')
