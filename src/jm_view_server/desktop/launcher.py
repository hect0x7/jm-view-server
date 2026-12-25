"""桌面启动器：托盘 + 单实例 + 可重启的 HTTP 服务。

- ``run_gui(argv)``：窗口化 exe（``jm-view-server.exe``）入口，所有快捷方式指向它。
- ``run_desktop(argv, console=True)``：冻结版 ``jms`` 不带参数启动时进入同样的桌面模式。

服务通过 ``werkzeug.serving.make_server`` 在线程中运行，而不是 ``app.run``，
这样切换目录 / 端口 / 密码时可以干净地停止并重建 JmServer；持久化的
``secret_key`` 保证重启后登录状态仍然有效。
"""
import argparse
import logging
import os
import socket
import sys
import threading
import time
import webbrowser
from typing import Optional, Tuple

from .. import __version__, runtime
from ..routes.files import is_protected_data_path
from . import config as desktop_config
from . import instance, logs

logger = logging.getLogger(__name__)

APP_TITLE = 'jm-view-server'
GUI_EXE_NAME = 'jm-view-server.exe'
UPDATE_RECHECK_SECONDS = 6 * 3600  # 托盘常驻时定期复查（updater 自带 24h 缓存）


def build_parser():
    parser = argparse.ArgumentParser(
        prog='jm-view-server',
        description='jm-view-server 桌面版：在后台共享漫画文件夹，用浏览器或手机阅读。',
    )
    parser.add_argument('path', nargs='?',
                        help='要共享的漫画文件夹（资源管理器右键“用 jm-view-server 打开”会传入）')
    parser.add_argument('--background', action='store_true',
                        help='开机自启时使用：不自动打开浏览器')
    return parser


def autostart_command() -> Optional[str]:
    """开机自启命令；仅 Windows 冻结版（安装版/便携版）支持。"""
    if os.name != 'nt' or not runtime.is_frozen():
        return None
    exe = runtime.exe_dir() / GUI_EXE_NAME
    if not exe.is_file():
        return None
    return '"{}" --background'.format(exe)


def _format_port_candidates(candidates) -> str:
    if not candidates:
        return ''
    if len(candidates) == 1:
        return str(candidates[0])
    if candidates[0] == 80 and candidates[1] != 81:
        if len(candidates) == 2:
            return '80 及 {}'.format(candidates[1])
        return '80 及 {}-{}'.format(candidates[1], candidates[-1])
    return '{}-{}'.format(candidates[0], candidates[-1])


def _port_available(host: str, port: int) -> bool:
    """不带 SO_REUSEADDR 试绑定，并确认本机回环上没有服务在监听。

    Windows 上 SO_REUSEADDR 允许重复绑定同一端口，单靠 make_server 成功与否
    无法判断端口是否真的空闲；Linux/macOS 非 root 绑定 <1024 端口可能抛 PermissionError，
    统一捕获为不可用以便安全回退到高位端口。
    """
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.3):
            return False
    except (PermissionError, OSError):
        pass
    family = socket.AF_INET6 if ':' in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, port))
        return True
    except (PermissionError, OSError):
        return False
    finally:
        sock.close()


def _bind_http_server(host: str, port: int, app):
    """封装 make_server，将 Werkzeug 端口冲突时可能抛出的 SystemExit 统一转为 OSError。"""
    from werkzeug.serving import make_server
    try:
        return make_server(host, port, app, threaded=True)
    except SystemExit as exc:
        raise OSError('端口 {} 绑定失败 (exit={})'.format(port, exc.code)) from exc


class DesktopApp:
    """桌面模式运行时：持有配置、HTTP 服务、托盘与单实例令牌。"""

    def __init__(self, cfg: dict, *, console: bool, background: bool, tray_enabled: bool):
        self.cfg = cfg
        self.console = console
        self.background = background
        self.tray_enabled = tray_enabled
        self.token = instance.new_token()
        self.started_at = int(time.time())
        self.port = None
        self.server = None
        self.httpd = None
        self.tray = None
        self._http_thread = None
        self._lock = threading.RLock()
        self._stopped = threading.Event()
        self._update_notified = None

    # ------------------------------------------------------------ server lifecycle
    def _build_server(self, port: int):
        from ..app import JmServer
        cfg = self.cfg
        server = JmServer(cfg['root'], cfg['password'], host=cfg['host'], port=port,
                          env={'FLASK_SECRET_KEY': cfg['secret_key']})
        server.desktop_app = self
        return server

    def _pick_port(self, preferred: int, *, own_port: Optional[int] = None) -> int:
        candidates = desktop_config.candidate_ports(preferred)
        for port in candidates:
            if port == own_port or _port_available(self.cfg['host'], port):
                return port
        raise OSError('端口 {} 都被占用或无权限，请在设置中换一个端口'.format(
            _format_port_candidates(candidates)))

    def _activate_bound_server(self, server, httpd, port: int) -> None:
        self.server, self.httpd, self.port = server, httpd, port
        instance.write_instance(port=port, token=self.token, version=__version__)
        self._http_thread = threading.Thread(target=httpd.serve_forever, name='jmv-http',
                                             daemon=True)
        self._http_thread.start()
        logger.info('serving %s on %s:%s', self.cfg['root'], self.cfg['host'], port)

    def start_server(self, port: Optional[int] = None) -> None:
        with self._lock:
            host = self.cfg['host']
            if port is not None:
                server = self._build_server(port)
                server.prepare(host=host, port=port)
                httpd = _bind_http_server(host, port, server.app)
                self._activate_bound_server(server, httpd, port)
                return

            last_err = None
            candidates = desktop_config.candidate_ports(self.cfg['port'])
            for cand in candidates:
                if not _port_available(host, cand):
                    continue
                server = self._build_server(cand)
                server.prepare(host=host, port=cand)
                try:
                    httpd = _bind_http_server(host, cand, server.app)
                except (PermissionError, OSError) as exc:
                    last_err = exc
                    continue
                self._activate_bound_server(server, httpd, cand)
                return
            raise last_err or OSError('端口 {} 都被占用或无权限，请在设置中换一个端口'.format(
                _format_port_candidates(candidates)))

    def stop_server(self) -> None:
        with self._lock:
            httpd, thread = self.httpd, self._http_thread
            self.httpd = self._http_thread = None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None:
            thread.join(5)

    def restart(self, port: Optional[int] = None) -> None:
        with self._lock:
            old_port = self.port
            # 切换到新端口时先完成绑定再停旧服务，避免新端口冲突导致服务中断、托盘孤立
            if self.httpd is not None and port is not None and port != old_port:
                host = self.cfg['host']
                new_server = self._build_server(port)
                new_server.prepare(host=host, port=port)
                try:
                    new_httpd = _bind_http_server(host, port, new_server.app)
                except (PermissionError, OSError):
                    logger.exception('bind on new port %s failed; keeping server on %s',
                                     port, old_port)
                    if old_port is not None:
                        self.cfg['port'] = old_port
                        desktop_config.save(self.cfg)
                    self._refresh_tray()
                    return
                self.stop_server()
                self._activate_bound_server(new_server, new_httpd, port)
            else:
                target = port if port is not None else old_port
                self.stop_server()
                try:
                    self.start_server(target)
                except (PermissionError, OSError):
                    logger.exception('restart on port %s failed, falling back', target)
                    self.start_server(None)
        self._refresh_tray()

    def _defer(self, func, *args, delay: float = 0.3) -> None:
        """延迟执行，保证当前 HTTP 响应先发出去再重启服务。"""
        timer = threading.Timer(delay, self._safe_call, args=(func,) + args)
        timer.daemon = True
        timer.start()

    @staticmethod
    def _safe_call(func, *args):
        try:
            func(*args)
        except Exception:
            logger.exception('desktop task failed: %s', getattr(func, '__name__', func))

    # ------------------------------------------------------------ info
    @property
    def lan_url(self) -> str:
        server = self.server
        host = server.get_display_host() if server is not None else '127.0.0.1'
        try:
            is_default = int(self.port) == 80
        except (TypeError, ValueError):
            is_default = False
        if is_default:
            return 'http://{}'.format(host)
        return 'http://{}:{}'.format(host, self.port)

    def local_url(self, path: str = '/') -> str:
        return instance.local_url(self.port, path)

    def status(self) -> dict:
        from . import winshell
        supported = autostart_command() is not None
        return {
            'desktop': True,
            'version': __version__,
            'mode': runtime.install_kind(),
            'root': self.cfg['root'],
            'port': self.port,
            'preferred_port': self.cfg['port'],
            'lan_url': self.lan_url,
            'log_dir': str(runtime.logs_dir()),
            'data_dir': str(runtime.data_home()),
            'autostart_supported': supported,
            'pick_folder_supported': winshell.autostart_supported(),
            'autostart': winshell.get_autostart() if supported else False,
            'open_browser': self.cfg['open_browser'],
            'check_update': _auto_check_enabled(),
            'password_set': bool(self.cfg['password']),
            'started_at': self.started_at,
        }

    # ------------------------------------------------------------ actions
    def update_config(self, changes: dict) -> dict:
        """校验 + 持久化配置；目录/端口/密码变化时在响应发出后重启服务。

        ``autostart`` 不写入 desktop.json，直接读写注册表；``check_update`` 转交
        updater 的更新设置（桌面与命令行共用同一个开关）。
        """
        changes = dict(changes)
        autostart = changes.pop('autostart', None)
        check_update = changes.pop('check_update', None)
        if check_update is not None:
            if not isinstance(check_update, bool):
                raise ValueError('check_update 必须是布尔值')
            from .. import updater
            updater.save_settings(auto_check=check_update)
        if autostart is not None:
            self.set_autostart(autostart)
        with self._lock:
            new_cfg = desktop_config.apply_changes(self.cfg, changes)
            port_changed = new_cfg['port'] != self.cfg['port']
            needs_restart = port_changed or any(
                new_cfg[key] != self.cfg[key] for key in ('root', 'password'))
            target_port = self.port
            if port_changed:
                target_port = self._pick_port(new_cfg['port'], own_port=self.port)
            self.cfg = new_cfg
            desktop_config.save(new_cfg)
        result = {'ok': True, 'restart': needs_restart, 'port': target_port}
        if needs_restart:
            result['restart_url'] = instance.local_url(target_port, '/settings#about')
            self._defer(self.restart, target_port)
        else:
            self._refresh_tray()
        return result

    def set_autostart(self, enabled) -> None:
        from . import winshell
        if not isinstance(enabled, bool):
            raise ValueError('autostart 必须是布尔值')
        command = autostart_command()
        if command is None:
            if enabled:
                raise ValueError('当前运行方式不支持开机自启（仅 Windows 安装版/便携版）')
            return
        winshell.set_autostart(enabled, command)

    def activate(self, root: Optional[str] = None) -> dict:
        """第二个实例（如资源管理器右键菜单）请求激活：可选切换目录，然后打开浏览器。"""
        if root:
            root = os.path.abspath(root)
            if os.path.isdir(root) and os.path.normcase(root) != os.path.normcase(self.cfg['root'] or ''):
                result = self.update_config({'root': root})
                self._defer(self.open_browser, delay=1.5)
                return result
        self._defer(self.open_browser, delay=0.1)
        return {'ok': True, 'restart': False, 'port': self.port}

    def open_browser(self, path: str = '/') -> None:
        try:
            webbrowser.open(self.local_url(path))
        except Exception:
            logger.exception('open browser failed')

    def shutdown(self) -> None:
        """请求退出（线程安全，可重复调用）；实际清理在主线程完成。"""
        self._stopped.set()

    # ------------------------------------------------------------ tray
    def _menu(self):
        from . import winshell
        from .tray_win import MenuItem
        supported = autostart_command() is not None
        return [
            MenuItem('打开浏览器', self.open_browser, default=True),
            MenuItem('复制局域网地址', lambda: winshell.copy_to_clipboard(self.lan_url)),
            MenuItem(None),
            MenuItem('更换漫画文件夹…', lambda: self._spawn(self._pick_folder_from_tray)),
            MenuItem('开机自启', lambda: self._spawn(self._toggle_autostart),
                     checked=supported and winshell.get_autostart(), enabled=supported),
            MenuItem('检查更新', lambda: self._spawn(self._check_update_from_tray)),
            MenuItem('打开日志文件夹', lambda: winshell.open_path(str(runtime.logs_dir()))),
            MenuItem(None),
            MenuItem('退出', self.shutdown),
        ]

    def _spawn(self, func) -> None:
        threading.Thread(target=self._safe_call, args=(func,), daemon=True).start()

    def _tooltip(self) -> str:
        return '{} v{}\n{}'.format(APP_TITLE, __version__, self.lan_url)

    def _refresh_tray(self) -> None:
        if self.tray is not None:
            self.tray.set_tooltip(self._tooltip())

    def notify(self, title: str, message: str) -> None:
        if self.tray is not None:
            self.tray.notify(title, message)
        elif self.console:
            print('[{}] {}'.format(title, message))

    def _pick_folder_from_tray(self) -> None:
        from . import winshell
        root = winshell.pick_folder('选择要共享的漫画文件夹', self.cfg['root'])
        if root:
            self.update_config({'root': root})
            self._defer(self.open_browser, delay=1.5)

    def _toggle_autostart(self) -> None:
        from . import winshell
        enabled = not winshell.get_autostart()
        self.set_autostart(enabled)
        self.notify(APP_TITLE, '已开启开机自启' if enabled else '已关闭开机自启')

    def _check_update_from_tray(self) -> None:
        from .. import updater
        result = updater.check(force=True)
        if result.get('error'):
            self.notify('检查更新失败', str(result['error']))
        elif result.get('available'):
            self.open_browser('/settings#about')
        else:
            self.notify(APP_TITLE, '已是最新版本 v{}'.format(__version__))

    def _update_loop(self) -> None:
        from .. import updater
        while not self._stopped.is_set():
            if _auto_check_enabled():
                try:
                    result = updater.check(force=False)
                    latest = result.get('latest')
                    if result.get('available') and latest and latest != self._update_notified:
                        self._update_notified = latest
                        self.notify('发现新版本 v{}'.format(latest), '在“设置 → 关于与更新”中一键更新')
                except Exception:
                    logger.exception('background update check failed')
            if self._stopped.wait(UPDATE_RECHECK_SECONDS):
                break

    def _start_tray(self) -> None:
        from .tray_win import Tray
        self.tray = Tray(tooltip=self._tooltip(), menu_provider=self._menu,
                         on_default=self.open_browser)
        try:
            self.tray.start()
        except Exception:
            logger.exception('tray icon unavailable')
            self.tray = None

    # ------------------------------------------------------------ main loop
    def run(self) -> int:
        self.start_server()
        runtime.register_shutdown_callback(self.shutdown)
        try:
            if self.tray_enabled:
                self._start_tray()
            if self.console:
                print_banner(self)
            self.notify('{} 已在后台运行'.format(APP_TITLE),
                        '{}\n双击托盘图标打开浏览器，右键查看更多操作'.format(self.lan_url))
            if self.cfg['open_browser'] and not self.background:
                self.open_browser()
            threading.Thread(target=self._update_loop, name='jmv-update-check', daemon=True).start()
            try:
                while not self._stopped.wait(0.5):
                    pass
            except KeyboardInterrupt:
                if self.console:
                    print('\n已停止。')
        finally:
            runtime.unregister_shutdown_callback(self.shutdown)
            self._stopped.set()
            if self.tray is not None:
                self.tray.stop()
                self.tray = None
            self.stop_server()
            instance.clear_instance(self.token)
        return 0


def _auto_check_enabled() -> bool:
    """“自动检查更新”开关：同时遵守 JMV_NO_UPDATE_CHECK 环境变量与更新设置。"""
    if os.environ.get('JMV_NO_UPDATE_CHECK', '').strip().lower() in ('1', 'true', 'yes', 'on'):
        return False
    from .. import updater
    try:
        return bool(updater.get_settings()['auto_check'])
    except Exception:
        logger.exception('read update settings failed')
        return False


def print_banner(app: DesktopApp) -> None:
    print('=' * 48)
    print('{} v{} 桌面模式已启动'.format(APP_TITLE, __version__))
    print('共享目录 : {}'.format(app.cfg['root']))
    print('本机访问 : {}'.format(app.local_url('')))
    print('局域网访问: {}'.format(app.lan_url))
    if not app.cfg['password']:
        print('提示     : 未设置密码，同一局域网内任何人都能访问（可用 jms -P <密码> 或在 desktop.json 中配置 password）')
    qr_text = terminal_qr(app.lan_url)
    if qr_text:
        print('手机扫码访问:')
        print(qr_text)
    print('按 Ctrl+C 停止服务')
    print('=' * 48)


def terminal_qr(url: str) -> Optional[str]:
    """stdout 是 UTF-8 终端时返回半块字符二维码，否则返回 None（GBK 控制台不打印）。"""
    stream = sys.stdout
    if stream is None or not stream.isatty():
        return None
    if (getattr(stream, 'encoding', '') or '').lower().replace('-', '') != 'utf8':
        return None
    try:
        from ..qr import to_terminal
        return to_terminal(url)
    except Exception:
        logger.exception('terminal QR rendering failed')
        return None


def _resolve_initial_root(path_arg: Optional[str], cfg: dict, *, can_pick: bool,
                          console: bool) -> Tuple[Optional[str], int]:
    """解析启动时要共享的根目录；绝不静默回退到用户主目录 ``~``。

    返回 ``(resolved_root, exit_code)``：``resolved_root`` 为 None 时调用方直接以
    ``exit_code`` 退出（用户在文件夹选择框中点取消时 ``exit_code == 0``）。
    """
    if path_arg:
        resolved = os.path.abspath(os.path.expanduser(path_arg))
        if not os.path.isdir(resolved):
            _report_fatal(console, '目录不存在: {}'.format(path_arg))
            return None, 2
        if is_protected_data_path(resolved):
            _report_fatal(console, '不能将应用内部数据目录设为共享目录: {}'.format(resolved))
            return None, 2
        return resolved, 0

    saved_root = cfg.get('root')
    if saved_root and os.path.isdir(saved_root) and not is_protected_data_path(saved_root):
        return saved_root, 0

    if can_pick:
        from . import winshell
        if saved_root:
            prompt = '原共享目录不存在或未挂载（{}），请重新选择漫画文件夹'.format(saved_root)
        else:
            prompt = '选择要共享的漫画文件夹（之后可在托盘或设置页更换）'
        picked = winshell.pick_folder(prompt)
        if not picked:
            logger.info('folder picker cancelled; exiting cleanly without starting server')
            return None, 0
        resolved = os.path.abspath(picked)
        if not os.path.isdir(resolved):
            _report_fatal(console, '所选目录不可用: {}'.format(resolved))
            return None, 2
        if is_protected_data_path(resolved):
            _report_fatal(console, '不能将应用内部数据目录设为共享目录: {}'.format(resolved))
            return None, 2
        return resolved, 0

    if saved_root:
        _report_fatal(console, '原共享目录不存在（{}），请重新指定漫画文件夹启动，例如: jms /path/to/comics'.format(saved_root))
    else:
        _report_fatal(console, '首次启动请指定要共享的漫画文件夹，例如: jms /path/to/comics')
    return None, 2


def _report_fatal(console: bool, message: str) -> None:
    logger.error(message)
    if console:
        print(message, file=sys.stderr)
        return
    from . import winshell
    winshell.message_box(APP_TITLE, message, error=True)


def _flush_logs() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            try:
                stream.flush()
            except Exception:
                pass
    for handler in logging.getLogger().handlers:
        try:
            handler.flush()
        except Exception:
            pass


def _finalize_exit(code: int, hard_exit: bool) -> int:
    _flush_logs()
    if hard_exit:
        # 跳过 Python 解释器对非 daemon 线程（如 jmcomic 下载线程）的 join 等待，
        # 确保托盘“退出”与便携版自动更新的 PID 等待不会卡死。
        os._exit(code)
    return code


def run_desktop(argv=None, *, console: bool = True, hard_exit: bool = True) -> int:
    """桌面模式主流程；返回进程退出码（``hard_exit=True`` 时清理完毕后直接 ``os._exit``）。"""
    args = build_parser().parse_args(list(argv or []))
    log_path = logs.setup_logging(console=console)
    runtime.cleanup_old_update_files()
    if args.path:
        candidate = os.path.abspath(os.path.expanduser(args.path))
        if not os.path.isdir(candidate):
            _report_fatal(console, '目录不存在: {}'.format(args.path))
            return _finalize_exit(2, hard_exit)
        if is_protected_data_path(candidate):
            _report_fatal(console, '不能将应用内部数据目录设为共享目录: {}'.format(candidate))
            return _finalize_exit(2, hard_exit)

    lock = instance.InstanceLock()
    if not lock.acquire():
        root = os.path.abspath(os.path.expanduser(args.path)) if args.path else None
        for _ in range(10):  # 另一个实例可能还在启动中
            if instance.activate_existing(root) is not None:
                return _finalize_exit(0, hard_exit)
            time.sleep(0.5)
        _report_fatal(console, '{} 已在运行，请在任务栏右下角的托盘图标中操作。'.format(APP_TITLE))
        return _finalize_exit(1, hard_exit)

    code = 1
    try:
        cfg = desktop_config.load()
        tray_enabled = os.name == 'nt'
        root, root_code = _resolve_initial_root(args.path, cfg, can_pick=tray_enabled,
                                                console=console)
        if root is None:
            code = root_code
        else:
            if root != cfg['root']:
                cfg = desktop_config.apply_changes(cfg, {'root': root})
                desktop_config.save(cfg)
            app = DesktopApp(cfg, console=console, background=args.background,
                             tray_enabled=tray_enabled)
            code = app.run()
    except desktop_config.ConfigCorruptError as e:
        logger.error('corrupt desktop config: %s', e)
        _report_fatal(console, '{}\n\n详细日志：{}'.format(e, log_path))
        code = 1
    except Exception as e:
        logger.exception('desktop launcher crashed')
        _report_fatal(console, '启动失败：{}\n\n详细日志：{}'.format(e, log_path))
        code = 1
    finally:
        lock.release()
    return _finalize_exit(code, hard_exit)


def run_gui(argv=None, *, hard_exit: bool = True) -> int:
    """窗口化 exe 入口（无控制台）。"""
    return run_desktop(argv, console=False, hard_exit=hard_exit)
