/* ============================================================
   新增阅读增强功能（纯前端，均记 localStorage，key 前缀 jmv-）
   ============================================================ */

// Use folder identity to keep equally named albums separate.
var ALBUM_ID = readerConfig.favorites ? 'favorites' : readerConfig.albumPath;
var PROGRESS_KEY = 'jmv-progress:' + ALBUM_ID;
var CUSTOM_SEQUENCE_KEY = 'jmv-custom-seq:' + ALBUM_ID;
var PERSIST_SEQUENCE_KEY = 'jmv-persist-seq:' + ALBUM_ID;
try {
  ['jmv-progress:', 'jmv-custom-seq:', 'jmv-persist-seq:'].forEach(function(prefix) {
    if (localStorage.getItem(prefix + ALBUM_ID) === null) {
      var old = localStorage.getItem(prefix + readerConfig.albumId);
      if (old !== null) localStorage.setItem(prefix + ALBUM_ID, old);
    }
  });
} catch (error) {}

// 原始页面元素引用与索引
var rawPages = Array.from(pages);
var originalSequence = rawPages.map(function(p, i) {
  return { type: 'page', pageIndex: i };
});
// An edition's blank sheets belong to its initial layout, including after "恢复默认".
if (readerConfig.cut) {
  readerConfig.cutBlanks.forEach(function(blank) {
    originalSequence.splice(blank.at, 0, { type: 'blank', id: blank.id });
  });
}

function cloneSequence(seq) {
  return seq.map(function(item) {
    return { type: item.type, pageIndex: item.pageIndex, id: item.id };
  });
}

// 首次调序即记住。只有用户明确关闭过的册才使用临时排序。
var isSequencePersisted = (function() {
  try {
    return localStorage.getItem(PERSIST_SEQUENCE_KEY) !== '0';
  } catch (e) {
    return false;
  }
})();

// 当前画板序列：包含常规图片项与虚拟空白项，维护修订号防止旧撤销覆盖新编辑
var pageSequence = cloneSequence(originalSequence);
var pageSequenceRevision = 0;

// Old local records only had indices. New records also follow the image if
// other files are inserted/removed. Keep rawPages unchanged for links and progress.
function restoreLocalReaderSequence(saved) {
  if (!Array.isArray(saved) || !saved.length) return;
  var files = new Map(), seenPages = new Set(), seenBlanks = new Set(), result = [];
  if (saved.some(function(item) { return item && item.file; })) {
    rawPages.forEach(function(page, i) {
      var file = localReaderFile(i);
      if (file) files.set(file, i);
    });
  }
  saved.forEach(function(item, position) {
    if (!item) return;
    if (item.type === 'blank') {
      var id = item.id;
      if (typeof id !== 'string' || !id || seenBlanks.has(id)) id = 'restored-' + position;
      while (seenBlanks.has(id)) id += '-';
      seenBlanks.add(id);
      result.push({type: 'blank', id: id});
    } else if (item.type === 'page') {
      var index = item.file ? files.get(item.file) : item.pageIndex;
      if (!Number.isInteger(index) || index < 0 || index >= rawPages.length || seenPages.has(index)) return;
      seenPages.add(index);
      result.push({type: 'page', pageIndex: index});
    }
  });
  if (!seenPages.size) return;
  rawPages.forEach(function(page, i) {
    if (!seenPages.has(i)) result.push({type: 'page', pageIndex: i});
  });
  pageSequence = result;
}

// 若开启了记忆，则尝试恢复保存的序列
if (isSequencePersisted) {
  try {
    var savedSeqRaw = localStorage.getItem(CUSTOM_SEQUENCE_KEY);
    if (savedSeqRaw) restoreLocalReaderSequence(JSON.parse(savedSeqRaw));
  } catch (e) {}
}

function saveSequenceState() {
  if (typeof pageSequenceRevision === 'number') pageSequenceRevision++;
  persistReaderSequence();
}

function persistReaderSequence() {
  var sync = window.JmvReaderMemory && !readerConfig.favorites && !readerConfig.cut;
  if (!isSequencePersisted) {
    // 只有主动关掉记忆时才有待清理的册。临时编辑不能抹去其他设备刚保存的排序。
    rememberedAlbums.forEach(function(sequence, album) {
      try {
        localStorage.setItem('jmv-persist-seq:' + album, '0');
        localStorage.removeItem('jmv-custom-seq:' + album);
      } catch (error) {}
      if (sync) JmvReaderMemory.sequence(album, null);
    });
    rememberedAlbums.clear();
    return;
  }
  var ranges = typeof ALBUM_RANGES === 'undefined' ? [{start: 0, end: rawPages.length - 1, path: readerConfig.albumPath}] : ALBUM_RANGES;
  splitSequenceByAlbum(ranges).forEach(function(group) {
    var range = group.range, sequence = group.items;
    var album = readerConfig.favorites ? 'favorites' : range.path;
    var tracked = rememberedAlbums.has(album);
    var previous = tracked ? rememberedAlbums.get(album) : range.beforeAppend;
    if (previous && previous.length === sequence.length && sequence.every(function(item, i) {
      return item.type === previous[i].type && item.pageIndex === previous[i].pageIndex && item.id === previous[i].id;
    })) return;
    // 追加时按自然顺序显示，未改过的后续册可能另有独立的记忆，不要覆盖。
    if (!tracked && range.start > 0 && sequence.length === range.end - range.start + 1 &&
        sequence.every(function(item, i) { return item.pageIndex === range.start + i; })) return;
    rememberedAlbums.set(album, sequence);
    try {
      var localSequence = localReaderSequence(sequence, range.start);
      localStorage.setItem('jmv-persist-seq:' + album, '1');
      localStorage.setItem('jmv-custom-seq:' + album, JSON.stringify(localSequence));
    } catch (error) {}
    if (sync) JmvReaderMemory.sequence(album, sequence.map(function(item) {
      return item.type === 'blank' ? {type: 'blank', id: item.id} : {type: 'page', path: JmvReaderMemory.imagePath(rawPages[item.pageIndex].querySelector('.page-img'))};
    }));
  });
}

// 记录本次实际写过的册。切换记忆始终包括打开的本册，不波及只读过的连播册。
var rememberedAlbums = new Map();
function setSequencePersistence(enabled) {
  isSequencePersisted = enabled;
  rememberedAlbums.set(ALBUM_ID, null);
  // 切换记忆没有改动画板，不应让校对和恢复默认的撤销失效。
  persistReaderSequence();
}

function splitSequenceByAlbum(ranges) {
  var owners = [], previous = null, blanks = [];
  var groups = ranges.map(function(range) {
    var group = { range: range, items: [] };
    for (var i = range.start; i <= range.end; i++) owners[i] = group;
    return group;
  });
  function flushBlanks(next) {
    blanks.forEach(function(blank) {
      var atEnd = previous && previous.range.trailingBlanks && previous.range.trailingBlanks.has(blank.id);
      var owner = atEnd ? previous : next || previous;
      if (owner) owner.items.push(blank);
    });
    blanks.length = 0;
  }
  pageSequence.forEach(function(item) {
    if (item.type === 'blank') { blanks.push(item); return; }
    var group = owners[item.pageIndex];
    if (!group) return;
    flushBlanks(group);
    group.items.push(item);
    previous = group;
  });
  flushBlanks(null);
  return groups;
}

function localReaderFile(index) {
  // Editions can repeat the same file; their storage key already fingerprints the whole edition.
  if (readerConfig.cut) return '';
  var page = rawPages[index];
  var image = page && page.querySelector('.page-img');
  var source = image && image.getAttribute && image.getAttribute('data-original');
  if (!source) return '';
  var path = new URL(source, location.origin).searchParams.get('path');
  if (!path || readerConfig.favorites) return path;
  return path.slice(Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\')) + 1);
}

function localReaderSequence(sequence, start) {
  return sequence.map(function(item) {
    if (item.type === 'blank') return {type: 'blank', id: item.id};
    var entry = {type: 'page', pageIndex: item.pageIndex - start};
    var file = localReaderFile(item.pageIndex);
    if (file) entry.file = file;
    return entry;
  });
}

// During startup the grid and navigation modules are not loaded yet. Only
// reconcile existing page nodes, without touching the lazy image sources.
function applyReaderPageOrder() {
  var cursor = stream.firstElementChild;
  pageSequence.forEach(function(item) {
    if (item.type !== 'page') return;
    var page = rawPages[item.pageIndex];
    if (!page || page.parentNode !== stream) return;
    if (page === cursor) cursor = cursor.nextElementSibling;
    else stream.insertBefore(page, cursor);
  });
}

// 同步主阅读流 DOM 顺序与双页重排
function applySequenceToDOM(options) {
  options = options || {};

  // 空白页的变更只需重新编组，保留已挂载的原图节点。
  if (!options.blanksOnly) applyReaderPageOrder();

  // 2. 双页模式下重新构建双页组
  if (readerMode === 'double' || readerMode === 'double_paged') {
    rebuildDoubleGroups(activePageIndex, { scroll: false });
  } else if (readerInitialized) {
    updateProgress(currentPageIdx());
  }

  // 3. 更新统计状态与控件
  updateGridStats();
}

function updateInsertPageButtonState() {
  // 旧按钮已移除，保留空函数避免外部生命周期调用报错
}

var stream = document.getElementById('stream');
// 默认使用适宽
stream.classList.add('fit-width');
if (isSequencePersisted) applyReaderPageOrder();

// ---------- 项9：护眼滤镜（暖光，切换并记忆） ----------
function applyEye(on, persist) {
  stream.classList.toggle('eye-care', !!on);
  document.body.classList.toggle('reader-eye-care', !!on);
  var tEyeBtn = document.getElementById('tEye');
  if (tEyeBtn) {
    tEyeBtn.classList.toggle('active', !!on);
    tEyeBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
  }
  if (persist === false) return;
  if (window.JmvPrefs) JmvPrefs.set('eyeCare', !!on);
  else try { localStorage.setItem('jmv-eyecare', on ? '1' : '0'); } catch (e) {}
}
applyEye(window.JmvPrefs ? JmvPrefs.get('eyeCare') : (function(){ try { return localStorage.getItem('jmv-eyecare') === '1'; } catch(e){ return false; } })(), false);
document.getElementById('tEye').addEventListener('click', function() {
  this.blur();
  applyEye(!stream.classList.contains('eye-care'));
});

// ---------- 阅读方式中的画面大小 ----------
var sizeRange = document.getElementById('tSizeRange');
var sizeVal = document.getElementById('tSizeVal');
var sizeReset = document.getElementById('tSizeReset');
var sizeRangeControl = document.getElementById('sizeRangeControl');
var doubleWidthScaleControl = document.getElementById('doubleWidthScaleControl');
var doubleWidthScaleRange = document.getElementById('doubleWidthScaleRange');
var doubleWidthScaleValue = document.getElementById('doubleWidthScaleValue');

function syncSizeControls() {
  var isDouble = readerMode === 'double' || readerMode === 'double_paged';
  var activeScale = readerMode === 'double_paged' ? doublePagedScale : doubleWidthScale;
  if (sizeRangeControl) sizeRangeControl.hidden = isDouble;
  if (doubleWidthScaleControl) doubleWidthScaleControl.hidden = !isDouble;
  if (doubleWidthScaleRange) doubleWidthScaleRange.value = String(activeScale);
  if (doubleWidthScaleValue) {
    doubleWidthScaleValue.textContent = formatDoubleWidthScale(activeScale);
    doubleWidthScaleValue.hidden = !isDouble;
  }
  if (doubleWidthScaleRange && doubleWidthScaleValue) {
    doubleWidthScaleRange.setAttribute('aria-valuetext', doubleWidthScaleValue.textContent);
  }
  if (sizeVal) sizeVal.hidden = isDouble;
  if (!sizeVal || isDouble) return;
  var automatic = readerMode === 'scroll' ? (window.JmvPrefs && JmvPrefs.get('scrollFit') === 'window') : singleFit === 'contain';
  sizeVal.textContent = automatic ? '自动适配' : (sizeRange ? sizeRange.value + ' px' : '800 px');
  if (sizeRange) sizeRange.setAttribute('aria-valuetext', sizeVal.textContent);
}

function applyDoubleWidthScale(value, persist) {
  var viewportSnapshot = persist ? captureReaderViewport() : null;
  var parsedScale = parseInt(value, 10);
  doubleWidthScale = Math.max(50, Math.min(100, isNaN(parsedScale) ? 98 : parsedScale));
  var breathingRoom = 100 - doubleWidthScale;
  stream.style.setProperty('--reader-double-width-scale', String(doubleWidthScale));
  stream.style.setProperty('--reader-double-width-breathing-inline', (breathingRoom / 2) + 'vw');
  stream.style.setProperty('--reader-double-width-breathing-block', (breathingRoom / 2) + 'vh');
  syncSizeControls();
  if (persist) {
    if (window.JmvPrefs) JmvPrefs.set('doubleWidthScale', doubleWidthScale);
    else try { localStorage.setItem('jmv-double-width-scale', String(doubleWidthScale)); } catch (e) {}
  }
  restoreReaderViewport(viewportSnapshot);
}

function applyDoublePagedScale(value, persist) {
  var parsedScale = parseInt(value, 10);
  doublePagedScale = Math.max(50, Math.min(100, isNaN(parsedScale) ? 100 : parsedScale));
  stream.style.setProperty('--reader-double-paged-scale', String(doublePagedScale));
  syncSizeControls();
  if (persist) {
    if (window.JmvPrefs) JmvPrefs.set('doublePagedScale', doublePagedScale);
    else try { localStorage.setItem('jmv-double-paged-scale', String(doublePagedScale)); } catch (e) {}
  }
}

function applySingleFit(mode, persist) {
  singleFit = mode === 'custom' ? 'custom' : 'contain';
  stream.classList.toggle('reader-single-custom', singleFit === 'custom');
  syncSizeControls();
  if (persist) {
    if (window.JmvPrefs) JmvPrefs.set('singleFit', singleFit);
    else try { localStorage.setItem('jmv-single-fit', singleFit); } catch (e) {}
  }
}

function applyImageSize(val, isInit) {
  var viewportSnapshot = isInit ? null : captureReaderViewport();
  var v = Math.max(300, Math.min(1600, parseInt(val, 10) || 800));

  var isScroll = readerMode === 'scroll';
  var isDouble = readerMode === 'double' || readerMode === 'double_paged';
  var widthPreference = isScroll ? 'scrollImageSize' : 'imageSize';
  if (!isInit && isScroll && window.JmvPrefs) JmvPrefs.set('scrollFit', 'custom');
  var automaticScrollWidth = isScroll && window.JmvPrefs && JmvPrefs.get('scrollFit') === 'window';
  stream.style.maxWidth = (automaticScrollWidth ? 800 : v) + 'px';
  stream.style.setProperty('--reader-custom-width', v + 'px');

  // 同步滑块及文字显示
  if (sizeRange) sizeRange.value = String(v);

  if (!isDouble) {
    if (window.JmvPrefs) JmvPrefs.set(widthPreference, v);
    else try { localStorage.setItem(isScroll ? 'jmv-scroll-image-size' : 'jmv-img-custom-size', String(v)); } catch (e) {}
  }
  if (!isInit && !isScroll && !isDouble) applySingleFit('custom', true);
  else syncSizeControls();
  restoreReaderViewport(viewportSnapshot);
}

if (sizeRange) {
  sizeRange.addEventListener('input', function() {
    applyImageSize(sizeRange.value, false);
  });
  sizeRange.addEventListener('dblclick', function(e) { e.stopPropagation(); });
  sizeRange.addEventListener('touchstart', function(e) { e.stopPropagation(); }, {passive:true});
  sizeRange.addEventListener('touchmove', function(e) { e.stopPropagation(); }, {passive:true});
}

if (doubleWidthScaleRange) {
  doubleWidthScaleRange.addEventListener('input', function(e) {
    e.stopPropagation();
    if (readerMode === 'double_paged') applyDoublePagedScale(doubleWidthScaleRange.value, true);
    else applyDoubleWidthScale(doubleWidthScaleRange.value, true);
  });
  doubleWidthScaleRange.addEventListener('dblclick', function(e) { e.stopPropagation(); });
  doubleWidthScaleRange.addEventListener('touchstart', function(e) { e.stopPropagation(); }, {passive:true});
  doubleWidthScaleRange.addEventListener('touchmove', function(e) { e.stopPropagation(); }, {passive:true});
}

if (sizeReset) {
  sizeReset.addEventListener('click', function(e) {
    e.stopPropagation();
    if (readerMode === 'double') {
      preserveReaderViewport(function() {
        applyDoubleWidthScale(98, true);
      });
      if (window.toast) {
        toast('双页下拉画面比例已恢复为 98%', 'success');
      }
      return;
    }
    if (readerMode === 'double_paged') {
      applyDoublePagedScale(100, true);
      if (window.toast) {
        toast('双页翻页画面比例已恢复为 100%', 'success');
      }
      return;
    }
    preserveReaderViewport(function() {
      if (readerMode === 'scroll' && window.JmvPrefs) JmvPrefs.set('scrollFit', 'window');
      applyImageSize(800, true);
      if (readerMode === 'single') applySingleFit('contain', true);
    });
    if (window.toast) {
      toast('已恢复适应屏幕', 'success');
    }
  });
}

// 恢复状态
(function initCustomImageSize() {
  var saved = window.JmvPrefs ? JmvPrefs.get(readerMode === 'scroll' ? 'scrollImageSize' : 'imageSize') : 800;
  applyImageSize(saved, true);
  applySingleFit(singleFit, false);
  applyDoubleWidthScale(doubleWidthScale, false);
  applyDoublePagedScale(doublePagedScale, false);
})();

// ---------- 阅读增强设置：自动切白边 / 预加载页数 / 蓝牙翻页器 ----------
var tAutoTrim = document.getElementById('tAutoTrim');

function applyAutoTrim(on, persist) {
  var active = !!on;
  if (tAutoTrim) {
    tAutoTrim.classList.toggle('active', active);
    tAutoTrim.setAttribute('aria-pressed', active ? 'true' : 'false');
  }
  if (window.JmvAutoTrim) JmvAutoTrim.setEnabled(active);
  if (persist === false) return;
  if (window.JmvPrefs) JmvPrefs.set('autoTrimMargin', active);
  else try { localStorage.setItem('jmv-auto-trim', active ? '1' : '0'); } catch (e) {}
}

function applyPreloadCount(value, persist, options) {
  var raw = String(value == null || value === '' ? 'auto' : value);
  var allowed = ['auto', '2', '4', '6', '10', '20'];
  var normalized = allowed.indexOf(raw) >= 0 ? raw : 'auto';
  if (window.JmvImageLoader && typeof JmvImageLoader.setPreloadCount === 'function') {
    JmvImageLoader.setPreloadCount(normalized, options);
  }
  if (persist === false) return;
  if (window.JmvPrefs) JmvPrefs.set('preloadCount', normalized);
  else try { localStorage.setItem('jmv-preload-count', normalized); } catch (e) {}
}

function applyBtPagerMode(on, persist) {
  var active = !!on;
  if (window.JmvReaderInput) JmvReaderInput.setBtPagerMode(active);
  if (persist === false) return;
  if (window.JmvPrefs) JmvPrefs.set('btPagerMode', active);
  else try { localStorage.setItem('jmv-bt-pager-mode', active ? '1' : '0'); } catch (e) {}
}

function applyBtPagerReverse(on, persist) {
  var active = !!on;
  if (window.JmvReaderInput) JmvReaderInput.setBtPagerReverse(active);
  if (persist === false) return;
  if (window.JmvPrefs) JmvPrefs.set('btPagerReverse', active);
  else try { localStorage.setItem('jmv-bt-pager-reverse', active ? '1' : '0'); } catch (e) {}
}

function initReaderUpgradePreferences() {
  var autoTrim = window.JmvPrefs ? JmvPrefs.get('autoTrimMargin') : (localStorage.getItem('jmv-auto-trim') === '1');
  var preload = window.JmvPrefs ? JmvPrefs.get('preloadCount') : (localStorage.getItem('jmv-preload-count') || 'auto');
  var btPager = window.JmvPrefs ? JmvPrefs.get('btPagerMode') : (localStorage.getItem('jmv-bt-pager-mode') === '1');
  var btReverse = window.JmvPrefs ? JmvPrefs.get('btPagerReverse') : (localStorage.getItem('jmv-bt-pager-reverse') === '1');
  applyAutoTrim(autoTrim, false);
  applyPreloadCount(preload, false, { defer: true });
  applyBtPagerMode(btPager, false);
  applyBtPagerReverse(btReverse, false);
}

if (tAutoTrim) {
  tAutoTrim.addEventListener('click', function(e) {
    this.blur();
    e.stopPropagation();
    var next = !(window.JmvAutoTrim && JmvAutoTrim.isEnabled());
    preserveReaderViewport(function() {
      applyAutoTrim(next, true);
    });
    if (window.toast) toast(next ? '已开启自动切白边（不改动原图）' : '已关闭自动切白边', 'success');
  });
}

if (typeof window !== 'undefined' && window.addEventListener) {
  window.addEventListener('storage', function(event) {
    if (!event) return;
    if (event.key === null || event.key === 'jmv-auto-trim') {
      applyAutoTrim(window.JmvPrefs ? JmvPrefs.get('autoTrimMargin') : (localStorage.getItem('jmv-auto-trim') === '1'), false);
    }
    if (event.key === null || event.key === 'jmv-preload-count') {
      applyPreloadCount(window.JmvPrefs ? JmvPrefs.get('preloadCount') : (localStorage.getItem('jmv-preload-count') || 'auto'), false);
    }
    if (event.key === null || event.key === 'jmv-bt-pager-mode') {
      applyBtPagerMode(window.JmvPrefs ? JmvPrefs.get('btPagerMode') : (localStorage.getItem('jmv-bt-pager-mode') === '1'), false);
    }
    if (event.key === null || event.key === 'jmv-bt-pager-reverse') {
      applyBtPagerReverse(window.JmvPrefs ? JmvPrefs.get('btPagerReverse') : (localStorage.getItem('jmv-bt-pager-reverse') === '1'), false);
    }
  });
}

// ---------- 自动连播下一本逻辑 ----------
var NEXT_DIR_PATH = readerConfig.nextDirPath;
var OPEN_FROM_DIR = readerConfig.openFromDir;

var tAutoNext = document.getElementById('tAutoNext');
var isAutoNext = localStorage.getItem('jmv-auto-next') === '1'; // 默认关闭

function setAutoNext(on, persist) {
  isAutoNext = !!on;
  if (tAutoNext) {
    tAutoNext.classList.toggle('active', isAutoNext);
    tAutoNext.setAttribute('aria-pressed', isAutoNext ? 'true' : 'false');
  }
  if (persist !== false && window.JmvPrefs) JmvPrefs.set('autoNext', isAutoNext);
}

setAutoNext(isAutoNext, false);

if (tAutoNext) {
  tAutoNext.addEventListener('click', function(e) {
    this.blur();
    e.stopPropagation();
    setAutoNext(!isAutoNext);
    if (window.toast) {
      toast(isAutoNext ? '已开启连播下一本' : '已关闭连播下一本', 'success');
    }
  });
}

var autoJumpTimer = null;
var AUTO_NEXT_COUNTDOWN_SECONDS = 5;
var countdownSec = AUTO_NEXT_COUNTDOWN_SECONDS;
var jumpBar = null;
var isCancelledThisTime = false;
var isLoadingNextAlbum = false;

function checkTouchBottom() {
  if (!readerInitialized || isPagedMode()) return;
  if (!isAutoNext || !NEXT_DIR_PATH || isCancelledThisTime || isLoadingNextAlbum) return;

  var threshold = 80;
  var isBottom = (window.innerHeight + window.scrollY >= document.body.offsetHeight - threshold);

  if (isBottom) {
    if (!autoJumpTimer && !jumpBar) {
      showJumpCountdown();
    }
  } else {
    if (jumpBar && !autoJumpTimer) {
      // 已开始加载，无需处理
    } else {
      cancelJump();
    }
  }
}

function showJumpCountdown() {
  if (jumpBar || autoJumpTimer || isLoadingNextAlbum) return;
  countdownSec = AUTO_NEXT_COUNTDOWN_SECONDS;
  isCancelledThisTime = false;

  jumpBar = document.createElement('div');
  jumpBar.className = 'resume-bar is-bottom';
  jumpBar.setAttribute('role', 'status');
  jumpBar.style.setProperty('--resume-duration', AUTO_NEXT_COUNTDOWN_SECONDS + 's');
  jumpBar.innerHTML = '<span style="overflow:hidden;text-overflow:ellipsis">即将连播下本: <b>' + countdownSec + 's</b></span>' +
                      '<button type="button" class="resume-go">立即进入</button>' +
                      '<button type="button" class="resume-close" aria-label="取消自动连播">✕</button>' +
                      '<span class="resume-bar-progress" aria-hidden="true"></span>';

  document.body.appendChild(jumpBar);

  requestAnimationFrame(function() {
    requestAnimationFrame(function() {
      if (jumpBar) jumpBar.classList.add('show');
    });
  });

  var remainingMs = AUTO_NEXT_COUNTDOWN_SECONDS * 1000;
  var lastTickAt = Date.now();
  var hovered = false;
  var focused = false;

  function tickCountdown() {
    if (!jumpBar) return;
    if (hovered || focused) {
      lastTickAt = Date.now();
      return;
    }
    var now = Date.now();
    remainingMs -= (now - lastTickAt);
    lastTickAt = now;
    if (remainingMs <= 0) {
      clearInterval(autoJumpTimer);
      autoJumpTimer = null;
      loadNextAlbum();
      return;
    }
    var nextSec = Math.ceil(remainingMs / 1000);
    if (nextSec !== countdownSec) {
      countdownSec = nextSec;
      var numEl = jumpBar.querySelector('b');
      if (numEl) numEl.textContent = countdownSec + 's';
    }
  }

  autoJumpTimer = setInterval(tickCountdown, 150);

  jumpBar.addEventListener('mouseenter', function() { hovered = true; });
  jumpBar.addEventListener('mouseleave', function() { hovered = false; lastTickAt = Date.now(); });
  jumpBar.addEventListener('focusin', function() { focused = true; });
  jumpBar.addEventListener('focusout', function(e) {
    if (e.relatedTarget && jumpBar && jumpBar.contains(e.relatedTarget)) return;
    focused = false;
    lastTickAt = Date.now();
  });

  jumpBar.querySelector('.resume-go').addEventListener('click', function(e) {
    e.stopPropagation();
    clearInterval(autoJumpTimer);
    autoJumpTimer = null;
    loadNextAlbum();
  });

  jumpBar.querySelector('.resume-close').addEventListener('click', function(e) {
    e.stopPropagation();
    isCancelledThisTime = true;
    cancelJump();
  });
}

function cancelJump() {
  if (autoJumpTimer) {
    clearInterval(autoJumpTimer);
    autoJumpTimer = null;
  }
  if (jumpBar) {
    var targetBar = jumpBar;
    jumpBar = null;
    targetBar.classList.remove('show');
    setTimeout(function() { targetBar.remove(); }, (window.jmvPrefersReducedMotion && window.jmvPrefersReducedMotion()) ? 0 : 200);
  }
}

window.addEventListener('scroll', function() {
  var threshold = 180;
  var nearBottom = (window.innerHeight + window.scrollY >= document.body.offsetHeight - threshold);
  if (!nearBottom) {
    isCancelledThisTime = false;
  }
  checkTouchBottom();
}, { passive: true });

function loadNextAlbum() {
  if (!readerInitialized) return;
  if (isLoadingNextAlbum || !NEXT_DIR_PATH) return;
  isLoadingNextAlbum = true;

  if (jumpBar) {
    jumpBar.querySelector('span').innerHTML = '正在加载下一本...';
    var goBtn = jumpBar.querySelector('.resume-go');
    if (goBtn) goBtn.style.display = 'none';
    var closeBtn = jumpBar.querySelector('.resume-close');
    if (closeBtn) closeBtn.style.display = 'none';
  }

  fetch('/api/jm_images?path=' + NEXT_DIR_PATH)
    .then(function(res) { return res.json(); })
    .then(function(res) {
      isLoadingNextAlbum = false;
      if (res.status === 'ok') {
        appendNextAlbumData(res);
        cancelJump();
        if (window.toast) {
          toast('已连播下一本：《' + res.title + '》', 'success');
        }
      } else {
        cancelJump();
        if (window.toast) toast('载入下一本失败', 'error');
      }
    })
    .catch(function(err) {
      isLoadingNextAlbum = false;
      cancelJump();
      if (window.toast) toast('加载下一本失败，网络错误', 'error');
    });
}

function appendNextAlbumData(res) {
  var streamEl = document.getElementById('stream');
  if (!streamEl) return;

  // Page identities must follow the original array, never the reordered DOM.
  var startIdx = rawPages.length;
  var newImagesCount = res.images.length;
  var lastPage = pageSequence.slice().reverse().find(function(item) { return item.type === 'page'; });
  var wasAtPagedEnd = isPagedMode() && (
    readerMode === 'double_paged'
      ? (typeof doubleGroups !== 'undefined' && doubleGroups.length > 0
          ? activeDoubleGroupIndex === doubleGroups.length - 1
          : Boolean(lastPage && activePageIndex === lastPage.pageIndex))
      : Boolean(lastPage && activePageIndex === lastPage.pageIndex)
  );

  // 追加一本本身不算编辑。旧册末尾的手动留白仍归旧册，不能变成下一册的插页。
  if (ALBUM_RANGES.length === 1) ALBUM_RANGES[0].beforeAppend = pageSequence.slice();
  var previousRange = lastPage && ALBUM_RANGES.find(function(range) {
    return range.start <= lastPage.pageIndex && lastPage.pageIndex <= range.end;
  });
  if (previousRange) {
    for (var end = pageSequence.length - 1; end >= 0 && pageSequence[end].type === 'blank'; end--) {
      if (!previousRange.trailingBlanks) previousRange.trailingBlanks = new Set();
      previousRange.trailingBlanks.add(pageSequence[end].id);
    }
  }

  res.images.forEach(function(imgData, localIdx) {
    var globalIdx = startIdx + localIdx;
    var container = document.createElement('div');
    container.className = 'center scramble-page';
    container.id = 'page_' + globalIdx;
    container.setAttribute('data-page', String(globalIdx));

    var img = document.createElement('img');
    img.className = 'lazyload page-img';
    img.src = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
    img.setAttribute('data-src', imgData.data_original);
    img.setAttribute('data-original', imgData.data_original);
    img.alt = '第 ' + (globalIdx + 1) + ' 页';

    container.appendChild(img);
    streamEl.appendChild(container);
    rawPages.push(container);
    originalSequence.push({ type: 'page', pageIndex: globalIdx });
    pageSequence.push({ type: 'page', pageIndex: globalIdx });
  });
  if (typeof pageSequenceRevision === 'number') pageSequenceRevision++;

  TOTAL = rawPages.length;
  pages = rawPages;
  NEXT_DIR_PATH = res.next_dir_path;

  ALBUM_RANGES.push({
    start: startIdx,
    end: startIdx + newImagesCount - 1,
    key: 'jmv-progress:' + res.full_path,
    path: res.full_path,
    title: res.title,
    metadata: res.metadata || null,
    inferredJmId: res.inferred_jm_id || '',
    dirImageCount: Number(res.dir_image_count) || newImagesCount
  });

  // 保留两个下拉列表中已选的原图，同时更新前面各册的总页数。
  ['pageselect', 'jumpSelect'].forEach(function(id) {
    var select = document.getElementById(id);
    if (!select) return;
    for (var i = 0; i < TOTAL; i++) {
      var opt = select.children[i];
      if (!opt) {
        opt = document.createElement('option');
        opt.value = String(i);
        select.appendChild(opt);
      }
      opt.textContent = id === 'pageselect' ? (i + 1) + '/' + TOTAL : '第 ' + (i + 1) + ' / ' + TOTAL + ' 页';
    }
  });
  rebuildReaderGrid();
  rebuildDoubleGroups(activePageIndex, { scroll: false });
  // Register new images only after all indices and album ranges are available.
  if (window.JmvImageLoader) JmvImageLoader.scan(streamEl);
  if (wasAtPagedEnd) gotoPage(startIdx);
  else if (readerMode !== 'double' && readerMode !== 'double_paged') updateProgress(currentPageIdx());
}

// ---------- 图片临时旋转：由图片操作面板选择方向 ----------
function updateImageRotationFit(img) {
  var width = img.naturalWidth > 1 ? img.naturalWidth : img.clientWidth;
  var height = img.naturalHeight > 1 ? img.naturalHeight : img.clientHeight;
  var ratio = width > 0 && height > 0 ? width / height : 2 / 3;
  img.style.setProperty('--reader-quarter-turn-fit', String(Math.min(1, ratio, 1 / ratio)));
}
function setImageRotation(img, deg) {
  deg = parseInt(deg, 10) || 0;
  img.dataset.rotate = String(deg);
  updateImageRotationFit(img);
  img.style.transform = 'rotate(' + deg + 'deg)' + (deg % 180 ? ' scale(var(--reader-rotation-fit, 1))' : '');
  if (window.JmvAutoTrim) JmvAutoTrim.refreshImage(img);
}
