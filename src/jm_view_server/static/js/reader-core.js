// 阅读器偏好定义已集中注册于 app.js 的 JMV_PREF_DEFS
var readerConfigElement = document.getElementById('readerConfig');
var readerConfig = JSON.parse(readerConfigElement.textContent);
var readerModeTool = document.getElementById('readerModeTool');
var readerModeTrigger = document.getElementById('tReaderMode');
var readerModePop = document.getElementById('readerModePop');
var modeDoubleButton = document.getElementById('modeDouble');
var readerDoubleOptions = document.getElementById('readerDoubleOptions');
var readerDirectionControl = document.getElementById('readerDirectionControl');
var readerModeIcons = { scroll: 'scrollPages', single: 'singlePage', double: 'doublePage', double_paged: 'doublePage' };
var readerModeCustomIcons = {
  double_paged: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="M12 4v16"/><path d="M7.5 10 5.5 12l2 2"/><path d="M16.5 10l2 2-2 2"/></svg>'
};
function getReaderModeIconSvg(mode) {
  return readerModeCustomIcons[mode] || icon(readerModeIcons[mode] || 'scrollPages');
}

function setToolButtonContent(el, iconName, label) {
  if (!el) return;
  var svg = iconName && iconName.charAt(0) === '<' ? iconName : icon(iconName);
  el.innerHTML = svg + (label ? '<span class="r-tool-label">' + label + '</span>' : '');
}

// 填充图标（app.js 的 icon() 可用）
document.getElementById('backBtn').innerHTML = icon('arrowLeft') + '<span class="r-back-label">返回</span>';
// 返回地址只由站内固定入口决定。外部传入的 image 只用于查找本册已有原图。
var readerEntry = new URLSearchParams(location.search);
if (!readerConfig.favorites && !readerConfig.cut) {
  var readerSource = readerEntry.get('from');
  var backTarget = {radio: '/radio', blindbox: '/', favorites: '/favorites'}[readerSource];
  if (typeof backTarget === 'string') {
    if (readerSource === 'blindbox') {
      try {
        var shelfPath = sessionStorage.getItem('jmv-blindbox-return');
        if (shelfPath) {
          var origin = JSON.parse(sessionStorage.getItem('jmv-blindbox-origin') || '{}');
          var folder = origin.source === shelfPath && origin.openFromDir || shelfPath;
          backTarget += '?' + new URLSearchParams({path: folder, blindbox: shelfPath});
        }
      } catch (error) {}
    }
    document.querySelectorAll('[data-reader-back]').forEach(function(link) {
      link.href = backTarget;
    });
  }
}
setToolButtonContent(document.getElementById('gotop'), 'arrowUp', '顶部');
setToolButtonContent(document.getElementById('gobottom'), 'arrowDown', '底部');
setToolButtonContent(document.getElementById('tJump'), 'list', '跳页');
document.getElementById('tProg').innerHTML = icon('slider');
document.getElementById('tEye').innerHTML = icon('eye');
document.getElementById('tFull').innerHTML = icon('fullscreen');
setToolButtonContent(document.getElementById('loadAll'), 'download', '全载');
setToolButtonContent(document.getElementById('tOpenFolder'), 'folder', '打开目录');
document.getElementById('tHead').innerHTML = icon('panelTop');
setToolButtonContent(document.getElementById('tMore'), 'more', '设置');
document.getElementById('tSizeReset').innerHTML = icon('reset');
document.getElementById('tAutoNext').innerHTML = icon('autoNext');
var tAutoTrimButton = document.getElementById('tAutoTrim');
if (tAutoTrimButton) tAutoTrimButton.innerHTML = icon('crop');
var tGridButton = document.getElementById('tGrid');
if (tGridButton) setToolButtonContent(tGridButton, 'grid', '目录');
readerModePop.querySelectorAll('[data-reader-mode]').forEach(function(button) {
  button.querySelector('.reader-mode-icon').innerHTML = getReaderModeIconSvg(button.dataset.readerMode);
});
// 搜原本与原路返回图标（兼容 data-tip 与旧 title 属性）
(function() {
  var links = document.querySelectorAll('.r-tools a, .more-pop a');
  links.forEach(function(a) {
    var tip = a.getAttribute('data-tip') || a.title || '';
    if (tip === '原路返回' && !a.id) setToolButtonContent(a, 'arrowLeft', '返回');
    if (tip === '搜原本') setToolButtonContent(a, 'search', '搜原本');
  });
})();

// 阅读器设置内的深浅色切换按钮（复用全站 jmv-theme 状态，由 .more-pop[data-tip]::after 显示文案）
var tThemeButton = document.getElementById('tTheme');
function syncReaderThemeButton() {
  if (!tThemeButton) return;
  var isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  var label = isDark ? '浅色模式' : '深色模式';
  var tip = isDark ? '切换浅色模式' : '切换深色模式';
  tThemeButton.setAttribute('data-tip', label);
  tThemeButton.setAttribute('aria-label', tip);
  tThemeButton.setAttribute('aria-pressed', isDark ? 'true' : 'false');
  tThemeButton.innerHTML = icon(isDark ? 'sun' : 'moon');
}
if (tThemeButton) {
  syncReaderThemeButton();
  tThemeButton.addEventListener('click', function(e) {
    this.blur();
    e.stopPropagation();
    if (typeof window.toggleTheme === 'function') {
      window.toggleTheme();
    } else {
      var cur = document.documentElement.getAttribute('data-theme');
      var next = cur === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', next);
      try { localStorage.setItem('jmv-theme', next); } catch (err) {}
    }
    syncReaderThemeButton();
  });
  if (typeof MutationObserver === 'function') {
    new MutationObserver(syncReaderThemeButton).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme']
    });
  }
}

// 全屏按钮
document.getElementById('tFull').onclick = function() {
  var doc = document.documentElement;
  var isFull = document.fullscreenElement || document.webkitFullscreenElement || document.msFullscreenElement;
  var action;
  if (isFull) {
    if (document.exitFullscreen) action = document.exitFullscreen();
    else if (document.webkitExitFullscreen) action = document.webkitExitFullscreen();
    else if (document.msExitFullscreen) action = document.msExitFullscreen();
  } else {
    if (doc.requestFullscreen) action = doc.requestFullscreen();
    else if (doc.webkitRequestFullscreen) action = doc.webkitRequestFullscreen();
    else if (doc.msRequestFullscreen) action = doc.msRequestFullscreen();
    else if (window.toast) toast('当前浏览器不支持全屏API');
  }
  if (action && typeof action.then === 'function') action.then(syncFullscreenButton, syncFullscreenButton);
  else setTimeout(syncFullscreenButton, 0);
  setTimeout(syncFullscreenButton, 300);
};
function syncFullscreenButton() {
  var isFull = !!(document.fullscreenElement || document.webkitFullscreenElement || document.msFullscreenElement);
  var button = document.getElementById('tFull');
  button.classList.toggle('active', isFull);
  button.setAttribute('aria-pressed', isFull ? 'true' : 'false');
}
document.addEventListener('fullscreenchange', syncFullscreenButton);
document.addEventListener('webkitfullscreenchange', syncFullscreenButton);
document.addEventListener('MSFullscreenChange', syncFullscreenButton);

document.getElementById('tOpenFolder').addEventListener('click', function(e) {
  this.blur();
  e.stopPropagation();
  openDir(encodeURIComponent(readerConfig.albumPath), false);
});

// 当前阅读页统一更新页码、跳页浮窗和进度条。
var pages = document.querySelectorAll('.scramble-page');
var TOTAL = pages.length;
var fill = document.getElementById('fill');
var curPage = document.getElementById('curPage');
var topProg = document.getElementById('topProg');
var readerMode = window.JmvPrefs ? JmvPrefs.get('readerMode') : (localStorage.getItem('jmv-reader-mode') || 'scroll');
var lastDoubleMode = readerMode === 'double_paged' ? 'double_paged' : 'double';
var singleFit = window.JmvPrefs ? JmvPrefs.get('singleFit') : (localStorage.getItem('jmv-single-fit') || 'contain');
var doubleWidthScale = window.JmvPrefs ? JmvPrefs.get('doubleWidthScale') : (function() {
  var saved = parseInt(localStorage.getItem('jmv-double-width-scale'), 10);
  return Math.max(50, Math.min(100, isNaN(saved) ? 98 : saved));
})();
var doublePagedScale = window.JmvPrefs ? JmvPrefs.get('doublePagedScale') : (function() {
  var saved = parseInt(localStorage.getItem('jmv-double-paged-scale'), 10);
  return Math.max(50, Math.min(100, isNaN(saved) ? 100 : saved));
})();
var readingDirection = window.JmvPrefs ? JmvPrefs.get('readingDirection') : (localStorage.getItem('jmv-reading-direction') || 'ltr');
if (readingDirection !== 'rtl') readingDirection = 'ltr';
var activePageIndex = 0;
var activeDoubleGroupIndex = 0;
var doubleGroups = [];
var doubleRebuildTimer = null;
var readerInitialized = false;
var doubleBlankSlots = [];
var doubleLayoutOriginalStyles = null;
var viewportRestoreFrame = null;

function captureReaderViewport() {
  if (readerMode === 'single' || readerMode === 'double_paged') return null;
  var index = currentPageIdx();
  var anchor = pages[index];
  return {
    anchor: anchor || null,
    top: anchor ? anchor.getBoundingClientRect().top : 0,
    scrollY: window.scrollY
  };
}

function restoreReaderViewport(snapshot) {
  if (!snapshot || readerMode === 'single' || readerMode === 'double_paged') return;
  function adjust() {
    if (snapshot.anchor && snapshot.anchor.isConnected) {
      var delta = snapshot.anchor.getBoundingClientRect().top - snapshot.top;
      if (Math.abs(delta) > 0.5) window.scrollBy(0, delta);
    } else if (Math.abs(window.scrollY - snapshot.scrollY) > 0.5) {
      window.scrollTo(0, snapshot.scrollY);
    }
  }
  cancelAnimationFrame(viewportRestoreFrame);
  adjust();
  viewportRestoreFrame = requestAnimationFrame(function() {
    viewportRestoreFrame = null;
    adjust();
  });
}

function preserveReaderViewport(change) {
  var snapshot = captureReaderViewport();
  change();
  restoreReaderViewport(snapshot);
}

var isScrubbingTrack = false;

// 页码、收藏和进度记录都指向原图。翻页与进度条位置则遵循画板顺序，跳过空白。
var readerOrderCache;
function readerOrder() {
  if (!readerOrderCache || readerOrderCache.revision !== pageSequenceRevision || readerOrderCache.total !== TOTAL) {
    var originals = [], positions = [];
    pageSequence.forEach(function(item) {
      if (item.type !== 'page') return;
      positions[item.pageIndex] = originals.length;
      originals.push(item.pageIndex);
    });
    readerOrderCache = { originals: originals, positions: positions, revision: pageSequenceRevision, total: TOTAL };
  }
  return readerOrderCache;
}
function pageAtPosition(position) {
  var order = readerOrder().originals;
  return order[Math.max(0, position)] ?? TOTAL;
}
function adjacentPage(index, step) {
  return pageAtPosition(readerOrder().positions[index] + step);
}

function updateProgress(idx) {
  var p = TOTAL > 0 ? Math.max(0, Math.min(TOTAL - 1, idx)) : 0;
  var position = readerOrder().positions[p] || 0;
  if (fill && !isScrubbingTrack) fill.style.width = (TOTAL > 1 ? (position / (TOTAL - 1) * 100) : 100).toFixed(0) + '%';
  var displayLabel = TOTAL > 0 ? (p + 1) + ' / ' + TOTAL : '0 / 0';
  if (curPage) {
    var curPageText = curPage.querySelector('.r-page-pill-text');
    if (curPageText) curPageText.textContent = displayLabel;
    else curPage.textContent = displayLabel;
    curPage.setAttribute('aria-label', '第 ' + (p + 1) + ' / ' + TOTAL + ' 页，点击跳转页码');
  }
  if (topProg) topProg.textContent = TOTAL > 0 ? String(p + 1).padStart(2, '0') + ' / ' + TOTAL : '00 / 0';
  if (typeof syncJumpPopSelection === 'function') syncJumpPopSelection(p, false);
  updateInsertPageButtonState();
  if (TOTAL > 0 && window.JmvImageLoader && typeof JmvImageLoader.preloadAround === 'function') {
    JmvImageLoader.preloadAround(p);
  }
}

function onScroll() {
  if (!readerInitialized || isScrubbingTrack || readerPageNavigation) return;
  if (readerMode === 'double') {
    updateDoubleGroupFromScroll();
    return;
  }
  if (readerMode !== 'scroll') return;
  updateProgress(currentPageIdx());
}
window.addEventListener('scroll', onScroll, { passive: true });

// 点击及拖拽底部进度条跳页（缓存轨道尺寸 + 每帧 rAF 更新 + 44px 触控热区与防越界页码气泡）
var track = document.getElementById('track');
if (track) {
  var trackTip = document.createElement('span');
  trackTip.className = 'r-track-tip';
  trackTip.setAttribute('aria-hidden', 'true');
  track.appendChild(trackTip);

  var scrubbingPointerId = null;
  var scrubTargetIdx = 0;
  var scrubTrackRect = null;
  var scrubPendingX = null;
  var scrubRafId = 0;

  function ratioFromClientX(clientX) {
    var r = scrubTrackRect || track.getBoundingClientRect();
    if (!r.width) return 0;
    return Math.max(0, Math.min(1, (clientX - r.left) / r.width));
  }

  function applyScrubPreview(clientX) {
    var ratio = ratioFromClientX(clientX);
    scrubTargetIdx = pageAtPosition(Math.round(ratio * Math.max(0, TOTAL - 1)));
    var pct = (ratio * 100).toFixed(1) + '%';
    if (fill) fill.style.width = pct;
    trackTip.style.setProperty('--scrub-pct', pct);
    trackTip.textContent = '第 ' + (scrubTargetIdx + 1) + ' / ' + TOTAL + ' 页';
  }

  function flushScrubFrame() {
    scrubRafId = 0;
    if (scrubbingPointerId === null || scrubPendingX === null) return;
    applyScrubPreview(scrubPendingX);
  }

  track.addEventListener('pointerdown', function(e) {
    if (!readerInitialized || !e.isPrimary) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    scrubbingPointerId = e.pointerId;
    isScrubbingTrack = true;
    scrubTrackRect = track.getBoundingClientRect();
    scrubPendingX = e.clientX;
    track.classList.add('is-scrubbing');
    try { track.setPointerCapture(e.pointerId); } catch (err) {}
    applyScrubPreview(e.clientX);
    e.preventDefault();
  });

  track.addEventListener('pointermove', function(e) {
    if (scrubbingPointerId !== e.pointerId) return;
    scrubPendingX = e.clientX;
    if (!scrubRafId) scrubRafId = requestAnimationFrame(flushScrubFrame);
  });

  function finishScrub(pointerId, commit, finalClientX) {
    if (scrubbingPointerId === null) return;
    if (pointerId !== null && scrubbingPointerId !== pointerId) return;
    if (scrubRafId) { cancelAnimationFrame(scrubRafId); scrubRafId = 0; }
    if (commit && typeof finalClientX === 'number') {
      applyScrubPreview(finalClientX);
    }
    scrubbingPointerId = null;
    isScrubbingTrack = false;
    scrubTrackRect = null;
    scrubPendingX = null;
    track.classList.remove('is-scrubbing');
    if (commit) gotoPage(scrubTargetIdx);
    else updateProgress(currentPageIdx());
  }

  track.addEventListener('pointerup', function(e) { finishScrub(e.pointerId, true, e.clientX); });
  track.addEventListener('pointercancel', function(e) { finishScrub(e.pointerId, false); });
  track.addEventListener('lostpointercapture', function(e) { finishScrub(e.pointerId, false); });
  window.addEventListener('blur', function() { finishScrub(null, false); });
}

// 回到顶部 / 跳到底部统一接管（尊重减弱动态设置）
document.getElementById('gotop').addEventListener('click', function() {
  if (!readerInitialized) return;
  this.blur();
  if (isPagedMode()) gotoPage(pageAtPosition(0));
  else window.scrollTo({ top: 0, behavior: (window.jmvPrefersReducedMotion && window.jmvPrefersReducedMotion()) ? 'auto' : 'smooth' });
});
document.getElementById('gobottom').addEventListener('click', function() {
  if (!readerInitialized) return;
  this.blur();
  if (isPagedMode()) gotoPage(pageAtPosition(pages.length - 1));
  else window.scrollTo({ top: document.documentElement.scrollHeight, behavior: (window.jmvPrefersReducedMotion && window.jmvPrefersReducedMotion()) ? 'auto' : 'smooth' });
});

// 进度条开关：显隐状态记忆到 localStorage['jmv-prog-hidden']，进入时恢复（默认开启）。
var tProg = document.getElementById('tProg');
var rBottom = document.getElementById('rBottom');

// 恢复状态
var hidden = localStorage.getItem('jmv-prog-hidden') === '1';
document.body.classList.toggle('reader-progress-hidden', hidden);
if (hidden) {
  rBottom.classList.add('hidden');
  rBottom.inert = true;
  tProg.classList.toggle('active', !hidden);
  tProg.setAttribute('aria-pressed', 'false');
} else {
  tProg.classList.toggle('active', !hidden);
  tProg.setAttribute('aria-pressed', 'true');
}
document.documentElement.classList.remove('reader-progress-prehidden');

function applyProgressHidden(value, persist) {
  var isHidden = !!value;
  document.body.classList.toggle('reader-progress-hidden', isHidden);
  rBottom.classList.toggle('hidden', isHidden);
  rBottom.inert = isHidden;
  tProg.classList.toggle('active', !isHidden);
  tProg.setAttribute('aria-pressed', isHidden ? 'false' : 'true');
  if (persist && window.JmvPrefs) JmvPrefs.set('progressHidden', isHidden);
}

tProg.addEventListener('click', function() {
  this.blur();
  var willHide = !rBottom.classList.contains('hidden');
  preserveReaderViewport(function() {
    applyProgressHidden(willHide, true);
  });
});

// 统一跳页浮窗：底部 #curPage 胶囊与右侧工具栏 #tJump 共用同一个定制主题浮窗。
var tJump = document.getElementById('tJump');
var jumpPop = document.getElementById('jumpPop');
var jumpForm = document.getElementById('jumpForm');
var jumpInput = document.getElementById('jumpInput');
var jumpTotal = document.getElementById('jumpTotal');
var jumpList = document.getElementById('jumpList');
var jumpPopOpener = null;
var jumpPopAnchorMode = 'bottom';
var renderedJumpTotal = -1;
if (jumpPop) {
  jumpPop.inert = true;
  jumpPop.setAttribute('aria-hidden', 'true');
}

function currentPageIdx() {
  if (readerMode !== 'scroll') return activePageIndex;
  var middle = window.innerHeight / 2;
  var nearestPage = 0;
  var nearestDistance = Infinity;
  for (var i = 0; i < pages.length; i++) {
    var rect = pages[i].getBoundingClientRect();
    if (rect.top <= middle && middle < rect.bottom) return i;
    var distance = Math.max(rect.top - middle, middle - rect.bottom, 0);
    if (distance < nearestDistance) {
      nearestPage = i;
      nearestDistance = distance;
    }
  }
  return nearestPage;
}

function renderJumpList() {
  if (!jumpList || renderedJumpTotal === TOTAL) return;
  renderedJumpTotal = TOTAL;
  if (jumpInput) jumpInput.max = String(Math.max(1, TOTAL));
  if (jumpTotal) jumpTotal.textContent = '/ ' + TOTAL;
  var frag = document.createDocumentFragment();
  for (var i = 0; i < TOTAL; i++) {
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'reader-page-pop-item';
    btn.setAttribute('role', 'option');
    btn.setAttribute('aria-selected', 'false');
    btn.dataset.pageIndex = String(i);
    var label = document.createElement('span');
    label.className = 'reader-page-pop-item-label';
    label.textContent = '第 ' + (i + 1) + ' / ' + TOTAL + ' 页';
    var check = document.createElement('span');
    check.className = 'reader-page-pop-check';
    check.setAttribute('aria-hidden', 'true');
    check.textContent = '✓';
    btn.appendChild(label);
    btn.appendChild(check);
    frag.appendChild(btn);
  }
  jumpList.replaceChildren(frag);
}

function syncJumpPopSelection(activeIdx, scrollIntoView) {
  if (!jumpPop || !jumpList) return;
  if (renderedJumpTotal !== TOTAL && jumpPop.classList.contains('show')) renderJumpList();
  var items = jumpList.children;
  var activeEl = null;
  for (var i = 0; i < items.length; i++) {
    var selected = i === activeIdx;
    items[i].setAttribute('aria-selected', selected ? 'true' : 'false');
    if (selected) activeEl = items[i];
  }
  if (jumpInput && document.activeElement !== jumpInput) {
    jumpInput.value = TOTAL > 0 ? String(activeIdx + 1) : '';
  }
  if (scrollIntoView && activeEl) {
    var targetTop = activeEl.offsetTop - (jumpList.clientHeight - activeEl.offsetHeight) / 2;
    jumpList.scrollTop = Math.max(0, targetTop);
  }
}

function positionJumpPop() {
  if (!jumpPop || !jumpPop.classList.contains('show')) return;
  var margin = 12;
  var vw = window.innerWidth;
  var vh = window.innerHeight;
  var popRect = jumpPop.getBoundingClientRect();
  var popW = popRect.width || Math.min(248, vw - margin * 2);
  var popH = popRect.height || 320;
  var anchorEl = null;
  if (jumpPopAnchorMode === 'tools' && tJump && rTools && (rTools.classList.contains('is-open') || rTools.classList.contains('is-pinned'))) {
    anchorEl = tJump;
  } else if (curPage && rBottom && !rBottom.classList.contains('hidden')) {
    anchorEl = curPage;
  }

  var left = vw - popW - margin;
  var top = vh - popH - margin;
  var origin = 'bottom right';

  if (anchorEl === tJump && vw > 768) {
    var tr = rTools.getBoundingClientRect();
    var jr = tJump.getBoundingClientRect();
    left = tr.left - popW - 12;
    top = jr.top + jr.height / 2 - popH / 2;
    origin = 'center right';
  } else if (anchorEl === curPage) {
    var cr = curPage.getBoundingClientRect();
    left = cr.right - popW;
    top = cr.top - popH - 10;
    origin = 'bottom right';
  } else if (rBottom && !rBottom.classList.contains('hidden')) {
    var br = rBottom.getBoundingClientRect();
    left = vw - popW - margin;
    top = br.top - popH - 10;
    origin = 'bottom right';
  }

  left = Math.max(margin, Math.min(vw - popW - margin, left));
  top = Math.max(margin, Math.min(vh - popH - margin, top));
  jumpPop.style.left = Math.round(left) + 'px';
  jumpPop.style.top = Math.round(top) + 'px';
  jumpPop.style.right = 'auto';
  jumpPop.style.bottom = 'auto';
  jumpPop.style.transformOrigin = origin;
}

function openJump(opener) {
  if (!jumpPop) return;
  closeReaderModePop();
  if (morePop && morePop.classList.contains('show')) closeMore();
  var fromTools = opener === tJump || (!opener && rTools && (rTools.classList.contains('is-open') || rTools.classList.contains('is-pinned')) && (!rBottom || rBottom.classList.contains('hidden')));
  jumpPopAnchorMode = fromTools ? 'tools' : 'bottom';
  jumpPopOpener = opener || (fromTools ? tJump : (rBottom && !rBottom.classList.contains('hidden') ? curPage : tJump));

  renderJumpList();
  var cur = currentPageIdx();
  if (jumpInput) {
    jumpInput.max = String(Math.max(1, TOTAL));
    jumpInput.value = TOTAL > 0 ? String(cur + 1) : '';
  }
  if (jumpTotal) jumpTotal.textContent = '/ ' + TOTAL;

  jumpPop.inert = false;
  jumpPop.setAttribute('aria-hidden', 'false');
  jumpPop.classList.add('show');
  if (curPage) curPage.setAttribute('aria-expanded', 'true');
  if (tJump) tJump.setAttribute('aria-expanded', 'true');
  if (fromTools) openToolbar();

  syncJumpPopSelection(cur, true);
  positionJumpPop();

  requestAnimationFrame(function() {
    if (!jumpPop.classList.contains('show')) return;
    positionJumpPop();
    syncJumpPopSelection(cur, true);
    if (desktopToolbarQuery.matches && jumpInput) {
      jumpInput.focus({ preventScroll: true });
      jumpInput.select();
    } else if (jumpList) {
      var activeBtn = jumpList.querySelector('[aria-selected="true"]') || jumpList.firstElementChild;
      if (activeBtn) activeBtn.focus({ preventScroll: true });
    }
  });
}

function closeJump(restoreFocus) {
  if (!jumpPop || !jumpPop.classList.contains('show')) return;
  var hadFocus = jumpPop.contains(document.activeElement);
  var opener = jumpPopOpener;
  jumpPop.classList.remove('show');
  jumpPop.inert = true;
  jumpPop.setAttribute('aria-hidden', 'true');
  if (curPage) curPage.setAttribute('aria-expanded', 'false');
  if (tJump) tJump.setAttribute('aria-expanded', 'false');
  jumpPopOpener = null;
  if (hadFocus && restoreFocus !== false && opener && opener.isConnected && opener.focus) {
    opener.focus({ preventScroll: true });
  } else if (hadFocus && document.activeElement && document.activeElement.blur) {
    document.activeElement.blur();
  }
  scheduleToolbarClose();
}

function commitJumpToIndex(idx) {
  if (!readerInitialized || TOTAL <= 0) return;
  var clamped = Math.max(0, Math.min(TOTAL - 1, idx));
  closeJump(false);
  gotoPage(clamped);
}

if (curPage) {
  curPage.addEventListener('click', function(e) {
    e.stopPropagation();
    if (jumpPop && jumpPop.classList.contains('show') && jumpPopAnchorMode === 'bottom') closeJump(true);
    else openJump(curPage);
  });
}
if (tJump) {
  tJump.addEventListener('click', function(e) {
    e.stopPropagation();
    if (jumpPop && jumpPop.classList.contains('show') && jumpPopAnchorMode === 'tools') closeJump(true);
    else openJump(tJump);
  });
}
if (jumpForm) {
  jumpForm.addEventListener('submit', function(e) {
    e.preventDefault();
    if (!jumpInput || TOTAL <= 0) return;
    var parsed = parseInt(jumpInput.value, 10);
    if (isNaN(parsed)) {
      jumpInput.focus();
      return;
    }
    commitJumpToIndex(parsed - 1);
  });
}
if (jumpList) {
  jumpList.addEventListener('click', function(e) {
    var item = e.target.closest('[data-page-index]');
    if (!item) return;
    var idx = parseInt(item.dataset.pageIndex, 10);
    if (!isNaN(idx)) commitJumpToIndex(idx);
  });
}
if (jumpPop) {
  jumpPop.addEventListener('keydown', function(e) {
    if (!jumpPop.classList.contains('show')) return;
    if (e.key === 'Escape' || e.key === 'Esc') {
      e.preventDefault();
      e.stopPropagation();
      closeJump(true);
      return;
    }
    if (!jumpList || !jumpList.children.length) return;
    var items = jumpList.children;
    if (e.target === jumpInput && e.key === 'ArrowDown') {
      e.preventDefault();
      var activeBtn = jumpList.querySelector('[aria-selected="true"]') || items[0];
      if (activeBtn) activeBtn.focus({ preventScroll: true });
      return;
    }
    if (jumpList.contains(e.target)) {
      var idx = parseInt(e.target.dataset.pageIndex, 10);
      if (isNaN(idx)) return;
      var nextIdx = -1;
      if (e.key === 'ArrowDown') nextIdx = Math.min(items.length - 1, idx + 1);
      else if (e.key === 'ArrowUp') nextIdx = Math.max(0, idx - 1);
      else if (e.key === 'Home') nextIdx = 0;
      else if (e.key === 'End') nextIdx = items.length - 1;
      if (nextIdx >= 0) {
        e.preventDefault();
        items[nextIdx].focus({ preventScroll: true });
        items[nextIdx].scrollIntoView({ block: 'nearest' });
      }
    }
  });
}
window.addEventListener('resize', function() {
  if (jumpPop && jumpPop.classList.contains('show')) positionJumpPop();
});
// 点击浮窗外部收起
document.addEventListener('click', function(e) {
  if (!readerModeTool.contains(e.target)) closeReaderModePop();
  if (jumpPop && jumpPop.classList.contains('show') && !jumpPop.contains(e.target) && !(tJump && tJump.contains(e.target)) && !(curPage && curPage.contains(e.target))) {
    closeJump(false);
  }
  if (morePop.classList.contains('show') && !morePop.contains(e.target) && !tMore.contains(e.target)) closeMore();
  if (rTools && !desktopToolbarQuery.matches && rTools.classList.contains('is-open') && !rTools.contains(e.target) && !(jumpPop && jumpPop.contains(e.target))) {
    closeToolbar(false);
  }
});
var rTools = document.querySelector('.r-tools');
var toolsHandle = document.getElementById('toolsHandle');
var desktopToolbarQuery = window.matchMedia('(hover: hover) and (pointer: fine)');
var toolbarCloseTimer = null;
var toolbarPinned = false;

function toolbarPanelOpen() {
  return !readerModePop.hidden ||
    (jumpPop && jumpPop.classList.contains('show') && jumpPopAnchorMode === 'tools') ||
    (morePop && morePop.classList.contains('show'));
}

function syncToolbarExpandedBodyState() {
  var expanded = !!(rTools && (rTools.classList.contains('is-open') || rTools.classList.contains('is-pinned')));
  document.body.classList.toggle('reader-tools-expanded', expanded);
}

function openToolbar() {
  clearTimeout(toolbarCloseTimer);
  rTools.classList.add('is-open');
  toolsHandle.setAttribute('aria-expanded', 'true');
  toolsHandle.setAttribute('aria-label', toolbarPinned ? '取消固定阅读工具栏' : '固定阅读工具栏');
  syncToolbarExpandedBodyState();
}

function closeToolbar(force) {
  if (toolbarPinned && !force) return;
  closeReaderModePop();
  clearTimeout(toolbarCloseTimer);
  rTools.classList.remove('is-open');
  toolsHandle.setAttribute('aria-expanded', 'false');
  toolsHandle.setAttribute('aria-label', '展开阅读工具栏');
  syncToolbarExpandedBodyState();
  if (rTools.contains(document.activeElement) && document.activeElement.blur) document.activeElement.blur();
}

function scheduleToolbarClose() {
  clearTimeout(toolbarCloseTimer);
  if (!desktopToolbarQuery.matches || toolbarPinned || toolbarPanelOpen()) return;
  toolbarCloseTimer = setTimeout(function() {
    if (!toolbarPinned && !toolbarPanelOpen() && !rTools.matches(':hover') && !rTools.contains(document.activeElement)) {
      closeToolbar(false);
    }
  }, 420);
}

function setToolbarPinned(pinned, notify) {
  toolbarPinned = !!pinned;
  rTools.classList.toggle('is-pinned', toolbarPinned);
  toolsHandle.setAttribute('aria-pressed', toolbarPinned ? 'true' : 'false');
  if (toolbarPinned) {
    openToolbar();
    toolsHandle.setAttribute('aria-label', '取消固定阅读工具栏');
  } else {
    if (document.activeElement === toolsHandle) toolsHandle.blur();
    toolsHandle.setAttribute('aria-label', rTools.classList.contains('is-open') ? '固定阅读工具栏' : '展开阅读工具栏');
    scheduleToolbarClose();
  }
  if (notify && window.toast) {
    toast(toolbarPinned ? '工具栏已固定展开' : '工具栏已取消固定', 'success');
  }
}

rTools.addEventListener('mouseenter', function() {
  if (desktopToolbarQuery.matches) openToolbar();
});
rTools.addEventListener('mouseleave', function() {
  if (desktopToolbarQuery.matches) scheduleToolbarClose();
});
rTools.addEventListener('focusin', function(e) {
  if (desktopToolbarQuery.matches || e.target !== toolsHandle) openToolbar();
});
rTools.addEventListener('focusout', scheduleToolbarClose);
rTools.addEventListener('pointerdown', function() {
  if (desktopToolbarQuery.matches) openToolbar();
});
function activateToolbarHandle() {
  if (!rTools.classList.contains('is-open')) {
    openToolbar();
  } else {
    setToolbarPinned(!toolbarPinned, true);
  }
}

toolsHandle.addEventListener('click', function(e) {
  e.stopPropagation();
  activateToolbarHandle();
});
desktopToolbarQuery.addEventListener && desktopToolbarQuery.addEventListener('change', function() {
  setToolbarPinned(false, false);
  if (desktopToolbarQuery.matches) scheduleToolbarClose();
  else closeToolbar(true);
});
if (!desktopToolbarQuery.matches) closeToolbar(true);

// ---------- 更多功能按钮 (tMore) ----------
var tMore = document.getElementById('tMore');
var morePop = document.getElementById('morePop');
function closeMore() {
  morePop.classList.remove('show');
  tMore.classList.remove('active');
  tMore.setAttribute('aria-expanded', 'false');
  scheduleToolbarClose();
}
tMore.addEventListener('click', function(e) {
  this.blur();
  e.stopPropagation();
  var isShow = morePop.classList.toggle('show');
  tMore.classList.toggle('active', isShow);
  tMore.setAttribute('aria-expanded', isShow ? 'true' : 'false');
  if (isShow) { closeReaderModePop(); openToolbar(); closeJump(); } // open more, close jump
  else scheduleToolbarClose();
});

// ---------- 阅读方式与双页设置 ----------
function setReaderDirectionOpen(open, restoreFocus) {
  var show = !!open;
  if (readerDoubleOptions) readerDoubleOptions.hidden = !show;
  if (readerDirectionControl) readerDirectionControl.hidden = !show;
  if (modeDoubleButton) modeDoubleButton.setAttribute('aria-expanded', String(show));
  if (restoreFocus && modeDoubleButton) {
    modeDoubleButton.focus({ preventScroll: true });
  }
}

function syncReaderModeControl() {
  setToolButtonContent(readerModeTrigger, getReaderModeIconSvg(readerMode), '阅读方式');
  var inDouble = readerMode === 'double' || readerMode === 'double_paged';
  if (inDouble) lastDoubleMode = readerMode;
  readerModePop.querySelectorAll('[data-reader-mode]').forEach(function(button) {
    var modeKey = button.dataset.readerMode;
    var pressed = modeKey === 'double' ? inDouble : modeKey === readerMode;
    button.setAttribute('aria-pressed', String(pressed));
  });
  readerModePop.querySelectorAll('[data-reader-double-style]').forEach(function(button) {
    button.setAttribute('aria-pressed', String(button.dataset.readerDoubleStyle === readerMode));
  });
  if (!inDouble) {
    var subHost = readerDoubleOptions || readerDirectionControl;
    var directionHadFocus = subHost && subHost.contains(document.activeElement);
    setReaderDirectionOpen(false);
    if (directionHadFocus) {
      var activeBtn = readerModePop.querySelector('[data-reader-mode][aria-pressed="true"]');
      if (activeBtn) activeBtn.focus({ preventScroll: true });
    }
  } else {
    setReaderDirectionOpen(true);
  }
}

function closeReaderModePop(restoreFocus) {
  if (readerModePop.hidden) return;
  readerModePop.hidden = true;
  readerModeTrigger.setAttribute('aria-expanded', 'false');
  if (restoreFocus) readerModeTrigger.focus({ preventScroll: true });
  scheduleToolbarClose();
}

readerModeTrigger.addEventListener('click', function(event) {
  if (!readerModePop.hidden) {
    closeReaderModePop(true);
    return;
  }
  closeMore();
  closeJump();
  openToolbar();
  readerModePop.hidden = false;
  readerModeTrigger.setAttribute('aria-expanded', 'true');
  var inDouble = readerMode === 'double' || readerMode === 'double_paged';
  setReaderDirectionOpen(inDouble);
  if (event.detail === 0) {
    var activeBtn = readerModePop.querySelector('[data-reader-mode="' + (inDouble ? 'double' : readerMode) + '"]');
    if (activeBtn) activeBtn.focus({ preventScroll: true });
  }
});
readerModeTool.addEventListener('focusout', function(event) {
  if (event.relatedTarget && !readerModeTool.contains(event.relatedTarget)) closeReaderModePop();
});

// ---------- 顶部栏开关 (tHead) ----------
var tHead = document.getElementById('tHead');
var readerTop = document.querySelector('.reader-top');
var headHidden = localStorage.getItem('jmv-head-hidden') !== '0'; // default true
document.body.classList.toggle('reader-header-visible', !headHidden);
if (headHidden) {
  readerTop.classList.add('hidden');
  tHead.classList.toggle('active', !headHidden);
  tHead.setAttribute('aria-pressed', 'false');
} else {
  tHead.classList.toggle('active', !headHidden);
  tHead.setAttribute('aria-pressed', 'true');
}
document.documentElement.classList.remove('reader-header-prehidden');

function applyHeaderHidden(value, persist) {
  headHidden = !!value;
  readerTop.classList.toggle('hidden', headHidden);
  document.body.classList.toggle('reader-header-visible', !headHidden);
  tHead.classList.toggle('active', !headHidden);
  tHead.setAttribute('aria-pressed', headHidden ? 'false' : 'true');
  if (persist && window.JmvPrefs) JmvPrefs.set('headerHidden', headHidden);
}
tHead.addEventListener('click', function(e) {
  this.blur();
  // 阻止冒泡避免触发关闭 morePop
  e.stopPropagation();
  var willHide = !readerTop.classList.contains('hidden');
  preserveReaderViewport(function() {
    applyHeaderHidden(willHide, true);
  });
});

// ---------- 加密压缩包阅读器直达解锁卡片 ----------
(function initArchiveUnlockCard() {
  if (!readerConfig || !readerConfig.archiveLocked) return;
  var stage = document.getElementById('archiveUnlockStage');
  var streamEl = document.getElementById('stream');
  if (!stage) return;
  document.body.classList.add('reader-archive-locked');
  stage.hidden = false;
  if (streamEl) streamEl.hidden = true;
  var nameEl = document.getElementById('archiveUnlockName');
  if (nameEl && readerConfig.archiveName) nameEl.textContent = readerConfig.archiveName;

  var form = document.getElementById('archiveUnlockForm');
  var passwordInput = document.getElementById('archiveUnlockPassword');
  var rememberInput = document.getElementById('archiveUnlockRemember');
  var errorEl = document.getElementById('archiveUnlockError');
  var submitBtn = document.getElementById('archiveUnlockSubmit');
  if (!form || !passwordInput) return;

  var submitting = false;
  function showError(msg) {
    if (!errorEl) return;
    errorEl.textContent = msg || '';
    errorEl.hidden = !msg;
  }

  form.addEventListener('submit', function(e) {
    e.preventDefault();
    if (submitting) return;
    var password = passwordInput.value;
    if (!password) {
      showError('请输入压缩包密码');
      passwordInput.focus();
      return;
    }
    submitting = true;
    showError('');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = '解锁中...';
    }
    fetch('/api/archive/unlock', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        path: readerConfig.archivePath || readerConfig.albumPath || '',
        password: password,
        remember: !!(rememberInput && rememberInput.checked)
      })
    })
      .then(function(res) {
        return res.json().catch(function() { return {}; }).then(function(body) {
          return { ok: res.ok, body: body || {} };
        });
      })
      .then(function(result) {
        if (result.ok && result.body.status === 'ok') {
          window.location.reload();
          return;
        }
        submitting = false;
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = '解锁并阅读';
        }
        showError(result.body.error || '密码错误，请重试');
        passwordInput.focus();
        passwordInput.select();
      })
      .catch(function() {
        submitting = false;
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = '解锁并阅读';
        }
        showError('网络错误，请稍后重试');
      });
  });

  requestAnimationFrame(function() {
    if (passwordInput && !passwordInput.disabled) passwordInput.focus();
  });
})();
