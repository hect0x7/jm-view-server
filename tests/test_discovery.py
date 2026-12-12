"""Discovery only sees isolated, generated albums in these tests."""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image

from jm_view_server.app import JmServer
from jm_view_server.routes import discovery


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    root = tmp_path / '书架 &amp; 100%20'
    root.mkdir()
    server = JmServer(str(root), '')
    server.register_routes()
    return server, root


def _book(folder, names=('10.png', '1.png', '2.png')):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        Image.new('RGB', (6, 8), '#224466').save(folder / name)
    return folder


def test_pages_and_apis_use_existing_access_checks(shelf):
    server, root = shelf
    client = server.app.test_client()
    server.password = 'secret'
    for url in ('/radio', '/blindbox'):
        assert client.get(url).location == '/login'
    for url in ('/api/radio/context', '/api/blindbox', '/api/blindbox?refresh=1'):
        assert client.get(url).status_code == 401
        assert client.get(url, headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403
    server.ip_whitelist = ['192.168.10.2']
    assert client.get('/blindbox').status_code == 404
    assert not list(root.iterdir())


def test_blindbox_bookmarks_open_the_file_browser_preserving_scope_and_origin(shelf, monkeypatch):
    server, root = shelf
    client = server.app.test_client()
    monkeypatch.setattr(discovery, '_sample_albums', lambda *_: pytest.fail('Unexpected scan'))
    book = str(root / '册一 #2 &amp; + 20%')
    for args, location, source in [
        ({}, str(root), str(root)),
        ({'path': book}, book, book),
        ({'path': book, 'openFromDir': str(root), 'later': '1'}, str(root), book),
        ({'openFromDir': str(root), 'later': '1'}, str(root), str(root)),
        ({'path': book, 'openFromDir': '//example.invalid/?x=1&y=2'}, '//example.invalid/?x=1&y=2', book),
    ]:
        response = client.get('/blindbox', query_string=args)
        target = urlsplit(response.location)
        assert response.status_code == 302 and target.path == '/' and not target.netloc
        expected = {'path': [location], 'blindbox': [source]}
        if args.get('later') == '1':
            expected['later'] = ['1']
        assert parse_qs(target.query) == expected


def test_radio_context_preserves_literal_paths_and_reader_sort(shelf):
    server, root = shelf
    names = ['10.png', '20-1.png', '2.png', '20.png', '1.png', '100%20 &amp;.png']
    album = _book(root / '作品 &amp; 01', names)
    favorite = album / '20-1.png'
    server.favorite_manager.set_image(str(favorite), True)
    before = server.favorite_manager.list_images()
    client = server.app.test_client()
    response = client.get('/api/radio/context', query_string={'path': favorite.as_posix()})
    assert response.status_code == 200 and response.cache_control.no_store
    data = response.json
    assert data['path'] == str(album) and data['title'] == album.name
    assert data['images'][data['index']] == str(favorite)
    assert [Path(path).name for path in data['images']] == [
        '1.png', '2.png', '10.png', '20.png', '20-1.png', '100%20 &amp;.png']
    favorite.rename(album / 'moved.png')
    assert client.get('/api/radio/context', query_string={'path': str(favorite)}).status_code == 404
    assert server.favorite_manager.list_images() == before


@pytest.mark.parametrize('path', ['relative', 'hello\0world'])
def test_invalid_paths_never_trigger_scans(shelf, path):
    server, root = shelf
    client = server.app.test_client()
    for url in ('/api/radio/context', '/api/blindbox'):
        assert client.get(url, query_string={'path': path}).status_code == 400
    assert client.get('/api/radio/context', query_string={'path': str(root / 'note.txt')}).status_code == 400


def test_blindbox_samples_real_folders_and_only_returns_four_paths_per_album(shelf, monkeypatch):
    server, root = shelf
    names = ['10.png', '20-1.png', '2.png', '20.png', '1.png', '100%20 &amp;.png']
    album = _book(root / '系列' / 'A', names)
    second = _book(root / 'B')
    _book(root / '.jm_trash' / 'C')
    _book(root / '$RECYCLE.BIN' / 'D')
    _book(root, ['cover.png'])
    (second / 'readme.txt').write_text('ignore', encoding='utf-8')
    client = server.app.test_client()
    monkeypatch.setattr(Image, 'open', lambda *args, **kwargs: pytest.fail('Preview listing opened an image'))
    response = client.get('/api/blindbox')
    assert response.status_code == 200 and response.cache_control.no_store
    books = response.json['albums']
    assert not response.json['limited']
    assert {item['path'] for item in books} == {str(album), str(second)}
    for book in books:
        assert set(book) == {'path', 'title', 'count', 'previews'}
        images = server.file_manager.get_jm_view_images(book['path'])
        assert len(images) == book['count']
        assert len(book['previews']) == min(4, len(images))
        assert book['previews'][0]['page'] == 1
        indexes = [preview['page'] for preview in book['previews']]
        assert indexes == sorted(set(indexes))
        for preview in book['previews']:
            assert Path(preview['path']).name == images[preview['page'] - 1]['filename']
    result = client.get('/api/blindbox', query_string={'path': album.parent.as_posix()}).json
    assert len(result['albums']) == 1 and result['albums'][0]['title'] == album.name


@pytest.mark.parametrize('count', [4, 5, 8, 12])
def test_blindbox_refresh_draws_only_from_the_selected_book(shelf, monkeypatch, count):
    server, root = shelf
    names = ['1.png', '2.png', '2-1.png', '3.png', '4.png', '5.png', '6.png', '7.png',
             '8.png', '9.png', '10.png', '20 &amp; + 10%.png'][:count]
    book = _book(root / '试读 &amp; #1 + 90%', reversed(names))
    _book(book / '下一卷')
    _book(book / '目录.png')
    (book / '.hidden.png').touch()
    (book / 'notes.txt').touch()
    client = server.app.test_client()
    seen = set(range(1, min(4, count) + 1))
    query = {'path': book.as_posix(), 'refresh': '1', 'exclude': ','.join(map(str, seen))}
    actual_scandir = os.scandir
    scanned = []

    def track_scans(path):
        scanned.append(Path(path))
        return actual_scandir(path)

    with monkeypatch.context() as patch:
        patch.setattr(Image, 'open', lambda *_: pytest.fail('Unexpected image decode'))
        patch.setattr(os, 'scandir', track_scans)
        response = client.get('/api/blindbox', query_string=query)
    assert scanned == [book]
    assert response.status_code == 200 and response.cache_control.no_store
    album = response.json
    assert set(album) == {'path', 'title', 'count', 'cover', 'previews'}
    assert (album['path'], album['title'], album['count']) == (str(book), book.name, count)
    assert album['cover'] == str(book / names[0])
    pages = [item['page'] for item in album['previews']]
    assert pages == sorted(set(pages)) and len(pages) == min(count, 4)
    assert len(set(pages) - seen) == min(4, count - len(seen))
    for preview in album['previews']:
        assert preview['path'] == str(book / names[preview['page'] - 1])


def test_blindbox_refresh_handles_stale_pages_and_no_direct_images(shelf):
    server, root = shelf
    client = server.app.test_client()
    book = _book(root / 'B', [f'{i}.png' for i in range(1, 9)])
    query = {'path': str(book), 'refresh': '1', 'exclude': '1,2,7,8'}
    response = client.get('/api/blindbox', query_string=query)
    assert [p['page'] for p in response.json['previews']] == [3, 4, 5, 6]
    query['exclude'] = '1,2,9,10'
    previews = client.get('/api/blindbox', query_string=query).json['previews']
    assert len(previews) == 4 and all(p['page'] > 2 for p in previews)
    query.pop('exclude')
    assert len(client.get('/api/blindbox', query_string=query).json['previews']) == 4
    for path in (root, root / 'missing'):
        response = client.get('/api/blindbox', query_string=dict(query, path=str(path)))
        assert response.status_code == 404 and response.json['error']


def test_blindbox_refresh_validates_input_before_scanning(shelf, monkeypatch):
    server, root = shelf
    client = server.app.test_client()
    monkeypatch.setattr(discovery, '_sample_albums', lambda *a, **kw: pytest.fail('Unexpected scan'))
    assert client.get('/api/blindbox?refresh=1').status_code == 400
    for value in ('0', '-1', '1.5', '1,', '1,,2', '1,2,3,4,5', '1,2,3,x', '9' * 6000):
        response = client.get('/api/blindbox', query_string={'path': str(root), 'refresh': '1', 'exclude': value})
        assert response.status_code == 400 and response.json['error']
    for suffix in ('?refresh=1&exclude=1&exclude=2', '?refresh=bad', '?refresh=1&refresh=0', '?exclude=2'):
        assert client.get('/api/blindbox' + suffix).status_code == 400


def test_blindbox_refresh_never_returns_partial_results_or_leaks_slots(shelf, monkeypatch):
    server, root = shelf
    client = server.app.test_client()
    book = _book(root / '册一')
    query = {'path': str(book), 'refresh': '1'}
    for key, value in (('_MAX_DIRECTORIES', 0), ('_MAX_SECONDS', 0), ('_MAX_ENTRIES', 2)):
        with monkeypatch.context() as patch:
            patch.setattr(discovery, key, value)
            response = client.get('/api/blindbox', query_string=query)
            assert response.status_code == 503 and 'previews' not in response.json
    with discovery._SCAN_SLOTS, discovery._SCAN_SLOTS:
        assert client.get('/api/blindbox', query_string=query).status_code == 503
    with monkeypatch.context() as patch:
        patch.setattr(os.path, 'ismount', lambda path: True)
        assert client.get('/api/blindbox', query_string=query).status_code == 400

    def deny(_entry):
        raise PermissionError('denied')

    with monkeypatch.context() as patch:
        patch.setattr(discovery, '_skip_entry', deny)
        assert client.get('/api/blindbox', query_string=query).status_code == 403
    assert client.get('/api/blindbox', query_string=query).status_code == 200


def test_blindbox_respects_limits_and_releases_slot(shelf, monkeypatch):
    server, root = shelf
    for name in ('A', 'B', 'C'):
        _book(root / name)
    client = server.app.test_client()
    with monkeypatch.context() as patch:
        patch.setattr(discovery, '_MAX_ALBUMS', 2)
        result = client.get('/api/blindbox').json
        assert result['limited'] and len(result['albums']) == 2
    for limit, value in [('_MAX_DIRECTORIES', 1), ('_MAX_ENTRIES', 2), ('_MAX_DEPTH', 0),
                         ('_MAX_SECONDS', 0)]:
        with monkeypatch.context() as patch:
            patch.setattr(discovery, limit, value)
            result = client.get('/api/blindbox').json
            assert result == {'albums': [], 'limited': True}
    with discovery._SCAN_SLOTS, discovery._SCAN_SLOTS:
        assert client.get('/api/blindbox').status_code == 503
    with monkeypatch.context() as patch:
        patch.setattr(discovery, '_sample_albums', lambda *_: pytest.fail('Scanned a disk root'))
        patch.setattr(os.path, 'ismount', lambda path: True)
        assert client.get('/api/blindbox').status_code == 400
    assert len(client.get('/api/blindbox').json['albums']) == 3


def test_blindbox_skips_links_and_handles_empty_or_missing_scopes(shelf, tmp_path):
    server, root = shelf
    client = server.app.test_client()
    assert client.get('/api/blindbox').json == {'albums': [], 'limited': False}
    assert client.get('/api/blindbox', query_string={'path': str(root / 'missing')}).status_code == 404
    outside = _book(tmp_path / 'elsewhere', ['1.png'])
    external = client.get('/api/blindbox', query_string={'path': str(outside)}).json
    assert external['albums'][0]['count'] == 1
    try:
        (root / 'outside').symlink_to(outside, target_is_directory=True)
        (root / 'loop').symlink_to(root, target_is_directory=True)
    except OSError:
        # Windows may prohibit symlink creation for non-administrator users.
        class Link:
            name = 'link'

            @staticmethod
            def is_symlink():
                return True

        assert discovery._skip_entry(Link())
    assert client.get('/api/blindbox').json == {'albums': [], 'limited': False}
