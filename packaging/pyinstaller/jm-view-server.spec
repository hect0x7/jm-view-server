# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for jm-view-server standalone distributions.

- Windows: produces dual executables sharing one ``_internal/`` directory:
  - ``jms.exe`` (console=True) for CLI usage
  - ``jm-view-server.exe`` (console=False) for desktop/tray usage
- macOS / Linux: produces ``jms`` (console=True).
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_submodules,
)

REPO_ROOT = Path(SPECPATH).resolve().parents[1]
PACKAGING_DIR = REPO_ROOT / 'packaging'
BUILD_DIR = REPO_ROOT / 'build'
SRC_DIR = REPO_ROOT / 'src'

IS_WINDOWS = sys.platform == 'win32'

curl_datas, curl_binaries, curl_hiddenimports = collect_all('curl_cffi')

datas = [
    *collect_data_files('jm_view_server'),
    *collect_data_files('certifi'),
    *curl_datas,
]

binaries = [
    *curl_binaries,
]

hiddenimports = sorted(set([
    *collect_submodules('jm_view_server'),
    *collect_submodules('jmcomic'),
    *collect_submodules('send2trash'),
    *curl_hiddenimports,
    '_cffi_backend',
    'yaml',
    'requests',
    'curl_cffi.requests',
    'PIL',
    'psutil',
    'cryptography',
    *(('pylnk3',) if IS_WINDOWS else ()),
]))

excludes = [
    'tkinter',
    '_tkinter',
    'pytest',
    '_pytest',
    'playwright',
    'IPython',
    'matplotlib',
    'numpy',
    'scipy',
    'pandas',
    # Exclude pywin32 so send2trash uses its lightweight pure-ctypes win.legacy backend.
    'pywin32',
    'win32com',
    'pythoncom',
    'pywintypes',
    'win32api',
    'win32con',
    'win32gui',
    'win32shell',
]

icon_candidate = BUILD_DIR / 'jms.ico'
version_candidate = BUILD_DIR / 'version_info.txt'
win_icon = str(icon_candidate) if (IS_WINDOWS and icon_candidate.is_file()) else None
win_version = str(version_candidate) if (IS_WINDOWS and version_candidate.is_file()) else None

a_cli = Analysis(
    [str(PACKAGING_DIR / 'entry_jms.py')],
    pathex=[str(SRC_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz_cli = PYZ(a_cli.pure)

exe_cli = EXE(
    pyz_cli,
    a_cli.scripts,
    [],
    exclude_binaries=True,
    name='jms',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=win_icon,
    version=win_version,
)

if IS_WINDOWS:
    a_gui = Analysis(
        [str(PACKAGING_DIR / 'entry_gui.py')],
        pathex=[str(SRC_DIR)],
        binaries=binaries,
        datas=datas,
        hiddenimports=hiddenimports,
        hookspath=[],
        hooksconfig={},
        runtime_hooks=[],
        excludes=excludes,
        noarchive=False,
        optimize=0,
    )
    pyz_gui = PYZ(a_gui.pure)

    exe_gui = EXE(
        pyz_gui,
        a_gui.scripts,
        [],
        exclude_binaries=True,
        name='jm-view-server',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=win_icon,
        version=win_version,
    )

    coll = COLLECT(
        exe_cli,
        a_cli.binaries,
        a_cli.datas,
        exe_gui,
        a_gui.binaries,
        a_gui.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name='jm-view-server',
    )
else:
    coll = COLLECT(
        exe_cli,
        a_cli.binaries,
        a_cli.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name='jm-view-server',
    )
