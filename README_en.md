<div align="center">
  <img src="images/logo.png" width="128" alt="jm-view-server logo">
  <h1>jm-view-server</h1>
  <p>Local offline manga server and browser reader · Store on PC, read on phone over LAN</p>

[![Stars](https://img.shields.io/github/stars/hect0x7/jm-view-server?color=orange&label=stars&style=flat)](https://github.com/hect0x7/jm-view-server/stargazers)
[![PyPI](https://img.shields.io/pypi/v/jm-view-server?color=blue&label=version)](https://pypi.org/project/jm-view-server/)
[![PyPI - Downloads](https://img.shields.io/pypi/dm/jm-view-server?style=flat&color=hotpink)](https://pepy.tech/projects/jm-view-server)
[![License](https://img.shields.io/github/license/hect0x7/jm-view-server?color=red)](https://github.com/hect0x7/jm-view-server/blob/master/LICENSE)
[![Download](https://img.shields.io/badge/Download-No_Python_Required-10b981?style=flat&logo=github&logoColor=white)](https://github.com/hect0x7/jm-view-server/releases/latest)
[![Live Demo](https://img.shields.io/badge/Live_Demo-Try_Online-5b5bd6?style=flat&logo=googlechrome&logoColor=white)](https://hect0x7.github.io/works/jm-view-server/)

  <p>
    <a href="https://hect0x7.github.io/works/jm-view-server/">Live Demo</a> ·
    <a href="#features">Features</a> ·
    <a href="#download-and-install">Download &amp; Install</a> ·
    <a href="#advanced-and-development">Advanced &amp; Dev</a> ·
    <a href="CHANGELOG.md">Changelog</a>
    &nbsp;|&nbsp;
    <a href="README.md">简体中文</a> ·
    <strong>English</strong>
  </p>
</div>

## Demo Preview

<div align="center">

https://github.com/user-attachments/assets/afdb0fa2-106e-4927-9d51-ff3c05517ffd

</div>

<details>
<summary>Show more screenshots &amp; architecture diagram (Library / Reading Modes / Sync &amp; Tools)</summary>
<br>

| Cover Grid | Multi-Column | Double-Page Spread |
| :---: | :---: | :---: |
| ![Browse by cover](images/pc-index-grid-mode.png) | ![Multi-column directory view](images/pc-index-column-mode.png) | ![Double-page spread view](images/pc-jm-view-double-mode.webp) |

| Webtoon Scroll | Single-Page View | Thumbnail Overview &amp; Proofing |
| :---: | :---: | :---: |
| ![Continuous vertical reading](images/pc-jm-view.png) | ![Single-page fit to viewport](images/pc-jm-view-single-mode.webp) | ![Jump and reorder pages via thumbnails](images/pc-jm-view-preview-panel.png) |

| Mobile Reader | Blind Box Preview | Director's Cut |
| :---: | :---: | :---: |
| <img src="images/mobile-jm-view.jpg" width="140" alt="Reading in a mobile browser"> | ![Random blind box preview](images/pc-blindbox.webp) | ![Compile excerpts across books into a collection](images/pc-cuts.webp) |

| Cross-Device Sync | LAN Messaging | Password Login |
| :---: | :---: | :---: |
| ![Cross-device sync](images/sync-desktop.png) | ![Send text over LAN](images/pc-message.png) | ![Access password prompt](images/pc-login.png) |

**JMComic & jm-view-server Architecture**

![Architecture diagram](https://raw.githubusercontent.com/hect0x7/hect0x7/master/images/jmcomic-intro-main.png)

</details>

## Features

- 🖼️ **Image Formats**: Native browsing for local image folders including `JPG`, `PNG`, `WEBP`, `GIF`, and `AVIF`
- 📦 **Direct Archive Reading**: Read `.zip` and `.cbz` archives directly without pre-extraction, with password verification and password memory for encrypted archives (ZipCrypto & WinZip AES)
- 📖 **Reading Modes**: Seamless webtoon scrolling, single-page pagination, viewport-fit double-page pagination (LTR / RTL), and automatic white-margin cropping
- 🧩 **Spread Proofing & Page Order**: Thumbnail overview with drag-and-drop reordering, full-book reversal, on-demand smart spread proofing, and virtual blank page insertion without modifying original files
- ⚡ **Preloading & Input Devices**: Configurable image preloading strategy, desktop keyboard shortcuts (`G` / `M` / `B` / `?`), Bluetooth page turner support, and gamepad button mapping
- 📡 **OPDS 1.2 Feed**: Read-only `OPDS 1.2` catalog (`http://<LAN-IP>/opds`) for connecting third-party comic readers on your local network
- 🗂️ **Multi-View Library & Metadata**: List, grid, and column views with folder position memory; parses `meta_jm.yml`, `meta_jm.json`, `ComicInfo.xml`, and `metadata.opf` with author/tag filtering and batch metadata backfill
- 📱 **LAN Cross-Device Reading**: Scan a QR code over the same Wi-Fi to continue reading on mobile, with cross-device progress and bookmarked folder sync
- 🎲 **Blind Box & Collections**: Built-in Blind Box random discovery, Random Browse for favorited images, and Director's Cut to curate cross-book anthologies and export them as `CBZ`
- 🛠️ **LAN Utilities & Access Control**: Mobile file upload, LAN text messaging, safe recycle bin deletion, passwordless by default with optional password login, IP allowlist, and HTTPS
- 🌐 **Bilingual UI**: Simplified Chinese by default, with one-click switching to English in Settings
- 🖥️ **Lightweight Desktop App**: Windows standalone build runs without a console window in the system tray, with folder context-menu launch, autostart, and verified in-app updates

See [CHANGELOG.md](CHANGELOG.md) for full release notes.

## Download and Install

### Option 1: Standalone Packages (No Python Required, Recommended)

Download the package for your platform from [**GitHub Releases**](https://github.com/hect0x7/jm-view-server/releases/latest) (verified with `SHA256SUMS.txt`):

| Platform | Package | Notes |
| :--- | :--- | :--- |
| **Windows Installer (Recommended)** | `jm-view-server-*-windows-x64-setup.exe` | Per-user install without admin rights; adds folder context menu and system tray |
| **Windows Portable** | `jm-view-server-*-windows-x64-portable.zip` | Extract anywhere and double-click `jm-view-server.exe` |
| **macOS (Apple Silicon)** | `jm-view-server-*-macos-arm64.tar.gz` | Extract and run `./jms` in Terminal |
| **Linux (x64)** | `jm-view-server-*-linux-x64.tar.gz` | Extract and run `./jms` in Terminal |

Double-click to start after installation (or run `./jms` on macOS / Linux). The server listens on port `80` by default and automatically falls back to `8080+` if port `80` is occupied or lacks permission. Open `http://127.0.0.1` on your PC, or open `http://<LAN-IP>` / scan the QR code on your phone over the same Wi-Fi (when port fallback occurs, follow the actual address shown in the system tray or terminal, e.g. `http://<LAN-IP>:8080`).

<details>
<summary>First-Launch Notes (System Tray / Mobile QR / SmartScreen &amp; Firewall / Built-in Updater)</summary>
<br>

- **Tray Mode without Console Window (Windows)**: Launching `jm-view-server.exe` opens your browser automatically and stays in the system tray. Change the library folder, toggle autostart, or inspect logs from the tray menu or web `Settings → About & Updates`.
- **Phone QR Access**: Connect your PC and phone to the same Wi-Fi, then click the LAN address badge in the top bar to display a QR code for instant access.
- **SmartScreen & Firewall**: Standalone builds are not commercially code-signed yet. If Windows SmartScreen appears on first run, choose `More info → Run anyway`. When prompted by Windows Firewall, allow access on `Private networks` so your phone can connect over LAN.
- **Built-in Updater**: Check and apply verified updates from web `Settings → About & Updates`, the tray menu, or `jms update` in the terminal.

</details>

### Option 2: Python CLI (One-Line Start)

Open a terminal inside your manga folder and run:

```bash
# macOS / Linux
pip install -U jm-view-server && jms

# Windows (PowerShell)
pip install -U jm-view-server ; jms
```

Then open `http://127.0.0.1` on your PC, or visit `http://<LAN-IP>` on your phone over the same Wi-Fi (if port `80` is occupied or lacks permission, it automatically falls back to `8080+` — use the address printed in the terminal).

## Advanced and Development

- **OPDS 1.2 Feed**: Enable OPDS in web Settings, then add `http://<LAN-IP>/opds` in any OPDS-compatible reader for read-only library access (if the port fell back to `8080+`, use the address shown in the tray/terminal, e.g. `http://<LAN-IP>:8080/opds`).
- **Custom Directory or Password**: Run `jms ./comics` or `jms ./comics -P 'your-password'` (append `-s` for HTTPS, or `-o op.yml` to load a [jmcomic](https://github.com/hect0x7/JMComic-Crawler-Python) config).

<details>
<summary>Full CLI Options (<code>jms -h</code>)</summary>
<br>

| Option | Description | Default |
| :--- | :--- | :--- |
| `path` | Shared root directory and default target for "Back to root" | Current directory |
| `--current-path` | Initial working directory for uploads and untargeted actions | Same as `path` |
| `-P, --password` | Access password | Empty (passwordless) |
| `-H, --host` | Bind address | All IPv4 interfaces |
| `-p, --port` | Listen port (automatically falls back to `8080+` if port `80` is occupied or lacks permission; can also be overridden manually) | `80` (`8080` on Android) |
| `-s, --ssl` | Enable HTTPS with a temporary self-signed certificate | Off |
| `--ip-whitelist` | Allow only listed client IPs (comma-separated) | Unrestricted |
| `-o, --option` | Path to a `jmcomic` download configuration file | Default config |
| `-e, --env` | Pass `KEY=VALUE` environment overrides (repeatable) | None |
| `--reload` / `--no-reload` | Auto-reload backend on code changes | On for Python `jms`; off for standalone builds |
| `--debug` / `--no-debug` | Flask debug mode | Off |

</details>

<details>
<summary>Python API, jmcomic Plugin Integration &amp; Custom Flask Routes</summary>
<br>

#### 1. Native Python HTTP / HTTPS Server

```python
from getpass import getpass
from jm_view_server import JmServer

password = getpass("Set access password: ")
server = JmServer(".", password)
server.run(host="0.0.0.0")

# For HTTPS:
# server.run(host="0.0.0.0", ssl_context="adhoc")
```

#### 2. Integrating as a jmcomic Plugin

Configure in `op.yml`:

```yaml
plugins:
  after_init:
    - plugin: jm_server
      kwargs:
        password: "your-password"
```

Wait for plugins to finish in your script (required on Python 3.12+, stop with `Ctrl+C`):

```python
from jmcomic import create_option

op = create_option("op.yml")
op.wait_all_plugins_finish()
```

#### 3. Custom Routes (`server.app`)

`server.app` is a standard Flask instance. Register routes before `server.run(...)` and call `server.verify()` to reuse login checks and IP allowlisting:

```python
from flask import abort, jsonify

@server.app.route("/api/stats")
def stats():
    if not server.verify():
        abort(401)
    images = server.favorite_manager.list_images()
    return jsonify(count=len(images))
```

</details>

## License

Licensed under the [MIT License](LICENSE).
