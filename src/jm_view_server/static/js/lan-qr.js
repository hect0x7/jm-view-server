/* ---------- 局域网二维码：顶栏地址胶囊浮层 / 移动端居中弹层 / 设置页内嵌卡片 ----------
   二维码由 GET /api/lan_qr.svg 生成（只编码服务器自身地址）；响应头 X-JMV-LAN-URL 给出与码一致的地址。
   SVG 不直接 innerHTML：解析后只取 viewBox 与 path d 重建节点，杜绝注入。 */
(function () {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var HINT = '手机连同一 Wi-Fi 扫码直达';
  var LOOPBACK_WARN = ['当前服务只监听本机，手机无法访问。去掉启动参数 ', '-H 127.0.0.1', ' 后重试。'];
  var pop = null;
  var popState = { anchor: null, opener: null, sheet: false };
  var copyTimers = new WeakMap();

  function ico(name) { return (typeof window.icon === 'function') ? window.icon(name) : ''; }

  function fallbackUrl(addr) {
    var proto = (window.location && window.location.protocol === 'https:') ? 'https:' : 'http:';
    return addr ? proto + '//' + addr : window.location.origin;
  }

  function buildSafeSvg(text) {
    var doc = new DOMParser().parseFromString(text, 'image/svg+xml');
    var src = doc.documentElement;
    if (!src || src.nodeName.toLowerCase() !== 'svg') throw new Error('二维码格式无效');
    var viewBox = src.getAttribute('viewBox') || '';
    if (!/^0 0 \d{1,3} \d{1,3}$/.test(viewBox)) throw new Error('二维码格式无效');
    var svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('viewBox', viewBox);
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', '局域网访问二维码');
    Array.prototype.forEach.call(src.getElementsByTagName('path'), function (p) {
      var d = p.getAttribute('d') || '';
      if (!/^[Mhvz0-9,\- ]*$/.test(d)) return;
      var path = document.createElementNS(SVG_NS, 'path');
      path.setAttribute('d', d);
      path.setAttribute('fill', 'currentColor');
      svg.appendChild(path);
    });
    return svg;
  }

  function fetchLanQr() {
    return fetch('/api/lan_qr.svg', { cache: 'no-store', credentials: 'same-origin' }).then(function (resp) {
      if (!resp.ok) throw new Error(resp.status === 401 ? '请先登录后查看二维码' : '二维码加载失败（' + resp.status + '）');
      var url = resp.headers.get('X-JMV-LAN-URL') || '';
      var reachable = resp.headers.get('X-JMV-LAN-Reachable') !== '0';
      return resp.text().then(function (text) {
        return { svg: buildSafeSvg(text), url: url, reachable: reachable };
      });
    });
  }

  function setCopied(btn, on) {
    var label = btn.querySelector('.lan-qr-copy-label');
    var iconEl = btn.querySelector('.lan-qr-copy-ico');
    btn.classList.toggle('is-copied', on);
    if (label) label.textContent = on ? '已复制' : '复制地址';
    if (iconEl) iconEl.innerHTML = ico(on ? 'check' : 'copy');
  }

  function copyUrl(btn, url) {
    var copy = window.jmvCopyText || function () { return Promise.resolve(false); };
    copy(url).then(function (ok) {
      if (!ok) {
        if (window.toast) window.toast('复制失败，请手动复制：' + url, 'error');
        return;
      }
      if (window.toast) window.toast('访问地址已复制', 'success');
      setCopied(btn, true);
      clearTimeout(copyTimers.get(btn));
      copyTimers.set(btn, setTimeout(function () { setCopied(btn, false); }, 1500));
    });
  }

  /* 在容器里渲染：浅色静区底板 + 地址 + 复制按钮 + 提示。返回加载 Promise。 */
  function mount(container, options) {
    var opts = options || {};
    container.classList.add('lan-qr-body');
    container.innerHTML = '';

    var plate = document.createElement('div');
    plate.className = 'lan-qr-plate is-loading';
    plate.setAttribute('aria-busy', 'true');
    var code = document.createElement('div');
    code.className = 'lan-qr-code';
    plate.appendChild(code);

    var info = document.createElement('div');
    info.className = 'lan-qr-info';
    var urlEl = document.createElement('code');
    urlEl.className = 'lan-qr-url';
    urlEl.textContent = opts.fallbackUrl || '';
    var copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'btn btn-outline lan-qr-copy';
    copyBtn.innerHTML = '<span class="lan-qr-copy-ico" aria-hidden="true"></span><span class="lan-qr-copy-label">复制地址</span>';
    copyBtn.querySelector('.lan-qr-copy-ico').innerHTML = ico('copy');
    copyBtn.addEventListener('click', function () { copyUrl(copyBtn, urlEl.textContent || fallbackUrl('')); });
    var hint = document.createElement('p');
    hint.className = 'lan-qr-hint';
    hint.textContent = HINT;
    var warn = document.createElement('p');
    warn.className = 'lan-qr-warn';
    warn.hidden = true;
    var warnCode = document.createElement('code');
    warnCode.textContent = LOOPBACK_WARN[1];
    warn.append(LOOPBACK_WARN[0], warnCode, LOOPBACK_WARN[2]);
    var row = document.createElement('div');
    row.className = 'lan-qr-url-row';
    row.append(urlEl, copyBtn);
    info.append(hint, row, warn);
    container.append(plate, info);
    if (window.JmvI18n && typeof window.JmvI18n.getLang === 'function' && window.JmvI18n.getLang() === 'en' && typeof window.JmvI18n.applyDom === 'function') {
      window.JmvI18n.applyDom(container);
    }

    return fetchLanQr().then(function (res) {
      code.appendChild(res.svg);
      if (res.url) urlEl.textContent = res.url;
      warn.hidden = res.reachable;
      plate.classList.remove('is-loading');
      plate.removeAttribute('aria-busy');
      return res;
    }).catch(function (err) {
      plate.classList.remove('is-loading');
      plate.classList.add('is-error');
      plate.removeAttribute('aria-busy');
      code.textContent = (err && err.message) || '二维码加载失败';
      return null;
    });
  }

  function ensurePopover() {
    if (pop) return pop;
    pop = document.createElement('div');
    pop.className = 'lan-qr-pop jmv-popover';
    pop.id = 'lanQrPopover';
    pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-labelledby', 'lanQrTitle');
    pop.hidden = true;
    pop.innerHTML = '<div class="lan-qr-head"><span class="lan-qr-head-ico" aria-hidden="true"></span>' +
      '<span class="lan-qr-title" id="lanQrTitle">手机扫码访问</span>' +
      '<button type="button" class="lan-qr-close" aria-label="关闭" title="关闭"></button></div>' +
      '<div class="lan-qr-mount"></div>';
    pop.querySelector('.lan-qr-head-ico').innerHTML = ico('qrcode');
    pop.querySelector('.lan-qr-close').innerHTML = ico('x') || '×';
    pop.querySelector('.lan-qr-close').addEventListener('click', function () { close(true); });
    var backdrop = document.createElement('div');
    backdrop.className = 'lan-qr-backdrop';
    backdrop.hidden = true;
    backdrop.addEventListener('click', function () { close(true); });
    document.body.append(backdrop, pop);
    pop._backdrop = backdrop;
    return pop;
  }

  function anchorVisible(el) {
    if (!el || !el.isConnected) return false;
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }

  function position() {
    if (!pop || pop.hidden) return;
    if (popState.sheet || !anchorVisible(popState.anchor)) {
      pop.classList.add('is-sheet');
      pop.style.left = pop.style.top = '';
      pop._backdrop.hidden = false;
      return;
    }
    pop.classList.remove('is-sheet');
    pop._backdrop.hidden = true;
    var r = popState.anchor.getBoundingClientRect();
    var w = pop.offsetWidth;
    var vw = document.documentElement.clientWidth;
    var left = Math.min(Math.max(8, r.right - w), vw - w - 8);
    pop.style.left = Math.max(8, left) + 'px';
    pop.style.top = Math.round(r.bottom + 8) + 'px';
  }

  function onPointerDown(e) {
    if (!pop || pop.hidden) return;
    if (pop.contains(e.target)) return;
    if (popState.anchor && popState.anchor.contains(e.target)) return;
    close(false);
  }

  function onKey(e) {
    if (e.key === 'Escape' && pop && !pop.hidden) {
      e.stopPropagation();
      close(true);
    }
  }

  function open(anchor, options) {
    var opts = options || {};
    ensurePopover();
    var narrow = window.matchMedia && window.matchMedia('(max-width: 640px)').matches;
    popState.anchor = anchor || null;
    popState.opener = opts.opener || anchor || document.activeElement;
    popState.sheet = !!opts.sheet || narrow;
    var addr = opts.addr || (anchor && anchor.getAttribute('data-addr')) || '';
    mount(pop.querySelector('.lan-qr-mount'), { fallbackUrl: fallbackUrl(addr) }).then(function () {
      position();
    });
    pop.hidden = false;
    if (anchor) anchor.setAttribute('aria-expanded', 'true');
    position();
    requestAnimationFrame(function () { if (pop && !pop.hidden) pop.classList.add('is-open'); });
    document.addEventListener('pointerdown', onPointerDown, true);
    document.addEventListener('keydown', onKey, true);
    window.addEventListener('resize', position);
    var focusTarget = pop.querySelector('.lan-qr-copy') || pop.querySelector('.lan-qr-close');
    if (focusTarget) focusTarget.focus({ preventScroll: true });
  }

  function close(restoreFocus) {
    if (!pop || pop.hidden) return;
    pop.hidden = true;
    pop.classList.remove('is-open');
    pop._backdrop.hidden = true;
    if (popState.anchor) popState.anchor.setAttribute('aria-expanded', 'false');
    document.removeEventListener('pointerdown', onPointerDown, true);
    document.removeEventListener('keydown', onKey, true);
    window.removeEventListener('resize', position);
    var opener = popState.opener;
    popState.anchor = popState.opener = null;
    if (restoreFocus && opener && opener.isConnected && opener.focus) {
      var rect = opener.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) opener.focus({ preventScroll: true });
    }
  }

  function toggle(anchor, options) {
    if (pop && !pop.hidden && popState.anchor === anchor) close(true);
    else open(anchor, options);
  }

  window.JmvLanQr = {
    fetch: fetchLanQr,
    mount: mount,
    open: open,
    close: close,
    toggle: toggle,
    isOpen: function () { return !!(pop && !pop.hidden); }
  };
})();
