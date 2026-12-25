"""桌面模式单实例：系统级互斥锁 + ``instance.json`` 控制令牌。

- Windows：命名互斥量 ``Local\\jm-view-server.desktop``（安装器升级时也轮询它，
  等旧进程自己退出）。
- POSIX：对 ``~/.jm_view_server/desktop.lock`` 加 ``fcntl.flock`` 非阻塞排他锁。

第二次启动时读取 ``instance.json``，用其中的随机令牌调用正在运行实例的
``POST /api/desktop/activate``（仅限本机回环），让它切换目录并打开浏览器。
只在桌面模式生效；显式带参数的命令行 ``jms`` 可以多开。
"""
import json
import logging
import os
import secrets
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from .. import runtime

MUTEX_NAME = 'Local\\jm-view-server.desktop'
LOCK_NAME = 'desktop.lock'
INSTANCE_NAME = 'instance.json'
CONTROL_HEADER = 'X-JMV-Control'
_ERROR_ALREADY_EXISTS = 183

logger = logging.getLogger(__name__)


class InstanceLock:
    """进程级单实例锁。acquire() 返回 False 表示已有实例在运行。"""

    def __init__(self, mutex_name: str = MUTEX_NAME, lock_path: Optional[Path] = None):
        self.mutex_name = mutex_name
        self.lock_path = lock_path
        self._handle = None
        self._fd = None

    def acquire(self) -> bool:
        if self._handle is not None or self._fd is not None:
            return True
        if os.name == 'nt':
            return self._acquire_windows()
        return self._acquire_posix()

    def release(self) -> None:
        if self._handle is not None:
            import ctypes
            kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle(self._handle)
            self._handle = None
        if self._fd is not None:
            import fcntl
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
                self._fd = None

    def _acquire_windows(self) -> bool:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.CreateMutexW(None, False, self.mutex_name)
        error = ctypes.get_last_error()
        if not handle:
            raise OSError(error, 'CreateMutexW failed')
        if error == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def _acquire_posix(self) -> bool:
        import fcntl
        path = self.lock_path or (runtime.data_home() / LOCK_NAME)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self._fd = fd
        return True


def instance_path() -> Path:
    return runtime.data_home() / INSTANCE_NAME


def new_token() -> str:
    return secrets.token_urlsafe(24)


def write_instance(*, port: int, token: str, version: str) -> None:
    path = instance_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    # 令牌等同本机控制权，尽量只让当前用户可读
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump({'pid': os.getpid(), 'port': port, 'version': version, 'token': token}, f)
    os.replace(tmp, path)


def read_instance() -> Optional[dict]:
    try:
        with open(instance_path(), encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    port, token = data.get('port'), data.get('token')
    if not isinstance(port, int) or not isinstance(token, str) or not token:
        return None
    return data


def clear_instance(token: Optional[str] = None) -> None:
    """删除 instance.json；传入 token 时只删除属于自己的那份。"""
    if token is not None:
        current = read_instance()
        if current is not None and current.get('token') != token:
            return
    try:
        instance_path().unlink()
    except OSError:
        pass


def local_url(port: int, path: str = '/') -> str:
    try:
        is_default = int(port) == 80
    except (TypeError, ValueError):
        is_default = False
    if is_default:
        return 'http://127.0.0.1{}'.format(path)
    return 'http://127.0.0.1:{}{}'.format(port, path)


def probe(port: int, timeout: float = 1.5) -> bool:
    """确认端口上运行的确实是 jm-view-server。"""
    try:
        with _open(urllib.request.Request(local_url(port, '/api/info')), timeout) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        return isinstance(data, dict) and data.get('name') == 'jm-view-server'
    except (OSError, ValueError, urllib.error.URLError):
        return False


def activate_existing(root: Optional[str] = None, timeout: float = 3.0) -> Optional[dict]:
    """请求已运行的实例切换到 root（可选）并返回其信息；失败返回 None。

    浏览器由已运行的实例负责打开，这样打开的永远是它当前真正监听的端口。
    """
    info = read_instance()
    if info is None or not probe(info['port']):
        return None
    body = json.dumps({'root': root}).encode('utf-8')
    req = urllib.request.Request(
        local_url(info['port'], '/api/desktop/activate'), data=body, method='POST',
        headers={'Content-Type': 'application/json', CONTROL_HEADER: info['token']},
    )
    try:
        with _open(req, timeout) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode('utf-8'))
    except (OSError, ValueError, urllib.error.URLError) as e:
        logger.warning('activate existing instance failed: %s', e)
        return None


def _open(req, timeout):
    # 只访问本机回环地址，显式绕过系统 HTTP(S)_PROXY 设置
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(req, timeout=timeout)
