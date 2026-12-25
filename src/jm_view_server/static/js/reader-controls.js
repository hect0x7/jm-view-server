var readerHelp = document.getElementById('readerHelp');
var readerShortcutList = document.getElementById('readerShortcutList');
var readerShortcuts = [
  { keys: ['←'], label: '单页 / 下拉：上一页；双页：上一组（日漫模式为下一组）' },
  { keys: ['→'], label: '单页 / 下拉：下一页；双页：下一组（日漫模式为上一组）' },
  { keys: ['点击左右侧'], label: '单页：翻页；双页下拉 / 双页翻页：按阅读方向切换上 / 下一组' },
  { keys: ['滚轮 / 滑动'], label: '双页翻页：直接切换上一对 / 下一对跨页' },
  { keys: ['PageUp'], label: '单页 / 双页翻页：上一页/组；下拉：上一页；双页下拉：向上滚动' },
  { keys: ['PageDown', 'Space'], label: '单页 / 双页翻页：下一页/组；下拉：下一页；双页下拉：向下滚动' },
  { keys: ['Home', 'End'], label: '单页 / 双页翻页 / 下拉：第一 / 最后一页；双页下拉：页首 / 页尾' },
  { keys: ['G'], label: '跳转页码' },
  { keys: ['T', 'I'], label: '打开缩略图画板（拖拽调序 / 插页管理）' },
  { keys: ['B'], label: '打开漫画信息面板' },
  { keys: ['M'], label: '切换下拉 / 单页 / 双页下拉 / 双页翻页' },
  { keys: ['D'], label: '双页：切换从左向右(1 2) / 从右向左(2 1)' },
  { keys: ['F'], label: '切换全屏' },
  { keys: ['H'], label: '展开 / 固定阅读工具栏' },
  { keys: ['右键图片', '长按图片'], label: '打开图片操作面板（收藏 / 旋转 / 双页插页）' },
  { keys: ['?'], label: '快捷键帮助' },
  { keys: ['Esc'], label: '关闭当前浮层' }
];
window.JMV_READER_SHORTCUTS = readerShortcuts;
readerShortcuts.forEach(function(item) {
  var row = document.createElement('div');
  row.className = 'reader-shortcut-row';
  row.innerHTML = '<span>' + item.keys.map(function(key) { return '<kbd>' + key + '</kbd>'; }).join('<i>或</i>') + '</span><b>' + item.label + '</b>';
  readerShortcutList.appendChild(row);
});
var readerHelpOpener = null;
function trapOverlayTab(container, event) {
  if (event.key !== 'Tab' || !container) return;
  var focusables = Array.from(container.querySelectorAll('button:not([disabled]):not([hidden]), a[href], input:not([disabled]):not([hidden]), select:not([disabled]):not([hidden]), [tabindex]:not([tabindex="-1"])')).filter(function(el) {
    return el.offsetParent !== null;
  });
  if (!focusables.length) return;
  var first = focusables[0], last = focusables[focusables.length - 1];
  if (event.shiftKey && (document.activeElement === first || !container.contains(document.activeElement))) {
    event.preventDefault();
    last.focus({ preventScroll: true });
  } else if (!event.shiftKey && (document.activeElement === last || !container.contains(document.activeElement))) {
    event.preventDefault();
    first.focus({ preventScroll: true });
  }
}

function openReaderHelp() {
  closeReaderModePop();
  readerHelpOpener = document.activeElement;
  readerHelp.inert = false;
  readerHelp.classList.add('show');
  readerHelp.setAttribute('aria-hidden', 'false');
  document.getElementById('readerHelpClose').focus({ preventScroll: true });
}
function closeReaderHelp() {
  if (!readerHelp.classList.contains('show')) return;
  readerHelp.classList.remove('show');
  readerHelp.setAttribute('aria-hidden', 'true');
  readerHelp.inert = true;
  if (readerHelpOpener && readerHelpOpener.isConnected && readerHelpOpener.focus) {
    readerHelpOpener.focus({ preventScroll: true });
  }
  readerHelpOpener = null;
}
if (readerHelp) readerHelp.inert = true;
document.getElementById('tHelp').addEventListener('click', openReaderHelp);
document.getElementById('readerHelpClose').addEventListener('click', closeReaderHelp);
readerHelp.addEventListener('click', function(e) { if (e.target === readerHelp) closeReaderHelp(); });
readerHelp.addEventListener('keydown', function(e) { trapOverlayTab(readerHelp, e); });
readerModePop.querySelectorAll('[data-reader-mode]').forEach(function(button) {
  button.addEventListener('click', function() {
    var mode = button.dataset.readerMode;
    if (mode === 'double') {
      var targetDouble = (readerMode === 'double' || readerMode === 'double_paged')
        ? readerMode
        : (typeof lastDoubleMode === 'string' && (lastDoubleMode === 'double' || lastDoubleMode === 'double_paged') ? lastDoubleMode : 'double');
      setReaderMode(targetDouble);
      setReaderDirectionOpen(true);
      return;
    }
    setReaderMode(mode);
  });
});
readerModePop.querySelectorAll('[data-reader-double-style]').forEach(function(button) {
  button.addEventListener('click', function() {
    var style = button.dataset.readerDoubleStyle;
    if (style === 'double' || style === 'double_paged') {
      setReaderMode(style);
      setReaderDirectionOpen(true);
    }
  });
});

function changeReaderDirection(direction) {
  applyReadingDirection(direction, true);
  if (window.toast) toast(direction === 'rtl' ? '双页排版：从右向左 (日漫)' : '双页排版：从左向右');
}
document.querySelectorAll('[data-reader-direction]').forEach(function(button) {
  button.addEventListener('click', function() {
    var direction = button.dataset.readerDirection;
    changeReaderDirection(direction);
  });
});

var pageClickTimer = null;
var readerHasInteracted = false;
['pointerdown', 'keydown', 'wheel'].forEach(function(name) {
  document.addEventListener(name, function() { readerHasInteracted = true; }, {capture: true, passive: true});
});

stream.addEventListener('click', function(e) {
  if (imageActions && imageActions.classList.contains('show')) return;
  if ((readerGridOverlay && readerGridOverlay.classList.contains('show')) ||
      (typeof isReaderMetaOpen === 'function' && isReaderMetaOpen()) ||
      (readerHelp && readerHelp.classList.contains('show'))) {
    return;
  }
  if (Date.now() < suppressPageClickUntil) return;
  if (e.detail > 1) { clearTimeout(pageClickTimer); return; }
  clearTimeout(pageClickTimer);
  if (e.target.closest && e.target.closest('button, input, select, a')) return;
  if ((typeof toolbarPanelOpen === 'function' && toolbarPanelOpen()) ||
      (jumpPop && jumpPop.classList.contains('show'))) {
    closeJump(false);
    closeMore();
    closeReaderModePop(false);
    e.stopPropagation();
    return;
  }

  // 下拉模式点击画面不唤起工具栏（避免缩放或滑动时误触，移动端统一点击右侧把手展开）
  if (readerMode === 'single') {
    var singleRect = stream.getBoundingClientRect();
    var clickedLeft = e.clientX < singleRect.left + singleRect.width / 2;
    gotoPage(adjacentPage(activePageIndex, clickedLeft ? -1 : 1));
  } else if (readerMode === 'double' || readerMode === 'double_paged') {
    var doubleRect = stream.getBoundingClientRect();
    var clickedLeftSide = e.clientX < doubleRect.left + doubleRect.width / 2;
    var doubleStep = clickedLeftSide ? (readingDirection === 'rtl' ? 1 : -1) : (readingDirection === 'rtl' ? -1 : 1);
    stepDoubleGroup(doubleStep);
  }
});
stream.addEventListener('dblclick', function(e) {
  clearTimeout(pageClickTimer);
});

// 双页翻页模式：滚轮翻页与水平触摸滑动翻页
var doublePagedWheelLockUntil = 0;
stream.addEventListener('wheel', function(e) {
  if (readerMode !== 'double_paged') return;
  if (e.ctrlKey || e.metaKey) return;
  if (readerConfig && readerConfig.archiveLocked) return;
  if ((imageActions && imageActions.classList.contains('show')) ||
      (readerGridOverlay && readerGridOverlay.classList.contains('show')) ||
      (typeof isReaderMetaOpen === 'function' && isReaderMetaOpen()) ||
      (readerHelp && readerHelp.classList.contains('show')) ||
      (jumpPop && jumpPop.classList.contains('show')) ||
      (morePop && morePop.classList.contains('show'))) {
    return;
  }
  var delta = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
  if (Math.abs(delta) < 12) return;
  e.preventDefault();
  var now = Date.now();
  if (now < doublePagedWheelLockUntil) return;
  doublePagedWheelLockUntil = now + 220;
  stepDoubleGroup(delta > 0 ? 1 : -1);
}, { passive: false });

var doublePagedTouchStart = null;
stream.addEventListener('touchstart', function(e) {
  if (readerMode !== 'double_paged' || !e.touches || e.touches.length !== 1) {
    doublePagedTouchStart = null;
    return;
  }
  doublePagedTouchStart = {
    x: e.touches[0].clientX,
    y: e.touches[0].clientY,
    at: Date.now()
  };
}, { passive: true });
stream.addEventListener('touchmove', function(e) {
  if (e.touches && e.touches.length > 1) doublePagedTouchStart = null;
}, { passive: true });
stream.addEventListener('touchend', function(e) {
  if (!doublePagedTouchStart || readerMode !== 'double_paged') {
    doublePagedTouchStart = null;
    return;
  }
  var start = doublePagedTouchStart;
  doublePagedTouchStart = null;
  if (!e.changedTouches || !e.changedTouches.length) return;
  var dx = e.changedTouches[0].clientX - start.x;
  var dy = e.changedTouches[0].clientY - start.y;
  var elapsed = Date.now() - start.at;
  if (elapsed > 600 || Math.abs(dx) < 48 || Math.abs(dx) <= Math.abs(dy) * 1.4) return;
  suppressPageClickUntil = Date.now() + 260;
  var step = dx < 0 ? (readingDirection === 'rtl' ? -1 : 1) : (readingDirection === 'rtl' ? 1 : -1);
  stepDoubleGroup(step);
}, { passive: true });

document.addEventListener('keydown', function(e) {
  if (readerConfig && readerConfig.archiveLocked) return;
  if (document.querySelector('dialog[open]')) return;
  if (imageActions && imageActions.classList.contains('show')) return;
  var isEsc = e.key === 'Escape' || e.key === 'Esc';
  if (isEsc) {
    if (jumpPop && jumpPop.classList.contains('show')) { e.preventDefault(); closeJump(true); return; }
    if (!readerModePop.hidden) {
      e.preventDefault();
      closeReaderModePop(true);
      return;
    }
    if (morePop && morePop.classList.contains('show')) { e.preventDefault(); closeMore(); return; }
    if (typeof isReaderMetaOpen === 'function' && isReaderMetaOpen()) { e.preventDefault(); closeReaderMeta(); return; }
    if (readerHelp && readerHelp.classList.contains('show')) { e.preventDefault(); closeReaderHelp(); return; }
    if (readerGridOverlay && readerGridOverlay.classList.contains('show')) { e.preventDefault(); closeReaderGrid(); return; }
    if (!desktopToolbarQuery.matches && rTools && (rTools.classList.contains('is-open') || rTools.classList.contains('is-pinned'))) {
      e.preventDefault();
      setToolbarPinned(false, false);
      closeToolbar(true);
      return;
    }
    return;
  }
  // 跳页浮窗、缩略图画板、漫画信息面板或快捷键帮助打开时暂停正文快捷键，防止 Space / 方向键穿透触发翻页
  if ((jumpPop && jumpPop.classList.contains('show')) ||
      (readerGridOverlay && readerGridOverlay.classList.contains('show')) ||
      (typeof isReaderMetaOpen === 'function' && isReaderMetaOpen()) ||
      (readerHelp && readerHelp.classList.contains('show'))) {
    return;
  }
  if (inEditable(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
  var cur = currentPageIdx();
  switch (e.key) {
    case 'ArrowLeft':
      e.preventDefault();
      if (isDoubleMode()) {
        stepDoubleGroup(readingDirection === 'rtl' ? 1 : -1);
      } else {
        gotoPage(adjacentPage(cur, -1));
      }
      break;
    case 'ArrowRight':
      e.preventDefault();
      if (isDoubleMode()) {
        stepDoubleGroup(readingDirection === 'rtl' ? -1 : 1);
      } else {
        gotoPage(adjacentPage(cur, 1));
      }
      break;
    case 'ArrowUp':
      if (readerMode === 'double') break;
      if (readerMode === 'double_paged') { e.preventDefault(); stepDoubleGroup(-1); }
      break;
    case 'ArrowDown':
      if (readerMode === 'double') break;
      if (readerMode === 'double_paged') { e.preventDefault(); stepDoubleGroup(1); }
      break;
    case 'PageUp':
      if (readerMode === 'double') break;
      e.preventDefault();
      if (readerMode === 'double_paged') stepDoubleGroup(-1);
      else if (!scrollActiveSinglePage(-1)) gotoPage(adjacentPage(cur, -1));
      break;
    case 'PageDown':
      if (readerMode === 'double') break;
      e.preventDefault();
      if (readerMode === 'double_paged') stepDoubleGroup(1);
      else if (!scrollActiveSinglePage(1)) gotoPage(adjacentPage(cur, 1));
      break;
    case ' ':
      if (readerMode === 'double' || e.target.tagName === 'BUTTON') break;
      e.preventDefault();
      if (readerMode === 'double_paged') stepDoubleGroup(1);
      else if (!scrollActiveSinglePage(1)) gotoPage(adjacentPage(cur, 1));
      break;
    case 'Home':
      if (readerMode === 'double') break;
      e.preventDefault(); gotoPage(pageAtPosition(0)); break;
    case 'End':
      if (readerMode === 'double') break;
      e.preventDefault(); gotoPage(pageAtPosition(pages.length - 1)); break;
    case 'f': case 'F':
      e.preventDefault(); document.getElementById('tFull').click(); break;
    case 'g': case 'G':
      e.preventDefault(); openJump(); break;
    case 't': case 'T':
    case 'i': case 'I':
      e.preventDefault();
      if (readerGridOverlay && readerGridOverlay.classList.contains('show')) closeReaderGrid();
      else openReaderGrid();
      break;
    case 'd': case 'D':
      if (isDoubleMode()) {
        e.preventDefault();
        changeReaderDirection(readingDirection === 'ltr' ? 'rtl' : 'ltr');
      }
      break;
    case 'm': case 'M':
      e.preventDefault();
      cycleReaderMode();
      break;
    case 'h': case 'H':
      e.preventDefault();
      activateToolbarHandle();
      break;
    case 'b': case 'B':
      if (typeof openReaderMeta === 'function' && document.getElementById('tMeta')) {
        e.preventDefault();
        openReaderMeta(true);
      }
      break;
    case '?':
      e.preventDefault(); openReaderHelp(); break;
    case 'Escape':
    case 'Esc':
      closeImageActions();
      if (typeof closeReaderMeta === 'function') closeReaderMeta();
      closeReaderGrid();
      closeReaderHelp(); closeJump(); closeMore();
      if (!desktopToolbarQuery.matches) {
        setToolbarPinned(false, false);
        closeToolbar(true);
      }
      break;
    default: break;
  }
});

// ---------- 项1：阅读进度记忆 ----------
// 滚动时把当前页相对各本文件夹的索引分别写入各自的 localStorage
var ALBUM_RANGES = [
  {
    start: 0,
    end: TOTAL - 1,
    key: 'jmv-progress:' + ALBUM_ID,
    title: ALBUM_ID,
    path: readerConfig.albumPath,
    metadata: readerConfig.metadata || null,
    inferredJmId: readerConfig.inferredJmId || '',
    dirImageCount: Number(readerConfig.dirImageCount) || TOTAL
  }
];
var saveTimer = null;
var scrollProgressIndicator = document.getElementById('readerScrollProgress');
var scrollProgressFrame = null;
var scrollbarDragPointerId = null;

function hideDocumentScrollProgress() {
  scrollbarDragPointerId = null;
  if (scrollProgressIndicator) scrollProgressIndicator.classList.remove('is-visible');
}

function canShowDocumentScrollProgress() {
  if (!scrollProgressIndicator || isPagedMode() || !desktopToolbarQuery.matches) return false;
  return document.documentElement.scrollHeight - window.innerHeight > 1;
}

function isNativeScrollbarThumbPointerDown(e) {
  if (!canShowDocumentScrollProgress()) return false;
  if (!e.isPrimary || e.pointerType !== 'mouse' || e.button !== 0) return false;
  if (e.target !== document.documentElement || e.clientX < document.documentElement.clientWidth) return false;
  var viewportHeight = document.documentElement.clientHeight;
  var scrollHeight = document.documentElement.scrollHeight;
  var maxScroll = scrollHeight - window.innerHeight;
  var thumbHeight = Math.min(viewportHeight, Math.max(52, viewportHeight * viewportHeight / scrollHeight));
  var thumbTop = maxScroll > 0 ? (window.scrollY / maxScroll) * (viewportHeight - thumbHeight) : 0;
  return e.clientY >= thumbTop && e.clientY <= thumbTop + thumbHeight;
}

function updateDocumentScrollProgress(show) {
  if (!scrollProgressIndicator) return;
  if (!canShowDocumentScrollProgress()) {
    hideDocumentScrollProgress();
    return;
  }
  var scrollHeight = document.documentElement.scrollHeight;
  var maxScroll = scrollHeight - window.innerHeight;
  if (maxScroll <= 1) {
    hideDocumentScrollProgress();
    return;
  }
  var progress = Math.max(0, Math.min(1, window.scrollY / maxScroll));
  scrollProgressIndicator.textContent = Math.round(progress * 100) + '%';
  if (!show) {
    hideDocumentScrollProgress();
    return;
  }
  scrollProgressIndicator.classList.add('is-visible');
}

document.documentElement.addEventListener('pointerdown', function(e) {
  if (!isNativeScrollbarThumbPointerDown(e)) return;
  scrollbarDragPointerId = e.pointerId;
  updateDocumentScrollProgress(true);
});

window.addEventListener('pointerup', function(e) {
  if (scrollbarDragPointerId === e.pointerId) hideDocumentScrollProgress();
});
window.addEventListener('pointercancel', function(e) {
  if (scrollbarDragPointerId === e.pointerId) hideDocumentScrollProgress();
});
window.addEventListener('blur', hideDocumentScrollProgress);

window.addEventListener('scroll', function() {
  if (!scrollProgressFrame) {
    scrollProgressFrame = requestAnimationFrame(function() {
      scrollProgressFrame = null;
      updateDocumentScrollProgress(scrollbarDragPointerId !== null);
    });
  }
  // Automatic layout shifts on open must not replace the saved reading position.
  if (isPagedMode() || !readerHasInteracted) return;
  if (saveTimer) return;
  saveTimer = setTimeout(function() {
    saveTimer = null;
    saveCurrentProgress(currentPageIdx());
  }, 300);
}, { passive: true });
window.addEventListener('resize', function() { updateDocumentScrollProgress(false); });

var savedProgressAtOpen = null;
try { savedProgressAtOpen = parseInt(localStorage.getItem(PROGRESS_KEY), 10); } catch (e) {}
function initResume() {
  if (entryPageIndex >= 0) return;
  var saved = savedProgressAtOpen;
  if (window.JmvReaderMemory && !readerConfig.favorites && !readerConfig.cut) {
    var shared = JmvReaderMemory.get('progress', readerConfig.albumPath);
    if (shared === null) saved = null;
    else if (shared && shared.image) saved = rawPages.findIndex(function(page) {
      return JmvSync.canonicalPath(JmvReaderMemory.imagePath(page.querySelector('.page-img'))) === JmvSync.canonicalPath(shared.image);
    });
  }
  if (!Number.isInteger(saved) || saved < 0 || saved >= pages.length || saved === pageAtPosition(0)) return;
  var bar = document.createElement('div');
  bar.className = 'resume-bar';
  bar.setAttribute('role', 'status');
  bar.innerHTML = '<span style="overflow:hidden;text-overflow:ellipsis">上次看到: 第 <b>' + (saved + 1) + '</b> 页</span>' +
                  '<button type="button" class="resume-go">继续</button>' +
                  '<button type="button" class="resume-close" aria-label="关闭提示">✕</button>' +
                  '<span class="resume-bar-progress" aria-hidden="true"></span>';
  document.body.appendChild(bar);
  requestAnimationFrame(function() {
    requestAnimationFrame(function() { bar.classList.add('show'); });
  });
  var remaining = 5000;
  var startedAt = Date.now();
  var autoDismissTimer = null;
  var dismissed = false;
  var hovered = false;
  var focused = false;
  function scheduleDismiss() {
    if (dismissed || hovered || focused || remaining <= 0 || autoDismissTimer) return;
    startedAt = Date.now();
    autoDismissTimer = setTimeout(dismiss, remaining);
  }
  function pauseDismiss() {
    if (!autoDismissTimer) return;
    clearTimeout(autoDismissTimer);
    autoDismissTimer = null;
    remaining = Math.max(1000, remaining - (Date.now() - startedAt));
  }
  function dismiss() {
    if (dismissed) return;
    dismissed = true;
    clearTimeout(autoDismissTimer);
    autoDismissTimer = null;
    bar.classList.remove('show');
    setTimeout(function() { bar.remove(); }, (window.jmvPrefersReducedMotion && window.jmvPrefersReducedMotion()) ? 0 : 200);
  }
  bar.addEventListener('mouseenter', function() { hovered = true; pauseDismiss(); });
  bar.addEventListener('mouseleave', function() { hovered = false; scheduleDismiss(); });
  bar.addEventListener('focusin', function() { focused = true; pauseDismiss(); });
  bar.addEventListener('focusout', function(e) {
    if (e.relatedTarget && bar.contains(e.relatedTarget)) return;
    focused = false;
    scheduleDismiss();
  });
  bar.querySelector('.resume-go').addEventListener('click', function() {
    gotoPage(saved);
    dismiss();
  });
  bar.querySelector('.resume-close').addEventListener('click', dismiss);
  scheduleDismiss();
}
// 启动时的占位图比真实封面矮，按视口中心推测起点会跳过封面。
// 原图链接按路径定位，插页和排序都不能改变目标。
var entryPageIndex = -1;
function resolveEntryPage() {
  var image = readerEntry.get('image');
  if (readerConfig.favorites || readerConfig.cut || !image) return -1;
  var key = JmvSync.canonicalPath(image);
  return rawPages.findIndex(function(page) {
    return JmvSync.canonicalPath(JmvReaderMemory.imagePath(page.querySelector('.page-img'))) === key;
  });
}
function initializeReader() {
  if (readerInitialized) return;
  if (window.JmvPrefs) {
    readerMode = JmvPrefs.get('readerMode');
    readingDirection = JmvPrefs.get('readingDirection');
    doubleWidthScale = JmvPrefs.get('doubleWidthScale');
    doublePagedScale = JmvPrefs.get('doublePagedScale');
  }
  readerInitialized = true;
  if (typeof initReaderUpgradePreferences === 'function') initReaderUpgradePreferences();
  if (readerConfig && readerConfig.archiveLocked) {
    updateDocumentScrollProgress(false);
    return;
  }
  entryPageIndex = resolveEntryPage();
  if (readerEntry.has('image') && entryPageIndex < 0 && window.toast) toast('这张图片已不在本册中', 'warning');
  activePageIndex = entryPageIndex >= 0 ? entryPageIndex : 0;
  applyReadingDirection(readingDirection, false);
  setReaderMode(readerMode, { persist: false, initial: true });
  updateDocumentScrollProgress(false);
  if (window.JmvSync) {
    var finishSequence = readerConfig.favorites || readerConfig.cut ? null :
      JmvReaderMemory.beginSequence(readerConfig.albumPath, pageSequence.slice(), rawPages, isSequencePersisted);
    JmvSync.ready.then(function() {
      var shared = finishSequence ? finishSequence(!readerHasInteracted) : undefined;
      if (readerHasInteracted) return;
      if (shared !== undefined) {
        var lookup = new Map(rawPages.map(function(page, index) {
          return [JmvSync.canonicalPath(JmvReaderMemory.imagePath(page.querySelector('.page-img'))), index];
        }));
        var seen = new Set();
        pageSequence = shared ? shared.items.map(function(item) {
          if (item.type === 'blank') return {type: 'blank', id: item.id};
          var index = lookup.get(JmvSync.canonicalPath(item.path));
          if (index === undefined || seen.has(index)) return null;
          seen.add(index); return {type: 'page', pageIndex: index};
        }).filter(Boolean) : [];
        originalSequence.forEach(function(item) { if (!seen.has(item.pageIndex)) pageSequence.push({type: 'page', pageIndex: item.pageIndex}); });
        if (typeof pageSequenceRevision === 'number') pageSequenceRevision++;
        isSequencePersisted = shared !== null;
        try {
          localStorage.setItem(PERSIST_SEQUENCE_KEY, isSequencePersisted ? '1' : '0');
          localStorage.setItem(CUSTOM_SEQUENCE_KEY, JSON.stringify(localReaderSequence(pageSequence, 0)));
        } catch (error) {}
        applySequenceToDOM(); rebuildReaderGrid();
      }
      if (JmvSync.allows('readingDirection')) applyReadingDirection(JmvPrefs.get('readingDirection'), false);
      if (JmvSync.allows('doubleWidthScale')) applyDoubleWidthScale(JmvPrefs.get('doubleWidthScale'), false);
      if (JmvSync.allows('readerMode') || shared !== undefined) {
        if (entryPageIndex >= 0) activePageIndex = entryPageIndex;
        setReaderMode(JmvSync.allows('readerMode') ? JmvPrefs.get('readerMode') : readerMode, {persist: false, initial: true});
      }
      if (JmvSync.allows('eyeCare')) applyEye(JmvPrefs.get('eyeCare'), false);
      if (JmvSync.allows('headerHidden')) applyHeaderHidden(JmvPrefs.get('headerHidden'), false);
      if (JmvSync.allows('progressHidden')) applyProgressHidden(JmvPrefs.get('progressHidden'), false);
      if (JmvSync.allows('autoNext')) setAutoNext(JmvPrefs.get('autoNext'), false);
      initResume();
    });
  } else initResume();
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initializeReader, {once: true});
} else initializeReader();
