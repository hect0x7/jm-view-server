"""Smoke test for packaged jm-view-server binaries and optional Windows installer."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, 'reconfigure'):
        try:
            _stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

REPO_ROOT = Path(__file__).resolve().parents[1]
INIT_FILE = REPO_ROOT / 'src' / 'jm_view_server' / '__init__.py'

# Valid 1x1 PNG so smoke_test.py needs zero third-party packages.
TINY_PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
)


def read_expected_version() -> str:
    text = INIT_FILE.read_text(encoding='utf-8')
    match = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", text)
    if not match:
        raise RuntimeError(f'Could not find __version__ in {INIT_FILE}')
    return match.group(1)


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def clean_env(data_home: Path) -> dict[str, str]:
    env = dict(os.environ)
    for var in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'CONDA_PREFIX', 'PYTHONSTARTUP'):
        env.pop(var, None)
    env['JMV_NO_UPDATE_CHECK'] = '1'
    env['JMV_DATA_HOME'] = str(data_home)
    return env


def http_get(url: str, timeout: float = 5.0) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, headers={'Accept': '*/*'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        headers = {k.lower(): v for k, v in resp.headers.items()}
        return resp.status, headers, resp.read()


def wait_for_info(base_url: str, expected_version: str, proc: subprocess.Popen, timeout: float = 25.0) -> dict:
    deadline = time.monotonic() + timeout
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ''
            raise RuntimeError(f'jms exited early with code {proc.returncode}:\n{out}')
        try:
            status, _, body = http_get(f'{base_url}/api/info', timeout=2.0)
            if status == 200:
                payload = json.loads(body.decode('utf-8'))
                if payload.get('version') != expected_version:
                    raise AssertionError(
                        f'/api/info version mismatch: got {payload.get("version")!r}, expected {expected_version!r}'
                    )
                return payload
        except (urllib.error.URLError, OSError, ValueError) as exc:
            last_err = exc
        time.sleep(0.3)
    raise RuntimeError(f'Timed out waiting for {base_url}/api/info: {last_err}')


def smoke_test_dist(dist_dir: Path, expected_version: str) -> None:
    is_win = sys.platform == 'win32'
    jms_exe = dist_dir / ('jms.exe' if is_win else 'jms')
    if not jms_exe.is_file():
        raise FileNotFoundError(f'CLI executable not found: {jms_exe}')
    if is_win:
        gui_exe = dist_dir / 'jm-view-server.exe'
        if not gui_exe.is_file():
            raise FileNotFoundError(f'GUI executable not found: {gui_exe}')

    with tempfile.TemporaryDirectory(prefix='jmv-smoke-', ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        comic_dir = tmp_path / 'library' / 'sample-comic'
        comic_dir.mkdir(parents=True)
        (comic_dir / '001.png').write_bytes(TINY_PNG)
        data_home = tmp_path / 'data-home'
        env = clean_env(data_home)

        # 1. Version check
        ver_proc = subprocess.run(
            [str(jms_exe), '--version'],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=20,
        )
        ver_out = (ver_proc.stdout + ver_proc.stderr).strip()
        if ver_proc.returncode != 0 or expected_version not in ver_out:
            raise AssertionError(
                f'--version failed (rc={ver_proc.returncode}): stdout={ver_proc.stdout!r}, stderr={ver_proc.stderr!r}'
            )
        print(f'[smoke] --version OK: {ver_out}')

        # 2. Windows internal thumbnail dispatch sanity (must exit cleanly without launching server)
        if is_win:
            thumb_proc = subprocess.run(
                [str(jms_exe), '--jmv-internal', 'thumb'],
                input=json.dumps([str(comic_dir / '001.png'), 128, 128]).encode('utf-8'),
                env=env,
                capture_output=True,
                timeout=15,
            )
            if thumb_proc.returncode != 1:
                raise AssertionError(
                    f'Expected exit code 1 for non-video thumb, got {thumb_proc.returncode}: '
                    f'stdout={thumb_proc.stdout[:200]!r}, stderr={thumb_proc.stderr[:400]!r}'
                )
            print('[smoke] --jmv-internal thumb dispatch OK')

        # 3. Start server and verify core HTTP routes & bundled assets
        port = find_free_port()
        base_url = f'http://127.0.0.1:{port}'
        proc = subprocess.Popen(
            [str(jms_exe), str(tmp_path / 'library'), '-H', '127.0.0.1', '-p', str(port), '--no-update-check'],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
        )
        try:
            info = wait_for_info(base_url, expected_version, proc)
            print(f'[smoke] /api/info OK: {info}')

            status, _, index_body = http_get(f'{base_url}/')
            assert status == 200 and b'sample-comic' in index_body and b'app-shell.js' in index_body, (
                'Index HTML check failed'
            )
            print('[smoke] / OK')

            status, _, css_body = http_get(f'{base_url}/static/css/app.css')
            assert status == 200 and len(css_body) > 1000, 'Static CSS check failed'
            print('[smoke] /static/css/app.css OK')

            status, headers, qr_body = http_get(f'{base_url}/api/lan_qr.svg')
            assert status == 200, f'/api/lan_qr.svg returned {status}'
            assert 'image/svg+xml' in headers.get('content-type', ''), f'Unexpected QR content-type: {headers}'
            assert b'<svg' in qr_body and b'</svg>' in qr_body, 'Invalid SVG payload'
            print('[smoke] /api/lan_qr.svg OK')

            status, _, upd_body = http_get(f'{base_url}/api/update/check')
            assert status == 200 and 'current' in json.loads(upd_body.decode('utf-8'))
            print('[smoke] /api/update/check OK')

            status, _, desk_body = http_get(f'{base_url}/api/desktop/status')
            assert status == 200 and 'desktop' in json.loads(desk_body.decode('utf-8'))
            print('[smoke] /api/desktop/status OK')
        except Exception:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            if proc.stdout is not None:
                captured = proc.stdout.read()
                if captured:
                    print(f'[smoke] Server output on failure:\n{captured}', file=sys.stderr)
            raise
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def smoke_test_windows_installer(setup_exe: Path, expected_version: str) -> None:
    if sys.platform != 'win32':
        return
    if not setup_exe.is_file():
        raise FileNotFoundError(f'Installer not found: {setup_exe}')

    tmp_root = Path(tempfile.mkdtemp(prefix='jmv-setup-smoke-'))
    install_dir = tmp_root / 'installed'
    data_home = tmp_root / 'data-home'
    install_log = tmp_root / 'install.log'
    uninstall_log = tmp_root / 'uninstall.log'

    def _dump_log(log_path: Path, label: str) -> None:
        if log_path.is_file():
            tail = log_path.read_text(encoding='utf-8', errors='replace').splitlines()[-40:]
            print(f'[smoke] {label} tail ({log_path.name}):\n' + '\n'.join(tail), file=sys.stderr)

    try:
        # Install silently with /TASKS= so we do not touch Desktop/Explorer/PATH during smoke tests.
        install_cmd = [
            str(setup_exe),
            '/VERYSILENT',
            '/SUPPRESSMSGBOXES',
            '/NORESTART',
            f'/DIR={install_dir}',
            '/TASKS=',
            f'/LOG={install_log}',
        ]
        print(f'[smoke] Installing silently to {install_dir}')
        inst_res = subprocess.run(install_cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace', timeout=180)
        if inst_res.returncode != 0:
            _dump_log(install_log, 'Inno install')
            raise RuntimeError(
                f'Silent install failed (rc={inst_res.returncode}): stdout={inst_res.stdout!r}, stderr={inst_res.stderr!r}'
            )

        jms_exe = install_dir / 'jms.exe'
        gui_exe = install_dir / 'jm-view-server.exe'
        unins_exe = install_dir / 'unins000.exe'
        if not (jms_exe.is_file() and gui_exe.is_file() and unins_exe.is_file()):
            _dump_log(install_log, 'Inno install')
            raise AssertionError(
                f'Installed files missing in {install_dir}: {list(install_dir.iterdir()) if install_dir.exists() else "DIR MISSING"}'
            )

        ver_proc = subprocess.run(
            [str(jms_exe), '--version'],
            env=clean_env(data_home),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=20,
        )
        ver_out = (ver_proc.stdout + ver_proc.stderr).strip()
        if ver_proc.returncode != 0 or expected_version not in ver_out:
            raise AssertionError(
                f'Installed jms.exe --version failed (rc={ver_proc.returncode}): {ver_out!r}'
            )
        print(f'[smoke] Installed jms.exe --version OK: {ver_out}')

        uninstall_cmd = [
            str(unins_exe),
            '/VERYSILENT',
            '/SUPPRESSMSGBOXES',
            '/NORESTART',
            f'/LOG={uninstall_log}',
        ]
        print('[smoke] Running silent uninstall')
        unins_res = subprocess.run(uninstall_cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace', timeout=120)
        if unins_res.returncode != 0:
            _dump_log(uninstall_log, 'Inno uninstall')
            raise RuntimeError(
                f'Silent uninstall failed (rc={unins_res.returncode}): stdout={unins_res.stdout!r}, stderr={unins_res.stderr!r}'
            )

        # Inno Setup spawns a temporary copy of the uninstaller to finish deleting the directory.
        deadline = time.monotonic() + 20.0
        while install_dir.exists() and time.monotonic() < deadline:
            time.sleep(0.4)
        if install_dir.exists():
            _dump_log(uninstall_log, 'Inno uninstall')
            raise AssertionError(f'Install directory was not removed by uninstaller: {install_dir}')
        print('[smoke] Silent install + uninstall OK')
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Smoke test packaged jm-view-server binaries.')
    parser.add_argument('dist_dir', nargs='?', default=str(REPO_ROOT / 'dist' / 'jm-view-server'))
    parser.add_argument('--expected-version', help='Expected version string (default: read from __init__.py)')
    parser.add_argument('--setup', '--installer', dest='setup', help='Path to Windows setup.exe to run silent install/uninstall smoke test')
    parser.add_argument('--setup-auto', action='store_true', help='Auto-locate setup.exe in dist/release on Windows')
    args = parser.parse_args(argv)

    expected_version = args.expected_version or read_expected_version()
    smoke_test_dist(Path(args.dist_dir).resolve(), expected_version)

    setup_path: Path | None = None
    if args.setup:
        setup_path = Path(args.setup).resolve()
    elif args.setup_auto and sys.platform == 'win32':
        candidate = REPO_ROOT / 'dist' / 'release' / f'jm-view-server-{expected_version}-windows-x64-setup.exe'
        if candidate.is_file():
            setup_path = candidate

    if setup_path is not None:
        smoke_test_windows_installer(setup_path, expected_version)

    print('[smoke] ALL CHECKS PASSED')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
