var browserConfig = JSON.parse(document.getElementById('browserConfig').textContent);
var RECENT_KEY = 'jmv-recent';
var RECENT_MAX = 20;

// 自动恢复标记只用一次，刷新或复制地址时仍是普通的目录链接。
var browserUrl = new URL(location.href);
if (browserUrl.searchParams.get('resume') === '1') {
    browserUrl.searchParams.delete('resume');
    history.replaceState(history.state, '', browserUrl);
}

// ========== 面包屑手输跳转逻辑 ==========
var crumbsNavigating = false;
var crumbsBlurTimer = null;
function enablePathEdit() {
    var crumbsView = document.getElementById('crumbsView');
    var crumbsInput = document.getElementById('crumbsInput');
    var archiveCrumbStatus = document.getElementById('archiveCrumbStatus');
    if (crumbsView && crumbsInput) {
        if (crumbsBlurTimer) { clearTimeout(crumbsBlurTimer); crumbsBlurTimer = null; }
        crumbsNavigating = false;
        crumbsView.style.display = 'none';
        if (archiveCrumbStatus) archiveCrumbStatus.style.display = 'none';
        crumbsInput.style.display = 'block';
        crumbsInput.value = document.getElementById('currentPathText').getAttribute('data-path') || '';
        crumbsInput.focus();
        crumbsInput.select();
    }
}
function hidePathEdit(restoreFocus) {
    if (crumbsBlurTimer) { clearTimeout(crumbsBlurTimer); crumbsBlurTimer = null; }
    if (crumbsNavigating) return;
    var crumbsView = document.getElementById('crumbsView');
    var crumbsInput = document.getElementById('crumbsInput');
    var archiveCrumbStatus = document.getElementById('archiveCrumbStatus');
    if (crumbsView && crumbsInput) {
        crumbsView.style.display = 'flex';
        if (archiveCrumbStatus) archiveCrumbStatus.style.display = '';
        crumbsInput.style.display = 'none';
        if (restoreFocus && crumbsView.focus) crumbsView.focus({ preventScroll: true });
    }
}
function disablePathEdit() {
    if (crumbsBlurTimer) clearTimeout(crumbsBlurTimer);
    crumbsBlurTimer = setTimeout(function() { hidePathEdit(false); }, 120);
}
function handleCrumbsKey(event) {
    if (event.key === 'Enter') {
        var path = event.target.value.trim();
        if (path) {
            crumbsNavigating = true;
            changeDir(path);
        }
    } else if (event.key === 'Escape') {
        event.preventDefault();
        hidePathEdit(true);
    }
}
window.enablePathEdit = enablePathEdit;
window.disablePathEdit = disablePathEdit;
window.handleCrumbsKey = handleCrumbsKey;

// 注入 App Shell（侧栏 + 移动底栏）
renderShell('files');

// 注入图标（仅当模板无 SVG 兜底且图标库返回非空时注入，避免刷新异常清空可见图标）
function ensureIcon(id, name, fallbackSvg) {
    var el = document.getElementById(id);
    if (!el || el.querySelector('svg')) return;
    var markup = (name && typeof icon === 'function') ? icon(name) : '';
    if (!markup && fallbackSvg) markup = fallbackSvg;
    if (markup) el.innerHTML = markup;
}
ensureIcon('netIco', 'network');
ensureIcon('addrQrIco', 'qrcode');
ensureIcon('mobileLanQrIco', 'qrcode');

// 顶栏地址胶囊 / 移动端菜单「手机扫码访问」：打开局域网二维码浮层（static/js/lan-qr.js）
(function bindLanQr() {
    var pill = document.getElementById('addrPill');
    var mobileBtn = document.getElementById('mobileLanQrBtn');
    function schemeUrl(el) { return window.location.protocol + '//' + (el.getAttribute('data-addr') || window.location.host); }
    if (pill) {
        pill.addEventListener('click', function () {
            if (window.JmvLanQr) window.JmvLanQr.toggle(pill);
            else copyAddr(schemeUrl(pill));
        });
    }
    if (mobileBtn) {
        mobileBtn.addEventListener('click', function () {
            closeMobileToolsPanel(false);
            if (window.JmvLanQr) {
                window.JmvLanQr.open(null, { sheet: true, addr: mobileBtn.getAttribute('data-addr'), opener: document.getElementById('mobileToolsBtn') });
            } else {
                copyAddr(schemeUrl(mobileBtn));
            }
        });
    }
})();
ensureIcon('backIco', 'arrowUp');
ensureIcon('openCurIco', 'folderOpen');
ensureIcon('homeIco', 'home');
ensureIcon('starIco', 'folderBookmark');
ensureIcon('uploadIco', 'upload');
ensureIcon('to-top', 'arrowUp');
ensureIcon('drawerStarIco', 'folderBookmark');
ensureIcon('bookmarkPlusIco', 'folderPlus');
ensureIcon('crumbs-home', 'folder');
ensureIcon('segList', 'list');
ensureIcon('segGrid', 'grid');
ensureIcon('segColumn', 'columns');
ensureIcon('mkdirIco', 'folderPlus');
ensureIcon('selectIco', 'listChecks');
ensureIcon('filterIco', 'search');
ensureIcon('recentIco', 'history');

// 每行与卡片“更多操作”按钮的三点图标（保留已有 SVG 兜底）
document.querySelectorAll('.more-ico').forEach(function(el) {
    if (el.querySelector('svg')) return;
    var markup = icon('more');
    if (markup) el.innerHTML = markup;
});

// 高亮当前所在驱动器
function highlightActiveDriver(path) {
    var cur = String(path || '').replace(/\\/g, '/').toLowerCase();
    var best = null, bestLen = -1;
    var drives = document.querySelectorAll('.driver-pill');
    if (!drives.length) return;
    drives.forEach(function(pill) {
        pill.classList.remove('is-active');
        pill.removeAttribute('aria-current');
        var loc = (pill.getAttribute('location') || '').replace(/\\/g, '/').toLowerCase();
        if (!loc) return;
        var norm = loc.replace(/\/+$/, '');
        var matches = cur === norm || cur === loc || cur.indexOf(norm + '/') === 0 || (norm === '' && cur.indexOf('/') === 0);
        if (matches && loc.length > bestLen) { best = pill; bestLen = loc.length; }
    });
    var label = document.getElementById('locationLabel');
    if (label) label.textContent = best && /^[a-z]:[\\/]*$/i.test(best.textContent) ? best.textContent : '位置';
    if (best) {
        best.classList.add('is-active');
        best.setAttribute('aria-current', 'location');
    }
}
highlightActiveDriver(getCurPath());

// 文件类型由模板写入 data 属性，列表、网格和快捷方式徽标统一初始化。
document.querySelectorAll('[data-browser-icon]').forEach(function(el) {
    var iconName = el.dataset.browserIcon;
    if (iconName === 'auto') iconName = isImageName(el.dataset.fileName || '') ? 'images' : 'file';
    var markup = icon(iconName);
    if (!el.querySelector('svg') && markup) el.innerHTML = markup;
    if (el.classList.contains('grid-icon')) {
        var svg = el.querySelector('svg');
        if (svg) {
            svg.style.width = '13.5px';
            svg.style.height = '13.5px';
            svg.style.strokeWidth = '2';
        }
    }
});

// 视图切换（list / grid / column）——选择记忆到 localStorage['jmv-view']，进入时恢复。
var VIEW_KEY = 'jmv-view';
var thumbnailObserver = null;

function loadThumbWithFade(img) {
    if (!img || img.getAttribute('src')) return;
    img.classList.add('thumb-loading');
    var onDone = function() {
        img.classList.remove('thumb-loading');
        img.classList.add('thumb-loaded');
    };
    img.addEventListener('load', onDone, { once: true });
    img.addEventListener('error', onDone, { once: true });
    img.src = img.dataset.thumbSrc;
    if (img.complete && img.naturalWidth > 0) onDone();
}

if ('IntersectionObserver' in window) {
    thumbnailObserver = new IntersectionObserver(function(entries, observer) {
        entries.forEach(function(entry) {
            if (!entry.isIntersecting) return;
            var img = entry.target;
            loadThumbWithFade(img);
            observer.unobserve(img);
        });
    }, { rootMargin: '240px 0px' });
}

function activateViewThumbnails(mode) {
    document.querySelectorAll('img[data-thumb-src]').forEach(function(img) {
        var shouldLoad = (mode === 'list' && !!img.closest('.list-view')) ||
            (mode === 'grid' && !!img.closest('.grid-view'));
        if (!shouldLoad || img.getAttribute('src')) return;
        if (thumbnailObserver) thumbnailObserver.observe(img);
        else loadThumbWithFade(img);
    });
}

function applyView(mode) {
    var app = document.getElementById('app');
    var isGrid = (mode === 'grid');
    var isColumn = (mode === 'column');
    if (selectMode && isColumn !== app.classList.contains('column-mode')) {
        toggleSelectMode();
    }
    app.classList.toggle('grid-mode', isGrid);
    app.classList.toggle('column-mode', isColumn);
    var ready;
    if (window.JmvColumnView) {
        if (isColumn) ready = window.JmvColumnView.activate();
        else window.JmvColumnView.deactivate();
    }
    document.querySelectorAll('#seg button').forEach(function(x) {
        var selected = x.dataset.v === mode;
        x.classList.toggle('on', selected);
        x.setAttribute('aria-pressed', selected ? 'true' : 'false');
    });
    if (typeof syncMobileViewControls === 'function') syncMobileViewControls(mode);
    activateViewThumbnails(mode);
    return ready;
}
var columnOperationsToggle = document.getElementById('columnOperationsToggle');
function renderColumnOperations(value) {
    var visible = value !== false;
    columnOperationsToggle.setAttribute('aria-checked', visible ? 'true' : 'false');
    var mobileColOpsBtn = document.getElementById('mobileColumnOpsBtn');
    if (mobileColOpsBtn) mobileColOpsBtn.setAttribute('aria-checked', visible ? 'true' : 'false');
    if (window.JmvColumnView) window.JmvColumnView.setOperationsVisible(visible);
}
columnOperationsToggle.addEventListener('click', function() {
    var visible = columnOperationsToggle.getAttribute('aria-checked') !== 'true';
    if (window.JmvPrefs) window.JmvPrefs.set('browserOperations', visible);
    else renderColumnOperations(visible);
});
window.addEventListener('jmv:preference-change', function(event) {
    if (event.detail && event.detail.name === 'browserOperations') renderColumnOperations(event.detail.value);
});
window.addEventListener('storage', function(event) {
    if (event.key === 'jmv-browser-operations') renderColumnOperations(event.newValue !== '0' && event.newValue !== 'false');
});
document.getElementById('seg').addEventListener('click', function(e) {
    var b = e.target.closest('button');
    if (!b) return;
    try { localStorage.setItem(VIEW_KEY, b.dataset.v); } catch (e) {}
    applyView(b.dataset.v);
});
// 恢复上次视图（默认 list）
var initialViewReady = !window.jmvRestoringDirectory && applyView(JmvPrefs.get('browserView'));
renderColumnOperations(window.JmvPrefs ? window.JmvPrefs.get('browserOperations') : true);

// 列边界拖动在相邻两列间分配宽度，表头与所有行共用 CSS 变量。
// 文件名使用剩余空间；固定列宽记入 localStorage['jmv-cols']。
(function() {
    var listView = document.querySelector('.list-view');
    if (!listView) return;
    var COLS_KEY = 'jmv-cols';
    var VARS = { type: '--col-type', size: '--col-size', date: '--col-date', action: '--col-action', preview: '--col-preview' };
    var MINW = { name: 120, type: 72, size: 70, date: 110, action: 92, preview: 60 };
    if (window.matchMedia && window.matchMedia('(pointer: coarse)').matches) MINW.action = 140;
    var LEFT = { type: 'name', size: 'type', date: 'size', action: 'date', preview: 'action' };
    var INDEX = { name: 0, type: 1, size: 2, date: 3, action: 4, preview: 5 };
    // 恢复记忆
    var saved = {};
    try { saved = JSON.parse(localStorage.getItem(COLS_KEY)) || {}; } catch (e) {}
    Object.keys(VARS).forEach(function(c) {
        if (Number.isFinite(saved[c])) listView.style.setProperty(VARS[c], Math.max(MINW[c], saved[c]) + 'px');
    });
    function persist() {
        var out = {};
        Object.keys(VARS).forEach(function(c) {
            var v = listView.style.getPropertyValue(VARS[c]).trim();
            if (v) out[c] = parseInt(v, 10);
        });
        try { localStorage.setItem(COLS_KEY, JSON.stringify(out)); } catch (e) {}
    }
    var drag = null;
    var suppressSortUntil = 0;
    var resizeRaf = 0;
    var pendingX = 0;
    function applyResizeFrame() {
        resizeRaf = 0;
        if (!drag) return;
        var delta = Math.max(MINW[drag.left] - drag.leftWidth,
            Math.min(drag.rightWidth - MINW[drag.right], pendingX - drag.startX));
        if (drag.left !== 'name') listView.style.setProperty(VARS[drag.left], (drag.leftWidth + delta) + 'px');
        listView.style.setProperty(VARS[drag.right], (drag.rightWidth - delta) + 'px');
    }
    function endResize() {
        if (!drag) return;
        if (resizeRaf) {
            if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(resizeRaf);
            applyResizeFrame();
        }
        suppressSortUntil = Date.now() + 400;
        document.querySelectorAll('.col-resizer.dragging').forEach(function(x){ x.classList.remove('dragging'); });
        if (listView.classList) listView.classList.remove('is-resizing');
        document.body.style.cursor = '';
        document.body.style.userSelect = '';
        drag = null;
        persist();
    }
    // 浏览器可能将拖动后的 click 发给手柄或它与释放位置的共同表头。
    window.addEventListener('mousedown', function() { suppressSortUntil = 0; }, true);
    window.addEventListener('click', function(e) {
        var onHandle = e.target.closest && e.target.closest('.col-resizer');
        var header = listView.querySelector('.file-list-header');
        var afterDrag = e.detail !== 0 && Date.now() < suppressSortUntil && header.contains(e.target);
        suppressSortUntil = 0;
        if (!onHandle && !afterDrag) return;
        e.preventDefault();
        e.stopImmediatePropagation();
    }, true);
    document.querySelectorAll('.col-resizer').forEach(function(rz) {
        rz.addEventListener('mousedown', function(e) {
            e.preventDefault(); e.stopPropagation();
            suppressSortUntil = 0;
            var right = rz.dataset.col;
            var left = LEFT[right];
            var cells = listView.querySelectorAll('.file-list-header > div');
            drag = {
                left: left, right: right, startX: e.clientX,
                leftWidth: cells[INDEX[left]].getBoundingClientRect().width,
                rightWidth: cells[INDEX[right]].getBoundingClientRect().width
            };
            rz.classList.add('dragging');
            if (listView.classList) listView.classList.add('is-resizing');
            document.body.style.cursor = 'col-resize';
            document.body.style.userSelect = 'none';
        });
        rz.addEventListener('dblclick', function(e) {
            e.preventDefault(); e.stopPropagation();
            Object.keys(VARS).forEach(function(c) { listView.style.removeProperty(VARS[c]); });
            try { localStorage.removeItem(COLS_KEY); } catch (err) {}
            if (window.toast) toast('已恢复默认列宽', 'success');
        });
    });
    window.addEventListener('mousemove', function(e) {
        if (!drag) return;
        pendingX = e.clientX;
        if (typeof requestAnimationFrame === 'function') {
            if (!resizeRaf) resizeRaf = requestAnimationFrame(applyResizeFrame);
        } else {
            applyResizeFrame();
        }
    });
    window.addEventListener('mouseup', endResize);
    window.addEventListener('blur', endResize);
})();

// 给列表/网格视图的删除按钮注入 trash 图标（用内置 SVG，不依赖 FontAwesome）
document.querySelectorAll('.delete-btn').forEach(function(btn) {
    btn.innerHTML = icon('trash');
});

// 移入回收站：按浏览器偏好决定是否确认，结果用统一 toast() 反馈。
var deleteConfirmState = { resolve: null, lastFocus: null, busy: false };
var recycleInProgress = false;
window.JmvRecyclePending = [];
var deleteConfirmOverlay = document.getElementById('deleteConfirmOverlay');
var deleteConfirmCancel = document.getElementById('deleteConfirmCancel');
var deleteConfirmSubmit = document.getElementById('deleteConfirmSubmit');
document.getElementById('deleteConfirmIcon').innerHTML = icon('trash');

function setDeleteConfirmBusy(busy) {
    deleteConfirmState.busy = busy;
    deleteConfirmOverlay.setAttribute('aria-busy', String(busy));
    deleteConfirmCancel.disabled = busy;
    deleteConfirmSubmit.disabled = busy;
    deleteConfirmSubmit.classList.toggle('is-recycling', busy);
    if (busy) deleteConfirmSubmit.textContent = '正在移入回收站…';
}

function closeDeleteConfirm(confirmed) {
    if (!deleteConfirmOverlay.classList.contains('open') || deleteConfirmState.busy) return;
    var resolve = deleteConfirmState.resolve;
    deleteConfirmState.resolve = null;
    if (confirmed && resolve) {
        setDeleteConfirmBusy(true);
        resolve(true);
        return;
    }
    deleteConfirmOverlay.classList.remove('open');
    deleteConfirmOverlay.setAttribute('aria-hidden', 'true');
    var lastFocus = deleteConfirmState.lastFocus;
    deleteConfirmState.lastFocus = null;
    if (resolve) resolve(false);
    if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
}

function openDeleteConfirm(options) {
    closeDeleteConfirm(false);
    if (!JmvPrefs.get('confirmRecycle')) return Promise.resolve(true);
    document.getElementById('deleteConfirmTitle').textContent = options.title;
    document.getElementById('deleteConfirmMessage').textContent = options.message;
    deleteConfirmSubmit.hidden = false;
    deleteConfirmSubmit.textContent = options.confirmText || '移入回收站';
    deleteConfirmCancel.textContent = '取消';
    deleteConfirmState.lastFocus = options.trigger || document.activeElement;
    deleteConfirmOverlay.classList.add('open');
    deleteConfirmOverlay.setAttribute('aria-hidden', 'false');
    window.requestAnimationFrame(function() { deleteConfirmCancel.focus(); });
    return new Promise(function(resolve) { deleteConfirmState.resolve = resolve; });
}

deleteConfirmCancel.addEventListener('click', function() { closeDeleteConfirm(false); });
deleteConfirmSubmit.addEventListener('click', function() { closeDeleteConfirm(true); });
deleteConfirmOverlay.addEventListener('click', function(event) {
    if (event.target === deleteConfirmOverlay) closeDeleteConfirm(false);
});
document.addEventListener('keydown', function(event) {
    if (!deleteConfirmOverlay.classList.contains('open')) return;
    if (event.key === 'Escape') {
        event.preventDefault();
        closeDeleteConfirm(false);
        return;
    }
    if (event.key !== 'Tab') return;
    if (deleteConfirmState.busy) { event.preventDefault(); return; }
    var first = deleteConfirmCancel;
    var last = deleteConfirmSubmit.hidden ? first : deleteConfirmSubmit;
    if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
    }
});

function setRecycleItemPending(item, busy) {
    item.classList.toggle('is-recycling', busy);
    item.setAttribute('aria-busy', String(busy));
    item.inert = busy;
    var status = item.querySelector('.recycle-status');
    if (busy && !status) {
        status = document.createElement('span');
        status.className = 'recycle-status';
        status.setAttribute('role', 'status');
        status.textContent = '正在移入回收站…';
        item.appendChild(status);
    } else if (!busy && status) status.remove();
}
window.setRecycleItemPending = setRecycleItemPending;

function recycleItems(paths) {
    var items = [];
    document.querySelectorAll('.file-item, .column-entry').forEach(function(item) {
        var checkbox = item.querySelector('.row-select');
        var path = checkbox ? decodeURIComponent(checkbox.dataset.path) : item.dataset.managePath;
        if (paths.indexOf(path) !== -1) items.push(item);
    });
    return items;
}

function setRecyclePending(paths, busy) {
    window.JmvRecyclePending = busy ? paths.slice() : [];
    recycleItems(paths).forEach(function(item) { setRecycleItemPending(item, busy); });
    var button = document.getElementById('batchDeleteButton');
    button.disabled = busy;
    button.classList.toggle('is-recycling', busy);
    button.textContent = busy ? '正在移入回收站…' : '批量移入回收站';
}

function focusAfterRemoval(targets) {
    if (!targets || !targets.length) return;
    var active = document.activeElement;
    var activeLost = !active || targets.some(function(el) { return el === active || (el.contains && el.contains(active)); });
    if (!activeLost) return;
    var removedSet = new Set(targets);
    var first = targets[0];
    var container = first && first.parentElement;
    var nextFocus = null;
    if (container && container.querySelectorAll) {
        var siblings = Array.from(container.querySelectorAll('.file-item'));
        var idx = siblings.indexOf(first);
        for (var i = idx + 1; i < siblings.length; i++) {
            if (!removedSet.has(siblings[i]) && (!siblings[i].style || siblings[i].style.display !== 'none')) {
                nextFocus = siblings[i].querySelector('a.file-link, a.card-name-link, .more-btn');
                if (nextFocus) break;
            }
        }
        if (!nextFocus) {
            for (var j = idx - 1; j >= 0; j--) {
                if (!removedSet.has(siblings[j]) && (!siblings[j].style || siblings[j].style.display !== 'none')) {
                    nextFocus = siblings[j].querySelector('a.file-link, a.card-name-link, .more-btn');
                    if (nextFocus) break;
                }
            }
        }
    }
    var fallback = nextFocus || document.getElementById('fileFilter') || document.getElementById('btn-back');
    if (fallback && fallback.focus) fallback.focus({ preventScroll: true });
}

function removeRecycledItems(paths) {
    var targets = recycleItems(paths);
    var animate = typeof setTimeout === 'function' && typeof window.getComputedStyle === 'function' &&
        !(window.jmvPrefersReducedMotion && window.jmvPrefersReducedMotion());
    if (animate && targets.length) {
        focusAfterRemoval(targets);
        targets.forEach(function(item) {
            var cb = item.querySelector('.row-select');
            if (cb) cb.checked = false;
            item.inert = true;
            item.classList.add('is-removing');
        });
        if (window.JmvColumnView) JmvColumnView.removePaths(paths);
        updateBatchCount();
        setTimeout(function() {
            targets.forEach(function(item) { item.remove(); });
            updateBatchCount();
            var filter = document.getElementById('fileFilter');
            if (filter) filter.dispatchEvent(new Event('input'));
        }, 180);
        return;
    }
    focusAfterRemoval(targets);
    targets.forEach(function(item) { item.remove(); });
    if (window.JmvColumnView) JmvColumnView.removePaths(paths);
    updateBatchCount();
    document.getElementById('fileFilter').dispatchEvent(new Event('input'));
}

function requestRecycle(paths, batch) {
    return new Promise(function(resolve, reject) {
        var xhr = new XMLHttpRequest();
        xhr.open('POST', batch ? '/api/batch_delete' : '/api/delete', true);
        xhr.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
        xhr.onload = function() {
            var result;
            try { result = JSON.parse(xhr.responseText); }
            catch (error) { reject(new Error('服务器返回了无法识别的结果，请刷新确认文件状态')); return; }
            if (xhr.status !== 200) { reject(new Error((result && result.error) || '移入回收站失败')); return; }
            if (!result || result.status !== 'ok') {
                reject(new Error('服务器未确认操作成功，请刷新确认文件状态')); return;
            }
            if (batch && (!Array.isArray(result.succeeded) || !Array.isArray(result.failed))) {
                reject(new Error('服务器返回了无法识别的结果，请刷新确认文件状态')); return;
            }
            resolve(batch ? result : { succeeded: paths, failed: [] });
        };
        xhr.onerror = function() { reject(new Error('连接中断，请刷新确认文件状态')); };
        xhr.onabort = function() { reject(new Error('请求中断，请刷新确认文件状态')); };
        xhr.send(batch ? 'paths=' + encodeURIComponent(paths.join('\n')) : 'path=' + encodeURIComponent(paths[0]));
    });
}

function recyclePaths(paths, options, batch) {
    if (recycleInProgress) { toast('已有项目正在处理，请稍候', 'info'); return; }
    recycleInProgress = true;
    openDeleteConfirm(options).then(function(confirmed) {
        if (!confirmed) { recycleInProgress = false; return; }
        var succeededPaths = [];
        setRecyclePending(paths, true);
        return requestRecycle(paths, batch).then(function(result) {
            succeededPaths = result.succeeded || [];
            removeRecycledItems(succeededPaths);
            if (result.failed.length) {
                throw new Error('已移入回收站 ' + result.succeeded.length + ' 项，失败 ' + result.failed.length +
                    ' 项。' + result.failed.map(function(item) { return item.error; }).join('；'));
            }
            setDeleteConfirmBusy(false);
            closeDeleteConfirm(false);
            toast(batch ? '已移入回收站 ' + result.succeeded.length + ' 项' :
                '已移入回收站 “' + options.fileName + '”', 'success');
        }).catch(function(error) {
            setDeleteConfirmBusy(false);
            if (deleteConfirmOverlay.classList.contains('open')) {
                document.getElementById('deleteConfirmTitle').textContent = '移入回收站未全部完成';
                document.getElementById('deleteConfirmMessage').textContent = error.message;
                deleteConfirmSubmit.hidden = true;
                deleteConfirmCancel.textContent = '关闭';
                deleteConfirmCancel.focus();
            }
            toast(error.message, 'error');
        }).finally(function() {
            var remaining = paths.filter(function(p) { return succeededPaths.indexOf(p) === -1; });
            if (remaining.length) setRecyclePending(remaining, false);
            else {
                var button = document.getElementById('batchDeleteButton');
                if (button) {
                    button.classList.remove('is-recycling');
                    button.textContent = '批量移入回收站';
                    button.disabled = selectedPaths().length === 0;
                }
            }
            recycleInProgress = false;
        });
    });
}

function deleteItem(event, quotedPath, fileName) {
    event.stopPropagation();
    event.preventDefault();
    var trigger = event.currentTarget;
    var moreMenu = trigger.closest('.more-menu');
    if (moreMenu) trigger = moreMenu.querySelector('.more-btn') || trigger;
    recyclePaths([decodeURIComponent(quotedPath)], {
        title: '将此项目移入回收站？',
        message: '“' + fileName + '”将移入服务器电脑的回收站。',
        confirmText: '移入回收站',
        fileName: fileName,
        trigger: trigger
    }, false);
}
window.deleteItem = deleteItem;


/* ========== 打包下载 / 文件管理 / 批量 ========== */

// 小工具：POST 表单并返回 Promise，供站内弹窗展示加载态和内联报错
function postFormRequest(url, params) {
    return new Promise(function(resolve, reject) {
        var xhr = new XMLHttpRequest();
        xhr.open('POST', url, true);
        xhr.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
        xhr.onload = function() {
            var data = {};
            try { data = JSON.parse(xhr.responseText || '{}'); } catch (e) {}
            if (xhr.status === 200) {
                resolve(data);
            } else {
                reject(new Error((data && data.error) || '操作失败，请重试'));
            }
        };
        xhr.onerror = function() { reject(new Error('网络连接中断，请重试')); };
        var body = Object.keys(params).map(function(k) {
            return encodeURIComponent(k) + '=' + encodeURIComponent(params[k]);
        }).join('&');
        xhr.send(body);
    });
}

// 小工具：POST 表单，成功 toast + 刷新，失败 toast 报错。
var actionBusy = false;
function postAndReload(url, params, okMsg) {
    if (actionBusy) { toast('正在处理上一项操作，请稍候', 'info'); return Promise.reject(new Error('busy')); }
    actionBusy = true;
    return postFormRequest(url, params).then(function(data) {
        toast(okMsg, 'success');
        setTimeout(function() { window.location.reload(); }, 450);
        return data;
    }).catch(function(err) {
        actionBusy = false;
        toast('操作失败：' + (err && err.message ? err.message : '请重试'), 'error');
        throw err;
    });
}

// 打包下载：单次安全解码并沿用浏览器原生流式下载（避免二次解码 % 报错及大压缩包吃满内存）
function downloadZip(quotedPath) {
    var p;
    try { p = decodeURIComponent(quotedPath); }
    catch (err) { p = String(quotedPath || ''); }
    var url = '/api/download_zip?path=' + encodeURIComponent(p);
    if (window.toast) toast('正在开始打包下载…', 'info');
    var a = document.createElement('a');
    a.href = url;
    a.rel = 'noopener';
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    a.remove();
    return Promise.resolve(true);
}
window.downloadZip = downloadZip;

// 重命名：统一使用站内输入弹窗（自动选中主干名、防重提交、失败保留输入、准确回焦到可见触发按钮）
function renameItem(quotedPath, oldName, opener) {
    var p = decodeURIComponent(quotedPath);
    if (!window.JmvModal) return;
    JmvModal.prompt({
        title: '重命名',
        description: '请输入新的名称',
        defaultValue: oldName,
        placeholder: '输入新名称',
        confirmText: '保存名称',
        busyText: '正在重命名…',
        selectStem: true,
        opener: opener,
        validate: function(val) {
            if (!val) return '名称不能为空';
            if (/[\\/]/.test(val)) return '名称中不能包含斜杠 / 或 \\';
            return '';
        },
        onConfirm: function(newName) {
            if (newName === oldName) return true;
            return postFormRequest('/api/rename', { path: p, new_name: newName }).then(function() {
                toast('已重命名为 “' + newName + '”', 'success');
                setTimeout(function() { window.location.reload(); }, 450);
                return true;
            });
        }
    });
}
window.renameItem = renameItem;

// 移动到其它目录：弹浮层列出可移入的目标（当前目录下的子文件夹 + 上级目录），
// 目标从页面已渲染的目录项收集（纯前端，不发额外请求），点选即 POST /api/move。
var moveSrcPath = null;   // 待移动项的解码后绝对路径
var moveBusy = false;
var moveOpener = null;
function moveItem(quotedPath, name, options) {
    options = options || {};
    moveSrcPath = decodeURIComponent(quotedPath);
    moveBusy = false;
    moveOpener = (options.opener && options.opener.isConnected) ? options.opener : document.activeElement;
    document.getElementById('moveSub').textContent = '把 “' + name + '” 移动到：';

    // 收集目标目录：当前目录下的子文件夹（排除自身），来自已渲染的列表项
    var targets = Array.isArray(options.targets) ? options.targets.slice() : [];
    if (!Array.isArray(options.targets)) {
        document.querySelectorAll('.list-view .file-item[data-type="dir"]').forEach(function(item) {
            var a = item.querySelector('a.file-link');
            if (!a) return;
            var p = decodeURIComponent(a.getAttribute('path') || '');
            var nm = a.getAttribute('dirname') || a.textContent.trim();
            if (p && p !== moveSrcPath) targets.push({ path: p, name: nm });
        });
    }
    // 加“上级目录”作为目标（移出当前目录）
    var cur = options.currentPath || getCurPath();
    var defaultPath = browserConfig.defaultPath.replace(/\\/g, '/');
    var curNorm = cur.replace(/\/+$/, '');
    var defNorm = defaultPath.replace(/\/+$/, '');
    var parent = curNorm.replace(/\/[^\/]+$/, '') || '/';
    if (parent && parent !== curNorm && curNorm !== defNorm) {
        targets.unshift({ path: parent, name: '.. 上级目录 (' + parent + ')', isParent: true });
    }

    var list = document.getElementById('moveList');
    list.innerHTML = '';
    if (!targets.length) {
        list.innerHTML = '<div class="move-empty">当前目录没有可移入的子文件夹</div>';
    } else {
        targets.forEach(function(t) {
            var row = document.createElement('button');
            row.type = 'button';
            row.className = 'move-target';
            row.innerHTML = icon('folder') + '<span class="mt-name"></span>';
            row.querySelector('.mt-name').textContent = t.name;
            row.onclick = function() { doMove(t.path, row); };
            list.appendChild(row);
        });
    }
    var footer = document.querySelector('#moveOverlay .move-footer');
    var statusEl = document.getElementById('moveStatus');
    if (statusEl) statusEl.remove();
    var cancelBtn = footer && footer.querySelector('button');
    if (cancelBtn) cancelBtn.disabled = false;
    var overlay = document.getElementById('moveOverlay');
    overlay.classList.add('open');
    var firstTarget = list.querySelector('.move-target') || cancelBtn;
    if (firstTarget) firstTarget.focus({ preventScroll: true });
}
function doMove(dstDir, triggerBtn) {
    if (moveBusy) return;
    moveBusy = true;
    var overlay = document.getElementById('moveOverlay');
    var buttons = overlay.querySelectorAll('button');
    buttons.forEach(function(b) { b.disabled = true; });
    var footer = overlay.querySelector('.move-footer');
    var statusEl = document.getElementById('moveStatus');
    if (!statusEl && footer) {
        statusEl = document.createElement('span');
        statusEl.id = 'moveStatus';
        statusEl.className = 'move-status';
        footer.insertBefore(statusEl, footer.firstChild);
    }
    if (statusEl) statusEl.textContent = '正在移动…';
    postFormRequest('/api/move', { src: moveSrcPath, dst_dir: dstDir }).then(function() {
        moveBusy = false;
        closeMove();
        toast('已移动到目标目录', 'success');
        setTimeout(function() { window.location.reload(); }, 450);
    }).catch(function(err) {
        moveBusy = false;
        buttons.forEach(function(b) { b.disabled = false; });
        if (statusEl) statusEl.textContent = '';
        toast('移动失败：' + (err && err.message ? err.message : '请重试'), 'error');
        if (triggerBtn && triggerBtn.focus) triggerBtn.focus({ preventScroll: true });
    });
}
function closeMove() {
    if (moveBusy) return;
    var overlay = document.getElementById('moveOverlay');
    if (!overlay || !overlay.classList.contains('open')) return;
    overlay.classList.remove('open');
    if (moveOpener && moveOpener.isConnected && moveOpener.focus) moveOpener.focus({ preventScroll: true });
    moveOpener = null;
}
// 点遮罩空白处关闭
document.getElementById('moveOverlay').addEventListener('click', function(e) {
    if (e.target === this) closeMove();
});
document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') closeMove();
});
window.moveItem = moveItem;
window.closeMove = closeMove;

function closeAllMoreMenus() {
    document.querySelectorAll('.more-menu.open').forEach(function(m) {
        m.classList.remove('open', 'open-up');
        var btn = m.querySelector('.more-btn');
        if (btn) btn.setAttribute('aria-expanded', 'false');
        var card = m.closest('.card-item');
        if (card) card.classList.remove('has-open-menu');
    });
}

// 更多操作下拉：点击切换本行/卡片菜单，同时探测视口底部防裁切；点选项/外部/Esc 收起。
function toggleMoreMenu(e, btn) {
    e.stopPropagation();
    var menu = btn.closest('.more-menu');
    var isOpen = menu.classList.contains('open');
    closeAllMoreMenus();
    if (!isOpen) {
        if (typeof window.closeOtherBrowserMenus === 'function') window.closeOtherBrowserMenus('more');
        var rect = btn.getBoundingClientRect();
        var dropdown = menu.querySelector('.more-dropdown');
        var estimatedHeight = dropdown ? Math.max(dropdown.scrollHeight, 180) : 200;
        var spaceBelow = window.innerHeight - rect.bottom - 16;
        if (spaceBelow < estimatedHeight && rect.top > estimatedHeight) {
            menu.classList.add('open-up');
        }
        menu.classList.add('open');
        btn.setAttribute('aria-expanded', 'true');
        var card = menu.closest('.card-item');
        if (card) card.classList.add('has-open-menu');
    }
}
window.toggleMoreMenu = toggleMoreMenu;
// 委派处理“更多操作”下拉项（通过 data-* 传参，彻底避免文件名含引号导致的语法断裂或 XSS，并保留可见 .more-btn 作为回焦锚点）
document.addEventListener('click', function(e) {
    var pendingBtn = e.target.closest('[data-pending-backfill]');
    if (pendingBtn) {
        e.preventDefault();
        e.stopPropagation();
        backfillItemMetadata(
            pendingBtn.dataset.path || '',
            pendingBtn.dataset.name || '',
            pendingBtn.dataset.jmId || '',
            pendingBtn
        );
        return;
    }
    var moreItem = e.target.closest('.more-item');
    if (moreItem) {
        var action = moreItem.dataset.moreAction;
        var menu = moreItem.closest('.more-menu');
        var openerBtn = menu ? menu.querySelector('.more-btn') : null;
        if (action) {
            e.preventDefault();
            e.stopPropagation();
            closeAllMoreMenus();
            var path = moreItem.dataset.path || '';
            var managePath = moreItem.dataset.managePath || '';
            var name = moreItem.dataset.name || '';
            if (action === 'download') downloadZip(path);
            else if (action === 'archive-forget') forgetArchivePassword(moreItem.dataset.archivePath || '');
            else if (action === 'backfill-meta') backfillItemMetadata(path, name, moreItem.dataset.jmId || '', openerBtn);
            else if (action === 'rename') renameItem(managePath, name, openerBtn);
            else if (action === 'move') moveItem(managePath, name, { opener: openerBtn });
            else if (action === 'reveal') openDir(path);
            else if (action === 'delete') {
                deleteItem({
                    stopPropagation: function() {},
                    preventDefault: function() {},
                    currentTarget: openerBtn || moreItem
                }, managePath, name);
            }
            return;
        }
        closeAllMoreMenus();
        return;
    }
    if (!e.target.closest('.more-menu')) {
        closeAllMoreMenus();
    }
});
document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') closeAllMoreMenus();
});

// 单目录在线补写/更新漫画信息
function backfillItemMetadata(quotedPath, name, defaultJmId, openerBtn) {
    if (!window.JmvModal) return;
    var decodedPath = '';
    try { decodedPath = decodeURIComponent(quotedPath || ''); } catch (e) { decodedPath = quotedPath || ''; }
    JmvModal.prompt({
        title: '补全 / 更新漫画信息',
        description: '为「' + name + '」在线获取漫画信息并保存为 meta_jm.yml',
        icon: 'search',
        defaultValue: defaultJmId || '',
        placeholder: '输入 JM 本子/章节纯数字 ID（例如 422866）',
        confirmText: '获取并保存',
        busyText: '正在获取漫画信息…',
        opener: openerBtn,
        validate: function(val) {
            var cleaned = String(val || '').trim().replace(/^jm/i, '');
            if (!cleaned) return '请输入 JM ID';
            if (!/^\d+$/.test(cleaned)) return 'JM ID 应为纯数字（可带 JM 前缀）';
            return '';
        },
        onConfirm: function(val) {
            var cleaned = String(val || '').trim().replace(/^jm/i, '');
            return fetch('/api/metadata/backfill', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ path: decodedPath, jm_id: cleaned, overwrite: true })
            })
            .then(function(r) {
                return r.json().catch(function() { return {}; }).then(function(d) {
                    return { ok: r.ok, data: d };
                });
            })
            .then(function(res) {
                if (!res.ok || res.data.status !== 'ok') {
                    throw new Error((res.data && res.data.error) || '补全漫画信息失败');
                }
                if (typeof toast === 'function') toast('已保存漫画信息：JM' + res.data.jm_id, 'success');
                setTimeout(function() { window.location.reload(); }, 450);
            });
        }
    });
}
window.backfillItemMetadata = backfillItemMetadata;

// 批量扫描并补全当前目录及子目录的漫画信息
function openBatchBackfillModal(openerBtn) {
    var targetPath = getCurPath();
    if (!targetPath) return;
    var existing = document.getElementById('batchBackfillDialog');
    if (existing) existing.remove();

    var opener = (openerBtn && openerBtn.isConnected) ? openerBtn : document.activeElement;
    var dialog = document.createElement('dialog');
    dialog.id = 'batchBackfillDialog';
    dialog.className = 'jmv-dialog-overlay batch-backfill-dialog';

    var card = document.createElement('div');
    card.className = 'jmv-dialog-card';

    var head = document.createElement('div');
    head.className = 'jmv-dialog-head';
    var titles = document.createElement('div');
    titles.style.minWidth = '0';
    var titleEl = document.createElement('h3');
    titleEl.className = 'jmv-dialog-title';
    titleEl.textContent = '批量补全漫画信息';
    var descEl = document.createElement('p');
    descEl.className = 'jmv-dialog-desc';
    descEl.textContent = '自动扫描当前目录及子目录中带 JM 编号但缺少信息的漫画文件夹';
    titles.appendChild(titleEl);
    titles.appendChild(descEl);
    head.appendChild(titles);
    card.appendChild(head);

    var statusEl = document.createElement('div');
    statusEl.className = 'batch-backfill-status';
    statusEl.setAttribute('role', 'status');
    statusEl.setAttribute('aria-live', 'polite');
    statusEl.textContent = '正在扫描目录…';
    card.appendChild(statusEl);

    var previewList = document.createElement('ul');
    previewList.className = 'batch-backfill-list';
    previewList.hidden = true;
    card.appendChild(previewList);

    var noIdBox = document.createElement('div');
    noIdBox.className = 'batch-backfill-noid';
    noIdBox.hidden = true;
    card.appendChild(noIdBox);

    var errorEl = document.createElement('div');
    errorEl.className = 'jmv-dialog-error';
    errorEl.hidden = true;
    card.appendChild(errorEl);

    var actions = document.createElement('div');
    actions.className = 'jmv-dialog-actions';
    var cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'btn btn-outline';
    cancelBtn.textContent = '关闭';
    var startBtn = document.createElement('button');
    startBtn.type = 'button';
    startBtn.className = 'btn btn-primary';
    startBtn.textContent = '开始补全';
    startBtn.disabled = true;
    actions.appendChild(cancelBtn);
    actions.appendChild(startBtn);
    card.appendChild(actions);

    dialog.appendChild(card);
    document.body.appendChild(dialog);
    if (typeof dialog.showModal === 'function') dialog.showModal();
    requestAnimationFrame(function() {
        requestAnimationFrame(function() { dialog.classList.add('open'); });
    });

    var closed = false;
    var busy = false;
    function closeDialog() {
        if (closed || busy) return;
        closed = true;
        dialog.classList.remove('open');
        setTimeout(function() {
            if (dialog.open && typeof dialog.close === 'function') dialog.close();
            dialog.remove();
            if (opener && opener.isConnected && opener.focus) opener.focus({ preventScroll: true });
        }, 120);
    }

    cancelBtn.addEventListener('click', closeDialog);
    dialog.addEventListener('cancel', function(e) {
        e.preventDefault();
        closeDialog();
    });
    dialog.addEventListener('click', function(e) {
        if (e.target === dialog) closeDialog();
    });

    function baseName(p) {
        var s = String(p || '').replace(/[\\/]+$/, '');
        var idx = Math.max(s.lastIndexOf('/'), s.lastIndexOf('\\'));
        return idx >= 0 ? s.slice(idx + 1) : s;
    }

    function renderNoIdDirs(data) {
        var list = (Array.isArray(data && data.no_id_dirs) && data.no_id_dirs.length)
            ? data.no_id_dirs
            : (Array.isArray(data && data.skipped_no_id) ? data.skipped_no_id : []);
        if (!list.length) {
            noIdBox.innerHTML = '';
            noIdBox.hidden = true;
            return;
        }
        var names = list.map(function (entry) {
            var raw = typeof entry === 'string' ? entry : (entry && entry.path) || '';
            return raw.indexOf('/') === -1 && raw.indexOf('\\') === -1 ? raw : baseName(raw);
        }).filter(Boolean);
        if (!names.length) {
            noIdBox.hidden = true;
            return;
        }
        noIdBox.innerHTML = '';
        var label = document.createElement('strong');
        label.textContent = '未识别到编号的目录：';
        noIdBox.appendChild(label);
        var shown = names.slice(0, 12).join('、');
        if (names.length > 12) shown += ' 等共 ' + names.length + ' 个';
        noIdBox.appendChild(document.createTextNode(shown));
        noIdBox.hidden = false;
    }

    fetch('/api/metadata/backfill', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: targetPath, recursive: true, dry_run: true })
    })
    .then(function(r) {
        return r.json().catch(function() { return {}; }).then(function(d) {
            return { ok: r.ok, data: d };
        });
    })
    .then(function(res) {
        if (closed) return;
        if (!res.ok || res.data.status !== 'ok') {
            throw new Error((res.data && res.data.error) || '扫描目录失败');
        }
        var total = Number(res.data.total_dirs) || 0;
        var planned = Array.isArray(res.data.planned) ? res.data.planned : [];
        var exists = Array.isArray(res.data.skipped_exists) ? res.data.skipped_exists : [];
        var noId = (Array.isArray(res.data.no_id_dirs) && res.data.no_id_dirs.length)
            ? res.data.no_id_dirs
            : (Array.isArray(res.data.skipped_no_id) ? res.data.skipped_no_id : []);
        var parts = [
            '扫描 ' + total + ' 个目录',
            '发现 ' + planned.length + ' 个可补全',
            exists.length + ' 个已有信息'
        ];
        if (noId.length > 0) parts.push(noId.length + ' 个未识别到编号');
        statusEl.innerHTML = '';
        parts.forEach(function(part, idx) {
            if (idx > 0) statusEl.appendChild(document.createTextNode('，'));
            var span = document.createElement('span');
            span.className = 'batch-backfill-stat';
            span.textContent = part;
            statusEl.appendChild(span);
        });
        renderNoIdDirs(res.data);

        if (planned.length > 0) {
            previewList.innerHTML = '';
            planned.slice(0, 8).forEach(function(item) {
                var li = document.createElement('li');
                var nameSpan = document.createElement('span');
                nameSpan.className = 'batch-backfill-item-name';
                nameSpan.textContent = baseName(item.path);
                var idSpan = document.createElement('span');
                idSpan.className = 'batch-backfill-item-id';
                idSpan.textContent = 'JM' + item.jm_id;
                li.appendChild(nameSpan);
                li.appendChild(idSpan);
                previewList.appendChild(li);
            });
            if (planned.length > 8) {
                var moreLi = document.createElement('li');
                moreLi.className = 'batch-backfill-more';
                moreLi.textContent = '…以及其余 ' + (planned.length - 8) + ' 个目录';
                previewList.appendChild(moreLi);
            }
            previewList.hidden = false;
            startBtn.disabled = false;
            startBtn.focus({ preventScroll: true });
        } else {
            cancelBtn.focus({ preventScroll: true });
        }
    })
    .catch(function(err) {
        if (closed) return;
        statusEl.textContent = '无法完成目录扫描';
        errorEl.textContent = (err && err.message) || '扫描目录失败';
        errorEl.hidden = false;
        cancelBtn.focus({ preventScroll: true });
    });

    startBtn.addEventListener('click', function() {
        if (busy || startBtn.disabled) return;
        busy = true;
        startBtn.disabled = true;
        cancelBtn.disabled = true;
        startBtn.textContent = '正在补全…';
        errorEl.hidden = true;
        statusEl.textContent = '正在在线获取并保存漫画信息，请稍候…';

        fetch('/api/metadata/backfill', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: targetPath, recursive: true, dry_run: false })
        })
        .then(function(r) {
            return r.json().catch(function() { return {}; }).then(function(d) {
                return { ok: r.ok, data: d };
            });
        })
        .then(function(res) {
            busy = false;
            cancelBtn.disabled = false;
            if (!res.ok || res.data.status !== 'ok') {
                throw new Error((res.data && res.data.error) || '批量补全失败');
            }
            var okCount = (res.data.succeeded || []).length;
            var failCount = (res.data.failed || []).length;
            var existsCount = (res.data.skipped_exists || []).length;
            var summary = '补全完成：成功 ' + okCount + ' 个';
            if (existsCount > 0) summary += '，已有 ' + existsCount + ' 个';
            if (failCount > 0) summary += '，失败 ' + failCount + ' 个';
            statusEl.textContent = summary;
            renderNoIdDirs(res.data);
            startBtn.hidden = true;
            if (typeof toast === 'function') {
                toast(summary, failCount > 0 && okCount === 0 ? 'error' : 'success');
            }
            if (okCount > 0) {
                setTimeout(function() { window.location.reload(); }, 600);
            }
        })
        .catch(function(err) {
            busy = false;
            cancelBtn.disabled = false;
            startBtn.disabled = false;
            startBtn.textContent = '重试补全';
            errorEl.textContent = (err && err.message) || '批量补全失败';
            errorEl.hidden = false;
        });
    });
}
window.openBatchBackfillModal = openBatchBackfillModal;

// 新建文件夹：统一使用站内输入弹窗
function createFolder() {
    if (!window.JmvModal) return;
    JmvModal.prompt({
        title: '新建文件夹',
        description: '将在当前目录中创建文件夹',
        icon: 'folderPlus',
        defaultValue: '新建文件夹',
        placeholder: '输入文件夹名称',
        confirmText: '创建',
        busyText: '正在创建…',
        validate: function(val) {
            if (!val) return '文件夹名称不能为空';
            if (/[\\/]/.test(val)) return '名称中不能包含斜杠 / 或 \\';
            return '';
        },
        onConfirm: function(name) {
            return postFormRequest('/api/mkdir', { parent: getCurPath(), name: name }).then(function() {
                toast('已创建 “' + name + '”', 'success');
                setTimeout(function() { window.location.reload(); }, 450);
                return true;
            });
        }
    });
}
window.createFolder = createFolder;

// 多选模式：切换复选框显示 + 批量操作栏
var selectMode = false;
function isFileItemAction(target) {
    return Boolean(target.closest('a, button, input, select, textarea, label, .col-resizer, .more-menu'));
}

function toggleFileItemSelection(item) {
    var checkbox = item.querySelector('.row-select');
    if (!checkbox) return;
    checkbox.checked = !checkbox.checked;
    checkbox.dispatchEvent(new Event('change', { bubbles: true }));
}

/* ========== 站内元数据原始文件预览弹窗 ========== */
var KNOWN_METADATA_FILES = {
    'meta_jm.yml': 'YAML',
    'meta_jm.json': 'JSON',
    'metadata.json': 'JSON',
    'comicinfo.xml': 'XML',
    'metadata.opf': 'OPF'
};

function isMetadataFilename(name) {
    var clean = String(name || '').trim().toLowerCase();
    return Object.prototype.hasOwnProperty.call(KNOWN_METADATA_FILES, clean);
}
window.isMetadataFilename = isMetadataFilename;

function openMetadataPreview(filePath, filename, openerBtn) {
    if (!filePath) return;
    var existing = document.getElementById('metaRawPreviewDialog');
    if (existing) existing.remove();

    var opener = (openerBtn && openerBtn.isConnected) ? openerBtn : document.activeElement;
    var displayName = filename || String(filePath).split(/[\\/]/).pop() || '元数据文件';
    var fmtLabel = KNOWN_METADATA_FILES[displayName.toLowerCase()] || 'TEXT';

    var dialog = document.createElement('dialog');
    dialog.id = 'metaRawPreviewDialog';
    dialog.className = 'jmv-dialog-overlay meta-raw-dialog';

    var card = document.createElement('div');
    card.className = 'jmv-dialog-card meta-raw-card';

    var head = document.createElement('div');
    head.className = 'jmv-dialog-head meta-raw-head';
    var titleWrap = document.createElement('div');
    titleWrap.className = 'meta-raw-title-wrap';
    var titleEl = document.createElement('h3');
    titleEl.className = 'jmv-dialog-title';
    titleEl.textContent = displayName;
    var fmtBadge = document.createElement('span');
    fmtBadge.className = 'meta-fmt-tag';
    fmtBadge.textContent = fmtLabel;
    titleWrap.appendChild(titleEl);
    titleWrap.appendChild(fmtBadge);

    var closeIconBtn = document.createElement('button');
    closeIconBtn.type = 'button';
    closeIconBtn.className = 'btn btn-ghost btn-icon meta-raw-close';
    closeIconBtn.setAttribute('aria-label', '关闭元数据预览');
    closeIconBtn.innerHTML = '&times;';
    head.appendChild(titleWrap);
    head.appendChild(closeIconBtn);
    card.appendChild(head);

    var body = document.createElement('div');
    body.className = 'meta-raw-body';
    var statusEl = document.createElement('div');
    statusEl.className = 'meta-raw-status';
    statusEl.textContent = '正在加载元数据内容…';
    var preEl = document.createElement('pre');
    preEl.className = 'meta-raw-pre';
    preEl.hidden = true;
    var codeEl = document.createElement('code');
    preEl.appendChild(codeEl);
    body.appendChild(statusEl);
    body.appendChild(preEl);
    card.appendChild(body);

    var actions = document.createElement('div');
    actions.className = 'jmv-dialog-actions meta-raw-actions';
    var copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'btn btn-outline';
    copyBtn.textContent = '复制内容';
    copyBtn.disabled = true;
    var downloadLink = document.createElement('a');
    downloadLink.className = 'btn btn-outline';
    downloadLink.textContent = '下载原文件';
    downloadLink.href = '/view_file?path=' + encodeURIComponent(filePath);
    downloadLink.setAttribute('download', displayName);
    var closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'btn btn-primary';
    closeBtn.textContent = '关闭';
    actions.appendChild(copyBtn);
    actions.appendChild(downloadLink);
    actions.appendChild(closeBtn);
    card.appendChild(actions);

    dialog.appendChild(card);
    document.body.appendChild(dialog);
    if (typeof dialog.showModal === 'function') dialog.showModal();
    requestAnimationFrame(function () {
        requestAnimationFrame(function () { dialog.classList.add('open'); });
    });

    var closed = false;
    var rawText = '';
    function closeDialog() {
        if (closed) return;
        closed = true;
        dialog.classList.remove('open');
        setTimeout(function () {
            if (dialog.open && typeof dialog.close === 'function') dialog.close();
            dialog.remove();
            if (opener && opener.isConnected && opener.focus) opener.focus({ preventScroll: true });
        }, 120);
    }

    closeIconBtn.addEventListener('click', closeDialog);
    closeBtn.addEventListener('click', closeDialog);
    dialog.addEventListener('cancel', function (e) {
        e.preventDefault();
        closeDialog();
    });
    dialog.addEventListener('click', function (e) {
        if (e.target === dialog) closeDialog();
    });

    copyBtn.addEventListener('click', function () {
        if (!rawText) return;
        var done = function (ok) {
            if (typeof toast === 'function') {
                toast(ok ? '已复制元数据内容' : '复制失败，请手动选中复制', ok ? 'success' : 'error');
            }
        };
        if (typeof window.jmvCopyText === 'function') {
            Promise.resolve(window.jmvCopyText(rawText)).then(done).catch(function () { done(false); });
        } else if (navigator.clipboard && window.isSecureContext) {
            navigator.clipboard.writeText(rawText).then(function () { done(true); }).catch(function () { done(false); });
        } else {
            done(false);
        }
    });

    fetch('/api/metadata/raw?path=' + encodeURIComponent(filePath), {
        headers: { 'Accept': 'application/json' }
    })
    .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) {
            return { ok: r.ok, status: r.status, data: d };
        });
    })
    .then(function (res) {
        if (closed) return;
        if (!res.ok || typeof res.data.content !== 'string') {
            throw new Error((res.data && res.data.error) || ('读取元数据失败（' + res.status + '）'));
        }
        if (res.data.filename) {
            titleEl.textContent = res.data.filename;
            downloadLink.setAttribute('download', res.data.filename);
        }
        if (res.data.format) {
            fmtBadge.textContent = String(res.data.format).toUpperCase();
        }
        if (res.data.download_url) {
            downloadLink.href = res.data.download_url;
        }
        var content = res.data.content;
        if ((res.data.format === 'json' || displayName.toLowerCase().endsWith('.json')) && content.trim()) {
            try { content = JSON.stringify(JSON.parse(content), null, 2); } catch (e) {}
        }
        rawText = content;
        codeEl.textContent = content;
        statusEl.hidden = true;
        preEl.hidden = false;
        copyBtn.disabled = false;
        closeBtn.focus({ preventScroll: true });
    })
    .catch(function (err) {
        if (closed) return;
        statusEl.className = 'jmv-dialog-error';
        statusEl.textContent = (err && err.message) || '读取元数据文件失败';
        closeBtn.focus({ preventScroll: true });
    });
}
window.openMetadataPreview = openMetadataPreview;

function extractFileItemPath(item, linkEl) {
    var attrPath = linkEl && linkEl.getAttribute('path');
    if (attrPath) {
        try { return decodeURIComponent(attrPath); } catch (e) { return attrPath; }
    }
    var cb = item && item.querySelector('.row-select');
    if (cb && cb.dataset.path) {
        try { return decodeURIComponent(cb.dataset.path); } catch (e) { return cb.dataset.path; }
    }
    if (linkEl && linkEl.href) {
        try {
            var u = new URL(linkEl.href, window.location.origin);
            var qp = u.searchParams.get('path');
            if (qp) return qp;
        } catch (e) {}
    }
    var name = (item && item.dataset.name) || (linkEl && linkEl.getAttribute('dirname')) || '';
    var base = typeof getCurPath === 'function' ? getCurPath() : '';
    return base && name ? (base.replace(/[\\/]+$/, '') + '/' + name) : name;
}

document.addEventListener('click', function (e) {
    if (selectMode) return;
    var link = e.target.closest('.file-item[data-type="file"] a.file-link, .card-item[data-type="file"] a.card-name-link');
    if (!link) return;
    var item = link.closest('.file-item');
    var name = (item && item.dataset.name) || link.getAttribute('dirname') || link.textContent.trim();
    if (!isMetadataFilename(name) && !(item && item.dataset.itemKind === 'metadata')) return;
    e.preventDefault();
    e.stopPropagation();
    openMetadataPreview(extractFileItemPath(item, link), name, link);
});

function handleFileItemClick(event, item) {
    if (isFileItemAction(event.target)) return;
    if (selectMode) {
        event.preventDefault();
        toggleFileItemSelection(item);
        return;
    }
    if (item.dataset.archiveLocked === '1') {
        event.preventDefault();
        event.stopPropagation();
        var lockedPath = item.dataset.archivePath || extractFileItemPath(item, item.querySelector('.card-name-link, .file-link'));
        var lockedName = item.dataset.archiveName || item.dataset.name || '';
        openArchiveUnlockModal({
            archivePath: lockedPath,
            archiveName: lockedName,
            onUnlocked: function () { changeDir(lockedPath); }
        });
        return;
    }
    if (item.dataset.type === 'file' && (item.dataset.itemKind === 'metadata' || isMetadataFilename(item.dataset.name))) {
        event.preventDefault();
        var metaLink = item.querySelector('.card-name-link, .file-link');
        openMetadataPreview(extractFileItemPath(item, metaLink), item.dataset.name, item);
        return;
    }
    if (item.classList.contains('card-item')) {
        var cardLink = item.querySelector('.card-name-link');
        if (cardLink) cardLink.click();
        return;
    }
    if (window.getSelection && String(window.getSelection()).trim()) return;
    var rowLink = item.querySelector('.file-link');
    if (rowLink) rowLink.click();
}
window.handleFileItemClick = handleFileItemClick;

function toggleSelectMode() {
    selectMode = !selectMode;
    if (window.JmvColumnView && window.JmvColumnView.isActive()) {
        window.JmvColumnView.setBatchMode(selectMode);
    } else {
        document.querySelectorAll('.row-select').forEach(function(cb) {
            cb.style.display = selectMode ? 'inline-block' : 'none';
            if (!selectMode) {
                cb.checked = false;
                var item = cb.closest('.file-item');
                if (item) item.classList.remove('is-selected');
            }
        });
    }
    var bar = document.getElementById('batchBar');
    if (bar) {
        bar.classList.toggle('open', selectMode);
        bar.setAttribute('aria-hidden', String(!selectMode));
    }
    var btn = document.getElementById('selectModeBtn');
    if (btn) {
        btn.setAttribute('aria-pressed', String(selectMode));
    }
    updateBatchCount();
}
window.toggleSelectMode = toggleSelectMode;

function isItemVisible(item) {
    if (!item) return true;
    if (item.style && item.style.display === 'none') return false;
    if (item.classList && item.classList.contains('is-removing')) return false;
    return true;
}

function toggleSelectAll() {
    var selector = batchItemSelector();
    var visiblePathSet = Object.create(null);
    var visibleCount = 0;
    var checkedVisibleCount = 0;
    document.querySelectorAll(selector).forEach(function(item) {
        if (!isItemVisible(item)) return;
        var cb = item.querySelector('.row-select');
        if (!cb || !cb.dataset.path) return;
        visiblePathSet[cb.dataset.path] = true;
        visibleCount++;
        if (cb.checked) checkedVisibleCount++;
    });
    var targetChecked = !(visibleCount > 0 && checkedVisibleCount === visibleCount);
    batchCheckboxes(false).forEach(function(cb) {
        var encoded = cb.dataset.path;
        var item = cb.closest('.file-item, .column-choice');
        if (visiblePathSet[encoded]) {
            cb.checked = targetChecked;
            if (item) item.classList.toggle('is-selected', targetChecked);
        } else if (cb.checked) {
            cb.checked = false;
            if (item) item.classList.remove('is-selected');
        }
    });
    updateBatchCount();
}
window.toggleSelectAll = toggleSelectAll;

function syncCheckboxPair(encodedPath, checked) {
    document.querySelectorAll('.row-select').forEach(function(cb) {
        if (cb.dataset.path !== encodedPath) return;
        cb.checked = checked;
        var item = cb.closest('.file-item');
        if (item) item.classList.toggle('is-selected', checked);
    });
}

function selectedPaths() {
    var out = [];
    batchCheckboxes(true).forEach(function(cb) {
        var item = cb.closest ? cb.closest('.file-item, .column-choice') : null;
        if (item && ((item.style && item.style.display === 'none') || (item.classList && item.classList.contains('is-removing')))) return;
        var path = decodeURIComponent(cb.dataset.path);
        if (out.indexOf(path) === -1) out.push(path);
    });
    return out;
}

function batchItemSelector() {
    var app = document.getElementById('app');
    if (app.classList.contains('column-mode')) return '.finder-column.is-active .column-choice';
    return app.classList.contains('grid-mode') ? '.grid-view .file-item' : '.list-view .file-item';
}

function batchCheckboxes(checkedOnly) {
    var selector = checkedOnly ? '.row-select:checked' : '.row-select';
    if (document.getElementById('app').classList.contains('column-mode')) {
        selector = '.finder-column.is-active ' + selector;
    }
    return document.querySelectorAll(selector);
}

var lastBatchCount = -1;
function updateBatchCount() {
    var n = selectedPaths().length;
    var el = document.getElementById('batchCount');
    if (el) {
        el.textContent = '已选 ' + n + ' 项';
        if (lastBatchCount >= 0 && lastBatchCount !== n && typeof setTimeout === 'function') {
            el.classList.add('is-bumped');
            setTimeout(function() { el.classList.remove('is-bumped'); }, 170);
        }
    }
    lastBatchCount = n;
    var dlBtn = document.getElementById('batchDownloadButton');
    var delBtn = document.getElementById('batchDeleteButton');
    var busy = delBtn && delBtn.classList.contains('is-recycling');
    if (dlBtn) dlBtn.disabled = n === 0;
    if (delBtn && !busy) delBtn.disabled = n === 0;
    var allBtn = document.getElementById('batchSelectAll');
    if (allBtn) {
        var totalVisible = 0;
        document.querySelectorAll(batchItemSelector()).forEach(function(item) {
            if (item.style && item.style.display === 'none') return;
            if (item.classList && item.classList.contains('is-removing')) return;
            totalVisible++;
        });
        allBtn.textContent = (totalVisible > 0 && n >= totalVisible) ? '取消全选' : '全选';
    }
}
document.addEventListener('change', function(e) {
    if (e.target && e.target.classList.contains('row-select')) {
        var choice = e.target.closest('.column-choice');
        if (choice) choice.classList.toggle('is-selected', e.target.checked);
        else syncCheckboxPair(e.target.dataset.path, e.target.checked);
        updateBatchCount();
    }
});

// 批量删除：复用 /api/batch_delete（换行分隔多路径）
function batchDelete() {
    var paths = selectedPaths();
    if (!paths.length) { toast('请先勾选项目', 'error'); return; }
    recyclePaths(paths, {
        title: '移入回收站 ' + paths.length + ' 个项目？',
        message: '选中的文件和文件夹将移入服务器电脑的回收站。',
        confirmText: '移入回收站 ' + paths.length + ' 项',
        trigger: document.activeElement
    }, true);
}
window.batchDelete = batchDelete;

// 批量下载：按去重可见路径逐个打包含图目录，跳过普通文件并明确提示
function batchDownload() {
    var dirPaths = [];
    var skipped = 0;
    var seen = {};
    batchCheckboxes(true).forEach(function(cb) {
        var item = cb.closest('.file-item, .column-choice');
        if (!isItemVisible(item)) return;
        var encoded = cb.dataset.downloadPath || cb.dataset.path;
        if (!encoded || seen[encoded]) return;
        seen[encoded] = true;
        if (item && item.dataset.type === 'dir') {
            dirPaths.push(encoded);
        } else {
            skipped++;
        }
    });
    if (!dirPaths.length) {
        toast(skipped ? '打包下载仅支持文件夹，已跳过所选文件' : '请先勾选要打包的文件夹', 'error');
        return;
    }
    if (skipped > 0) {
        toast('已跳过 ' + skipped + ' 个非文件夹项目，开始打包 ' + dirPaths.length + ' 个目录', 'info');
    }
    dirPaths.forEach(function(encoded, idx) {
        setTimeout(function() { downloadZip(encoded); }, idx * 280);
    });
}
window.batchDownload = batchDownload;

/* ========== 首页搜索/过滤（名称 + 作者 + 标签 + 编号） ========== */
// 纯前端过滤当前已渲染的 .file-item（列表 + 网格视图），支持空格分词与 作者:/标签:/编号: 及 author:/tag:/id: 前缀；
// 筛选隐藏条目时自动取消其选中态，确保批量操作永远只作用于当前可见条目。
(function () {
    var input = document.getElementById('fileFilter');
    var clearBtn = document.getElementById('filterClear');
    var metaBar = document.getElementById('metaFilterBar');
    var metaToggle = document.getElementById('metaFilterToggle');
    var metaToggleBadge = document.getElementById('metaFilterToggleBadge');
    if (!input) return;

    var desktopFilterPlaceholder = input.getAttribute('placeholder') || '搜索名称，支持 作者: / 标签: / 编号:';
    if (window.matchMedia) {
        var mobilePlaceholderQuery = window.matchMedia('(max-width: 860px)');
        var syncFilterPlaceholder = function () {
            input.setAttribute('placeholder', mobilePlaceholderQuery.matches ? '搜索漫画…' : desktopFilterPlaceholder);
        };
        syncFilterPlaceholder();
        if (typeof mobilePlaceholderQuery.addEventListener === 'function') {
            mobilePlaceholderQuery.addEventListener('change', syncFilterPlaceholder);
        }
    }

    var metaFilterHasItems = false;
    var metaFilterExpanded = false;

    function setMetaFilterExpanded(expanded) {
        metaFilterExpanded = Boolean(expanded && metaFilterHasItems);
        if (metaBar) {
            metaBar.hidden = !metaFilterExpanded;
            metaBar.classList.toggle('is-expanded', metaFilterExpanded);
            metaBar.classList.toggle('is-mobile-expanded', metaFilterExpanded);
        }
        if (metaToggle) {
            metaToggle.setAttribute('aria-expanded', metaFilterExpanded ? 'true' : 'false');
        }
    }

    if (metaToggle) {
        metaToggle.addEventListener('click', function () {
            setMetaFilterExpanded(!metaFilterExpanded);
        });
    }

    function splitFilterTokens(raw) {
        if (typeof window.tokenizeFileQuery === 'function') return window.tokenizeFileQuery(raw);
        return raw ? String(raw).trim().split(/\s+/).filter(Boolean) : [];
    }

    function updateFilterToggleBadge(kw) {
        if (!metaToggle) return;
        var tokens = splitFilterTokens(kw);
        var count = tokens.length;
        metaToggle.classList.toggle('has-active-filter', count > 0);
        if (metaToggleBadge) {
            metaToggleBadge.textContent = count > 0 ? String(count) : '';
            metaToggleBadge.hidden = count === 0;
        }
    }

    function updateEmptyStates(kw, visibleList, visibleGrid) {
        ['List', 'Grid'].forEach(function(view) {
            var hasItems = Boolean(document.querySelector(view === 'List' ? '.list-view .file-item' : '.grid-view .file-item'));
            var empty = document.getElementById('filterEmpty' + view);
            var visible = view === 'List' ? visibleList : visibleGrid;
            if (!empty) return;
            empty.textContent = hasItems ? '没有匹配的文件或文件夹' : '当前目录没有文件或文件夹';
            empty.style.display = (!hasItems || (kw !== '' && visible === 0)) ? 'block' : 'none';
        });
    }

    function normalizeFilterToken(token) {
        if (typeof window.parseFileQueryToken === 'function') {
            return window.parseFileQueryToken(token).canonical;
        }
        var clean = String(token || '').trim().toLowerCase().replace(/：/g, ':');
        var m = /^(author|tag|id|作者|标签|编号):(.*)$/.exec(clean);
        if (!m) return 'text:' + clean;
        var kind = m[1];
        if (kind === 'author' || kind === '作者') return 'author:' + m[2];
        if (kind === 'tag' || kind === '标签') return 'tag:' + m[2];
        if (kind === 'id' || kind === '编号') return 'id:' + m[2].replace(/^jm/, '');
        return 'text:' + clean;
    }

    function serializeFilterToken(kind, val) {
        if (typeof window.formatFilterToken === 'function') {
            return window.formatFilterToken(kind, val);
        }
        return (kind === 'author' ? '作者:' : '标签:') + String(val || '').trim();
    }

    function syncActiveMetaChips(kw) {
        var normTokens = splitFilterTokens(kw).map(normalizeFilterToken);
        document.querySelectorAll('button.meta-chip[data-meta-filter]').forEach(function (btn) {
            var kind = btn.dataset.metaKind || 'tag';
            var val = String(btn.dataset.metaFilter || '').trim().toLowerCase();
            var canonical = (kind === 'author' ? 'author:' : 'tag:') + val;
            var active = kw !== '' && (
                kw === val ||
                normTokens.indexOf(canonical) !== -1
            );
            btn.classList.toggle('is-active', active);
            btn.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
    }

    function renderMetaFilterBar(filesOverride) {
        if (!metaBar) return;
        var authorCounts = Object.create(null);
        var tagCounts = Object.create(null);
        if (Array.isArray(filesOverride)) {
            filesOverride.forEach(function (file) {
                var meta = file && file.meta;
                if (!meta) return;
                (meta.authors || []).forEach(function (s) {
                    var v = String(s || '').trim();
                    if (v) authorCounts[v] = (authorCounts[v] || 0) + 1;
                });
                (meta.tags || []).forEach(function (s) {
                    var v = String(s || '').trim();
                    if (v) tagCounts[v] = (tagCounts[v] || 0) + 1;
                });
            });
        } else {
            document.querySelectorAll('.list-view .file-item').forEach(function (item) {
                String(item.dataset.metaAuthors || '').split(',').forEach(function (s) {
                    var v = s.trim();
                    if (v) authorCounts[v] = (authorCounts[v] || 0) + 1;
                });
                String(item.dataset.metaTags || '').split(',').forEach(function (s) {
                    var v = s.trim();
                    if (v) tagCounts[v] = (tagCounts[v] || 0) + 1;
                });
            });
        }

        var topAuthors = Object.keys(authorCounts).sort(function (a, b) {
            return authorCounts[b] - authorCounts[a] || a.localeCompare(b);
        }).slice(0, 6);
        var topTags = Object.keys(tagCounts).sort(function (a, b) {
            return tagCounts[b] - tagCounts[a] || a.localeCompare(b);
        }).slice(0, 10);

        if (!topAuthors.length && !topTags.length) {
            metaFilterHasItems = false;
            metaBar.innerHTML = '';
            setMetaFilterExpanded(false);
            if (metaToggle) metaToggle.hidden = true;
            return;
        }

        metaFilterHasItems = true;
        metaBar.innerHTML = '';
        var addGroup = function (label, items, kind) {
            if (!items.length) return;
            var lbl = document.createElement('span');
            lbl.className = 'meta-filter-label';
            lbl.textContent = label;
            metaBar.appendChild(lbl);
            items.forEach(function (text) {
                var btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'meta-chip ' + (kind === 'author' ? 'meta-chip-author' : 'meta-chip-tag');
                btn.dataset.metaFilter = text;
                btn.dataset.metaKind = kind;
                btn.setAttribute('aria-pressed', 'false');
                btn.textContent = text;
                metaBar.appendChild(btn);
            });
        };
        addGroup('作者:', topAuthors, 'author');
        addGroup('标签:', topTags, 'tag');

        var clearFilterBtn = document.createElement('button');
        clearFilterBtn.type = 'button';
        clearFilterBtn.className = 'meta-filter-clear';
        clearFilterBtn.id = 'metaFilterClear';
        clearFilterBtn.textContent = '清除筛选';
        clearFilterBtn.hidden = input.value.trim() === '';
        clearFilterBtn.addEventListener('click', function () {
            input.value = '';
            input.dispatchEvent(new Event('input'));
        });
        metaBar.appendChild(clearFilterBtn);
        if (metaToggle) metaToggle.hidden = false;
        var hasActiveKw = input.value.trim() !== '';
        setMetaFilterExpanded(metaFilterExpanded || hasActiveKw);
        syncActiveMetaChips(input.value.trim().toLowerCase());
        updateFilterToggleBadge(input.value.trim().toLowerCase());
    }
    window.syncMetaFilterBar = renderMetaFilterBar;

    function applyFilter(isInitial) {
        var kw = input.value.trim().toLowerCase();
        if (clearBtn) clearBtn.hidden = input.value.length === 0;
        var metaClear = document.getElementById('metaFilterClear');
        if (metaClear) metaClear.hidden = kw === '';
        syncActiveMetaChips(kw);
        updateFilterToggleBadge(kw);

        if (isInitial && kw === '') {
            var listCount = document.querySelectorAll('.list-view .file-item').length;
            var gridCount = document.querySelectorAll('.grid-view .file-item').length;
            updateEmptyStates('', listCount, gridCount);
            return;
        }
        var visibleList = 0, visibleGrid = 0;
        var selectionChanged = false;
        document.querySelectorAll('.file-item').forEach(function (item) {
            var data = item.dataset;
            var match = matchesFileQuery(kw, data.name, data.metaTitle, data.metaAuthors, data.metaTags, data.metaId);
            var nextDisplay = match ? '' : 'none';
            if (item.style.display !== nextDisplay) item.style.display = nextDisplay;
            if (!match) {
                var cb = item.querySelector('.row-select');
                if (cb && cb.checked) {
                    cb.checked = false;
                    item.classList.remove('is-selected');
                    selectionChanged = true;
                }
            } else {
                if (item.classList.contains('card-item')) visibleGrid++;
                else visibleList++;
            }
        });
        updateEmptyStates(kw, visibleList, visibleGrid);
        if (selectionChanged || document.body.classList.contains('select-mode')) {
            updateBatchCount();
        }
    }

    function closeDanglingQuote(token) {
        var src = String(token || '');
        var inQuotes = false;
        var trailingEscape = false;
        for (var i = 0; i < src.length; i++) {
            var ch = src[i];
            if (ch === '\\' && inQuotes) {
                if (i + 1 < src.length) {
                    i += 1;
                } else {
                    trailingEscape = true;
                }
                continue;
            }
            if (ch === '"') {
                inQuotes = !inQuotes;
            }
        }
        if (!inQuotes) return src;
        return trailingEscape ? (src + '\\"') : (src + '"');
    }

    function toggleAdditiveMetaToken(kind, val) {
        var cleanVal = String(val || '').trim();
        if (!cleanVal) return;
        var formatted = serializeFilterToken(kind, cleanVal);
        var targetCanonical = normalizeFilterToken(formatted);
        var rawTokens = splitFilterTokens(input.value);
        var found = false;
        var nextTokens = [];
        rawTokens.forEach(function (tok) {
            if (normalizeFilterToken(tok) === targetCanonical) {
                found = true;
            } else {
                nextTokens.push(tok);
            }
        });
        if (!found) {
            if (nextTokens.length > 0) {
                nextTokens[nextTokens.length - 1] = closeDanglingQuote(nextTokens[nextTokens.length - 1]);
            }
            nextTokens.push(formatted);
        }
        input.value = nextTokens.join(' ');
        input.dispatchEvent(new Event('input'));
    }
    window.toggleAdditiveMetaToken = toggleAdditiveMetaToken;

    document.addEventListener('click', function (e) {
        var chip = e.target.closest('button.meta-chip[data-meta-filter]');
        if (!chip) return;
        e.preventDefault();
        e.stopPropagation();
        var kind = chip.dataset.metaKind || 'tag';
        var val = String(chip.dataset.metaFilter || '').trim();
        if (!val) return;
        toggleAdditiveMetaToken(kind, val);
    }, true);

    input.addEventListener('input', function() { applyFilter(false); });
    input.addEventListener('keydown', function(e) {
        if (e.key === 'Escape' && input.value) {
            e.preventDefault();
            input.value = '';
            input.dispatchEvent(new Event('input'));
        }
    });
    if (clearBtn) {
        clearBtn.addEventListener('click', function() {
            input.value = '';
            input.dispatchEvent(new Event('input'));
            input.focus({ preventScroll: true });
        });
    }
    var initialUrlQuery = '';
    try {
        initialUrlQuery = (new URLSearchParams(window.location.search).get('q') || '').trim();
    } catch (e) {}
    if (initialUrlQuery && !input.value.trim()) {
        input.value = initialUrlQuery;
    }
    renderMetaFilterBar();
    applyFilter(!input.value.trim());
})();

/* ========== 当前目录漫画元数据卡片 ========== */
(function () {
    var card = document.getElementById('dirMetaCard');
    var cfgEl = document.getElementById('currentDirMetaConfig');
    if (!card) return;

    var initialCfg = { path: '', canJmView: false, dirImageCount: 0, metadata: null };
    try {
        if (cfgEl) initialCfg = Object.assign(initialCfg, JSON.parse(cfgEl.textContent || '{}'));
    } catch (e) {}

    function formatPageBadge(pageCount, dirImageCount) {
        var total = Number(pageCount) || 0;
        var local = Number(dirImageCount) || 0;
        if (!total) return local > 0 ? { text: '本目录 ' + local + ' 张', isWarn: false } : null;
        if (local > 0 && local < total) {
            return { text: '疑似缺页 · 本目录 ' + local + ' 张 / 全书 ' + total + ' 页', isWarn: true };
        }
        if (local > 0 && local > total) {
            return { text: '全书 ' + total + ' 页 · 本目录 ' + local + ' 张', isWarn: false };
        }
        return { text: total + ' 页', isWarn: false };
    }

    function mk(tag, cls, text) {
        var node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined && text !== null) node.textContent = String(text);
        return node;
    }

    function dirBasename(p) {
        var clean = String(p || '').replace(/[\\/]+$/, '');
        var idx = Math.max(clean.lastIndexOf('/'), clean.lastIndexOf('\\'));
        return idx >= 0 ? clean.slice(idx + 1) : clean;
    }

    function renderDirMetaCard(meta, dirPath, canJmView, dirImageCount) {
        if (meta === undefined) {
            meta = initialCfg.metadata;
            dirPath = initialCfg.path;
            canJmView = initialCfg.canJmView;
            dirImageCount = initialCfg.dirImageCount;
        }
        if (!meta) {
            card.innerHTML = '';
            card.hidden = true;
            return;
        }

        var targetPath = dirPath || initialCfg.path || '';
        var folderName = dirBasename(targetPath) || meta.name || '当前目录';
        card.innerHTML = '';

        var head = mk('div', 'dir-meta-head');
        var heading = mk('div', 'dir-meta-heading');
        heading.appendChild(mk('h2', 'dir-meta-title', meta.name || folderName));

        var badges = mk('div', 'dir-meta-badges');
        if (meta.album_id) badges.appendChild(mk('span', 'dir-meta-badge is-brand', 'JM' + meta.album_id));
        if (meta.filename) badges.appendChild(mk('span', 'dir-meta-badge', meta.filename));
        var pageBadge = formatPageBadge(meta.page_count, dirImageCount);
        if (pageBadge && pageBadge.text) {
            badges.appendChild(mk('span', pageBadge.isWarn ? 'dir-meta-badge is-warn' : 'dir-meta-badge', pageBadge.text));
        }
        var episodeCount = Math.max((meta.episodes && meta.episodes.length) || 0, Number(meta.episode_count || 0));
        if (episodeCount > 1) {
            badges.appendChild(mk('span', 'dir-meta-badge', '共 ' + episodeCount + ' 话'));
        }
        heading.appendChild(badges);
        head.appendChild(heading);

        var actions = mk('div', 'dir-meta-actions');
        if (canJmView && targetPath) {
            var readBtn = mk('button', 'btn btn-primary btn-sm', '开始看本');
            readBtn.type = 'button';
            readBtn.addEventListener('click', function () {
                if (typeof openJmView === 'function') openJmView(encodeURIComponent(targetPath), 'dir');
            });
            actions.appendChild(readBtn);
        }
        if (meta.source_url) {
            var sourceLink = mk('a', 'btn btn-outline btn-sm', '禁漫原页 ↗');
            sourceLink.href = meta.source_url;
            sourceLink.target = '_blank';
            sourceLink.rel = 'noopener noreferrer';
            actions.appendChild(sourceLink);
        }
        if (targetPath) {
            var updateBtn = mk('button', 'btn btn-outline btn-sm', '更新漫画信息');
            updateBtn.type = 'button';
            updateBtn.addEventListener('click', function () {
                var prefill = (meta.photo && meta.photo.photo_id) || meta.album_id || '';
                if (typeof backfillItemMetadata === 'function') {
                    backfillItemMetadata(encodeURIComponent(targetPath), folderName, prefill, updateBtn);
                }
            });
            actions.appendChild(updateBtn);
        }
        head.appendChild(actions);
        card.appendChild(head);

        var facts = [];
        if (meta.pub_date && meta.pub_date !== '0') facts.push(['发布', meta.pub_date]);
        if (meta.update_date && meta.update_date !== '0') facts.push(['更新', meta.update_date]);
        if (meta.stats && meta.stats.likes) facts.push(['喜欢', meta.stats.likes]);
        if (meta.stats && meta.stats.views) facts.push(['观看', meta.stats.views]);
        if (meta.stats && typeof meta.stats.comment_count === 'number' && meta.stats.comment_count > 0) {
            facts.push(['评论', String(meta.stats.comment_count)]);
        }
        if (facts.length) {
            var factsRow = mk('div', 'dir-meta-facts');
            facts.forEach(function (pair) {
                var item = mk('span', 'dir-meta-fact', pair[0] + ':');
                item.appendChild(mk('strong', '', pair[1]));
                factsRow.appendChild(item);
            });
            card.appendChild(factsRow);
        }

        var normPath = function (p) {
            return String(p || '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();
        };
        var isRootShelf = Boolean(window.browserConfig && window.browserConfig.defaultPath &&
            normPath(targetPath) === normPath(window.browserConfig.defaultPath));
        var groups = mk('div', 'dir-meta-groups');
        var addGroup = function (label, list, chipClass, filterKind) {
            if (!list || !list.length) return;
            var row = mk('div', 'dir-meta-group');
            row.appendChild(mk('span', 'dir-meta-group-label', label));
            list.forEach(function (val) {
                if (filterKind) {
                    var queryToken = typeof window.formatFilterToken === 'function'
                        ? window.formatFilterToken(filterKind, val)
                        : ((filterKind === 'author' ? '作者:' : '标签:') + val);
                    var link = mk('a', 'meta-chip meta-chip-link ' + (chipClass || ''), val);
                    link.href = '/?home=1&q=' + encodeURIComponent(queryToken);
                    link.title = '按' + label + '筛选: ' + val;
                    link.dataset.metaKind = filterKind;
                    link.dataset.metaFilter = val;
                    if (isRootShelf && typeof window.toggleAdditiveMetaToken === 'function') {
                        link.addEventListener('click', function (ev) {
                            ev.preventDefault();
                            window.toggleAdditiveMetaToken(filterKind, val);
                        });
                    }
                    row.appendChild(link);
                } else {
                    row.appendChild(mk('span', 'meta-chip ' + (chipClass || ''), val));
                }
            });
            groups.appendChild(row);
        };
        addGroup('作者', meta.authors, 'meta-chip-author', 'author');
        addGroup('作品', meta.works, '', '');
        addGroup('角色', meta.actors, '', '');
        addGroup('标签', meta.tags, 'meta-chip-tag', 'tag');
        if (groups.childNodes.length) card.appendChild(groups);

        if (meta.photo && meta.photo.photo_id) {
            var ch = mk('div', 'dir-meta-chapter', '当前章节：');
            var chLabel = '第 ' + (meta.photo.index || 1) + ' 话' +
                (meta.photo.title ? (' · ' + meta.photo.title) : '') +
                ' (JM' + meta.photo.photo_id + ')';
            ch.appendChild(mk('strong', '', chLabel));
            card.appendChild(ch);
        }

        if (meta.description) {
            card.appendChild(mk('p', 'dir-meta-desc', meta.description));
        }

        card.hidden = false;
    }

    window.syncDirMetaCard = renderDirMetaCard;
    renderDirMetaCard();
})();

/* ========== 最近浏览历史 ========== */
function getRecent() {
    try {
        var v = JSON.parse(localStorage.getItem(RECENT_KEY));
        return Array.isArray(v) ? v : [];
    } catch (e) { return []; }
}

function recentPathKey(path) {
    // 只用规范化的键去重，回到目录时仍用原始路径。保留 POSIX 路径大小写。
    if (/^(?:[a-z]:[\\/]|\\\\)/i.test(path)) path = path.replace(/\\/g, '/').toLowerCase();
    return path.replace(/\/+$/, '') || '/';
}

function pushRecent(path) {
    if (!path || window.jmvRestoringDirectory) return;
    var seen = new Set();
    var list = [path].concat(getRecent()).filter(function (item) {
        if (!item || typeof item !== 'string') return false;
        var key = recentPathKey(item);
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
    });
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, RECENT_MAX))); } catch (e) {}
}

function renderRecent() {
    var box = document.getElementById('recentList');
    var list = getRecent();
    box.innerHTML = '';
    if (list.length === 0) {
        box.innerHTML = '<div class="recent-empty">还没有浏览记录</div>';
        return;
    }
    list.forEach(function (p) {
        var a = document.createElement('a');
        a.className = 'recent-entry';
        a.href = 'javascript:';
        a.title = p;

        var iconSpan = document.createElement('span');
        iconSpan.className = 'recent-entry-icon';
        iconSpan.innerHTML = (typeof icon === 'function' && icon('folder')) ? icon('folder') : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" style="width:15px;height:15px;"><path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.93a2 2 0 0 1-1.66-.9l-.82-1.2A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13c0 1.1.9 2 2 2Z"/></svg>';

        var textSpan = document.createElement('span');
        textSpan.className = 'recent-entry-text';
        textSpan.textContent = p;

        a.appendChild(iconSpan);
        a.appendChild(textSpan);

        a.addEventListener('click', function () {
            closeRecentPanel(false);
            changeDir(p);
        });
        box.appendChild(a);
    });
}

function closeRecentPanel(restoreFocus) {
    var panel = document.getElementById('recentPanel');
    var btn = document.getElementById('recentBtn');
    if (!panel || !panel.classList.contains('open')) return;
    panel.classList.remove('open');
    panel.setAttribute('aria-hidden', 'true');
    if (btn) {
        btn.setAttribute('aria-expanded', 'false');
        if (restoreFocus) btn.focus({ preventScroll: true });
    }
}

function toggleRecent(event) {
    if (event) event.stopPropagation();
    var panel = document.getElementById('recentPanel');
    var btn = document.getElementById('recentBtn');
    if (panel.classList.contains('open')) {
        closeRecentPanel(false);
    } else {
        closeOtherBrowserMenus('recent');
        renderRecent();
        panel.scrollTop = 0;
        panel.classList.add('open');
        panel.setAttribute('aria-hidden', 'false');
        if (btn) btn.setAttribute('aria-expanded', 'true');
    }
}
window.toggleRecent = toggleRecent;

// 目录栏一次只展开一个面板。触发对话框前先把焦点交还给可见的入口。
var activeBrowserMenu = null;
function closeBrowserMore(restoreFocus) {
    if (!activeBrowserMenu) return;
    var menu = activeBrowserMenu;
    activeBrowserMenu = null;
    menu.panel.hidden = true;
    menu.button.setAttribute('aria-expanded', 'false');
    if (restoreFocus) menu.button.focus({ preventScroll: true });
}

function closeOtherBrowserMenus(except) {
    if (except !== 'recent') closeRecentPanel(false);
    if (except !== 'browserMore') closeBrowserMore(false);
    if (except !== 'mobileTools' && typeof closeMobileToolsPanel === 'function') closeMobileToolsPanel(false);
    if (except !== 'mobileView' && typeof closeMobileViewPanel === 'function') closeMobileViewPanel(false);
    if (except !== 'sort' && typeof window.closeSortMenu === 'function') window.closeSortMenu(false);
    if (except !== 'more') closeAllMoreMenus();
}
window.closeOtherBrowserMenus = closeOtherBrowserMenus;

document.querySelectorAll('.browser-more').forEach(function (root) {
    var button = root.querySelector('.toolbar-menu-btn');
    var panel = document.getElementById(button.getAttribute('aria-controls'));
    function openMenu() {
        closeOtherBrowserMenus('browserMore');
        closeBrowserMore(false);
        activeBrowserMenu = { root: root, button: button, panel: panel };
        panel.hidden = false;
        panel.scrollTop = 0;
        button.setAttribute('aria-expanded', 'true');
    }
    button.addEventListener('click', function () {
        if (panel.hidden) openMenu();
        else closeBrowserMore(false);
    });
    panel.addEventListener('click', function (event) {
        if (event.target.closest('button, a')) closeBrowserMore(true);
    }, true);
    root.addEventListener('keydown', function (event) {
        if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
        event.preventDefault();
        if (panel.hidden) openMenu();
        var entries = Array.from(panel.querySelectorAll('button, a'));
        var index = entries.indexOf(document.activeElement);
        if (event.key === 'ArrowDown') index = (index + 1) % entries.length;
        else index = index <= 0 ? entries.length - 1 : index - 1;
        entries[index].focus();
    });
});
function dismissDirectoryPanels(event) {
    if (!event.target.closest('.recent-wrap')) closeRecentPanel(false);
    if (activeBrowserMenu && !activeBrowserMenu.root.contains(event.target)) closeBrowserMore(false);
    if (typeof closeMobileToolsPanel === 'function' && !event.target.closest('#mobileToolsWrap')) closeMobileToolsPanel(false);
    if (typeof closeMobileViewPanel === 'function' && !event.target.closest('#mobileViewWrap')) closeMobileViewPanel(false);
    if (typeof window.closeSortMenu === 'function' && !event.target.closest('#sortMenuWrap')) window.closeSortMenu(false);
}
document.addEventListener('click', dismissDirectoryPanels);
document.addEventListener('focusin', dismissDirectoryPanels);
document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    closeRecentPanel(true);
    closeBrowserMore(true);
    if (typeof closeMobileToolsPanel === 'function') closeMobileToolsPanel(true);
    if (typeof closeMobileViewPanel === 'function') closeMobileViewPanel(true);
    if (typeof window.closeSortMenu === 'function') window.closeSortMenu(true);
});

// 移动端顶栏「⋯ 更多」与行内视图切换浮层
var mobileToolsBtn = document.getElementById('mobileToolsBtn');
var mobileToolsPanel = document.getElementById('mobileToolsPanel');
var mobileViewBtn = document.getElementById('mobileViewBtn');
var mobileViewPanel = document.getElementById('mobileViewPanel');

function syncMobileThemeMenuItem() {
    var ico = document.getElementById('mobileMenuThemeIco');
    var label = document.getElementById('mobileMenuThemeLabel');
    var isDark = document.documentElement.getAttribute('data-theme') === 'dark';
    if (ico && typeof icon === 'function') ico.innerHTML = icon(isDark ? 'sun' : 'moon');
    if (label) label.textContent = isDark ? '切换浅色模式' : '切换深色模式';
}

function renderMobileRecent() {
    var section = document.getElementById('mobileRecentSection');
    var box = document.getElementById('mobileRecentList');
    if (!section || !box) return;
    var cur = recentPathKey(getCurPath());
    var list = getRecent().filter(function (p) { return recentPathKey(p) !== cur; }).slice(0, 4);
    box.innerHTML = '';
    if (!list.length) {
        section.hidden = true;
        return;
    }
    section.hidden = false;
    list.forEach(function (p) {
        var a = document.createElement('a');
        a.className = 'recent-entry';
        a.href = 'javascript:';
        a.title = p;
        var iconSpan = document.createElement('span');
        iconSpan.className = 'recent-entry-icon';
        iconSpan.innerHTML = (typeof icon === 'function' && icon('folder')) ? icon('folder') : '';
        var textSpan = document.createElement('span');
        textSpan.className = 'recent-entry-text';
        textSpan.textContent = p;
        a.appendChild(iconSpan);
        a.appendChild(textSpan);
        a.addEventListener('click', function () {
            closeMobileToolsPanel(false);
            changeDir(p);
        });
        box.appendChild(a);
    });
}

function closeMobileToolsPanel(restoreFocus) {
    if (!mobileToolsPanel || mobileToolsPanel.hidden) return;
    mobileToolsPanel.hidden = true;
    if (mobileToolsBtn) {
        mobileToolsBtn.setAttribute('aria-expanded', 'false');
        if (restoreFocus) mobileToolsBtn.focus({ preventScroll: true });
    }
}

function closeMobileViewPanel(restoreFocus) {
    if (!mobileViewPanel || mobileViewPanel.hidden) return;
    mobileViewPanel.hidden = true;
    if (mobileViewBtn) {
        mobileViewBtn.setAttribute('aria-expanded', 'false');
        if (restoreFocus) mobileViewBtn.focus({ preventScroll: true });
    }
}

function syncMobileViewControls(mode) {
    var targetMode = mode || (document.getElementById('app').classList.contains('column-mode') ? 'column'
        : document.getElementById('app').classList.contains('grid-mode') ? 'grid' : 'list');
    var iconEl = document.getElementById('mobileViewBtnIco');
    var iconName = targetMode === 'grid' ? 'grid' : targetMode === 'column' ? 'columns' : 'list';
    if (iconEl && typeof icon === 'function') iconEl.innerHTML = icon(iconName);
    if (mobileViewPanel) {
        mobileViewPanel.querySelectorAll('[data-mobile-view]').forEach(function (btn) {
            btn.setAttribute('aria-checked', btn.dataset.mobileView === targetMode ? 'true' : 'false');
        });
        var isColumn = targetMode === 'column';
        var divEl = document.getElementById('mobileColumnOpsDivider');
        var opsEl = document.getElementById('mobileColumnOpsBtn');
        if (divEl) divEl.hidden = !isColumn;
        if (opsEl) opsEl.hidden = !isColumn;
    }
}

if (mobileToolsBtn && mobileToolsPanel) {
    syncMobileThemeMenuItem();
    if (typeof MutationObserver === 'function') {
        new MutationObserver(syncMobileThemeMenuItem).observe(document.documentElement, {
            attributes: true,
            attributeFilter: ['data-theme']
        });
    }
    mobileToolsBtn.addEventListener('click', function (e) {
        e.stopPropagation();
        var willOpen = mobileToolsPanel.hidden;
        closeOtherBrowserMenus('mobileTools');
        if (willOpen) {
            renderMobileRecent();
            syncMobileThemeMenuItem();
            var selectMenuBtn = document.getElementById('mobileSelectMenuBtn');
            if (selectMenuBtn) selectMenuBtn.classList.toggle('is-active', !!selectMode);
            mobileToolsPanel.hidden = false;
            mobileToolsPanel.scrollTop = 0;
            mobileToolsBtn.setAttribute('aria-expanded', 'true');
        } else {
            closeMobileToolsPanel(false);
        }
    });
    var mobileBlindboxBtn = document.getElementById('mobileBlindboxBtn');
    if (mobileBlindboxBtn) {
        mobileBlindboxBtn.addEventListener('click', function () {
            closeMobileToolsPanel(false);
            var trigger = document.getElementById('blindboxCurrent');
            if (trigger) trigger.click();
        });
    }
    var mobileMenuThemeBtn = document.getElementById('mobileMenuThemeBtn');
    if (mobileMenuThemeBtn) {
        mobileMenuThemeBtn.addEventListener('click', function () {
            if (typeof window.toggleTheme === 'function') window.toggleTheme();
            syncMobileThemeMenuItem();
            closeMobileToolsPanel(false);
        });
    }
    mobileToolsPanel.addEventListener('click', function (e) {
        if (e.target.closest('button, a')) closeMobileToolsPanel(false);
    });
}

if (mobileViewBtn && mobileViewPanel) {
    syncMobileViewControls();
    mobileViewBtn.addEventListener('click', function (e) {
        e.stopPropagation();
        var willOpen = mobileViewPanel.hidden;
        closeOtherBrowserMenus('mobileView');
        if (willOpen) {
            syncMobileViewControls();
            mobileViewPanel.hidden = false;
            mobileViewBtn.setAttribute('aria-expanded', 'true');
        } else {
            closeMobileViewPanel(false);
        }
    });
    mobileViewPanel.querySelectorAll('[data-mobile-view]').forEach(function (btn) {
        btn.addEventListener('click', function () {
            var nextView = btn.dataset.mobileView;
            try { localStorage.setItem(VIEW_KEY, nextView); } catch (err) {}
            applyView(nextView);
            closeMobileViewPanel(false);
        });
    });
    var mobileColOpsBtn = document.getElementById('mobileColumnOpsBtn');
    if (mobileColOpsBtn && columnOperationsToggle) {
        mobileColOpsBtn.addEventListener('click', function () {
            columnOperationsToggle.click();
            closeMobileViewPanel(false);
        });
    }
}

// 页面加载即记录当前目录
// 最近目录决定回到哪里。位置只在同一个共享目录、文件夹和视图中复用。
(function rememberBrowserPosition() {
    if (window.jmvRestoringDirectory) return;
    var positionKey = 'jmv-recent-position';
    var app = document.getElementById('app');
    function view() {
        return app.classList.contains('column-mode') ? 'column' : app.classList.contains('grid-mode') ? 'grid' : 'list';
    }
    function scrollHost() {
        return document.querySelector(view() === 'column' ? '.finder-column.is-active .finder-column-list' : '.main > .content');
    }
    function save() {
        var host = scrollHost();
        var path = getCurPath();
        if (!host || getRecent()[0] !== path || !JmvPrefs.get('restoreLastDirectory')) return;
        var position = {root: browserConfig.defaultPath, path: recentPathKey(path), view: view(), top: host.scrollTop};
        try { localStorage.setItem(positionKey, JSON.stringify(position)); } catch (error) { /* 本地存储不可用 */ }
    }
    pushRecent(getCurPath());
    window.addEventListener('pagehide', save);
    window.addEventListener('pageshow', function(event) {
        if (event.persisted) pushRecent(getCurPath());
    });
    document.addEventListener('visibilitychange', function() {
        if (document.hidden) save();
        else pushRecent(getCurPath());
    });

    if (!JmvPrefs.get('restoreLastDirectory') || browserUrl.searchParams.has('home')) return;
    var saved;
    try { saved = JSON.parse(localStorage.getItem(positionKey)); } catch (error) { return; }
    if (!saved || saved.root !== browserConfig.defaultPath || !Number.isFinite(saved.top) || saved.top <= 0 ||
        saved.path !== recentPathKey(getCurPath()) || saved.view !== view()) return;

    // 列表先完成排序，分栏要等当前列加载。用户已开始操作时不再抢回滚动位置。
    var pending = new AbortController();
    ['pointerdown', 'keydown', 'wheel', 'touchstart'].forEach(function(type) {
        window.addEventListener(type, function() { pending.abort(); }, {passive: true, signal: pending.signal});
    });
    document.addEventListener('DOMContentLoaded', function() {
        Promise.resolve(initialViewReady).then(function() {
            if (pending.signal.aborted) return;
            pending.abort();
            var host = scrollHost();
            if (host && saved.view === view() && saved.path === recentPathKey(getCurPath())) host.scrollTop = saved.top;
        });
    }, {once: true, signal: pending.signal});
})();

// 看本入口也记录一次当前目录，并在点击加密压缩包时先弹出解锁弹窗
(function () {
    var _openJmView = window.openJmView;
    if (typeof _openJmView === 'function') {
        window.openJmView = function (quotedPath, fileType) {
            var decoded = '';
            try { decoded = decodeURIComponent(quotedPath || ''); } catch (e) { decoded = quotedPath || ''; }
            var lockedItem = findLockedArchiveItem(decoded);
            if (lockedItem) {
                openArchiveUnlockModal({
                    archivePath: lockedItem.dataset.archivePath || decoded,
                    archiveName: lockedItem.dataset.archiveName || lockedItem.dataset.name || '',
                    onUnlocked: function () {
                        pushRecent(getCurPath());
                        _openJmView.call(window, quotedPath, fileType);
                    }
                });
                return;
            }
            pushRecent(getCurPath());
            return _openJmView.apply(this, arguments);
        };
    }

    // 覆盖返回上级逻辑，支持压缩包内 `::` 虚拟路径逐级回退
    window.goBack = function () {
        if (window.JmvColumnView && window.JmvColumnView.isActive()) {
            window.JmvColumnView.goBack();
            return;
        }
        var cur = getCurPath();
        changeDir(computeArchiveParentPath(cur));
    };
})();

function computeArchiveParentPath(rawPath) {
    var path = String(rawPath || '').replace(/\\/g, '/');
    var sepIdx = path.indexOf('::');
    if (sepIdx !== -1) {
        var archivePart = path.slice(0, sepIdx);
        var innerPart = path.slice(sepIdx + 2).replace(/^\/+|\/+$/g, '');
        if (!innerPart) {
            var lastSlash = archivePart.lastIndexOf('/');
            return lastSlash > 0 ? archivePart.slice(0, lastSlash) : archivePart;
        }
        var innerSlash = innerPart.lastIndexOf('/');
        if (innerSlash > 0) {
            return archivePart + '::' + innerPart.slice(0, innerSlash);
        }
        return archivePart;
    }
    var trimmed = path.replace(/\/+$/, '');
    var idx = trimmed.lastIndexOf('/');
    if (idx > 0) {
        var parent = trimmed.slice(0, idx);
        return /^[a-zA-Z]:$/.test(parent) ? parent + '/' : parent;
    }
    return path + '/..';
}

function normalizeArchiveComparePath(p) {
    return String(p || '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();
}

function findLockedArchiveItem(targetPath) {
    var targetNorm = normalizeArchiveComparePath(targetPath);
    if (!targetNorm) return null;
    var items = document.querySelectorAll('.file-item[data-archive-locked="1"]');
    for (var i = 0; i < items.length; i++) {
        if (normalizeArchiveComparePath(items[i].dataset.archivePath) === targetNorm) {
            return items[i];
        }
    }
    return null;
}

var archiveUnlockState = null;
var archiveUnlockRequestToken = 0;

function closeArchiveUnlockModal() {
    archiveUnlockRequestToken += 1;
    var overlay = document.getElementById('archiveUnlockOverlay');
    var input = document.getElementById('archiveUnlockInput');
    var errEl = document.getElementById('archiveUnlockError');
    var submitBtn = document.getElementById('archiveUnlockSubmit');
    if (input) input.value = '';
    if (errEl) { errEl.textContent = ''; errEl.hidden = true; }
    if (submitBtn) submitBtn.disabled = false;
    if (overlay) {
        overlay.classList.remove('open');
        overlay.setAttribute('aria-hidden', 'true');
    }
    archiveUnlockState = null;
}

function openArchiveUnlockModal(opts) {
    var overlay = document.getElementById('archiveUnlockOverlay');
    var nameEl = document.getElementById('archiveUnlockName');
    var input = document.getElementById('archiveUnlockInput');
    var remember = document.getElementById('archiveUnlockRemember');
    var errEl = document.getElementById('archiveUnlockError');
    var submitBtn = document.getElementById('archiveUnlockSubmit');
    if (!overlay || !input) {
        if (opts && opts.onUnlocked) opts.onUnlocked();
        return;
    }
    var token = ++archiveUnlockRequestToken;
    archiveUnlockState = Object.assign({}, opts || {}, { token: token });
    if (nameEl) nameEl.textContent = archiveUnlockState.archiveName || archiveUnlockState.archivePath || '';
    input.value = '';
    if (remember) remember.checked = true;
    if (errEl) { errEl.textContent = ''; errEl.hidden = true; }
    if (submitBtn) submitBtn.disabled = false;
    overlay.classList.add('open');
    overlay.setAttribute('aria-hidden', 'false');
    setTimeout(function () { input.focus(); }, 30);
}
window.openArchiveUnlockModal = openArchiveUnlockModal;

function submitArchiveUnlock(archivePath, password, remember, errEl, submitBtn, onSuccess, isStale) {
    if (errEl) { errEl.textContent = ''; errEl.hidden = true; }
    if (submitBtn) submitBtn.disabled = true;
    fetch('/api/archive/unlock', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: archivePath, password: password, remember: Boolean(remember) })
    })
    .then(function (resp) {
        return resp.json().catch(function () { return {}; }).then(function (body) {
            return { ok: resp.ok, body: body };
        });
    })
    .then(function (res) {
        if (typeof isStale === 'function' && isStale()) return;
        if (submitBtn) submitBtn.disabled = false;
        if (!res.ok) {
            if (errEl) {
                errEl.textContent = (res.body && res.body.error) || '密码错误，请重试';
                errEl.hidden = false;
            }
            return;
        }
        if (typeof onSuccess === 'function') onSuccess(res.body);
    })
    .catch(function () {
        if (typeof isStale === 'function' && isStale()) return;
        if (submitBtn) submitBtn.disabled = false;
        if (errEl) {
            errEl.textContent = '网络请求失败，请稍后重试';
            errEl.hidden = false;
        }
    });
}

function forgetArchivePassword(archivePath) {
    if (!archivePath) return;
    fetch('/api/archive/forget', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: archivePath })
    })
    .then(function (resp) {
        if (!resp.ok) throw new Error('清除密码失败');
        if (window.JmvToast) window.JmvToast('已清除该压缩包的记忆密码');
        window.location.reload();
    })
    .catch(function (err) {
        if (window.JmvToast) window.JmvToast((err && err.message) || '清除密码失败');
    });
}
window.forgetArchivePassword = forgetArchivePassword;

(function initArchiveUnlockHandlers() {
    // 捕获阶段拦截加密压缩包的链接点击，确保早于 index.js 的 dirLinks 监听
    document.addEventListener('click', function (e) {
        if (selectMode) return;
        var link = e.target.closest('.file-item[data-archive-locked="1"] a.file-link, .card-item[data-archive-locked="1"] a.card-name-link');
        if (!link) return;
        var item = link.closest('.file-item');
        if (!item) return;
        e.preventDefault();
        e.stopPropagation();
        var lockedPath = item.dataset.archivePath || extractFileItemPath(item, link);
        var lockedName = item.dataset.archiveName || item.dataset.name || '';
        openArchiveUnlockModal({
            archivePath: lockedPath,
            archiveName: lockedName,
            onUnlocked: function () { changeDir(lockedPath); }
        });
    }, true);

    var overlay = document.getElementById('archiveUnlockOverlay');
    var form = document.getElementById('archiveUnlockForm');
    var cancelBtn = document.getElementById('archiveUnlockCancel');
    if (cancelBtn) cancelBtn.addEventListener('click', closeArchiveUnlockModal);
    if (overlay) {
        overlay.addEventListener('click', function (e) {
            if (e.target === overlay) closeArchiveUnlockModal();
        });
    }
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && overlay && overlay.classList.contains('open')) {
            closeArchiveUnlockModal();
        }
    });
    if (form) {
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            if (!archiveUnlockState || !archiveUnlockState.archivePath) return;
            var input = document.getElementById('archiveUnlockInput');
            var remember = document.getElementById('archiveUnlockRemember');
            var errEl = document.getElementById('archiveUnlockError');
            var submitBtn = document.getElementById('archiveUnlockSubmit');
            var pwd = input ? input.value : '';
            if (!pwd) return;
            var cb = archiveUnlockState.onUnlocked;
            var reqToken = ++archiveUnlockRequestToken;
            archiveUnlockState.token = reqToken;
            submitArchiveUnlock(archiveUnlockState.archivePath, pwd, remember ? remember.checked : true, errEl, submitBtn, function () {
                closeArchiveUnlockModal();
                if (typeof cb === 'function') cb();
            }, function () {
                return reqToken !== archiveUnlockRequestToken;
            });
        });
    }

    var inlineForm = document.getElementById('archiveInlineUnlockForm');
    if (inlineForm) {
        inlineForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var archivePath = inlineForm.dataset.archivePath || '';
            var input = document.getElementById('archiveInlinePwd');
            var remember = document.getElementById('archiveInlineRemember');
            var errEl = document.getElementById('archiveInlineError');
            var submitBtn = document.getElementById('archiveInlineSubmit');
            if (!archivePath || !input || !input.value) return;
            submitArchiveUnlock(archivePath, input.value, remember ? remember.checked : true, errEl, submitBtn, function () {
                window.location.reload();
            });
        });
    }

    var forgetBtn = document.getElementById('archiveForgetBtn');
    if (forgetBtn) {
        forgetBtn.addEventListener('click', function () {
            forgetArchivePassword(forgetBtn.dataset.archivePath || '');
        });
    }
})();

// 原生首屏图片可能早于 defer 脚本失败；就绪后统一补上有界重试。
document.querySelectorAll('[data-system-thumbnail][data-thumbnail-pending]').forEach(function(img) {
    delete img.dataset.thumbnailPending;
    window.JmvRetrySystemThumbnail(img);
});
