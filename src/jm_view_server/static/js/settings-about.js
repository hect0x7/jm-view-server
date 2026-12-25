/* ---------- 设置 · 关于与更新（#about） ----------
   版本与更新：GET /api/update/check（force=1 仅本机生效）、POST /api/update/apply、轮询 /api/update/status，
   进入 applying 后轮询 /api/info 等版本号变化再刷新（90 秒超时给出日志指引）。
   更新设置：GET/PUT /api/update/settings（自动检查、自定义 https 更新源；PUT 仅本机）。
   手机扫码：复用 lan-qr.js 内嵌二维码。
   服务管理：/api/desktop/*（仅本机；非桌面模式只显示只读信息）。
   更新日志只用 createElement + textContent 渲染 Markdown 子集，全程不拼 HTML。 */
(function () {
  'use strict';
  var root = document.getElementById('aboutSettings');
  if (!root) return;

  var $ = function (id) { return document.getElementById(id); };
  var updatePanel = $('aboutUpdatePanel');
  var checkBtn = $('aboutCheckBtn');
  var applyBtn = $('aboutApplyBtn');
  var autoCheckBtn = $('aboutAutoCheck');
  var desktopPanel = $('aboutDesktopPanel');
  var remoteNote = $('aboutRemoteNote');
  var checkMarkup = checkBtn.innerHTML;
  var applyMarkup = applyBtn.innerHTML;

  var MODE_LABELS = {
    setup: 'Windows 安装版', portable: 'Windows 便携版', frozen: '独立版',
    pip: 'Python 环境（pip 安装）', source: '源码模式'
  };
  var RESTART_TIMEOUT_MS = 90000;
  var LOOPBACK_HOSTS = ['127.0.0.1', 'localhost', '[::1]', '::1'];

  var state = {
    info: null,          // /api/info
    result: null,        // /api/update/check
    desktop: null,       // /api/desktop/status（仅本机）
    loopback: LOOPBACK_HOSTS.indexOf(window.location.hostname) !== -1,
    checking: false,
    pendingRecheck: false,
    pendingTarget: null,
    applying: false,
    relaunchManual: false,
    relaunchMessage: '',
    shutDown: false
  };
  var timers = { status: 0, restart: 0, uptime: 0 };

  function ico(name) { return (typeof window.icon === 'function') ? window.icon(name) : ''; }
  function toast(msg, type) { if (window.toast) window.toast(msg, type); }
  function update(target, fn) {
    if (window.runSettingsUpdate) window.runSettingsUpdate(target, fn, { keepFocus: Boolean(target) });
    else fn();
  }

  function api(method, url, body) {
    var init = { method: method, cache: 'no-store', credentials: 'same-origin', headers: {} };
    if (body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    return fetch(url, init).then(function (resp) {
      return resp.json().catch(function () { return {}; }).then(function (data) {
        return { ok: resp.ok, status: resp.status, data: data || {} };
      });
    });
  }

  function errorText(res, fallback) {
    if (res && res.status === 401) return '登录已失效，请刷新页面重新登录';
    if (res && res.status === 403) return '只能在运行服务的电脑上操作';
    return (res && res.data && res.data.error) || fallback;
  }

  function setText(id, text) { var el = $(id); if (el) el.textContent = text; }

  function formatTime(value) {
    if (value === null || value === undefined || value === '') return '—';
    var date;
    if (typeof value === 'number') date = new Date(value < 1e12 ? value * 1000 : value);
    else date = new Date(value);
    if (isNaN(date.getTime())) return '—';
    try {
      var locale = (window.JmvI18n && window.JmvI18n.getLang() === 'en') ? 'en-US' : 'zh-CN';
      return date.toLocaleString(locale, { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
    } catch (e) { return date.toISOString().slice(0, 16).replace('T', ' '); }
  }

  function formatUptime(startedAt) {
    if (startedAt === null || startedAt === undefined || startedAt === '') return '—';
    var start = typeof startedAt === 'number' ? (startedAt < 1e12 ? startedAt * 1000 : startedAt) : Date.parse(startedAt);
    if (!start || isNaN(start)) return '—';
    var sec = Math.max(0, Math.floor((Date.now() - start) / 1000));
    var d = Math.floor(sec / 86400), h = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60);
    if (d) return d + ' 天 ' + h + ' 小时';
    if (h) return h + ' 小时 ' + m + ' 分钟';
    return Math.max(1, m) + ' 分钟';
  }

  function formatSize(bytes) {
    if (!bytes) return '0 MB';
    return (bytes / 1048576).toFixed(bytes >= 104857600 ? 0 : 1) + ' MB';
  }

  function safeHttpUrl(value) {
    if (!value || typeof value !== 'string') return '';
    try {
      var url = new URL(value, window.location.href);
      return (url.protocol === 'https:' || url.protocol === 'http:') ? url.href : '';
    } catch (e) { return ''; }
  }

  /* ---------------- 版本与更新 ---------------- */

  function modeLabel() {
    var mode = (state.info && state.info.mode) || (state.result && state.result.kind) || '';
    var label = MODE_LABELS[mode] || '运行模式未知';
    if (state.info && state.info.desktop) label += ' · 桌面模式';
    return label;
  }

  function setUpdateStatus(kind, text) {
    updatePanel.setAttribute('data-status', kind);
    setText('aboutUpdateStatus', text);
  }

  function setBadge(text, active) {
    var badge = $('aboutUpdateBadge');
    badge.textContent = text;
    badge.classList.toggle('is-active', Boolean(active));
  }

  function setProgress(percent, label) {
    var wrap = $('aboutProgress');
    var bar = $('aboutProgressBar');
    var track = $('aboutProgressTrack');
    if (percent === null) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;
    var indeterminate = percent < 0;
    wrap.classList.toggle('is-indeterminate', indeterminate);
    var value = indeterminate ? 0 : Math.max(0, Math.min(100, Math.round(percent)));
    bar.style.width = indeterminate ? '' : value + '%';
    if (indeterminate) track.removeAttribute('aria-valuenow');
    else track.setAttribute('aria-valuenow', String(value));
    setText('aboutProgressText', label || (indeterminate ? '' : value + '%'));
  }

  function renderResult() {
    var r = state.result || {};
    var current = r.current || (state.info && state.info.version) || '';
    setText('aboutModeLabel', modeLabel());
    setText('aboutCurrentVersion', current ? 'v' + current : '—');
    setText('aboutLatestVersion', r.latest ? 'v' + r.latest : '—');
    setText('aboutCheckedAt', formatTime(r.checked_at));

    var kind = r.kind || (state.info && state.info.mode) || '';
    var canApply = Boolean(r.available && r.can_apply && state.loopback);
    applyBtn.hidden = !canApply || state.shutDown;
    applyBtn.disabled = state.applying;
    checkBtn.hidden = kind === 'source';
    $('aboutCheckedAt').parentNode.hidden = kind === 'source' && !r.checked_at;

    $('aboutVerArrow').hidden = !(r.available && r.latest);
    $('aboutLatestPill').hidden = !r.latest || (!r.available && r.latest === current);
    $('aboutLatestPill').classList.toggle('is-new', Boolean(r.available));

    var published = $('aboutPublished');
    published.hidden = !r.published_at || formatTime(r.published_at) === '—';
    published.textContent = '发布于 ' + formatTime(r.published_at);
    var sizeChip = $('aboutAssetSize');
    var assetSize = r.asset && r.asset.size;
    sizeChip.hidden = !(r.available && assetSize);
    sizeChip.textContent = '安装包 ' + formatSize(assetSize || 0);
    $('aboutShaBadge').hidden = !(r.available && r.sha256_verified_required);

    renderLinks(r, kind);
    renderChangelog(r, current);

    var pipBox = $('aboutPip');
    pipBox.hidden = !(r.available && r.pip_command);
    $('aboutPipCommand').textContent = r.pip_command || '';

    var foot = $('aboutUpdateFootnote');
    var footText = '';
    if (kind === 'source') footText = '源码模式不检查更新，请在仓库目录执行 git pull。';
    else if (r.available && !r.can_apply && kind !== 'pip') footText = '当前平台暂不支持一键更新，请从 Releases 页面下载新版本。';
    else if (r.available && r.can_apply && !state.loopback) footText = '一键更新只能在运行服务的电脑上操作。';
    foot.hidden = !footText;
    foot.textContent = footText;

    if (state.applying) return;
    if (kind === 'source') {
      setBadge('源码模式', false);
      setUpdateStatus('idle', '源码模式运行，不检查更新。');
    } else if (r.error) {
      setBadge(r.available ? '发现新版本' : '检查失败', r.available);
      setUpdateStatus('warning', r.available ? ('发现新版本 v' + r.latest + '。' + r.error) : ('检查更新失败：' + r.error));
    } else if (r.available) {
      setBadge('发现新版本', true);
      var tail = canApply ? '，可以一键更新。'
        : r.pip_command ? '，复制下方命令到终端升级。'
          : (r.can_apply ? '，请在服务器电脑上更新。' : '，请前往发布页下载。');
      setUpdateStatus('available', '发现新版本 v' + r.latest + tail);
    } else if (r.checked_at) {
      setBadge('已是最新', false);
      setUpdateStatus('success', '已是最新版本' + (current ? ' v' + current : '') + '。');
    } else {
      setBadge('未检查', false);
      setUpdateStatus('idle', state.loopback ? '尚未检查更新。' : '尚未检查更新（请在服务器本机检查）。');
    }
  }

  function renderLinks(r, kind) {
    var page = safeHttpUrl(r.html_url);
    var download = safeHttpUrl(r.download_url || (r.asset && r.asset.download_url));
    $('aboutLinks').hidden = !page && !download;
    $('aboutReleaseRow').hidden = !page;
    $('aboutReleaseUrl').textContent = page;
    if (page) $('aboutReleaseLink').href = page;
    $('aboutReleaseRow').querySelector('.about-link-label').textContent = kind === 'pip' ? 'PyPI 页面' : '发布页面';
    $('aboutDownloadRow').hidden = !download;
    $('aboutDownloadUrl').textContent = download;
    if (download) $('aboutDownloadLink').href = download;
  }

  /* 更新日志：只用 createElement + textContent 渲染少量 Markdown（标题、列表、代码、加粗、https 链接），
     不产生任何 HTML 字符串，发布说明里的 <script> 等内容只会作为纯文本显示。 */
  var CHANGELOG_COLLAPSE_LINES = 8;
  var changelogExpanded = false;

  function appendInline(parent, text) {
    var pattern = /(`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\([^)\s]+\))/g;
    var last = 0;
    var match;
    while ((match = pattern.exec(text))) {
      if (match.index > last) parent.appendChild(document.createTextNode(text.slice(last, match.index)));
      var token = match[0];
      var node;
      if (token.charAt(0) === '`') {
        node = document.createElement('code');
        node.textContent = token.slice(1, -1);
      } else if (token.charAt(0) === '*') {
        node = document.createElement('strong');
        node.textContent = token.slice(2, -2);
      } else {
        var label = token.slice(1, token.indexOf(']('));
        var href = token.slice(token.indexOf('](') + 2, -1);
        if (/^https:\/\//i.test(href) && safeHttpUrl(href)) {
          node = document.createElement('a');
          node.href = safeHttpUrl(href);
          node.target = '_blank';
          node.rel = 'noopener noreferrer';
          node.textContent = label;
        } else {
          node = document.createTextNode(label);
        }
      }
      parent.appendChild(node);
      last = match.index + token.length;
    }
    if (last < text.length) parent.appendChild(document.createTextNode(text.slice(last)));
  }

  function renderMarkdownInto(host, source) {
    host.textContent = '';
    var lines = String(source).replace(/\r\n?/g, '\n').split('\n');
    var list = null;
    var para = null;
    var fence = null;
    var count = 0;
    function closeBlocks() { list = null; para = null; }
    lines.forEach(function (raw) {
      if (fence) {
        if (/^\s*```/.test(raw)) { fence = null; return; }
        fence.textContent += (fence.textContent ? '\n' : '') + raw;
        count += 1;
        return;
      }
      if (/^\s*```/.test(raw)) {
        closeBlocks();
        fence = document.createElement('pre');
        fence.className = 'about-cl-pre';
        host.appendChild(fence);
        return;
      }
      var line = raw.replace(/\s+$/, '');
      if (!line.trim()) { closeBlocks(); return; }
      var heading = /^\s{0,3}(#{1,6})\s+(.*)$/.exec(line);
      if (heading) {
        closeBlocks();
        var h = document.createElement('h5');
        h.className = heading[1].length <= 2 ? 'about-cl-h2' : 'about-cl-h3';
        appendInline(h, heading[2].replace(/\s+#+$/, ''));
        host.appendChild(h);
        count += 1;
        return;
      }
      var item = /^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$/.exec(line);
      if (item) {
        para = null;
        if (!list) {
          list = document.createElement('ul');
          list.className = 'about-cl-list';
          host.appendChild(list);
        }
        var li = document.createElement('li');
        if (item[1].replace(/\t/g, '  ').length >= 2) li.className = 'is-nested';
        appendInline(li, item[2]);
        list.appendChild(li);
        count += 1;
        return;
      }
      if (/^\s*([-*_])\s*(\1\s*){2,}$/.test(line)) { closeBlocks(); return; }
      list = null;
      if (!para) {
        para = document.createElement('p');
        para.className = 'about-cl-p';
        host.appendChild(para);
      } else {
        para.appendChild(document.createElement('br'));
      }
      appendInline(para, line.replace(/^\s*>\s?/, ''));
      count += 1;
    });
    return count;
  }

  function renderChangelog(r, current) {
    var box = $('aboutChangelog');
    var notes = typeof r.notes === 'string' ? r.notes.trim() : '';
    box.hidden = !notes;
    if (!notes) return;
    var title;
    if (r.available) title = 'v' + r.latest + ' 更新内容';
    else if (r.latest && r.latest === current) title = '当前版本 v' + current + ' 更新日志';
    else title = r.latest ? '最新发布 v' + r.latest + ' 更新日志' : '更新日志';
    setText('aboutChangelogTitle', title);
    setText('aboutChangelogDate', formatTime(r.published_at) === '—' ? '' : formatTime(r.published_at));
    var body = $('aboutNotes');
    var lines = renderMarkdownInto(body, notes);
    var toggle = $('aboutChangelogToggle');
    var long = lines > CHANGELOG_COLLAPSE_LINES;
    toggle.hidden = !long;
    // 已是最新时默认收起；有新版本时展示前 8 行
    var collapsed = long && !changelogExpanded;
    box.classList.toggle('is-collapsed', collapsed);
    box.classList.toggle('is-quiet', !r.available);
    toggle.textContent = collapsed ? '展开全部' : '收起';
    toggle.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  }

  $('aboutChangelogToggle').addEventListener('click', function () {
    var target = this;
    update(target, function () {
      changelogExpanded = !changelogExpanded;
      renderChangelog(state.result || {}, (state.result && state.result.current) || '');
    });
  });

  root.querySelectorAll('[data-copy-from]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var text = ($(btn.getAttribute('data-copy-from')) || {}).textContent || '';
      if (!text) return;
      var copy = window.jmvCopyText || function () { return Promise.resolve(false); };
      copy(text).then(function (ok) {
        toast(ok ? '链接已复制' : '复制失败，请手动复制：' + text, ok ? 'success' : 'error');
        if (!ok) return;
        btn.classList.add('is-copied');
        btn.innerHTML = ico('check');
        setTimeout(function () { btn.classList.remove('is-copied'); btn.innerHTML = ico('copy'); }, 1500);
      });
    });
  });

  function syncSidebarHint() {
    var r = state.result;
    if (!r || !window.applyUpdateHint) return;
    window.applyUpdateHint({ version: r.current, update: { available: Boolean(r.available), latest: r.latest } });
  }

  function loadResult(force, target) {
    if (state.checking) {
      if (force) {
        state.pendingRecheck = true;
        state.pendingTarget = target || state.pendingTarget;
      }
      return Promise.resolve();
    }
    state.checking = true;
    checkBtn.disabled = true;
    checkBtn.innerHTML = ico('sync') + '正在检查…';
    if (force) {
      setBadge('检查中', true);
      setUpdateStatus('syncing', '正在连接更新源检查更新…');
    }
    return api('GET', '/api/update/check' + (force ? '?force=1' : '')).then(function (res) {
      if (!res.ok) throw new Error(errorText(res, '检查更新失败（' + res.status + '）'));
      update(target, function () {
        state.result = res.data;
        renderResult();
      });
      syncSidebarHint();
      if (force && !res.data.error) {
        if (res.data.available) {
          toast('发现新版本 v' + res.data.latest, 'default');
        } else if (res.data.checked_at) {
          toast('已是最新版本', 'success');
        } else {
          toast(state.loopback ? '尚未检查更新' : '尚未检查更新（请在服务器本机检查）', 'default');
        }
      }
    }).catch(function (err) {
      setBadge('检查失败', false);
      setUpdateStatus('warning', (err && err.message) || '检查更新失败');
    }).then(function () {
      state.checking = false;
      if (state.pendingRecheck && !state.shutDown) {
        var nextTarget = state.pendingTarget;
        state.pendingRecheck = false;
        state.pendingTarget = null;
        return loadResult(true, nextTarget);
      }
      checkBtn.disabled = state.shutDown;
      checkBtn.innerHTML = checkMarkup;
    });
  }

  function stopTimer(name) {
    if (timers[name]) { clearTimeout(timers[name]); clearInterval(timers[name]); timers[name] = 0; }
  }

  function renderApplyStatus(s) {
    var stateName = s && s.state;
    if (stateName === 'downloading') {
      var pct = typeof s.progress === 'number' ? s.progress : (s.total ? s.downloaded / s.total * 100 : 0);
      setUpdateStatus('syncing', '正在下载新版本' + (s.version ? ' v' + s.version : '') + '…');
      setProgress(pct, s.total ? formatSize(s.downloaded) + ' / ' + formatSize(s.total) : null);
    } else if (stateName === 'verifying') {
      setUpdateStatus('syncing', '正在校验安装包（SHA-256）…');
      setProgress(-1, '校验中');
    } else if (stateName === 'ready') {
      setUpdateStatus('syncing', '校验通过，准备安装…');
      setProgress(100, '100%');
    }
  }

  function noteRelaunchPolicy(s) {
    if (!s) return;
    if (s.relaunch_manual) {
      state.relaunchManual = true;
      if (typeof s.message === 'string' && s.message) state.relaunchMessage = s.message;
    }
  }

  function showManualRelaunch(s) {
    noteRelaunchPolicy(s);
    stopTimer('status');
    stopTimer('restart');
    state.applying = false;
    setProgress(100, '已启动安装');
    setBadge('请手动重启', true);
    var msg = (s && typeof s.message === 'string' && s.message) || state.relaunchMessage ||
      '安装包已启动，当前命令行服务即将退出完成升级。安装结束后，请使用原来的命令行参数重新启动服务。';
    setUpdateStatus('success', msg);
    applyBtn.innerHTML = applyMarkup;
    applyBtn.hidden = true;
    checkBtn.disabled = true;
  }

  function pollApplyStatus() {
    stopTimer('status');
    api('GET', '/api/update/status').then(function (res) {
      if (!res.ok) throw new Error(errorText(res, '无法读取更新进度'));
      var s = res.data || {};
      noteRelaunchPolicy(s);
      if (s.state === 'applying') {
        if (state.relaunchManual) showManualRelaunch(s);
        else waitForRestart();
        return;
      }
      if (s.state === 'error') { failApply(s.error || '更新失败'); return; }
      if (s.state === 'idle') { finishApply(); return; }
      renderApplyStatus(s);
      timers.status = setTimeout(pollApplyStatus, 700);
    }).catch(function () {
      // 服务已开始退出/重启时请求会失败
      if (state.relaunchManual) showManualRelaunch(null);
      else waitForRestart();
    });
  }

  function failApply(message) {
    stopTimer('status');
    stopTimer('restart');
    state.applying = false;
    setProgress(null);
    setBadge('更新失败', false);
    setUpdateStatus('warning', '更新失败：' + message);
    applyBtn.innerHTML = applyMarkup;
    applyBtn.disabled = false;
    checkBtn.disabled = false;
  }

  function finishApply() {
    stopTimer('status');
    state.applying = false;
    setProgress(null);
    applyBtn.innerHTML = applyMarkup;
    checkBtn.disabled = false;
    renderResult();
  }

  function logHint() {
    var d = state.desktop;
    var dir = d && d.log_dir ? d.log_dir : '';
    return dir ? '可在「服务管理 → 打开日志目录」查看日志（' + dir + '），更新安装日志位于数据目录 updates 文件夹。'
      : '可在服务器电脑的数据目录（~/.jm_view_server）下 logs 与 updates 文件夹中查看日志。';
  }

  function waitForRestart() {
    if (timers.restart) return;
    stopTimer('status');
    var previous = (state.result && state.result.current) || (state.info && state.info.version) || '';
    var deadline = Date.now() + RESTART_TIMEOUT_MS;
    setUpdateStatus('syncing', '正在安装新版本，服务会自动重启，页面短暂断开属于正常现象…');
    setProgress(-1, '安装中');
    function probe() {
      fetch('/api/info', { cache: 'no-store', credentials: 'same-origin' }).then(function (resp) {
        return resp.ok ? resp.json() : null;
      }).catch(function () { return null; }).then(function (data) {
        if (data && data.version && data.version !== previous) {
          timers.restart = 0;
          setUpdateStatus('success', '已更新到 v' + data.version + '，正在刷新页面…');
          setProgress(100, '完成');
          setTimeout(function () { window.location.reload(); }, 600);
          return;
        }
        if (Date.now() > deadline) {
          timers.restart = 0;
          state.applying = false;
          setProgress(null);
          setBadge('等待超时', false);
          setUpdateStatus('warning', '90 秒内没有检测到新版本启动。请稍后手动刷新，或在服务器电脑上重新打开程序。' + logHint());
          applyBtn.innerHTML = applyMarkup;
          applyBtn.disabled = false;
          checkBtn.disabled = false;
          return;
        }
        timers.restart = setTimeout(probe, 1500);
      });
    }
    timers.restart = setTimeout(probe, 1500);
  }

  function startApply() {
    var r = state.result || {};
    if (!r.available || !r.can_apply || state.applying) return;
    var kind = r.kind || (state.info && state.info.mode) || '';
    var manualCliSetup = kind === 'setup' && state.desktop && !state.desktop.desktop;
    var desc = manualCliSetup
      ? '将下载并校验新版本安装包，完成后当前命令行服务会退出以完成安装；安装结束后请使用原来的命令行参数重新启动服务。'
      : '将下载并校验新版本安装包，完成后服务会自动重启，所有设备的页面会短暂断开。';
    var confirmApi = window.JmvModal && window.JmvModal.confirm;
    var ask = confirmApi ? window.JmvModal.confirm({
      title: '更新到 v' + r.latest + '？',
      description: desc,
      confirmText: '开始更新',
      icon: 'download',
      opener: applyBtn
    }) : Promise.resolve(window.confirm('更新到 v' + r.latest + '？'));
    ask.then(function (ok) {
      if (!ok) return;
      state.applying = true;
      state.relaunchManual = false;
      state.relaunchMessage = '';
      applyBtn.disabled = true;
      checkBtn.disabled = true;
      applyBtn.innerHTML = ico('download') + '正在更新…';
      setBadge('更新中', true);
      setUpdateStatus('syncing', '正在准备下载…');
      setProgress(0);
      api('POST', '/api/update/apply', {}).then(function (res) {
        if (!res.ok) { failApply(errorText(res, '无法开始更新（' + res.status + '）')); return; }
        noteRelaunchPolicy(res.data);
        if (res.data && res.data.state === 'applying') {
          if (state.relaunchManual) showManualRelaunch(res.data);
          else waitForRestart();
          return;
        }
        renderApplyStatus(res.data);
        timers.status = setTimeout(pollApplyStatus, 500);
      }).catch(function () { failApply('网络错误，无法开始更新'); });
    });
  }

  function resumeApplyIfRunning() {
    api('GET', '/api/update/status').then(function (res) {
      if (!res.ok) return;
      var s = res.data || {};
      noteRelaunchPolicy(s);
      if (['downloading', 'verifying', 'ready', 'applying'].indexOf(s.state) === -1) return;
      state.applying = true;
      applyBtn.disabled = true;
      checkBtn.disabled = true;
      setBadge('更新中', true);
      if (s.state === 'applying') {
        if (state.relaunchManual) showManualRelaunch(s);
        else waitForRestart();
      } else { renderApplyStatus(s); timers.status = setTimeout(pollApplyStatus, 700); }
    }).catch(function () {});
  }

  /* ---------------- 更新设置：自动检查 + 更新源 ---------------- */

  var feedInput = $('aboutFeedInput');
  var feedHint = $('aboutFeedHint');

  function setFeedHint(text, isError) {
    feedHint.hidden = !text;
    feedHint.textContent = text || '';
    feedHint.classList.toggle('is-error', Boolean(isError));
  }

  function renderSettings(s) {
    if (!s) return;
    state.settings = s;
    var editable = Boolean(s.editable);
    var badge = $('aboutSourceBadge');
    badge.textContent = editable ? '本机管理' : '只读';
    badge.classList.toggle('is-active', editable);
    autoCheckBtn.disabled = !editable;
    autoCheckBtn.setAttribute('aria-checked', s.auto_check ? 'true' : 'false');
    var active = s.active_feed_url || '';
    setText('aboutActiveFeed', active || '源码模式不检查更新');
    var kindLabel = s.env_override ? '环境变量' : (s.custom_feed_url ? '自定义' : '官方');
    var kindBadge = $('aboutFeedKind');
    kindBadge.textContent = kindLabel;
    kindBadge.classList.toggle('is-active', kindLabel !== '官方');
    $('aboutFeedEnvNote').hidden = !s.env_override;
    var editor = $('aboutFeedEditor');
    editor.hidden = !editable || !s.default_feed_url;
    if (document.activeElement !== feedInput) feedInput.value = s.custom_feed_url || '';
    var mode = (state.result && state.result.kind) || (state.info && state.info.mode) || '';
    feedInput.placeholder = mode === 'pip' ? '留空使用官方 PyPI' : '留空使用官方 GitHub Releases';
    if (s.custom_feed_url) editor.open = true;
    $('aboutFeedReset').disabled = !s.custom_feed_url;
  }

  function loadSettings(target) {
    return api('GET', '/api/update/settings').then(function (res) {
      if (!res.ok || typeof res.data.auto_check !== 'boolean') return;
      update(target, function () { renderSettings(res.data); });
    }).catch(function () {});
  }

  function saveSettings(changes, okMessage, control) {
    return api('PUT', '/api/update/settings', changes).then(function (res) {
      if (!res.ok || res.data.ok === false) throw new Error(errorText(res, '保存失败（' + res.status + '）'));
      update(control, function () { renderSettings(Object.assign({ editable: true }, res.data)); });
      toast(okMessage, 'success');
      return res.data;
    });
  }

  autoCheckBtn.addEventListener('click', function () {
    var next = autoCheckBtn.getAttribute('aria-checked') !== 'true';
    autoCheckBtn.setAttribute('aria-checked', next ? 'true' : 'false');
    autoCheckBtn.disabled = true;
    saveSettings({ auto_check: next }, next ? '已开启自动检查更新' : '已关闭自动检查更新', autoCheckBtn).catch(function (err) {
      autoCheckBtn.setAttribute('aria-checked', next ? 'false' : 'true');
      toast((err && err.message) || '保存失败', 'error');
    }).then(function () { autoCheckBtn.disabled = !(state.settings && state.settings.editable); });
  });

  function submitFeed(value, control, okMessage) {
    value = String(value || '').trim();
    if (value && !/^https:\/\/[^\s/]+/i.test(value)) {
      setFeedHint('更新地址必须以 https:// 开头', true);
      feedInput.focus({ preventScroll: true });
      return;
    }
    control.disabled = true;
    setFeedHint('');
    saveSettings({ custom_feed_url: value }, okMessage, control).then(function () {
      setFeedHint(value ? '已保存，下次检查更新时使用这个地址。' : '已恢复官方更新源。');
      loadResult(true, control);
    }).catch(function (err) {
      setFeedHint((err && err.message) || '保存失败', true);
    }).then(function () {
      control.disabled = false;
      $('aboutFeedReset').disabled = !(state.settings && state.settings.custom_feed_url);
    });
  }

  $('aboutFeedSave').addEventListener('click', function () {
    submitFeed(feedInput.value, this, feedInput.value.trim() ? '更新源已保存' : '已恢复官方更新源');
  });
  $('aboutFeedReset').addEventListener('click', function () {
    feedInput.value = '';
    submitFeed('', this, '已恢复官方更新源');
  });
  feedInput.addEventListener('keydown', function (event) {
    if (event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      $('aboutFeedSave').click();
    }
  });

  checkBtn.addEventListener('click', function () { loadResult(true, checkBtn); });
  applyBtn.addEventListener('click', startApply);
  $('aboutPipCopy').addEventListener('click', function () {
    var text = $('aboutPipCommand').textContent;
    var copy = window.jmvCopyText || function () { return Promise.resolve(false); };
    copy(text).then(function (ok) { toast(ok ? '升级命令已复制' : '复制失败，请手动复制：' + text, ok ? 'success' : 'error'); });
  });

  /* ---------------- 服务管理（仅本机） ---------------- */

  function setDesktopFootnote(text, isError) {
    var foot = $('aboutDesktopFootnote');
    foot.hidden = !text;
    foot.textContent = text || '';
    foot.classList.toggle('is-error', Boolean(isError));
  }

  function renderDesktop() {
    var d = state.desktop;
    if (!d) { desktopPanel.hidden = true; return; }
    var isDesktop = Boolean(d.desktop);
    desktopPanel.hidden = false;
    desktopPanel.setAttribute('data-desktop', isDesktop ? 'true' : 'false');
    desktopPanel.querySelectorAll('.about-desktop-only').forEach(function (el) { el.hidden = !isDesktop || state.shutDown; });
    setText('aboutDesktopDesc', isDesktop ? '桌面模式运行，以下设置保存在这台电脑上。' : '命令行模式运行，共享目录和端口由启动参数决定。');
    setText('aboutRoot', d.root || '—');
    var root = $('aboutRoot');
    root.title = d.root || '';
    var portText = d.port ? String(d.port) : '—';
    if (d.preferred_port && d.port && d.preferred_port !== d.port) portText += '（首选 ' + d.preferred_port + ' 被占用）';
    setText('aboutPort', portText);
    setText('aboutUptime', formatUptime(d.started_at));
    $('aboutOpenBrowser').setAttribute('aria-checked', d.open_browser ? 'true' : 'false');
    var autostart = $('aboutAutostart');
    autostart.hidden = !(isDesktop && d.autostart_supported);
    autostart.setAttribute('aria-checked', d.autostart ? 'true' : 'false');
    stopTimer('uptime');
    if (d.started_at) {
      timers.uptime = setInterval(function () { setText('aboutUptime', formatUptime(d.started_at)); }, 30000);
    }
  }

  function loadDesktop(target) {
    return api('GET', '/api/desktop/status').then(function (res) {
      if (res.ok) {
        state.loopback = true;
        update(target, function () {
          state.desktop = res.data;
          if (state.info && typeof res.data.desktop === 'boolean') state.info.desktop = res.data.desktop;
          remoteNote.hidden = true;
          renderDesktop();
          renderResult();
        });
        return;
      }
      if (res.status === 403) state.loopback = false;
      update(target, function () {
        state.desktop = null;
        desktopPanel.hidden = true;
        remoteNote.hidden = res.status !== 403;
        renderResult();
      });
    }).catch(function () { desktopPanel.hidden = true; });
  }

  function handleConfigResult(res, okMessage, control) {
    if (!res.ok || (res.data && res.data.ok === false)) throw new Error(errorText(res, '保存失败（' + res.status + '）'));
    var data = res.data || {};
    var next = safeHttpUrl(data.restart_url);
    if (next) {
      toast(okMessage + '，正在跳转到新地址…', 'success');
      setDesktopFootnote('服务已在新地址重启：' + next);
      setTimeout(function () { window.location.href = next; }, 1500);
      return data;
    }
    toast(okMessage, 'success');
    setTimeout(function () { loadDesktop(control); }, data.restart ? 1200 : 0);
    return data;
  }

  function putConfig(changes) {
    return api('PUT', '/api/desktop/config', changes);
  }

  function promptFolderPath(btn) {
    var d = state.desktop || {};
    if (window.JmvModal && window.JmvModal.prompt) {
      window.JmvModal.prompt({
        title: '更改共享目录',
        description: '输入要共享的漫画文件夹绝对路径，保存后服务会自动切换到新目录。',
        inputLabel: '文件夹路径',
        defaultValue: String(d.root || ''),
        placeholder: '/path/to/comics',
        confirmText: '保存并切换',
        icon: 'folderOpen',
        opener: btn,
        validate: function (value) { return value ? '' : '请输入文件夹路径'; },
        onConfirm: function (value) {
          return putConfig({ root: value }).then(function (res) {
            setDesktopFootnote('');
            return handleConfigResult(res, '共享目录已更改', btn);
          });
        }
      });
      return;
    }
    var typed = window.prompt('请输入要共享的漫画文件夹路径：', String(d.root || ''));
    if (!typed || !typed.trim()) return;
    btn.disabled = true;
    putConfig({ root: typed.trim() }).then(function (res) {
      setDesktopFootnote('');
      return handleConfigResult(res, '共享目录已更改', btn);
    }).catch(function (err) {
      setDesktopFootnote((err && err.message) || '更改目录失败', true);
    }).then(function () { btn.disabled = false; });
  }

  $('aboutPickFolder').addEventListener('click', function () {
    var btn = this;
    if (state.desktop && state.desktop.pick_folder_supported === false) {
      promptFolderPath(btn);
      return;
    }
    btn.disabled = true;
    setDesktopFootnote('请在服务器电脑上弹出的窗口中选择文件夹…');
    api('POST', '/api/desktop/pick-folder', {}).then(function (res) {
      if (res.status === 409) {
        if (state.desktop) state.desktop.pick_folder_supported = false;
        setDesktopFootnote('');
        promptFolderPath(btn);
        return null;
      }
      if (!res.ok) throw new Error(errorText(res, '无法打开文件夹选择框'));
      var path = res.data && res.data.path;
      if (!path) { setDesktopFootnote(''); return null; }
      return putConfig({ root: path }).then(function (r) {
        setDesktopFootnote('');
        return handleConfigResult(r, '共享目录已更改', btn);
      });
    }).catch(function (err) {
      setDesktopFootnote((err && err.message) || '更改目录失败', true);
    }).then(function () { btn.disabled = false; });
  });

  $('aboutEditPort').addEventListener('click', function () {
    var btn = this;
    var d = state.desktop || {};
    if (!window.JmvModal || !window.JmvModal.prompt) return;
    window.JmvModal.prompt({
      title: '更改访问端口',
      description: '保存后服务会在新端口重启，其他设备需要用新地址访问。',
      inputLabel: '端口（1024–65535）',
      defaultValue: String(d.preferred_port || d.port || 8080),
      confirmText: '保存并重启',
      icon: 'network',
      opener: btn,
      validate: function (value) {
        if (!/^\d{1,5}$/.test(value)) return '请输入数字端口';
        var n = Number(value);
        if (n < 1024 || n > 65535) return '端口需在 1024–65535 之间';
        return '';
      },
      onConfirm: function (value) {
        return putConfig({ port: Number(value) }).then(function (res) {
          return handleConfigResult(res, '端口已更改', btn);
        });
      }
    });
  });

  function bindConfigToggle(id, key, labels) {
    var btn = $(id);
    btn.addEventListener('click', function () {
      var next = btn.getAttribute('aria-checked') !== 'true';
      btn.setAttribute('aria-checked', next ? 'true' : 'false');
      btn.disabled = true;
      var body = {};
      body[key] = next;
      putConfig(body).then(function (res) {
        if (!res.ok || (res.data && res.data.ok === false)) throw new Error(errorText(res, '保存失败'));
        if (state.desktop) state.desktop[key] = next;
        toast(next ? labels[0] : labels[1], 'success');
      }).catch(function (err) {
        btn.setAttribute('aria-checked', next ? 'false' : 'true');
        toast((err && err.message) || '保存失败', 'error');
      }).then(function () { btn.disabled = false; });
    });
  }
  bindConfigToggle('aboutOpenBrowser', 'open_browser', ['启动时会打开浏览器', '启动时不再打开浏览器']);
  bindConfigToggle('aboutAutostart', 'autostart', ['已开启开机自动启动', '已关闭开机自动启动']);

  desktopPanel.querySelectorAll('[data-open-path]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var target = btn.getAttribute('data-open-path');
      api('POST', '/api/desktop/open-path', { target: target }).then(function (res) {
        if (!res.ok || (res.data && res.data.ok === false)) throw new Error(errorText(res, '打开失败'));
        toast('已在服务器电脑上打开' + (target === 'logs' ? '日志目录' : '数据目录'), 'success');
      }).catch(function (err) { toast((err && err.message) || '打开失败', 'error'); });
    });
  });

  $('aboutShutdown').addEventListener('click', function () {
    var btn = this;
    var ask = (window.JmvModal && window.JmvModal.confirm) ? window.JmvModal.confirm({
      title: '退出服务？',
      description: '退出后所有设备都无法继续访问，需要在这台电脑上重新打开程序。',
      confirmText: '退出服务',
      danger: true,
      icon: 'power',
      opener: btn
    }) : Promise.resolve(window.confirm('退出服务？'));
    ask.then(function (ok) {
      if (!ok) return;
      btn.disabled = true;
      api('POST', '/api/desktop/shutdown', {}).then(function (res) {
        if (!res.ok) throw new Error(errorText(res, '退出失败'));
        state.shutDown = true;
        Object.keys(timers).forEach(stopTimer);
        checkBtn.disabled = true;
        applyBtn.hidden = true;
        renderDesktop();
        setDesktopFootnote('服务已退出，可以关闭此页面。重新使用请在这台电脑上打开程序。');
        setUpdateStatus('idle', '服务已退出。');
        toast('服务已退出', 'success');
      }).catch(function (err) {
        btn.disabled = false;
        toast((err && err.message) || '退出失败', 'error');
      });
    });
  });

  /* ---------------- OPDS 订阅源 ---------------- */

  var opdsPanel = $('aboutOpdsPanel');
  var opdsToggle = $('aboutOpdsEnabled');
  var opdsDetails = $('aboutOpdsDetails');
  var opdsCopyBtn = $('aboutOpdsCopy');
  var opdsErrorEl = $('aboutOpdsError');

  function renderOpdsError(message) {
    if (!opdsPanel) return;
    opdsPanel.setAttribute('data-enabled', 'error');
    var badge = $('aboutOpdsBadge');
    if (badge) {
      badge.textContent = '加载失败';
      badge.classList.remove('is-active');
    }
    if (opdsToggle) {
      opdsToggle.setAttribute('aria-checked', 'false');
      opdsToggle.disabled = true;
    }
    if (opdsDetails) opdsDetails.hidden = true;
    if (opdsCopyBtn) opdsCopyBtn.disabled = true;
    setText('aboutOpdsToggleDesc', '读取 OPDS 配置失败');
    setText('aboutOpdsUrl', '—');
    if (opdsErrorEl) {
      opdsErrorEl.textContent = message || '无法读取 OPDS 配置，请刷新重试';
      opdsErrorEl.hidden = false;
    }
  }

  function renderOpds(cfg) {
    if (!opdsPanel || !cfg) return;
    state.opds = cfg;
    var enabled = Boolean(cfg.enabled);
    var editable = typeof cfg.editable === 'boolean' ? cfg.editable : state.loopback;
    opdsPanel.setAttribute('data-enabled', enabled ? 'true' : 'false');
    if (opdsErrorEl) {
      opdsErrorEl.textContent = '';
      opdsErrorEl.hidden = true;
    }

    var badge = $('aboutOpdsBadge');
    if (badge) {
      badge.textContent = enabled ? '已启用' : '已关闭';
      badge.classList.toggle('is-active', enabled);
    }
    if (opdsToggle) {
      opdsToggle.setAttribute('aria-checked', enabled ? 'true' : 'false');
      opdsToggle.disabled = !editable;
    }
    if (opdsDetails) opdsDetails.hidden = !enabled;
    if (opdsCopyBtn) opdsCopyBtn.disabled = !enabled;
    setText(
      'aboutOpdsToggleDesc',
      editable
        ? '默认开启；关闭后所有 /opds 入口将返回 404'
        : '仅可在运行服务的电脑上开关'
    );
    var urlText = cfg.opds_url || (window.location.origin + '/opds');
    setText('aboutOpdsUrl', urlText);
    var authBadge = $('aboutOpdsAuthBadge');
    if (authBadge) {
      var requiresPassword = Boolean(cfg.requires_password);
      authBadge.textContent = requiresPassword ? '需访问密码' : '局域网直连';
      authBadge.classList.toggle('is-active', requiresPassword);
    }
    var readonlyNote = $('aboutOpdsRemoteNote');
    if (readonlyNote) readonlyNote.hidden = editable;
  }

  function loadOpds(target) {
    if (!opdsPanel) return Promise.resolve();
    return api('GET', '/api/opds/config').then(function (res) {
      if (!res.ok || !res.data || typeof res.data.enabled !== 'boolean') {
        var msg = errorText(res, '无法读取 OPDS 配置，请刷新重试');
        update(target, function () { renderOpdsError(msg); });
        return;
      }
      update(target, function () { renderOpds(res.data); });
    }).catch(function () {
      update(target, function () { renderOpdsError('无法读取 OPDS 配置，请刷新重试'); });
    });
  }

  if (opdsToggle) {
    opdsToggle.addEventListener('click', function () {
      var next = opdsToggle.getAttribute('aria-checked') !== 'true';
      opdsToggle.setAttribute('aria-checked', next ? 'true' : 'false');
      opdsToggle.disabled = true;
      api('POST', '/api/opds/config', { enabled: next }).then(function (res) {
        if (!res.ok || typeof res.data.enabled !== 'boolean') {
          throw new Error(errorText(res, '保存 OPDS 设置失败（' + res.status + '）'));
        }
        update(opdsToggle, function () { renderOpds(res.data); });
        toast(next ? '已启用 OPDS 订阅源' : '已关闭 OPDS 订阅源', 'success');
      }).catch(function (err) {
        opdsToggle.setAttribute('aria-checked', next ? 'false' : 'true');
        toast((err && err.message) || '保存 OPDS 设置失败', 'error');
      }).then(function () {
        var editable = state.opds && typeof state.opds.editable === 'boolean' ? state.opds.editable : state.loopback;
        opdsToggle.disabled = !editable;
      });
    });
  }

  if (opdsCopyBtn) {
    opdsCopyBtn.addEventListener('click', function () {
      var text = ($('aboutOpdsUrl') || {}).textContent || '';
      if (!text || text === '—') return;
      var copy = window.jmvCopyText || function () { return Promise.resolve(false); };
      copy(text).then(function (ok) {
        toast(ok ? 'OPDS 地址已复制' : '复制失败，请手动复制：' + text, ok ? 'success' : 'error');
        if (!ok) return;
        opdsCopyBtn.classList.add('is-copied');
        opdsCopyBtn.innerHTML = ico('check') + '已复制';
        setTimeout(function () {
          opdsCopyBtn.classList.remove('is-copied');
          opdsCopyBtn.innerHTML = ico('copy') + '复制地址';
        }, 1500);
      });
    });
  }

  /* ---------------- 界面语言切换（#langSegment） ---------------- */

  var langSegment = $('langSegment');

  function syncLangSegment() {
    if (!langSegment || typeof langSegment.querySelectorAll !== 'function') return;
    var cur = window.JmvI18n ? window.JmvI18n.getLang() : 'zh';
    langSegment.querySelectorAll('button[data-value]').forEach(function (btn) {
      var active = btn.getAttribute('data-value') === cur;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-checked', active ? 'true' : 'false');
    });
  }

  if (langSegment) {
    syncLangSegment();
    if (typeof langSegment.addEventListener === 'function') {
      langSegment.addEventListener('click', function (e) {
        var btn = e.target && e.target.closest ? e.target.closest('button[data-value]') : null;
        if (!btn || !window.JmvI18n) return;
        var next = btn.getAttribute('data-value');
        if (next === window.JmvI18n.getLang()) return;
        update(btn, function () {
          window.JmvI18n.setLang(next);
          syncLangSegment();
        });
      });
    }
    if (typeof window.addEventListener === 'function') {
      window.addEventListener('jmv:lang-change', function (e) {
        syncLangSegment();
        if (window.JmvI18n && window.JmvI18n.getLang() === 'en') {
          window.JmvI18n.applyDom(root);
        }
        if (e && e.detail && state.result) {
          setText('aboutCheckedAt', formatTime(state.result.checked_at));
        }
      });
    }
  }

  /* ---------------- 初始化 ---------------- */

  // 供自动化测试验证更新日志渲染的安全性（只读工具函数，无副作用）
  window.JmvAboutChangelog = { render: renderMarkdownInto };

  function loadInfo() {
    return fetch('/api/info', { cache: 'no-store', credentials: 'same-origin' }).then(function (resp) {
      return resp.ok ? resp.json() : null;
    }).catch(function () { return null; }).then(function (data) {
      state.info = data || {};
      renderResult();
    });
  }

  if (window.JmvLanQr) window.JmvLanQr.mount($('aboutQrMount'));
  loadInfo().then(function () {
    return Promise.all([loadDesktop(null), loadResult(false, null), loadOpds(null)]);
  }).then(function () {
    loadSettings(null);
    resumeApplyIfRunning();
  });
})();
