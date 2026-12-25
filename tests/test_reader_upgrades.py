"""Tests for reader upgrades: double_paged, webtoon seamless, auto-trim, preload window,
Bluetooth pager/gamepad input, and encrypted archive unlock template contract.
"""
import json
import re
import subprocess
from pathlib import Path

from flask import render_template

ROOT = Path(__file__).resolve().parents[1]


def run_node(script: str) -> None:
    result = subprocess.run(
        ['node', '-'],
        input=script,
        cwd=ROOT,
        capture_output=True,
        encoding='utf-8',
    )
    assert result.returncode == 0, f'Node test failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}'


def test_auto_trim_algorithm_boundaries_and_non_destructive_dom():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function makeImageData(w, h, fillFn) {
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const [r, g, b, a = 255] = fillFn(x, y);
      const i = (y * w + x) * 4;
      data[i] = r; data[i + 1] = g; data[i + 2] = b; data[i + 3] = a;
    }
  }
  return { width: w, height: h, data };
}

const code = fs.readFileSync('src/jm_view_server/static/js/reader-trim.js', 'utf8');
const ctx = { window: { addEventListener() {} }, document: { body: { classList: { toggle() {} } } }, Map, Set };
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(code, ctx);
const trim = ctx.JmvAutoTrim;

// 1. Uniform white margins (15% on each side) around varied comic art
const whiteFramed = makeImageData(100, 100, (x, y) => {
  if (x < 15 || x >= 85 || y < 15 || y >= 85) return [252, 252, 252];
  const v = ((x * 17 + y * 31) % 160) + 30;
  return [v, v, v];
});
const resWhite = trim.analyzeImageData(whiteFramed);
assert.equal(resWhite.trimmed, true);
assert.equal(resWhite.polarity, 'white');
assert.ok(resWhite.top >= 0.12 && resWhite.top <= 0.15, `unexpected top ${resWhite.top}`);
assert.ok(resWhite.left >= 0.12 && resWhite.left <= 0.15, `unexpected left ${resWhite.left}`);
assert.ok(1 - resWhite.left - resWhite.right >= 0.55);
assert.ok(1 - resWhite.top - resWhite.bottom >= 0.55);

// 2. Uniform near-black margins (12% on left/right)
const blackFramed = makeImageData(100, 100, (x, y) => {
  if (x < 12 || x >= 88) return [6, 6, 6];
  const v = ((x * 23 + y * 13) % 180) + 40;
  return [v, v, v];
});
const resBlack = trim.analyzeImageData(blackFramed);
assert.equal(resBlack.trimmed, true);
assert.equal(resBlack.polarity, 'black');
assert.equal(resBlack.top, 0);
assert.equal(resBlack.bottom, 0);
assert.ok(resBlack.left >= 0.10 && resBlack.left <= 0.12);
assert.ok(resBlack.right >= 0.10 && resBlack.right <= 0.12);

// 3. Excessive 35% margins are capped at 22% per side and remaining >= 55%
const hugeMargins = makeImageData(100, 100, (x, y) => {
  if (x < 35 || x >= 65 || y < 35 || y >= 65) return [255, 255, 255];
  const v = ((x * 11 + y * 19) % 150) + 20;
  return [v, v, v];
});
const resCapped = trim.analyzeImageData(hugeMargins);
assert.equal(resCapped.trimmed, true);
assert.ok(resCapped.left <= 0.22 && resCapped.right <= 0.22);
assert.ok(resCapped.top <= 0.22 && resCapped.bottom <= 0.22);
assert.ok(1 - resCapped.left - resCapped.right >= 0.55);
assert.ok(1 - resCapped.top - resCapped.bottom >= 0.55);

// 4. Pure white sky page / blank page is rejected (never over-cropped)
const pureWhite = makeImageData(100, 100, () => [254, 254, 254]);
const resBlank = trim.analyzeImageData(pureWhite);
assert.equal(resBlank.trimmed, false);
assert.equal(resBlank.reason, 'blank');

// 5. High-variance textured edge is NOT trimmed
const noisyEdge = makeImageData(100, 100, (x, y) => {
  const v = (x + y) % 2 === 0 ? 255 : 210;
  return [v, v, v];
});
const resNoisy = trim.analyzeImageData(noisyEdge);
assert.equal(resNoisy.trimmed, false);

// 5b. Thin 0.85% white margin (simulating ~10px border on 1214x1295 at 480px sample) is trimmed
const thinWhite = makeImageData(450, 480, (x, y) => {
  if (x < 4 || x >= 446 || y < 4 || y >= 476) return [253, 253, 253];
  const v = ((x * 17 + y * 31) % 160) + 30;
  return [v, v, v];
});
const resThin = trim.analyzeImageData(thinWhite);
assert.equal(resThin.trimmed, true, '0.85% thin white margin must be detected and trimmed');
assert.ok(resThin.top >= 0.004 && resThin.bottom >= 0.004 && resThin.left >= 0.004 && resThin.right >= 0.004);

// 5c. Large 12% white margin is trimmed cleanly
const largeWhite = makeImageData(450, 480, (x, y) => {
  if (x < 54 || x >= 396 || y < 58 || y >= 422) return [253, 253, 253];
  const v = ((x * 17 + y * 31) % 160) + 30;
  return [v, v, v];
});
const resLarge = trim.analyzeImageData(largeWhite);
assert.equal(resLarge.trimmed, true, '12% large white margin must be trimmed');
assert.ok(resLarge.left >= 0.11 && resLarge.top >= 0.11);

// 5d. Edge-to-edge art without margin is NOT trimmed
const noMargin = makeImageData(450, 480, (x, y) => {
  const v = ((x * 17 + y * 31) % 160) + 30;
  return [v, v, v];
});
const resNoMargin = trim.analyzeImageData(noMargin);
assert.equal(resNoMargin.trimmed, false);

// 6. Non-destructive wrap & instant unwrap without mutating original image attributes
function makeEl(tag) {
  const classes = new Set();
  const styles = new Map();
  const el = {
    tagName: tag.toUpperCase(),
    children: [],
    parentNode: null,
    isConnected: true,
    dataset: {},
    attrs: {},
    classList: {
      add: (...c) => c.forEach(x => classes.add(x)),
      remove: (...c) => c.forEach(x => classes.delete(x)),
      contains: c => classes.has(c),
      toggle: (c, f) => (f === undefined ? (classes.has(c) ? classes.delete(c) : classes.add(c)) : (f ? classes.add(c) : classes.delete(c))),
    },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach(x => classes.add(x)); },
    get className() { return Array.from(classes).join(' '); },
    style: {
      setProperty: (k, v) => styles.set(k, v),
      removeProperty: k => styles.delete(k),
      getPropertyValue: k => styles.get(k) || '',
    },
    getAttribute: k => el.attrs[k] ?? null,
    setAttribute: (k, v) => { el.attrs[k] = v; },
    appendChild(child) {
      if (child.parentNode) child.parentNode.removeChild(child);
      child.parentNode = el;
      el.children.push(child);
      return child;
    },
    insertBefore(child, ref) {
      if (child.parentNode) child.parentNode.removeChild(child);
      const idx = el.children.indexOf(ref);
      child.parentNode = el;
      if (idx < 0) el.children.push(child);
      else el.children.splice(idx, 0, child);
      return child;
    },
    removeChild(child) {
      const idx = el.children.indexOf(child);
      if (idx >= 0) el.children.splice(idx, 1);
      child.parentNode = null;
      return child;
    },
    querySelectorAll(sel) {
      const out = [];
      const walk = n => {
        if (sel === '.page-img' && n.classList.contains('page-img')) out.push(n);
        n.children.forEach(walk);
      };
      walk(el);
      return out;
    },
  };
  return el;
}

const stream = makeEl('div');
const page = makeEl('div');
const img = makeEl('img');
img.className = 'page-img';
img.complete = true;
img.naturalWidth = 1000;
img.naturalHeight = 1400;
img.src = 'blob:http://localhost/sample-1';
img.currentSrc = img.src;
img.attrs['data-original'] = '/view_file?path=book/001.jpg';
img.attrs['data-src'] = '/view_file?path=book/001.jpg';
page.appendChild(img);
stream.appendChild(page);

const domCtx = {
  Map, Set,
  document: {
    body: makeEl('body'),
    getElementById: id => (id === 'stream' ? stream : null),
    createElement(tag) {
      if (tag === 'canvas') {
        return {
          width: 0, height: 0,
          getContext() {
            return {
              clearRect() {},
              drawImage() {},
              getImageData(x, y, w, h) {
                return makeImageData(w, h, (px, py) => (px < w * 0.15 || px >= w * 0.85) ? [255, 255, 255] : [80, 90, 100]);
              },
            };
          },
        };
      }
      return makeEl(tag);
    },
  },
  addEventListener() {},
};
domCtx.window = domCtx;
vm.createContext(domCtx);
vm.runInContext(code, domCtx);

domCtx.JmvAutoTrim.setEnabled(true);
assert.equal(img.parentNode.classList.contains('jmv-trim-frame'), true);
assert.equal(img.parentNode.parentNode, page);
assert.equal(img.attrs['data-original'], '/view_file?path=book/001.jpg');
assert.equal(img.dataset.jmvTrimmed, '1');

// Rotated image is unwrapped safely
img.dataset.rotate = '90';
domCtx.JmvAutoTrim.refreshImage(img);
assert.equal(img.parentNode, page);
assert.equal(img.dataset.jmvTrimmed, undefined);

// Re-apply unrotated then disable -> instant restore
img.dataset.rotate = '0';
domCtx.JmvAutoTrim.refreshImage(img);
assert.equal(img.parentNode.classList.contains('jmv-trim-frame'), true);
domCtx.JmvAutoTrim.setEnabled(false);
assert.equal(img.parentNode, page);
assert.equal(page.children.length, 1);
assert.equal(img.classList.contains('jmv-trimmed-img'), false);
""")


def test_bluetooth_pager_and_gamepad_mapping_and_zero_cpu_idle():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const code = fs.readFileSync('src/jm_view_server/static/js/reader-gamepad.js', 'utf8');
const listeners = {};
let rafCalls = 0, cancelledRaf = 0, nextRafId = 1;
let fakePads = [];

const ctx = {
  Map, Set, Date,
  document: {
    visibilityState: 'visible',
    addEventListener(name, fn) { listeners['doc:' + name] = fn; },
    getElementById() { return null; },
    querySelector() { return null; },
  },
  navigator: { getGamepads: () => fakePads },
  addEventListener(name, fn) { listeners['win:' + name] = fn; },
  requestAnimationFrame(fn) { rafCalls++; return nextRafId++; },
  cancelAnimationFrame() { cancelledRaf++; },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(code, ctx);
const input = ctx.JmvReaderInput;
const plain = v => JSON.parse(JSON.stringify(v));

// Zero CPU when no gamepad is connected
assert.equal(rafCalls, 0);
assert.equal(input.getState().polling, false);

// Gamepad connect starts polling; disconnect stops polling
const pad0 = { index: 0, id: 'Xbox Wireless Controller (Vendor: 045e)', connected: true, buttons: [], axes: [0, 0] };
fakePads = [pad0];
listeners['win:gamepadconnected']({ gamepad: pad0 });
assert.equal(rafCalls, 1);
assert.equal(input.getState().polling, true);
assert.equal(input.getState().connectedCount, 1);

fakePads = [];
listeners['win:gamepaddisconnected']({ gamepad: pad0 });
assert.equal(cancelledRaf, 1);
assert.equal(input.getState().polling, false);
assert.equal(input.getState().connectedCount, 0);

// Bluetooth page-turner mapping
assert.equal(input.mapBluetoothKey('PageDown', { enabled: false, isPaged: false }), null);
assert.deepEqual(plain(input.mapBluetoothKey('PageDown', { enabled: true, isPaged: false, reverse: false })), { action: 'scroll', step: 1 });
assert.deepEqual(plain(input.mapBluetoothKey('PageUp', { enabled: true, isPaged: false, reverse: false })), { action: 'scroll', step: -1 });
assert.deepEqual(plain(input.mapBluetoothKey('ArrowDown', { enabled: true, isPaged: true, reverse: false })), { action: 'page', step: 1 });
assert.deepEqual(plain(input.mapBluetoothKey('MediaTrackNext', { enabled: true, isPaged: true, reverse: true })), { action: 'page', step: -1 });
assert.deepEqual(plain(input.mapBluetoothKey('MediaTrackPrevious', { enabled: true, isPaged: true, reverse: true })), { action: 'page', step: 1 });
assert.deepEqual(plain(input.mapBluetoothKey('Enter', { enabled: true, isPaged: true, reverse: false })), { action: 'page', step: 1 });
assert.deepEqual(plain(input.mapBluetoothKey(' ', { enabled: true, isPaged: false, reverse: false })), { action: 'scroll', step: 1 });
assert.equal(input.mapBluetoothKey('KeyA', { enabled: true, isPaged: true }), null);

// Gamepad button & stick mapping + deadzone + debounce + RTL awareness
function makePad(pressedIndices = [], axes = [0, 0], analog = {}) {
  const buttons = Array.from({ length: 16 }, (_, idx) => ({
    pressed: pressedIndices.includes(idx),
    value: analog[idx] !== undefined ? analog[idx] : (pressedIndices.includes(idx) ? 1 : 0),
  }));
  return { index: 0, connected: true, buttons, axes };
}

const tracker = input.createGamepadTracker();
// Inside deadzone -> no action
assert.deepEqual(plain(input.evaluateGamepadState(makePad([], [0.2, -0.25]), tracker, 1000, { isPaged: true, isDouble: false })), []);

// Y (3) and Start (9) fire once on rising edge, never repeat while held
assert.deepEqual(
  plain(input.evaluateGamepadState(makePad([3, 9]), tracker, 1000, { isPaged: true })),
  [{ action: 'cycle_mode' }, { action: 'toggle_toolbar' }]
);
assert.deepEqual(plain(input.evaluateGamepadState(makePad([3, 9]), tracker, 2000, { isPaged: true })), []);
// Release
input.evaluateGamepadState(makePad([]), tracker, 2100, { isPaged: true });

// RB (5) initial press fires immediately, debounced for 380ms, then repeats every 180ms
assert.deepEqual(plain(input.evaluateGamepadState(makePad([5]), tracker, 3000, { isPaged: true })), [{ action: 'page', step: 1 }]);
assert.deepEqual(plain(input.evaluateGamepadState(makePad([5]), tracker, 3200, { isPaged: true })), []);
assert.deepEqual(plain(input.evaluateGamepadState(makePad([5]), tracker, 3400, { isPaged: true })), [{ action: 'page', step: 1 }]);
assert.deepEqual(plain(input.evaluateGamepadState(makePad([5]), tracker, 3500, { isPaged: true })), []);
assert.deepEqual(plain(input.evaluateGamepadState(makePad([5]), tracker, 3600, { isPaged: true })), [{ action: 'page', step: 1 }]);
input.evaluateGamepadState(makePad([]), tracker, 3700, { isPaged: true });

// D-Pad Left (14) in double RTL goes NEXT (+1), in LTR goes PREV (-1)
assert.deepEqual(
  plain(input.evaluateGamepadState(makePad([14]), tracker, 4000, { isPaged: true, isDouble: true, readingDirection: 'rtl' })),
  [{ action: 'page', step: 1 }]
);
input.evaluateGamepadState(makePad([]), tracker, 4050, { isPaged: true, isDouble: true, readingDirection: 'rtl' });
assert.deepEqual(
  plain(input.evaluateGamepadState(makePad([14]), tracker, 4100, { isPaged: true, isDouble: true, readingDirection: 'ltr' })),
  [{ action: 'page', step: -1 }]
);
input.evaluateGamepadState(makePad([]), tracker, 4150, { isPaged: true, isDouble: true, readingDirection: 'ltr' });

// LT / RT analog triggers zoom out / zoom in
assert.deepEqual(
  plain(input.evaluateGamepadState(makePad([], [0, 0], { 6: 0.7 }), tracker, 4200, { isPaged: false })),
  [{ action: 'zoom', step: -1 }]
);
assert.deepEqual(
  plain(input.evaluateGamepadState(makePad([], [0, 0], { 7: 0.8 }), tracker, 4250, { isPaged: false })),
  [{ action: 'zoom', step: 1 }]
);

// Scroll mode left stick Y yields continuous smooth_scroll
const smoothActs = input.evaluateGamepadState(makePad([], [0, 0.9]), tracker, 4300, { isPaged: false });
assert.equal(smoothActs.length, 1);
assert.equal(smoothActs[0].action, 'smooth_scroll');
assert.ok(smoothActs[0].deltaY > 0);
""")


def test_double_paged_mode_grouping_navigation_and_cleanup():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function makeNode(tag) {
  const classes = new Set();
  const styles = new Map();
  const el = {
    tagName: tag.toUpperCase(),
    dataset: {},
    attrs: {},
    children: [],
    parentNode: null,
    classList: {
      add: (...c) => c.forEach(x => classes.add(x)),
      remove: (...c) => c.forEach(x => classes.delete(x)),
      contains: c => classes.has(c),
      toggle: (c, f) => (f === undefined ? (classes.has(c) ? classes.delete(c) : classes.add(c)) : (f ? classes.add(c) : classes.delete(c))),
    },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach(x => classes.add(x)); },
    style: {
      setProperty: (k, v) => styles.set(k, v),
      removeProperty: k => styles.delete(k),
      getPropertyValue: k => styles.get(k) || '',
      overflow: '',
      height: '',
      minHeight: '',
      gridTemplateRows: '',
      gridAutoRows: '',
      rowGap: '',
      direction: '',
      gridColumn: '',
      gridRow: '',
    },
    setAttribute(k, v) { el.attrs[k] = v; },
    getAttribute(k) { return el.attrs[k] ?? null; },
    removeAttribute(k) { delete el.attrs[k]; },
    addEventListener() {},
    appendChild(child) { child.parentNode = el; el.children.push(child); return child; },
    removeChild(child) { el.children = el.children.filter(c => c !== child); child.parentNode = null; return child; },
    querySelector(s) {
      if (s === '.page-img') return el.children.find(c => c.classList.contains('page-img')) || null;
      return null;
    },
    getBoundingClientRect() { return { top: 0, bottom: 800, height: 800 }; },
    scrollIntoView() { el._scrolled = true; },
  };
  return el;
}

const body = makeNode('body');
const stream = makeNode('div');
const pages = Array.from({ length: 6 }, (_, i) => {
  const p = makeNode('div');
  p.dataset.page = String(i);
  const img = makeNode('img');
  img.className = 'page-img';
  img.complete = true;
  img.naturalWidth = i === 3 ? 1800 : 800; // page 3 is a wide spread
  img.naturalHeight = 1200;
  img.currentSrc = '/view_file?path=' + i;
  p.appendChild(img);
  stream.appendChild(p);
  return p;
});

const prefs = { readerMode: 'scroll', scrollImageSize: 800, imageSize: 800 };
let scrolledToZero = 0;
const progressCalls = [];

const ctx = {
  Map, Set, Array, Number, Math, String,
  window: null,
  document: {
    body,
    createElement: makeNode,
    querySelectorAll: () => [],
  },
  stream,
  pages,
  pageSequence: pages.map((_, i) => ({ type: 'page', pageIndex: i })),
  ALBUM_RANGES: [{ start: 0, end: 5, key: 'k', path: '/book' }],
  readerMode: 'scroll',
  readingDirection: 'rtl',
  singleFit: 'contain',
  activePageIndex: 0,
  activeDoubleGroupIndex: 0,
  doubleGroups: [],
  doubleBlankSlots: [],
  doubleLayoutOriginalStyles: null,
  doubleRebuildTimer: null,
  viewportRestoreFrame: null,
  entryPageIndex: -1,
  readerInitialized: true,
  readerHasInteracted: true,
  isAutoNext: false,
  NEXT_DIR_PATH: '',
  readerConfig: { albumPath: '/book', favorites: false, cut: '' },
  readerOrder: () => ({ originals: [0, 1, 2, 3, 4, 5], positions: [0, 1, 2, 3, 4, 5] }),
  pageAtPosition: p => p,
  currentPageIdx: () => ctx.activePageIndex,
  syncReaderModeControl() {},
  syncImageActionInsert() {},
  applyImageSize() {},
  applySingleFit() {},
  updateProgress: idx => progressCalls.push(idx),
  updateGridCurrentPage() {},
  updateInsertPageButtonState() {},
  updateDocumentScrollProgress() {},
  icon: () => '<svg/>',
  JmvPrefs: { get: k => prefs[k], set: (k, v) => { prefs[k] = v; } },
  localStorage: { getItem: () => null, setItem() {} },
  scrollTo() { scrolledToZero++; },
  scrollBy() {},
  requestAnimationFrame: fn => { fn(); return 1; },
  cancelAnimationFrame() {},
  setTimeout, clearTimeout,
  addEventListener() {},
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('src/jm_view_server/static/js/reader-modes.js', 'utf8'), ctx);

// Switch to double_paged
ctx.setReaderMode('double_paged');
assert.equal(ctx.readerMode, 'double_paged');
assert.equal(ctx.isPagedMode(), true);
assert.equal(ctx.isDoubleMode(), true);
assert.equal(body.classList.contains('reader-double-paged'), true);
assert.equal(stream.classList.contains('reader-double-paged-mode'), true);
assert.equal(body.style.overflow, ''); // must NOT force continuous body overflow:auto
assert.equal(prefs.readerMode, 'double_paged');

// Grouping with RTL cover (0), pair (1,2), wide (3), pair (4,5) -> 4 groups
assert.equal(ctx.doubleGroups.length, 4);
assert.deepEqual(Array.from(ctx.doubleGroups[0].pages), [0]);
assert.deepEqual(Array.from(ctx.doubleGroups[1].pages), [1, 2]);
assert.deepEqual(Array.from(ctx.doubleGroups[2].pages), [3]);
assert.equal(ctx.doubleGroups[2].kind, 'wide');
assert.deepEqual(Array.from(ctx.doubleGroups[3].pages), [4, 5]);

// Only active group (0) has is-double-current, and gridRow is '1'
assert.equal(pages[0].classList.contains('is-double-current'), true);
assert.equal(pages[1].classList.contains('is-double-current'), false);
assert.equal(pages[0].style.gridRow, '1');
assert.equal(ctx.doubleBlankSlots.some(s => s.classList.contains('is-double-current')), true);

// Step to next spread (pair [1,2]) without scrolling
ctx.stepDoubleGroup(1);
assert.equal(ctx.activeDoubleGroupIndex, 1);
assert.equal(pages[0].classList.contains('is-double-current'), false);
assert.equal(pages[1].classList.contains('is-double-current'), true);
assert.equal(pages[2].classList.contains('is-double-current'), true);
assert.equal(pages[1]._scrolled, undefined);

// gotoPage jumps directly to wide spread [3]
ctx.gotoPage(3);
assert.equal(ctx.activeDoubleGroupIndex, 2);
assert.equal(pages[3].classList.contains('is-double-current'), true);
assert.equal(pages[3].classList.contains('is-double-wide'), true);

// Cycle reader mode goes double_paged -> scroll -> single -> double -> double_paged
ctx.cycleReaderMode();
assert.equal(ctx.readerMode, 'scroll');
assert.equal(ctx.isPagedMode(), false);
assert.equal(ctx.isDoubleMode(), false);
assert.equal(body.classList.contains('reader-double-paged'), false);
assert.equal(ctx.doubleBlankSlots.length, 0);
ctx.cycleReaderMode();
assert.equal(ctx.readerMode, 'single');
assert.equal(ctx.isPagedMode(), true);
ctx.cycleReaderMode();
assert.equal(ctx.readerMode, 'double');
assert.equal(ctx.isPagedMode(), false);
assert.equal(ctx.isDoubleMode(), true);
ctx.cycleReaderMode();
assert.equal(ctx.readerMode, 'double_paged');
""")


def test_image_loader_configurable_preload_window_and_paged_priority():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function makeNode(tag) {
  const classes = new Set();
  return {
    tag,
    dataset: {},
    attrs: {},
    style: { minHeight: '' },
    children: [],
    isConnected: true,
    naturalHeight: 0,
    top: 0,
    height: 0,
    classList: {
      add: c => classes.add(c),
      remove: c => classes.delete(c),
      contains: c => classes.has(c),
    },
    addEventListener() {},
    setAttribute(k, v) { this.attrs[k] = v; },
    getAttribute(k) { return this.attrs[k]; },
    removeAttribute(k) { delete this.attrs[k]; },
    closest() { return this.parent || null; },
    matches() { return tag === 'img'; },
    querySelector(s) { return s === '.page-img' ? this.children[0] : null; },
    appendChild(x) { x.parent = this; this.children.push(x); },
    getBoundingClientRect() { return { top: this.top, bottom: this.top + this.height, height: this.height }; },
    decode() { return Promise.resolve(); },
    set src(v) { this.attrs.src = v; },
    get src() { return this.attrs.src; },
  };
}

const pages = [];
const requests = [];
for (let i = 0; i < 12; i++) {
  const p = makeNode('div');
  p.dataset.page = String(i);
  const img = makeNode('img');
  img.attrs['data-src'] = '/view_file?path=page_' + i;
  img.attrs['data-original'] = img.attrs['data-src'];
  img.classList.add('lazyload');
  p.appendChild(img);
  pages.push(p);
}
pages[4].classList.add('is-double-current');

const ctx = {
  URL, Blob, Uint8Array, AbortController,
  navigator: { onLine: true },
  location: { origin: 'https://example.com' },
  Date,
  innerHeight: 800,
  readerMode: 'double_paged',
  activePageIndex: 4,
  pages,
  doubleGroups: [],
  document: {
    visibilityState: 'visible',
    documentElement: { clientHeight: 800 },
    createElement: makeNode,
    querySelectorAll: s => (s === '.scramble-page' ? pages : pages.map(p => p.children[0])),
    getElementById: () => null,
    addEventListener() {},
  },
  matchMedia: () => ({ matches: false }),
  addEventListener() {},
  setTimeout: () => 1,
  clearTimeout() {},
  requestAnimationFrame: fn => { fn(); return 1; },
  dispatchEvent() {},
  CustomEvent: function(n, o) { this.type = n; this.detail = o.detail; },
  fetch(url) { requests.push(url); return new Promise(() => {}); },
  IntersectionObserver: function() { return { observe() {}, unobserve() {}, disconnect() {} }; },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('src/jm_view_server/static/js/image-loader.js', 'utf8'), ctx);

const loader = ctx.JmvImageLoader;
assert.equal(loader.getPreloadCount(), 'auto');

// Pure window calculation: scroll mode loads ahead N pages only
assert.deepEqual(Array.from(loader.computePreloadIndices(2, 10, 3, false)), [2, 3, 4, 5]);
// Pure window calculation: paged mode interleaves ahead & behind 1..N
assert.deepEqual(Array.from(loader.computePreloadIndices(4, 10, 2, true)), [4, 5, 3, 6, 2]);

// setPreloadCount immediately queues and prioritizes closest logical pages (concurrency cap = 4)
assert.equal(loader.setPreloadCount(6), 6);
assert.equal(requests.length, 4);
assert.deepEqual(
  requests.map(u => new URL(u).searchParams.get('path')),
  ['page_4', 'page_5', 'page_3', 'page_6']
);

// Reset to auto works cleanly
assert.equal(loader.setPreloadCount('auto'), 'auto');
assert.equal(loader.getPreloadCount(), 'auto');
""")


def test_jm_view_template_contracts_and_theme_variables(server):
    with server.app.test_request_context('/jm_view?path=/books/demo'):
        normal_html = render_template(
            'jm_view.html',
            data={
                'title': 'Demo Comic',
                'full_path': '/books/demo',
                'images': [
                    {'filename': '001.jpg', 'data_original': '/view_file?path=/books/demo/001.jpg'},
                    {'filename': '002.jpg', 'data_original': '/view_file?path=/books/demo/002.jpg'},
                ],
                'dir_image_count': 2,
                'openFromDir': '%2Fbooks',
                'next_dir_path': '',
                'os_type': 'windows',
                'metadata': None,
                'inferred_jm_id': '',
            },
            randomArg='1',
        )

    cfg_match = re.search(r'<script id="readerConfig" type="application/json">(.*?)</script>', normal_html, re.S)
    assert cfg_match is not None
    cfg = json.loads(cfg_match.group(1))
    assert cfg['archiveLocked'] is False
    assert cfg['archivePath'] == ''
    assert cfg['archiveName'] == ''

    # Normal reader shows stream and hides unlock stage; 1x3 mode popover + compact 4x2 morePop
    assert 'id="archiveUnlockStage"' in normal_html
    assert re.search(r'id="archiveUnlockStage"[^>]*\bhidden\b', normal_html)
    assert not re.search(r'id="stream"[^>]*\bhidden\b', normal_html)
    for mode in ('scroll', 'single', 'double'):
        assert f'data-reader-mode="{mode}"' in normal_html
    assert 'data-reader-mode="double_paged"' not in normal_html
    assert 'id="readerDoubleOptions"' in normal_html
    assert 'data-reader-double-style="double"' in normal_html
    assert 'data-reader-double-style="double_paged"' in normal_html
    assert 'id="tAutoTrim"' in normal_html
    assert 'class="reader-help-gamepad-note"' in normal_html
    for removed_id in ('tWebtoonSeamless', 'tPreloadCount', 'tBtPager', 'tBtPagerReverse', 'gamepadStatusChip'):
        assert f'id="{removed_id}"' not in normal_html
    assert 'more-pop-section' not in normal_html

    base_css = (ROOT / 'src/jm_view_server/static/css/reader-base.css').read_text(encoding='utf-8')
    assert 'webtoon-seamless' not in base_css
    assert 'padding: 0 0 120px; display: flex; flex-direction: column; gap: 0;' in base_css

    pos_modes = normal_html.index('reader-modes.js')
    pos_trim = normal_html.index('reader-trim.js')
    pos_gamepad = normal_html.index('reader-gamepad.js')
    pos_controls = normal_html.index('reader-controls.js')
    assert pos_modes < pos_trim < pos_controls
    assert pos_modes < pos_gamepad < pos_controls

    # Locked encrypted archive renders unlock stage visible and injects archive metadata
    with server.app.test_request_context('/jm_view?path=/books/secret.cbz'):
        locked_html = render_template(
            'jm_view.html',
            data={
                'title': 'secret.cbz',
                'full_path': '/books/secret.cbz',
                'images': [],
                'dir_image_count': 0,
                'openFromDir': '%2Fbooks',
                'next_dir_path': '',
                'os_type': 'windows',
                'metadata': None,
                'inferred_jm_id': '',
                'archive_locked': True,
                'archive_path': '/books/secret.cbz',
                'archive_name': 'secret.cbz',
            },
            randomArg='1',
        )

    locked_cfg_match = re.search(r'<script id="readerConfig" type="application/json">(.*?)</script>', locked_html, re.S)
    assert locked_cfg_match is not None
    locked_cfg = json.loads(locked_cfg_match.group(1))
    assert locked_cfg['archiveLocked'] is True
    assert locked_cfg['archivePath'] == '/books/secret.cbz'
    assert locked_cfg['archiveName'] == 'secret.cbz'
    assert not re.search(r'id="archiveUnlockStage"[^>]*\bhidden\b', locked_html)
    assert re.search(r'id="stream"[^>]*\bhidden\b', locked_html)
    assert 'id="archiveUnlockRemember" checked' in locked_html

    # Color-scheme declaration & theme CSS variables check
    assert '<meta name="color-scheme" content="light dark" />' in normal_html
    extras_css = (ROOT / 'src/jm_view_server/static/css/reader-extras.css').read_text(encoding='utf-8')
    unlock_section = extras_css[extras_css.index('.reader-archive-unlock'):]
    assert 'var(--bg-elevated)' in unlock_section
    assert 'var(--text)' in unlock_section
    assert 'var(--border)' in unlock_section
    assert locked_cfg['isArchive'] is False

    # Archive reader passes isArchive: true into readerConfig
    with server.app.test_request_context('/jm_view?path=/books/demo.cbz'):
        arc_html = render_template(
            'jm_view.html',
            data={
                'title': 'demo.cbz',
                'full_path': '/books/demo.cbz',
                'images': [{'filename': '001.jpg', 'data_original': '/view_file?path=/books/demo.cbz::001.jpg'}],
                'dir_image_count': 1,
                'openFromDir': '%2Fbooks',
                'next_dir_path': '',
                'os_type': 'windows',
                'metadata': None,
                'inferred_jm_id': '',
                'is_archive': True,
                'archive_locked': False,
                'archive_path': '/books/demo.cbz',
                'archive_name': 'demo.cbz',
            },
            randomArg='1',
        )
    arc_cfg = json.loads(re.search(r'<script id="readerConfig" type="application/json">(.*?)</script>', arc_html, re.S).group(1))
    assert arc_cfg['isArchive'] is True


def test_bt_pager_marks_interaction_diagonal_stick_and_overlay_blocking():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

let keydownHandler = null;
let cancelNavCalls = 0;
let gotoCalls = [];
const elements = {
  morePop: { classList: { contains: () => false } },
  readerModePop: { hidden: true, classList: { contains: () => false } },
};

const ctx = {
  Map, Set, Array, Number, Math, String, Date,
  readerHasInteracted: false,
  readerMode: 'single',
  readingDirection: 'ltr',
  activePageIndex: 2,
  readerConfig: { archiveLocked: false },
  isPagedMode: () => true,
  isDoubleMode: () => false,
  adjacentPage: (idx, step) => idx + step,
  currentPageIdx: () => ctx.activePageIndex,
  gotoPage: idx => gotoCalls.push(idx),
  cancelReaderPageNavigation: () => { cancelNavCalls++; },
  document: {
    visibilityState: 'visible',
    addEventListener(name, fn) { if (name === 'keydown') keydownHandler = fn; },
    querySelector: () => null,
    getElementById: id => elements[id] || null,
  },
  window: null,
  navigator: {},
  requestAnimationFrame: () => 1,
  cancelAnimationFrame() {},
};
ctx.window = ctx;
ctx.window.addEventListener = () => {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('src/jm_view_server/static/js/reader-gamepad.js', 'utf8'), ctx);

const input = ctx.JmvReaderInput;
input.setBtPagerMode(true);

// 1) Overlay blocking covers #morePop and #readerModePop
assert.equal(input.isOverlayBlocking(), false);
elements.morePop.classList.contains = c => c === 'show';
assert.equal(input.isOverlayBlocking(), true);
elements.morePop.classList.contains = () => false;
elements.readerModePop.hidden = false;
assert.equal(input.isOverlayBlocking(), true);
elements.readerModePop.hidden = true;

// 2) Bluetooth pager capture keydown marks user interaction and cancels initial auto-position
let prevented = false;
let stopped = false;
keydownHandler({
  key: 'PageDown',
  ctrlKey: false, metaKey: false, altKey: false,
  target: { tagName: 'BODY' },
  preventDefault() { prevented = true; },
  stopImmediatePropagation() { stopped = true; },
});
assert.equal(prevented, true);
assert.equal(stopped, true);
assert.equal(ctx.readerHasInteracted, true);
assert.equal(cancelNavCalls, 1);
assert.deepEqual(gotoCalls, [3]);

// 3) Diagonal stick push fires ONLY the dominant axis (never double page turn)
const tracker = input.createGamepadTracker();
const diagPad = { buttons: [], axes: [0.85, 0.85] };
const actions = input.evaluateGamepadState(diagPad, tracker, 1000, { isPaged: true, isDouble: false, readingDirection: 'ltr' });
assert.equal(actions.length, 1, 'diagonal push must emit exactly 1 action');
""")


def test_double_paged_auto_next_last_spread_and_countdown_reentry_guard():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

let intervalCount = 0;
let appendedBars = 0;
let gotoCalls = [];

function makeEl(tag) {
  const classes = new Set();
  return {
    tagName: tag.toUpperCase(),
    className: '',
    attrs: {},
    style: { setProperty() {} },
    children: [],
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), toggle: () => {}, contains: c => classes.has(c) },
    setAttribute(k, v) { this.attrs[k] = v; },
    getAttribute(k) { return this.attrs[k]; },
    appendChild(c) { this.children.push(c); return c; },
    querySelector() { return { addEventListener() {}, textContent: '' }; },
    addEventListener() {},
    remove() {},
  };
}

const stream = makeEl('div');
const rawPages = [0, 1, 2, 3, 4, 5].map(i => {
  const p = makeEl('div');
  p.dataset = { page: String(i) };
  return p;
});

const byId = new Map([['stream', stream]]);
function getById(id) {
  if (!byId.has(id)) {
    const el = makeEl('div');
    el.id = id;
    el.value = '800';
    el.dataset = {};
    el.querySelectorAll = () => [];
    byId.set(id, el);
  }
  return byId.get(id);
}

const ctx = {
  Set, Map, Array, Number, Math, String, Date,
  window: null,
  document: {
    body: {
      classList: { toggle() {}, add() {}, remove() {} },
      appendChild(el) { appendedBars++; return el; },
    },
    getElementById: getById,
    createElement: makeEl,
    querySelectorAll: () => [],
    addEventListener() {},
  },
  stream,
  rawPages,
  pages: rawPages,
  originalSequence: rawPages.map((_, i) => ({ type: 'page', pageIndex: i })),
  pageSequence: rawPages.map((_, i) => ({ type: 'page', pageIndex: i })),
  pageSequenceRevision: 0,
  TOTAL: 6,
  readerConfig: { favorites: false, albumPath: '/b1', cut: '' },
  ALBUM_RANGES: [{ start: 0, end: 5, key: 'k0', path: '/b1', title: 'B1' }],
  NEXT_DIR_PATH: '/b2',
  isAutoNext: true,
  readerMode: 'double_paged',
  isPagedMode: () => true,
  isDoubleMode: () => true,
  activePageIndex: 4, // left anchor of 2-page final spread [4, 5]
  activeDoubleGroupIndex: 2,
  doubleGroups: [{ pages: [0, 1], anchor: 0 }, { pages: [2, 3], anchor: 2 }, { pages: [4, 5], anchor: 4 }],
  doubleWidthScale: 98,
  doublePagedScale: 100,
  singleFit: 'contain',
  imageSize: 800,
  scrollFit: 'window',
  scrollImageSize: 800,
  eyeCare: false,
  headerHidden: true,
  progressHidden: false,
  tEye: null, tHead: null, tProg: null, tAutoNext: null, tAutoTrim: null,
  tSizeRange: null, tSizeReset: null, doubleWidthScaleControl: null, doubleWidthScaleRange: null,
  doubleWidthScaleValue: null, singleFitCustom: null, scrollFitCustom: null, readerSizeControl: null,
  readerSizeValue: null, readerSizeLabel: null,
  rebuildReaderGrid() {},
  rebuildDoubleGroups() {},
  captureReaderViewport: () => null,
  restoreReaderViewport() {},
  preserveReaderViewport: fn => fn(),
  icon: () => '<svg/>',
  formatDoubleWidthScale: v => v + '%',
  gotoPage: idx => gotoCalls.push(idx),
  updateProgress() {},
  currentPageIdx: () => ctx.activePageIndex,
  setInterval: () => { intervalCount++; return intervalCount; },
  clearInterval() {},
  requestAnimationFrame: () => 1,
  localStorage: { getItem: () => null, setItem() {} },
  addEventListener() {},
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('src/jm_view_server/static/js/reader-preferences.js', 'utf8'), ctx);

// 1) showJumpCountdown must ignore re-entrant calls while countdown bar/timer is active
ctx.showJumpCountdown();
ctx.showJumpCountdown();
ctx.showJumpCountdown();
assert.equal(appendedBars, 1, 'showJumpCountdown must not create duplicate jump bars');
assert.equal(intervalCount, 1, 'showJumpCountdown must not leak duplicate timers');

// 2) appendNextAlbumData in double_paged at last 2-page spread [4, 5] (anchor=4) jumps to startIdx=6
ctx.appendNextAlbumData({
  full_path: '/b2',
  title: 'B2',
  next_dir_path: '',
  images: [{ data_original: '/view_file?path=/b2/01.jpg' }],
  dir_image_count: 1,
});
assert.deepEqual(gotoCalls, [6], 'double_paged at final 2-page spread must advance to next album startIdx');
""")


def test_auto_trim_skips_animated_gif():
    run_node(r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

let drawCalls = 0;
const ctx = {
  Map, Set, Math, Number, String, Array, decodeURIComponent,
  window: null,
  document: {
    createElement: () => ({
      width: 0, height: 0,
      getContext: () => ({
        clearRect() {},
        drawImage() { drawCalls++; },
        getImageData: () => ({ width: 16, height: 16, data: new Uint8ClampedArray(16 * 16 * 4) }),
      }),
    }),
  },
};
ctx.window = ctx;
ctx.window.addEventListener = () => {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('src/jm_view_server/static/js/reader-trim.js', 'utf8'), ctx);

const gifImg = {
  complete: true, naturalWidth: 800, naturalHeight: 1200,
  src: 'blob:https://example.com/abc',
  currentSrc: 'blob:https://example.com/abc',
  getAttribute: k => (k === 'data-original' ? '/view_file?path=%2Fbooks%2Fdemo.cbz%3A%3Aanim.gif' : ''),
};
assert.equal(ctx.JmvAutoTrim.isAnimatedImage(gifImg), true);
const res = ctx.JmvAutoTrim.detectImageTrim(gifImg);
assert.equal(res.trimmed, false);
assert.equal(drawCalls, 0, 'animated GIF must bypass single-frame canvas sampling');
""")


def test_frontend_cr_css_security_and_archive_contracts():
    index_css = (ROOT / 'src/jm_view_server/static/css/index-page.css').read_text(encoding='utf-8')
    assert 'var(--surface)' not in index_css, 'index-page.css must not reference undefined var(--surface)'
    assert '.file-pending-row.is-chapter-only' in index_css

    toolbar_css = (ROOT / 'src/jm_view_server/static/css/reader-toolbar.css').read_text(encoding='utf-8')
    assert 'right: calc(100% + 42px)' in toolbar_css
    assert 'grid-template-columns: repeat(3, minmax(0, 1fr));' in toolbar_css
    assert '.more-pop #tAutoTrim.active' in toolbar_css
    assert '.more-pop-section' not in toolbar_css

    about_css = (ROOT / 'src/jm_view_server/static/css/settings-about.css').read_text(encoding='utf-8')
    assert '.settings-preload-pills button { min-height: 44px; }' in about_css

    modes_css = (ROOT / 'src/jm_view_server/static/css/reader-modes.css').read_text(encoding='utf-8')
    assert '.stream.reader-double-paged-mode .reader-double-blank-remove' in modes_css
    assert 'min-height: 44px' in modes_css

    extras_css = (ROOT / 'src/jm_view_server/static/css/reader-extras.css').read_text(encoding='utf-8')
    assert '.stream.reader-double-paged-mode .reader-double-blank-remove' in extras_css

    spa_js = (ROOT / 'src/jm_view_server/static/js/index_spa.js').read_text(encoding='utf-8')
    assert '${file.name}' not in spa_js
    assert '${file.path}' not in spa_js
    assert '${file.target_path}' not in spa_js
    assert '${img.filename}' not in spa_js
    assert 'spaUnlockRequestToken' in spa_js

    index_page_js = (ROOT / 'src/jm_view_server/static/js/index-page.js').read_text(encoding='utf-8')
    assert 'archiveUnlockRequestToken' in index_page_js

    col_js = (ROOT / 'src/jm_view_server/static/js/column-view.js').read_text(encoding='utf-8')
    assert 'entry.archiveLocked = Boolean(data.archiveLocked)' in col_js
    assert 'entry.isReadOnly = Boolean(data.isReadOnly)' in col_js
    assert 'openArchiveUnlockModal' in col_js

    meta_js = (ROOT / 'src/jm_view_server/static/js/reader-metadata.js').read_text(encoding='utf-8')
    assert "setAttribute('data-no-i18n', '1')" in meta_js
    assert '!isArchiveAlbum' in meta_js

    actions_js = (ROOT / 'src/jm_view_server/static/js/reader-image-actions.js').read_text(encoding='utf-8')
    assert 'isArchiveImageTarget' in actions_js
    assert 'favoriteButton.hidden = archiveOnly' in actions_js
