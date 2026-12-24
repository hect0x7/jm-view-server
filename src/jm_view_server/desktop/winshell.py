"""Small Windows shell helpers for desktop mode (pure ctypes/winreg, no deps).

Every function is safe to import and call on non-Windows platforms; the
Windows-only code paths are guarded by ``os.name == 'nt'``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

AUTOSTART_VALUE = 'jm-view-server'
_RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'

if os.name == 'nt':
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL('user32', use_last_error=True)
    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _shell32 = ctypes.WinDLL('shell32', use_last_error=True)
    _ole32 = ctypes.WinDLL('ole32', use_last_error=True)

    _HRESULT = ctypes.c_long
    _BFFCALLBACK = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.UINT,
                                      wintypes.LPARAM, wintypes.LPARAM)

    class _BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ('hwndOwner', wintypes.HWND),
            ('pidlRoot', ctypes.c_void_p),
            ('pszDisplayName', wintypes.LPWSTR),
            ('lpszTitle', wintypes.LPCWSTR),
            ('ulFlags', wintypes.UINT),
            ('lpfn', _BFFCALLBACK),
            ('lParam', wintypes.LPARAM),
            ('iImage', ctypes.c_int),
        ]

    # --- user32 ---
    _user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    _user32.MessageBoxW.restype = ctypes.c_int
    _user32.GetForegroundWindow.argtypes = []
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.SendMessageW.restype = ctypes.c_ssize_t
    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.OpenClipboard.restype = wintypes.BOOL
    _user32.CloseClipboard.argtypes = []
    _user32.CloseClipboard.restype = wintypes.BOOL
    _user32.EmptyClipboard.argtypes = []
    _user32.EmptyClipboard.restype = wintypes.BOOL
    _user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    _user32.SetClipboardData.restype = wintypes.HANDLE
    _user32.GetClipboardData.argtypes = [wintypes.UINT]
    _user32.GetClipboardData.restype = wintypes.HANDLE

    # --- kernel32 ---
    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    _kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalUnlock.restype = wintypes.BOOL
    _kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalFree.restype = wintypes.HGLOBAL

    # --- shell32 ---
    _shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(_BROWSEINFOW)]
    _shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    _shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    _shell32.SHGetPathFromIDListW.restype = wintypes.BOOL

    # --- ole32 ---
    _ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    _ole32.CoInitializeEx.restype = _HRESULT
    _ole32.CoUninitialize.argtypes = []
    _ole32.CoUninitialize.restype = None
    _ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    _ole32.CoTaskMemFree.restype = None

_COINIT_APARTMENTTHREADED = 0x2
_BIF_RETURNONLYFSDIRS = 0x0001
_BIF_EDITBOX = 0x0010
_BIF_NEWDIALOGSTYLE = 0x0040
_BFFM_INITIALIZED = 1
_BFFM_SETSELECTIONW = 0x0400 + 103
_MAX_PATH_BUF = 1024

_MB_OK = 0x0
_MB_ICONERROR = 0x10
_MB_ICONINFORMATION = 0x40
_MB_SETFOREGROUND = 0x10000
_MB_TOPMOST = 0x40000

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002


def pick_folder(title: str = '选择漫画文件夹', initial: str | None = None) -> str | None:
    """Show the native folder picker; return the chosen path or None on cancel."""
    if os.name != 'nt':
        return None
    hr = _ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
    co_inited = hr >= 0  # S_OK / S_FALSE; RPC_E_CHANGED_MODE is negative
    try:
        initial_buf = None
        if initial and os.path.isdir(initial):
            initial_buf = ctypes.create_unicode_buffer(os.path.abspath(initial))

        def _callback(hwnd, msg, lparam, data):
            if msg == _BFFM_INITIALIZED and data:
                _user32.SendMessageW(hwnd, _BFFM_SETSELECTIONW, 1, data)
            return 0

        callback = _BFFCALLBACK(_callback)  # keep alive for the dialog's lifetime
        display = ctypes.create_unicode_buffer(_MAX_PATH_BUF)
        info = _BROWSEINFOW()
        info.hwndOwner = None
        info.pidlRoot = None
        info.pszDisplayName = ctypes.cast(display, wintypes.LPWSTR)
        info.lpszTitle = title
        info.ulFlags = _BIF_RETURNONLYFSDIRS | _BIF_NEWDIALOGSTYLE | _BIF_EDITBOX
        info.lpfn = callback
        info.lParam = ctypes.addressof(initial_buf) if initial_buf is not None else 0
        pidl = _shell32.SHBrowseForFolderW(ctypes.byref(info))
        if not pidl:
            return None
        try:
            path = ctypes.create_unicode_buffer(_MAX_PATH_BUF)
            if not _shell32.SHGetPathFromIDListW(pidl, path):
                return None
            return path.value or None
        finally:
            _ole32.CoTaskMemFree(pidl)
    finally:
        if co_inited:
            _ole32.CoUninitialize()


def message_box(title: str, text: str, *, error: bool = True) -> None:
    """Show a top-most modal message box (stderr fallback off Windows)."""
    if os.name != 'nt':
        stream = sys.stderr
        if stream is not None:
            try:
                print(f'{title}: {text}', file=stream)
            except Exception:
                pass
        return
    flags = _MB_OK | _MB_SETFOREGROUND | _MB_TOPMOST
    flags |= _MB_ICONERROR if error else _MB_ICONINFORMATION
    _user32.MessageBoxW(None, text, title, flags)


def autostart_supported() -> bool:
    return os.name == 'nt'


def get_autostart() -> bool:
    if os.name != 'nt':
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, AUTOSTART_VALUE)
        return True
    except FileNotFoundError:
        return False


def set_autostart(enabled: bool, command: str) -> None:
    if os.name != 'nt':
        return
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_READ) as key:
        if enabled:
            winreg.SetValueEx(key, AUTOSTART_VALUE, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, AUTOSTART_VALUE)
            except FileNotFoundError:
                pass


def open_path(path: str) -> None:
    """Open a file, folder or URL with the platform default handler."""
    if os.name == 'nt':
        os.startfile(path)  # noqa: S606 - user-initiated shell open
        return
    cmd = ['open', path] if sys.platform == 'darwin' else ['xdg-open', path]
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


def copy_to_clipboard(text: str) -> bool:
    if os.name != 'nt':
        return False
    opened = False
    for _ in range(10):
        if _user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.05)
    if not opened:
        return False
    try:
        if not _user32.EmptyClipboard():
            return False
        data = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(data)
        handle = _kernel32.GlobalAlloc(_GMEM_MOVEABLE, size)
        if not handle:
            return False
        ptr = _kernel32.GlobalLock(handle)
        if not ptr:
            _kernel32.GlobalFree(handle)
            return False
        try:
            ctypes.memmove(ptr, data, size)
        finally:
            _kernel32.GlobalUnlock(handle)
        if not _user32.SetClipboardData(_CF_UNICODETEXT, handle):
            _kernel32.GlobalFree(handle)
            return False
        return True  # the clipboard now owns the memory
    finally:
        _user32.CloseClipboard()
