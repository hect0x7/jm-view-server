"""桌面模式日志：滚动日志文件 + 窗口化 exe 的 stdio 兜底重定向。

窗口化（console=False）的 PyInstaller exe 中 ``sys.stdout``/``sys.stderr`` 为 None，
werkzeug / jmcomic / 第三方库的输出要么抛异常要么静默丢失，所以必须在导入
Flask 之前把它们接到日志文件上。
"""
import io
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .. import runtime

LOG_NAME = 'jm-view-server.log'
MAX_BYTES = 2 * 1024 * 1024
BACKUP_COUNT = 3
_FORMAT = '%(asctime)s [%(levelname)s] %(name)s: %(message)s'

_lock = threading.Lock()
_configured_path = None


class _LoggerStream(io.TextIOBase):
    """把 print()/write() 的整行输出转交给 logger，供 sys.stdout/sys.stderr 替身使用。"""

    def __init__(self, logger: logging.Logger, level: int):
        super().__init__()
        self._logger = logger
        self._level = level
        self._buffer = ''
        self._buffer_lock = threading.Lock()
        self._local = threading.local()  # 防止日志处理器出错时写回 stderr 造成递归

    @property
    def encoding(self):
        return 'utf-8'

    def writable(self):
        return True

    def isatty(self):
        return False

    def write(self, text):
        if not isinstance(text, str):
            text = str(text)
        with self._buffer_lock:
            self._buffer += text
            *lines, self._buffer = self._buffer.split('\n')
        if getattr(self._local, 'busy', False):
            return len(text)
        self._local.busy = True
        try:
            for line in lines:
                line = line.rstrip('\r')
                if line:
                    self._logger.log(self._level, line)
        finally:
            self._local.busy = False
        return len(text)

    def flush(self):
        with self._buffer_lock:
            pending, self._buffer = self._buffer, ''
        if pending.strip():
            self._logger.log(self._level, pending.rstrip('\r'))


def log_file_path() -> Path:
    return runtime.logs_dir() / LOG_NAME


def setup_logging(*, console: bool) -> Path:
    """配置根 logger 写入滚动日志文件；幂等。

    :param console: 有可用控制台时保留原有输出，只额外写文件；
                    窗口化进程（stdio 为 None）则把 stdout/stderr 重定向到日志。
    :return: 日志文件路径
    """
    global _configured_path
    with _lock:
        if _configured_path is not None:
            return _configured_path
        path = log_file_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT,
                                      encoding='utf-8', delay=True)
        handler.setFormatter(logging.Formatter(_FORMAT))
        root = logging.getLogger()
        root.addHandler(handler)
        if root.level == logging.NOTSET or root.level > logging.INFO:
            root.setLevel(logging.INFO)
        # 每张图片一条访问日志会迅速冲掉有用信息，桌面模式只记警告以上
        logging.getLogger('werkzeug').setLevel(logging.WARNING)

        if not console or sys.stdout is None:
            sys.stdout = _LoggerStream(logging.getLogger('stdout'), logging.INFO)
        if not console or sys.stderr is None:
            sys.stderr = _LoggerStream(logging.getLogger('stderr'), logging.WARNING)
        _configured_path = path
        return path
