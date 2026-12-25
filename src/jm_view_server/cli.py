"""
命令行入口

让用户无需编写 Python 代码即可启动服务器，例如：

    jms ~/comics --password 123 --port 8080

等价于：

    from jm_view_server import JmServer
    JmServer('~/comics', '123').run(host='0.0.0.0', port=8080)

也支持 `python -m jm_view_server ...`（见 __main__.py）。
"""
import argparse
import os

from . import __version__
from .app import JmServer

EPILOG = """\
示例:
  jms                                # 共享当前目录, 端口 80, 免密登录
  jms ~/comics -p 8080               # 共享 ~/comics, 端口 8080
  jms ~/comics -P 123 -s             # 设置密码并启用 HTTPS(自签名)
  jms ~/comics -o op.yml             # 加载 jmcomic 配置, 开启在线下载
  jms D:/ --ip-whitelist 192.168.1.10,192.168.1.11
  jms backfill-meta ~/comics --dry-run  # 预览存量漫画目录的元数据批量补写
  jms update                         # 检查并安装新版本（--check 只检查）

启动后用浏览器访问提示的局域网地址即可(手机与电脑需在同一局域网)。
"""


def build_parser():
    """构造 argparse 解析器。单独抽出便于测试。"""
    from . import runtime
    from .driver import is_android
    default_port = 8080 if is_android() else JmServer.DEFAULT_PORT
    # 冻结版（PyInstaller）没有可热重载的源码，默认关闭自动重载
    default_reload = not runtime.is_frozen()

    parser = argparse.ArgumentParser(
        prog='jms',
        description='“离线版”禁漫天堂：在本地启动文件服务器，用浏览器以禁漫章节模式查看图片。',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EPILOG,
    )
    parser.add_argument('path', nargs='?', default='.',
                        help='要共享的根目录(默认: 当前目录)')
    parser.add_argument('-P', '--password', default='',
                        help='登录密码(默认: 空, 即免密登录)')
    parser.add_argument('-H', '--host', default='0.0.0.0',
                        help='监听地址(默认: 0.0.0.0, 局域网可访问)')
    parser.add_argument('-p', '--port', type=int, default=default_port,
                        help='监听端口(默认: %(default)s)')
    parser.add_argument('-s', '--ssl', action='store_true',
                        help='启用 HTTPS(使用 adhoc 自签名证书, 需安装 cryptography)')
    parser.add_argument('-o', '--option', metavar='OP_YML',
                        help='jmcomic 配置文件路径, 提供后开启在线下载功能')
    parser.add_argument('--ip-whitelist', metavar='IP[,IP...]',
                        help='IP 白名单, 逗号分隔; 不在名单内的请求返回 404')
    parser.add_argument('--current-path', metavar='PATH',
                        help='初始当前路径(默认与共享根目录相同)')
    parser.add_argument('-e', '--env', action='append', metavar='KEY=VALUE',
                        help='设置环境变量, 可重复指定')
    debug_options = parser.add_mutually_exclusive_group()
    debug_options.add_argument('--debug', action='store_true', default=False,
                               help='开启开发调试（自动重载由 --reload / --no-reload 独立控制）')
    debug_options.add_argument('--no-debug', action='store_false', dest='debug',
                               help='关闭开发调试（默认关闭，不影响自动重载）')
    reload_options = parser.add_mutually_exclusive_group()
    reload_options.add_argument('--reload', action='store_true', dest='reload', default=default_reload,
                                help='代码修改后自动重载（源码/pip 安装默认开启，独立安装包不可用）')
    reload_options.add_argument('--no-reload', action='store_false', dest='reload',
                                help='关闭代码自动重载')
    parser.add_argument('--no-update-check', action='store_true', default=False,
                        help='启动时不在后台检查新版本（也可设置环境变量 JMV_NO_UPDATE_CHECK=1）')
    parser.add_argument('-v', '--version', action='version',
                        version='%(prog)s {}'.format(__version__))
    return parser


def parse_env(env_list):
    """把 ['A=1', 'B=2'] 解析成 {'A': '1', 'B': '2'}。"""
    env = {}
    for item in env_list or []:
        if '=' not in item:
            raise ValueError('--env 格式应为 KEY=VALUE, 收到: {!r}'.format(item))
        k, v = item.split('=', 1)
        env[k] = v
    return env


def parse_ip_whitelist(raw):
    """把 '1.1.1.1, 2.2.2.2 ' 解析成列表; 为空时返回 None(表示不限制)。"""
    if not raw:
        return None
    return [ip.strip() for ip in raw.split(',') if ip.strip()] or None


def build_server(args):
    """根据解析后的 args 构造 JmServer(不启动)。抽出以便单测。"""
    jm_option = None
    if args.option:
        import jmcomic
        jm_option = jmcomic.create_option(args.option)

    return JmServer(
        args.path,
        args.password,
        jm_option=jm_option,
        ip_whitelist=parse_ip_whitelist(args.ip_whitelist),
        current_path=args.current_path,
        env=parse_env(args.env),
        # 传入 host/port, 首页据此拼出访问地址（绑定 127.0.0.1 时不暴露无关网卡 IP）
        host=args.host,
        port=args.port,
    )


def build_run_kwargs(args):
    """把 args 映射为 JmServer.run() / Flask app.run() 的关键字参数。"""
    kwargs = {'host': args.host, 'port': args.port}
    if args.ssl:
        kwargs['ssl_context'] = 'adhoc'
    kwargs['debug'] = args.debug
    from . import runtime
    kwargs['use_reloader'] = args.reload and not runtime.is_frozen()
    kwargs['reloader_type'] = 'stat'
    return kwargs


def _format_url(scheme, host, port):
    """格式化访问链接；HTTP 80 与 HTTPS 443 省略默认端口。"""
    try:
        port_num = int(port)
    except (TypeError, ValueError):
        port_num = None
    if (scheme == 'http' and port_num == 80) or (scheme == 'https' and port_num == 443):
        return '{}://{}'.format(scheme, host)
    return '{}://{}:{}'.format(scheme, host, port)


def print_banner(args):
    from . import runtime
    from .driver import get_lan_ip
    scheme = 'https' if args.ssl else 'http'
    lan_ip = get_lan_ip()
    print('=' * 48)
    print('jm-view-server v{} 已启动'.format(__version__))
    print('共享目录 : {}'.format(args.path))
    print('本机访问 : {}'.format(_format_url(scheme, '127.0.0.1', args.port)))
    lan_url = None
    if args.host == '0.0.0.0':
        lan_url = _format_url(scheme, lan_ip, args.port)
        print('局域网访问: {}'.format(lan_url))
    if not args.password:
        print('提示     : 未设置密码, 任何人都能访问, 建议用 -P 设置密码')
    if not runtime.is_frozen():
        print('自动重载 : {}，界面文件修改后刷新即可'.format('开启' if args.reload else '关闭'))
    if lan_url:
        from .desktop.launcher import terminal_qr
        qr_text = terminal_qr(lan_url)
        if qr_text:
            print('手机扫码访问:')
            print(qr_text)
    print('按 Ctrl+C 停止服务')
    print('=' * 48)


def build_backfill_parser():
    """构造 `jms backfill-meta` 子命令参数解析器。"""
    parser = argparse.ArgumentParser(
        prog='jms backfill-meta',
        description='扫描存量漫画目录，按目录名提取 JM ID 批量补写元数据文件（默认 meta_jm.yml）。',
    )
    parser.add_argument('path', nargs='?', default='.',
                        help='要扫描的根目录(默认: 当前目录)')
    parser.add_argument('-o', '--option', metavar='OP_YML',
                        help='jmcomic 配置文件路径（用于代理/客户端/鉴权配置）')
    parser.add_argument('--targets', default='jms',
                        help='输出目标，逗号分隔(默认: jms，可选: jms,comicinfo,calibre)')
    parser.add_argument('--overwrite', action='store_true', default=False,
                        help='已存在元数据时仍重新拉取并覆盖')
    parser.add_argument('--no-recursive', action='store_true', default=False,
                        help='仅扫描目标目录及其直接子目录，不递归深层子目录')
    parser.add_argument('--dry-run', action='store_true', default=False,
                        help='仅预览识别结果与计划补写目录，不发网络请求也不写文件')
    return parser


def run_backfill_cli(argv, client=None):
    """执行 `jms backfill-meta` 命令并返回报告字典。"""
    from .metadata import backfill_tree_metadata

    parser = build_backfill_parser()
    args = parser.parse_args(argv)
    targets = [t.strip() for t in (args.targets or 'jms').split(',') if t.strip()] or ['jms']

    jm_option = None
    if args.option:
        import jmcomic
        jm_option = jmcomic.create_option(args.option)

    def _on_progress(item):
        st = item['status']
        p = item['path']
        if st == 'planned':
            print(f'[预览] JM{item["jm_id"]} -> {p}')
        elif st == 'ok':
            print(f'[完成] JM{item["jm_id"]} -> {p}')
        elif st == 'failed':
            print(f'[失败] JM{item["jm_id"]} -> {p}: {item.get("error", "")}')

    try:
        report = backfill_tree_metadata(
            args.path,
            recursive=not args.no_recursive,
            overwrite=args.overwrite,
            dry_run=args.dry_run,
            targets=targets,
            jm_option=jm_option,
            client=client,
            on_progress=_on_progress,
        )
    except Exception as e:
        parser.error(str(e))
        return None

    print('=' * 48)
    print(f'扫描目录数 : {report["total_dirs"]}')
    if report['dry_run']:
        print(f'计划补写   : {len(report["planned"])}')
    else:
        print(f'补写成功   : {len(report["succeeded"])}')
        print(f'补写失败   : {len(report["failed"])}')
    print(f'已有跳过   : {len(report["skipped_exists"])}')
    print(f'无ID跳过   : {len(report["skipped_no_id"])}')
    print('=' * 48)
    return report


def _configure_stdio():
    """防止非 UTF-8 控制台或管道（如英文 Windows cp1252）在打印中文时抛 UnicodeEncodeError。"""
    import sys
    for stream in (sys.stdout, sys.stderr):
        if stream is None or not hasattr(stream, 'reconfigure'):
            continue
        try:
            if stream.isatty():
                stream.reconfigure(errors='replace')
            else:
                stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


def main(argv=None):
    import sys
    from . import runtime
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    # 内部子命令（视频缩略图子进程、更新助手）必须最先分发，绝不能启动服务器
    if runtime.dispatch_internal(raw_argv):
        return
    _configure_stdio()
    if raw_argv and raw_argv[0] == 'backfill-meta':
        run_backfill_cli(raw_argv[1:])
        return
    if raw_argv and raw_argv[0] == 'update':
        from . import updater
        sys.exit(updater.run_update_cli(raw_argv[1:]))
    if runtime.is_frozen():
        runtime.cleanup_old_update_files()
        if not raw_argv:
            # 冻结版双击 / 不带参数运行：进入桌面模式（记住目录、端口自动回退、打开浏览器）
            from .desktop.launcher import run_desktop
            sys.exit(run_desktop([], console=True))

    parser = build_parser()
    args = parser.parse_args(raw_argv)

    try:
        server = build_server(args)
    except Exception as e:  # 配置/参数错误, 以非 0 退出并给出清晰提示
        parser.error(str(e))
        return  # parser.error 已 exit, 此行仅为静态分析

    run_kwargs = build_run_kwargs(args)
    if os.environ.get('WERKZEUG_RUN_MAIN') != 'true':
        print_banner(args)
        if not args.no_update_check:
            # 后台线程检查一次；源码模式 / JMV_NO_UPDATE_CHECK=1 时 updater 自行跳过
            from . import updater
            updater.start_background_check()

    try:
        server.run(**run_kwargs)
    except PermissionError:
        parser.exit(1, '\n端口 {} 需要管理员权限。请改用高位端口, 例如: jms {} -p 8080\n'
                    .format(args.port, args.path))
    except OSError as e:
        parser.exit(1, '\n启动失败(端口 {} 可能已被占用): {}\n请换一个端口, 例如 -p 8080\n'
                    .format(args.port, e))
    except KeyboardInterrupt:
        print('\n已停止。')


if __name__ == '__main__':
    main()
