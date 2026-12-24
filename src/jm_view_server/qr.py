"""离线二维码渲染：网页用 SVG，终端用 UTF-8 半块字符。

编码器来自 ``vendor/qrcodegen.py``（Nayuki，MIT），零第三方依赖。
统一使用 Byte 模式 + 至少 M 级纠错（版本不变时自动提升纠错等级）。
"""
from .vendor.qrcodegen import QrCode

__all__ = ['make_qr', 'to_matrix', 'to_svg', 'to_terminal']


def make_qr(text, ecl=None):
    """把文本按 UTF-8 字节编码为二维码对象（Byte 模式）。"""
    if not isinstance(text, str):
        raise TypeError('text must be str')
    return QrCode.encode_binary(text.encode('utf-8'), ecl or QrCode.Ecc.MEDIUM)


def to_matrix(text, border=0):
    """返回带静区的布尔矩阵（True = 深色模块），行优先。"""
    if border < 0:
        raise ValueError('border must be >= 0')
    qr = make_qr(text)
    n = qr.get_size()
    return [[qr.get_module(x - border, y - border) for x in range(n + border * 2)]
            for y in range(n + border * 2)]


def to_svg(text, border=2):
    """生成紧凑的 SVG：一个 ``fill="currentColor"`` 的 path，横向连续模块合并为一个矩形。

    颜色跟随外层 CSS ``color``，界面上应放在浅色底板上（扫码器需要深色模块 + 浅色静区）。
    输出只含数字坐标，不含任何输入文本，不存在注入面。
    """
    if border < 0:
        raise ValueError('border must be >= 0')
    qr = make_qr(text)
    n = qr.get_size()
    dim = n + border * 2
    parts = []
    for y in range(n):
        x = 0
        while x < n:
            if not qr.get_module(x, y):
                x += 1
                continue
            start = x
            while x < n and qr.get_module(x, y):
                x += 1
            parts.append('M{},{}h{}v1h-{}z'.format(start + border, y + border, x - start, x - start))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {d} {d}" width="{d}" height="{d}" '
            'shape-rendering="crispEdges" role="img" aria-label="QR code">'
            '<path fill="currentColor" d="{p}"/></svg>').format(d=dim, p=''.join(parts))


_HALF_BLOCKS = {
    (True, True): '\u2588',   # █
    (True, False): '\u2580',  # ▀
    (False, True): '\u2584',  # ▄
    (False, False): ' ',
}


def to_terminal(text, border=2, invert=True):
    """生成 UTF-8 半块字符二维码，每个字符承载上下两行模块。

    ``invert=True``（默认）时用字符前景色绘制“浅色模块 + 静区”，深色模块留空：
    在常见的深色背景终端里得到“浅底深码”，手机扫码器能直接识别。
    浅色背景终端可传 ``invert=False``。只应在 UTF-8 TTY 上打印。
    """
    matrix = to_matrix(text, border)
    rows = len(matrix)
    width = len(matrix[0]) if rows else 0

    def ink(y, x):
        if y >= rows:
            return False  # 奇数行时最后半行在码外，留空
        dark = matrix[y][x]
        return (not dark) if invert else dark

    lines = []
    for y in range(0, rows, 2):
        lines.append(''.join(_HALF_BLOCKS[(ink(y, x), ink(y + 1, x))] for x in range(width)))
    return '\n'.join(lines)
