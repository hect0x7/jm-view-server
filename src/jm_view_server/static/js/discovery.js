(function () {
  'use strict';

  const byId = id => document.getElementById(id);
  const stage = byId('stage');
  const artwork = byId('artwork');

  document.querySelectorAll('[data-ds-icon]').forEach(node => {
    node.innerHTML = icon(node.dataset.dsIcon);
    node.setAttribute('aria-hidden', 'true');
  });

  function key(path) {
    return /^(?:[a-z]:[\\/]|[\\/]{2})/i.test(path) ? path.replace(/\\/g, '/').toLowerCase() : path;
  }

  function load(name, fallback, session = false) {
    try {
      const value = JSON.parse((session ? sessionStorage : localStorage).getItem(name));
      if (value != null && Array.isArray(value) === Array.isArray(fallback)) return value;
    } catch (e) {}
    return fallback;
  }

  function save(name, value, session = false) {
    try {
      (session ? sessionStorage : localStorage).setItem(name, JSON.stringify(value));
      return true;
    } catch (e) { return false; }
  }

  function remember(storageKey, path) {
    const recent = load(storageKey, []).filter(item => item !== key(path));
    recent.push(key(path));
    save(storageKey, recent.slice(-256));
  }

  // Shuffle within tiers. A card not seen on this browser outranks one just visited.
  function rank(items, recent, hasRead = () => false) {
    const seen = new Map(recent.map((path, i) => [path, i]));
    return items.map(item => {
      const index = seen.get(key(item.path));
      const tier = index === undefined ? 0 : (index < recent.length / 2 ? 1 : 2);
      return {item, score: (hasRead(item) ? 3 : 0) + tier + Math.random()};
    }).sort((a, b) => a.score - b.score).map(record => record.item);
  }

  function readerUrl(path, image, from) {
    return '/jm_view?' + new URLSearchParams({path, image, from});
  }

  function thumb(path, width, height) {
    return '/api/thumb?' + new URLSearchParams({path, w: width, h: height});
  }

  // 仅限制元数据读取。单次请求超时后仍可重试，页面退出则由调用方静默取消。
  async function fetchJSON(url, signal) {
    const request = new AbortController();
    const cancel = () => request.abort();
    if (signal?.aborted) cancel();
    else signal?.addEventListener('abort', cancel, {once: true});
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; cancel(); }, 15000);
    try {
      const response = await fetch(url, {signal: request.signal, cache: 'no-store'});
      const data = await response.json().catch(() => null);
      // 响应头已到、正文尚在传输时也可能取消，不能将中止误判为收藏或目录失效。
      if (request.signal.aborted) throw request.signal.reason || new Error('请求已取消');
      if (response.ok && data) return data;
      const error = new Error((data && data.error) || '请求失败，请稍后重试');
      error.status = response.status;
      throw error;
    } catch (error) {
      if (!timedOut || signal?.aborted) throw error;
      const timeout = new Error('请求超时，请检查网络和目录是否可用后重试。');
      timeout.name = 'TimeoutError';
      throw timeout;
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', cancel);
    }
  }

  function state(title, message = '', action, href, label) {
    byId('player').hidden = Boolean(title);
    byId('playerState').hidden = !title;
    byId('stateTitle').textContent = title || '';
    byId('stateMessage').textContent = message;
    byId('retry').hidden = !action;
    byId('retry').onclick = action || null;
    byId('stateLink').hidden = !href;
    byId('stateLink').href = href || '/';
    byId('stateLink').textContent = label || '';
  }

  function errorState(title, error, retry) {
    if (error.status === 401) return state('请先登录', '', null, '/login', '去登录');
    const message = error.status || error.name === 'TimeoutError' ? error.message : '网络连接中断，请重试';
    state(title, message, retry, '/', '文件浏览');
  }

  // A late response must not replace a newer swipe's image, caption, or retry button.
  let currentImage = null;
  function showArt(url, alt, direction = '') {
    if (currentImage) {
      currentImage.onload = currentImage.onerror = null;
      currentImage.removeAttribute('src');
    }
    const image = new Image();
    currentImage = image;
    image.alt = alt;
    image.draggable = false;
    image.decoding = 'async';
    artwork.hidden = true;
    byId('artState').hidden = false;
    byId('artMessage').textContent = '载入画面…';
    byId('retryArt').hidden = true;
    image.onload = function () {
      if (currentImage !== image) return;
      artwork.style.setProperty('--ratio', image.naturalWidth / image.naturalHeight);
      artwork.replaceChildren(image);
      artwork.hidden = false;
      byId('artState').hidden = true;
      if (!artwork.animate || window.jmvPrefersReducedMotion()) return;
      const start = {up: 'translateY(32px)', down: 'translateY(-32px)',
        left: 'translateX(32px)', right: 'translateX(-32px)'};
      artwork.animate([{transform: start[direction] || 'scale(.99)', opacity: .55},
        {transform: 'none', opacity: 1}], {duration: 240, easing: 'cubic-bezier(.32,.72,0,1)'});
    };
    image.onerror = function () {
      if (currentImage !== image) return;
      byId('artMessage').textContent = '画面加载失败，原图可能已移动';
      byId('retryArt').hidden = false;
      byId('retryArt').onclick = () => showArt(url, alt);
    };
    image.src = url;
  }

  // 文件页的盲盒本身是原生对话框，只有最上层的播放器可以响应操作。
  const playerDialog = stage.closest('dialog');
  function blocked() {
    return (playerDialog && !playerDialog.open) ||
      document.querySelector('dialog[open]:not(#blindboxDialog)');
  }

  function shortcuts(callback) {
    document.addEventListener('keydown', event => {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey ||
          blocked() ||
          event.target.closest('input, select, textarea, [contenteditable]')) return;
      const action = callback[event.key];
      if (typeof action !== 'function') return;
      event.preventDefault();
      if (!event.repeat) action();
    });
  }

  function swipe(actions) {
    let origin;
    const reduced = window.jmvPrefersReducedMotion;
    function reset() {
      origin = null;
      artwork.classList.remove('dragging');
      artwork.style.removeProperty('transform');
    }
    stage.addEventListener('pointerdown', event => {
      if (!event.isPrimary || event.button !== 0 || event.target.closest('button, a') ||
          blocked()) return reset();
      origin = {x: event.clientX, y: event.clientY, id: event.pointerId, started: Date.now()};
      stage.setPointerCapture(event.pointerId);
    });
    stage.addEventListener('pointermove', event => {
      if (!origin || event.pointerId !== origin.id) return;
      const dx = event.clientX - origin.x, dy = event.clientY - origin.y;
      if (Math.max(Math.abs(dx), Math.abs(dy)) < 6) return;
      origin.moved = true;
      if (reduced()) return;
      const horizontal = !actions.up || Math.abs(dx) > Math.abs(dy);
      artwork.classList.add('dragging');
      const offset = Math.max(-80, Math.min(80, (horizontal ? dx : dy) * .5));
      artwork.style.transform = (horizontal ? 'translateX(' : 'translateY(') + offset + 'px)';
    });
    stage.addEventListener('pointerup', event => {
      if (!origin || event.pointerId !== origin.id) return;
      const dx = event.clientX - origin.x, dy = event.clientY - origin.y;
      const tap = !origin.moved && Math.max(Math.abs(dx), Math.abs(dy)) < 6 && Date.now() - origin.started < 420;
      reset();
      if (blocked()) return;
      if (tap && actions.tap && !artwork.hidden) return actions.tap();
      const horizontal = Math.abs(dx) > Math.abs(dy);
      const distance = Math.abs(horizontal ? dx : dy);
      const threshold = Math.max(36, Math.min(70, (horizontal ? stage.clientWidth : stage.clientHeight) * .13));
      if (distance < threshold) return;
      const direction = horizontal ? (dx < 0 ? 'left' : 'right') : (dy < 0 ? 'up' : 'down');
      if (actions[direction]) actions[direction]();
    });
    ['pointercancel', 'lostpointercapture'].forEach(name => stage.addEventListener(name, reset));
    window.addEventListener('blur', reset);
  }

  window.JmvDiscovery = {byId, key, load, save, remember, rank, readerUrl, thumb, fetchJSON,
    state, errorState, showArt, shortcuts, swipe};
})();
