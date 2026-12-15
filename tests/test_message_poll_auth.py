"""Verify background polling (messages & sync) stops when unauthenticated and resumes after login."""
import subprocess
from pathlib import Path


def _run_node(script: str, *args: str) -> None:
    proc = subprocess.run(
        ['node', '-e', script, *args],
        capture_output=True,
        text=True,
        encoding='utf-8',
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    assert proc.returncode == 0, f'stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}'


def test_common_message_poll_stops_on_403_and_logged_out():
    common_js = Path(__file__).parents[1] / 'src/jm_view_server/static/js/common.js'
    script = r"""
const vm = require('vm'), fs = require('fs'), assert = require('assert');

function createHarness(pathname, responses) {
  const storage = new Map();
  const docListeners = {};
  const winListeners = {};
  const timers = new Map();
  let nextTimerId = 1;
  const fetches = [];
  let respIdx = 0;

  const localStorage = {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  };

  const document = {
    hidden: false,
    body: { classList: { contains: () => false }, appendChild: () => {} },
    addEventListener: (type, fn) => (docListeners[type] ||= []).push(fn),
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
  };

  const imageLoader = { scan: () => {}, loadAll: () => {} };
  const window = {
    location: { pathname },
    addEventListener: (type, fn) => (winListeners[type] ||= []).push(fn),
    JmvImageLoader: imageLoader,
    scrollTo: () => {},
    open: () => {},
  };

  const setTimeoutFn = (fn, delay) => {
    const id = nextTimerId++;
    timers.set(id, { fn, delay });
    return id;
  };
  const clearTimeoutFn = (id) => { timers.delete(id); };

  const context = {
    window,
    document,
    localStorage,
    JmvImageLoader: imageLoader,
    setTimeout: setTimeoutFn,
    clearTimeout: clearTimeoutFn,
    requestAnimationFrame: (fn) => fn(),
    fetch: async (url) => {
      fetches.push(url);
      const spec = responses[Math.min(respIdx++, responses.length - 1)];
      return {
        ok: spec.status >= 200 && spec.status < 300,
        status: spec.status,
        json: async () => spec.body || { messages: [] },
      };
    },
  };

  vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
  (docListeners.DOMContentLoaded || []).forEach((fn) => fn());

  return {
    fetches,
    timers,
    storage,
    flushMicrotasks: async () => {
      for (let i = 0; i < 6; i++) await Promise.resolve();
    },
    runPendingTimers: async () => {
      const entries = Array.from(timers.entries());
      timers.clear();
      for (const [, t] of entries) {
        await t.fn();
      }
      for (let i = 0; i < 6; i++) await Promise.resolve();
    },
    emitVisibility: (hidden) => {
      document.hidden = hidden;
      (docListeners.visibilitychange || []).forEach((fn) => fn());
    },
    emitStorage: (key, newValue) => {
      (winListeners.storage || []).forEach((fn) => fn({ key, newValue }));
    },
  };
}

(async () => {
  // 1. /login and /login/ never request /api/messages
  for (const loginPath of ['/login', '/login/']) {
    const h = createHarness(loginPath, [{ status: 403 }]);
    await h.flushMicrotasks();
    assert.strictEqual(h.fetches.length, 0, `${loginPath} must not fetch /api/messages`);
    assert.strictEqual(h.timers.size, 0, `${loginPath} must not schedule poll timers`);
  }

  // 2. Receiving 403 stops polling and ignores visibilitychange until another tab logs in
  const h = createHarness('/', [
    { status: 200, body: { messages: [{ id: 1796918197364, sender: 's', content: 'hi' }] } },
    { status: 403 },
    { status: 200, body: { messages: [] } },
  ]);
  await h.flushMicrotasks();
  assert.deepStrictEqual(h.fetches, ['/api/messages?since_id=0&limit=1']);
  assert.strictEqual(h.timers.size, 1, 'initial 200 schedules next poll');

  // Next poll hits 403 -> must stop scheduling
  await h.runPendingTimers();
  assert.deepStrictEqual(h.fetches, [
    '/api/messages?since_id=0&limit=1',
    '/api/messages?since_id=1796918197364&limit=1',
  ]);
  assert.strictEqual(h.timers.size, 0, '403 must stop future poll timers');

  // visibilitychange must not trigger another 403 while blocked
  h.emitVisibility(true);
  h.emitVisibility(false);
  await h.flushMicrotasks();
  assert.strictEqual(h.fetches.length, 2, 'visibilitychange must not fetch after 403');
  assert.strictEqual(h.timers.size, 0, 'visibilitychange must not reschedule after 403');

  // Cross-tab logged_in restores polling
  h.emitStorage('jmv-auth-state', 'logged_in:123456');
  await h.flushMicrotasks();
  assert.strictEqual(h.fetches.length, 3, 'logged_in storage event resumes polling');
  assert.strictEqual(h.timers.size, 1, 'resumed poll schedules timer');

  // Cross-tab logged_out immediately cancels timers before next 403
  h.emitStorage('jmv-auth-state', 'logged_out:123457');
  assert.strictEqual(h.timers.size, 0, 'logged_out cancels pending poll timer');
  h.emitVisibility(false);
  await h.flushMicrotasks();
  assert.strictEqual(h.fetches.length, 3, 'no fetch after logged_out');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    _run_node(script, str(common_js))


def test_message_page_poll_stops_on_403_and_resumes_on_login():
    message_js = Path(__file__).parents[1] / 'src/jm_view_server/static/js/message.js'
    script = r"""
const vm = require('vm'), fs = require('fs'), assert = require('assert');

const storage = new Map();
const docListeners = {};
const winListeners = {};
const intervals = new Map();
let nextIntervalId = 1;
const fetches = [];
let statusCode = 200;

function makeEl() {
  return {
    value: '',
    textContent: '',
    innerHTML: '',
    disabled: false,
    scrollTop: 0,
    scrollHeight: 100,
    clientHeight: 100,
    style: {},
    dataset: {},
    classList: {
      add: () => {},
      remove: () => {},
      toggle: () => {},
      contains: () => false,
    },
    addEventListener: () => {},
    querySelector: () => null,
    querySelectorAll: () => [],
    appendChild: () => {},
    setAttribute: () => {},
  };
}

const elements = {
  chatMessages: makeEl(),
  messageInput: makeEl(),
  sendBtn: makeEl(),
  nicknameInput: makeEl(),
  newMsgHint: makeEl(),
  charCount: makeEl(),
};

const document = {
  hidden: false,
  addEventListener: (type, fn) => (docListeners[type] ||= []).push(fn),
  getElementById: (id) => elements[id] || null,
  createElement: () => makeEl(),
};

const window = {
  location: { pathname: '/message' },
  MESSAGE_CONFIG: { defaultNickname: 'test', isLocal: true },
  addEventListener: (type, fn) => (winListeners[type] ||= []).push(fn),
};

const localStorage = {
  getItem: (k) => (storage.has(k) ? storage.get(k) : null),
  setItem: (k, v) => storage.set(k, String(v)),
  removeItem: (k) => storage.delete(k),
};

const context = {
  window,
  document,
  localStorage,
  console,
  setInterval: (fn, delay) => {
    const id = nextIntervalId++;
    intervals.set(id, { fn, delay });
    return id;
  },
  clearInterval: (id) => intervals.delete(id),
  setTimeout: () => 1,
  clearTimeout: () => {},
  fetch: async (url) => {
    fetches.push(url);
    return {
      ok: statusCode >= 200 && statusCode < 300,
      status: statusCode,
      json: async () => ({ messages: [], active_ids: [] }),
    };
  },
};

vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
(docListeners.DOMContentLoaded || []).forEach((fn) => fn());

(async () => {
  const flush = async () => {
    for (let i = 0; i < 6; i++) await Promise.resolve();
  };
  await flush();
  assert.strictEqual(fetches.length, 1);
  assert.strictEqual(intervals.size, 1);

  // Trigger 403 on next interval tick
  statusCode = 403;
  for (const [, item] of Array.from(intervals.entries())) {
    item.fn();
  }
  await flush();
  assert.strictEqual(fetches.length, 2);
  assert.strictEqual(intervals.size, 0, '403 must clear setInterval on /message');

  // visibilitychange must not fetch while authBlocked
  document.hidden = false;
  (docListeners.visibilitychange || []).forEach((fn) => fn());
  await flush();
  assert.strictEqual(fetches.length, 2);

  // Cross-tab logged_in restores polling
  statusCode = 200;
  (winListeners.storage || []).forEach((fn) => fn({ key: 'jmv-auth-state', newValue: 'logged_in:999' }));
  await flush();
  assert.strictEqual(fetches.length, 3);
  assert.strictEqual(intervals.size, 1);
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    _run_node(script, str(message_js))


def test_sync_poll_stops_on_401_and_logged_out():
    sync_js = Path(__file__).parents[1] / 'src/jm_view_server/static/js/sync.js'
    script = r"""
const vm = require('vm'), fs = require('fs'), assert = require('assert');

function createHarness(pathname, responder) {
  const storage = new Map();
  const docListeners = {};
  const winListeners = {};
  const intervals = new Map();
  let nextIntervalId = 1;
  const fetches = [];

  const localStorage = {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  };

  const document = {
    hidden: false,
    addEventListener: (type, fn) => (docListeners[type] ||= []).push(fn),
  };

  const window = {
    location: { pathname },
    addEventListener: (type, fn) => (winListeners[type] ||= []).push(fn),
    dispatchEvent: () => {},
    setTimeout: () => 1,
    clearTimeout: () => {},
    setInterval: (fn, delay) => {
      const id = nextIntervalId++;
      intervals.set(id, { fn, delay });
      return id;
    },
    clearInterval: (id) => intervals.delete(id),
  };

  const context = {
    window,
    document,
    localStorage,
    CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts?.detail; } },
    fetch: async (url) => {
      fetches.push(url);
      return responder(url);
    },
  };

  vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);

  return {
    window,
    fetches,
    intervals,
    emitFocus: () => (winListeners.focus || []).forEach((fn) => fn()),
    emitVisibility: (hidden) => {
      document.hidden = hidden;
      (docListeners.visibilitychange || []).forEach((fn) => fn());
    },
    emitStorage: (key, newValue) => {
      (winListeners.storage || []).forEach((fn) => fn({ key, newValue }));
    },
    flush: async () => {
      for (let i = 0; i < 6; i++) await Promise.resolve();
    },
  };
}

(async () => {
  // 1. /login never requests /api/sync/config
  const loginH = createHarness('/login', async () => ({
    ok: false, status: 401, json: async () => ({ error: 'Unauthorized' }),
  }));
  await loginH.window.JmvSync.ready;
  assert.strictEqual(loginH.fetches.length, 0, '/login must not fetch /api/sync/config');
  assert.strictEqual(loginH.intervals.size, 0, '/login must not start sync interval');

  // 2. 401 stops interval, focus, and visibilitychange refreshes until logged_in
  let authed = false;
  const h = createHarness('/', async (url) => {
    if (!authed) {
      return { ok: false, status: 401, json: async () => ({ error: 'Unauthorized' }) };
    }
    if (url === '/api/sync/config') {
      return {
        ok: true,
        status: 200,
        json: async () => ({ server_id: 'srv', enabled: false, scopes: {} }),
      };
    }
    return { ok: true, status: 200, json: async () => ({ entries: {} }) };
  });

  await h.window.JmvSync.ready;
  assert.deepStrictEqual(h.fetches, ['/api/sync/config']);
  assert.strictEqual(h.intervals.size, 0, '401 must clear sync interval');

  h.emitFocus();
  h.emitVisibility(false);
  await h.flush();
  assert.strictEqual(h.fetches.length, 1, 'focus/visibilitychange must not fetch /api/sync/config after 401');

  // Cross-tab logged_in resumes sync
  authed = true;
  h.emitStorage('jmv-auth-state', 'logged_in:1001');
  await h.flush();
  assert.strictEqual(h.fetches.length, 2, 'logged_in resumes sync refresh');
  assert.strictEqual(h.intervals.size, 1, 'logged_in restarts sync interval');

  // Cross-tab logged_out immediately stops sync before next 401
  h.emitStorage('jmv-auth-state', 'logged_out:1002');
  assert.strictEqual(h.intervals.size, 0, 'logged_out clears sync interval');
  h.emitFocus();
  await h.flush();
  assert.strictEqual(h.fetches.length, 2, 'focus must not fetch after logged_out');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    _run_node(script, str(sync_js))
