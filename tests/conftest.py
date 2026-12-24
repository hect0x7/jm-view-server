"""Use generated files and in-process Flask clients. Never touch personal data."""
import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    home = tmp_path / 'user-data'
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('USERPROFILE', str(home))
    monkeypatch.delenv('JMV_DATA_HOME', raising=False)
    monkeypatch.setenv('FLASK_SECRET_KEY', '')  # Restore even a key generated in run().
    monkeypatch.delenv('JM_ALLOWED_HOSTS', raising=False)

    def unexpected_recycle(path):
        pytest.fail('Use a simulated recycle bin for this test')

    monkeypatch.setattr('jm_view_server.routes.files.send2trash', unexpected_recycle)
    monkeypatch.setattr('jm_view_server.favorites.send2trash', unexpected_recycle)


@pytest.fixture
def server(tmp_path):
    from jm_view_server.app import JmServer

    shared = tmp_path / 'library'
    shared.mkdir()
    app = JmServer(str(shared), '')
    app.register_routes()
    app.app.testing = True
    return app


@pytest.fixture
def client(server):
    return server.app.test_client()


class ReaderPage(HTMLParser):
    """Read the actual configuration and ordered images delivered to the browser."""

    def __init__(self, response):
        super().__init__()
        assert response.status_code == 200
        self.images = []
        self.config = None
        self._reading_config = False
        self.feed(response.get_data(as_text=True))
        self.close()
        assert self.config is not None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script':
            self._reading_config = attrs.get('id') == 'readerConfig'
        if tag == 'img' and 'data-original' in attrs:
            self.images.append(Path(parse_qs(urlsplit(attrs['data-original']).query)['path'][0]))

    def handle_data(self, data):
        if self._reading_config:
            self.config = json.loads(data)

    def handle_endtag(self, tag):
        if tag == 'script':
            self._reading_config = False


@pytest.fixture
def reader_page():
    return ReaderPage
