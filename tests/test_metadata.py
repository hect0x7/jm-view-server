"""Tests for comic metadata reading, caching, listing visibility, zip bundling, API & CLI backfill."""
import io
import json
import os
import sys
import zipfile
from types import SimpleNamespace

import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from jm_view_server import cli  # noqa: E402
from jm_view_server.app import JmServer  # noqa: E402
from jm_view_server.metadata import (  # noqa: E402
    MetadataStore,
    attach_episode_local_paths,
    backfill_tree_metadata,
    build_display_title,
    format_meta_stats_label,
    infer_jm_id_from_dirname,
    summarize_metadata,
)


def _create_img(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new('RGB', (12, 12), color=(90, 140, 200))
    img.save(path, format='JPEG')


def _fake_album_and_photo(album_id='422866'):
    class _FakePhoto:
        def __init__(self, pid, sort, name, album):
            self.photo_id = pid
            self.album_id = album.album_id
            self.album_index = sort
            self.index = sort
            self.name = name
            self.from_album = album
            self.page_arr = ['00001.jpg']
            self.tags = album.tags
            self.author = album.authors[0]

    class _FakeAlbum:
        def __init__(self):
            self.album_id = album_id
            self.id = album_id
            self.series_id = '0'
            self.name = '测试补全漫画'
            self.authors = ['测试作者']
            self.tags = ['中文', '全彩']
            self.works = ['测试原作']
            self.actors = ['角色A']
            self.description = '测试简介内容'
            self.page_count = 18
            self.pub_date = '2025-01-02'
            self.update_date = '2025-01-03'
            self.likes = '999'
            self.views = '12K'
            self.comment_count = 15
            self.episode_list = [(album_id, '1', '第1话')]
            self._photos = [_FakePhoto(album_id, 1, '第1话', self)]

        def __len__(self):
            return len(self._photos)

        def __getitem__(self, idx):
            return self._photos[idx]

    album = _FakeAlbum()
    return album, album[0]


class _FakeJmClient:
    def __init__(self):
        self.requested = []

    def get_album_detail(self, jm_id):
        self.requested.append(str(jm_id))
        album, _ = _fake_album_and_photo(str(jm_id))
        return album


@pytest.fixture(autouse=True)
def isolated_user_data(tmp_path, monkeypatch):
    home = tmp_path / '_home'
    home.mkdir(exist_ok=True)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('USERPROFILE', str(home))


def _make_client(root_dir):
    server = JmServer(str(root_dir), '')
    server.register_routes()
    server.app.config['TESTING'] = True
    return server, server.app.test_client()


def test_infer_jm_id_from_dirname():
    assert infer_jm_id_from_dirname('[JM422866] 测试标题') == '422866'
    assert infer_jm_id_from_dirname('[422866]测试标题') == '422866'
    assert infer_jm_id_from_dirname('422866') == '422866'
    assert infer_jm_id_from_dirname('422866_测试') == '422866'
    assert infer_jm_id_from_dirname('普通目录名无编号') is None


def test_metadata_store_formats_priority_and_cache(tmp_path):
    comic_dir = tmp_path / 'comic_a'
    comic_dir.mkdir()
    store = MetadataStore()

    # 1. OPF fallback (supports opf:scheme="jmcomic", calibre:series & ISO date)
    opf = comic_dir / 'metadata.opf'
    opf.write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:opf="http://www.idpf.org/2007/opf">'
        '<metadata><dc:title>OPF书名</dc:title><dc:creator>OPF作者</dc:creator>'
        '<dc:subject>标签1</dc:subject><dc:date>2025-06-08T00:00:00+00:00</dc:date>'
        '<dc:identifier opf:scheme="jmcomic">10001</dc:identifier>'
        '<meta name="calibre:series" content="OPF系列"/></metadata></package>',
        encoding='utf-8',
    )
    meta_opf = store.read_dir_metadata(str(comic_dir))
    assert meta_opf['format'] == 'opf'
    assert meta_opf['album_id'] == '10001'
    assert meta_opf['name'] == 'OPF书名'
    assert meta_opf['authors'] == ['OPF作者']
    assert meta_opf['works'] == ['OPF系列']
    assert meta_opf['pub_date'] == '2025-06-08'

    # 2. ComicInfo.xml overrides OPF (including multi-chapter Number/Count)
    xml = comic_dir / 'ComicInfo.xml'
    xml.write_text(
        '<ComicInfo><Series>XML主标题</Series><Title>第2话 续章</Title>'
        '<Number>2</Number><Count>3</Count><PageCount>42</PageCount>'
        '<Writer>作者X</Writer><Tags>纯爱, 汉化</Tags>'
        '<Notes>album_id=20002; photo_id=20003</Notes></ComicInfo>',
        encoding='utf-8',
    )
    meta_xml = store.read_dir_metadata(str(comic_dir))
    assert meta_xml['format'] == 'comicinfo'
    assert meta_xml['album_id'] == '20002'
    assert meta_xml['name'] == 'XML主标题'
    assert meta_xml['episode_count'] == 3
    assert meta_xml['photo']['photo_id'] == '20003'
    assert meta_xml['tags'] == ['纯爱', '汉化']
    summary_xml = summarize_metadata(meta_xml, dirname='fallback')
    assert summary_xml['display_title'] == 'XML主标题 · 第2话 续章'
    assert summary_xml['stats_label'] == '第2话 · 42P'
    assert summary_xml['is_jm_source'] is True
    assert summary_xml['stamp_label'] == 'JM'
    assert summary_xml['format_badge'] == 'XML'

    # External non-JM ComicInfo (even with 18comic.example.com/album/<id>) stays neutral XML stamp
    ext_dir = tmp_path / 'ext_comic'
    ext_dir.mkdir()
    (ext_dir / 'ComicInfo.xml').write_text(
        '<ComicInfo><Title>外部画集</Title><Writer>独立画师</Writer>'
        '<Web>https://18comic.example.com/album/123456</Web></ComicInfo>',
        encoding='utf-8',
    )
    summary_ext = summarize_metadata(store.read_dir_metadata(str(ext_dir)), dirname='ext_comic')
    assert summary_ext['album_id'] == ''
    assert summary_ext['is_jm_source'] is False
    assert summary_ext['stamp_label'] == 'XML'
    assert summary_ext['format_badge'] == ''

    # 3. meta_jm.json overrides ComicInfo.xml
    jsn = comic_dir / 'meta_jm.json'
    jsn.write_text(
        json.dumps({
            'schema_version': 1,
            'album_id': '25005',
            'name': 'JSON标题',
            'authors': ['作者J'],
            'tags': ['单行本'],
            'page_count': 64,
        }, ensure_ascii=False),
        encoding='utf-8',
    )
    meta_json = store.read_dir_metadata(str(comic_dir))
    assert meta_json['format'] == 'json'
    assert meta_json['album_id'] == '25005'
    assert summarize_metadata(meta_json)['stats_label'] == '64P'

    # 4. meta_jm.yml has top priority & updates when file changes
    yml = comic_dir / 'meta_jm.yml'
    yml.write_text(
        "schema_version: 1\nalbum_id: '30003'\nname: YAML标题\nauthors:\n  - 作者Y\ntags:\n  - 精选\n",
        encoding='utf-8',
    )
    meta_yml = store.read_dir_metadata(str(comic_dir))
    assert meta_yml['format'] == 'yaml'
    assert meta_yml['album_id'] == '30003'
    assert meta_yml['name'] == 'YAML标题'

    # Modify file (different size -> cache miss -> reloads)
    yml.write_text(
        "schema_version: 1\nalbum_id: '30003'\nname: YAML更新标题\nauthors:\n  - 作者Y\ntags:\n  - 精选\n  - 新增\n",
        encoding='utf-8',
    )
    meta_yml2 = store.read_dir_metadata(str(comic_dir))
    assert meta_yml2['name'] == 'YAML更新标题'
    assert meta_yml2['tags'] == ['精选', '新增']


def test_build_display_title_and_stats_label():
    single = {'name': '单话本子', 'page_count': 24, 'episodes': [{'photo_id': '1', 'index': 1, 'title': '单话本子'}]}
    assert build_display_title(single, dirname='dir1') == '单话本子'
    assert format_meta_stats_label(single) == '24P'

    ch1 = {
        'name': '连载本子',
        'page_count': 36,
        'episodes': [{'photo_id': '10', 'index': 1, 'title': '序章'}, {'photo_id': '11', 'index': 2, 'title': '终章'}],
        'photo': {'photo_id': '10', 'index': 1, 'title': '序章'},
    }
    assert build_display_title(ch1, dirname='dir2') == '连载本子 · 序章'
    assert format_meta_stats_label(ch1) == '第1话 · 36P'
    assert format_meta_stats_label(ch1, local_image_count=4) == '第1话 · 4张 / 36P'

    ch2 = dict(ch1, photo={'photo_id': '11', 'index': 2, 'title': '连载本子'})
    assert build_display_title(ch2, dirname='dir3') == '连载本子 · 第2话'
    assert format_meta_stats_label(ch2) == '第2话 · 36P'

    # Album-level multi-chapter summary without specific photo keeps total episode count
    album_only = {
        'name': '连载本子',
        'page_count': 60,
        'episodes': [{'photo_id': '10', 'index': 1, 'title': '序章'}, {'photo_id': '11', 'index': 2, 'title': '终章'}],
    }
    assert format_meta_stats_label(album_only) == '60P · 2话'
    assert format_meta_stats_label(single, local_image_count=4) == '4张 / 24P'
    assert format_meta_stats_label(single, local_image_count=24) == '24P'

    assert build_display_title({'name': ''}, dirname='[JM999] 原目录') == '[JM999] 原目录'


def test_non_utf8_and_corrupt_metadata_files_do_not_crash(tmp_path):
    store = MetadataStore()

    # 1. Corrupt non-UTF-8 YAML falls back cleanly to ComicInfo.xml (UTF-16 encoded!)
    comic_dir = tmp_path / 'utf16_comic'
    _create_img(str(comic_dir / '001.jpg'))
    (comic_dir / 'meta_jm.yml').write_bytes(b'\xff\xfe\x80\x81invalid-utf8')
    xml_text = (
        '<?xml version="1.0" encoding="utf-16"?>'
        '<ComicInfo><Series>UTF16漫画</Series><Title>第2话</Title>'
        '<Number>2</Number><Count>4</Count><Notes>album_id=888888</Notes></ComicInfo>'
    )
    (comic_dir / 'ComicInfo.xml').write_bytes(xml_text.encode('utf-16'))

    meta = store.read_dir_metadata(str(comic_dir))
    assert meta is not None
    assert meta['format'] == 'comicinfo'
    assert meta['album_id'] == '888888'
    assert meta['name'] == 'UTF16漫画'
    assert meta['episode_count'] == 4

    # 2. Only a corrupt non-UTF-8 file in directory still returns 200 on list_files
    corrupt_dir = tmp_path / 'corrupt_only'
    _create_img(str(corrupt_dir / '001.jpg'))
    (corrupt_dir / 'meta_jm.json').write_bytes(b'\x80\x81\xfe\xff')
    _, client = _make_client(tmp_path)
    resp = client.get(f'/api/list_files?path={tmp_path}')
    assert resp.status_code == 200
    by_name = {f['name']: f for f in resp.get_json()['files']}
    assert by_name['utf16_comic']['meta']['album_id'] == '888888'
    assert by_name['corrupt_only']['meta'] is None


def test_visible_in_listing_and_rendered_in_pages_and_zip(tmp_path):
    comics_root = tmp_path / 'comics'
    comic_dir = comics_root / '[JM422866] 测试本子'
    _create_img(str(comic_dir / '00001.jpg'))
    (comic_dir / 'meta_jm.yml').write_text(
        "schema_version: 1\nalbum_id: '422866'\nname: 真实漫画名\nauthors:\n  - 知名画师\ntags:\n  - 汉化\n  - 全彩\n",
        encoding='utf-8',
    )
    (comic_dir / 'ComicInfo.xml').write_text('<ComicInfo><Title>真实漫画名</Title></ComicInfo>', encoding='utf-8')

    _, client = _make_client(comics_root)

    # Inside comic_dir, metadata files are visible in listing AND currentMeta is returned
    resp_inner = client.get(f'/api/list_files?path={comic_dir}')
    assert resp_inner.status_code == 200
    inner_data = resp_inner.get_json()
    names = [f['name'] for f in inner_data['files']]
    assert '00001.jpg' in names
    assert 'meta_jm.yml' in names
    assert 'ComicInfo.xml' in names
    assert inner_data['currentMeta']['album_id'] == '422866'
    assert inner_data['currentCanJmView'] is True

    # Directory page renders the top metadata card when current dir has metadata
    html_inner = client.get(f'/?path={comic_dir}').get_data(as_text=True)
    assert 'id="dirMetaCard"' in html_inner
    assert 'id="currentDirMetaConfig"' in html_inner
    assert '"album_id": "422866"' in html_inner

    # Parent listing exposes compact meta summary
    resp_root = client.get(f'/api/list_files?path={comics_root}')
    assert resp_root.status_code == 200
    root_items = resp_root.get_json()['files']
    assert len(root_items) == 1
    assert root_items[0]['meta']['album_id'] == '422866'
    assert root_items[0]['meta']['authors'] == ['知名画师']
    assert root_items[0]['meta']['tags'] == ['汉化', '全彩']

    # Home HTML includes author/tag chips & filter bar placeholder
    html_index = client.get(f'/?path={comics_root}').get_data(as_text=True)
    assert '知名画师' in html_index
    assert 'data-meta-tags="汉化, 全彩"' in html_index
    assert 'data-more-action="backfill-meta"' in html_index

    # Reader HTML includes metadata panel and JSON config
    html_view = client.get(f'/jm_view?path={comic_dir}').get_data(as_text=True)
    assert 'id="readerMetaOverlay"' in html_view
    assert 'id="tMeta"' in html_view
    assert '422866' in html_view

    # api_download_zip bundles images AND metadata files
    resp_zip = client.get(f'/api/download_zip?path={comic_dir}')
    assert resp_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp_zip.data), 'r') as zf:
        znames = set(zf.namelist())
        assert '00001.jpg' in znames
        assert 'meta_jm.yml' in znames
        assert 'ComicInfo.xml' in znames


def test_api_metadata_and_backfill(tmp_path, monkeypatch):
    comic_dir = tmp_path / '[422866] 老本子'
    _create_img(str(comic_dir / '00001.jpg'))
    server, client = _make_client(tmp_path)

    # GET before backfill
    r1 = client.get(f'/api/metadata?path={comic_dir}')
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1['metadata'] is None
    assert d1['inferred_jm_id'] == '422866'

    # Mock jmcomic option client for backfill
    fake_jm_client = _FakeJmClient()
    server.jm_option = SimpleNamespace(build_jm_client=lambda: fake_jm_client)

    r2 = client.post('/api/metadata/backfill', json={'path': str(comic_dir)})
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2['status'] == 'ok'
    assert d2['jm_id'] == '422866'
    assert d2['metadata']['name'] == '测试补全漫画'
    assert d2['metadata']['episodes'][0]['downloaded'] is True
    assert os.path.normcase(d2['metadata']['episodes'][0]['local_path']) == os.path.normcase(os.path.abspath(str(comic_dir)))
    assert (comic_dir / 'meta_jm.yml').is_file()
    assert fake_jm_client.requested == ['422866']


def test_cli_backfill_meta_dry_run_and_execute(tmp_path):
    d1 = tmp_path / '[JM111222] 存量一'
    d2 = tmp_path / '无编号目录'
    d3 = tmp_path / '333444'
    _create_img(str(d1 / '001.jpg'))
    _create_img(str(d2 / '001.jpg'))
    _create_img(str(d3 / '001.jpg'))
    (d3 / 'meta_jm.yml').write_text("album_id: '333444'\nname: 已有\n", encoding='utf-8')

    # Dry run: zero network calls, zero files written
    dry_report = cli.run_backfill_cli([str(tmp_path), '--dry-run'])
    assert len(dry_report['planned']) == 1
    assert dry_report['planned'][0]['jm_id'] == '111222'
    assert len(dry_report['skipped_exists']) == 1
    assert len(dry_report['skipped_no_id']) == 1
    assert not (d1 / 'meta_jm.yml').exists()

    # Actual execution with fake client
    fake_client = _FakeJmClient()
    report = backfill_tree_metadata(str(tmp_path), client=fake_client)
    assert len(report['succeeded']) == 1
    assert (d1 / 'meta_jm.yml').is_file()
    assert fake_client.requested == ['111222']


def test_stream_download_enables_metadata_by_default_without_mutating_option(tmp_path, monkeypatch):
    import queue
    import jmcomic

    recorded = []

    def fake_download_album(self_opt, album_id, *args, **kwargs):
        recorded.append((album_id, self_opt.download.get('metadata'), self_opt))

    monkeypatch.setattr(jmcomic.JmOption, 'download_album', fake_download_album)

    # Case 1: user option has metadata=None -> copies option and enables ['jms']
    user_opt = jmcomic.JmOption.construct({
        'dir_rule': {'rule': 'Bd / Pname', 'base_dir': str(tmp_path)},
    })
    server = JmServer(str(tmp_path), '', jm_option=user_opt)
    server.jm_log_msg_queue = queue.Queue()
    server.invoke_jmcomic_download_album('422866', '--END--')
    assert user_opt.download.get('metadata') is None  # original untouched!
    assert recorded[-1][0] == '422866'
    assert recorded[-1][1] == ['jms']
    assert recorded[-1][2] is not user_opt

    # Case 2: user explicitly disabled metadata=False -> respected!
    opt_disabled = jmcomic.JmOption.construct({
        'dir_rule': {'rule': 'Bd / Pname', 'base_dir': str(tmp_path)},
        'download': {'metadata': False},
    })
    server2 = JmServer(str(tmp_path), '', jm_option=opt_disabled)
    server2.jm_log_msg_queue = queue.Queue()
    server2.invoke_jmcomic_download_album('422866', '--END--')
    assert recorded[-1][1] is False
    assert recorded[-1][2] is opt_disabled

    # Case 3: user explicitly configured plugins.after_photo metadata (e.g. jms_format=json) -> NOT overridden!
    opt_json = jmcomic.JmOption.construct({
        'dir_rule': {'rule': 'Bd / Pname', 'base_dir': str(tmp_path)},
        'plugins': {
            'after_photo': [{'plugin': 'metadata', 'kwargs': {'targets': ['jms'], 'jms_format': 'json'}}],
        },
    })
    server3 = JmServer(str(tmp_path), '', jm_option=opt_json)
    server3.jm_log_msg_queue = queue.Queue()
    server3.invoke_jmcomic_download_album('422866', '--END--')
    assert recorded[-1][1] is None
    assert recorded[-1][2] is opt_json


def test_backfill_targets_validation_and_legacy_fallback(tmp_path, monkeypatch):
    import jmcomic
    from jm_view_server.metadata import backfill_dir_metadata

    comic_dir = tmp_path / '[422866] 测试回填'
    _create_img(str(comic_dir / '00001.jpg'))
    server, client = _make_client(tmp_path)
    fake_jm_client = _FakeJmClient()
    server.jm_option = SimpleNamespace(build_jm_client=lambda: fake_jm_client)

    # Empty targets list rejected with 400 (not silently falling back to jms)
    r_empty = client.post('/api/metadata/backfill', json={'path': str(comic_dir), 'targets': []})
    assert r_empty.status_code == 400

    # Single string target works in Python API
    res_xml = backfill_dir_metadata(str(comic_dir), targets='comicinfo', client=fake_jm_client)
    assert res_xml['status'] == 'ok'
    assert (comic_dir / 'ComicInfo.xml').is_file()

    # Legacy jmcomic without write_photo_metadata_files rejects non-jms targets explicitly
    monkeypatch.delattr(jmcomic, 'write_photo_metadata_files', raising=False)
    with pytest.raises(ValueError, match='comicinfo'):
        backfill_dir_metadata(str(comic_dir), targets=['comicinfo'], client=fake_jm_client)

    # Legacy jmcomic without composable read/write helpers still reads & writes meta_jm.yml cleanly
    for attr in ('find_metadata_files', 'read_metadata_file', 'parse_metadata_yaml', 'parse_metadata_json'):
        monkeypatch.delattr(jmcomic, attr, raising=False)
    fallback_dir = tmp_path / '[422866] 旧版回退'
    _create_img(str(fallback_dir / '00001.jpg'))
    res_fallback = backfill_dir_metadata(str(fallback_dir), targets=['jms'], client=fake_jm_client)
    assert res_fallback['status'] == 'ok'
    yml_file = fallback_dir / 'meta_jm.yml'
    assert yml_file.is_file()
    raw_text = yml_file.read_text(encoding='utf-8')
    assert '\nphotos:' not in raw_text
    assert 'photos' not in res_fallback['metadata']
    assert res_fallback['metadata']['name'] == '测试补全漫画'
    assert res_fallback['metadata']['photo']['photo_id'] == '422866'


def test_inferred_jm_id_batch_backfill_api_and_image_counts(tmp_path):
    pending_dir = tmp_path / '[JM422866] 待补全'
    plain_dir = tmp_path / '普通相册'
    annotated_dir = tmp_path / '[JM111222] 已有信息'
    for d in (pending_dir, plain_dir, annotated_dir):
        _create_img(str(d / '001.jpg'))
        _create_img(str(d / '002.jpg'))
    (annotated_dir / 'meta_jm.yml').write_text(
        "schema_version: 1\nalbum_id: '111222'\nname: 已有漫画\npage_count: 18\n",
        encoding='utf-8',
    )

    server, client = _make_client(tmp_path)
    fake_jm_client = _FakeJmClient()
    server.jm_option = SimpleNamespace(build_jm_client=lambda: fake_jm_client)

    # /api/list_files attaches inferred_jm_id ONLY for unannotated JM-ID dirs
    resp_list = client.get(f'/api/list_files?path={tmp_path}')
    assert resp_list.status_code == 200
    by_name = {f['name']: f for f in resp_list.get_json()['files']}
    assert by_name['[JM422866] 待补全']['meta'] is None
    assert by_name['[JM422866] 待补全']['inferred_jm_id'] == '422866'
    assert by_name['普通相册']['meta'] is None
    assert by_name['普通相册']['inferred_jm_id'] is None
    assert by_name['[JM111222] 已有信息']['meta'] is not None
    assert by_name['[JM111222] 已有信息']['inferred_jm_id'] is None

    # Current-dir image count exposed on /api/list_files, /api/metadata, and /api/jm_images
    inner_list = client.get(f'/api/list_files?path={annotated_dir}').get_json()
    assert inner_list['currentDirImageCount'] == 2
    meta_api = client.get(f'/api/metadata?path={annotated_dir}').get_json()
    assert meta_api['dir_image_count'] == 2
    jm_imgs = client.get(f'/api/jm_images?path={annotated_dir}').get_json()
    assert jm_imgs['dir_image_count'] == 2

    # HTML copy checks: 文件夹, 补全信息, 批量补全漫画信息, 行按钮, and Comic Metadata kicker
    html_root = client.get(f'/?path={tmp_path}').get_data(as_text=True)
    assert 'data-pending-backfill' in html_root
    assert '批量补全漫画信息' in html_root
    assert '行按钮' in html_root
    assert '>文件夹<' in html_root
    html_reader = client.get(f'/jm_view?path={annotated_dir}').get_data(as_text=True)
    assert 'Comic Metadata' in html_reader
    assert '"dirImageCount": 2' in html_reader

    # Validation for recursive / dry_run flags & file-path guard in batch mode
    assert client.post('/api/metadata/backfill', json={'path': str(tmp_path), 'recursive': 'yes'}).status_code == 400
    assert client.post('/api/metadata/backfill', json={'path': str(tmp_path), 'dry_run': 1}).status_code == 400
    assert client.post('/api/metadata/backfill', json={
        'path': str(pending_dir / '001.jpg'),
        'recursive': True,
        'dry_run': True,
    }).status_code == 400
    assert client.post('/api/metadata/backfill', json={
        'path': str(pending_dir / '001.jpg'),
        'recursive': False,
        'dry_run': False,
    }).status_code == 400

    # Non-recursive batch preview vs execute stay consistent (recursive=False, dry_run=True/False)
    r_nonrec_dry = client.post('/api/metadata/backfill', json={
        'path': str(tmp_path),
        'recursive': False,
        'dry_run': True,
    })
    assert r_nonrec_dry.status_code == 200
    assert len(r_nonrec_dry.get_json()['planned']) == 1

    # Batch dry-run preview does not hit network or write files
    r_dry = client.post('/api/metadata/backfill', json={
        'path': str(tmp_path),
        'recursive': True,
        'dry_run': True,
    })
    assert r_dry.status_code == 200
    d_dry = r_dry.get_json()
    assert d_dry['status'] == 'ok'
    assert d_dry['dry_run'] is True
    assert d_dry['total_dirs'] == 3
    assert len(d_dry['planned']) == 1
    assert d_dry['planned'][0]['jm_id'] == '422866'
    assert len(d_dry['skipped_exists']) == 1
    assert len(d_dry['skipped_no_id']) == 1
    assert fake_jm_client.requested == []
    assert not (pending_dir / 'meta_jm.yml').exists()

    # Non-recursive batch execute (recursive=False, dry_run=False) routes to batch handler, not single-dir 400
    r_nonrec_run = client.post('/api/metadata/backfill', json={
        'path': str(tmp_path),
        'recursive': False,
        'dry_run': False,
    })
    assert r_nonrec_run.status_code == 200
    d_nonrec_run = r_nonrec_run.get_json()
    assert d_nonrec_run['status'] == 'ok'
    assert len(d_nonrec_run['succeeded']) == 1
    assert len(d_nonrec_run['skipped_exists']) == 1
    assert (pending_dir / 'meta_jm.yml').is_file()
    refreshed = {f['name']: f for f in client.get(f'/api/list_files?path={tmp_path}').get_json()['files']}
    assert refreshed['[JM422866] 待补全']['meta'] is not None
    assert refreshed['[JM422866] 待补全']['inferred_jm_id'] is None

    # Recursive batch execute on nested pending dir writes meta_jm.yml & invalidates cache
    nested_pending = tmp_path / 'sub' / '[JM555666] 嵌套待补全'
    _create_img(str(nested_pending / '001.jpg'))
    r_run = client.post('/api/metadata/backfill', json={
        'path': str(tmp_path),
        'recursive': True,
        'dry_run': False,
    })
    assert r_run.status_code == 200
    d_run = r_run.get_json()
    assert d_run['status'] == 'ok'
    assert len(d_run['succeeded']) == 1
    assert d_run['succeeded'][0]['jm_id'] == '555666'
    assert (nested_pending / 'meta_jm.yml').is_file()
    refreshed_sub = {f['name']: f for f in client.get(f'/api/list_files?path={tmp_path / "sub"}').get_json()['files']}
    assert refreshed_sub['[JM555666] 嵌套待补全']['meta'] is not None
    assert refreshed_sub['[JM555666] 嵌套待补全']['inferred_jm_id'] is None


def test_api_metadata_raw_preview_and_validation(tmp_path):
    comic_dir = tmp_path / 'preview_comic'
    comic_dir.mkdir()
    yml_file = comic_dir / 'meta_jm.yml'
    yml_file.write_text("schema_version: 1\nalbum_id: '422866'\nname: 原文预览漫画\n", encoding='utf-8')
    xml_file = comic_dir / 'ComicInfo.xml'
    xml_file.write_bytes('<?xml version="1.0" encoding="utf-16"?><ComicInfo><Title>UTF16标题</Title></ComicInfo>'.encode('utf-16'))
    note_file = comic_dir / 'secret.txt'
    note_file.write_text('not metadata', encoding='utf-8')

    server, client = _make_client(tmp_path)

    # Valid UTF-8 YAML preview + working download_url
    r_yml = client.get('/api/metadata/raw', query_string={'path': str(yml_file)})
    assert r_yml.status_code == 200
    d_yml = r_yml.get_json()
    assert d_yml['filename'] == 'meta_jm.yml'
    assert d_yml['format'] == 'yaml'
    assert '原文预览漫画' in d_yml['content']
    assert 'download=1' in d_yml['download_url']
    r_dl = client.get(d_yml['download_url'])
    assert r_dl.status_code == 200
    assert 'attachment' in r_dl.headers.get('Content-Disposition', '').lower()

    # Valid UTF-16 XML preview (with BOM)
    r_xml = client.get('/api/metadata/raw', query_string={'path': str(xml_file)})
    assert r_xml.status_code == 200
    d_xml = r_xml.get_json()
    assert d_xml['filename'] == 'ComicInfo.xml'
    assert d_xml['format'] == 'comicinfo'
    assert 'UTF16标题' in d_xml['content']

    # BOM-less ASCII UTF-16LE and UTF-16BE decode cleanly with zero embedded NUL bytes
    le_file = comic_dir / 'meta_jm.json'
    le_file.write_bytes('{"name":"ASCII-UTF16-LE"}'.encode('utf-16-le'))
    r_le = client.get('/api/metadata/raw', query_string={'path': str(le_file)})
    assert r_le.status_code == 200
    assert r_le.get_json()['content'] == '{"name":"ASCII-UTF16-LE"}'
    assert '\x00' not in r_le.get_json()['content']

    be_file = comic_dir / 'metadata.opf'
    be_file.write_bytes('<package><title>ASCII-UTF16-BE</title></package>'.encode('utf-16-be'))
    r_be = client.get('/api/metadata/raw', query_string={'path': str(be_file)})
    assert r_be.status_code == 200
    assert r_be.get_json()['content'] == '<package><title>ASCII-UTF16-BE</title></package>'
    assert '\x00' not in r_be.get_json()['content']

    # Non-metadata filename rejected with 400; missing metadata file returns 404
    assert client.get('/api/metadata/raw', query_string={'path': str(note_file)}).status_code == 400
    os.remove(be_file)
    assert client.get('/api/metadata/raw', query_string={'path': str(be_file)}).status_code == 404

    # Auth guard respected when password is set
    server.password = 'secret'
    assert client.get('/api/metadata/raw', query_string={'path': str(yml_file)}).status_code == 401


def test_default_natural_sort_collection_root_and_local_image_count(tmp_path):
    # Top-level shelf has multiple albums + a multi-chapter collection
    standalone = tmp_path / '[JM111222] 单行本'
    for name in ('00010.jpg', '00001.jpg', '00004.jpg', '00002.jpg'):
        _create_img(str(standalone / name))
    (standalone / 'meta_jm.yml').write_text(
        "schema_version: 1\nalbum_id: '111222'\nname: 单行本作品\npage_count: 50\n",
        encoding='utf-8',
    )

    series = tmp_path / '连载合集示例'
    ch1 = series / '第1话_序幕'
    ch2 = series / '第2话_续章'
    ch10 = series / '第10话_终章'
    for idx, ch_dir in ((1, ch1), (2, ch2), (10, ch10)):
        _create_img(str(ch_dir / '00002.jpg'))
        _create_img(str(ch_dir / '00001.jpg'))
        (ch_dir / 'meta_jm.yml').write_text(
            f"schema_version: 1\nalbum_id: '900001'\nname: 连载大作\npage_count: 60\n"
            f"episodes:\n"
            f"  - {{photo_id: '900001', index: 1, title: '序幕'}}\n"
            f"  - {{photo_id: '900002', index: 2, title: '续章'}}\n"
            f"  - {{photo_id: '900010', index: 10, title: '终章'}}\n"
            f"photo: {{photo_id: '9000{idx:02d}', index: {idx}, title: '第{idx}话', page_count: 28}}\n",
            encoding='utf-8',
        )
    # Force mtime order opposite to natural order to prove natural ascending sort wins
    os.utime(ch1, (1700000100, 1700000100))
    os.utime(ch2, (1700000200, 1700000200))
    os.utime(ch10, (1700000300, 1700000300))

    _, client = _make_client(tmp_path)

    # 1. Top-level shelf keeps default ('date', 'desc') & exposes collection root cover + first_readable_path
    root_data = client.get('/api/list_files', query_string={'path': str(tmp_path)}).get_json()
    assert root_data['default_sort_field'] == 'date'
    assert root_data['default_sort_dir'] == 'desc'
    by_name = {f['name']: f for f in root_data['files']}
    assert by_name['[JM111222] 单行本']['local_image_count'] == 4
    assert by_name['[JM111222] 单行本']['meta']['stats_label'] == '4张 / 50P'
    series_item = by_name['连载合集示例']
    assert series_item['local_image_count'] == 0
    assert series_item['chapter_count'] == 3
    assert os.path.normcase(os.path.abspath(series_item['first_readable_path'])) == os.path.normcase(os.path.abspath(str(ch1)))
    assert series_item['cover_thumb'].startswith('/api/thumb?path=')

    # 2. Multi-chapter collection directory defaults to ('name', 'asc'): 第1话 -> 第2话 -> 第10话
    series_data = client.get('/api/list_files', query_string={'path': str(series)}).get_json()
    assert series_data['default_sort_field'] == 'name'
    assert series_data['default_sort_dir'] == 'asc'
    assert [f['name'] for f in series_data['files']] == ['第1话_序幕', '第2话_续章', '第10话_终章']
    assert series_data['files'][0]['meta']['stats_label'] == '第1话 · 2张 / 28P'
    assert series_data['files'][1]['meta']['stats_label'] == '第2话 · 2张 / 28P'

    # 3. Comic image directory defaults to ('name', 'asc'): 00001.jpg -> 00002.jpg -> 00004.jpg -> 00010.jpg
    comic_data = client.get('/api/list_files', query_string={'path': str(standalone)}).get_json()
    assert comic_data['default_sort_field'] == 'name'
    assert comic_data['default_sort_dir'] == 'asc'
    img_names = [f['name'] for f in comic_data['files'] if f['name'].endswith('.jpg')]
    assert img_names == ['00001.jpg', '00002.jpg', '00004.jpg', '00010.jpg']


def test_attach_episode_local_paths_and_reader_metadata(tmp_path):
    series = tmp_path / '连载合集'
    ch1 = series / '第1话_序幕'
    ch2 = series / '第2话_续章'
    ch3_empty = series / '第3话_空目录'
    _create_img(str(ch1 / '001.jpg'))
    _create_img(str(ch2 / '001.jpg'))
    ch3_empty.mkdir(parents=True)
    meta_yaml = (
        "schema_version: 1\nalbum_id: '777001'\nname: 连载主标题\n"
        "episodes:\n"
        "  - {photo_id: '777001', index: 1, title: '序幕'}\n"
        "  - {photo_id: '777002', index: 2, title: '续章'}\n"
        "  - {photo_id: '777003', index: 3, title: '未下载章节'}\n"
    )
    (ch1 / 'meta_jm.yml').write_text(meta_yaml + "photo: {photo_id: '777001', index: 1, title: '序幕'}\n", encoding='utf-8')
    (ch2 / 'meta_jm.yml').write_text(meta_yaml + "photo: {photo_id: '777002', index: 2, title: '续章'}\n", encoding='utf-8')
    # Empty sibling directory without images must NOT be marked downloaded
    (ch3_empty / 'meta_jm.yml').write_text(meta_yaml + "photo: {photo_id: '777003', index: 3, title: '未下载章节'}\n", encoding='utf-8')

    store = MetadataStore()
    raw_ch1 = store.read_dir_metadata(str(ch1))
    enriched = attach_episode_local_paths(raw_ch1, str(ch1), metadata_store=store)
    assert 'local_path' not in raw_ch1['episodes'][0]  # cached dict not mutated
    assert enriched['episodes'][0]['downloaded'] is True
    assert os.path.normcase(enriched['episodes'][0]['local_path']) == os.path.normcase(os.path.abspath(str(ch1)))
    assert enriched['episodes'][1]['downloaded'] is True
    assert os.path.normcase(enriched['episodes'][1]['local_path']) == os.path.normcase(os.path.abspath(str(ch2)))
    assert enriched['episodes'][2]['downloaded'] is False
    assert enriched['episodes'][2]['local_path'] is None

    _, client = _make_client(tmp_path)
    meta_resp = client.get('/api/metadata', query_string={'path': str(ch1)}).get_json()
    assert meta_resp['metadata']['episodes'][1]['downloaded'] is True
    assert meta_resp['metadata']['episodes'][2]['downloaded'] is False

    # Reader page HTML embeds enriched episodes with local_path & downloaded
    reader_html = client.get('/jm_view', query_string={'path': str(ch1)}).get_data(as_text=True)
    assert '"downloaded": true' in reader_html
    assert '"downloaded": false' in reader_html


def test_blindbox_metadata_enrichment_and_backfill_no_id_dirs(tmp_path):
    annotated = tmp_path / '第1话_序幕'
    unrecognized = tmp_path / '本地无编号相册'
    _create_img(str(annotated / '001.jpg'))
    _create_img(str(annotated / '002.jpg'))
    _create_img(str(unrecognized / '001.jpg'))
    _create_img(str(unrecognized / '002.jpg'))
    (annotated / 'meta_jm.yml').write_text(
        "schema_version: 1\nalbum_id: '654321'\nname: 正式盲盒漫画\n"
        "authors:\n  - 盲盒画师\ntags:\n  - 纯爱\n  - 全彩\n"
        "episodes:\n  - {photo_id: '654321', index: 1, title: '序幕'}\n  - {photo_id: '654322', index: 2, title: '续章'}\n"
        "photo: {photo_id: '654321', index: 1, title: '序幕'}\n",
        encoding='utf-8',
    )

    _, client = _make_client(tmp_path)
    bb = client.get('/api/blindbox', query_string={'path': str(tmp_path)}).get_json()
    by_title = {item['title']: item for item in bb['albums']}
    assert by_title['第1话_序幕']['display_title'] == '正式盲盒漫画 · 序幕'
    assert by_title['第1话_序幕']['album_id'] == '654321'
    assert by_title['第1话_序幕']['authors'] == ['盲盒画师']
    assert by_title['第1话_序幕']['tags'] == ['纯爱', '全彩']
    assert 'display_title' not in by_title['本地无编号相册']

    # Batch backfill reports no_id_dirs cleanly
    dry = client.post('/api/metadata/backfill', json={'path': str(tmp_path), 'recursive': True, 'dry_run': True}).get_json()
    assert dry['no_id_dirs'] == ['本地无编号相册']


def test_loopback_host_display_and_auth_enabled_flag(tmp_path, monkeypatch):
    from jm_view_server.routes import pages

    monkeypatch.setattr(pages, 'get_lan_ip', lambda: '192.0.2.10')

    # Loopback bind host displays 127.0.0.1:<port> instead of virtual adapter IP
    s_local = JmServer(str(tmp_path), '', host='127.0.0.1', port=18765)
    s_local.register_routes()
    c_local = s_local.app.test_client()
    html_local = c_local.get('/').get_data(as_text=True)
    assert '127.0.0.1:18765' in html_local
    assert '192.0.2.10:18765' not in html_local
    assert c_local.get('/api/info').get_json()['auth_enabled'] is False

    # localhost also maps to 127.0.0.1, and password enables auth_enabled
    s_localhost = JmServer(str(tmp_path), 'pw123', host='localhost', port=18766)
    s_localhost.register_routes()
    assert s_localhost.get_display_host(lambda: '192.0.2.10') == '127.0.0.1'
    assert s_localhost.app.test_client().get('/api/info').get_json()['auth_enabled'] is True

    # IPv6 loopback preserves ::1 bracketed as [::1]:<port>
    s_v6 = JmServer(str(tmp_path), '', host='::1', port=18768)
    s_v6.register_routes()
    assert s_v6.get_display_host(lambda: '192.0.2.10') == '[::1]'
    html_v6 = s_v6.app.test_client().get('/').get_data(as_text=True)
    assert '[::1]:18768' in html_v6
    assert '127.0.0.1:18768' not in html_v6
    msg_v6 = s_v6.app.test_client().get('/message').get_data(as_text=True)
    assert '[::1]:18768' in msg_v6

    # 0.0.0.0 keeps LAN IP
    s_lan = JmServer(str(tmp_path), '', host='0.0.0.0', port=18767)
    s_lan.register_routes()
    assert '192.0.2.10:18767' in s_lan.app.test_client().get('/').get_data(as_text=True)


def test_episode_fuzzy_match_does_not_steal_later_exact_and_rejects_js_source_url(tmp_path):
    series = tmp_path / '模糊章节防抢占'
    ep2_dir = series / '序章 后篇'
    ep2_dir.mkdir(parents=True)
    (ep2_dir / '001.jpg').write_bytes(b'\xff\xd8\xff\xd9')
    (ep2_dir / 'meta_jm.yml').write_text(
        "album_id: '770000'\n"
        "name: '模糊章节防抢占'\n"
        "source_url: 'javascript:alert(1)'\n"
        "photo:\n"
        "  photo_id: '770002'\n"
        "  index: 2\n"
        "  title: '序章 后篇'\n"
        "episodes:\n"
        "  - index: 1\n"
        "    photo_id: '770001'\n"
        "    title: '序章'\n"
        "  - index: 2\n"
        "    photo_id: '770002'\n"
        "    title: '序章 后篇'\n",
        encoding='utf-8',
    )
    store = MetadataStore()
    meta = store.read_dir_metadata(str(ep2_dir))
    assert meta['source_url'] == 'https://18comic.vip/album/770000/'
    enriched = attach_episode_local_paths(meta, str(ep2_dir), store)
    eps = enriched['episodes']
    assert eps[0]['downloaded'] is False and eps[0]['local_path'] is None
    assert eps[1]['downloaded'] is True and os.path.normcase(eps[1]['local_path']) == os.path.normcase(str(ep2_dir))
