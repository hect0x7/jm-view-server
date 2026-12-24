import importlib
import os
import uuid

import pytest

from jm_view_server.desktop import tray_win, winshell
from jm_view_server.desktop.tray_win import MenuItem

windows_only = pytest.mark.skipif(os.name != 'nt', reason='Windows-only')


def test_modules_import_on_all_platforms():
    importlib.reload(winshell)
    importlib.reload(tray_win)
    assert winshell.autostart_supported() == (os.name == 'nt')
    assert winshell.AUTOSTART_VALUE == 'jm-view-server'


def test_menu_item_defaults():
    item = MenuItem('Open')
    assert item.label == 'Open'
    assert item.callback is None
    assert item.checked is False
    assert item.enabled is True
    assert item.default is False
    assert MenuItem(None).label is None


@pytest.mark.skipif(os.name == 'nt', reason='non-Windows fallbacks')
def test_non_windows_fallbacks():
    assert winshell.pick_folder() is None
    assert winshell.copy_to_clipboard('x') is False
    assert winshell.get_autostart() is False
    with pytest.raises(RuntimeError):
        tray_win.Tray(tooltip='t', menu_provider=list, on_default=lambda: None).start()


@windows_only
def test_autostart_round_trip(monkeypatch):
    name = f'jm-view-server-test-{uuid.uuid4().hex[:8]}'
    monkeypatch.setattr(winshell, 'AUTOSTART_VALUE', name)
    try:
        assert winshell.get_autostart() is False
        winshell.set_autostart(True, '"C:\\Program Files\\jm\\jm.exe" --desktop')
        assert winshell.get_autostart() is True
        winshell.set_autostart(False, '')
        assert winshell.get_autostart() is False
        winshell.set_autostart(False, '')  # deleting a missing value is a no-op
    finally:
        winshell.set_autostart(False, '')


def _read_clipboard_text():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    assert user32.OpenClipboard(None)
    try:
        handle = user32.GetClipboardData(13)
        assert handle
        ptr = kernel32.GlobalLock(handle)
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


@windows_only
def test_copy_to_clipboard_round_trip():
    text = f'jm-view-server 剪贴板 {uuid.uuid4().hex}'
    assert winshell.copy_to_clipboard(text) is True
    assert _read_clipboard_text() == text


@windows_only
def test_build_menu():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL('user32')
    user32.GetMenuItemCount.argtypes = [wintypes.HMENU]
    user32.GetMenuItemCount.restype = ctypes.c_int
    user32.GetMenuState.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    user32.GetMenuState.restype = wintypes.UINT
    user32.GetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    user32.GetMenuDefaultItem.restype = wintypes.UINT
    user32.DestroyMenu.argtypes = [wintypes.HMENU]

    def cb_open():
        pass

    def cb_quit():
        pass

    items = [
        MenuItem('打开', cb_open, default=True),
        MenuItem('自启', None, checked=True),
        MenuItem('禁用', None, enabled=False),
        MenuItem(None),
        MenuItem('退出', cb_quit),
    ]
    hmenu, id_map = tray_win._build_menu(items)
    try:
        assert user32.GetMenuItemCount(hmenu) == 5
        assert id_map == {1: cb_open, 2: None, 3: None, 4: cb_quit}
        assert user32.GetMenuDefaultItem(hmenu, 0, 0) == 1
        MF_BYCOMMAND, MF_CHECKED, MF_GRAYED = 0, 0x8, 0x1
        assert user32.GetMenuState(hmenu, 2, MF_BYCOMMAND) & MF_CHECKED
        assert user32.GetMenuState(hmenu, 3, MF_BYCOMMAND) & MF_GRAYED
        assert not user32.GetMenuState(hmenu, 4, MF_BYCOMMAND) & (MF_CHECKED | MF_GRAYED)
    finally:
        user32.DestroyMenu(hmenu)


@windows_only
def test_tray_lifecycle():
    tray = tray_win.Tray(tooltip='jm-view-server test ' + 'x' * 200,
                         menu_provider=lambda: [MenuItem('退出')],
                         on_default=lambda: None)
    tray.start()
    thread = tray._thread
    assert thread is not None and thread.is_alive()
    assert tray._icon_added
    assert len(tray._tooltip) == 127
    tray.notify('jm-view-server', 'pytest balloon')
    tray.set_tooltip('updated tooltip')
    tray.stop()
    assert not thread.is_alive()
    assert not tray._icon_added
    tray.stop()  # idempotent


@windows_only
def test_tray_stop_from_tray_thread_does_not_join_itself(monkeypatch):
    tray = tray_win.Tray(tooltip='t', menu_provider=list, on_default=lambda: None)
    tray.start()
    thread = tray._thread
    # Simulate a menu callback running on the tray thread that calls stop():
    # it must post WM_CLOSE and return instead of joining its own thread.
    monkeypatch.setattr(tray_win.threading, 'current_thread', lambda: thread)
    tray.stop()
    monkeypatch.undo()
    thread.join(3)
    assert not thread.is_alive()
    assert not tray._icon_added


@windows_only
def test_callback_exception_is_logged_not_raised(caplog):
    def boom():
        raise ValueError('boom')

    tray_win._safe_call(boom, 'menu')
    assert 'tray menu callback failed' in caplog.text
