"""Only isolated generated books and an isolated server account are used here."""
import io
import json
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image

from jm_view_server.app import JmServer
from jm_view_server.cuts import CutError, CutManager


@pytest.fixture
def books(tmp_path, monkeypatch):
    home = tmp_path / 'user'
    home.mkdir()
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('USERPROFILE', str(home))
    # The server's start directory is not the boundary of the reader.
    a = tmp_path / 'shared' / '风景 &amp; 旅程 + #1'
    b = tmp_path / 'other' / a.name
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    for i, name in enumerate(('1.png', '2.jpg', '2-1.png', '10.png')):
        Image.new('RGB', (12, 18), (i * 57, 50, 100)).save(a / name)
    Image.new('RGB', (12, 18), 'gold').save(b / '2.jpg')
    server = JmServer(str(a.parent), '')
    server.register_routes()
    server.app.testing = True
    assert server.cut_manager.data_file.parent.parent == home
    return server, server.app.test_client(), a, b


def create(client, source, title='星海之间', **kwargs):
    response = client.post('/api/cuts', json={'title': title, 'clip': {'source': str(source), **kwargs}})
    assert response.status_code == 201, response.get_json()
    return response.get_json()['cut']


def change(client, cut, action, **kwargs):
    result = client.put('/api/cuts/' + cut['id'], json={'action': action, 'revision': cut['revision'], **kwargs})
    assert result.status_code == 200, result.get_json()
    return result.get_json()['cut']


def test_clip_snapshots_round_trip_with_blank_cover_and_cbz(books, reader_page):
    server, client, a, b = books
    source = a / '2.jpg'
    album = client.get('/api/cuts', query_string={'source': str(source)}).get_json()['album']
    assert album['current'] == 2
    assert [Path(p).name for p in album['paths']] == ['1.png', '2.jpg', '2-1.png', '10.png']
    cut = create(client, source, start=2, end=3, version=album['version'])
    link = '/api/cuts/' + cut['id']
    cut = change(client, cut, 'append', clip={'source': str(b / '2.jpg')})
    last = cut['items'][-1]['id']
    cut = change(client, cut, 'move', item=last, index=0)
    cut = change(client, cut, 'blank', index=1)
    cut = change(client, cut, 'cover', path=str(a / '2-1.png'))
    summary = client.get('/api/cuts').get_json()['cuts'][0]
    assert (summary['pages'], summary['clips']) == (3, 2)
    assert 'items' not in summary
    assert parse_qs(urlsplit(summary['cover']).query)['path'] == [str(a / '2-1.png')]
    assert CutManager(server.cut_manager.data_file).get(cut['id'])['items'][0]['id'] == last
    # Existing clips neither shift nor grow when a new file is inserted.
    Image.new('RGB', (11, 12), 'red').save(a / '1-1.png')
    page = reader_page(client.get('/jm_view?cut=' + cut['id']))
    config = page.config
    assert config['cut'] == cut['id']
    assert config['albumPath'].startswith('cut:' + cut['id'] + ':')
    assert not config['nextDirPath'] and not config['favorites']
    assert config['cutBlanks'] == [{'at': 1, 'id': cut['items'][1]['id']}]
    assert page.images == [b / '2.jpg', a / '2.jpg', a / '2-1.png']
    cut = change(client, cut, 'rename', title='新标题')
    assert reader_page(client.get('/jm_view?cut=' + cut['id'])).config['albumPath'] == config['albumPath']
    assert client.get(link + '/cbz?revision=1').status_code == 409
    with client.get(link + '/cbz') as exported:
        assert exported.status_code == 200
        assert exported.mimetype == 'application/vnd.comicbook+zip'
        assert 'attachment' in exported.headers['Content-Disposition']
        assert exported.content_length == len(exported.data)
        with zipfile.ZipFile(io.BytesIO(exported.data)) as archive:
            assert archive.namelist() == ['000001.jpg', '000002.png', '000003.jpg', '000004.png']
            assert archive.read('000001.jpg') == (b / '2.jpg').read_bytes()
            assert archive.read('000003.jpg') == source.read_bytes()
            assert archive.read('000004.png') == (a / '2-1.png').read_bytes()
            with Image.open(io.BytesIO(archive.read('000002.png'))) as blank:
                assert blank.width < blank.height and blank.getextrema() == (255, 255)
    assert list(server.cut_manager.data_file.parent.iterdir()) == [server.cut_manager.data_file]
    assert not server.favorite_manager.data_file.exists()


def test_cbz_rejects_truncated_jpeg_after_valid_header(books):
    server, client, a, _ = books
    path = a / '2.jpg'
    Image.new('RGB', (256, 256), 'gold').save(path)
    cut = create(client, path, start=1, end=2)
    snapshot = server.cut_manager.data_file.read_bytes()
    damaged = path.read_bytes()[:-160]
    path.write_bytes(damaged)
    with Image.open(path) as image:
        assert image.format == 'JPEG' and image.size == (256, 256)
    response = client.get('/api/cuts/' + cut['id'] + '/cbz')
    assert response.status_code == 409
    assert '第 2 页' in response.get_json()['error']
    assert path.read_bytes() == damaged and server.cut_manager.data_file.read_bytes() == snapshot


def test_revision_guard_and_stale_source_never_overwrite(books):
    server, client, a, _ = books
    source = str(a / '1.png')
    cut = create(client, source)
    url = '/api/cuts/' + cut['id']
    album = client.get('/api/cuts', query_string={'source': source}).get_json()['album']
    Image.new('RGB', (8, 12)).save(a / '3.png')
    response = client.put(url, json={'revision': 1, 'action': 'append',
                                     'clip': {'source': source, 'version': album['version']}})
    assert response.status_code == 409
    barrier = threading.Barrier(2)

    def concurrent_edit():
        manager = CutManager(server.cut_manager.data_file)
        barrier.wait(timeout=5)
        try:
            return manager.edit(cut['id'], {'action': 'blank', 'revision': 1})['revision']
        except CutError as error:
            return error.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(f.result() for f in [pool.submit(concurrent_edit) for _ in range(2)]) == [2, 409]
    snapshot = server.cut_manager.data_file.read_bytes()
    for revision in (1, None, True, 2.0):
        assert client.put(url, json={'revision': revision, 'action': 'blank'}).status_code == 409
        assert client.delete(url, json={'revision': revision}).status_code == 409
    assert server.cut_manager.data_file.read_bytes() == snapshot
    updated = client.get(url).get_json()['cut']
    assert updated['revision'] == 2 and len(updated['items']) == 2


def test_trim_multibook_remove_and_delete_do_not_touch_originals(books, reader_page):
    _, client, a, b = books
    cut = create(client, a / '2.jpg', start=1, end=4)
    clip_id = cut['items'][0]['id']
    cut = change(client, cut, 'cover', path=str(a / '10.png'))
    cut = change(client, cut, 'replace', item=clip_id, clip={'source': str(a / '2.jpg')})
    assert cut['cover_path'] == str(a / '2.jpg') and cut['items'][0]['id'] == clip_id
    cut = change(client, cut, 'append', clip={'source': str(b / '2.jpg')})
    first_identity = reader_page(client.get('/jm_view?cut=' + cut['id'])).config['albumPath']
    source = a / '2.jpg'
    original = source.read_bytes()
    source.rename(a / 'moved.jpg')
    url = '/api/cuts/' + cut['id']
    assert client.get(url + '/cbz').status_code == 409
    detail = client.get(url).get_json()['cut']
    assert detail['missing'] == 1 and detail['items'][0]['missing'] == [0]
    page = client.get('/jm_view?cut=' + cut['id'])
    assert reader_page(page).config['albumPath'] != first_identity
    assert page.get_data(as_text=True).count('data-original="') == 1
    cut = change(client, cut, 'remove', item=clip_id)
    assert cut['missing'] == 0 and cut['pages'] == 1
    assert client.delete(url, json={'revision': cut['revision']}).status_code == 200
    assert client.get(url).status_code == 404
    assert (a / 'moved.jpg').read_bytes() == original and (b / '2.jpg').is_file()
    assert client.get('/api/cuts').get_json()['cuts'] == []


def test_validation_nonimage_exports_and_blank_only_edition(books):
    server, client, a, _ = books
    for title in ('', '   ', 'x' * 65, 'x\ny', 3, False, []):
        assert client.post('/api/cuts', json={'title': title}).status_code == 400
    assert client.post('/api/cuts', data='bad data').status_code == 400
    for source in (None, 'relative.png', str(a / 'gone.jpg'), 'x\0.png', str(a / 'readme.txt')):
        result = client.post('/api/cuts', json={'title': '测试', 'clip': {'source': source}})
        assert result.status_code == 400
    for start, end in ((0, 1), (1, 5), (2, 1), (True, 2), (1, 2.5), ('2', 3)):
        response = client.post('/api/cuts', json={'title': '测试', 'clip': {
            'source': str(a / '1.png'), 'start': start, 'end': end}})
        assert response.status_code == 400
    assert not server.cut_manager.data_file.exists()
    cut = client.post('/api/cuts', json={'title': '空选集'}).get_json()['cut']
    assert client.post('/api/cuts', json={'title': '空选集'}).status_code == 400
    cut = change(client, cut, 'blank')
    url = '/api/cuts/' + cut['id']
    assert client.get(url + '/cbz').status_code == 400
    assert client.get('/jm_view?cut=' + cut['id']).location.endswith('/cuts?cut=' + cut['id'])
    for body in ({'action': 'move', 'item': cut['items'][0]['id'], 'index': 6},
                 {'action': 'cover', 'path': str(a / '2.jpg')},
                 {'action': 'remove', 'item': 'unknown'}, {'action': 'blank', 'index': False},
                 {'action': 'append'}, {'action': 'delete'}):
        assert client.put(url, json=dict(body, revision=cut['revision'])).status_code == 400
    cut = change(client, cut, 'append', clip={'source': str(a / '1.png')})
    (a / '1.png').write_bytes(b'this is not an image')
    assert client.get(url + '/cbz').status_code == 409


def test_bad_metadata_and_disk_failure_are_non_destructive(books, monkeypatch):
    server, client, a, _ = books
    create(client, a / '1.png')
    data_file = server.cut_manager.data_file
    before = data_file.read_bytes()

    def fail_replace(*args):
        raise PermissionError('simulated failure')

    monkeypatch.setattr('jm_view_server.cuts.os.replace', fail_replace)
    assert client.post('/api/cuts', json={'title': 'new'}).status_code == 500
    assert list(data_file.parent.iterdir()) == [data_file] and data_file.read_bytes() == before
    damaged = json.loads(before)
    damaged['cuts'][0]['items'][0]['paths'] = [str(a / 'not-an-image.txt')]
    for raw in (b'[', b'null', b'{"schema":2,"cuts":[]}', json.dumps(damaged).encode()):
        data_file.write_bytes(raw)
        assert client.get('/api/cuts').status_code == 500
        assert client.post('/api/cuts', json={'title': 'new'}).status_code == 500
        assert data_file.read_bytes() == raw


def test_cuts_uses_server_login_and_origin_controls(books):
    server, client, a, _ = books
    assert client.get('/cuts').status_code == 200
    body = {'title': '测试', 'clip': {'source': str(a / '1.png')}}
    assert client.post('/api/cuts', json=body, headers={'Origin': 'https://unrelated.invalid'}).status_code == 403
    server.password = 'example'
    assert client.get('/cuts').location.endswith('/login')
    assert client.get('/jm_view?cut=anything').location.endswith('/login')
    for url in ('/api/cuts', '/api/cuts/unknown', '/api/cuts/unknown/cbz'):
        assert client.get(url).status_code == 401
    assert client.post('/api/cuts', json=body).status_code == 401
    assert not server.cut_manager.data_file.exists()
