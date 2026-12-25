"""桌面模式持久化配置：``~/.jm_view_server/desktop.json``。

只有桌面启动器读写这个文件；命令行 ``jms <path> ...`` 始终以命令行参数为准。
开机自启状态直接读写注册表（见 ``winshell``），不在这里重复保存。
"""
import json
import os
import secrets
import shutil
import time
from pathlib import Path

from .. import runtime
from ..routes.files import is_protected_data_path

CONFIG_NAME = 'desktop.json'
DEFAULT_PORT = 80
FALLBACK_PORT_START = 8080
PORT_FALLBACK_SPAN = 20  # 80 不可用时回退 8080..8099；其他显式端口从 preferred 起顺延

DEFAULTS = {
    'root': None,
    'host': '0.0.0.0',
    'port': DEFAULT_PORT,
    'password': '',
    'open_browser': True,
    'secret_key': None,
}

# 允许通过 Web 设置页 / 托盘修改的键（secret_key、host 不对外开放）。
# “自动检查更新”由 updater 的 update_settings.json 统一管理（桌面/命令行共用），不在这里。
EDITABLE_KEYS = ('root', 'port', 'password', 'open_browser')


class ConfigCorruptError(ValueError):
    """desktop.json 损坏或含非法字段时抛出，避免静默重置密码并覆盖原文件。"""


def config_path() -> Path:
    return runtime.data_home() / CONFIG_NAME


def _backup_corrupt(path: Path) -> Path:
    backup = path.with_name('{}.corrupt.{}'.format(path.name, int(time.time())))
    try:
        shutil.copy2(path, backup)
        if os.name != 'nt':
            try:
                os.chmod(backup, 0o600)
            except OSError:
                pass
    except OSError:
        pass
    return backup


def load() -> dict:
    """读取配置并与默认值合并；首次运行时生成并保存持久 secret_key。

    若 ``desktop.json`` 已存在但 JSON 损坏或包含非法字段类型，保留原文件、
    生成 ``desktop.json.corrupt.<ts>`` 备份并抛出 :class:`ConfigCorruptError`，
    绝不静默清空密码或覆盖原配置。
    """
    cfg = dict(DEFAULTS)
    path = config_path()
    if not path.exists():
        cfg['secret_key'] = secrets.token_hex(32)
        save(cfg)
        return cfg

    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (ValueError, UnicodeDecodeError) as exc:
        backup = _backup_corrupt(path)
        raise ConfigCorruptError(
            '桌面配置文件损坏：{}（已备份至 {}），请修复或删除该文件后重试'.format(path, backup)
        ) from exc

    if not isinstance(data, dict):
        backup = _backup_corrupt(path)
        raise ConfigCorruptError(
            '桌面配置文件格式无效：{}（已备份至 {}），根节点必须是 JSON 对象'.format(path, backup)
        )

    for key in DEFAULTS:
        if key in data:
            cfg[key] = data[key]

    try:
        # 已保存的 root 可能位于暂时拔出的移动硬盘上：保留配置（尤其是密码），由启动器提示重选
        cfg = _normalize(cfg, require_existing_root=False)
    except ValueError as exc:
        backup = _backup_corrupt(path)
        raise ConfigCorruptError(
            '桌面配置项无效（{}）：{}（已备份至 {}）'.format(exc, path, backup)
        ) from exc

    if not cfg['secret_key']:
        cfg['secret_key'] = secrets.token_hex(32)
        save(cfg)
    return cfg


def save(cfg: dict) -> None:
    """以 0600 权限原子写入（临时文件 + os.replace），避免泄露密码/密钥或留下半截 JSON。"""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    payload = {key: cfg.get(key, DEFAULTS[key]) for key in DEFAULTS}
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    if hasattr(os, 'fchmod'):
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    if os.name != 'nt':
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def apply_changes(cfg: dict, changes: dict) -> dict:
    """校验并合并用户修改，返回新配置（不写盘）。非法值抛 ValueError。"""
    unknown = set(changes) - set(EDITABLE_KEYS)
    if unknown:
        raise ValueError('不支持修改的配置项: {}'.format(', '.join(sorted(unknown))))
    merged = dict(cfg)
    merged.update(changes)
    return _normalize(merged, require_existing_root=True)


def _normalize(cfg: dict, *, require_existing_root: bool = True) -> dict:
    out = dict(cfg)
    root = out.get('root')
    if root in ('', None):
        out['root'] = None
    else:
        if not isinstance(root, str) or '\x00' in root:
            raise ValueError('共享目录必须是字符串路径')
        root = os.path.abspath(os.path.expanduser(root))
        if is_protected_data_path(root):
            raise ValueError('不能将应用内部数据目录设为共享目录')
        if require_existing_root and not os.path.isdir(root):
            raise ValueError('目录不存在: {}'.format(root))
        out['root'] = root
    port = out.get('port')
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        try:
            port = int(str(port))
        except (TypeError, ValueError):
            raise ValueError('端口必须是 1-65535 的整数')
        if not (1 <= port <= 65535):
            raise ValueError('端口必须是 1-65535 的整数')
    out['port'] = port
    password = out.get('password')
    if password is None:
        password = ''
    if not isinstance(password, str):
        raise ValueError('密码必须是字符串')
    out['password'] = password
    for key in ('open_browser',):
        if not isinstance(out.get(key), bool):
            raise ValueError('{} 必须是布尔值'.format(key))
    host = out.get('host')
    if not isinstance(host, str) or not host:
        out['host'] = DEFAULTS['host']
    secret = out.get('secret_key')
    if secret is not None and not isinstance(secret, str):
        raise ValueError('secret_key 必须是字符串')
    return out


def candidate_ports(preferred: int):
    """端口候选序列。

    首选 80 不可用（被占用或非 root 无权限）时直接回退到 8080..8099，
    跳过 81..1023 特权端口；其他显式端口保持从 preferred 起连续 PORT_FALLBACK_SPAN 个
    （不超过 65535）。
    """
    if preferred == 80:
        last = min(65535, FALLBACK_PORT_START + PORT_FALLBACK_SPAN - 1)
        return [80] + list(range(FALLBACK_PORT_START, last + 1))
    last = min(65535, preferred + PORT_FALLBACK_SPAN - 1)
    return list(range(preferred, last + 1))
