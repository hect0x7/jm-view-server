"""Real Chrome + loopback JmServer. Set CHROME_PATH to select a Chrome binary."""
import os
import re
from io import BytesIO
from zipfile import ZipFile
import threading
from pathlib import Path
from urllib.parse import urlencode

import jmcomic as jm
import pytest
import yaml
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from jm_view_server import cli
from jm_view_server.app import JmServer

BOOK = '[JM422866] A'
PLAIN = '无编号'
EXISTING = '已有'
POST = '/api/metadata/backfill'
META = 'meta_jm.yml'


class LocalClient:
    def get_album_detail(self, jm_id):
        if jm_id == '999999':
            raise ValueError('未收录')
        if jm_id == '422867':
            jm_id = '422866'  # JM redirects chapter lookups to the parent album.
        return jm.JmAlbumDetail(
            album_id=jm_id, scramble_id='220980', name='测试漫画' + jm_id,
            episode_list=[(jm_id, '1', '序章'), (str(int(jm_id) + 1), '2', '续篇')],
            page_count=18, pub_date='2025-01-02', update_date='2025-01-03',
            likes='987', views='12K', comment_count=15, works=['作品甲'],
            actors=['角色甲'], authors=['作者甲'], tags=['全彩'], description='样本简介',
        )

    def check_photo(self, photo):
        photo.page_arr = ['0.jpg']
        photo.data_original_domain = 'example.org'

    def download_by_image_detail(self, image, img_save_path, decode_image):
        Image.new('RGB', (32, 32)).save(img_save_path)

    def get_photo_detail(self, jm_id, fetch_album=True):
        raise ValueError('未收录该章节')


@pytest.fixture
def library(tmp_path):
    root = tmp_path / 'books'
    for name in (BOOK, PLAIN, EXISTING):
        folder = root / name
        folder.mkdir(parents=True)
        for i in range(3):
            Image.new('RGB', (360, 720), (20, i * 50, 80)).save(folder / f'{i}.jpg')
    (root / EXISTING / META).write_text(
        "album_id: '123456'\nname: 旧标题\nauthors: [作者乙]\ntags: [黑白]\n", encoding='utf8')
    return root


@pytest.fixture
def server(library, monkeypatch, request):
    option = jm.JmOption.default()
    monkeypatch.setattr(option, 'build_jm_client', LocalClient)
    previous_log = jm.JmModuleConfig.EXECUTOR_LOG
    app = JmServer(str(library), '', jm_option=option)
    request.addfinalizer(lambda: setattr(jm.JmModuleConfig, 'EXECUTOR_LOG', previous_log))
    app.register_routes()
    return app


@pytest.fixture
def browser_errors():
    errors = []
    yield errors
    assert not errors


def _resolve_browser_executable():
    env_bin = os.environ.get('CHROME_PATH')
    if env_bin and Path(env_bin).is_file():
        return env_bin
    for candidate in (
        r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    ):
        if Path(candidate).is_file():
            return candidate
    return None


@pytest.fixture
def page(server, browser_errors):
    browser_bin = _resolve_browser_executable()
    with make_server('127.0.0.1', 0, server.app, threaded=True) as http, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=browser_bin)
        thread = threading.Thread(target=http.serve_forever)
        thread.start()
        try:
            context = browser.new_context(base_url=f'http://127.0.0.1:{http.server_port}')
            context.on('console', lambda msg: browser_errors.append((msg.location['url'], msg.text))
                       if msg.type == 'error' else None)
            tab = context.new_page()
            tab.on('pageerror', lambda error: browser_errors.append(str(error)))
            tab.set_default_timeout(4000)
            tab.add_init_script("localStorage.setItem('jmv-onboarding-settings-v1', '1')")
            yield tab
        finally:
            browser.close()
            http.shutdown()
            thread.join()


def load_meta(folder):
    return yaml.load((folder / META).read_text(encoding='utf8'), Loader=yaml.CSafeLoader)


def open_prompt(page, name, update=False):
    page.locator(f'.more-btn[aria-label="{name} 的更多操作"]:visible').click()
    action = page.locator('[data-more-action="backfill-meta"]:visible')
    expect(action).to_have_text('更新漫画信息' if update else '补全漫画信息')
    action.click()
    return page.get_by_placeholder('输入 JM 本子/章节纯数字 ID', exact=False)


def submit(page, label='获取并保存'):
    with page.expect_response('**' + POST) as event:
        page.get_by_role('button', name=label).click()
    response = event.value
    assert response.request.method == 'POST'
    assert response.status == 200


def test_list(page, library, browser_errors):
    page.goto('/')
    posts = []
    page.on('request', lambda r: posts.append(r.url) if r.url.endswith(POST) else None)
    field = open_prompt(page, BOOK)
    expect(field).to_have_value('422866')
    field.fill('abc')
    button = page.get_by_role('button', name='获取并保存')
    button.click()
    expect(page.get_by_text('JM ID 应为纯数字', exact=False)).to_be_visible()
    assert not posts
    field.fill('999999')
    with page.expect_response('**' + POST) as rejected:
        button.click()
    assert rejected.value.status == 400
    expect(page.get_by_text('未收录该章节', exact=False)).to_be_visible()
    expect(button).to_be_enabled()
    # Chrome reports the HTTP 400 itself, independently of JavaScript console.error.
    assert browser_errors == [(rejected.value.url,
                               'Failed to load resource: the server responded with a status of 400 (BAD REQUEST)')]
    browser_errors.pop()
    field.fill('422866')
    with page.expect_navigation():
        submit(page)
    assert len(posts) == 2
    data = load_meta(library / BOOK)
    assert data['album_id'] == '422866' and data['authors'] == ['作者甲']
    assert data['tags'] == ['全彩'] and len(data['episodes']) == 2
    row = page.locator('[data-meta-authors="作者甲"]:visible')
    expect(row).to_have_class(re.compile(r'\bhas-jm-meta\b'))
    expect(row.locator('.jm-stamp')).to_have_text('JM')
    expect(row.locator('.meta-id-text')).to_have_text('422866')
    expect(row).to_contain_text('测试漫画422866 · 序章')
    expect(row).to_contain_text('第1话 · 3张 / 18P')
    expect(row).to_contain_text('全彩')
    expect(page.locator('#metaFilterToggle')).to_be_visible()
    expect(page.locator('#metaFilterBar')).to_be_hidden()
    page.locator('#metaFilterToggle').click()
    expect(page.locator('#metaFilterBar')).to_be_visible()
    with page.expect_navigation():
        expect(open_prompt(page, BOOK, True)).to_have_value('422866')
        submit(page)
    page.goto('/?' + urlencode(dict(path=library / BOOK)))
    expect(page.get_by_text('0.jpg', exact=True).first).to_be_visible()
    expect(page.locator('.list-view .file-link', has_text=META)).to_be_visible()
    card = page.locator('#dirMetaCard')
    expect(card).to_be_visible()
    expect(card).to_contain_text('测试漫画422866')
    expect(card).to_contain_text('JM422866')
    expect(card).to_contain_text('作者甲')
    expect(card).to_contain_text('全彩')
    expect(card).to_contain_text('样本简介')
    expect(card).to_contain_text('全书 18 页 · 本目录 3 张')
    expect(card.get_by_role('button', name='开始看本')).to_be_visible()
    expect(card.get_by_role('button', name='更新漫画信息')).to_be_visible()


@pytest.mark.parametrize('grid', [False, True])
def test_filters(page, library, grid):
    page.goto('/')
    if grid:
        page.locator('#segGrid').click()
        field = open_prompt(page, PLAIN)
        expect(field).to_have_value('')
        field.fill('422866')
        with page.expect_navigation():
            submit(page)
        assert load_meta(library / PLAIN)['album_id'] == '422866'
        with page.expect_navigation():
            expect(open_prompt(page, PLAIN, True)).to_have_value('422866')
            submit(page)
        expect(page.locator('.card-more-btn').first).to_be_visible()
    items = page.locator('[data-meta-authors]:visible')
    query = page.locator('#fileFilter')
    expect(page.locator('#metaFilterToggle')).to_be_visible()
    page.locator('#metaFilterToggle').click()
    expect(page.locator('#metaFilterBar')).to_be_visible()
    for scope in ('#metaFilterBar', '[data-meta-id="123456"]:visible'):
        for value in ('作者乙', '黑白'):
            page.locator(scope).get_by_text(value, exact=True).click()
            expect(items).to_have_count(1)
            expect(items).to_have_attribute('data-name', EXISTING)
            expect(items).to_contain_text('旧标题')
            page.locator('#filterClear').click()
            expect(items).to_have_count(3)
    for value in ('author:作者乙', 'tag:黑白', 'id:123456', 'author:作者乙 tag:黑白 已有',
                  'author:作者乙 id:422866', '作者:作者乙', '标签:黑白', '编号:123456',
                  '作者:作者乙 标签:黑白 已有', '作者:作者乙 编号:422866'):
        query.fill(value)
        expect(items).to_have_count(0 if '422866' in value else 1)
        query.press('Escape')
        expect(items).to_have_count(3)
    if not grid:
        for reverse in (False, True):
            page.locator('[data-sort=name]').click()
            assert items.evaluate_all('els => els.map(e => e.dataset.name)') == page.evaluate(
                """([names, reverse]) => names.sort((a,b) => a.localeCompare(b, undefined,
                {numeric:true}) * (reverse ? -1 : 1))""", [[BOOK, PLAIN, EXISTING], reverse])


def test_reader(page, library):
    page.goto('/jm_view?' + urlencode(dict(path=library / BOOK)))
    page.evaluate('window.testDocument = true')
    trigger = page.locator('#tMeta')
    page.locator('#toolsHandle').click()
    trigger.click()
    panel = page.locator('#readerMetaOverlay')
    expect(panel).to_contain_text('当前目录还没有漫画信息')
    expect(panel.locator('.reader-meta-kicker')).to_have_text('Comic Metadata')
    expect(page.locator('#readerMetaJmIdInput')).to_have_value('422866')
    submit(page)
    expect(panel.locator('li.is-current')).to_contain_text('序章')
    for value in ('测试漫画422866', 'JM422866', '全书 18 页 · 本目录 3 张', '987', '12K', '15', '作者甲', '作品甲',
                  '角色甲', '全彩', '样本简介', '续篇'):
        expect(panel).to_contain_text(value)
    assert '422866' in panel.locator('a.reader-meta-link').get_attribute('href')
    assert load_meta(library / BOOK)['name'] == '测试漫画422866'
    submit(page, '重新获取')
    expect(panel.locator('li.is-current')).to_be_visible()
    assert page.evaluate('window.testDocument')
    for method in ('Escape', 'button', 'outside'):
        if method != 'Escape':
            page.keyboard.press('b')
        expect(panel).to_have_attribute('aria-hidden', 'false')
        panel.locator('a.reader-meta-link').focus()
        before = page.locator('#curPage').text_content()
        page.keyboard.press('ArrowRight')
        page.keyboard.press('Space')
        expect(page.locator('#curPage')).to_have_text(before)
        if method == 'Escape':
            page.keyboard.press('Escape')
        elif method == 'button':
            page.locator('#readerMetaClose').click()
        else:
            panel.click(position={'x': 3, 'y': 3})
        expect(panel).to_have_attribute('aria-hidden', 'true')
        expect(trigger).to_be_focused()
    expect(page.locator('#pageselect, #jumpSelect')).to_have_count(0)
    cur_page = page.locator('#curPage')
    expect(cur_page).to_be_visible()
    expect(cur_page).to_contain_text('1 / 3')
    cur_page.click()
    jump_pop = page.locator('#jumpPop')
    expect(jump_pop).to_have_attribute('aria-hidden', 'false')
    expect(jump_pop.locator('[role="option"]')).to_have_count(3)
    jump_pop.locator('[data-page-index="2"]').click()
    expect(jump_pop).to_have_attribute('aria-hidden', 'true')
    expect(cur_page).to_contain_text('3 / 3')
    cur_page.click()
    expect(jump_pop).to_have_attribute('aria-hidden', 'false')
    page.locator('#jumpInput').fill('2')
    page.locator('#jumpGoBtn').click()
    expect(jump_pop).to_have_attribute('aria-hidden', 'true')
    expect(cur_page).to_contain_text('2 / 3')


def test_column_and_discovery(page, library, server):
    folder = library / EXISTING
    (folder / 'ComicInfo.xml').write_text('<ComicInfo><Title>样本</Title></ComicInfo>', encoding='utf8')
    image = str(folder / '0.jpg')
    server.favorite_manager.set_image(image, True)
    page.goto('/')
    page.locator('#blindboxCurrent').click()
    expect(page.locator('#bookTitle')).to_have_text(re.compile('.+'))
    page.locator('#closeBlindbox').click()
    page.locator('#segColumn').click()
    expect(page.locator('#metaFilterToggle')).to_be_visible()
    page.locator('#metaFilterToggle').click()
    expect(page.locator('#metaFilterBar')).to_be_visible()
    page.locator('#metaFilterBar').get_by_text('作者乙').click()
    expect(page.locator('.finder-column.is-active .column-entry')).to_have_count(1)
    page.locator('#metaFilterClear').click()
    expect(page.locator('.finder-column.is-active .column-entry')).to_have_count(3)
    page.locator('#fileFilter').fill('author:作者乙 tag:黑白')
    entry = page.locator(f'.column-entry[data-name="{EXISTING}"]')
    expect(entry).to_have_class(re.compile(r'\bhas-jm-meta\b'))
    expect(entry.locator('.column-item-icon.is-jm-stamp')).to_have_text('JM')
    expect(entry.locator('.column-item-name')).to_have_text('旧标题')
    col_top_before = page.locator('#columnView').bounding_box()['y']
    entry.locator('.column-item-main').click()
    names = page.locator('.finder-column.is-active .column-item-name')
    expect(page.locator('#metaFilterBar')).to_be_hidden()
    expect(page.locator('#dirMetaCard')).to_be_hidden()
    strip = page.locator('#columnMetaStrip')
    expect(strip).to_be_visible()
    expect(strip).to_contain_text('JM123456')
    expect(strip).to_contain_text('旧标题')
    expect(strip).to_contain_text('开始看本')
    col_top_after = page.locator('#columnView').bounding_box()['y']
    assert col_top_after - col_top_before <= 20, f'Column view jumped down by {col_top_after - col_top_before}px'
    expect(names).to_have_count(5)
    assert sorted(names.all_text_contents()) == ['0.jpg', '1.jpg', '2.jpg', 'ComicInfo.xml', 'meta_jm.yml']
    entry.hover()
    entry.locator('.column-more-button').click()
    page.get_by_role('menu').get_by_role('button', name='更新漫画信息').click()
    expect(page.get_by_placeholder('输入 JM 本子/章节纯数字 ID')).to_have_value('123456')
    with page.expect_navigation():
        submit(page)
    assert load_meta(folder)['name'] == '测试漫画123456'
    page.goto('/radio')
    expect(page.locator('#pageTotal')).to_have_text('3')
    cut = page.request.post('/api/cuts', data={'title': '选集', 'clip': {'source': image}})
    assert cut.status == 201
    for params in ('favorites=1', 'cut=' + cut.json()['cut']['id']):
        page.goto('/jm_view?' + params)
        expect(page.locator('#curPage')).to_be_attached()
        expect(page.locator('#tMeta')).to_have_count(0)
        page.keyboard.press('b')
        expect(page.locator('#readerMetaOverlay.show')).to_have_count(0)


def test_login(page, server):
    server.password = 'test-only'
    requests = []
    page.on('request', lambda r: requests.append(r.url) if '/api/' in r.url else None)
    page.clock.install()
    page.goto('/')
    expect(page.locator('#password')).to_be_visible()
    page.clock.run_for(15000)
    assert not requests


def test_cli(library, monkeypatch, capsys):
    monkeypatch.setattr(jm.JmOption, 'build_jm_client', lambda self: LocalClient())
    args = ['backfill-meta', str(library)]
    cli.main(args + ['--dry-run'])
    assert '[预览] JM422866' in capsys.readouterr().out
    assert not (library / BOOK / META).exists()
    cli.main(args)
    assert '[完成] JM422866' in capsys.readouterr().out
    assert load_meta(library / BOOK)['album_id'] == '422866'
    assert not (library / PLAIN / META).exists()
    assert load_meta(library / EXISTING)['name'] == '旧标题'


@pytest.mark.parametrize('mode', ['download', 'plugin', 'feature'])
def test_exports(page, server, library, mode, monkeypatch):
    targets = ['jms', 'comicinfo']
    config = {'dir_rule': {'rule': 'Bd / Pid', 'base_dir': str(library)}}
    if mode == 'download':
        config['download'] = {'metadata': targets}
    if mode == 'plugin':
        config['plugins'] = {'after_photo': [{'plugin': 'metadata', 'kwargs': {'targets': targets}}]}
    option = jm.JmOption.construct(config)
    monkeypatch.setattr(option, 'build_jm_client', LocalClient)
    downloader = jm.JmDownloader(option)
    with jm.jm_task_context(download_type='album'):
        if mode == 'feature':
            downloader.add_features([jm.Feature.export_metadata(targets=targets)])
        downloader.download_album('422866')
    folder = library / '422866'
    store = server.file_manager.metadata_store
    first = store.read_dir_metadata(str(folder))
    assert first['authors'] == ['作者甲']
    assert store.read_dir_metadata(str(folder)) is first
    page.goto('/')
    expect(page.locator('[data-name="422866"][data-meta-authors]:visible')).to_contain_text('作者甲')
    response = page.request.get('/api/download_zip', params={'path': str(folder)})
    assert response.ok
    with ZipFile(BytesIO(response.body())) as archive:
        for name in ('0.jpg', META, 'ComicInfo.xml'):
            assert archive.read(name) == (folder / name).read_bytes()
    meta = folder / META
    meta.write_text(meta.read_text(encoding='utf8').replace('作者甲', '新作者乙'), encoding='utf8')
    page.reload()
    expect(page.locator('[data-name="422866"][data-meta-authors]:visible')).to_contain_text('新作者乙')
    meta.unlink()
    assert store.read_dir_metadata(str(folder))['format'] == 'comicinfo'
    if mode == 'download':
        expect(open_prompt(page, '422867', True)).to_have_value('422867')
        page.goto('/jm_view?' + urlencode(dict(path=library / '422867')))
        page.keyboard.press('b')
        expect(page.locator('#readerMetaOverlay li.is-current')).to_contain_text('续篇')
        submit(page, '重新获取')
        expect(page.locator('#readerMetaOverlay li.is-current')).to_contain_text('续篇')
        assert load_meta(library / '422867')['photo']['photo_id'] == '422867'


def test_all_four_metadata_formats_and_seg_stability(page, library):
    import json as json_mod

    samples = [
        (
            'fmt_yaml',
            'meta_jm.yml',
            "schema_version: 1\nalbum_id: '510001'\nname: YAML典藏样本\n"
            "authors: [画师YAML]\ntags: [全彩, 汉化]\npage_count: 28\n"
            "description: YAML格式简介\n",
            '510001',
            'YAML典藏样本',
            '1张 / 28P',
            '画师YAML',
            'YAML格式简介',
        ),
        (
            'fmt_json',
            'meta_jm.json',
            json_mod.dumps({
                'schema_version': 1,
                'album_id': '510002',
                'name': 'JSON典藏样本',
                'authors': ['画师JSON'],
                'tags': ['纯爱', '单行本'],
                'page_count': 40,
                'description': 'JSON格式简介',
            }, ensure_ascii=False, indent=2),
            '510002',
            'JSON典藏样本',
            '1张 / 40P',
            '画师JSON',
            'JSON格式简介',
        ),
        (
            'fmt_comicinfo',
            'ComicInfo.xml',
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<ComicInfo><Series>XML典藏样本</Series><Title>下篇</Title>'
            '<Number>2</Number><Count>2</Count><PageCount>34</PageCount>'
            '<Writer>画师XML</Writer><Tags>剧情, 长篇</Tags>'
            '<Summary>ComicInfo格式简介</Summary>'
            '<Notes>source=jmcomic; album_id=510003; photo_id=510032</Notes></ComicInfo>\n',
            '510003',
            'XML典藏样本 · 下篇',
            '第2话 · 1张 / 34P',
            '画师XML',
            'ComicInfo格式简介',
        ),
        (
            'fmt_opf',
            'metadata.opf',
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">'
            '<metadata><dc:title>OPF典藏样本</dc:title><dc:creator>画师OPF</dc:creator>'
            '<dc:subject>奇幻</dc:subject><dc:subject>汉化</dc:subject>'
            '<dc:description>OPF格式简介</dc:description>'
            '<dc:date>2025-07-01T00:00:00+00:00</dc:date>'
            '<dc:identifier opf:scheme="jmcomic">510004</dc:identifier></metadata></package>\n',
            '510004',
            'OPF典藏样本',
            '',
            '画师OPF',
            'OPF格式简介',
        ),
    ]

    for dirname, filename, content, *_ in samples:
        folder = library / dirname
        folder.mkdir(parents=True)
        Image.new('RGB', (360, 480), (45, 70, 120)).save(folder / '001.jpg')
        (folder / filename).write_text(content, encoding='utf8')

    page.goto('/')
    # Verify #seg stays anchored when switching List -> Grid -> Column -> List
    seg_x_list = page.locator('#seg').bounding_box()['x']
    page.locator('#segGrid').click()
    seg_x_grid = page.locator('#seg').bounding_box()['x']
    page.locator('#segColumn').click()
    expect(page.locator('#columnOperationsToggle')).to_be_visible()
    seg_x_col = page.locator('#seg').bounding_box()['x']
    page.locator('#segList').click()
    seg_x_back = page.locator('#seg').bounding_box()['x']
    assert abs(seg_x_list - seg_x_grid) <= 1.5
    assert abs(seg_x_list - seg_x_col) <= 1.5
    assert abs(seg_x_list - seg_x_back) <= 1.5

    # Verify all 4 formats in List view
    for dirname, _, _, album_id, display_title, stats_label, author, _ in samples:
        row = page.locator(f'.list-view .file-item.has-jm-meta[data-name="{dirname}"]')
        expect(row).to_be_visible()
        expect(row.locator('.jm-stamp')).to_have_text('JM')
        expect(row.locator('.jm-formal-title')).to_have_text(display_title)
        expect(row.locator('.meta-id-text')).to_have_text(album_id)
        expect(row).to_contain_text(author)
        if stats_label:
            expect(row.locator('.jm-stats-text')).to_have_text(stats_label)
        expected_fmt = {'fmt_yaml': '', 'fmt_json': 'JSON', 'fmt_comicinfo': 'XML', 'fmt_opf': 'OPF'}[dirname]
        if expected_fmt:
            expect(row.locator('.meta-fmt-tag:visible')).to_have_text(expected_fmt)
        else:
            expect(row.locator('.meta-fmt-tag')).to_have_count(0)

    # Verify all 4 formats in Grid view
    page.locator('#segGrid').click()
    for dirname, _, _, album_id, display_title, stats_label, author, _ in samples:
        card = page.locator(f'.card-item.has-jm-meta[data-name="{dirname}"]')
        expect(card).to_be_visible()
        expect(card.locator('.jm-stamp')).to_have_text('JM')
        expect(card.locator('.card-jm-id')).to_have_text(album_id)
        expect(card.locator('.card-name-link')).to_have_text(display_title)
        expect(card).to_contain_text(author)
        if stats_label:
            expect(card.locator('.card-jm-stats')).to_have_text(stats_label)

    # Verify all 4 formats in Column view
    page.locator('#segColumn').click()
    for dirname, _, _, _, display_title, _, _, _ in samples:
        col_entry = page.locator(f'.finder-column.is-active .column-entry.has-jm-meta[data-name="{dirname}"]')
        expect(col_entry).to_be_visible()
        expect(col_entry.locator('.column-item-icon.is-jm-stamp')).to_have_text('JM')
        expect(col_entry.locator('.column-item-name')).to_have_text(display_title)
        expected_fmt = {'fmt_yaml': '', 'fmt_json': 'JSON', 'fmt_comicinfo': 'XML', 'fmt_opf': 'OPF'}[dirname]
        if expected_fmt:
            expect(col_entry.locator('.column-meta-fmt')).to_have_text(expected_fmt)
        else:
            expect(col_entry.locator('.column-meta-fmt')).to_have_count(0)

    # Verify directory page (#dirMetaCard + visible metadata file), reader panel, and zip bundling for all 4 formats
    page.locator('#segList').click()
    for dirname, filename, _, album_id, _, _, author, desc in samples:
        folder = library / dirname
        page.goto('/?' + urlencode(dict(path=folder)))
        card = page.locator('#dirMetaCard')
        expect(card).to_be_visible()
        expect(card).to_contain_text(f'JM{album_id}')
        expect(card).to_contain_text(author)
        expect(card).to_contain_text(desc)
        if dirname == 'fmt_comicinfo':
            expect(card).to_contain_text('共 2 话')
        expect(page.locator(f'.list-view .file-item[data-name="{filename}"]')).to_be_visible()

        page.goto('/jm_view?' + urlencode(dict(path=folder)))
        page.keyboard.press('b')
        panel = page.locator('#readerMetaOverlay')
        expect(panel).to_have_attribute('aria-hidden', 'false')
        expect(panel).to_contain_text(f'JM{album_id}')
        expect(panel).to_contain_text(author)
        expect(panel).to_contain_text(desc)
        if dirname == 'fmt_comicinfo':
            expect(panel).to_contain_text('共 2 话')

        resp = page.request.get('/api/download_zip', params={'path': str(folder)})
        assert resp.ok
        with ZipFile(BytesIO(resp.body())) as archive:
            names = set(archive.namelist())
            assert '001.jpg' in names
            assert filename in names

    # Verify continuous reading next-book metadata sync & backfill targets Book 2 (not Book 1!)
    book1 = library / 'fmt_yaml'
    book2 = library / 'fmt_json'
    page.goto('/jm_view?' + urlencode(dict(path=book1)))
    page.evaluate(
        """async (nextPath) => {
            const resp = await fetch('/api/jm_images?path=' + encodeURIComponent(nextPath));
            const res = await resp.json();
            appendNextAlbumData(res);
            setReaderMode('single');
            gotoPage(ALBUM_RANGES[1].start);
        }""",
        str(book2),
    )
    page.keyboard.press('b')
    panel = page.locator('#readerMetaOverlay')
    expect(panel).to_have_attribute('aria-hidden', 'false')
    expect(panel).to_contain_text('JSON典藏样本')
    expect(panel).to_contain_text('JM510002')
    expect(page.locator('#readerMetaJmIdInput')).to_have_value('510002')
    submit(page, '重新获取')
    # Book 2 gets updated meta_jm.yml, Book 1 stays untouched!
    assert load_meta(book2)['album_id'] == '510002'
    assert load_meta(book2)['name'] == '测试漫画510002'
    assert load_meta(book1)['album_id'] == '510001'
    assert load_meta(book1)['name'] == 'YAML典藏样本'


def test_beginner_ux_polish(page, library):
    # Desktop checks: pending hint, copy, column toggle label, Chinese chip syntax, dark contrast, batch backfill
    page.goto('/')

    # UX-5: Readable plain image dirs show N 张 in List & Grid; non-image dirs show 文件夹
    plain_list = page.locator(f'.list-view .file-item[data-name="{PLAIN}"]')
    expect(plain_list.locator('.size-text')).to_have_text('3 张')
    expect(plain_list.locator('[data-pending-backfill]')).to_have_count(0)

    # UX-2: Pending JM-ID dir has 补全信息 pill, EXISTING & PLAIN do not
    book_list = page.locator(f'.list-view .file-item[data-name="{BOOK}"]')
    existing_list = page.locator(f'.list-view .file-item[data-name="{EXISTING}"]')
    expect(existing_list.locator('[data-pending-backfill]')).to_have_count(0)
    pending_btn = book_list.locator('[data-pending-backfill]')
    expect(pending_btn).to_have_text('补全信息')
    pending_btn.click()
    expect(page.get_by_text('补全 / 更新漫画信息')).to_be_visible()
    expect(page.get_by_placeholder('输入 JM 本子/章节纯数字 ID', exact=False)).to_have_value('422866')
    page.get_by_role('button', name='取消').click()

    # UX-6: Clicking chip inserts Chinese prefix (作者:) and full-width colon toggles off on first click
    expect(page.locator('#metaFilterToggle')).to_be_visible()
    expect(page.locator('#metaFilterBar')).to_be_hidden()
    page.locator('#metaFilterToggle').click()
    expect(page.locator('#metaFilterBar')).to_be_visible()
    page.locator('#metaFilterBar').get_by_text('作者乙', exact=True).click()
    expect(page.locator('#fileFilter')).to_have_value('作者:作者乙')
    expect(page.locator('.list-view .file-item:visible')).to_have_count(1)
    page.locator('#fileFilter').fill('作者：作者乙')
    expect(page.locator('.list-view .file-item:visible')).to_have_count(1)
    page.locator('#metaFilterBar').get_by_text('作者乙', exact=True).click()
    expect(page.locator('#fileFilter')).to_have_value('')
    expect(page.locator('.list-view .file-item:visible')).to_have_count(3)
    page.locator('#metaFilterToggle').click()
    expect(page.locator('#metaFilterBar')).to_be_hidden()

    # Grid view pending pill click opens modal without navigating + N 张 label
    page.locator('#segGrid').click()
    expect(page.locator(f'.card-item[data-name="{PLAIN}"] .info')).to_contain_text('3 张')
    expect(page.locator(f'.card-item[data-name="{PLAIN}"] [data-pending-backfill]')).to_have_count(0)
    grid_pending_btn = page.locator(f'.card-item[data-name="{BOOK}"] [data-pending-backfill]')
    expect(grid_pending_btn).to_have_text('补全信息')
    url_before_grid_click = page.url
    grid_pending_btn.click()
    expect(page.get_by_text('补全 / 更新漫画信息')).to_be_visible()
    expect(page.get_by_placeholder('输入 JM 本子/章节纯数字 ID', exact=False)).to_have_value('422866')
    assert page.url == url_before_grid_click
    page.get_by_role('button', name='取消').click()

    # UX-4: Column view toggle renamed to 行按钮 + compact column pending pill before › chevron
    page.locator('#segColumn').click()
    expect(page.locator('#columnOperationsToggle')).to_contain_text('行按钮')
    col_book = page.locator(f'.finder-column.is-active .column-entry[data-name="{BOOK}"]')
    expect(col_book.locator('.column-pending-btn')).to_have_text('补全')
    assert col_book.locator('.column-pending-btn').bounding_box()['x'] < col_book.locator('.column-item-arrow').bounding_box()['x']
    expect(page.locator(f'.finder-column.is-active .column-entry[data-name="{PLAIN}"] .column-pending-btn')).to_have_count(0)
    page.locator('#segList').click()

    # UX-6: Dark-mode muted contrast brightened
    page.evaluate("document.documentElement.setAttribute('data-theme', 'dark')")
    muted_color = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--text-muted').trim()")
    assert muted_color.lower() == '#8d95ab'

    # UX-1: Mobile viewport (390x844) single-line crumbs, compact placeholder, collapsed filter bar, first_card_top_y < 360px
    page.set_viewport_size({'width': 390, 'height': 844})
    expect(page.locator('#fileFilter')).to_have_attribute('placeholder', '搜索漫画…')
    crumbs_box = page.locator('#crumbsView').bounding_box()
    assert crumbs_box['height'] <= 44
    expect(page.locator('#metaFilterBar')).to_be_hidden()
    toggle = page.locator('#metaFilterToggle')
    expect(toggle).to_be_visible()
    first_list_box = page.locator('.list-view .file-item').first.bounding_box()
    assert first_list_box['y'] < 180, f'Expected compact 2-row mobile first row y < 180, got {first_list_box["y"]}'
    page.locator('#mobileViewBtn').click()
    page.locator('#mobileViewPanel [data-mobile-view="grid"]').click()
    first_card_box = page.locator('.card-item').first.bounding_box()
    assert first_card_box['y'] < 180, f'Expected compact 2-row mobile first card y < 180, got {first_card_box["y"]}'
    toggle.click()
    expect(page.locator('#metaFilterBar')).to_be_visible()
    expect(toggle).to_have_attribute('aria-expanded', 'true')

    # UX-2: Web batch backfill dry-run preview -> execute from top「操作」dropdown
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.locator('#browserMoreBtn').click()
    with page.expect_response('**' + POST) as dry_resp:
        page.locator('#batchBackfillMenuBtn').click()
    assert dry_resp.value.status == 200
    dialog = page.locator('#batchBackfillDialog')
    expect(dialog).to_be_visible()
    expect(dialog).not_to_contain_text('meta_jm.yml')
    expect(dialog).to_contain_text('扫描 3 个目录，发现 1 个可补全，1 个已有信息')
    assert not (library / BOOK / META).exists()
    with page.expect_navigation():
        with page.expect_response('**' + POST) as run_resp:
            dialog.get_by_role('button', name='开始补全').click()
        assert run_resp.value.status == 200
    assert load_meta(library / BOOK)['album_id'] == '422866'

    # Non-image folder still renders 文件夹 in List & Grid
    (library / PLAIN / '空子目录').mkdir()
    page.goto('/?' + urlencode(dict(path=library / PLAIN)))
    page.locator('#segList').click()
    expect(page.locator('.list-view .file-item[data-name="空子目录"] .size-text')).to_have_text('文件夹')
    page.locator('#segGrid').click()
    expect(page.locator('.card-item[data-name="空子目录"] .info')).to_contain_text('文件夹')

    # UX-3: Reader metadata overlay restored eyebrow + balanced single-row 5-card stats grid on desktop
    page.goto('/jm_view?' + urlencode(dict(path=library / BOOK)))
    page.keyboard.press('b')
    panel = page.locator('#readerMetaOverlay')
    expect(panel).to_have_attribute('aria-hidden', 'false')
    expect(panel.locator('.reader-meta-kicker')).to_have_text('Comic Metadata')
    fact_tiles = panel.locator('.reader-meta-fact')
    expect(fact_tiles).to_have_count(5)
    facts_box = panel.locator('.reader-meta-facts').bounding_box()
    assert facts_box['height'] <= 80, f'Expected single-row 5-card stats grid <= 80px, got {facts_box["height"]}'
    tile_tops = fact_tiles.evaluate_all('els => els.map(e => e.offsetTop)')
    assert len(set(tile_tops)) == 1, f'Expected all 5 stat cards on 1 row, got offsetTops={tile_tops}'
    expect(panel.locator('.reader-meta-episodes')).to_be_visible()


def test_round2_ux_upgrades(page, library):
    # Create a 2-downloaded + 1-missing chapter series for multi-chapter, preview, double-page & mobile reader checks.
    series = library / '连载测试合集'
    ch1 = series / '第1话_序幕'
    ch2 = series / '第2话_续章'
    for ch_dir in (ch1, ch2):
        ch_dir.mkdir(parents=True)
        for idx in range(1, 7):
            Image.new('RGB', (360, 520), (30 + idx * 20, 60, 120)).save(ch_dir / f'{idx:03d}.jpg')

    series_meta = (
        "schema_version: 1\n"
        "album_id: '550100'\n"
        "name: 雾港测试录\n"
        "authors: [霜夜工房]\n"
        "tags: [悬疑, 汉化]\n"
        "page_count: 28\n"
        "pub_date: '2025-05-12'\n"
        "update_date: '2025-05-18'\n"
        "stats:\n"
        "  likes: '2.4K'\n"
        "  views: '48K'\n"
        "  comment_count: 37\n"
        "episodes:\n"
        "  - {photo_id: '550101', index: 1, title: 第1话 雾中来信}\n"
        "  - {photo_id: '550102', index: 2, title: 第2话 钟楼回声}\n"
        "  - {photo_id: '550103', index: 3, title: 第3话 未完待续}\n"
        "photo: {photo_id: '550101', index: 1, title: 第1话 雾中来信}\n"
    )
    (ch1 / META).write_text(series_meta, encoding='utf8')
    (ch2 / META).write_text(
        series_meta.replace("photo: {photo_id: '550101', index: 1, title: 第1话 雾中来信}",
                            "photo: {photo_id: '550102', index: 2, title: 第2话 钟楼回声}"),
        encoding='utf8',
    )

    # 1. Additive author + tag chip clicking combines both tokens in #fileFilter
    page.goto('/')
    expect(page.locator('#metaFilterToggle')).to_be_visible()
    page.locator('#metaFilterToggle').click()
    expect(page.locator('#metaFilterBar')).to_be_visible()
    page.locator('#metaFilterBar').get_by_text('作者乙', exact=True).click()
    expect(page.locator('#fileFilter')).to_have_value('作者:作者乙')
    page.locator('#metaFilterBar').get_by_text('黑白', exact=True).click()
    combined = page.locator('#fileFilter').input_value()
    assert '作者:作者乙' in combined and '标签:黑白' in combined, f'Expected additive filter tokens, got {combined!r}'
    expect(page.locator('.list-view .file-item:visible')).to_have_count(1)
    page.locator('#filterClear').click()

    # 2. Clicking meta_jm.yml opens in-app preview modal (no download / navigation away)
    page.goto('/?' + urlencode(dict(path=ch1)))
    url_before = page.url
    downloads = []
    page.on('download', lambda dl: downloads.append(dl))
    page.locator(f'.list-view .file-item[data-name="{META}"] .file-link').click()
    preview_dialog = page.locator('#metaRawPreviewDialog')
    expect(preview_dialog).to_be_visible()
    expect(preview_dialog.locator('.meta-raw-pre')).to_be_visible()
    expect(preview_dialog.locator('.meta-raw-pre')).to_contain_text("album_id: '550100'")
    assert page.url == url_before
    assert not downloads
    preview_dialog.get_by_role('button', name='关闭', exact=True).click()
    expect(preview_dialog).to_be_hidden()

    # 3. Mobile (390x844): compact 2-row header (#mobileToolsBtn + single-line search/sort/#mobileViewBtn), #columnBack single-line (< 48px)
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto('/?home=1')
    expect(page.locator('.path-section')).to_be_hidden()
    expect(page.locator('#mobileBackBtn')).to_be_visible()
    expect(page.locator('#mobileToolsBtn')).to_be_visible()
    expect(page.locator('#mobileViewBtn')).to_be_visible()
    expect(page.locator('#seg')).to_be_hidden()

    # Verify search + sort + view sit cleanly on a single row without wrapping
    row2_boxes = page.evaluate("""() => {
        const ids = ['fileFilter', 'sortMenuBtn', 'mobileViewBtn'];
        return ids.map(id => {
            const r = document.getElementById(id).getBoundingClientRect();
            return { id, top: Math.round(r.top), bottom: Math.round(r.bottom) };
        });
    }""")
    tops = [b['top'] for b in row2_boxes]
    assert max(tops) - min(tops) <= 8, f'Expected single-row mobile search/sort/view, got {row2_boxes}'

    # Verify mobile ⋯ menu exposes key tools (blindbox, theme, drivers, etc.)
    page.locator('#mobileToolsBtn').click()
    expect(page.locator('#mobileToolsPanel')).to_be_visible()
    expect(page.locator('#mobileMenuThemeBtn')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.locator('#mobileToolsPanel')).to_be_hidden()

    expect(page.locator('#sortSelect')).to_have_count(0)
    sort_btn = page.locator('#sortMenuBtn')
    sort_panel = page.locator('#sortMenuPanel')
    expect(sort_btn).to_be_visible()
    sort_btn.click()
    expect(sort_panel).to_be_visible()
    sort_panel.locator('[data-sort-value="name:asc"]').click()
    expect(sort_panel).to_be_hidden()
    asc_names = page.locator('.list-view .file-item').evaluate_all('els => els.map(e => e.dataset.name)')
    sort_btn.click()
    expect(sort_panel).to_be_visible()
    expect(sort_panel.locator('[data-sort-value="name:asc"]')).to_have_attribute('aria-checked', 'true')
    sort_panel.locator('[data-sort-value="name:desc"]').click()
    expect(sort_panel).to_be_hidden()
    desc_names = page.locator('.list-view .file-item').evaluate_all('els => els.map(e => e.dataset.name)')
    assert asc_names == list(reversed(desc_names)) and len(asc_names) >= 3
    sort_btn.click()
    expect(sort_panel.locator('[data-sort-value="name:desc"]')).to_have_attribute('aria-checked', 'true')
    page.keyboard.press('Escape')
    expect(sort_panel).to_be_hidden()

    page.locator('#mobileViewBtn').click()
    page.locator('#mobileViewPanel [data-mobile-view="column"]').click()
    page.locator('.finder-column.is-active .column-item-main', has_text='连载测试合集').click()
    back_btn = page.locator('#columnBack')
    expect(back_btn).to_be_visible()
    expect(back_btn).to_be_enabled()
    back_box = back_btn.bounding_box()
    assert back_box['height'] < 48, f'Expected single-line mobile #columnBack (< 48px), got {back_box["height"]}'

    # Verify clicking a comic in Column view (from series dir, with no filter bar change) does not jump #columnView by >20px
    col_top_before_comic = page.locator('#columnView').bounding_box()['y']
    page.locator('.finder-column.is-active .column-item-main', has_text='第1话').click()
    expect(page.locator('#columnMetaStrip')).to_be_visible()
    col_top_after_comic = page.locator('#columnView').bounding_box()['y']
    assert abs(col_top_after_comic - col_top_before_comic) <= 20, (
        f'Column view jumped by {col_top_after_comic - col_top_before_comic}px'
    )

    # 4. Desktop reader: double-page ArrowRight advances spread & #readerMetaOverlay has clickable episode + 未下载
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.goto('/jm_view?' + urlencode(dict(path=ch1, openFromDir=series)))
    page.evaluate("setReaderMode('double')")
    page.wait_for_timeout(200)
    before_page = int(re.search(r'\d+', page.locator('#curPage').text_content()).group())
    page.keyboard.press('ArrowRight')
    page.wait_for_timeout(200)
    after_page = int(re.search(r'\d+', page.locator('#curPage').text_content()).group())
    assert after_page > before_page, f'Expected double-page ArrowRight to advance spread: {before_page} -> {after_page}'

    page.keyboard.press('b')
    panel = page.locator('#readerMetaOverlay')
    expect(panel).to_have_attribute('aria-hidden', 'false')
    ch2_link = panel.locator('.reader-meta-episodes a.reader-meta-ep-link', has_text='第2话')
    expect(ch2_link).to_be_visible()
    assert '/jm_view?path=' in (ch2_link.get_attribute('href') or '')
    ch3_missing = panel.locator('.reader-meta-episodes li.is-missing', has_text='第3话')
    expect(ch3_missing).to_be_visible()
    expect(ch3_missing).to_contain_text('未下载')

    # 5. Mobile reader (390x844): symmetrical 2+3 stat cards, center-tap does NOT wake toolbar,
    #    sidebar handle opens 5x2 primary panel (10 items, no #tTheme in primary), and #tTheme lives inside #morePop
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto('/jm_view?' + urlencode(dict(path=ch1, openFromDir=series)))
    page.locator('#toolsHandle').click()
    page.locator('#tMeta').click()
    expect(panel).to_have_attribute('aria-hidden', 'false')
    fact_rows = panel.locator('.reader-meta-fact').evaluate_all(
        """els => {
            const rows = [];
            for (const el of els) {
                const top = Math.round(el.getBoundingClientRect().top);
                const row = rows.find(r => Math.abs(r.top - top) <= 6);
                if (row) row.count += 1;
                else rows.push({ top, count: 1 });
            }
            return rows.map(r => r.count);
        }"""
    )
    assert fact_rows == [2, 3], f'Expected symmetrical 2+3 mobile stat cards, got {fact_rows}'
    page.locator('#readerMetaClose').click()
    expect(panel).to_have_attribute('aria-hidden', 'true')

    # Collapse toolbar cleanly, then tapping image center must NOT wake up header or toolbar
    page.evaluate("applyHeaderHidden(true, false); closeToolbar(true);")
    expect(page.locator('.reader-top')).to_have_class(re.compile(r'\bhidden\b'))
    expect(page.locator('.r-tools')).not_to_have_class(re.compile(r'\bis-open\b'))
    page.mouse.click(195, 422)
    expect(page.locator('.reader-top')).to_have_class(re.compile(r'\bhidden\b'))
    expect(page.locator('.r-tools')).not_to_have_class(re.compile(r'\bis-open\b'))

    # Explicitly open via right-edge sidebar handle: symmetrical 10-button (5x2) primary grid, #tTheme tucked inside #morePop
    page.locator('#toolsHandle').click()
    expect(page.locator('.r-tools')).to_have_class(re.compile(r'\bis-open\b'))
    expect(page.locator('#tOpenFolder')).to_be_hidden()
    expect(page.locator('.reader-tools-main #tTheme')).to_have_count(0)
    visible_labels = page.locator('.reader-tools-main .r-tool-label:visible').all_inner_texts()
    assert len(visible_labels) == 10 and '返回' in visible_labels and '设置' in visible_labels, (
        f'Expected symmetrical 10-item mobile primary toolbar, got {visible_labels}'
    )
    page.locator('#tMore').click()
    expect(page.locator('#morePop')).to_have_class(re.compile(r'\bshow\b'))
    expect(page.locator('#morePop #tTheme')).to_be_visible()
    theme_before = page.evaluate("document.documentElement.getAttribute('data-theme')")
    page.locator('#morePop #tTheme').click()
    theme_after = page.evaluate("document.documentElement.getAttribute('data-theme')")
    assert theme_after != theme_before, f'Expected #tTheme inside #morePop to toggle theme: {theme_before} -> {theme_after}'
