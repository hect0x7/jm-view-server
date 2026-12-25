"""Tests for bilingual zh/en i18n engine, dictionary integrity, DOM translation/restore,
user-content skip protection, template loading, and settings language switcher.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / 'src' / 'jm_view_server'
TEMPLATES_DIR = PKG / 'templates'
JS_DIR = PKG / 'static' / 'js'


def run_node(script: str) -> None:
    result = subprocess.run(
        ['node', '-'],
        input=script,
        cwd=ROOT,
        capture_output=True,
        encoding='utf-8',
    )
    assert result.returncode == 0, f'Node test failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}'


def test_js_syntax_with_node_check():
    for rel in ('i18n.js', 'app.js', 'settings-about.js'):
        path = JS_DIR / rel
        res = subprocess.run(
            ['node', '--check', str(path)],
            cwd=ROOT,
            capture_output=True,
            encoding='utf-8',
        )
        assert res.returncode == 0, f'node --check failed for {rel}:\n{res.stderr}'


def test_i18n_dictionary_and_dynamic_patterns():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const code = fs.readFileSync('src/jm_view_server/static/js/i18n.js', 'utf8');
const storage = new Map();
const ctx = {
  window: {},
  localStorage: {
    getItem: k => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: k => storage.delete(k),
  },
  document: {
    readyState: 'complete',
    cookie: '',
    title: '设置 · jm-view-server',
    documentElement: { lang: 'zh-CN', attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } },
    querySelector: () => null,
    querySelectorAll: () => [],
  },
  WeakMap,
  Object,
  RegExp,
  Array,
  String,
  CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts && opts.detail; } },
};
ctx.window = ctx;
ctx.window.addEventListener = () => {};
ctx.window.dispatchEvent = () => {};
vm.createContext(ctx);
vm.runInContext(code, ctx);

const i18n = ctx.JmvI18n;
assert.ok(i18n, 'window.JmvI18n must be exposed');
for (const fn of ['getLang', 'setLang', 't', 'translateText', 'applyDom']) {
  assert.equal(typeof i18n[fn], 'function', `JmvI18n.${fn} must be a function`);
}

// Default language is zh and t() leaves text unchanged
assert.equal(i18n.getLang(), 'zh');
assert.equal(i18n.t('文件浏览'), '文件浏览');
assert.equal(ctx.document.documentElement.lang, 'zh-CN');

// Dictionary integrity: non-empty keys & English translations
const entries = Object.entries(i18n.DICT);
assert.ok(entries.length >= 250, `expected rich dictionary, got ${entries.length}`);
for (const [zh, en] of entries) {
  assert.ok(zh.trim().length > 0, 'empty zh key');
  assert.equal(typeof en, 'string');
  assert.ok(en.trim().length > 0, `empty en translation for ${zh}`);
  // Must contain Latin/ASCII or numeric content (not purely untranslated CJK)
  assert.ok(/[A-Za-z0-9]/.test(en), `translation for "${zh}" looks untranslated: "${en}"`);
}

// Core UI phrases across navigation, files/archives, reader, and settings
const requiredExact = [
  // Navigation & common
  '文件浏览', '收藏', '消息', '上传文件', '设置', '登录', '退出', '深色模式',
  '抽盲盒', '随机浏览', '导演剪辑版', '确认', '取消', '保存', '复制', '已复制',
  '关闭', '删除', '重命名', '移动', '新建文件夹', '返回上级', '搜索', '筛选', '排序',
  // File list & archives
  '看本', '开始看本', '压缩包', '只读压缩包', '输入密码', '记住密码', '解锁',
  '忘记密码', '密码错误，请重试', '加密压缩包', '已解锁', '隐藏信息', '显示信息',
  // Reader
  '下拉', '单页', '双页下拉', '双页翻页', '阅读方式', '从左到右', '从右到左',
  '阅读增强', '无缝条漫', '自动切白边', '预加载页数', '自动', '翻页器与手柄',
  '蓝牙翻页器', '反向翻页', '智能校对', '插空白页', '收藏本图', '画板', '全屏',
  '旋转', '下一话', '上一话',
  // Settings & new features
  '语言 / Language', '界面语言 / Language', 'OPDS 订阅源', '启用 OPDS', '复制地址',
  '自动检查更新', '检查更新', '更新日志', '桌面端设置', '启动端口', '共享目录',
  '数据同步', '局域网扫码',
];
for (const phrase of requiredExact) {
  const translated = i18n.translateText(phrase);
  assert.notEqual(translated, phrase, `missing translation for "${phrase}"`);
}

// Dynamic template patterns
assert.equal(i18n.translateText('共 12 页'), '12 pages');
assert.equal(i18n.translateText('共 1 页'), '1 page');
assert.equal(i18n.translateText('第 3 / 20 页'), 'Page 3 / 20');
assert.equal(i18n.translateText('已选择 3 项'), '3 selected');
assert.equal(i18n.translateText('已选 5 项'), '5 selected');
assert.equal(i18n.translateText('本目录 20 张'), '20 images');
assert.equal(i18n.translateText('本目录 20 张 · 全书 120P'), '20 images · 120P total');
assert.equal(i18n.translateText('加载全部：10/20'), 'Load all: 10/20');
assert.equal(i18n.translateText('看本 · 进击的巨人'), 'Reader · 进击的巨人');
assert.equal(i18n.translateText('设置（有新版本 v1.5.0）'), 'Settings (Update v1.5.0)');
assert.equal(i18n.translateText('  保存设置  '), '  Save Settings  ');
assert.equal(i18n.translateText('Plain ASCII'), 'Plain ASCII');
""")


def test_i18n_dom_walk_skip_protection_restore_and_mutation_observer():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function makeNode(type, tagOrText, opts = {}) {
  if (type === 3) {
    return { nodeType: 3, nodeValue: tagOrText, parentNode: null, parentElement: null };
  }
  const classes = new Set((opts.className || '').split(/\s+/).filter(Boolean));
  const attrs = Object.assign({}, opts.attrs || {});
  if (opts.id) attrs.id = opts.id;
  const el = {
    nodeType: 1,
    tagName: tagOrText.toUpperCase(),
    id: opts.id || '',
    className: opts.className || '',
    childNodes: [],
    parentNode: null,
    parentElement: null,
    attrs,
    classList: {
      add: (...cs) => cs.forEach(c => classes.add(c)),
      remove: (...cs) => cs.forEach(c => classes.delete(c)),
      toggle: (c, f) => (f ? classes.add(c) : classes.delete(c)),
      contains: c => classes.has(c),
    },
    hasAttribute: k => Object.prototype.hasOwnProperty.call(attrs, k),
    getAttribute: k => (Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null),
    setAttribute: (k, v) => { attrs[k] = String(v); },
    appendChild(child) {
      child.parentNode = el;
      child.parentElement = el;
      el.childNodes.push(child);
      return child;
    },
    insertBefore(child, ref) {
      child.parentNode = el;
      child.parentElement = el;
      const idx = el.childNodes.indexOf(ref);
      if (idx === -1) el.childNodes.push(child);
      else el.childNodes.splice(idx, 0, child);
      return child;
    },
    matches(selectorList) {
      return selectorList.split(',').some(raw => {
        const s = raw.trim();
        if (!s) return false;
        if (s.startsWith('.')) return classes.has(s.slice(1));
        if (s.startsWith('#')) {
          const parts = s.split(/\s+/);
          if (parts.length === 1) return el.id === s.slice(1);
          return false;
        }
        if (s.startsWith('[') && s.endsWith(']')) return el.hasAttribute(s.slice(1, -1));
        return false;
      });
    },
    closest(selectorList) {
      let cur = el;
      while (cur && cur.nodeType === 1) {
        if (cur.matches(selectorList)) return cur;
        cur = cur.parentElement;
      }
      return null;
    },
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
  };
  return el;
}

const body = makeNode(1, 'body');
const navBtn = makeNode(1, 'button', { attrs: { title: '返回上级', 'aria-label': '设置', 'data-tip': '护眼模式' } });
const navText = makeNode(3, '文件浏览');
navBtn.appendChild(navText);

const searchInput = makeNode(1, 'input', { attrs: { placeholder: '搜索名称，支持 作者: / 标签: / 编号:' } });
const pageImg = makeNode(1, 'img', { attrs: { alt: '第 3 页' } });
const dynamicCount = makeNode(1, 'span');
const dynamicCountText = makeNode(3, '共 12 页');
dynamicCount.appendChild(dynamicCountText);

// Protected elements: comic title / file name literally named "设置" or "收藏", plus code/pre/.no-i18n
const fileNameEl = makeNode(1, 'a', { className: 'file-name file-link', attrs: { title: '设置' } });
const fileNameText = makeNode(3, '设置');
fileNameEl.appendChild(fileNameText);

const itemTitleEl = makeNode(1, 'div', { className: 'item-title' });
const itemTitleText = makeNode(3, '收藏');
itemTitleEl.appendChild(itemTitleText);

const pathEl = makeNode(1, 'span', { className: 'path-text' });
const pathText = makeNode(3, '文件浏览');
pathEl.appendChild(pathText);

const crumbEl = makeNode(1, 'span', { className: 'breadcrumb-item' });
const crumbText = makeNode(3, '压缩包');
crumbEl.appendChild(crumbText);

const codeEl = makeNode(1, 'code');
const codeText = makeNode(3, '设置');
codeEl.appendChild(codeText);

const preEl = makeNode(1, 'pre');
const preText = makeNode(3, '保存');
preEl.appendChild(preText);

const noI18nEl = makeNode(1, 'button', { className: 'no-i18n' });
const noI18nText = makeNode(3, '中文');
noI18nEl.appendChild(noI18nText);

[navBtn, searchInput, pageImg, dynamicCount, fileNameEl, itemTitleEl, pathEl, crumbEl, codeEl, preEl, noI18nEl]
  .forEach(n => body.appendChild(n));

const htmlEl = makeNode(1, 'html');
htmlEl.lang = 'zh-CN';
htmlEl.appendChild(body);

let observerInstance = null;
let observeCalls = 0;
let disconnectCalls = 0;
class FakeMutationObserver {
  constructor(cb) { this.cb = cb; observerInstance = this; }
  observe() { observeCalls++; }
  disconnect() { disconnectCalls++; }
  trigger(records) { this.cb(records); }
}

const storage = new Map();
const events = [];
const doc = {
  nodeType: 9,
  readyState: 'complete',
  cookie: '',
  title: '设置 · jm-view-server',
  documentElement: htmlEl,
  head: makeNode(1, 'head'),
  body,
  getElementById: () => null,
  querySelector: () => null,
  querySelectorAll: () => [],
  createElement: tag => makeNode(1, tag),
};

const ctx = {
  window: {},
  document: doc,
  localStorage: {
    getItem: k => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: k => storage.delete(k),
  },
  MutationObserver: FakeMutationObserver,
  CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts && opts.detail; } },
  WeakMap, Object, RegExp, Array, String,
};
ctx.window = ctx;
ctx.window.addEventListener = () => {};
ctx.window.dispatchEvent = e => events.push(e);

const code = fs.readFileSync('src/jm_view_server/static/js/i18n.js', 'utf8');
vm.createContext(ctx);
vm.runInContext(code, ctx);
const i18n = ctx.JmvI18n;

// 1. Default zh: ZERO DOM edits and ZERO MutationObserver starts
assert.equal(i18n.getLang(), 'zh');
assert.equal(observeCalls, 0, 'MutationObserver must NOT start in default zh mode');
assert.equal(navText.nodeValue, '文件浏览');
assert.equal(doc.title, '设置 · jm-view-server');

// 2. Switch to English: translates UI nodes/attrs/title, skips user content, starts observer
i18n.setLang('en');
assert.equal(i18n.getLang(), 'en');
assert.equal(storage.get('jmv-lang'), 'en');
assert.ok(doc.cookie.includes('jmv_lang=en'), `cookie not written: ${doc.cookie}`);
assert.equal(htmlEl.lang, 'en');
assert.equal(observeCalls, 1, 'MutationObserver must start in en mode');

assert.equal(doc.title, 'Settings · jm-view-server');
assert.equal(navText.nodeValue, 'Files');
assert.equal(navBtn.getAttribute('title'), 'Parent Folder');
assert.equal(navBtn.getAttribute('aria-label'), 'Settings');
assert.equal(navBtn.getAttribute('data-tip'), 'Eye Care');
assert.equal(searchInput.getAttribute('placeholder'), 'Search name, supports author: / tag: / id:');
assert.equal(pageImg.getAttribute('alt'), 'Page 3');
assert.equal(dynamicCountText.nodeValue, '12 pages');

// Protected user content & code/pre/.no-i18n must stay untouched
assert.equal(fileNameText.nodeValue, '设置');
assert.equal(fileNameEl.getAttribute('title'), '设置');
assert.equal(itemTitleText.nodeValue, '收藏');
assert.equal(pathText.nodeValue, '文件浏览');
assert.equal(crumbText.nodeValue, '压缩包');
assert.equal(codeText.nodeValue, '设置');
assert.equal(preText.nodeValue, '保存');
assert.equal(noI18nText.nodeValue, '中文');

// 3. Dynamic toast / modal added asynchronously is translated via MutationObserver
const toastEl = makeNode(1, 'div', { className: 'jmv-toast' });
const toastText = makeNode(3, 'OPDS 地址已复制');
toastEl.appendChild(toastText);
body.appendChild(toastEl);
observerInstance.trigger([{ type: 'childList', target: body, addedNodes: [toastEl] }]);
assert.equal(toastText.nodeValue, 'OPDS URL copied');

// 4. Switch back to zh: instant bidirectional restore without reload, observer disconnected
i18n.setLang('zh');
assert.equal(i18n.getLang(), 'zh');
assert.equal(storage.get('jmv-lang'), 'zh');
assert.ok(doc.cookie.includes('jmv_lang=zh'));
assert.equal(htmlEl.lang, 'zh-CN');
assert.equal(disconnectCalls, 1, 'MutationObserver must disconnect when switching back to zh');

assert.equal(doc.title, '设置 · jm-view-server');
assert.equal(navText.nodeValue, '文件浏览');
assert.equal(navBtn.getAttribute('title'), '返回上级');
assert.equal(navBtn.getAttribute('aria-label'), '设置');
assert.equal(navBtn.getAttribute('data-tip'), '护眼模式');
assert.equal(searchInput.getAttribute('placeholder'), '搜索名称，支持 作者: / 标签: / 编号:');
assert.equal(pageImg.getAttribute('alt'), '第 3 页');
assert.equal(dynamicCountText.nodeValue, '共 12 页');
assert.equal(toastText.nodeValue, 'OPDS 地址已复制');
assert.equal(events.filter(e => e.type === 'jmv:lang-change').length, 2);
""")


def test_app_js_exposes_language_preference_and_globe_icon():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const storage = new Map();
const ctx = {
  window: {},
  localStorage: {
    getItem: k => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: k => storage.delete(k),
    get length() { return storage.size; },
    key: i => Array.from(storage.keys())[i] || null,
  },
  document: {
    documentElement: {
      attrs: {},
      style: { setProperty() {}, removeProperty() {} },
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k] || null; },
    },
    body: null,
    addEventListener: () => {},
    querySelectorAll: () => [],
  },
  CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts && opts.detail; } },
  WeakMap, Map, Set,
};
ctx.window = ctx;
ctx.window.addEventListener = () => {};
ctx.window.dispatchEvent = () => {};
ctx.window.matchMedia = () => ({ matches: false, addEventListener() {} });

vm.createContext(ctx);
vm.runInContext(fs.readFileSync('src/jm_view_server/static/js/app.js', 'utf8'), ctx);

assert.ok(ctx.JmvPrefs.definitions.language, 'JmvPrefs must define language preference');
assert.equal(ctx.JmvPrefs.definitions.language.key, 'jmv-lang');
assert.equal(ctx.JmvPrefs.get('language'), 'zh');
ctx.JmvPrefs.set('language', 'en');
assert.equal(storage.get('jmv-lang'), 'en');
assert.equal(ctx.JmvPrefs.get('language'), 'en');
assert.ok(ctx.icon('globe').includes('<svg'), 'app.js must provide globe icon');
""")


def test_all_templates_load_i18n_and_settings_has_switcher():
    # Child templates inherit discovery_base.html; favorites_export.html is an included dialog partial.
    exempt = {'blindbox.html', 'radio.html', 'favorites_export.html'}
    html_files = sorted(p for p in TEMPLATES_DIR.glob('*.html') if p.name not in exempt)
    assert len(html_files) >= 10

    for path in html_files:
        text = path.read_text(encoding='utf-8')
        assert '/static/js/i18n.js' in text, f'{path.name} must load /static/js/i18n.js'
        if '/static/js/app.js' in text:
            assert text.index('/static/js/app.js') < text.index('/static/js/i18n.js'), (
                f'{path.name} must load i18n.js after app.js'
            )

    # Child templates still inherit from discovery_base.html which loads i18n.js
    for child in ('blindbox.html', 'radio.html'):
        assert "extends 'discovery_base.html'" in (TEMPLATES_DIR / child).read_text(encoding='utf-8')

    # Reader script load order must remain intact
    reader_html = (TEMPLATES_DIR / 'jm_view.html').read_text(encoding='utf-8')
    assert reader_html.index('/static/js/app.js') < reader_html.index('/static/js/i18n.js') < reader_html.index('/static/js/reader-core.js')
    assert reader_html.index('reader-modes.js') < reader_html.index('reader-trim.js') < reader_html.index('reader-controls.js')
    assert reader_html.index('reader-modes.js') < reader_html.index('reader-gamepad.js') < reader_html.index('reader-controls.js')

    # Settings page must include clean Chinese | English language switcher wired by settings-about.js
    # and place language + color mode side by side (no settings-card-wide)
    settings_html = (TEMPLATES_DIR / 'settings.html').read_text(encoding='utf-8')
    assert 'id="langSegment"' in settings_html
    assert 'class="settings-card" id="languageSettingCard"' in settings_html
    assert 'class="settings-card" id="themeSettingCard"' in settings_html
    assert '界面语言 / Language' in settings_html
    assert re.search(r'data-jmv-lang-btn="zh"[^>]*>中文<', settings_html)
    assert re.search(r'data-jmv-lang-btn="en"[^>]*>English<', settings_html)

    # Sidebar must stay minimal: i18n.js no longer injects #sidebarLangRow
    i18n_js = (JS_DIR / 'i18n.js').read_text(encoding='utf-8')
    assert 'sidebarLangRow' not in i18n_js
    assert 'loginLangPill' in i18n_js

    settings_about_js = (JS_DIR / 'settings-about.js').read_text(encoding='utf-8')
    assert "langSegment = $('langSegment')" in settings_about_js
    assert 'window.JmvI18n.setLang' in settings_about_js


def test_i18n_skips_reader_meta_values_and_translates_lan_qr_loopback_warning():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function makeNode(nodeType, tagOrText, opts) {
  opts = opts || {};
  const attrs = Object.assign({}, opts.attrs || {});
  const node = {
    nodeType,
    tagName: nodeType === 1 ? String(tagOrText || 'DIV').toUpperCase() : undefined,
    nodeValue: nodeType === 3 ? String(tagOrText || '') : null,
    className: opts.className || '',
    id: opts.id || '',
    childNodes: [],
    parentNode: null,
    parentElement: null,
    getAttribute: k => (Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null),
    setAttribute: (k, v) => { attrs[k] = String(v); },
    appendChild(child) {
      child.parentNode = this;
      child.parentElement = this.nodeType === 1 ? this : null;
      this.childNodes.push(child);
      return child;
    },
    matches(sel) {
      if (this.nodeType !== 1) return false;
      const cls = new Set((this.className || '').split(/\s+/).filter(Boolean));
      return sel.split(',').some(raw => {
        const s = raw.trim();
        if (!s) return false;
        if (s === '[data-no-i18n]') return Object.prototype.hasOwnProperty.call(attrs, 'data-no-i18n');
        if (s.startsWith('.')) return s.slice(1).split('.').every(c => cls.has(c));
        return false;
      });
    },
    closest(sel) {
      let cur = this;
      while (cur && cur.nodeType === 1) {
        if (cur.matches(sel)) return cur;
        cur = cur.parentElement;
      }
      return null;
    },
  };
  return node;
}

const body = makeNode(1, 'body');
const html = makeNode(1, 'html');
html.appendChild(body);

// Reader metadata values (same text as UI dict keys) must NOT be translated
const metaName = makeNode(1, 'h3', { className: 'reader-meta-name' });
const metaNameText = makeNode(3, '收藏');
metaName.appendChild(metaNameText);

const metaAuthor = makeNode(1, 'a', { className: 'reader-meta-pill is-link is-author' });
const metaAuthorText = makeNode(3, '设置');
metaAuthor.appendChild(metaAuthorText);

const metaTag = makeNode(1, 'a', { className: 'reader-meta-pill is-link is-tag' });
const metaTagText = makeNode(3, '消息');
metaTag.appendChild(metaTagText);

// lan-qr.js loopback warning split around <code>-H 127.0.0.1</code> MUST translate cleanly
const warn = makeNode(1, 'p', { className: 'lan-qr-warn' });
const warnPre = makeNode(3, '当前服务只监听本机，手机无法访问。去掉启动参数 ');
const warnCode = makeNode(1, 'code');
const warnCodeText = makeNode(3, '-H 127.0.0.1');
warnCode.appendChild(warnCodeText);
const warnPost = makeNode(3, ' 后重试。');
warn.appendChild(warnPre);
warn.appendChild(warnCode);
warn.appendChild(warnPost);

[metaName, metaAuthor, metaTag, warn].forEach(n => body.appendChild(n));

const storage = new Map();
const ctx = {
  window: {},
  document: {
    nodeType: 9, readyState: 'complete', cookie: '', title: '设置',
    documentElement: html, head: makeNode(1, 'head'), body,
    getElementById: () => null, querySelector: () => null, querySelectorAll: () => [],
    createElement: tag => makeNode(1, tag),
  },
  localStorage: {
    getItem: k => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: k => storage.delete(k),
  },
  MutationObserver: class { observe() {} disconnect() {} },
  CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts && opts.detail; } },
  WeakMap, Object, RegExp, Array, String,
};
ctx.window = ctx;
ctx.window.addEventListener = () => {};
ctx.window.dispatchEvent = () => {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('src/jm_view_server/static/js/i18n.js', 'utf8'), ctx);

ctx.JmvI18n.setLang('en');
assert.equal(metaNameText.nodeValue, '收藏', '.reader-meta-name must stay untouched');
assert.equal(metaAuthorText.nodeValue, '设置', '.reader-meta-pill.is-author must stay untouched');
assert.equal(metaTagText.nodeValue, '消息', '.reader-meta-pill.is-tag must stay untouched');

const fullWarn = warnPre.nodeValue + warnCodeText.nodeValue + warnPost.nodeValue;
assert.equal(warnCodeText.nodeValue, '-H 127.0.0.1');
assert.ok(!/[\u4e00-\u9fff]/.test(fullWarn), 'loopback warning must be fully translated: ' + fullWarn);
assert.ok(fullWarn.includes('-H 127.0.0.1'), 'flag must remain intact: ' + fullWarn);

// Switching back to zh restores exact Chinese text
ctx.JmvI18n.setLang('zh');
assert.equal(warnPre.nodeValue + warnCodeText.nodeValue + warnPost.nodeValue,
  '当前服务只监听本机，手机无法访问。去掉启动参数 -H 127.0.0.1 后重试。');
""")


def test_app_js_centralizes_reader_upgrade_prefs_and_reset_clears_all():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const storage = new Map();
const ctx = {
  window: {},
  localStorage: {
    getItem: k => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: k => storage.delete(k),
    get length() { return storage.size; },
    key: i => Array.from(storage.keys())[i] || null,
  },
  document: {
    documentElement: {
      attrs: {}, style: { setProperty() {}, removeProperty() {} },
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k] || null; },
    },
    body: null, addEventListener: () => {}, querySelectorAll: () => [],
  },
  CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts && opts.detail; } },
  WeakMap, Map, Set,
};
ctx.window = ctx;
ctx.window.addEventListener = () => {};
ctx.window.dispatchEvent = () => {};
ctx.window.matchMedia = () => ({ matches: false, addEventListener() {} });

vm.createContext(ctx);
vm.runInContext(fs.readFileSync('src/jm_view_server/static/js/app.js', 'utf8'), ctx);

const prefs = ctx.JmvPrefs;
assert.ok(prefs.definitions.readerMode.values.includes('double_paged'));
assert.equal(prefs.definitions.webtoonSeamless, undefined, 'webtoonSeamless pref must be removed');
for (const key of ['doublePagedScale', 'autoTrimMargin', 'preloadCount', 'btPagerMode', 'btPagerReverse']) {
  assert.ok(prefs.definitions[key], 'missing pref definition: ' + key);
}
assert.ok(ctx.icon('crop').includes('<svg'), 'app.js must provide crop icon');
assert.ok(ctx.icon('remote').includes('<svg'), 'app.js must provide remote icon');

prefs.set('readerMode', 'double_paged');
prefs.set('doublePagedScale', 85);
prefs.set('autoTrimMargin', true);
prefs.set('preloadCount', '10');
prefs.set('btPagerMode', true);
prefs.set('btPagerReverse', true);

assert.equal(prefs.get('readerMode'), 'double_paged');
assert.equal(prefs.get('doublePagedScale'), 85);
assert.equal(prefs.get('preloadCount'), '10');

prefs.resetPreferences();
assert.equal(prefs.get('readerMode'), 'scroll');
assert.equal(prefs.get('doublePagedScale'), 100);
assert.equal(prefs.get('autoTrimMargin'), false);
assert.equal(prefs.get('preloadCount'), 'auto');
assert.equal(prefs.get('btPagerMode'), false);
assert.equal(prefs.get('btPagerReverse'), false);
""")
