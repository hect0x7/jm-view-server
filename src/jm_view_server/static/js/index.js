/* --- Sorting Logic (支持单文件夹维度记忆，默认修改时间倒序) --- */
const FOLDER_SORT_KEY = 'jmv_folder_sort_prefs';
let currentSort = { column: 'date', direction: 'desc' };

function parseSize(sizeStr) {
    sizeStr = (sizeStr || '').trim();
    if (sizeStr === '<DIR>' || sizeStr === '文件夹') return -1;
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    const parts = sizeStr.split(' ');
    if (parts.length < 2) return 0;
    const val = parseFloat(parts[0]);
    const unit = parts[1].toUpperCase();
    const power = units.indexOf(unit);
    return power > -1 ? val * Math.pow(1024, power) : 0;
}

function getNormalizedFolderKey(path) {
    if (!path) return '';
    return path.replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();
}

function getFolderSortPreference(path) {
    const key = getNormalizedFolderKey(path);
    if (!key) return null;
    try {
        const map = JSON.parse(localStorage.getItem(FOLDER_SORT_KEY) || '{}');
        return map[key] || null;
    } catch (e) {
        return null;
    }
}

function getDefaultSort() {
    if (window.browserConfig && window.browserConfig.defaultSortField && window.browserConfig.defaultSortDir) {
        return {
            column: window.browserConfig.defaultSortField,
            direction: window.browserConfig.defaultSortDir
        };
    }
    try {
        const cfgEl = document.getElementById('browserConfig');
        if (cfgEl) {
            const parsed = JSON.parse(cfgEl.textContent || '{}');
            if (parsed.defaultSortField && parsed.defaultSortDir) {
                return { column: parsed.defaultSortField, direction: parsed.defaultSortDir };
            }
        }
    } catch (e) {}
    return { column: 'date', direction: 'desc' };
}

const SORT_LABELS = {
    'name:asc': '名称 ↑',
    'name:desc': '名称 ↓',
    'type:asc': '类型 ↑',
    'type:desc': '类型 ↓',
    'date:desc': '日期 ↓',
    'date:asc': '日期 ↑',
    'size:desc': '大小 ↓',
    'size:asc': '大小 ↑',
};

const ITEM_KIND_RANK = {
    series_dir: 1,
    comic_dir: 2,
    archive: 3,
    archive_encrypted: 4,
    folder: 5,
    image: 6,
    video: 7,
    metadata: 8,
    file: 9,
};

function syncSortSelectUI(col, direction) {
    const val = col + ':' + direction;
    const btn = document.getElementById('sortMenuBtn');
    const label = document.getElementById('sortMenuLabel');
    const panel = document.getElementById('sortMenuPanel');
    if (btn) btn.dataset.sortValue = val;
    if (label) label.textContent = SORT_LABELS[val] || '日期 ↓';
    if (panel) {
        panel.querySelectorAll('[data-sort-value]').forEach(item => {
            item.setAttribute('aria-checked', item.dataset.sortValue === val ? 'true' : 'false');
        });
    }
}

function closeSortMenu(restoreFocus) {
    const btn = document.getElementById('sortMenuBtn');
    const panel = document.getElementById('sortMenuPanel');
    if (!panel || panel.hidden) return;
    panel.hidden = true;
    if (btn) {
        btn.setAttribute('aria-expanded', 'false');
        if (restoreFocus) btn.focus({ preventScroll: true });
    }
}

function openSortMenu(focusMode) {
    const btn = document.getElementById('sortMenuBtn');
    const panel = document.getElementById('sortMenuPanel');
    if (!btn || !panel) return;
    if (typeof window.closeOtherBrowserMenus === 'function') {
        window.closeOtherBrowserMenus('sort');
    }
    panel.hidden = false;
    btn.setAttribute('aria-expanded', 'true');
    const items = Array.from(panel.querySelectorAll('[data-sort-value]'));
    if (!items.length || !focusMode) return;
    let target = items.find(el => el.getAttribute('aria-checked') === 'true') || items[0];
    if (focusMode === 'first') target = items[0];
    else if (focusMode === 'last') target = items[items.length - 1];
    target.focus({ preventScroll: true });
}

window.syncSortSelectUI = syncSortSelectUI;
window.closeSortMenu = closeSortMenu;
window.openSortMenu = openSortMenu;
window.getFolderSortPreference = getFolderSortPreference;
window.saveFolderSortPreference = saveFolderSortPreference;
window.getCurrentSort = function () {
    return { column: currentSort.column, direction: currentSort.direction };
};

function saveFolderSortPreference(path, sortPref, defaultOverride) {
    const key = getNormalizedFolderKey(path);
    if (!key) return;
    const def = defaultOverride || getDefaultSort();
    try {
        const map = JSON.parse(localStorage.getItem(FOLDER_SORT_KEY) || '{}');
        if (!sortPref || (sortPref.column === def.column && sortPref.direction === def.direction)) {
            // 与目录默认排序一致时清理，节省存储空间
            delete map[key];
        } else {
            map[key] = { column: sortPref.column, direction: sortPref.direction };
        }
        localStorage.setItem(FOLDER_SORT_KEY, JSON.stringify(map));
    } catch (e) {
        console.error('Failed to save folder sort preference', e);
    }
}

function applySort(col, direction, savePref) {
    currentSort.column = col;
    currentSort.direction = direction;

    // 1. 同步表头高亮图标与通用排序选择器
    document.querySelectorAll('.header-col').forEach(el => {
        el.classList.remove('asc', 'desc');
        if (el.dataset.sort === col) {
            el.classList.add(direction);
        }
    });
    syncSortSelectUI(col, direction);

    const comparator = (a, b) => {
        if (col === 'type') {
            const rankA = a.dataset.linkBroken === '1' ? 10 : (ITEM_KIND_RANK[a.dataset.itemKind] || 9);
            const rankB = b.dataset.linkBroken === '1' ? 10 : (ITEM_KIND_RANK[b.dataset.itemKind] || 9);
            if (rankA !== rankB) return direction === 'asc' ? (rankA - rankB) : (rankB - rankA);
            const nameA = a.dataset.name || '';
            const nameB = b.dataset.name || '';
            return nameA.trim().localeCompare(nameB.trim(), undefined, { numeric: true, sensitivity: 'base' });
        }

        // 文件夹始终置顶
        const isDirA = a.dataset.type === 'dir';
        const isDirB = b.dataset.type === 'dir';
        if (isDirA && !isDirB) return -1;
        if (!isDirA && isDirB) return 1;

        if (col === 'name') {
            const nameA = a.dataset.name || (a.querySelector('.file-link') || a.querySelector('.file-name-col') || a.querySelector('.name') || {}).innerText || '';
            const nameB = b.dataset.name || (b.querySelector('.file-link') || b.querySelector('.file-name-col') || b.querySelector('.name') || {}).innerText || '';
            const cmp = nameA.trim().localeCompare(nameB.trim(), undefined, { numeric: true, sensitivity: 'base' });
            return direction === 'asc' ? cmp : -cmp;
        }

        let valA = 0, valB = 0;
        if (col === 'size') {
            const sizeElA = a.querySelector('.size-col');
            const sizeElB = b.querySelector('.size-col');
            valA = parseSize(sizeElA ? (sizeElA.dataset.rawSize || sizeElA.textContent) : '');
            valB = parseSize(sizeElB ? (sizeElB.dataset.rawSize || sizeElB.textContent) : '');
        } else if (col === 'date') {
            const dateElA = a.querySelector('.date-col');
            const dateElB = b.querySelector('.date-col');
            const tA = (dateElA ? (dateElA.dataset.rawDate || dateElA.textContent.trim()) : '').replace(' ', 'T');
            const tB = (dateElB ? (dateElB.dataset.rawDate || dateElB.textContent.trim()) : '').replace(' ', 'T');
            valA = new Date(tA).getTime();
            valB = new Date(tB).getTime();
            if (isNaN(valA)) valA = 0;
            if (isNaN(valB)) valB = 0;
        }

        if (valA < valB) return direction === 'asc' ? -1 : 1;
        if (valA > valB) return direction === 'asc' ? 1 : -1;
        return 0;
    };

    // 2. 排序列表视图
    const listBody = document.querySelector('.file-list-body');
    if (listBody) {
        const rows = Array.from(listBody.querySelectorAll('.file-item'));
        rows.sort(comparator);
        rows.forEach(row => listBody.appendChild(row));
    }

    // 3. 排序网格视图
    const gridView = document.querySelector('.grid-view');
    if (gridView) {
        const cards = Array.from(gridView.querySelectorAll('.card-item'));
        cards.sort(comparator);
        cards.forEach(card => gridView.appendChild(card));
    }

    // 4. 分栏视图联动排序
    if (window.JmvColumnView && window.JmvColumnView.isActive() && typeof window.JmvColumnView.setSort === 'function') {
        window.JmvColumnView.setSort(col, direction, Boolean(savePref));
        return;
    }

    // 5. 单文件夹偏好记忆
    if (savePref) {
        const curPath = getCurPath();
        if (curPath) {
            saveFolderSortPreference(curPath, currentSort);
        }
    }
}

function tokenizeFileQuery(query) {
    const src = String(query || '').trim();
    if (!src) return [];
    const tokens = [];
    let current = '';
    let inQuotes = false;
    for (let i = 0; i < src.length; i++) {
        const ch = src[i];
        if (ch === '\\' && inQuotes && i + 1 < src.length) {
            current += ch + src[++i];
            continue;
        }
        if (ch === '"') {
            inQuotes = !inQuotes;
            current += ch;
            continue;
        }
        if (!inQuotes && /\s/.test(ch)) {
            if (current) {
                tokens.push(current);
                current = '';
            }
            continue;
        }
        current += ch;
    }
    if (current) tokens.push(current);
    return tokens;
}

function unquoteFilterValue(raw) {
    let s = String(raw || '').trim();
    if (s.length >= 2 && s.charAt(0) === '"' && s.charAt(s.length - 1) === '"') {
        s = s.slice(1, -1).replace(/\\(["\\])/g, '$1');
    } else if (s.length >= 1 && s.charAt(0) === '"') {
        s = s.slice(1).replace(/\\(["\\])/g, '$1');
    }
    return s;
}

function parseFileQueryToken(token) {
    const raw = String(token || '').trim();
    const prefixMap = {
        author: 'author', '作者': 'author',
        tag: 'tag', '标签': 'tag',
        id: 'id', '编号': 'id'
    };
    const match = /^(author|tag|id|作者|标签|编号)[:：](.*)$/i.exec(raw);
    if (!match) {
        const val = unquoteFilterValue(raw).toLowerCase();
        return { kind: '', value: val, canonical: 'text:' + val };
    }
    const kind = prefixMap[match[1].toLowerCase()] || '';
    let val = unquoteFilterValue(match[2]).toLowerCase();
    if (kind === 'id') val = val.replace(/^jm/, '');
    return { kind: kind, value: val, canonical: (kind ? kind + ':' : 'text:') + val };
}

function formatFilterToken(kind, val) {
    const cleanVal = String(val || '').trim();
    if (!cleanVal) return '';
    const prefix = kind === 'author' ? '作者:' : (kind === 'tag' ? '标签:' : (kind === 'id' ? '编号:' : ''));
    if (/[\s"\\]/.test(cleanVal)) {
        return prefix + '"' + cleanVal.replace(/\\/g, '\\\\').replace(/"/g, '\\"') + '"';
    }
    return prefix + cleanVal;
}

window.tokenizeFileQuery = tokenizeFileQuery;
window.parseFileQueryToken = parseFileQueryToken;
window.formatFilterToken = formatFilterToken;

function matchesFileQuery(query, name, title, authors, tags, id) {
    if (!query) return true;
    const fields = {
        author: (authors || '').toLowerCase(),
        tag: (tags || '').toLowerCase(),
        id: (id || '').toLowerCase()
    };
    const all = [name, title, authors, tags, id, id && 'jm' + id].join(' ').toLowerCase();
    return tokenizeFileQuery(query).every(function (token) {
        const parsed = parseFileQueryToken(token);
        if (!parsed.kind) return all.includes(parsed.value);
        return fields[parsed.kind].includes(parsed.value);
    });
}

function sortTable(col) {
    let newDir = 'asc';
    if (currentSort.column === col) {
        newDir = currentSort.direction === 'asc' ? 'desc' : 'asc';
    } else {
        newDir = col === 'date' ? 'desc' : 'asc';
    }
    applySort(col, newDir, true);
}

function initFolderSort() {
    const curPath = getCurPath();
    const defaultSort = getDefaultSort();
    const pref = getFolderSortPreference(curPath);
    const target = (pref && pref.column && pref.direction) ? pref : defaultSort;
    applySort(target.column, target.direction, false);

    const sortBtn = document.getElementById('sortMenuBtn');
    const sortPanel = document.getElementById('sortMenuPanel');
    if (sortBtn && sortPanel && !sortBtn.dataset.sortBound) {
        sortBtn.dataset.sortBound = '1';
        const getMenuItems = () => Array.from(sortPanel.querySelectorAll('[data-sort-value]'));
        const selectItem = (item, restoreFocus) => {
            const parts = String((item && item.dataset.sortValue) || '').split(':');
            if (parts.length === 2 && parts[0] && parts[1]) {
                applySort(parts[0], parts[1], true);
            }
            closeSortMenu(restoreFocus);
        };

        sortBtn.addEventListener('click', function (e) {
            e.stopPropagation();
            if (sortPanel.hidden) openSortMenu(false);
            else closeSortMenu(false);
        });

        sortBtn.addEventListener('keydown', function (e) {
            if (e.key === 'ArrowDown') {
                e.preventDefault();
                openSortMenu(sortPanel.hidden ? 'checked' : 'first');
            } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                openSortMenu('last');
            } else if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                if (sortPanel.hidden) openSortMenu('checked');
                else closeSortMenu(true);
            } else if (e.key === 'Escape') {
                closeSortMenu(true);
            }
        });

        sortPanel.addEventListener('click', function (e) {
            const item = e.target.closest('[data-sort-value]');
            if (!item) return;
            e.stopPropagation();
            selectItem(item, false);
        });

        sortPanel.addEventListener('keydown', function (e) {
            const items = getMenuItems();
            if (!items.length) return;
            const idx = items.indexOf(document.activeElement);
            if (e.key === 'ArrowDown') {
                e.preventDefault();
                items[(idx + 1) % items.length].focus({ preventScroll: true });
            } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                items[idx <= 0 ? items.length - 1 : idx - 1].focus({ preventScroll: true });
            } else if (e.key === 'Home') {
                e.preventDefault();
                items[0].focus({ preventScroll: true });
            } else if (e.key === 'End') {
                e.preventDefault();
                items[items.length - 1].focus({ preventScroll: true });
            } else if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                const focused = idx >= 0 ? items[idx] : items[0];
                selectItem(focused, true);
            } else if (e.key === 'Escape') {
                e.preventDefault();
                closeSortMenu(true);
            } else if (e.key === 'Tab') {
                closeSortMenu(false);
            }
        });
    }
}

function openJmView(filename, _fileType) {
    let curPath = getCurPath();
    const viewDir = decodeURIComponent(filename);

    const jmViewForm = document.querySelector('#jmViewForm input[type="submit"]');
    const path = document.querySelector('#jmViewForm input[name="path"]');
    const openFromDir = document.querySelector('#jmViewForm input[name="openFromDir"]');
    path.value = viewDir;
    openFromDir.value = curPath;
    jmViewForm.click();
}

function getCurPath() {
    const el = document.getElementById('currentPathText');
    if (!el) return '';
    return el.getAttribute('data-path') || el.innerText.trim();
}

function goBack() {
    if (window.JmvColumnView && window.JmvColumnView.isActive()) {
        window.JmvColumnView.goBack();
        return;
    }
    let curPath = getCurPath();
    let backPath = curPath + '/..';
    changeDir(backPath);
}

function changeDir(goPath) {
    const pathFormInput = document.querySelector('#pathForm input[type="text"]');
    const SubmitBtn = document.querySelector('#pathForm input[type="submit"]');
    pathFormInput.value = goPath;
    SubmitBtn.click();
}

window.addEventListener('DOMContentLoaded', function () {
    // 初始化并应用单文件夹维度的排序记忆
    initFolderSort();

    const backToTopBtn = document.getElementById('to-top');
    const driverLinks = document.querySelectorAll('.driver-pill');
    const pathFormInput = document.querySelector('#pathForm input[type="text"]');
    const resultSubmitBtn = document.querySelector('#pathForm input[type="submit"]');
    const dirLinks = document.querySelectorAll('.file-item[data-type="dir"] .file-link');

    // 回到顶部：监听真正滚动容器 .content（兼容回退 window）
    const scrollHost = document.querySelector('.content');
    function updateBackToTop() {
        if (!backToTopBtn) return;
        const offset = scrollHost ? scrollHost.scrollTop : window.pageYOffset;
        backToTopBtn.classList.toggle('visible', offset > 300);
    }
    if (scrollHost) scrollHost.addEventListener('scroll', updateBackToTop, { passive: true });
    window.addEventListener('scroll', updateBackToTop, { passive: true });
    updateBackToTop();

    if (backToTopBtn) {
        backToTopBtn.setAttribute('role', 'button');
        backToTopBtn.setAttribute('aria-label', '回到顶部');
        backToTopBtn.setAttribute('title', '回到顶部');
        backToTopBtn.addEventListener('click', function () {
            const behavior = (window.jmvPrefersReducedMotion && window.jmvPrefersReducedMotion()) ? 'auto' : 'smooth';
            if (scrollHost && scrollHost.scrollTop > 0) {
                scrollHost.scrollTo({ top: 0, behavior: behavior });
            } else {
                window.scrollTo({ top: 0, behavior: behavior });
            }
        });
    }

    // Driver Links
    driverLinks.forEach(link => {
        link.addEventListener('click', function (e) {
            e.preventDefault();
            const location = this.getAttribute('location');
            if (location) {
                pathFormInput.value = location;
                resultSubmitBtn.click();
            }
        });
    });

    // Directory Links
    function whenClickDir(e) {
        e.preventDefault();
        let goPath = this.getAttribute('path');
        if (goPath) {
            changeDir(decodeURIComponent(goPath));
        }
    }

    dirLinks.forEach(link => {
        link.addEventListener('click', whenClickDir);
    });

    // Disable "Back" button if at root
    const btnBack = document.getElementById('btn-back');
    if (btnBack) {
        if (getCurPath().length <= 3) {
            btnBack.disabled = true;
            btnBack.style.opacity = '0.5';
            btnBack.style.cursor = 'not-allowed';
        }
    }

    // 仅桌面宽屏精确指针启用悬停预览，移动端 (<=860px) 封面点击交由行点击进入目录。
    const isDesktopHoverPreview = () => (
        !window.matchMedia ||
        (window.matchMedia('(hover: hover) and (pointer: fine)').matches &&
         window.matchMedia('(min-width: 861px)').matches)
    );
    const previewImages = document.querySelectorAll('.preview-img');

    function applyDynamicOrigin(img) {
        const rect = img.parentElement.getBoundingClientRect();
        const parent = img.closest('.content') || document.body;
        const parentRect = parent.getBoundingClientRect();
        // 从未放大的预览列测量，避免连续点击时把过渡中的尺寸当成原尺寸。
        const height = img.offsetHeight;
        const width = img.offsetWidth;
        if (!width || !height) return;
        const available = Math.min(480, parentRect.height - 12);
        const zoom = Math.max(1, Math.min(available / height, (rect.left + width - parentRect.left - 6) / width));
        const extra = height * (zoom - 1);
        const above = rect.top - parentRect.top - 6;
        const below = parentRect.bottom - rect.bottom - 6;
        const up = Math.max(0, Math.min(above, Math.max(extra / 2, extra - below)));
        img.style.transformOrigin = 'right ' + (extra ? up / extra * 100 : 50) + '%';
        img.style.setProperty('--preview-zoom', zoom);
    }

    previewImages.forEach(img => {
        img.addEventListener('click', function (e) {
            if (!isDesktopHoverPreview()) return;
            e.stopPropagation();
            if (this.classList.contains('expanded')) {
                this.classList.remove('expanded');
                this.dataset.forceClose = 'true';
            } else {
                applyDynamicOrigin(this);
                this.classList.add('expanded');
                this.dataset.forceClose = 'false';
            }
        });

        img.addEventListener('mouseenter', function () {
            if (!isDesktopHoverPreview()) return;
            if (this.dataset.forceClose !== 'true') {
                applyDynamicOrigin(this);
                this.classList.add('expanded');
            }
        });

        img.addEventListener('mouseleave', function () {
            this.classList.remove('expanded');
            this.dataset.forceClose = 'false';
        });
    });
});

/* --- Bookmarks Logic --- */
const BOOKMARKS_KEY = 'plugin_jm_bookmarks';
let bookmarksOpener = null;
let bookmarkAddTimer = null;

function canonicalBookmarkPath(path) {
    if (window.JmvSync && typeof window.JmvSync.canonicalPath === 'function') {
        return window.JmvSync.canonicalPath(path);
    }
    const value = String(path || '').replace(/\\/g, '/');
    const isWindows = /^[a-z]:\//i.test(value) || /^\/\/[^/]+\/[^/]+/.test(value);
    const drive = /^[a-z]:\//i.test(value) ? value.slice(0, 3) : '';
    const unc = !drive && isWindows ? value.match(/^\/\/[^/]+\/[^/]+/)[0] : '';
    const root = drive || unc || (value.charAt(0) === '/' ? '/' : '');
    const remainder = value.slice(root.length);
    const parts = [];
    remainder.split('/').forEach(part => {
        if (!part || part === '.') return;
        if (part === '..') { if (parts.length) parts.pop(); return; }
        parts.push(part);
    });
    const normalized = root + (unc && (parts.length || remainder) ? '/' : '') + parts.join('/');
    return isWindows ? normalized.toLowerCase() : normalized;
}

function syncBookmarkAddButton() {
    const btn = document.querySelector('.bookmark-add-btn');
    if (!btn) return;
    const path = getCurPath();
    const canon = path ? canonicalBookmarkPath(path) : '';
    const exists = !!canon && getBookmarks().some(b => canonicalBookmarkPath(b.path) === canon);
    btn.classList.toggle('is-saved', exists);
    btn.innerHTML = exists
        ? icon('check') + ' 当前目录已收藏'
        : '<span id="bookmarkPlusIco" aria-hidden="true">' + icon('folderPlus') + '</span> 收藏当前目录';
}

function closeBookmarks(restoreFocus) {
    const backdrop = document.getElementById('bookmarks-backdrop');
    const drawer = document.getElementById('bookmarks-drawer');
    const trigger = document.getElementById('bookmarksBtn');
    if (!drawer || !drawer.classList.contains('open')) return;
    drawer.classList.remove('open');
    drawer.setAttribute('aria-hidden', 'true');
    drawer.inert = true;
    if (backdrop) backdrop.classList.remove('open');
    if (trigger) trigger.setAttribute('aria-expanded', 'false');
    if (restoreFocus && bookmarksOpener && bookmarksOpener.isConnected && bookmarksOpener.focus) {
        bookmarksOpener.focus({ preventScroll: true });
    }
    bookmarksOpener = null;
}

function toggleBookmarks() {
    const backdrop = document.getElementById('bookmarks-backdrop');
    const drawer = document.getElementById('bookmarks-drawer');
    const trigger = document.getElementById('bookmarksBtn');
    if (!drawer) return;

    if (drawer.classList.contains('open')) {
        closeBookmarks(true);
    } else {
        bookmarksOpener = document.activeElement;
        renderBookmarks();
        drawer.inert = false;
        drawer.setAttribute('aria-hidden', 'false');
        drawer.classList.add('open');
        if (backdrop) backdrop.classList.add('open');
        if (trigger) trigger.setAttribute('aria-expanded', 'true');
        const closeBtn = document.getElementById('bookmarksCloseBtn');
        if (closeBtn) closeBtn.focus({ preventScroll: true });
    }
}

document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeBookmarks(true);
});

function getBookmarks() {
    const stored = localStorage.getItem(BOOKMARKS_KEY);
    try {
        return stored ? JSON.parse(stored) : [];
    } catch (e) {
        console.error('Failed to parse bookmarks', e);
        return [];
    }
}

function saveBookmarks(bookmarks) {
    const previous = getBookmarks();
    localStorage.setItem(BOOKMARKS_KEY, JSON.stringify(bookmarks));
    renderBookmarks();
    if (window.JmvSync) {
        const keyFor = item => 'bookmark:' + window.JmvSync.canonicalPath(item.path);
        bookmarks.forEach(item => {
            if (!previous.some(old => keyFor(old) === keyFor(item))) window.JmvSync.setRecord(keyFor(item), item);
        });
        previous.forEach(item => {
            if (!bookmarks.some(current => keyFor(current) === keyFor(item))) window.JmvSync.setRecord(keyFor(item), null);
        });
    }
}

function normalizeDisplayBookmarkPath(raw) {
    const value = String(raw || '').replace(/\\/g, '/').trim();
    if (/^[a-z]:\/+$/i.test(value)) return value.slice(0, 3);
    if (/^\/+$/.test(value)) return '/';
    return value.replace(/\/+$/, '');
}

function addCurrentBookmark() {
    const rawPath = getCurPath();
    const path = normalizeDisplayBookmarkPath(rawPath);
    if (!path) return;

    const bookmarks = getBookmarks();
    const canon = canonicalBookmarkPath(path);
    const exists = bookmarks.some(b => canonicalBookmarkPath(b.path) === canon);
    if (exists) {
        if (window.toast) toast('当前目录已在收藏目录中', 'default');
        syncBookmarkAddButton();
        return;
    }

    bookmarks.unshift({
        path: path,
        timestamp: new Date().toISOString()
    });

    saveBookmarks(bookmarks);

    if (window.toast) toast('已添加到收藏目录', 'success');
    const btn = document.querySelector('.bookmark-add-btn');
    if (btn) {
        if (bookmarkAddTimer) clearTimeout(bookmarkAddTimer);
        btn.classList.add('is-saved');
        btn.innerHTML = icon('check') + ' 已收藏';
        bookmarkAddTimer = setTimeout(() => {
            bookmarkAddTimer = null;
            syncBookmarkAddButton();
        }, 1600);
    }
}

function deleteBookmark(index) {
    const bookmarks = getBookmarks();
    if (index < 0 || index >= bookmarks.length) return;
    const removed = bookmarks[index];
    bookmarks.splice(index, 1);
    saveBookmarks(bookmarks);
    if (window.toast) {
        toast('已移除收藏目录', 'default', {
            actionLabel: '撤销',
            onAction: function () {
                const current = getBookmarks();
                const removedCanon = canonicalBookmarkPath(removed.path);
                if (!current.some(b => canonicalBookmarkPath(b.path) === removedCanon)) {
                    current.splice(Math.min(index, current.length), 0, removed);
                    saveBookmarks(current);
                    toast('已恢复收藏目录', 'success');
                }
            }
        });
    }
}

function formatTime(isoString) {
    const date = new Date(isoString);
    return date.toLocaleString();
}

function renderBookmarks() {
    const list = document.getElementById('bookmarks-list');
    const emptyState = document.getElementById('bookmarks-empty');
    const bookmarks = getBookmarks();
    syncBookmarkAddButton();
    if (!list || !emptyState) return;
    list.innerHTML = '';

    if (bookmarks.length === 0) {
        emptyState.style.display = 'block';
        return;
    }

    emptyState.style.display = 'none';

    bookmarks.forEach((b, index) => {
        const li = document.createElement('li');
        li.className = 'bookmark-item';
        const link = document.createElement('a');
        link.href = '#'; link.className = 'bookmark-link';
        link.addEventListener('click', event => { event.preventDefault(); changeDir(b.path); });
        const pathLabel = document.createElement('div');
        pathLabel.className = 'bookmark-path'; pathLabel.title = b.path; pathLabel.textContent = b.path;
        const timeLabel = document.createElement('div');
        timeLabel.className = 'bookmark-time'; timeLabel.textContent = formatTime(b.timestamp);
        link.append(pathLabel, timeLabel);
        const removeButton = document.createElement('button');
        removeButton.type = 'button';
        removeButton.className = 'bookmark-delete'; removeButton.title = '移除'; removeButton.setAttribute('aria-label', '移除收藏目录');
        removeButton.innerHTML = icon('x'); removeButton.addEventListener('click', () => deleteBookmark(index));
        li.append(link, removeButton);
        list.appendChild(li);
    });
}
