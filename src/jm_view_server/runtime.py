"""Runtime facts shared by the CLI, desktop launcher and updater.

Everything here is cheap, side-effect free (except the explicit cleanup and
shutdown helpers) and safe to call from frozen (PyInstaller) or plain Python.
"""
from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import sys
import threading
from pathlib import Path
from typing import Callable, List, Optional

logger = logging.getLogger(__name__)

INTERNAL_FLAG = '--jmv-internal'
DATA_HOME_ENV = 'JMV_DATA_HOME'

# Written by the apply-update helper next to the executable; lists the
# ``.jmv-backup-*`` backup directories it created so cleanup never touches
# unrelated user files.
OLD_ENTRIES_MANIFEST = '.jmv-update-old.json'
BACKUP_DIR_PREFIX = '.jmv-backup-'


# ---------------------------------------------------------------- install facts

def is_frozen() -> bool:
    return bool(getattr(sys, 'frozen', False))


def exe_dir() -> Path:
    """Directory of the running executable (the install dir when frozen)."""
    return Path(sys.executable).resolve().parent


def _package_dir() -> Path:
    return Path(__file__).resolve().parent


def install_kind() -> str:
    """'setup' | 'portable' | 'frozen' | 'pip' | 'source'."""
    if is_frozen():
        if sys.platform == 'win32':
            return 'setup' if (exe_dir() / 'unins000.exe').is_file() else 'portable'
        return 'frozen'
    pkg = _package_dir()
    if any(part in ('site-packages', 'dist-packages') for part in pkg.parts):
        return 'pip'
    repo_root = pkg.parents[1]  # <repo>/src/jm_view_server
    if (repo_root / '.git').exists() or (repo_root / 'setup.py').is_file():
        return 'source'
    return 'pip'


def platform_asset_key() -> Optional[str]:
    """'windows-x64' | 'macos-arm64' | 'linux-x64' | None (no published build)."""
    machine = platform.machine().lower()
    if sys.platform == 'win32' and machine in ('amd64', 'x86_64'):
        return 'windows-x64'
    if sys.platform == 'darwin' and machine in ('arm64', 'aarch64'):
        return 'macos-arm64'
    if sys.platform.startswith('linux') and machine in ('x86_64', 'amd64'):
        return 'linux-x64'
    return None


# ---------------------------------------------------------------- data dirs

def data_home() -> Path:
    """``~/.jm_view_server`` (override with ``JMV_DATA_HOME``)."""
    override = os.environ.get(DATA_HOME_ENV)
    if override:
        return Path(override)
    return Path(os.path.expanduser('~')) / '.jm_view_server'


def logs_dir() -> Path:
    return data_home() / 'logs'


def updates_dir() -> Path:
    return data_home() / 'updates'


# ---------------------------------------------------------------- internal commands

def internal_argv(name: str, *args: str) -> List[str]:
    """argv that re-enters this program to run internal command ``name``."""
    if is_frozen():
        return [sys.executable, INTERNAL_FLAG, name, *args]
    return [sys.executable, '-m', 'jm_view_server', INTERNAL_FLAG, name, *args]


def dispatch_internal(argv: List[str]) -> bool:
    """Run an internal command if ``argv`` (i.e. ``sys.argv[1:]``) requests one.

    Returns False when argv is not an internal invocation, so the caller
    continues with its normal startup. Returns True after a successful
    internal command; a failing one raises ``SystemExit`` with its code.
    """
    if not argv or argv[0] != INTERNAL_FLAG:
        return False
    if len(argv) < 2:
        raise SystemExit(f'{INTERNAL_FLAG} requires a command name')
    name, rest = argv[1], list(argv[2:])
    if name == 'thumb':
        from . import windows_thumbnail
        code = windows_thumbnail._cli_main()
    elif name == 'apply-update':
        from . import updater
        code = updater.run_apply_helper(rest)
    else:
        raise SystemExit(f'unknown internal command: {name}')
    if code:
        raise SystemExit(code)
    return True


# ---------------------------------------------------------------- shutdown

_shutdown_callbacks: List[Callable[[], None]] = []
_shutdown_lock = threading.Lock()


def register_shutdown_callback(cb: Callable[[], None]) -> None:
    """Register a graceful-stop hook (desktop launcher: stop server, tray, mutex)."""
    with _shutdown_lock:
        if cb not in _shutdown_callbacks:
            _shutdown_callbacks.append(cb)


def unregister_shutdown_callback(cb: Callable[[], None]) -> None:
    with _shutdown_lock:
        if cb in _shutdown_callbacks:
            _shutdown_callbacks.remove(cb)


def _hard_exit() -> None:
    os._exit(0)


def request_shutdown(delay: float = 0.5) -> bool:
    """Stop the application after ``delay`` seconds (lets the HTTP reply flush).

    Runs every registered callback on a daemon timer thread and returns True.
    Without callbacks (plain ``jms`` server via ``app.run``) the process exits
    hard instead, so an update helper waiting on this pid can proceed; returns
    False in that case.
    """
    with _shutdown_lock:
        callbacks = list(_shutdown_callbacks)

    def fire():
        if not callbacks:
            _hard_exit()
            return
        for cb in callbacks:
            try:
                cb()
            except Exception:
                logger.exception('shutdown callback failed')

    timer = threading.Timer(max(0.0, delay), fire)
    timer.daemon = True
    timer.start()
    return bool(callbacks)


# ---------------------------------------------------------------- cleanup

def _remove_path(path: Path) -> None:
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink()
    except OSError:
        pass


def _version_tuple(text: str):
    parts = text.split('.')
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)


def cleanup_old_update_files(directory: Optional[Path] = None) -> None:
    """Remove leftovers of a finished update; never raises.

    * ``*.old`` entries the apply helper created next to the executable
      (frozen builds only, or the explicit ``directory``).
    * ``updates/<ver>/`` folders for versions not newer than the running one.
    """
    if directory is None and is_frozen():
        directory = exe_dir()
    if directory is not None:
        try:
            _cleanup_old_entries(Path(directory))
        except OSError:
            pass
    try:
        _cleanup_update_downloads()
    except OSError:
        pass


def _is_valid_backup_entry(name) -> bool:
    return (isinstance(name, str)
            and name.startswith(BACKUP_DIR_PREFIX)
            and len(name) > len(BACKUP_DIR_PREFIX)
            and Path(name).name == name
            and '/' not in name
            and '\\' not in name)


def _cleanup_old_entries(directory: Path) -> None:
    manifest = directory / OLD_ENTRIES_MANIFEST
    if not manifest.is_file():
        return
    try:
        data = json.loads(manifest.read_text(encoding='utf-8'))
        names = data.get('old_entries') if isinstance(data, dict) else None
    except (OSError, ValueError):
        return
    if not isinstance(names, list):
        return
    candidates = [directory / n for n in names if _is_valid_backup_entry(n)]
    for path in candidates:
        if path.exists() or path.is_symlink():
            _remove_path(path)
    if not any(p.exists() or p.is_symlink() for p in candidates):
        _remove_path(manifest)


def _cleanup_update_downloads() -> None:
    from . import __version__
    current = _version_tuple(__version__)
    root = updates_dir()
    if current is None or not root.is_dir():
        return
    for child in root.iterdir():
        ver = _version_tuple(child.name)
        if child.is_dir() and ver is not None and ver <= current:
            _remove_path(child)
