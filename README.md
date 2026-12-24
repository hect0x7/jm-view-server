<!-- 顶部标题 & 统计徽章 -->
<div align="center">
  <img src="images/logo.png" width="180" alt="jm-view-server logo">
  <h1 style="margin-top: 15px" align="center">jm-view-server</h1>

  <p align="center">
  <strong>“离线版”禁漫天堂，你的纯本地 离线看本神器！</strong>
  </p>

[![GitHub](https://img.shields.io/badge/-GitHub-181717?logo=github)](https://github.com/hect0x7)
[![Stars](https://img.shields.io/github/stars/hect0x7/jm-view-server?color=orange&label=stars&style=flat)](https://github.com/hect0x7/jm-view-server/stargazers)
[![Forks](https://img.shields.io/github/forks/hect0x7/jm-view-server?color=green&label=forks&style=flat)](https://github.com/hect0x7/jm-view-server/forks)
[![PyPI](https://img.shields.io/pypi/v/jm-view-server?color=blue&label=version)](https://pypi.org/project/jm-view-server/)
[![PyPI - Downloads](https://img.shields.io/pypi/dm/jm-view-server?style=flat&color=hotpink)](https://pepy.tech/projects/jm-view-server)
[![Licence](https://img.shields.io/github/license/hect0x7/jm-view-server?color=red)](https://github.com/hect0x7/jm-view-server)
[![在线体验](https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E4%BD%93%E9%AA%8C-Live_Demo-5b5bd6?style=flat&logo=googlechrome&logoColor=white)](https://hect0x7.github.io/works/jm-view-server/)

</div>

> 该项目会在你的电脑上启动一个**本地文件服务器**。你可以直接在浏览器（手机或电脑）中打开它，它会把本地文件夹里的图片转换成类似“禁漫天堂”的章节观看页面。
>
> **核心优势**
>
> - 原生支持**连续下拉、单页翻页、无缝双页**三种阅读模式，无需额外安装阅读插件。
> - 仍可配合浏览器插件和用户脚本，按自己的习惯调整阅读体验。
> - 漫画存在电脑上，手机连上同一个 Wi-Fi，躺在床上也能看。
>
> [**在线体验**](https://hect0x7.github.io/works/jm-view-server/) · [**小白快速上手指南**](#-小白快速上手指南)

<div align="center">

https://github.com/user-attachments/assets/afdb0fa2-106e-4927-9d51-ff3c05517ffd

</div>

<details>
<summary>🗺️ <b>展开查看：JMComic &amp; jm-view-server 架构与流程图</b></summary>
<br>

![架构与流程图](https://raw.githubusercontent.com/hect0x7/hect0x7/master/images/jmcomic-intro-main.png)
</details>

---

## 🌟 效果展示

### 1. 文件夹管理

点文件夹旁的 **「看本」**，就能开始阅读。用同一个浏览器再打开文件浏览，会回到上次的位置。

| 浏览方式 | 界面特点 | 适用场景 |
| :--- | :--- | :--- |
| **列表** | 按名称浏览 | 找书、批量整理 |
| **网格** | 展示漫画封面 | 看封面选书 |
| **分栏** | 逐层展开目录 | 按系列找书 |

| 电脑列表 | 电脑网格 |
| :---: | :---: |
| ![按列表浏览文件夹](images/pc-index-list-mode.png) | ![按封面找书](images/pc-index-grid-mode.png) |

| 电脑分栏 | 手机列表 |
| :---: | :---: |
| <img src="images/pc-index-column-mode.png" width="570" alt="并排浏览多层目录"> | <img src="images/mobile-index-list-mode.png" width="170" alt="手机文件列表"> |

<details>
<summary>没想好看哪本？点「抽盲盒」随机试读</summary>

| 从当前目录和子目录随机挑书，选页开读 |
| :---: |
| ![在文件浏览页打开盲盒，选择一张试读图](images/pc-blindbox.webp) |

</details>

### 2. 多种姿势看本

展开右侧工具栏，点 **「阅读方式」** 切换读法、调整画面大小。双页还可以选择从左往右或从右往左读。

| 阅读方式 | 怎么读 | 适合看什么 |
| :--- | :--- | :--- |
| **连续下拉** | 一直往下滚动 | 条漫、长章节 |
| **单页翻页** | 一次看一页 | 传统漫画 |
| **无缝双页** | 左右两页摊开看 | 跨页大图 |

| 电脑端 · 下拉阅读 | 电脑端 · 单页翻页 | 电脑端 · 无缝双页 |
| :---: | :---: | :---: |
| ![连续向下阅读](images/pc-jm-view.png) | ![单页适应窗口](images/pc-jm-view-single-mode.webp) | ![双页拼接](images/pc-jm-view-double-mode.webp) |

**常用阅读工具**

- **跳页**　记得页码就用「跳转页码」，只记得画面就打开「缩略图总览」。
- **调序**　在「缩略图总览」里拖动页面，或点「⋯」选「整本倒序」。
- **长按图片**　收藏或旋转当前图片。双页模式下还能在这页前插入空白页。
- **阅读设置**　开启全屏或护眼模式，也能隐藏进度条、自动连播下一本。
- **电脑快捷键**　按 `G` 跳页，按 `M` 切换读法，按 `?` 查看更多。

| 手机阅读 | 缩略图总览 | 双页预览 |
| :---: | :---: | :---: |
| <img src="images/mobile-jm-view.jpg" width="138" alt="在手机浏览器看漫画"> | <img src="images/pc-jm-view-preview-panel.png" width="340" alt="用缩略图跳页和调序"> | <img src="images/pc-jm-view-double-preview.png" width="340" alt="查看双页分组"> |

<details>
<summary>双页没对上？试试「智能校对」</summary>

在「缩略图总览」里点一次 **「智能校对」**。校对可以撤销，不会修改原图。

| 校对前 · 第 2、3 页并排，鲸鱼被拆开 | 校对后 · 第 3、4 页并排，鲸鱼拼完整了 |
| :---: | :---: |
| ![鲸鱼的两半分在两组](images/pc-proof-before.webp) | ![第 3 页前补了一张空白页，鲸鱼连起来了](images/pc-proof-after.webp) |

</details>

### 3. 实用功能

| 功能 | 能做什么 |
| :--- | :--- |
| **跨设备续读** | 电脑读到哪，手机接着看。 |
| **图片收藏** | 收藏和导出喜欢的画面。 |
| **文件上传** | 从手机传文件到电脑。 |
| **局域网消息** | 电脑和手机互发文字。 |
| **文件回收** | 从回收站找回误删文件。 |
| **访问保护** | 默认免密，可设登录密码。 |

| 登录密码验证 | 局域网消息 |
| :---: | :---: |
| ![输入访问密码](images/pc-login.png) | ![局域网内互发文字](images/pc-message.png) |

| 电脑同步 | 手机同步 |
| :---: | :---: |
| <img src="images/sync-desktop.png" width="480" alt="在服务器电脑上选择同步内容"> | <img src="images/sync-mobile.png" width="200" alt="手机上的同步开关"> |

打开 **「收藏 → 收藏图片」**。用 **「随机浏览」** 上下换收藏、左右翻原书。用 **「导演剪辑版」** 把几本漫画的片段编成一本，直接读或导出 CBZ。

| 收藏图片 | 随机浏览 | 导演剪辑版 |
| :---: | :---: | :---: |
| <img src="images/pc-favorites.webp" width="300" alt="从收藏图片页进入随机浏览或导演剪辑版"> | <img src="images/pc-radio.webp" width="300" alt="随机浏览收藏图片，左右翻看原书"> | <img src="images/pc-cuts.webp" width="300" alt="把不同书里的片段编成选集"> |

---

## 🚀 小白快速上手指南

### 方式一：免装 Python，下载即用（推荐新手）

前往 [**GitHub Releases**](https://github.com/hect0x7/jm-view-server/releases/latest) 下载对应系统的安装包，无需安装 Python 或配置环境：

| 平台 | 推荐安装包 | 说明 |
| :--- | :--- | :--- |
| **Windows 安装版（推荐）** | `jm-view-server-*-windows-x64-setup.exe` | 按用户安装（无需管理员权限），支持桌面快捷方式、文件夹右键「用 jm-view-server 打开」与系统托盘后台运行 |
| **Windows 便携版** | `jm-view-server-*-windows-x64-portable.zip` | 解压到任意文件夹，双击 `jm-view-server.exe` 即可启动 |
| **macOS (Apple Silicon)** | `jm-view-server-*-macos-arm64.tar.gz` | 解压后在终端运行 `./jms` |
| **Linux (x64)** | `jm-view-server-*-linux-x64.tar.gz` | 解压后在终端运行 `./jms` |

**首次启动与使用提示：**

- **无黑窗托盘运行（Windows）**：双击 `jm-view-server.exe` 启动后自动打开浏览器，并在右下角系统托盘常驻；首次启动会提示选择漫画文件夹，之后可随时在托盘菜单或网页「设置 → 关于与更新」更换目录、开启开机自启或查看日志。
- **手机扫码直达**：电脑和手机连在同一个 Wi-Fi 下，点击网页右上角的局域网地址即可弹出二维码，手机扫码直接看本。
- **Windows SmartScreen 提示**：独立安装包暂未购买商业代码签名，首次运行若弹出「Windows 已保护你的电脑」，点击 **「更多信息 → 仍要运行」** 即可（也可对照 Release 中的 `SHA256SUMS.txt` 校验文件完整性）。
- **Windows 防火墙弹窗**：首次启动时如弹出防火墙确认框，请勾选 **「专用网络」** 并允许访问，否则手机无法通过局域网打开页面。
- **内置更新**：在网页「设置 → 关于与更新」或托盘菜单点击「检查更新」，即可校验并升级到最新版本（命令行可执行 `jms update`）。

### 方式二：已有 Python 环境，一行命令启动

在漫画文件夹打开终端，一行命令即可安装并启动：

- **Windows (PowerShell)**：
  ```powershell
  pip install -U jm-view-server ; jms
  ```
- **macOS / Linux**：
  ```bash
  pip3 install -U jm-view-server && jms
  ```

启动后浏览器打开终端里显示的地址（或点击网页顶栏地址弹出二维码用手机扫码），手机连上同一个 Wi-Fi 就能直接看本。如果提示 80 端口无权限，加上 `-p 8080` 即可。

---

## ⚙️ 进阶使用（针对有经验的用户）

安装后可以用 `jms -h` 查看完整帮助，用 `jms -v` 查看版本。下面的命令从当前目录下的 `comics` 文件夹开始浏览，请换成自己的目录和访问密码。

```shell
jms ./comics -p 8080 -P '换成自己的访问密码'
```

想用 HTTPS，在启动命令末尾加 `-s`，访问地址与扫码链接会自动使用 `https://`。

要自定义下载目录等选项，准备好 [jmcomic 配置文件](https://github.com/hect0x7/JMComic-Crawler-Python)，在启动命令末尾加 `-o op.yml`。

| 参数 | 说明 | 默认值 |
| --- | --- | --- |
| `path` | 共享目录，也是「回到共享目录」的目标。登录后还可以访问其他目录。 | 当前目录 |
| `--current-path` | 初始当前目录，供未指定目录的上传等操作使用。首页仍从 `path` 开始。 | 同 `path` |
| `-P, --password` | 访问密码 | 空，免密访问 |
| `-H, --host` | 监听地址 | 所有 IPv4 接口 |
| `-p, --port` | 监听端口 | 电脑 `80`，Android `8080` |
| `-s, --ssl` | 启用 HTTPS，使用临时自签名证书 | 关闭 |
| `--ip-whitelist` | 只允许指定的 IP 访问，多个地址用英文逗号分隔 | 不限制 |
| `-o, --option` | 指定 jmcomic 下载配置文件 | 使用 jmcomic 默认配置 |
| `-e, --env` | 传入 `KEY=VALUE`，可重复使用 | 无 |
| `--reload` / `--no-reload` | 后端代码修改后是否自动重载 | 开启 |
| `--debug` / `--no-debug` | 开发调试，独立于自动重载 | 关闭 |

---

## 👨‍💻 开发者专属区域

如果你想在自己的 Python 脚本中集成或二次开发该服务，可以通过代码进行调用。

### 1. HTTP / HTTPS 原生调用

```python
from getpass import getpass
from jm_view_server import JmServer

port = 8080
password = getpass("设置访问密码 ")
server = JmServer(".", password, port=port)
server.run(host="0.0.0.0", port=port)

# 如需 HTTPS，改用下面的写法。
# server.run(host="0.0.0.0",
#            port=port,
#            ssl_context="adhoc")
```

### 2. 作为 jmcomic 的插件集成

你可以在 `jmcomic` 的 `op.yml` 配置文件中配置它：

```yaml
plugins:
  after_init:
    - plugin: jm_server
      kwargs:
        password: "换成自己的访问密码"
        port: 8080
        run:
          port: 8080
```

对应的启动脚本注意事项：

```python
from jmcomic import create_option

op = create_option("op.yml")
# 在这里执行你原有的下载任务。
# Python 3.12+ 需要等待插件结束。
# 按 Ctrl+C 停止服务。
op.wait_all_plugins_finish()
```

### 3. 自定义路由，给页面添加自己的模块

`server.app` 就是 Flask 应用。把下面的代码放在第 1 节的 `server.run(...)` 之前，登录后访问 `/api/stats`，就能看到收藏图片的总数。

```python
from flask import abort, jsonify

@server.app.route("/api/stats")
def stats():
    if not server.verify():
        abort(401)
    favorites = server.favorite_manager
    images = favorites.list_images()
    return jsonify(count=len(images))
```

`server.verify()` 让这个路由沿用服务的登录验证和 IP 白名单。

<details>
<summary>在电脑侧栏和手机底栏添加「收藏统计」</summary>

把下面的代码接在 `stats()` 函数之后、`server.run(...)` 之前。打开「文件浏览」，点「收藏统计」就能在当前页看到结果。

```python
from flask import request

nav = """<script>
async function showStats(event) {
  event.preventDefault();
  const url = event.currentTarget.href;
  try {
    const res = await fetch(url);
    if (!res.ok) throw new Error();
    const {count} = await res.json();
    toast(`已收藏 ${count} 张图片`);
  } catch {
    toast("无法读取收藏统计", "error");
  }
}

function addStats(bar) {
  const a = document.createElement("a");
  a.href = "/api/stats";
  a.title = "收藏统计";
  if (bar.matches(".nav")) {
    a.className = "nav-item";
  }
  a.innerHTML = icon("star") +
    "<span>收藏统计</span>";
  a.onclick = showStats;
  bar.append(a);
}

document.addEventListener(
  "DOMContentLoaded", () => {
    document.querySelectorAll(
      ".sidebar .nav, .mobile-bar"
    ).forEach(addStats);
  }
);
</script>"""

@server.app.after_request
def add_stats_nav(res):
    if (request.endpoint == "index"
            and res.status_code == 200):
        html = res.get_data(as_text=True)
        res.set_data(html.replace(
            "</body>", nav + "</body>"
        ))
    return res
```

</details>
