<div align="center">
  <img src="images/logo.png" width="128" alt="jm-view-server logo">
  <h1>jm-view-server</h1>
  <p>纯本地离线漫画服务器与浏览器阅读器 · 电脑存图，手机局域网直读</p>

[![Stars](https://img.shields.io/github/stars/hect0x7/jm-view-server?color=orange&label=stars&style=flat)](https://github.com/hect0x7/jm-view-server/stargazers)
[![PyPI](https://img.shields.io/pypi/v/jm-view-server?color=blue&label=version)](https://pypi.org/project/jm-view-server/)
[![PyPI - Downloads](https://img.shields.io/pypi/dm/jm-view-server?style=flat&color=hotpink)](https://pepy.tech/projects/jm-view-server)
[![Licence](https://img.shields.io/github/license/hect0x7/jm-view-server?color=red)](https://github.com/hect0x7/jm-view-server/blob/master/LICENSE)
[![点我下载](https://img.shields.io/badge/%E7%82%B9%E6%88%91%E4%B8%8B%E8%BD%BD-%E5%85%8D%E8%A3%85_Python-10b981?style=flat&logo=github&logoColor=white)](https://github.com/hect0x7/jm-view-server/releases/latest)
[![在线体验](https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E4%BD%93%E9%AA%8C-Live_Demo-5b5bd6?style=flat&logo=googlechrome&logoColor=white)](https://hect0x7.github.io/works/jm-view-server/)

  <p>
    <a href="https://hect0x7.github.io/works/jm-view-server/">在线体验</a> ·
    <a href="#功能特性">功能特性</a> ·
    <a href="#下载与安装">下载与安装</a> ·
    <a href="#进阶与开发">进阶与开发</a> ·
    <a href="CHANGELOG.md">更新日志</a>
    &nbsp;|&nbsp;
    <strong>简体中文</strong> ·
    <a href="README_en.md">English</a>
  </p>
</div>

## 演示预览

<div align="center">

https://github.com/user-attachments/assets/afdb0fa2-106e-4927-9d51-ff3c05517ffd

</div>

<details>
<summary>展开更多界面截图与架构图（书库浏览 / 多种阅读模式 / 收藏与跨端同步）</summary>
<br>

| 封面网格 | 多层分栏 | 无缝双页 |
| :---: | :---: | :---: |
| ![按封面找书](images/pc-index-grid-mode.png) | ![并排浏览多层目录](images/pc-index-column-mode.png) | ![双页拼接](images/pc-jm-view-double-mode.webp) |

| 下拉条漫 | 单页翻页 | 缩略图总览与校对 |
| :---: | :---: | :---: |
| ![连续向下阅读](images/pc-jm-view.png) | ![单页适应窗口](images/pc-jm-view-single-mode.webp) | ![用缩略图跳页和调序](images/pc-jm-view-preview-panel.png) |

| 手机阅读 | 盲盒试读 | 导演剪辑版 |
| :---: | :---: | :---: |
| <img src="images/mobile-jm-view.jpg" width="140" alt="手机浏览器看漫画"> | ![盲盒随机试读](images/pc-blindbox.webp) | ![把不同书里的片段编成选集](images/pc-cuts.webp) |

| 跨设备同步 | 局域网消息 | 登录密码验证 |
| :---: | :---: | :---: |
| ![跨设备同步](images/sync-desktop.png) | ![局域网内互发文字](images/pc-message.png) | ![输入访问密码](images/pc-login.png) |

**JMComic & jm-view-server 架构与流程图**

![架构与流程图](https://raw.githubusercontent.com/hect0x7/hect0x7/master/images/jmcomic-intro-main.png)

</details>

## 功能特性

- 🖼️ **图片格式**：原生浏览 `JPG`、`PNG`、`WEBP`、`GIF`、`AVIF` 等本地漫画图片目录
- 📦 **压缩包直读**：直接读取 `.zip`、`.cbz` 漫画包，支持加密压缩包密码验证与记忆（兼容 ZipCrypto 与 WinZip AES），无需预先解压
- 📖 **阅读模式**：支持零缝条漫、单页翻页、视口贴合双页翻页（从左到右 / 从右到左）与自动切白边
- 🧩 **双页校对与排页**：缩略图总览支持拖拽调序、整本倒序、按需智能跨页校对与手动插入虚拟空白页（不改动原图）
- ⚡ **预加载与外设控制**：支持可调图片预加载策略，内置桌面快捷键（`G` / `M` / `B` / `?`）、蓝牙翻页器与游戏手柄按键映射
- 📡 **OPDS 1.2 订阅源**：提供只读 `OPDS 1.2` 接口（`http://<局域网IP>/opds`），兼容第三方阅读器直接接入局域网本地书库
- 🗂️ **多视图书库与元数据**：支持列表、网格、分栏浏览及目录位置记忆，自动解析 `meta_jm.yml`、`meta_jm.json`、`ComicInfo.xml`、`metadata.opf` 并按作者/标签筛选与批量补全
- 📱 **局域网跨端续读**：电脑与手机同一 Wi-Fi 下扫码直达，支持跨设备同步阅读进度与收藏目录
- 🎲 **盲盒与选集整理**：内置「抽盲盒」随机试读、收藏图片「随机浏览」以及跨书编排并导出 `CBZ` 的「导演剪辑版」
- 🛠️ **局域网工具与访问保护**：内置手机文件上传、局域网文字互传、安全回收站，支持默认免密、可选访问密码、IP 白名单与 HTTPS
- 🌐 **中英文界面**：默认简体中文，支持在设置中一键切换为英文界面
- 🖥️ **轻量桌面体验**：Windows 独立版支持无黑窗系统托盘、文件夹右键直达、开机自启与应用内校验更新

版本变更详见 [CHANGELOG.md](CHANGELOG.md)。

## 下载与安装

### 方式一：免装 Python，下载即用（推荐）

前往 [**GitHub Releases**](https://github.com/hect0x7/jm-view-server/releases/latest) 下载对应平台包（附 `SHA256SUMS.txt` 完整性校验）：

| 平台 | 安装包 | 说明 |
| :--- | :--- | :--- |
| **Windows 安装版（推荐）** | `jm-view-server-*-windows-x64-setup.exe` | 按用户安装免管理员权限，支持右键菜单与系统托盘常驻 |
| **Windows 便携版** | `jm-view-server-*-windows-x64-portable.zip` | 解压到任意目录，双击 `jm-view-server.exe` 启动 |
| **macOS (Apple Silicon)** | `jm-view-server-*-macos-arm64.tar.gz` | 解压后在终端运行 `./jms` |
| **Linux (x64)** | `jm-view-server-*-linux-x64.tar.gz` | 解压后在终端运行 `./jms` |

安装完成后直接双击启动（macOS / Linux 运行 `./jms`），默认监听 `80` 端口；若 `80` 端口被占用或无权限会自动回退至 `8080+`。电脑浏览器打开 `http://127.0.0.1`，同一 Wi-Fi 下的手机浏览器输入 `http://<局域网IP>` 或扫码即可直读（端口自动回退时，按系统托盘或终端提示的实际地址访问，如 `http://<局域网IP>:8080`）。

<details>
<summary>首次启动说明（系统托盘 / 手机扫码 / SmartScreen 与防火墙 / 内置更新）</summary>
<br>

- **无黑窗托盘运行（Windows）**：双击 `jm-view-server.exe` 自动打开浏览器并常驻右下角托盘，可在托盘菜单或网页「设置 → 关于与更新」更换漫画目录、开启开机自启或查看日志。
- **手机扫码直达**：电脑与手机连在同一个 Wi-Fi 下，点击网页顶栏局域网地址弹出二维码，扫码即可阅读。
- **SmartScreen 与防火墙**：独立包暂未购买商业签名，首次运行若弹出 Windows SmartScreen 提示，点击「更多信息 → 仍要运行」；弹出防火墙提示时请勾选「专用网络」以允许手机访问。
- **内置更新**：在网页「设置 → 关于与更新」、托盘菜单或终端执行 `jms update` 即可校验并升级。

</details>

### 方式二：已有 Python 环境，一行启动

在漫画目录打开终端，运行即可安装并启动：

```bash
# macOS / Linux
pip install -U jm-view-server && jms

# Windows (PowerShell)
pip install -U jm-view-server ; jms
```

启动后在电脑浏览器打开 `http://127.0.0.1`，或在同一 Wi-Fi 的手机浏览器访问 `http://<局域网IP>`（若 `80` 端口被占用或无权限会自动回退至 `8080+`，按终端提示地址访问即可）。

## 进阶与开发

- **OPDS 1.2 订阅源**：在网页「设置」中开启 OPDS 后，在第三方阅读器填入 `http://<局域网IP>/opds`（端口回退至 `8080+` 时按托盘/终端提示地址访问，如 `http://<局域网IP>:8080/opds`）即可只读访问本地书库。
- **指定共享目录或访问密码**：执行 `jms ./comics` 或 `jms ./comics -P '换成自己的访问密码'`（末尾加 `-s` 启用 HTTPS，加 `-o op.yml` 关联 [jmcomic](https://github.com/hect0x7/JMComic-Crawler-Python) 配置）。

<details>
<summary>完整命令行参数（<code>jms -h</code>）</summary>
<br>

| 参数 | 说明 | 默认值 |
| :--- | :--- | :--- |
| `path` | 共享目录，首页与「回到共享目录」默认目标 | 当前目录 |
| `--current-path` | 初始当前目录，供上传等未指定目录的操作使用 | 同 `path` |
| `-P, --password` | 访问密码 | 空（免密） |
| `-H, --host` | 监听地址 | 所有 IPv4 接口 |
| `-p, --port` | 监听端口（端口 `80` 被占用或无权限时会自动回退至 `8080+`，也可手动指定） | `80`（Android 为 `8080`） |
| `-s, --ssl` | 启用 HTTPS（临时自签名证书） | 关闭 |
| `--ip-whitelist` | 仅允许指定 IP 访问，英文逗号分隔 | 不限制 |
| `-o, --option` | 指定 `jmcomic` 下载配置文件 | 使用默认配置 |
| `-e, --env` | 传入 `KEY=VALUE`，可重复使用 | 无 |
| `--reload` / `--no-reload` | 后端代码修改后是否自动重载 | Python `jms` 默认开启；独立安装版默认关闭 |
| `--debug` / `--no-debug` | 开发调试模式 | 关闭 |

</details>

<details>
<summary>Python 原生调用、jmcomic 插件集成与自定义 Flask 路由</summary>
<br>

#### 1. HTTP / HTTPS 原生调用

```python
from getpass import getpass
from jm_view_server import JmServer

password = getpass("设置访问密码 ")
server = JmServer(".", password)
server.run(host="0.0.0.0")

# 如需启用 HTTPS：
# server.run(host="0.0.0.0", ssl_context="adhoc")
```

#### 2. 作为 jmcomic 插件集成

在 `op.yml` 中配置：

```yaml
plugins:
  after_init:
    - plugin: jm_server
      kwargs:
        password: "换成自己的访问密码"
```

在脚本中等待插件结束（Python 3.12+ 必需，`Ctrl+C` 停止）：

```python
from jmcomic import create_option

op = create_option("op.yml")
op.wait_all_plugins_finish()
```

#### 3. 自定义路由（`server.app`）

`server.app` 为 Flask 实例。在 `server.run(...)` 之前挂载路由并调用 `server.verify()`，即可复用服务的登录校验与 IP 白名单：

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
