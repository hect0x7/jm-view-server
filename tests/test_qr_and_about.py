"""Offline QR encoder, renderers, /api/lan_qr.svg and the Settings #about / topbar QR wiring.

Reference matrices below were produced by an independent encoder (python-qrcode, forced
version/ECL/mask, byte mode) and are only compared here; no third-party package is needed.
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from jm_view_server import qr as jqr
from jm_view_server.vendor.qrcodegen import DataTooLongError, QrCode, QrSegment

PKG = Path(__file__).resolve().parents[1] / 'src' / 'jm_view_server'
ECC = {'L': QrCode.Ecc.LOW, 'M': QrCode.Ecc.MEDIUM, 'Q': QrCode.Ecc.QUARTILE, 'H': QrCode.Ecc.HIGH}
TEST_NET_HOST = '192.0.2.10'  # RFC 5737 documentation address, never a real LAN


def matrix(code):
    n = code.get_size()
    return [[code.get_module(x, y) for x in range(n)] for y in range(n)]


def encode_bytes(data, ecl, version, mask):
    return QrCode.encode_segments([QrSegment.make_bytes(data)], ECC[ecl], version, version, mask, False)


# ---------------------------------------------------------------- Reed-Solomon / bit stream

def test_reed_solomon_generator_degree_7_matches_iso_table():
    # g(x) = x^7 + 127x^6 + 122x^5 + 154x^4 + 164x^3 + 11x^2 + 68x + 117 (ISO/IEC 18004 Annex A)
    assert list(QrCode._reed_solomon_compute_divisor(7)) == [127, 122, 154, 164, 11, 68, 117]


def test_iso_annex_example_01234567_version1_m_codewords():
    # ISO/IEC 18004 Annex I: "01234567", version 1-M, numeric mode.
    seg = QrSegment.make_numeric('01234567')
    bits = [0, 0, 0, 1] + [int(b) for b in format(8, '010b')] + seg.get_data()
    assert ''.join(map(str, bits)) == '00010000001000000000110001010110011000011'
    data = bytes([0x10, 0x20, 0x0C, 0x56, 0x61, 0x80, 0xEC, 0x11,
                  0xEC, 0x11, 0xEC, 0x11, 0xEC, 0x11, 0xEC, 0x11])
    assert QrCode._get_num_data_codewords(1, QrCode.Ecc.MEDIUM) == len(data)
    ecc = QrCode._reed_solomon_compute_remainder(data, QrCode._reed_solomon_compute_divisor(10))
    assert bytes(ecc) == bytes([0xA5, 0x24, 0xD4, 0xC1, 0xED, 0x36, 0xC7, 0x87, 0x2C, 0x55])


@pytest.mark.parametrize('version,ecl,capacity', [
    (1, 'L', 17), (1, 'M', 14), (1, 'Q', 11), (1, 'H', 7),
    (2, 'M', 26), (3, 'Q', 32), (10, 'H', 119), (40, 'L', 2953),
])
def test_byte_mode_capacity_and_overflow(version, ecl, capacity):
    code = encode_bytes(b'a' * capacity, ecl, version, 0)
    assert code.get_version() == version and code.get_size() == version * 4 + 17
    with pytest.raises(DataTooLongError):
        encode_bytes(b'a' * (capacity + 1), ecl, version, 0)


@pytest.mark.parametrize('version,positions', [
    (1, []), (2, [6, 18]), (7, [6, 22, 38]), (32, [6, 34, 60, 86, 112, 138]),
    (40, [6, 30, 58, 86, 114, 142, 170]),
])
def test_alignment_pattern_positions(version, positions):
    code = encode_bytes(b'', 'L', version, 0)
    assert code._get_alignment_pattern_positions() == positions


# ---------------------------------------------------------------- independent reference matrices

REFERENCE = {
    # (text, version, ecl, mask): rows as hex, MSB = leftmost module
    ('jm-view-server', 1, 'L', 0): [
        '1fc57f', '104141', '17545d', '17415d', '17495d', '104e41', '1fd57f', '001700', '1df5c4',
        '122177', '16cfdf', '1c981b', '10c7b0', '001f97', '1fd7bf', '105303', '17533a', '174932',
        '1753f1', '105b02', '1fd583'],
    ('http://192.0.2.8:8080', 2, 'M', 3): [
        '1fd0c7f', '1052441', '1741b5d', '175195d', '174025d', '104e941', '1fd557f', '0016400',
        '16ed24b', '103ac82', '17eb4b0', '1114a7c', '1c6d877', '073f2d1', '0f4e9c6', '14ae009',
        '064d5ff', '0010311', '1fd0d5f', '105ad10', '1744df2', '175c377', '175c75e', '104fc14',
        '1fda27f'],
    ('https://198.51.100.2:18080/', 3, 'Q', 5): [
        '1fd2a77f', '1054c541', '174dd75d', '17434e5d', '17495e5d', '10429941', '1fd5557f',
        '000dbc00', '087e9283', '1430ff96', '17e6a8f0', '031c0450', '1dfb56ca', '16a4f25b',
        '1dc505e2', '0213915d', '1f4985ae', '1e2052dd', '1b551b29', '12ab70c3', '12c75fff',
        '001a3b1e', '1fd2ab52', '1048fd1a', '1744cbf3', '17478722', '174c37f6', '105e1255',
        '1fcbec9c'],
}


@pytest.mark.parametrize('key', list(REFERENCE))
def test_matrix_matches_independent_encoder(key):
    text, version, ecl, mask = key
    code = encode_bytes(text.encode(), ecl, version, mask)
    n = code.get_size()
    expected = [[c == '1' for c in format(int(row, 16), '0{}b'.format(n))] for row in REFERENCE[key]]
    assert matrix(code) == expected


# ---------------------------------------------------------------- structure of a real symbol

FORMAT_TABLE = {  # 15-bit format strings after the 0x5412 XOR mask (ISO/IEC 18004 Table C.1)
    'L': ['111011111000100', '111001011110011', '111110110101010', '111100010011101',
          '110011000101111', '110001100011000', '110110001000001', '110100101110110'],
    'M': ['101010000010010', '101000100100101', '101111001111100', '101101101001011',
          '100010111111001', '100000011001110', '100111110010111', '100101010100000'],
    'Q': ['011010101011111', '011000001101000', '011111100110001', '011101000000110',
          '010010010110100', '010000110000011', '010111011011010', '010101111101101'],
    'H': ['001011010001001', '001001110111110', '001110011100111', '001100111010000',
          '000011101100010', '000001001010101', '000110100001100', '000100000111011'],
}


def read_format(m):
    n = len(m)
    first = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)]
    second = [(n - 1 - i, 8) for i in range(8)] + [(8, n - 15 + i) for i in range(8, 15)]
    to_int = lambda cells: sum(1 << i for i, (x, y) in enumerate(cells) if m[y][x])
    return to_int(first), to_int(second)


@pytest.mark.parametrize('ecl', 'LMQH')
@pytest.mark.parametrize('mask', range(8))
def test_format_information_both_copies(ecl, mask):
    m = matrix(encode_bytes(b'format', ecl, 2, mask))
    first, second = read_format(m)
    assert first == second == int(FORMAT_TABLE[ecl][mask], 2)


def test_finder_timing_and_dark_module():
    m = matrix(jqr.make_qr('http://192.0.2.10:8080'))
    n = len(m)
    finder = ['1111111', '1000001', '1011101', '1011101', '1011101', '1000001', '1111111']
    for ox, oy in ((0, 0), (n - 7, 0), (0, n - 7)):
        for dy in range(7):
            assert ''.join('1' if m[oy + dy][ox + dx] else '0' for dx in range(7)) == finder[dy]
    for i in range(8):  # light separators around the finders
        assert not m[7][i] and not m[i][7] and not m[7][n - 1 - i] and not m[n - 8][i]
    for i in range(8, n - 8):  # timing patterns alternate starting dark
        assert m[6][i] == (i % 2 == 0) and m[i][6] == (i % 2 == 0)
    assert m[n - 8][8] is True  # the always-dark module


def test_version_information_for_version_7():
    m = matrix(encode_bytes(b'v7', 'L', 7, 0))
    n = len(m)
    bits_tr = sum(1 << i for i in range(18) if m[i // 3][n - 11 + i % 3])
    bits_bl = sum(1 << i for i in range(18) if m[n - 11 + i % 3][i // 3])
    assert bits_tr == bits_bl == 0x07C94  # ISO/IEC 18004 Annex D, version 7


def test_auto_mask_is_deterministic_and_minimal():
    data = b'http://192.0.2.10:8080'
    auto = QrCode.encode_segments([QrSegment.make_bytes(data)], QrCode.Ecc.MEDIUM, 1, 40, -1, False)
    assert matrix(auto) == matrix(encode_bytes(data, 'M', auto.get_version(), auto.get_mask()))
    scores = []
    for mask in range(8):
        code = encode_bytes(data, 'M', auto.get_version(), mask)
        scores.append(code._get_penalty_score())
    assert scores[auto.get_mask()] == min(scores)
    assert scores.index(min(scores)) == auto.get_mask()


def test_make_qr_uses_byte_mode_and_boosts_ecc():
    code = jqr.make_qr('http://192.0.2.10:8080')
    # 22 bytes: version 1 holds at most 17, version 2 at M holds 26 but Q only 20 -> stays M
    assert code.get_version() == 2
    assert code.get_error_correction_level() is QrCode.Ecc.MEDIUM
    unicode_code = jqr.make_qr('漫画')  # 6 UTF-8 bytes fit version 1-H (7) -> boosted to H
    assert unicode_code.get_version() == 1
    assert unicode_code.get_error_correction_level() is QrCode.Ecc.HIGH
    with pytest.raises(TypeError):
        jqr.make_qr(b'bytes')


# ---------------------------------------------------------------- renderers

def svg_to_matrix(svg):
    root = ET.fromstring(svg)
    assert root.tag.endswith('svg')
    _, _, w, h = map(int, root.get('viewBox').split())
    paths = [el for el in root.iter() if el.tag.endswith('path')]
    assert len(paths) == 1 and paths[0].get('fill') == 'currentColor'
    grid = [[False] * w for _ in range(h)]
    for x, y, run in re.findall(r'M(\d+),(\d+)h(\d+)v1h-\3z', paths[0].get('d')):
        for dx in range(int(run)):
            assert not grid[int(y)][int(x) + dx], 'overlapping runs'
            grid[int(y)][int(x) + dx] = True
    assert re.fullmatch(r'(M\d+,\d+h\d+v1h-\d+z)*', paths[0].get('d'))
    return grid


@pytest.mark.parametrize('border', [0, 2, 4])
def test_svg_round_trips_to_matrix(border):
    text = 'http://192.0.2.10:8080'
    svg = jqr.to_svg(text, border=border)
    assert svg.startswith('<svg ') and 'shape-rendering="crispEdges"' in svg
    assert svg_to_matrix(svg) == jqr.to_matrix(text, border=border)


def test_svg_never_echoes_input_text():
    svg = jqr.to_svg('http://x/"><script>alert(1)</script>')
    assert 'script' not in svg and 'alert' not in svg
    assert svg.count('<') == 3  # <svg>, <path/>, </svg> only
    svg_to_matrix(svg)
    with pytest.raises(ValueError):
        jqr.to_svg('x', border=-1)


@pytest.mark.parametrize('invert', [True, False])
def test_terminal_half_blocks_round_trip(invert):
    text = 'http://192.0.2.10:8080'
    out = jqr.to_terminal(text, border=2, invert=invert)
    expected = jqr.to_matrix(text, border=2)
    lines = out.split('\n')
    assert len(lines) == (len(expected) + 1) // 2
    assert set(out) <= set('\u2588\u2580\u2584 \n')
    halves = {'\u2588': (1, 1), '\u2580': (1, 0), '\u2584': (0, 1), ' ': (0, 0)}
    for y, row in enumerate(expected):
        line = lines[y // 2]
        assert len(line) == len(row)
        for x, dark in enumerate(row):
            ink = halves[line[x]][y % 2]
            assert bool(ink) == ((not dark) if invert else dark)
    if invert:  # the quiet zone is drawn, so the first line is solid
        assert set(lines[0]) == {'\u2588'}


# ---------------------------------------------------------------- /api/lan_qr.svg

@pytest.fixture
def qr_server(server, monkeypatch):
    from jm_view_server.routes import qr as qr_routes
    qr_routes.register(server)
    qr_routes.register(server)  # idempotent
    server.extra['port'] = 8080
    monkeypatch.setattr(server, 'get_display_host', lambda *a, **k: TEST_NET_HOST)
    return server


def test_lan_qr_svg_encodes_only_the_server_url(qr_server):
    client = qr_server.app.test_client()
    resp = client.get('/api/lan_qr.svg?text=https://evil.example/&url=javascript:alert(1)')
    assert resp.status_code == 200
    assert resp.mimetype == 'image/svg+xml'
    assert resp.headers['Cache-Control'] == 'no-store'
    assert resp.headers['X-Content-Type-Options'] == 'nosniff'
    url = 'http://{}:8080'.format(TEST_NET_HOST)
    assert resp.headers['X-JMV-LAN-URL'] == url
    assert resp.headers['X-JMV-LAN-Reachable'] == '1'
    body = resp.get_data(as_text=True)
    assert body == jqr.to_svg(url)
    assert 'evil' not in body and 'javascript' not in body


def test_lan_qr_svg_follows_request_scheme(qr_server):
    resp = qr_server.app.test_client().get('/api/lan_qr.svg', base_url='https://localhost')
    assert resp.status_code == 200
    assert resp.headers['X-JMV-LAN-URL'] == 'https://{}:8080'.format(TEST_NET_HOST)


def test_lan_qr_svg_omits_default_port_80_and_443(qr_server):
    client = qr_server.app.test_client()

    qr_server.extra['port'] = 80
    resp_http = client.get('/api/lan_qr.svg')
    expected_http = 'http://{}'.format(TEST_NET_HOST)
    assert resp_http.status_code == 200
    assert resp_http.headers['X-JMV-LAN-URL'] == expected_http
    assert resp_http.get_data(as_text=True) == jqr.to_svg(expected_http)

    # HTTPS 访问 80 端口不能省略 :80
    resp_https_80 = client.get('/api/lan_qr.svg', base_url='https://localhost')
    assert resp_https_80.status_code == 200
    assert resp_https_80.headers['X-JMV-LAN-URL'] == 'https://{}:80'.format(TEST_NET_HOST)

    # HTTPS 访问 443 端口省略 :443
    qr_server.extra['port'] = 443
    resp_https_443 = client.get('/api/lan_qr.svg', base_url='https://localhost')
    assert resp_https_443.status_code == 200
    assert resp_https_443.headers['X-JMV-LAN-URL'] == 'https://{}'.format(TEST_NET_HOST)


def test_lan_qr_svg_flags_loopback_only_binding(qr_server, monkeypatch):
    monkeypatch.setattr(qr_server, 'get_display_host', lambda *a, **k: '127.0.0.1')
    resp = qr_server.app.test_client().get('/api/lan_qr.svg')
    assert resp.headers['X-JMV-LAN-Reachable'] == '0'


def test_lan_qr_svg_requires_login(tmp_path):
    from jm_view_server.app import JmServer
    from jm_view_server.routes import qr as qr_routes
    shared = tmp_path / 'library-auth'
    shared.mkdir()
    app = JmServer(str(shared), 'secret')
    app.register_routes()
    qr_routes.register(app)
    app.app.testing = True
    client = app.app.test_client()
    assert client.get('/api/lan_qr.svg').status_code == 401
    with client.session_transaction() as sess:
        sess['password'] = 'secret'
    assert client.get('/api/lan_qr.svg').status_code == 200


# ---------------------------------------------------------------- templates / static wiring

def read(rel):
    return (PKG / rel).read_text(encoding='utf-8')


def test_settings_about_section_is_wired():
    html = read('templates/settings.html')
    assert '<a href="#about">' in html and 'id="about"' in html
    for asset in ('css/lan-qr.css', 'css/settings-about.css', 'js/lan-qr.js', 'js/settings-about.js'):
        assert '/static/' + asset in html
        assert (PKG / 'static' / asset).is_file()
    assert html.index('js/settings.js') < html.index('js/settings-about.js')
    link = re.search(r'<a[^>]+id="aboutReleaseLink"[^>]*>', html).group(0)
    assert 'target="_blank"' in link and 'rel="noopener noreferrer"' in link
    for element_id in ('aboutCheckBtn', 'aboutApplyBtn', 'aboutNotes', 'aboutPip', 'aboutQrMount',
                       'aboutDesktopPanel', 'aboutPickFolder', 'aboutShutdown', 'aboutAutostart',
                       'aboutChangelog', 'aboutChangelogToggle', 'aboutSourcePanel', 'aboutAutoCheck',
                       'aboutActiveFeed', 'aboutFeedInput', 'aboutFeedSave', 'aboutFeedReset',
                       'aboutReleaseUrl', 'aboutDownloadUrl', 'aboutShaBadge', 'aboutPublished'):
        assert 'id="{}"'.format(element_id) in html
    for anchor in re.findall(r'<a[^>]+target="_blank"[^>]*>', html):
        assert 'rel="noopener noreferrer"' in anchor
    assert '仅填写可信 HTTPS 镜像源；安装包与 SHA-256 校验和均来自该源。' in html


def test_settings_about_script_is_injection_safe():
    js = read('static/js/settings-about.js')
    # innerHTML only ever receives our own icon markup, never server data
    for rhs in re.findall(r'innerHTML\s*=\s*([^;\n]+)', js):
        assert re.match(r"(ico\(|checkMarkup|applyMarkup)", rhs.strip()), rhs
    assert "'/api/update/check' + (force ? '?force=1' : '')" in js
    assert "'/api/update/status'" in js and "'/api/update/apply'" in js
    assert "'/api/update/settings'" in js
    assert 'RESTART_TIMEOUT_MS = 90000' in js
    for endpoint in ('pick-folder', 'open-path', 'shutdown', 'status', 'config'):
        assert "'/api/desktop/{}'".format(endpoint) in js
    css = read('static/css/settings-about.css')
    assert 'white-space: pre-wrap' in css
    assert not re.search(r'#[0-9a-fA-F]{3,8}\b', css), 'theme colours must come from CSS variables'


CHANGELOG_NODE_SCRIPT = r"""
const vm = require('vm'), fs = require('fs'), assert = require('assert');
class Node_ { constructor(tag){ this.tagName = tag; this.childNodes = []; this.attrs = {}; this.className = '';
  this.hidden = false; this.style = {}; this.dataset = {}; this.disabled = false; this.value = '';
  this.classList = { toggle(){}, add(){}, remove(){}, contains(){ return false; } }; }
  appendChild(n){ this.childNodes.push(n); return n; } append(...n){ n.forEach(x => this.appendChild(x)); }
  set textContent(v){ this.childNodes = v === '' ? [] : [{ nodeType: 3, data: String(v) }]; }
  get textContent(){ return this.childNodes.map(c => c.nodeType === 3 ? c.data : c.textContent).join(''); }
  set innerHTML(v){ this._html = v; } get innerHTML(){ return this._html || ''; }
  get lastChild(){ return this.childNodes[this.childNodes.length - 1] || null; }
  setAttribute(k, v){ this.attrs[k] = String(v); } getAttribute(k){ return this.attrs[k] || null; }
  removeAttribute(k){ delete this.attrs[k]; } addEventListener(){} focus(){}
  querySelector(){ return new Node_('stub'); } querySelectorAll(){ return []; }
  getBoundingClientRect(){ return { width: 0, height: 0, top: 0 }; } }
const byId = new Map();
const document = { createElement: t => new Node_(t.toUpperCase()), createTextNode: d => ({ nodeType: 3, data: d }),
  getElementById: id => { if (!byId.has(id)) byId.set(id, new Node_('DIV')); return byId.get(id); },
  querySelectorAll: () => [], activeElement: null };
const window = { location: { hostname: '192.0.2.10', href: 'http://192.0.2.10:8080/settings' }, icon: () => '' };
const context = { window, document, URL, setTimeout: () => 0, clearTimeout(){}, setInterval: () => 0,
  clearInterval(){}, fetch: () => new Promise(() => {}), console };
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const host = new Node_('DIV');
const md = ['## 新功能', '- 支持 `扫码` **连接**', '  - nested', '<script>alert(1)</script>',
  '<img src=x onerror=alert(2)>', '[bad](javascript:alert(3)) [ok](https://example.com/x)', '```', '<b>raw</b>', '```'].join('\n');
const lines = window.JmvAboutChangelog.render(host, md);
const tags = []; const links = [];
(function walk(n){ (n.childNodes || []).forEach(c => { if (c.tagName) { tags.push(c.tagName); if (c.tagName === 'A') links.push(c); walk(c); } }); })(host);
assert.deepStrictEqual([...new Set(tags)].sort(), ['A', 'BR', 'CODE', 'H5', 'LI', 'P', 'PRE', 'STRONG', 'UL'].filter(t => tags.includes(t)).sort());
assert(!tags.includes('SCRIPT') && !tags.includes('IMG') && !tags.includes('B'));
assert.strictEqual(links.length, 1);
assert.strictEqual(links[0].href, 'https://example.com/x');
assert.strictEqual(links[0].rel, 'noopener noreferrer');
const text = host.textContent;
assert(text.includes('<script>alert(1)</script>') && text.includes('<b>raw</b>') && text.includes('bad'));
assert(!text.includes('javascript:'));
assert(lines >= 6);
console.log('ok');
"""


def test_changelog_renderer_builds_dom_without_html_injection():
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    source = PKG / 'static' / 'js' / 'settings-about.js'
    result = subprocess.run([node, '-e', CHANGELOG_NODE_SCRIPT, str(source)], capture_output=True,
                            text=True, encoding='utf-8', stdin=subprocess.DEVNULL, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'ok'


def test_lan_qr_assets_keep_scannable_plate_and_rebuild_svg():
    css = read('static/css/lan-qr.css')
    for line in css.splitlines():
        if re.search(r'#[0-9a-fA-F]{3,8}\b', line):
            assert line.strip().startswith('--qr-'), line
    assert ':root[data-theme="dark"]' in css and 'prefers-color-scheme: dark' in css
    assert 'max-height: calc(100dvh - 24px)' in css and 'overflow-y: auto' in css
    assert 'width: 36px; height: 36px;' in css
    js = read('static/js/lan-qr.js')
    assert "new DOMParser().parseFromString(text, 'image/svg+xml')" in js
    assert 'createElementNS(SVG_NS' in js
    assert '手机连同一 Wi-Fi 扫码直达' in js and '复制地址' in js


def test_index_topbar_and_mobile_menu_use_lan_qr():
    html = read('templates/index.html')
    assert "'http://{{ data.lan_ip" not in html, 'scheme must follow window.location.protocol'
    pill = re.search(r'<button[^>]+class="addr-pill"[^>]*>', html).group(0)
    assert 'id="addrPill"' in pill and 'aria-haspopup="dialog"' in pill and 'onclick' not in pill
    assert 'id="mobileLanQrBtn"' in html and '手机扫码访问' in html
    assert html.index('js/lan-qr.js') < html.index('js/index-page.js')
    page = read('static/js/index-page.js')
    assert "getElementById('addrPill')" in page and 'JmvLanQr.toggle(pill)' in page
    assert "getElementById('mobileLanQrBtn')" in page


def test_icons_and_sidebar_update_dot():
    app_js = read('static/js/app.js')
    for name in ('qrcode', 'info', 'power', 'externalLink'):
        assert re.search(r'^\s+{}: \'<svg '.format(name), app_js, re.M), name
    shell = read('static/js/app-shell.js')
    assert 'class="update-dot"' in shell and 'applyUpdateHint(data)' in shell
    assert '本地看本 · v${version} → v${update.latest}' in shell
    assert "badge.removeAttribute('title')" in shell
    assert "classList.toggle('has-update', available)" in shell
    app_css = read('static/css/app.css')
    assert '.has-update .nav-ico .update-dot { display: block; }' in app_css


ABOUT_FLOWS_NODE_SCRIPT = r"""
const vm = require('vm'), fs = require('fs'), assert = require('assert');
class Node_ {
  constructor(tag, id){
    this.tagName = tag; this.id = id || ''; this.childNodes = []; this.attrs = {};
    this.className = ''; this.hidden = false; this.style = {}; this.dataset = {};
    this.disabled = false; this.value = ''; this.open = false; this._listeners = {};
    this.parentNode = { hidden: false };
    const classes = new Set();
    this.classList = {
      toggle(c, force){ const on = force === undefined ? !classes.has(c) : Boolean(force);
        if (on) classes.add(c); else classes.delete(c); return on; },
      add(c){ classes.add(c); }, remove(c){ classes.delete(c); }, contains(c){ return classes.has(c); }
    };
  }
  appendChild(n){ if (n && typeof n === 'object') n.parentNode = this; this.childNodes.push(n); return n; }
  append(...n){ n.forEach(x => this.appendChild(x)); }
  set textContent(v){ this.childNodes = v === '' ? [] : [{ nodeType: 3, data: String(v) }]; }
  get textContent(){ return this.childNodes.map(c => c.nodeType === 3 ? c.data : c.textContent).join(''); }
  set innerHTML(v){ this._html = v; } get innerHTML(){ return this._html || ''; }
  get lastChild(){ return this.childNodes[this.childNodes.length - 1] || null; }
  set title(v){ if (v === undefined) delete this.attrs.title; else this.attrs.title = String(v); }
  get title(){ return this.attrs.title || ''; }
  setAttribute(k, v){ this.attrs[k] = String(v); }
  getAttribute(k){ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }
  removeAttribute(k){ delete this.attrs[k]; }
  addEventListener(type, fn){ (this._listeners[type] ||= []).push(fn); }
  click(){ (this._listeners.click || []).forEach(fn => fn.call(this, { preventDefault(){}, isComposing: false })); }
  focus(){}
  querySelector(){ return new Node_('SPAN'); }
  querySelectorAll(){ return []; }
  getBoundingClientRect(){ return { width: 10, height: 10, top: 0 }; }
}

async function flush(n = 8){ for (let i = 0; i < n; i++) await Promise.resolve(); }

(async () => {
  // 1) app-shell.js: applyUpdateHint restores version badge & clears title when update clears
  const badge = new Node_('SMALL', 'app-version-badge');
  const navItem = new Node_('A');
  const shellCtx = {
    window: { location: { pathname: '/login' } },
    document: {
      getElementById: id => id === 'app-version-badge' ? badge : null,
      querySelectorAll: sel => sel === '[data-nav-key="settings"]' ? [navItem] : [],
      querySelector: () => null,
      documentElement: new Node_('HTML'),
      body: new Node_('BODY'),
    },
    icon: () => '<svg/>',
    applyAppearance(){},
    requestAnimationFrame: () => 0,
    cancelAnimationFrame(){},
    setTimeout: () => 0,
    fetch: async () => ({ ok: true, json: async () => ({}) }),
    console,
  };
  vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), shellCtx);
  shellCtx.window.applyUpdateHint({ version: '0.4.0', update: { available: true, latest: '0.4.1' } });
  assert.strictEqual(badge.textContent, '本地看本 · v0.4.0 → v0.4.1');
  assert(badge.getAttribute('title').includes('v0.4.1'));
  assert(navItem.classList.contains('has-update'));
  shellCtx.window.applyUpdateHint({ update: { available: false, latest: '0.4.0' } });
  assert.strictEqual(badge.textContent, '本地看本 · v0.4.0');
  assert.strictEqual(badge.getAttribute('title'), null);
  assert(!navItem.classList.contains('has-update'));
  assert.strictEqual(navItem.getAttribute('title'), '设置');

  // 2) settings-about.js: pendingRecheck, non-Windows folder prompt, remote empty-cache toast, relaunch_manual
  const byId = new Map();
  const getEl = id => { if (!byId.has(id)) byId.set(id, new Node_('DIV', id)); return byId.get(id); };
  const toasts = [];
  const calls = [];
  let holdCheck = null;
  let checkSeq = 0;
  let desktopStatus = {
    desktop: true, pick_folder_supported: false, autostart_supported: false,
    root: '/comics/old', port: 8080, preferred_port: 8080, open_browser: false, autostart: false
  };
  let remoteForbidden = false;
  let nextCheckPayload = {
    current: '0.4.0', latest: '0.4.0', available: false, kind: 'frozen', can_apply: false,
    checked_at: '2026-12-23T10:00:00Z', notes: '', html_url: 'https://example.com/releases'
  };
  let applyPayload = { state: 'downloading', version: '0.4.1', relaunch_manual: true, message: '请用原命令重启 jms' };
  let statusPayload = { state: 'applying', version: '0.4.1', relaunch_manual: true, message: '请用原命令重启 jms' };
  let promptArgs = null;
  const scheduled = [];

  const windowObj = {
    location: { hostname: '127.0.0.1', href: 'http://127.0.0.1:8080/settings' },
    icon: () => '<svg/>',
    toast: (msg, type) => toasts.push({ msg, type }),
    confirm: () => true,
    JmvModal: {
      confirm: async opts => { calls.push({ modal: 'confirm', desc: opts.description }); return true; },
      prompt: opts => { promptArgs = opts; return Promise.resolve(opts.defaultValue); },
    },
  };
  const aboutCtx = {
    window: windowObj,
    document: {
      createElement: t => new Node_(t.toUpperCase()),
      createTextNode: d => ({ nodeType: 3, data: d }),
      getElementById: getEl,
      querySelectorAll: () => [],
      activeElement: null,
    },
    URL,
    setTimeout: (fn) => { scheduled.push(fn); return scheduled.length; },
    clearTimeout(){},
    setInterval: () => 0,
    clearInterval(){},
    fetch: async (url, init) => {
      const method = (init && init.method) || 'GET';
      calls.push({ method, url, body: init && init.body ? JSON.parse(init.body) : null });
      if (url === '/api/info') {
        return { ok: true, status: 200, json: async () => ({ version: '0.4.0', mode: 'setup', desktop: false }) };
      }
      if (url === '/api/desktop/status') {
        if (remoteForbidden) return { ok: false, status: 403, json: async () => ({ error: 'loopback only' }) };
        return { ok: true, status: 200, json: async () => desktopStatus };
      }
      if (url.startsWith('/api/update/check')) {
        checkSeq++;
        if (holdCheck) { const wait = holdCheck; holdCheck = null; await wait; }
        return { ok: true, status: 200, json: async () => Object.assign({}, nextCheckPayload, { seq: checkSeq }) };
      }
      if (url === '/api/update/settings' && method === 'GET') {
        return { ok: true, status: 200, json: async () => ({
          auto_check: true, custom_feed_url: '', active_feed_url: 'https://example.com/feed.json',
          default_feed_url: 'https://example.com/feed.json', env_override: false, editable: true
        }) };
      }
      if (url === '/api/update/settings' && method === 'PUT') {
        const b = JSON.parse(init.body);
        return { ok: true, status: 200, json: async () => ({
          ok: true, auto_check: true, custom_feed_url: b.custom_feed_url || '',
          active_feed_url: b.custom_feed_url || 'https://example.com/feed.json',
          default_feed_url: 'https://example.com/feed.json', env_override: false, editable: true
        }) };
      }
      if (url === '/api/update/status') {
        return { ok: true, status: 200, json: async () => statusPayload };
      }
      if (url === '/api/update/apply') {
        return { ok: true, status: 202, json: async () => applyPayload };
      }
      if (url === '/api/desktop/config' && method === 'PUT') {
        return { ok: true, status: 200, json: async () => ({ ok: true, restart: true }) };
      }
      if (url === '/api/desktop/pick-folder') {
        return { ok: false, status: 409, json: async () => ({ ok: false, error: 'unsupported' }) };
      }
      throw new Error('unexpected ' + method + ' ' + url);
    },
    console,
  };
  statusPayload = { state: 'idle' };
  vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), aboutCtx);
  await flush(16);

  // (a) [Codex FIX-4]: saving custom_feed_url while a check is in-flight queues pendingRecheck
  let releaseCheck;
  holdCheck = new Promise(r => { releaseCheck = r; });
  getEl('aboutCheckBtn').click(); // starts in-flight force check #1
  await flush(4);
  getEl('aboutFeedInput').value = 'https://mirror.example.com/latest.json';
  getEl('aboutFeedSave').click(); // saves feed while checking === true -> marks pendingRecheck
  await flush(8);
  const checksBeforeRelease = calls.filter(c => c.url.startsWith('/api/update/check?force=1')).length;
  assert.strictEqual(checksBeforeRelease, 1, 'second check waits until first finishes');
  releaseCheck();
  await flush(20);
  const checksAfterRelease = calls.filter(c => c.url.startsWith('/api/update/check?force=1')).length;
  assert.strictEqual(checksAfterRelease, 2, 'queued pendingRecheck fired immediately after in-flight check finished');

  // (b) [Codex FIX-8]: pick_folder_supported === false prompts for path and calls PUT /api/desktop/config
  const pickCallsBefore = calls.filter(c => c.url === '/api/desktop/pick-folder').length;
  getEl('aboutPickFolder').click();
  await flush(6);
  assert.strictEqual(calls.filter(c => c.url === '/api/desktop/pick-folder').length, pickCallsBefore, 'no 409 pick-folder call');
  assert(promptArgs && promptArgs.defaultValue === '/comics/old');
  await promptArgs.onConfirm('/comics/new');
  await flush(8);
  assert(calls.some(c => c.url === '/api/desktop/config' && c.method === 'PUT' && c.body.root === '/comics/new'));

  // (c) [Codex FIX-9]: remote client with empty cache (checked_at: null) never toasts "已是最新版本"
  remoteForbidden = true;
  // simulate remote status refresh -> state.loopback = false
  scheduled.splice(0).forEach(fn => fn());
  await flush(12);
  toasts.length = 0;
  nextCheckPayload = {
    current: '0.4.0', latest: null, available: false, kind: 'setup', can_apply: false,
    checked_at: null, notes: '', html_url: 'https://example.com/releases'
  };
  getEl('aboutCheckBtn').click();
  await flush(12);
  assert(!toasts.some(t => t.msg.includes('已是最新')), 'must not toast up-to-date when checked_at is null');
  assert(toasts.some(t => t.msg.includes('尚未检查更新')), 'toasts uncached notice instead');

  // (d) [Codex BLOCKER-5]: setup CLI web update with relaunch_manual shows manual restart notice instead of polling /api/info
  remoteForbidden = false;
  desktopStatus = { desktop: false, pick_folder_supported: true, autostart_supported: false, root: '/comics', port: 8080 };
  // reload desktop status -> state.loopback = true, state.desktop.desktop = false
  await promptArgs.onConfirm('/comics');
  scheduled.splice(0).forEach(fn => fn());
  await flush(12);
  nextCheckPayload = {
    current: '0.4.0', latest: '0.4.1', available: true, kind: 'setup', can_apply: true,
    checked_at: '2026-12-23T10:00:00Z', notes: '## Fix', html_url: 'https://example.com/releases'
  };
  getEl('aboutCheckBtn').click();
  await flush(12);
  statusPayload = { state: 'applying', version: '0.4.1', relaunch_manual: true, message: '请用原命令重启 jms' };
  const infoCallsBefore = calls.filter(c => c.url === '/api/info').length;
  scheduled.length = 0;
  getEl('aboutApplyBtn').click();
  await flush(12);
  // run the pollApplyStatus timer
  scheduled.splice(0).forEach(fn => fn());
  await flush(12);
  assert.strictEqual(getEl('aboutUpdateBadge').textContent, '请手动重启');
  assert.strictEqual(getEl('aboutUpdateStatus').textContent, '请用原命令重启 jms');
  assert.strictEqual(calls.filter(c => c.url === '/api/info').length, infoCallsBefore, 'did not enter waitForRestart polling');
  console.log('ok');
})().catch(err => { console.error(err); process.exit(1); });
"""


def test_about_and_shell_cr_fix_flows():
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    shell_js = PKG / 'static' / 'js' / 'app-shell.js'
    about_js = PKG / 'static' / 'js' / 'settings-about.js'
    result = subprocess.run([node, '-e', ABOUT_FLOWS_NODE_SCRIPT, str(shell_js), str(about_js)],
                            capture_output=True, text=True, encoding='utf-8',
                            stdin=subprocess.DEVNULL, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'ok'


def test_templates_use_server_addr_and_lan_url_without_port_80_hardcode():
    index_html = read('templates/index.html')
    assert '{{ data.lan_ip }}:{{ data.port }}' not in index_html
    assert '{{ data.server_addr }}' in index_html

    spa_html = read('templates/index_spa.html')
    assert '{{ data.lan_ip }}:{{ data.port }}' not in spa_html
    assert '{{ data.lan_url }}' in spa_html
    assert '{{ data.server_addr }}' in spa_html


def test_settings_double_paged_and_opds_loading_error_state():
    settings_html = read('templates/settings.html')
    assert 'settings-segment-three settings-segment-feature" id="readerModeSegment"' in settings_html
    assert 'id="doubleStyleSegment"' in settings_html
    assert 'data-value="double_paged"' in settings_html
    assert 'data-reader-panel="double"' in settings_html
    assert 'data-reader-panel="double_paged"' not in settings_html
    assert 'id="autoTrimMargin"' in settings_html
    assert 'id="btPagerMode"' in settings_html
    assert 'id="btPagerReverse"' in settings_html
    assert 'id="preloadCountSegment"' in settings_html
    assert 'settings-gamepad-note' in settings_html
    assert 'id="aboutOpdsPanel" data-enabled="loading"' in settings_html
    assert 'id="aboutOpdsDetails" hidden' in settings_html
    assert 'id="aboutOpdsBadge">加载中…<' in settings_html
    assert 'id="aboutOpdsError"' in settings_html

    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')

    script = r"""
const vm = require('vm'), fs = require('fs'), assert = require('assert');
class Node_ {
  constructor(tag, id){
    this.tagName = tag; this.id = id || ''; this.childNodes = []; this.attrs = {};
    this.hidden = false; this.disabled = false; this.value = ''; this.dataset = {};
    this.style = {}; this.className = ''; this.open = false; this._listeners = {};
    this.parentNode = { hidden: false };
    const classes = new Set();
    this.classList = {
      toggle(c, f){ const on = f === undefined ? !classes.has(c) : Boolean(f); if (on) classes.add(c); else classes.delete(c); return on; },
      add(c){ classes.add(c); }, remove(c){ classes.delete(c); }, contains(c){ return classes.has(c); }
    };
  }
  appendChild(n){ if (n && typeof n === 'object') n.parentNode = this; this.childNodes.push(n); return n; }
  append(...n){ n.forEach(x => this.appendChild(x)); }
  set textContent(v){ this._text = String(v); }
  get textContent(){ return this._text || ''; }
  set innerHTML(v){ this._html = v; }
  get innerHTML(){ return this._html || ''; }
  setAttribute(k, v){ this.attrs[k] = String(v); }
  getAttribute(k){ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }
  removeAttribute(k){ delete this.attrs[k]; }
  addEventListener(t, fn){ (this._listeners[t] ||= []).push(fn); }
  focus(){}
  querySelector(){ return new Node_('SPAN'); }
  querySelectorAll(){ return []; }
  getBoundingClientRect(){ return { width: 10, height: 10, top: 0 }; }
}
async function runOpdsCase(opdsResp) {
  const byId = new Map();
  const getEl = id => { if (!byId.has(id)) byId.set(id, new Node_('DIV', id)); return byId.get(id); };
  getEl('aboutOpdsError').hidden = true;
  getEl('aboutOpdsDetails').hidden = true;
  const aboutCtx = {
    window: { location: { hostname: '127.0.0.1', href: 'http://127.0.0.1/settings', origin: 'http://127.0.0.1' }, icon: () => '<svg/>', toast() {} },
    document: { getElementById: getEl, querySelectorAll: () => [], createElement: t => new Node_(t.toUpperCase()), activeElement: null },
    URL, setTimeout: () => 0, clearTimeout(){}, setInterval: () => 0, clearInterval(){}, console,
    fetch: async (url) => {
      if (url === '/api/opds/config') return opdsResp;
      if (url === '/api/info') return { ok: true, status: 200, json: async () => ({ version: '0.5.0', mode: 'setup', desktop: false }) };
      return { ok: true, status: 200, json: async () => ({}) };
    },
  };
  vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), aboutCtx);
  for (let i = 0; i < 16; i++) await Promise.resolve();
  return getEl;
}
(async () => {
  // 1) Error state collapses details and shows alert
  const errEl = await runOpdsCase({ ok: false, status: 500, json: async () => ({ error: 'OPDS 配置损坏' }) });
  assert.strictEqual(errEl('aboutOpdsPanel').getAttribute('data-enabled'), 'error');
  assert.strictEqual(errEl('aboutOpdsBadge').textContent, '加载失败');
  assert.strictEqual(errEl('aboutOpdsBadge').classList.contains('is-active'), false);
  assert.strictEqual(errEl('aboutOpdsEnabled').getAttribute('aria-checked'), 'false');
  assert.strictEqual(errEl('aboutOpdsEnabled').disabled, true);
  assert.strictEqual(errEl('aboutOpdsDetails').hidden, true);
  assert.strictEqual(errEl('aboutOpdsCopy').disabled, true);
  assert.strictEqual(errEl('aboutOpdsError').hidden, false);
  assert.ok(errEl('aboutOpdsError').textContent.includes('OPDS 配置损坏'));

  // 2) Disabled OPDS collapses URL box and tips
  const offEl = await runOpdsCase({ ok: true, status: 200, json: async () => ({ enabled: false, editable: true, opds_url: 'http://127.0.0.1/opds', requires_password: false }) });
  assert.strictEqual(offEl('aboutOpdsPanel').getAttribute('data-enabled'), 'false');
  assert.strictEqual(offEl('aboutOpdsDetails').hidden, true);
  assert.strictEqual(offEl('aboutOpdsCopy').disabled, true);

  // 3) Enabled OPDS expands URL box and tips
  const onEl = await runOpdsCase({ ok: true, status: 200, json: async () => ({ enabled: true, editable: true, opds_url: 'http://127.0.0.1/opds', requires_password: false }) });
  assert.strictEqual(onEl('aboutOpdsPanel').getAttribute('data-enabled'), 'true');
  assert.strictEqual(onEl('aboutOpdsDetails').hidden, false);
  assert.strictEqual(onEl('aboutOpdsCopy').disabled, false);

  console.log('ok');
})().catch(e => { console.error(e); process.exit(1); });
"""
    about_js = PKG / 'static' / 'js' / 'settings-about.js'
    result = subprocess.run([node, '-e', script, str(about_js)],
                            capture_output=True, text=True, encoding='utf-8',
                            stdin=subprocess.DEVNULL, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'ok'
