"""HTTP responses and disk effects against a generated library."""
import gzip
import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image


def test_large_html_response_uses_gzip_with_matching_content_length(client):
    response = client.get('/', headers={'Accept-Encoding': 'gzip'})
    assert response.status_code == 200
    assert response.headers['Content-Encoding'] == 'gzip'
    assert 'Accept-Encoding' in response.vary
    assert response.content_length == len(response.data)
    assert b'<!DOCTYPE html>' in gzip.decompress(response.data)[:256]


def test_resume_skips_disappeared_directory_without_hiding_explicit_path_errors(client, tmp_path):
    folder = tmp_path / '本地 + 100% #1'
    folder.mkdir()
    (folder / 'marker.txt').touch()
    resume = {'path': str(folder), 'resume': '1'}
    assert b'marker.txt' in client.get('/', query_string=resume).data

    folder.rename(tmp_path / 'moved')
    assert client.get('/', query_string={'path': str(folder)}).status_code == 404
    fallback = client.get('/', query_string=resume, follow_redirects=True)
    assert fallback.status_code == 200 and len(fallback.history) == 1
    assert fallback.request.args.get('home') == '1' and b'marker.txt' not in fallback.data
    folder.touch()
    assert client.get('/', query_string=resume).status_code == 302


def test_reader_preserves_literal_html_entity_in_path(client, tmp_path, reader_page):
    album = tmp_path / 'Title &amp; Subtitle + 100%'
    album.mkdir()
    page = album / '01.png'
    Image.new('RGB', (12, 18)).save(page)
    response = client.get('/jm_view', query_string={'path': str(page)})
    view = reader_page(response)
    assert view.config['albumPath'] == str(album)
    assert view.images == [page]
    with client.get('/download_file/01.png', query_string={'dir': str(album)}) as download:
        assert download.data == page.read_bytes()


def test_upload_uses_explicit_destination_after_browsing_another_folder(client, tmp_path):
    dest = tmp_path / '接收 + 图片'
    dest.mkdir()
    assert client.get('/upload_file', query_string={'path': str(dest)}).status_code == 200
    assert client.get('/api/list_files', query_string={'path': str(tmp_path)}).status_code == 200
    result = client.post('/upload_file', data={
        'path': str(dest),
        'file': [(io.BytesIO(b'one'), 'a.txt'), (io.BytesIO(b'two'), 'b.txt')],
    })
    assert result.status_code == 200
    paths = [Path(p) for p in result.json['target_paths']]
    assert paths == [dest / 'a.txt', dest / 'b.txt']
    assert [p.read_bytes() for p in paths] == [b'one', b'two']


def test_disappeared_upload_target_never_redirects_files_to_the_library(client, tmp_path):
    missing = tmp_path / 'gone'
    response = client.post('/upload_file', data={
        'path': str(missing), 'file': (io.BytesIO(b'do not write'), 'sample.txt'),
    })
    assert response.status_code == 404
    assert not missing.exists()
    assert not list(tmp_path.rglob('sample.txt'))


@pytest.mark.parametrize('threshold', [0, 1024 * 1024], ids=['disk', 'memory'])
def test_download_zip_outside_shared_root(client, tmp_path, monkeypatch, threshold):
    from jm_view_server.app import JmServer

    monkeypatch.setattr(JmServer, 'ZIP_MEMORY_THRESHOLD', threshold)
    book = tmp_path / '外部书籍'
    book.mkdir()
    page = book / '封面.png'
    Image.new('RGB', (8, 12)).save(page)
    (book / 'notes.txt').write_text('private', encoding='utf-8')
    with client.get('/api/download_zip', query_string={'path': str(book)}) as response:
        assert response.status_code == 200
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            assert archive.namelist() == [page.name]
            assert archive.read(page.name) == page.read_bytes()


def test_thumbnail_endpoint_and_cache(client, tmp_path):
    page = tmp_path / 'cover.png'
    Image.new('RGB', (1000, 1500)).save(page)
    query = {'path': str(page)}
    response = client.get('/api/thumb', query_string=query)
    assert response.status_code == 200
    with Image.open(io.BytesIO(response.data)) as thumb:
        assert 0 < thumb.width < 1000
        thumb.verify()
    cached = client.get('/api/thumb', query_string=query, headers={'If-None-Match': response.headers['ETag']})
    assert cached.status_code == 304 and not cached.data
    page.unlink()
    assert client.get('/api/thumb', query_string=query).status_code == 404


def test_background_rejects_invalid_replacement_and_preserves_original_until_cleared(client):
    stream = io.BytesIO()
    Image.new('RGB', (12, 18), 'navy').save(stream, format='PNG')
    original = stream.getvalue()
    stream.seek(0)
    upload = client.post('/api/upload_bg', data={'file': (stream, 'background.png')})
    assert upload.status_code == 200
    with client.get(upload.json['url']) as saved:
        assert saved.data == original

    rejected = client.post('/api/upload_bg', data={'file': (io.BytesIO(b'not an image'), 'note.txt')})
    assert rejected.status_code == 400
    with client.get('/api/background') as unchanged:
        assert unchanged.data == original

    assert client.post('/api/background/clear').status_code == 200
    assert client.get('/api/background').status_code == 404
