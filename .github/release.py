import re
import os
import sys


def add_output(k, v):
    output_path = os.environ.get('GITHUB_OUTPUT')
    if not output_path:
        print(f'{k}={v}')
        return

    with open(output_path, 'a', encoding='utf-8') as f:
        f.write(f'{k}={v}\n')


def parse_body(body):
    if ';' not in body:
        return body

    parts = body.split(";")
    points = []
    for i, e in enumerate(parts):
        e: str = e.strip()
        if e == '':
            continue
        points.append(f'{i + 1}. {e}')

    return '\n'.join(points)


def get_tag_and_body():
    msg = sys.argv[1]
    print(f'msg: {msg}')
    p = re.compile('(.*?): ?(.*)')
    match = p.search(msg)
    assert match is not None, f'commit message format is wrong: {msg}'
    tag, body = match[1], match[2]
    return body, tag


def changelog_body(tag, path='CHANGELOG.md'):
    if not os.path.exists(path):
        return None

    with open(path, encoding='utf-8') as f:
        content = f.read()

    heading = re.compile(
        rf'^## \[{re.escape(tag)}\](?:\s+-\s+[^\n]+)?\s*$\n(.*?)(?=^##\s|\Z)',
        re.MULTILINE | re.DOTALL,
    )
    match = heading.search(content)
    return match.group(1).strip() if match else None


def assets_guide(tag):
    ver = tag[1:] if tag.startswith('v') else tag
    return f"""### 📦 下载包怎么选（小白指南）

> 电脑上**不需要安装 Python**，直接在下方 **Assets** 里按系统下载即可开箱使用：

| 你在用什么系统 | 下载哪个文件 | 怎么用 |
| :--- | :--- | :--- |
| **Windows（推荐新手）** | `jm-view-server-{ver}-windows-x64-setup.exe` | **双击安装**（免管理员权限），自带桌面快捷方式、文件夹右键「用 jm-view-server 打开」、无黑窗托盘运行与内置一键更新 |
| **Windows 绿色免安装** | `jm-view-server-{ver}-windows-x64-portable.zip` | 解压到任意目录，双击 `jm-view-server.exe` 启动（适合便携/U 盘使用） |
| **macOS（Apple Silicon）** | `jm-view-server-{ver}-macos-arm64.tar.gz` | 解压后在终端执行 `./jms <漫画目录>` |
| **Linux（x86_64）** | `jm-view-server-{ver}-linux-x64.tar.gz` | 解压后在终端执行 `./jms <漫画目录>` |
| **完整性校验** | `SHA256SUMS.txt` | 供自动更新或手动核对文件哈希，普通用户无需单独下载 |

- **已有 Python 环境**：一行命令安装/升级并启动：`pip install -U jm-view-server && jms`（Windows PowerShell 用 `pip install -U jm-view-server ; jms`）。
- **首次运行提示**：独立包暂未购买商业代码签名，若 Windows 弹出 SmartScreen 提示，点 **「更多信息 → 仍要运行」** 即可；如弹出防火墙确认框，勾选 **「专用网络」** 允许访问，手机才能连同一 Wi-Fi 扫码看本。"""


def main():
    body, tag = get_tag_and_body()

    add_output('tag', tag)

    notes = changelog_body(tag) or parse_body(body)
    full_body = f"{notes}\n\n---\n\n{assets_guide(tag)}\n"
    with open('release_body.txt', 'w', encoding='utf-8') as f:
        f.write(full_body)


main()
