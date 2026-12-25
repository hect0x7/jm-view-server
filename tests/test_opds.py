"""Tests for read-only OPDS 1.2 + OPDS-PSE catalog, auth, CBZ streaming, and settings API."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from urllib.parse import quote
import xml.etree.ElementTree as ET
import zipfile

from PIL import Image

from jm_view_server import runtime
from jm_view_server.app import JmServer
from jm_view_server.opds import (
    ATOM_NS,
    CBZ_MIME_TYPE,
    DCTERMS_NS,
    OPDS_ACQ_TYPE,
    OPDS_NAV_TYPE,
    OPENSEARCH_NS,
    PSE_NS,
    REL_ACQUISITION,
    REL_IMAGE,
    REL_PSE_STREAM,
    REL_THUMBNAIL,
    load_opds_settings,
    opds_settings_path,
    save_opds_settings,
)
from jm_view_server.routes.opds import OpdsRoutesMixin, register_opds_routes


ATOM = {'a': ATOM_NS, 'pse': PSE_NS, 'dc': DCTERMS_NS}
TEST_LAN_HOST = '192.0.2.42'


def _make_png_bytes(color: tuple[int, int, int], size: tuple[int, int] = (24, 32)) -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', size, color=color).save(buf, format='PNG')
    return buf.getvalue()


def _write_png(path: Path, color: tuple[int, int, int]) -> bytes:
    data = _make_png_bytes(color)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def _basic_auth_header(username: str, password: str) -> dict[str, str]:
    token = base64.b64encode(f'{username}:{password}'.encode('utf-8')).decode('ascii')
    return {'Authorization': f'Basic {token}'}


def _make_cbz(path: Path, files: dict[str, bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_STORED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def _make_encrypted_flag_zip(path: Path) -> None:
    """生成一个带有加密标志位 (flag_bits & 0x1) 的 ZIP 文件，用于测试安全跳过与 423 拦截。"""
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_STORED) as zf:
        zf.writestr('001.png', _make_png_bytes((10, 20, 30)))
    data = bytearray(raw.getvalue())
    # Local file header general purpose bit flag (offset 6..8)
    data[6] |= 0x01
    # Central directory header general purpose bit flag
    cd_offset = data.find(b'PK\x01\x02')
    assert cd_offset != -1
    data[cd_offset + 8] |= 0x01
    path.write_bytes(bytes(data))


def _create_opds_server(
    tmp_path: Path,
    *,
    password: str = '',
    ip_whitelist=None,
    use_mixin_subclass: bool = False,
) -> JmServer:
    shared = tmp_path / 'library'
    shared.mkdir(parents=True, exist_ok=True)
    if use_mixin_subclass:
        class OpdsEnabledServer(OpdsRoutesMixin, JmServer):
            pass

        srv = OpdsEnabledServer(str(shared), password, ip_whitelist=ip_whitelist, host='0.0.0.0', port=8080)
    else:
        srv = JmServer(str(shared), password, ip_whitelist=ip_whitelist, host='0.0.0.0', port=8080)
    srv.register_routes()
    register_opds_routes(srv.app, srv)
    # 再次调用验证幂等性
    register_opds_routes(srv.app, srv)
    srv.app.testing = True
    return srv


def _parse_feed(resp) -> ET.Element:
    assert resp.status_code == 200
    return ET.fromstring(resp.get_data())


def test_opds_root_navigation_and_opensearch(tmp_path):
    srv = _create_opds_server(tmp_path, use_mixin_subclass=True)
    client = srv.app.test_client()

    resp = client.get('/opds')
    assert resp.status_code == 200
    assert 'application/atom+xml' in resp.content_type
    assert 'kind=navigation' in resp.content_type

    root = ET.fromstring(resp.get_data())
    assert root.tag == f'{{{ATOM_NS}}}feed'
    assert root.findtext('a:title', namespaces=ATOM) == 'jm-view-server'

    links = {(el.attrib.get('rel'), el.attrib.get('href')) for el in root.findall('a:link', ATOM)}
    assert ('self', '/opds') in links
    assert ('start', '/opds') in links
    assert ('search', '/opds/opensearch.xml') in links

    entries = root.findall('a:entry', ATOM)
    titles = [e.findtext('a:title', namespaces=ATOM) for e in entries]
    assert '默认书库目录' in titles
    assert '已收藏目录' not in titles
    assert '本地磁盘' not in titles

    # OpenSearch descriptor
    os_resp = client.get('/opds/opensearch.xml')
    assert os_resp.status_code == 200
    assert 'application/opensearchdescription+xml' in os_resp.content_type
    os_root = ET.fromstring(os_resp.get_data())
    assert os_root.tag == f'{{{OPENSEARCH_NS}}}OpenSearchDescription'
    url_el = os_root.find(f'{{{OPENSEARCH_NS}}}Url')
    assert url_el is not None
    assert url_el.attrib['template'] == '/opds/search?q={searchTerms}'
    assert url_el.attrib['type'] == OPDS_ACQ_TYPE


def test_opds_root_shows_bookmarks_and_optional_drives(tmp_path):
    srv = _create_opds_server(tmp_path)
    lib = Path(srv.file_manager.default_path)
    book = lib / 'BookFav'
    _write_png(book / '001.png', (200, 100, 50))

    # 写入同步收藏目录
    srv.sync_manager.patch_state([{
        'key': f'bookmark:{book}',
        'value': {'path': str(book), 'timestamp': '2026-01-02T03:04:05Z'},
        'base_revision': 0,
    }])

    client = srv.app.test_client()
    root = _parse_feed(client.get('/opds'))
    titles = [e.findtext('a:title', namespaces=ATOM) for e in root.findall('a:entry', ATOM)]
    assert '已收藏目录' in titles
    assert '本地磁盘' not in titles

    # /opds/drives 关闭时返回 404
    assert client.get('/opds/drives').status_code == 404

    # /opds/bookmarks 列出收藏的书
    bm_feed = _parse_feed(client.get('/opds/bookmarks'))
    bm_titles = [e.findtext('a:title', namespaces=ATOM) for e in bm_feed.findall('a:entry', ATOM)]
    assert bm_titles == ['BookFav']

    # 开启本地磁盘入口
    save_opds_settings(expose_drives=True)
    root2 = _parse_feed(client.get('/opds'))
    titles2 = [e.findtext('a:title', namespaces=ATOM) for e in root2.findall('a:entry', ATOM)]
    assert '本地磁盘' in titles2
    drives_feed = _parse_feed(client.get('/opds/drives'))
    assert len(drives_feed.findall('a:entry', ATOM)) >= 1


def test_opds_browse_dirs_metadata_cbz_locked_and_corrupt(tmp_path):
    srv = _create_opds_server(tmp_path)
    lib = Path(srv.file_manager.default_path)

    # 1. 多章节目录（应输出 subsection）
    series = lib / 'Series_A'
    _write_png(series / 'Ch01' / '001.png', (10, 80, 120))
    _write_png(series / 'Ch02' / '001.png', (20, 90, 130))

    # 2. 单本散图目录 + meta_jm.json（应输出 acquisition + 元数据 + PSE）
    book = lib / '123456_raw_folder'
    _write_png(book / '1.png', (255, 0, 0))
    _write_png(book / '2.png', (0, 255, 0))
    _write_png(book / '10.png', (0, 0, 255))
    (book / 'meta_jm.json').write_text(
        json.dumps({
            'album_id': '123456',
            'name': '星际漫游录',
            'authors': ['作者甲', '作者乙'],
            'tags': ['科幻', '全彩'],
            'description': '一部关于星海的漫画。',
            'pub_date': '2025-05-01',
        }, ensure_ascii=False),
        encoding='utf-8',
    )

    # 3. 正常 CBZ 压缩包（含内嵌 ComicInfo.xml）
    cbz = lib / 'archive_book.cbz'
    comic_info = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<ComicInfo><Title>压缩包物语</Title><Writer>画师丙</Writer>'
        '<Tags>日常, 校园</Tags><Summary>CBZ 简介</Summary><Year>2024</Year></ComicInfo>'
    ).encode('utf-8')
    _make_cbz(cbz, {
        'ComicInfo.xml': comic_info,
        '01.png': _make_png_bytes((11, 22, 33)),
        '02.png': _make_png_bytes((44, 55, 66)),
    })

    # 4. 加密压缩包（未解锁 -> 不崩溃，带网页解锁提示）
    locked_zip = lib / 'secret_book.zip'
    _make_encrypted_flag_zip(locked_zip)

    # 5. 损坏的 CBZ（应跳过不崩溃）
    (lib / 'broken.cbz').write_bytes(b'not-a-valid-zip')

    client = srv.app.test_client()
    feed_resp = client.get(f'/opds/browse?path={quote(str(lib), safe="")}')
    assert 'kind=acquisition' in feed_resp.content_type
    feed = _parse_feed(feed_resp)

    entries_by_title = {
        e.findtext('a:title', namespaces=ATOM): e
        for e in feed.findall('a:entry', ATOM)
    }

    # 损坏包不出现
    assert 'broken' not in entries_by_title

    # 多章节目录 -> subsection
    series_el = entries_by_title['Series_A']
    sub_link = series_el.find("a:link[@rel='subsection']", ATOM)
    assert sub_link is not None
    assert sub_link.attrib['type'] == OPDS_NAV_TYPE
    assert series_el.find(f"a:link[@rel='{REL_THUMBNAIL}']", ATOM) is not None

    # 单本目录 -> acquisition + metadata + PSE
    book_el = entries_by_title['星际漫游录']
    authors = [a.findtext('a:name', namespaces=ATOM) for a in book_el.findall('a:author', ATOM)]
    tags = [c.attrib['term'] for c in book_el.findall('a:category', ATOM)]
    assert authors == ['作者甲', '作者乙']
    assert tags == ['科幻', '全彩']
    assert book_el.findtext('dc:issued', namespaces=ATOM) == '2025-05-01'
    assert '星海' in (book_el.findtext('a:summary', namespaces=ATOM) or '')
    assert '共 3 页' in (book_el.findtext('a:summary', namespaces=ATOM) or '')

    acq_link = book_el.find(f"a:link[@rel='{REL_ACQUISITION}']", ATOM)
    assert acq_link is not None
    assert acq_link.attrib['type'] == CBZ_MIME_TYPE
    assert acq_link.attrib['href'].startswith('/opds/download?path=')

    pse_link = book_el.find(f"a:link[@rel='{REL_PSE_STREAM}']", ATOM)
    assert pse_link is not None
    assert pse_link.attrib[f'{{{PSE_NS}}}count'] == '3'
    assert '{pageNumber}' in pse_link.attrib['href']

    cover_link = book_el.find(f"a:link[@rel='{REL_IMAGE}']", ATOM)
    assert cover_link is not None
    assert cover_link.attrib['href'].startswith('/opds/thumb?path=')

    # CBZ 压缩包 -> 内嵌 ComicInfo.xml + PSE
    cbz_el = entries_by_title['压缩包物语']
    cbz_pse = cbz_el.find(f"a:link[@rel='{REL_PSE_STREAM}']", ATOM)
    assert cbz_pse is not None
    assert cbz_pse.attrib[f'{{{PSE_NS}}}count'] == '2'
    assert [c.attrib['term'] for c in cbz_el.findall('a:category', ATOM)] == ['日常', '校园']

    # 加密压缩包 -> 不崩溃、标注网页解锁提示、不提供无效 PSE
    locked_el = entries_by_title['secret_book']
    assert '网页端' in (locked_el.findtext('a:summary', namespaces=ATOM) or '')
    assert locked_el.find(f"a:link[@rel='{REL_PSE_STREAM}']", ATOM) is None
    assert locked_el.find(f"a:link[@rel='{REL_ACQUISITION}']", ATOM) is None

    # 直接访问加密包的下载/逐页/缩略图返回 423
    q_locked = quote(str(locked_zip), safe='')
    assert client.get(f'/opds/page?path={q_locked}&page=0').status_code == 423
    assert client.get(f'/opds/download?path={q_locked}').status_code == 423
    assert client.get(f'/opds/thumb?path={q_locked}').status_code == 423


def test_opds_pse_paging_dir_and_archive(tmp_path):
    srv = _create_opds_server(tmp_path)
    lib = Path(srv.file_manager.default_path)
    book = lib / 'PagingBook'
    p0 = _write_png(book / '1.png', (255, 0, 0))
    p1 = _write_png(book / '2.png', (0, 255, 0))
    p2 = _write_png(book / '10.png', (0, 0, 255))

    cbz = lib / 'PagingArchive.cbz'
    a0 = _make_png_bytes((100, 0, 0))
    a1 = _make_png_bytes((0, 100, 0))
    _make_cbz(cbz, {'page_1.png': a0, 'page_2.png': a1})

    client = srv.app.test_client()
    q_book = quote(str(book), safe='')

    # 规范 0-based (0..N-1) 自然排序 1.png, 2.png, 10.png
    assert client.get(f'/opds/page?path={q_book}&page=0').get_data() == p0
    assert client.get(f'/opds/page?path={q_book}&page=1').get_data() == p1
    assert client.get(f'/opds/page?path={q_book}&page=2').get_data() == p2

    # 默认模式下对 1-based 末页边界 page==N 安全兼容
    assert client.get(f'/opds/page?path={q_book}&page=3').get_data() == p2
    assert client.get(f'/opds/page?path={q_book}&page=4').status_code == 404
    assert client.get(f'/opds/page?path={q_book}&page=-1').status_code == 404

    # 显式 zero_based=true 严格 0..N-1
    assert client.get(f'/opds/page?path={q_book}&page=3&zero_based=true').status_code == 404

    # 显式 zero_based=false 严格 1..N
    assert client.get(f'/opds/page?path={q_book}&page=1&zero_based=false').get_data() == p0
    assert client.get(f'/opds/page?path={q_book}&page=3&zero_based=false').get_data() == p2
    assert client.get(f'/opds/page?path={q_book}&page=0&zero_based=false').status_code == 404

    # 压缩包逐页流式读取 + ETag 304
    q_cbz = quote(str(cbz), safe='')
    r0 = client.get(f'/opds/page?path={q_cbz}&page=0')
    assert r0.status_code == 200
    assert r0.get_data() == a0
    assert client.get(f'/opds/page?path={q_cbz}&page=1').get_data() == a1
    assert client.get(f'/opds/page?path={q_cbz}&page=0', headers={'If-None-Match': r0.headers['ETag']}).status_code == 304


def test_opds_cbz_download_dir_temp_fallback_and_archive(tmp_path):
    srv = _create_opds_server(tmp_path, use_mixin_subclass=True)
    lib = Path(srv.file_manager.default_path)

    book = lib / '测试漫画'
    p0 = _write_png(book / '001.png', (10, 20, 30))
    p1 = _write_png(book / '002.png', (40, 50, 60))
    (book / 'meta_jm.json').write_text('{"name":"测试漫画"}', encoding='utf-8')

    raw_cbz = lib / 'existing.cbz'
    _make_cbz(raw_cbz, {'a.png': _make_png_bytes((70, 80, 90))})

    client = srv.app.test_client()

    # 1. 散图目录 -> 内存打包 CBZ
    r_mem = client.get(f'/opds/download?path={quote(str(book), safe="")}')
    assert r_mem.status_code == 200
    assert r_mem.mimetype == CBZ_MIME_TYPE
    assert "filename*=UTF-8''" in r_mem.headers['Content-Disposition']
    with zipfile.ZipFile(io.BytesIO(r_mem.get_data()), 'r') as zf:
        assert zf.namelist() == ['001.png', '002.png', 'meta_jm.json']
        assert zf.read('001.png') == p0
        assert zf.read('002.png') == p1

    # 2. 大目录临时文件分支
    srv.OPDS_CBZ_MEMORY_THRESHOLD = 1
    r_tmp = client.get(f'/opds/download?path={quote(str(book), safe="")}')
    assert r_tmp.status_code == 200
    assert r_tmp.mimetype == CBZ_MIME_TYPE
    with zipfile.ZipFile(io.BytesIO(r_tmp.get_data()), 'r') as zf:
        assert zf.namelist() == ['001.png', '002.png', 'meta_jm.json']

    # 3. 已有压缩包 -> 直接流式返回原包
    r_arc = client.get(f'/opds/download?path={quote(str(raw_cbz), safe="")}')
    assert r_arc.status_code == 200
    assert r_arc.mimetype == CBZ_MIME_TYPE
    assert r_arc.get_data() == raw_cbz.read_bytes()


def test_opds_search_root_and_one_level_subdir(tmp_path):
    srv = _create_opds_server(tmp_path)
    lib = Path(srv.file_manager.default_path)

    # 根目录单本（按标签与作者搜索）
    b1 = lib / 'DirAlpha'
    _write_png(b1 / '01.png', (1, 2, 3))
    (b1 / 'meta_jm.json').write_text(
        json.dumps({'name': '深海探秘', 'authors': ['海王星画师'], 'tags': ['冒险', '海底']}, ensure_ascii=False),
        encoding='utf-8',
    )

    # 一层子目录内的章节本子
    b2 = lib / 'AuthorFolder' / 'Vol_01'
    _write_png(b2 / '01.png', (4, 5, 6))
    (b2 / 'meta_jm.json').write_text(
        json.dumps({'name': '雪山物语', 'authors': ['冰川作者'], 'tags': ['治愈', '冒险']}, ensure_ascii=False),
        encoding='utf-8',
    )

    # 一层子目录内的 CBZ
    _make_cbz(lib / 'AuthorFolder' / 'StarTrail.cbz', {'01.png': _make_png_bytes((7, 8, 9))})

    client = srv.app.test_client()

    # 按作者搜索
    f_author = _parse_feed(client.get(f'/opds/search?q={quote("海王星", safe="")}'))
    assert [e.findtext('a:title', namespaces=ATOM) for e in f_author.findall('a:entry', ATOM)] == ['深海探秘']

    # 按标签跨根目录与一层子目录搜索
    f_tag = _parse_feed(client.get(f'/opds/search?q={quote("冒险", safe="")}'))
    tag_titles = {e.findtext('a:title', namespaces=ATOM) for e in f_tag.findall('a:entry', ATOM)}
    assert tag_titles == {'深海探秘', '雪山物语'}

    # 按一层子目录内 CBZ 文件名搜索
    f_cbz = _parse_feed(client.get('/opds/search?q=startrail'))
    assert [e.findtext('a:title', namespaces=ATOM) for e in f_cbz.findall('a:entry', ATOM)] == ['StarTrail']

    # 空关键字返回空 Feed
    f_empty = _parse_feed(client.get('/opds/search?q='))
    assert f_empty.findall('a:entry', ATOM) == []


def test_opds_basic_auth_session_auth_and_ip_whitelist(tmp_path):
    srv = _create_opds_server(tmp_path, password='sec:ret密码')
    lib = Path(srv.file_manager.default_path)
    book = lib / 'AuthBook'
    img_bytes = _write_png(book / '001.png', (99, 88, 77))

    client = srv.app.test_client()
    q_book = quote(str(book), safe='')

    # 未登录 + 无 Basic Auth -> 401 + WWW-Authenticate
    for url in (
        '/opds',
        f'/opds/browse?path={q_book}',
        '/opds/opensearch.xml',
        '/opds/search?q=Auth',
        f'/opds/page?path={q_book}&page=0',
        f'/opds/download?path={q_book}',
        f'/opds/thumb?path={q_book}',
    ):
        resp = client.get(url)
        assert resp.status_code == 401, url
        assert resp.headers.get('WWW-Authenticate') == 'Basic realm="jm-view-server OPDS"'

    # 错误密码 -> 401
    bad = client.get('/opds', headers=_basic_auth_header('reader', 'wrong'))
    assert bad.status_code == 401

    # 正确密码 + 任意用户名（甚至空用户名）-> 200
    assert client.get('/opds', headers=_basic_auth_header('any-user', 'sec:ret密码')).status_code == 200
    assert client.get('/opds', headers=_basic_auth_header('', 'sec:ret密码')).status_code == 200

    # Basic Auth 读取页面与缩略图
    page_resp = client.get(f'/opds/page?path={q_book}&page=0', headers=_basic_auth_header('ipad', 'sec:ret密码'))
    assert page_resp.status_code == 200
    assert page_resp.get_data() == img_bytes

    thumb_resp = client.get(f'/opds/thumb?path={q_book}', headers=_basic_auth_header('ipad', 'sec:ret密码'))
    assert thumb_resp.status_code == 200
    assert thumb_resp.mimetype.startswith('image/')

    # Session Cookie 登录同样放行
    with client.session_transaction() as sess:
        sess['password'] = 'sec:ret密码'
    assert client.get('/opds').status_code == 200

    # IP 白名单拦截返回 404
    wl_srv = _create_opds_server(tmp_path / 'wl', password='', ip_whitelist={'127.0.0.1'})
    wl_client = wl_srv.app.test_client()
    assert wl_client.get('/opds', environ_base={'REMOTE_ADDR': '192.0.2.99'}).status_code == 404
    assert wl_client.get('/opds', environ_base={'REMOTE_ADDR': '127.0.0.1'}).status_code == 200


def test_opds_protected_data_home_denied(tmp_path):
    srv = _create_opds_server(tmp_path)
    data_dir = runtime.data_home()
    data_dir.mkdir(parents=True, exist_ok=True)
    secret_img = data_dir / 'secret.png'
    _write_png(secret_img, (1, 1, 1))
    (data_dir / 'opds_settings.json').write_text('{"enabled": true}\n', encoding='utf-8')

    client = srv.app.test_client()
    q_dir = quote(str(data_dir), safe='')
    q_img = quote(str(secret_img), safe='')

    assert client.get(f'/opds/browse?path={q_dir}').status_code == 403
    assert client.get(f'/opds/download?path={q_dir}').status_code == 403
    assert client.get(f'/opds/page?path={q_dir}&page=0').status_code == 403
    assert client.get(f'/opds/thumb?path={q_img}').status_code == 403


def test_opds_config_toggle_loopback_and_disable_404(tmp_path, monkeypatch):
    srv = _create_opds_server(tmp_path, password='pw')
    monkeypatch.setattr(srv, 'get_display_host', lambda: TEST_LAN_HOST)
    client = srv.app.test_client()

    # 未登录访问配置 API 返回 401
    assert client.get('/api/opds/config').status_code == 401

    with client.session_transaction() as sess:
        sess['password'] = 'pw'

    # 默认启用，返回规范字段
    cfg_resp = client.get('/api/opds/config', environ_base={'REMOTE_ADDR': '127.0.0.1'})
    assert cfg_resp.status_code == 200
    cfg = cfg_resp.get_json()
    assert cfg['enabled'] is True
    assert cfg['requires_password'] is True
    assert cfg['editable'] is True
    assert cfg['opds_url'] == f'http://{TEST_LAN_HOST}:8080/opds'

    # 非本机不可修改（403）
    lan_cfg = client.get('/api/opds/config', environ_base={'REMOTE_ADDR': '192.0.2.88'}).get_json()
    assert lan_cfg['editable'] is False
    deny_post = client.post(
        '/api/opds/config',
        json={'enabled': False},
        environ_base={'REMOTE_ADDR': '192.0.2.88'},
    )
    assert deny_post.status_code == 403

    # 非布尔参数报 400
    bad_post = client.post(
        '/api/opds/config',
        json={'enabled': 'false'},
        environ_base={'REMOTE_ADDR': '127.0.0.1'},
    )
    assert bad_post.status_code == 400

    # 本机关掉 OPDS -> 持久化到 opds_settings.json 且所有 /opds* 返回 404
    off_resp = client.post(
        '/api/opds/config',
        json={'enabled': False},
        environ_base={'REMOTE_ADDR': '127.0.0.1'},
    )
    assert off_resp.status_code == 200
    assert off_resp.get_json()['enabled'] is False
    assert opds_settings_path().is_file()
    assert load_opds_settings()['enabled'] is False

    for url in ('/opds', '/opds/browse', '/opds/search?q=a', '/opds/opensearch.xml', '/opds/bookmarks'):
        r = client.get(url)
        assert r.status_code == 404, url

    # 本机重新开启 -> /opds 恢复 200
    on_resp = client.post(
        '/api/opds/config',
        json={'enabled': True},
        environ_base={'REMOTE_ADDR': '127.0.0.1'},
    )
    assert on_resp.status_code == 200
    assert on_resp.get_json()['enabled'] is True
    assert client.get('/opds').status_code == 200


def test_opds_corrupt_settings_preserved_and_avif_supported(tmp_path):
    srv = _create_opds_server(tmp_path)
    lib = Path(srv.file_manager.default_path)
    avif_book = lib / 'AvifAlbum'
    avif_book.mkdir()
    avif_bytes = b'\x00\x00\x00\x1cftypavif'
    (avif_book / '001.avif').write_bytes(avif_bytes)

    client = srv.app.test_client()
    feed = _parse_feed(client.get(f'/opds/browse?path={quote(str(lib), safe="")}'))
    entry = feed.find('a:entry', ATOM)
    assert entry is not None
    pse = entry.find(f"a:link[@rel='{REL_PSE_STREAM}']", ATOM)
    assert pse is not None
    assert pse.attrib[f'{{{PSE_NS}}}count'] == '1'
    assert pse.attrib['type'] == 'image/avif'
    page_resp = client.get(f'/opds/page?path={quote(str(avif_book), safe="")}&page=0')
    assert page_resp.status_code == 200
    assert page_resp.mimetype == 'image/avif'
    assert page_resp.get_data() == avif_bytes

    # 配置文件损坏时保存接口报 400 且保留原文件不覆盖
    cfg_file = opds_settings_path()
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text('{broken-json', encoding='utf-8')
    res = client.post(
        '/api/opds/config',
        json={'enabled': False},
        environ_base={'REMOTE_ADDR': '127.0.0.1'},
    )
    assert res.status_code == 400
    assert cfg_file.read_text(encoding='utf-8') == '{broken-json'


def test_settings_page_renders_opds_panel(tmp_path):
    srv = _create_opds_server(tmp_path)
    client = srv.app.test_client()
    resp = client.get('/settings')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'aboutOpdsPanel' in html
    assert 'OPDS 订阅源' in html
    assert 'KOReader' in html


def test_opds_config_url_omits_default_port_80(tmp_path, monkeypatch):
    srv = _create_opds_server(tmp_path, password='')
    monkeypatch.setattr(srv, 'get_display_host', lambda: TEST_LAN_HOST)
    client = srv.app.test_client()

    srv.extra['port'] = 80
    cfg = client.get('/api/opds/config', environ_base={'REMOTE_ADDR': '127.0.0.1'}).get_json()
    assert cfg['opds_url'] == f'http://{TEST_LAN_HOST}/opds'

    srv.extra['port'] = 443
    cfg_https = client.get(
        '/api/opds/config',
        base_url='https://localhost',
        environ_base={'REMOTE_ADDR': '127.0.0.1'},
    ).get_json()
    assert cfg_https['opds_url'] == f'https://{TEST_LAN_HOST}/opds'


def _make_zipcrypto_cbz(entries: dict[str, bytes], password: str) -> bytes:
    """构造真实 ZipCrypto 加密的 CBZ，用于验证 Web 解锁与 OPDS 全链路打通。"""
    import struct
    import zlib

    pwd_bytes = password.encode('utf-8')
    crc_table = []
    for n in range(256):
        c = n
        for _ in range(8):
            c = (0xEDB88320 ^ (c >> 1)) if (c & 1) else (c >> 1)
        crc_table.append(c)

    def _update_keys(keys: list[int], byte_val: int) -> None:
        keys[0] = ((keys[0] >> 8) ^ crc_table[(keys[0] ^ byte_val) & 0xFF]) & 0xFFFFFFFF
        keys[1] = (keys[1] + (keys[0] & 0xFF)) & 0xFFFFFFFF
        keys[1] = (keys[1] * 134775813 + 1) & 0xFFFFFFFF
        keys[2] = ((keys[2] >> 8) ^ crc_table[(keys[2] ^ ((keys[1] >> 24) & 0xFF)) & 0xFF]) & 0xFFFFFFFF

    def _decrypt_byte(keys: list[int]) -> int:
        temp = (keys[2] | 2) & 0xFFFF
        return ((temp * (temp ^ 1)) >> 8) & 0xFF

    def _encrypt(plaintext: bytes, crc_val: int) -> bytes:
        keys = [0x12345678, 0x23456789, 0x34567890]
        for b in pwd_bytes:
            _update_keys(keys, b)
        header = bytes([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, (crc_val >> 24) & 0xFF])
        out = bytearray()
        for b in header + plaintext:
            k = _decrypt_byte(keys)
            _update_keys(keys, b)
            out.append(b ^ k)
        return bytes(out)

    local_parts = bytearray()
    central_parts = bytearray()
    for name, raw in entries.items():
        name_bytes = name.encode('utf-8')
        crc_val = zlib.crc32(raw) & 0xFFFFFFFF
        compressor = zlib.compressobj(6, zlib.DEFLATED, -zlib.MAX_WBITS)
        deflated = compressor.compress(raw) + compressor.flush()
        encrypted = _encrypt(deflated, crc_val)
        flags = 0x0001 | 0x0800
        offset = len(local_parts)
        local_parts.extend(struct.pack(
            '<4sHHHHHIIIHH',
            b'PK\x03\x04', 20, flags, zipfile.ZIP_DEFLATED,
            0, 0x5421, crc_val, len(encrypted), len(raw), len(name_bytes), 0,
        ))
        local_parts.extend(name_bytes)
        local_parts.extend(encrypted)
        central_parts.extend(struct.pack(
            '<4sHHHHHHIIIHHHHHII',
            b'PK\x01\x02', 20, 20, flags, zipfile.ZIP_DEFLATED,
            0, 0x5421, crc_val, len(encrypted), len(raw),
            len(name_bytes), 0, 0, 0, 0, 0, offset,
        ))
        central_parts.extend(name_bytes)
    eocd = struct.pack(
        '<4sHHHHIIH',
        b'PK\x05\x06', 0, 0, len(entries), len(entries), len(central_parts), len(local_parts), 0,
    )
    return bytes(local_parts + central_parts + eocd)


def test_opds_unlocked_encrypted_archive_browse_pse_thumb_and_repacked_cbz(tmp_path, monkeypatch):
    from jm_view_server.archives import archive_manager

    archive_manager.clear_caches()
    try:
        srv = _create_opds_server(tmp_path)
        lib = Path(srv.file_manager.default_path)
        p1 = _make_png_bytes((200, 10, 10))
        p2 = _make_png_bytes((10, 200, 10))
        p10 = _make_png_bytes((10, 10, 200))
        meta_bytes = json.dumps({'name': '加密星辰录', 'authors': ['星际作者']}, ensure_ascii=False).encode('utf-8')

        secret_cbz = lib / 'secret_book.cbz'
        secret_cbz.write_bytes(_make_zipcrypto_cbz({
            '2.png': p2,
            '10.png': p10,
            '1.png': p1,
            'meta_jm.json': meta_bytes,
        }, 'open-sesame'))

        client = srv.app.test_client()
        q_cbz = quote(str(secret_cbz), safe='')

        # 1. 未解锁时：OPDS 封面、PSE 分页、下载均返回 423
        assert client.get(f'/opds/page?path={q_cbz}&page=0').status_code == 423
        assert client.get(f'/opds/thumb?path={q_cbz}').status_code == 423
        assert client.get(f'/opds/download?path={q_cbz}').status_code == 423

        # 2. Web 端解锁后：OPDS Browse / 封面 / PSE / 重打无密码 CBZ 全部立即可用
        unlock_res = client.post('/api/archive/unlock', json={
            'path': str(secret_cbz),
            'password': 'open-sesame',
            'remember': False,
        })
        assert unlock_res.status_code == 200

        feed = _parse_feed(client.get(f'/opds/browse?path={quote(str(lib), safe="")}'))
        entry = feed.find('a:entry', ATOM)
        assert entry is not None
        assert entry.findtext('a:title', namespaces=ATOM) == '加密星辰录'
        pse = entry.find(f"a:link[@rel='{REL_PSE_STREAM}']", ATOM)
        assert pse is not None
        assert pse.attrib[f'{{{PSE_NS}}}count'] == '3'
        assert entry.find(f"a:link[@rel='{REL_ACQUISITION}']", ATOM) is not None

        # 封面与 PSE 分页（自然序 1.png -> 2.png -> 10.png）
        thumb_resp = client.get(f'/opds/thumb?path={q_cbz}')
        assert thumb_resp.status_code == 200
        assert thumb_resp.mimetype.startswith('image/')
        assert client.get(f'/opds/page?path={q_cbz}&page=0').get_data() == p1
        assert client.get(f'/opds/page?path={q_cbz}&page=1').get_data() == p2
        assert client.get(f'/opds/page?path={q_cbz}&page=2').get_data() == p10

        # /opds/download 重打无密码 CBZ（内存分支）
        dl_mem = client.get(f'/opds/download?path={q_cbz}')
        assert dl_mem.status_code == 200
        assert dl_mem.mimetype == CBZ_MIME_TYPE
        with zipfile.ZipFile(io.BytesIO(dl_mem.get_data()), 'r') as zf:
            assert zf.namelist() == ['1.png', '2.png', '10.png', 'meta_jm.json']
            assert all((zi.flag_bits & 0x1) == 0 for zi in zf.infolist())
            assert zf.read('1.png') == p1
            assert zf.read('2.png') == p2
            assert zf.read('10.png') == p10

        # /opds/download 重打无密码 CBZ（TemporaryFile 分支，且无临时文件残留）
        isolated_tmp = tmp_path / 'opds_tmp_check'
        isolated_tmp.mkdir()
        monkeypatch.setattr('tempfile.tempdir', str(isolated_tmp))
        srv.OPDS_CBZ_MEMORY_THRESHOLD = 1
        with client.get(f'/opds/download?path={q_cbz}') as dl_tmp:
            assert dl_tmp.status_code == 200
            tmp_bytes = dl_tmp.get_data()
        with zipfile.ZipFile(io.BytesIO(tmp_bytes), 'r') as zf:
            assert zf.namelist() == ['1.png', '2.png', '10.png', 'meta_jm.json']
            assert zf.read('10.png') == p10
        assert list(isolated_tmp.iterdir()) == []
    finally:
        archive_manager.clear_caches()


def test_opds_cover_mime_matches_thumb_response_and_non_utf8_settings(tmp_path):
    srv = _create_opds_server(tmp_path)
    lib = Path(srv.file_manager.default_path)

    dir_book = lib / 'DirPngBook'
    _write_png(dir_book / '001.png', (12, 34, 56))
    cbz_book = lib / 'ArcPngBook.cbz'
    _make_cbz(cbz_book, {'001.png': _make_png_bytes((78, 90, 12))})
    avif_book = lib / 'AvifOnlyBook'
    avif_book.mkdir()
    try:
        buf = io.BytesIO()
        Image.new('RGB', (16, 16), color=(10, 20, 30)).save(buf, format='AVIF')
        (avif_book / '001.avif').write_bytes(buf.getvalue())
    except Exception:
        (avif_book / '001.avif').write_bytes(b'\x00\x00\x00\x1cftypavif')

    client = srv.app.test_client()
    feed = _parse_feed(client.get(f'/opds/browse?path={quote(str(lib), safe="")}'))
    entries = feed.findall('a:entry', ATOM)
    assert len(entries) == 3

    for entry in entries:
        img_link = entry.find(f"a:link[@rel='{REL_IMAGE}']", ATOM)
        thumb_link = entry.find(f"a:link[@rel='{REL_THUMBNAIL}']", ATOM)
        assert img_link is not None and thumb_link is not None
        assert img_link.attrib['type'] == thumb_link.attrib['type']
        resp = client.get(thumb_link.attrib['href'])
        assert resp.status_code == 200
        assert resp.mimetype == thumb_link.attrib['type']

    # 非 UTF-8 损坏的 opds_settings.json：读取安全回退默认值，保存报错 400 且保留原字节
    cfg_file = opds_settings_path()
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    bad_bytes = b'\xff\xfe\x00corrupt-opds-settings'
    cfg_file.write_bytes(bad_bytes)
    assert load_opds_settings() == {'enabled': True, 'expose_drives': False}

    res = client.post(
        '/api/opds/config',
        json={'enabled': False},
        environ_base={'REMOTE_ADDR': '127.0.0.1'},
    )
    assert res.status_code == 400
    assert cfg_file.read_bytes() == bad_bytes
