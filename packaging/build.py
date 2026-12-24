"""Cross-platform build script for jm-view-server standalone packages."""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

REPO_ROOT = Path(__file__).resolve().parents[1]
INIT_FILE = REPO_ROOT / 'src' / 'jm_view_server' / '__init__.py'
ICON_PNG = REPO_ROOT / 'src' / 'jm_view_server' / 'static' / 'icons' / 'icon-512.png'
SPEC_FILE = REPO_ROOT / 'packaging' / 'pyinstaller' / 'jm-view-server.spec'
ISS_FILE = REPO_ROOT / 'packaging' / 'windows' / 'jm-view-server.iss'
BUILD_DIR = REPO_ROOT / 'build'
DIST_APP_DIR = REPO_ROOT / 'dist' / 'jm-view-server'


def read_version() -> str:
    text = INIT_FILE.read_text(encoding='utf-8')
    match = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", text)
    if not match:
        raise RuntimeError(f'Could not find __version__ in {INIT_FILE}')
    return match.group(1)


def parse_version_tuple(version: str) -> tuple[int, int, int, int]:
    match = re.match(r'^(\d+)\.(\d+)\.(\d+)', version.strip())
    if not match:
        return (0, 0, 0, 0)
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)), 0)


def generate_windows_ico(dst: Path) -> Path:
    from PIL import Image

    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(ICON_PNG) as img:
        rgba = img.convert('RGBA')
        rgba.save(
            dst,
            format='ICO',
            sizes=[
                (16, 16),
                (24, 24),
                (32, 32),
                (48, 48),
                (64, 64),
                (128, 128),
                (256, 256),
            ],
        )
    return dst


def generate_windows_version_info(version: str, dst: Path) -> Path:
    ver_tuple = parse_version_tuple(version)
    dst.parent.mkdir(parents=True, exist_ok=True)
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={ver_tuple},
    prodvers={ver_tuple},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '040904B0',
          [
            StringStruct('CompanyName', 'hect0x7'),
            StringStruct('FileDescription', 'jm-view-server'),
            StringStruct('FileVersion', '{version}'),
            StringStruct('InternalName', 'jm-view-server'),
            StringStruct('OriginalFilename', 'jm-view-server.exe'),
            StringStruct('ProductName', 'jm-view-server'),
            StringStruct('ProductVersion', '{version}'),
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    dst.write_text(content, encoding='utf-8')
    return dst


def run_pyinstaller() -> None:
    cmd = [
        sys.executable,
        '-m',
        'PyInstaller',
        '--noconfirm',
        '--clean',
        str(SPEC_FILE),
    ]
    print(f'[build] Running: {" ".join(cmd)}')
    subprocess.run(cmd, cwd=str(REPO_ROOT), check=True)


def write_readme_txt(dist_dir: Path, version: str) -> None:
    if sys.platform == 'win32':
        text = f"""jm-view-server v{version} (Windows)

快速开始：
1. 双击 jm-view-server.exe 启动，程序会在右下角系统托盘运行并自动打开浏览器。
2. 首次启动时会提示选择漫画文件夹；之后可随时在托盘菜单或「设置 -> 关于与更新」更换目录。
3. 手机连上同一 Wi-Fi 后，点击网页右上角地址即可扫码直达。
4. 命令行用户可直接运行 jms.exe -h 查看参数（例如：jms.exe D:\\comics -p 8080）。

常见问题：
- Windows SmartScreen 提示「已保护你的电脑」：本项目未购买商业代码签名，点「更多信息 -> 仍要运行」即可。
- Windows 防火墙弹窗：勾选「专用网络」并允许访问，手机才能在局域网内打开。
- 数据与日志位置：%USERPROFILE%\\.jm_view_server\\（含收藏、同步、配置与 logs 日志）。
"""
    else:
        text = f"""jm-view-server v{version}

快速开始：
1. 在终端进入本目录并运行 ./jms（不带参数直接启动桌面模式并打开浏览器）。
2. 或传入目录与参数，例如：./jms ~/comics -p 8080
3. 手机连上同一 Wi-Fi 后，点击网页右上角地址即可扫码直达。
4. 数据与日志位置：~/.jm_view_server/
"""
    (dist_dir / '使用说明.txt').write_text(text, encoding='utf-8')


def package_zip(src_dir: Path, dst_zip: Path) -> Path:
    dst_zip.parent.mkdir(parents=True, exist_ok=True)
    if dst_zip.exists():
        dst_zip.unlink()
    root_name = 'jm-view-server'
    with zipfile.ZipFile(dst_zip, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(src_dir.rglob('*')):
            if path.is_dir():
                continue
            arcname = f'{root_name}/{path.relative_to(src_dir).as_posix()}'
            zf.write(path, arcname)
    print(f'[build] Created {dst_zip.name} ({dst_zip.stat().st_size / (1024 * 1024):.1f} MB)')
    return dst_zip


def package_tar_gz(src_dir: Path, dst_tar: Path) -> Path:
    dst_tar.parent.mkdir(parents=True, exist_ok=True)
    if dst_tar.exists():
        dst_tar.unlink()
    with tarfile.open(dst_tar, 'w:gz') as tf:
        tf.add(src_dir, arcname='jm-view-server')
    print(f'[build] Created {dst_tar.name} ({dst_tar.stat().st_size / (1024 * 1024):.1f} MB)')
    return dst_tar


def find_iscc(explicit: str | None = None) -> Path | None:
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    which_iscc = shutil.which('ISCC') or shutil.which('iscc')
    if which_iscc:
        candidates.append(Path(which_iscc))
    candidates.extend([
        Path(r'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'),
        Path(r'C:\Program Files\Inno Setup 6\ISCC.exe'),
        Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Inno Setup 6' / 'ISCC.exe',
    ])
    for cand in candidates:
        if cand and cand.is_file():
            return cand
    return None


def build_windows_installer(
    version: str,
    dist_dir: Path,
    release_dir: Path,
    ico_path: Path,
    iscc_override: str | None = None,
) -> Path:
    iscc = find_iscc(iscc_override)
    if iscc is None:
        raise FileNotFoundError(
            'Inno Setup 6 (ISCC.exe) not found. Install JRSoftware.InnoSetup or pass --iscc / --skip-installer.'
        )
    release_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(iscc),
        f'/DAppVersion={version}',
        f'/DSourceDir={dist_dir}',
        f'/DOutputDir={release_dir}',
        f'/DIconFile={ico_path}',
        str(ISS_FILE),
    ]
    print(f'[build] Running Inno Setup: {" ".join(cmd)}')
    subprocess.run(cmd, cwd=str(REPO_ROOT), check=True)
    installer = release_dir / f'jm-view-server-{version}-windows-x64-setup.exe'
    if not installer.is_file():
        raise FileNotFoundError(f'Expected installer not found: {installer}')
    print(f'[build] Created {installer.name} ({installer.stat().st_size / (1024 * 1024):.1f} MB)')
    return installer


def write_sha256sums(release_dir: Path) -> Path:
    sums_path = release_dir / 'SHA256SUMS.txt'
    lines = []
    for path in sorted(release_dir.iterdir()):
        if not path.is_file() or path.name == 'SHA256SUMS.txt':
            continue
        digest = hashlib.sha256()
        with path.open('rb') as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b''):
                digest.update(chunk)
        lines.append(f'{digest.hexdigest()}  {path.name}\n')
    sums_path.write_text(''.join(lines), encoding='utf-8')
    print(f'[build] Wrote {sums_path.name} ({len(lines)} entries)')
    return sums_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Build jm-view-server standalone packages.')
    parser.add_argument('--skip-pyinstaller', action='store_true', help='Reuse existing dist/jm-view-server')
    parser.add_argument('--skip-installer', action='store_true', help='Skip Windows Inno Setup build')
    parser.add_argument('--iscc', help='Explicit path to ISCC.exe')
    parser.add_argument('--output-dir', default=str(REPO_ROOT / 'dist' / 'release'), help='Output release directory')
    args = parser.parse_args(argv)

    version = read_version()
    release_dir = Path(args.output_dir).resolve()
    release_dir.mkdir(parents=True, exist_ok=True)
    print(f'[build] Building jm-view-server v{version} on {sys.platform} ({platform.machine()})')

    ico_path = BUILD_DIR / 'jms.ico'
    if sys.platform == 'win32':
        generate_windows_ico(ico_path)
        generate_windows_version_info(version, BUILD_DIR / 'version_info.txt')

    if not args.skip_pyinstaller:
        run_pyinstaller()

    if not DIST_APP_DIR.is_dir():
        raise FileNotFoundError(f'PyInstaller output directory missing: {DIST_APP_DIR}')

    write_readme_txt(DIST_APP_DIR, version)

    if sys.platform == 'win32':
        package_zip(DIST_APP_DIR, release_dir / f'jm-view-server-{version}-windows-x64-portable.zip')
        if not args.skip_installer:
            build_windows_installer(version, DIST_APP_DIR, release_dir, ico_path, iscc_override=args.iscc)
    elif sys.platform == 'darwin':
        arch = 'arm64' if platform.machine().lower() in ('arm64', 'aarch64') else 'x64'
        package_tar_gz(DIST_APP_DIR, release_dir / f'jm-view-server-{version}-macos-{arch}.tar.gz')
    else:
        package_tar_gz(DIST_APP_DIR, release_dir / f'jm-view-server-{version}-linux-x64.tar.gz')

    write_sha256sums(release_dir)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
