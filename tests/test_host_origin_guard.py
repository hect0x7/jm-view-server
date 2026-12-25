"""Host / Origin 校验回归测试（防 DNS Rebinding 与跨站浏览器请求，CWE-346）。"""
import pytest


@pytest.fixture
def app_client(client, tmp_path):
    sample = tmp_path / 'sample.txt'
    sample.write_text('hello', encoding='utf-8')
    return client, tmp_path, sample


@pytest.mark.parametrize('host', [
    'localhost.:8080', 'sub.localhost', 'books.local', '127.0.0.1:8080', '[::1]:8080',
])
def test_allowed_local_and_ip_hosts(app_client, host):
    client, _, _ = app_client
    resp = client.get('/api/info', headers={'Host': host})
    assert resp.status_code == 200


@pytest.mark.parametrize('host', [
    'attacker.example:8080', 'sub.local.attacker.example', '.localhost',
    'example.invalid@localhost', 'localhost, attacker.example', 'localhost:bad', '',
])
def test_blocks_dns_rebinding_and_malformed_hosts(app_client, host):
    client, _, sample = app_client
    assert client.get('/api/info', headers={'Host': host}).status_code == 403
    assert client.get(f'/view_file/?path={sample}', headers={'Host': host}).status_code == 403
    assert client.get('/', headers={'Host': host}).status_code == 403


def test_custom_allowed_hosts_env(app_client, monkeypatch):
    client, _, _ = app_client
    monkeypatch.setenv('JM_ALLOWED_HOSTS', 'comics.home.example, LAN-BOX.example:8443')
    assert client.get('/api/info', headers={'Host': 'comics.home.example:8080'}).status_code == 200
    assert client.get('/api/info', headers={'Host': 'lan-box.example'}).status_code == 200
    assert client.get('/api/info', headers={'Host': 'other.home.example'}).status_code == 403


def test_same_origin_and_cross_origin_requests(app_client):
    client, tmp_path, sample = app_client

    # 同源 Origin 放行
    resp = client.post(
        '/api/mkdir',
        data={'parent': str(tmp_path), 'name': 'ok_dir'},
        headers={'Host': '127.0.0.1:8080', 'Origin': 'http://127.0.0.1:8080'},
    )
    assert resp.status_code == 200
    assert (tmp_path / 'ok_dir').is_dir()

    # 默认端口隐式匹配（http 80）
    resp = client.get(
        '/api/info',
        headers={'Host': '127.0.0.1', 'Origin': 'http://127.0.0.1:80'},
    )
    assert resp.status_code == 200

    # 外部 Origin / 不同端口 / null Origin 均拦截
    for bad_origin in (
        'https://attacker.example',
        'http://127.0.0.1:9999',
        'https://127.0.0.1:8080',
        'null',
        'http://127.0.0.1:8080/extra',
    ):
        r_post = client.post(
            '/api/mkdir',
            data={'parent': str(tmp_path), 'name': 'blocked_dir'},
            headers={'Host': '127.0.0.1:8080', 'Origin': bad_origin},
        )
        assert r_post.status_code == 403
        r_get = client.get(
            f'/view_file/?path={sample}',
            headers={'Host': '127.0.0.1:8080', 'Origin': bad_origin},
        )
        assert r_get.status_code == 403
    assert not (tmp_path / 'blocked_dir').exists()


def test_sec_fetch_site_and_referer_rules(app_client):
    client, tmp_path, sample = app_client

    # 外部站点发起的跨站数据/动作请求必须被拦截（包括 GET /api/delete 和 GET /view_file/）
    assert client.get(
        f'/api/delete?path={sample}',
        headers={'Host': '127.0.0.1:8080', 'Sec-Fetch-Site': 'cross-site'},
    ).status_code == 403
    assert sample.exists()

    assert client.get(
        f'/view_file/?path={sample}',
        headers={'Host': '127.0.0.1:8080', 'Sec-Fetch-Site': 'cross-site'},
    ).status_code == 403

    assert client.post(
        '/api/mkdir',
        data={'parent': str(tmp_path), 'name': 'csrf_dir'},
        headers={'Host': '127.0.0.1:8080', 'Sec-Fetch-Site': 'cross-site'},
    ).status_code == 403

    # 无 Origin 但携带外部 Referer 的敏感请求同样拦截
    assert client.get(
        f'/api/delete?path={sample}',
        headers={'Host': '127.0.0.1:8080', 'Referer': 'https://attacker.example/exploit.html'},
    ).status_code == 403
    assert sample.exists()

    # 从外部聊天/网页点击链接打开主页仍正常放行
    assert client.get(
        '/',
        headers={
            'Host': '192.168.1.50:8080',
            'Sec-Fetch-Site': 'cross-site',
            'Referer': 'https://chat.example/room',
        },
    ).status_code == 200

    # 同源 Sec-Fetch-Site / 同源 Referer 放行
    assert client.get(
        f'/view_file/?path={sample}',
        headers={
            'Host': '127.0.0.1:8080',
            'Sec-Fetch-Site': 'same-origin',
            'Referer': 'http://127.0.0.1:8080/jm_view?path=foo',
        },
    ).status_code == 200


def test_opds_blocks_cross_site_requests_allows_native_clients(server):
    from urllib.parse import quote
    from jm_view_server.routes.opds import register_opds_routes

    register_opds_routes(server.app, server)
    client = server.app.test_client()
    root_path = server.file_manager.default_path
    q_root = quote(root_path, safe='')

    for url in (
        '/opds',
        f'/opds/browse?path={q_root}',
        f'/opds/page?path={q_root}&page=0',
        f'/opds/thumb?path={q_root}',
        f'/opds/download?path={q_root}',
    ):
        assert client.get(
            url,
            headers={'Host': '127.0.0.1:8080', 'Sec-Fetch-Site': 'cross-site'},
        ).status_code == 403
        assert client.get(
            url,
            headers={'Host': '127.0.0.1:8080', 'Referer': 'https://attacker.example/steal.html'},
        ).status_code == 403

    # 原生 OPDS 客户端不发 Sec-Fetch-Site / Referer -> 放行
    assert client.get('/opds', headers={'Host': '127.0.0.1:8080'}).status_code == 200
    assert client.get(
        '/opds',
        headers={'Host': '127.0.0.1:8080', 'Sec-Fetch-Site': 'same-origin'},
    ).status_code == 200
