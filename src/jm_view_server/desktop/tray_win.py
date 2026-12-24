"""Minimal Windows notification-area (system tray) icon in pure ctypes.

Importable on every platform; ``Tray.start()`` raises ``RuntimeError`` off
Windows. All Win32 calls have explicit argtypes/restype so pointer-sized
values (HWND/WPARAM/LPARAM/LRESULT) are never truncated on 64-bit Python.
"""

from __future__ import annotations

import itertools
import logging
import os
import sys
import threading
import time
from typing import Callable, NamedTuple

logger = logging.getLogger(__name__)


class MenuItem(NamedTuple):
    label: str | None            # None => separator
    callback: Callable[[], None] | None = None
    checked: bool = False
    enabled: bool = True
    default: bool = False        # rendered bold (SetMenuDefaultItem)


# --- constants -------------------------------------------------------------
_WM_NULL = 0x0000
_WM_DESTROY = 0x0002
_WM_CLOSE = 0x0010
_WM_CONTEXTMENU = 0x007B
_WM_LBUTTONDBLCLK = 0x0203
_WM_RBUTTONUP = 0x0205
_WM_USER = 0x0400
_WM_APP = 0x8000
_WM_TRAYICON = _WM_APP + 1
_NIN_SELECT = _WM_USER + 0
_NIN_KEYSELECT = _WM_USER + 1

_NIM_ADD = 0x0
_NIM_MODIFY = 0x1
_NIM_DELETE = 0x2
_NIM_SETVERSION = 0x4
_NIF_MESSAGE = 0x01
_NIF_ICON = 0x02
_NIF_TIP = 0x04
_NIF_INFO = 0x10
_NIF_SHOWTIP = 0x80
_NIIF_INFO = 0x1
_NOTIFYICON_VERSION_4 = 4

_MF_STRING = 0x0000
_MF_GRAYED = 0x0001
_MF_CHECKED = 0x0008
_MF_SEPARATOR = 0x0800
_TPM_RIGHTBUTTON = 0x0002
_TPM_NONOTIFY = 0x0080
_TPM_RETURNCMD = 0x0100

_WS_OVERLAPPED = 0x00000000
_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x0010
_LR_DEFAULTSIZE = 0x0040
_SM_CXSMICON = 49
_SM_CYSMICON = 50
_IDI_APPLICATION = 32512
_MSGFLT_ALLOW = 1

_TIP_MAX = 127
_INFO_MAX = 255
_INFO_TITLE_MAX = 63
_ICON_ID = 1
_DEFAULT_DEBOUNCE = 0.6
_ADD_RETRY_SECONDS = 3.5
_START_TIMEOUT = 5.0

_class_counter = itertools.count(1)

if os.name == 'nt':
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL('user32', use_last_error=True)
    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _shell32 = ctypes.WinDLL('shell32', use_last_error=True)

    LRESULT = ctypes.c_ssize_t
    HICON = wintypes.HICON
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class _GUID(ctypes.Structure):
        _fields_ = [
            ('Data1', wintypes.DWORD),
            ('Data2', wintypes.WORD),
            ('Data3', wintypes.WORD),
            ('Data4', ctypes.c_ubyte * 8),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ('cbSize', wintypes.DWORD),
            ('hWnd', wintypes.HWND),
            ('uID', wintypes.UINT),
            ('uFlags', wintypes.UINT),
            ('uCallbackMessage', wintypes.UINT),
            ('hIcon', HICON),
            ('szTip', ctypes.c_wchar * 128),
            ('dwState', wintypes.DWORD),
            ('dwStateMask', wintypes.DWORD),
            ('szInfo', ctypes.c_wchar * 256),
            ('uVersion', wintypes.UINT),  # union with uTimeout
            ('szInfoTitle', ctypes.c_wchar * 64),
            ('dwInfoFlags', wintypes.DWORD),
            ('guidItem', _GUID),
            ('hBalloonIcon', HICON),
        ]

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ('cbSize', wintypes.UINT),
            ('style', wintypes.UINT),
            ('lpfnWndProc', WNDPROC),
            ('cbClsExtra', ctypes.c_int),
            ('cbWndExtra', ctypes.c_int),
            ('hInstance', wintypes.HINSTANCE),
            ('hIcon', HICON),
            ('hCursor', wintypes.HANDLE),
            ('hbrBackground', wintypes.HANDLE),
            ('lpszMenuName', wintypes.LPCWSTR),
            ('lpszClassName', wintypes.LPCWSTR),
            ('hIconSm', HICON),
        ]

    def _decl(func, argtypes, restype):
        func.argtypes = argtypes
        func.restype = restype

    _decl(_kernel32.GetModuleHandleW, [wintypes.LPCWSTR], wintypes.HMODULE)
    _decl(_user32.RegisterClassExW, [ctypes.POINTER(WNDCLASSEXW)], wintypes.ATOM)
    _decl(_user32.UnregisterClassW, [wintypes.LPCWSTR, wintypes.HINSTANCE], wintypes.BOOL)
    _decl(_user32.CreateWindowExW,
          [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
           wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID],
          wintypes.HWND)
    _decl(_user32.DestroyWindow, [wintypes.HWND], wintypes.BOOL)
    _decl(_user32.DefWindowProcW, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], LRESULT)
    _decl(_user32.GetMessageW, [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT],
          wintypes.BOOL)
    _decl(_user32.TranslateMessage, [ctypes.POINTER(wintypes.MSG)], wintypes.BOOL)
    _decl(_user32.DispatchMessageW, [ctypes.POINTER(wintypes.MSG)], LRESULT)
    _decl(_user32.PostMessageW, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], wintypes.BOOL)
    _decl(_user32.PostQuitMessage, [ctypes.c_int], None)
    _decl(_user32.RegisterWindowMessageW, [wintypes.LPCWSTR], wintypes.UINT)
    _decl(_user32.ChangeWindowMessageFilterEx, [wintypes.HWND, wintypes.UINT, wintypes.DWORD, wintypes.LPVOID],
          wintypes.BOOL)
    _decl(_user32.CreatePopupMenu, [], wintypes.HMENU)
    _decl(_user32.AppendMenuW, [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR], wintypes.BOOL)
    _decl(_user32.SetMenuDefaultItem, [wintypes.HMENU, wintypes.UINT, wintypes.UINT], wintypes.BOOL)
    _decl(_user32.DestroyMenu, [wintypes.HMENU], wintypes.BOOL)
    _decl(_user32.TrackPopupMenu,
          [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID],
          wintypes.BOOL)
    _decl(_user32.SetForegroundWindow, [wintypes.HWND], wintypes.BOOL)
    _decl(_user32.GetCursorPos, [ctypes.POINTER(wintypes.POINT)], wintypes.BOOL)
    _decl(_user32.GetSystemMetrics, [ctypes.c_int], ctypes.c_int)
    _decl(_user32.LoadImageW,
          [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT],
          wintypes.HANDLE)
    _decl(_user32.LoadIconW, [wintypes.HINSTANCE, ctypes.c_void_p], HICON)
    _decl(_user32.DestroyIcon, [HICON], wintypes.BOOL)
    _decl(_shell32.ExtractIconExW,
          [wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(HICON), ctypes.POINTER(HICON), wintypes.UINT],
          wintypes.UINT)
    _decl(_shell32.Shell_NotifyIconW, [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)], wintypes.BOOL)


def _build_menu(items: list[MenuItem]):
    """Create a popup menu from ``items``.

    Returns ``(hmenu, id_map)`` where ``id_map`` maps command id -> callback
    (ids start at 1 because TrackPopupMenu returns 0 on cancel). The caller
    owns ``hmenu`` and must ``DestroyMenu`` it.
    """
    if os.name != 'nt':
        raise RuntimeError('tray menus are only supported on Windows')
    hmenu = _user32.CreatePopupMenu()
    if not hmenu:
        raise ctypes.WinError(ctypes.get_last_error())
    id_map: dict[int, Callable[[], None] | None] = {}
    default_id = 0
    next_id = 1
    try:
        for item in items:
            if item.label is None:
                _user32.AppendMenuW(hmenu, _MF_SEPARATOR, 0, None)
                continue
            flags = _MF_STRING
            if item.checked:
                flags |= _MF_CHECKED
            if not item.enabled:
                flags |= _MF_GRAYED
            cmd_id = next_id
            next_id += 1
            if not _user32.AppendMenuW(hmenu, flags, cmd_id, item.label):
                raise ctypes.WinError(ctypes.get_last_error())
            id_map[cmd_id] = item.callback
            if item.default and not default_id:
                default_id = cmd_id
        if default_id:
            _user32.SetMenuDefaultItem(hmenu, default_id, 0)
    except Exception:
        _user32.DestroyMenu(hmenu)
        raise
    return hmenu, id_map


def _safe_call(callback: Callable[[], None] | None, what: str) -> None:
    if callback is None:
        return
    try:
        callback()
    except Exception:
        logger.exception('tray %s callback failed', what)


class Tray:
    def __init__(self, *, tooltip: str, menu_provider: Callable[[], list[MenuItem]],
                 on_default: Callable[[], None], icon_path: str | None = None):
        self._tooltip = (tooltip or '')[:_TIP_MAX]
        self._menu_provider = menu_provider
        self._on_default = on_default
        self._icon_path = icon_path
        self._class_name = f'JmViewServerTray_{os.getpid()}_{next(_class_counter)}'
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._error: str | None = None
        self._lock = threading.Lock()
        self._hwnd = None
        self._hicon = None
        self._owns_icon = False
        self._icon_added = False
        self._v4 = False
        self._taskbar_created_msg = 0
        self._wndproc = None  # keep the WNDPROC object alive
        self._last_default = 0.0
        self._stopped = False

    # --- public API --------------------------------------------------------
    def start(self) -> None:
        if os.name != 'nt':
            raise RuntimeError('system tray is only supported on Windows')
        if self._thread is not None:
            raise RuntimeError('tray already started')
        self._thread = threading.Thread(target=self._run, name='jm-tray', daemon=True)
        self._thread.start()
        if not self._ready.wait(_START_TIMEOUT) or self._error:
            error = self._error or 'timed out waiting for tray icon'
            self.stop()
            raise RuntimeError(f'failed to create tray icon: {error}')

    def notify(self, title: str, message: str) -> None:
        with self._lock:
            if not self._icon_added or self._hwnd is None:
                return
            nid = self._nid(_NIF_INFO)
            nid.szInfoTitle = (title or '')[:_INFO_TITLE_MAX]
            nid.szInfo = (message or ' ')[:_INFO_MAX]
            nid.dwInfoFlags = _NIIF_INFO
            _shell32.Shell_NotifyIconW(_NIM_MODIFY, ctypes.byref(nid))

    def set_tooltip(self, text: str) -> None:
        with self._lock:
            self._tooltip = (text or '')[:_TIP_MAX]
            if not self._icon_added or self._hwnd is None:
                return
            nid = self._nid(_NIF_TIP | _NIF_SHOWTIP)
            nid.szTip = self._tooltip
            _shell32.Shell_NotifyIconW(_NIM_MODIFY, ctypes.byref(nid))

    def stop(self) -> None:
        thread = self._thread
        if thread is None or self._stopped:
            return
        self._stopped = True
        hwnd = self._hwnd
        if hwnd is not None:
            _user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        if thread is not threading.current_thread():
            thread.join(3.0)

    # --- tray thread -------------------------------------------------------
    def _nid(self, flags: int) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = _ICON_ID
        nid.uFlags = flags
        return nid

    def _load_icon(self) -> None:
        hicon = None
        owns = False
        if self._icon_path:
            cx = _user32.GetSystemMetrics(_SM_CXSMICON)
            cy = _user32.GetSystemMetrics(_SM_CYSMICON)
            flags = _LR_LOADFROMFILE | (0 if cx and cy else _LR_DEFAULTSIZE)
            hicon = _user32.LoadImageW(None, self._icon_path, _IMAGE_ICON, cx, cy, flags)
            owns = bool(hicon)
            if not hicon:
                logger.warning('failed to load tray icon from %s', self._icon_path)
        if not hicon and getattr(sys, 'frozen', False):
            small = HICON()
            if _shell32.ExtractIconExW(sys.executable, 0, None, ctypes.byref(small), 1) and small.value:
                hicon = small.value
                owns = True
        if not hicon:
            hicon = _user32.LoadIconW(None, ctypes.c_void_p(_IDI_APPLICATION))
            owns = False
        self._hicon = hicon
        self._owns_icon = owns

    def _add_icon(self) -> bool:
        with self._lock:
            nid = self._nid(_NIF_MESSAGE | _NIF_ICON | _NIF_TIP | _NIF_SHOWTIP)
            nid.uCallbackMessage = _WM_TRAYICON
            nid.hIcon = self._hicon
            nid.szTip = self._tooltip
            if not _shell32.Shell_NotifyIconW(_NIM_ADD, ctypes.byref(nid)):
                return False
            nid.uVersion = _NOTIFYICON_VERSION_4
            self._v4 = bool(_shell32.Shell_NotifyIconW(_NIM_SETVERSION, ctypes.byref(nid)))
            self._icon_added = True
            return True

    def _delete_icon(self) -> None:
        with self._lock:
            if self._icon_added:
                nid = self._nid(0)
                _shell32.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(nid))
                self._icon_added = False

    def _run(self) -> None:
        hinst = _kernel32.GetModuleHandleW(None)
        atom = 0
        try:
            self._wndproc = WNDPROC(self._window_proc)
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc
            wc.hInstance = hinst
            wc.lpszClassName = self._class_name
            atom = _user32.RegisterClassExW(ctypes.byref(wc))
            if not atom:
                raise ctypes.WinError(ctypes.get_last_error())
            self._taskbar_created_msg = _user32.RegisterWindowMessageW('TaskbarCreated')
            # A normal (never shown) top-level window: message-only windows
            # do not receive the TaskbarCreated broadcast.
            hwnd = _user32.CreateWindowExW(0, self._class_name, self._class_name, _WS_OVERLAPPED,
                                           0, 0, 0, 0, None, None, hinst, None)
            if not hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            self._hwnd = hwnd
            if self._taskbar_created_msg:
                _user32.ChangeWindowMessageFilterEx(hwnd, self._taskbar_created_msg, _MSGFLT_ALLOW, None)
            self._load_icon()
            deadline = time.monotonic() + _ADD_RETRY_SECONDS
            while not self._add_icon():
                if self._stopped or time.monotonic() >= deadline:
                    raise RuntimeError('Shell_NotifyIconW(NIM_ADD) failed')
                time.sleep(0.25)
        except Exception as exc:
            self._error = str(exc) or exc.__class__.__name__
            logger.warning('tray init failed: %s', self._error)
            if self._hwnd is not None:
                _user32.DestroyWindow(self._hwnd)
                self._hwnd = None
            self._cleanup(atom, hinst)
            self._ready.set()
            return
        self._ready.set()
        if self._stopped:  # stop() raced with initialisation
            _user32.PostMessageW(self._hwnd, _WM_CLOSE, 0, 0)
        msg = wintypes.MSG()
        try:
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self._delete_icon()
            if self._hwnd is not None:
                _user32.DestroyWindow(self._hwnd)
                self._hwnd = None
            self._cleanup(atom, hinst)

    def _cleanup(self, atom, hinst) -> None:
        if self._hicon and self._owns_icon:
            _user32.DestroyIcon(self._hicon)
        self._hicon = None
        if atom:
            _user32.UnregisterClassW(self._class_name, hinst)

    def _window_proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == _WM_TRAYICON:
                self._on_tray_event(hwnd, wparam, lparam)
                return 0
            if msg == _WM_CLOSE:
                self._delete_icon()
                self._hwnd = None
                _user32.DestroyWindow(hwnd)
                return 0
            if msg == _WM_DESTROY:
                _user32.PostQuitMessage(0)
                return 0
            if self._taskbar_created_msg and msg == self._taskbar_created_msg:
                with self._lock:
                    self._icon_added = False
                if not self._add_icon():
                    logger.warning('failed to re-add tray icon after Explorer restart')
                return 0
        except Exception:
            logger.exception('tray window procedure failed')
        return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _on_tray_event(self, hwnd, wparam, lparam) -> None:
        event = lparam & 0xFFFF if self._v4 else lparam
        if event in (_WM_LBUTTONDBLCLK, _NIN_KEYSELECT):
            # Enter on a focused icon can deliver NIN_KEYSELECT twice; debounce.
            now = time.monotonic()
            if now - self._last_default >= _DEFAULT_DEBOUNCE:
                self._last_default = now
                _safe_call(self._on_default, 'default')
        elif (self._v4 and event == _WM_CONTEXTMENU) or (not self._v4 and event == _WM_RBUTTONUP):
            x = y = None
            if self._v4 and event == _WM_CONTEXTMENU:
                x = ctypes.c_short(wparam & 0xFFFF).value
                y = ctypes.c_short((wparam >> 16) & 0xFFFF).value
            self._show_menu(hwnd, x, y)

    def _show_menu(self, hwnd, x, y) -> None:
        try:
            items = list(self._menu_provider())
        except Exception:
            logger.exception('tray menu provider failed')
            return
        if not items:
            return
        hmenu, id_map = _build_menu(items)
        try:
            if x is None or y is None:
                pt = wintypes.POINT()
                _user32.GetCursorPos(ctypes.byref(pt))
                x, y = pt.x, pt.y
            _user32.SetForegroundWindow(hwnd)
            cmd = _user32.TrackPopupMenu(hmenu, _TPM_RETURNCMD | _TPM_RIGHTBUTTON | _TPM_NONOTIFY,
                                         x, y, 0, hwnd, None)
            _user32.PostMessageW(hwnd, _WM_NULL, 0, 0)
        finally:
            _user32.DestroyMenu(hmenu)
        if cmd:
            _safe_call(id_map.get(cmd), 'menu')
