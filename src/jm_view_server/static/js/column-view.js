(function () {
    'use strict';

    var state = {
        active: false,
        initialized: false,
        trail: [],
        selectedByPath: {},
        selectedKeyByPath: {},
        cache: {},
        requestVersion: 0,
        historyDepth: 0,
        visibleLimit: 4,
        initialPath: '',
        rootPath: '',
        operationMenu: null,
        operationTrigger: null,
        operationsVisible: true,
        batchMode: false,
        focusAfterHistory: false,
        sortOverrides: {}
    };

    function elements() {
        return {
            view: document.getElementById('columnView'),
            track: document.getElementById('columnTrack'),
            live: document.getElementById('columnLive'),
            back: document.getElementById('columnBack'),
            location: document.getElementById('columnLocation'),
            metaStrip: document.getElementById('columnMetaStrip'),
            filter: document.getElementById('fileFilter')
        };
    }

    function compactLocationLabel(path) {
        var normPath = displayPath(path);
        var normRoot = displayPath(state.rootPath);
        if (!normPath) return '';
        if (normRoot && samePath(normPath, normRoot)) {
            return basename(normPath);
        }
        if (normRoot && normalized(normPath).indexOf(normalized(normRoot) + '/') === 0) {
            var rel = normPath.slice(normRoot.length).replace(/^\/+/, '');
            if (rel) return rel.split('/').join(' / ');
        }
        return basename(normPath);
    }

    function parseColumnSize(sizeStr) {
        var s = String(sizeStr || '').trim();
        if (s === '<DIR>' || s === '文件夹') return -1;
        var units = ['B', 'KB', 'MB', 'GB', 'TB'];
        var parts = s.split(/\s+/);
        if (parts.length < 2) return 0;
        var val = parseFloat(parts[0]);
        var power = units.indexOf(parts[1].toUpperCase());
        return power > -1 && !isNaN(val) ? val * Math.pow(1024, power) : 0;
    }

    function effectiveSortFor(path, entry) {
        var key = normalized(path);
        if (state.sortOverrides[key]) return state.sortOverrides[key];
        if (typeof window.getFolderSortPreference === 'function') {
            var pref = window.getFolderSortPreference(path);
            if (pref && pref.column && pref.direction) return pref;
        }
        return {
            column: (entry && entry.defaultSortField) || 'date',
            direction: (entry && entry.defaultSortDir) || 'desc'
        };
    }

    function sortColumnFiles(files, sort) {
        if (!Array.isArray(files) || files.length <= 1) return files.slice();
        var col = (sort && sort.column) || 'date';
        var dir = (sort && sort.direction) || 'desc';
        return files.slice().sort(function (a, b) {
            var isDirA = a.type === 'dir';
            var isDirB = b.type === 'dir';
            if (isDirA && !isDirB) return -1;
            if (!isDirA && isDirB) return 1;
            if (col === 'name') {
                var cmp = String(a.name || '').trim().localeCompare(String(b.name || '').trim(), undefined, { numeric: true, sensitivity: 'base' });
                return dir === 'asc' ? cmp : -cmp;
            }
            var valA = 0, valB = 0;
            if (col === 'size') {
                valA = parseColumnSize(a.size);
                valB = parseColumnSize(b.size);
            } else if (col === 'date') {
                valA = new Date(String(a.ctime || '').trim().replace(' ', 'T')).getTime();
                valB = new Date(String(b.ctime || '').trim().replace(' ', 'T')).getTime();
                if (isNaN(valA)) valA = 0;
                if (isNaN(valB)) valB = 0;
            }
            if (valA < valB) return dir === 'asc' ? -1 : 1;
            if (valA > valB) return dir === 'asc' ? 1 : -1;
            return 0;
        });
    }

    function basename(path) {
        var cleaned = String(path || '').replace(/[\\/]+$/, '');
        if (!cleaned) return path || '根目录';
        var parts = cleaned.split(/[\\/]/);
        return parts[parts.length - 1] || cleaned;
    }

    function normalized(path) {
        return String(path || '').replace(/\\/g, '/').replace(/\/$/, '').toLowerCase();
    }

    function samePath(left, right) {
        return normalized(left) === normalized(right);
    }

    function displayPath(path) {
        var value = String(path || '').replace(/\\/g, '/');
        if (/^[a-z]:\/$/i.test(value) || value === '/') return value;
        return value.replace(/\/+$/, '');
    }

    function parentPath(path) {
        var value = displayPath(path);
        if (!value || value === '/' || /^[a-z]:\/$/i.test(value)) return '';
        var index = value.lastIndexOf('/');
        if (index < 0) return '';
        if (index === 2 && /^[a-z]:/i.test(value)) return value.slice(0, 3);
        return value.slice(0, index) || '/';
    }

    function buildInitialTrail(rootPath, activePath) {
        var root = displayPath(rootPath);
        var active = displayPath(activePath);
        if (!active) return [];
        if (samePath(root, active)) return [active];

        var rootNorm = normalized(root);
        var activeNorm = normalized(active);
        var rootPrefix = root === '/' ? '/' : rootNorm + '/';
        if (root && activeNorm.indexOf(rootPrefix) === 0) {
            var trail = [root];
            var current = root;
            active.slice(root.length).replace(/^\/+/, '').split('/').filter(Boolean).forEach(function (part) {
                current = displayPath(current).replace(/\/+$/, '') + '/' + part;
                trail.push(current);
            });
            trail[trail.length - 1] = active;
            return trail;
        }

        var fallback = [active];
        var cursor = active;
        while (fallback.length < 4) {
            cursor = parentPath(cursor);
            if (!cursor) break;
            fallback.unshift(cursor);
        }
        return fallback;
    }

    function restoreTrailSelection() {
        state.selectedByPath = {};
        state.selectedKeyByPath = {};
        state.trail.forEach(function (path, index) {
            if (index < state.trail.length - 1) state.selectedByPath[path] = state.trail[index + 1];
        });
    }

    function isImageName(name) {
        return /\.(jpe?g|png|gif|bmp|webp|tiff?)$/i.test(name || '');
    }

    function itemPath(file) {
        return file.path || decodeURIComponent(file.quoted_path || '');
    }

    function itemKey(file) {
        if (file.is_link && file.manage_quoted_path) return 'link:' + normalized(decodeURIComponent(file.manage_quoted_path));
        return 'path:' + normalized(itemPath(file));
    }

    function selectedItemKey(path, files) {
        if (state.selectedKeyByPath[path]) return state.selectedKeyByPath[path];
        var selectedPath = state.selectedByPath[path];
        if (!selectedPath) return '';
        var matches = files.filter(function (file) { return samePath(itemPath(file), selectedPath); });
        var selected = matches.find(function (file) { return !file.is_link; }) || matches[0];
        if (!selected) return '';
        state.selectedKeyByPath[path] = itemKey(selected);
        return state.selectedKeyByPath[path];
    }

    function setCurrentPath(path) {
        var current = document.getElementById('currentPathText');
        if (current) {
            current.setAttribute('data-path', path);
            current.textContent = String(path || '').replace(/^[\\/]+|[\\/]+$/g, '');
        }
        var controls = elements();
        if (controls.location) {
            controls.location.textContent = compactLocationLabel(path);
            controls.location.title = path || '';
        }
        if (controls.back) controls.back.disabled = state.trail.length <= 1;
        document.querySelectorAll('[data-jmv-upload-link]').forEach(function (uploadLink) {
            uploadLink.href = '/upload_file?path=' + encodeURIComponent(path);
        });
        if (typeof window.highlightActiveDriver === 'function') window.highlightActiveDriver(path);
        if (state.active && typeof window.pushRecent === 'function') window.pushRecent(path);
        var pageBack = document.getElementById('btn-back');
        if (pageBack && state.active) {
            pageBack.disabled = state.trail.length <= 1;
            pageBack.style.opacity = pageBack.disabled ? '0.5' : '';
            pageBack.style.cursor = pageBack.disabled ? 'not-allowed' : '';
        }
    }

    function announce(message) {
        var live = elements().live;
        if (!live) return;
        live.textContent = '';
        window.setTimeout(function () { live.textContent = message; }, 20);
    }

    function updateHistory(replace, options) {
        var activePath = getActivePath();
        if (!activePath) return;
        options = options || {};
        var snapshot = {
            jmvColumn: true,
            trail: state.trail.slice(),
            selectedByPath: Object.assign({}, state.selectedByPath),
            selectedKeyByPath: Object.assign({}, state.selectedKeyByPath),
            historyDepth: state.historyDepth
        };
        var url = new URL(window.location.href);
        url.searchParams.set('path', activePath);
        if (!options.preserveQuery) {
            url.searchParams.delete('home');
            var filterInput = elements().filter;
            var filterVal = filterInput ? filterInput.value.trim() : '';
            if (filterVal) url.searchParams.set('q', filterVal);
            else url.searchParams.delete('q');
        }
        if (replace) window.history.replaceState(snapshot, '', url.toString());
        else window.history.pushState(snapshot, '', url.toString());
    }

    function visibleTrail() {
        return state.trail.slice(-state.visibleLimit);
    }

    function recalculateVisibleLimit() {
        var view = elements().view;
        if (!view) return;
        var next = window.matchMedia('(max-width: 860px)').matches ? 1 : 4;
        if (next !== state.visibleLimit) {
            state.visibleLimit = next;
            render();
        }
    }

    function ensureDirectory(path) {
        var cached = state.cache[path];
        if (cached && cached.status === 'ready') return Promise.resolve(cached);
        if (cached && cached.promise) return cached.promise;

        var entry = {
            status: 'loading', files: [], meta: null, canJmView: false, dirImageCount: 0,
            defaultSortField: 'date', defaultSortDir: 'desc', error: '', promise: null
        };
        state.cache[path] = entry;
        entry.promise = fetch('/api/list_files?path=' + encodeURIComponent(path), {
            headers: { 'Accept': 'application/json' }
        }).then(function (response) {
            if (!response.ok) throw new Error('目录加载失败（' + response.status + '）');
            return response.json();
        }).then(function (data) {
            entry.status = 'ready';
            entry.files = Array.isArray(data.files) ? data.files : [];
            entry.meta = data.currentMeta || null;
            entry.canJmView = Boolean(data.currentCanJmView);
            entry.dirImageCount = Number(data.currentDirImageCount) || 0;
            entry.defaultSortField = data.default_sort_field || 'date';
            entry.defaultSortDir = data.default_sort_dir || 'desc';
            entry.error = '';
            entry.promise = null;
            return entry;
        }).catch(function (error) {
            entry.status = 'error';
            entry.error = error && error.message ? error.message : '目录加载失败';
            entry.promise = null;
            throw error;
        });
        return entry.promise;
    }

    function retryPath(path) {
        delete state.cache[path];
        render();
        ensureDirectory(path).then(function () {
            if (state.active) render();
        }).catch(function () {
            if (state.active) render();
        });
    }

    function makeState(message, path, retry) {
        var box = document.createElement('div');
        box.className = 'column-state';
        var inner = document.createElement('div');
        inner.textContent = message;
        box.appendChild(inner);
        if (retry) {
            var button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn btn-outline btn-sm';
            button.textContent = '重试';
            button.addEventListener('click', function () { retryPath(path); });
            inner.appendChild(document.createElement('br'));
            inner.appendChild(button);
        }
        return box;
    }

    function makeLoadingSkeleton() {
        var wrap = document.createElement('div');
        wrap.className = 'column-skeleton';
        wrap.setAttribute('aria-label', '正在加载目录内容');
        for (var i = 0; i < 6; i++) {
            var bar = document.createElement('div');
            bar.className = 'column-skeleton-row';
            wrap.appendChild(bar);
        }
        return wrap;
    }

    function selectEntry(path, file, main) {
        var nextKey = itemKey(file);
        state.selectedByPath[path] = itemPath(file);
        state.selectedKeyByPath[path] = nextKey;
        // 原地更新当前列选中状态，避免全轨重建重置父列滚动位置与闪烁缩略图
        var col = Array.from(document.querySelectorAll('.finder-column')).find(function (node) {
            return samePath(node.dataset.path, path);
        });
        if (col) {
            var isActiveCol = col.classList.contains('is-active');
            col.querySelectorAll('.column-entry').forEach(function (entryEl) {
                var btn = entryEl.querySelector('.column-item-main');
                var selected = Boolean(btn && btn.dataset.key === nextKey);
                entryEl.classList.toggle('is-selected', selected);
                if (btn) {
                    btn.setAttribute('aria-selected', selected ? 'true' : 'false');
                    if (isActiveCol) btn.tabIndex = selected ? 0 : -1;
                }
            });
            if (main) {
                var target = Array.from(col.querySelectorAll('.column-item-main')).find(function (node) {
                    return node.dataset.key === nextKey;
                });
                if (target) target.focus({ preventScroll: true });
            }
            return;
        }
        render();
        if (main) {
            var fallbackTarget = Array.from(document.querySelectorAll('.column-item-main')).find(function (node) {
                return node.dataset.key === nextKey;
            });
            if (fallbackTarget) fallbackTarget.focus({ preventScroll: true });
        }
    }

    function focusSelection(path, selectedKey) {
        var entry = state.cache[path];
        if (!entry || entry.status !== 'ready') return;
        var file = entry.files.find(function (candidate) {
            return itemKey(candidate) === selectedKey;
        });
        if (file) selectEntry(path, file, true);
    }

    function focusSelectedItem(path) {
        var entry = state.cache[path];
        if (!entry || entry.status !== 'ready') return;
        var selectedKey = selectedItemKey(path, entry.files);
        if (!selectedKey) return;
        var target = Array.from(document.querySelectorAll('.finder-column.is-active .column-item-main')).find(function (node) {
            return node.dataset.key === selectedKey;
        });
        if (target) target.focus({ preventScroll: true });
    }

    function openFile(file, opener) {
        if (!file) return;
        if (file.type !== 'dir' && typeof window.isMetadataFilename === 'function' && window.isMetadataFilename(file.name) && typeof window.openMetadataPreview === 'function') {
            window.openMetadataPreview(itemPath(file), file.name, opener);
            return;
        }
        if (file.href) window.location.href = file.href;
    }

    function closeOperationMenu(returnFocus) {
        if (state.operationMenu) state.operationMenu.remove();
        state.operationMenu = null;
        var trigger = state.operationTrigger;
        state.operationTrigger = null;
        if (returnFocus && trigger && document.contains(trigger)) trigger.focus();
    }

    function moveOptions(path, file) {
        var entry = state.cache[path];
        var targets = entry && entry.status === 'ready' ? entry.files.filter(function (candidate) {
            return candidate.type === 'dir' && !candidate.link_broken && !samePath(itemPath(candidate), itemPath(file));
        }).map(function (candidate) {
            return { path: itemPath(candidate), name: candidate.name };
        }) : [];
        return { currentPath: path, targets: targets };
    }

    function addOperation(menu, label, action, danger) {
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'column-operation-item' + (danger ? ' is-danger' : '');
        button.textContent = label;
        button.addEventListener('click', function (event) {
            closeOperationMenu(false);
            action(event);
        });
        menu.appendChild(button);
    }

    function openOperationMenu(event, trigger, path, file) {
        event.stopPropagation();
        if (state.operationTrigger === trigger) {
            closeOperationMenu(true);
            return;
        }
        closeOperationMenu(false);

        var menu = document.createElement('div');
        menu.className = 'column-operation-menu';
        menu.setAttribute('role', 'menu');
        if (file.type === 'dir' && !file.link_broken) {
            addOperation(menu, '进入文件夹', function () { navigateInto(path, file); });
        } else if (file.type !== 'dir') {
            if (typeof window.isMetadataFilename === 'function' && window.isMetadataFilename(file.name) && typeof window.openMetadataPreview === 'function') {
                addOperation(menu, '查看元数据', function () { window.openMetadataPreview(itemPath(file), file.name, trigger); });
            }
            addOperation(menu, '下载文件', function () { if (file.href) window.location.href = file.href; });
        }
        if (file.jm_view && (file.type === 'dir' || isImageName(file.name))) {
            addOperation(menu, '看本', function () { openJmView(encodeURIComponent(itemPath(file)), file.type); });
        } else if (file.type === 'dir' && file.first_readable_path) {
            addOperation(menu, '看本', function () { openJmView(encodeURIComponent(file.first_readable_path), 'dir'); });
        }
        if (file.type === 'dir' && file.jm_view) {
            addOperation(menu, file.meta ? '更新漫画信息' : '补全漫画信息', function () {
                backfillItemMetadata(file.quoted_path, file.name,
                    file.meta ? file.meta.photo_id || file.meta.album_id : file.inferred_jm_id, trigger);
            });
            addOperation(menu, '打包下载', function () { downloadZip(file.quoted_path); });
        }
        addOperation(menu, '重命名', function () { renameItem(file.manage_quoted_path, file.name, trigger); });
        addOperation(menu, '移动到…', function () {
            var opts = moveOptions(path, file);
            opts.opener = trigger;
            moveItem(file.manage_quoted_path, file.name, opts);
        });
        if (!file.link_broken) {
            var revealLabel = (window.browserConfig && window.browserConfig.revealLabel) || '在文件管理器中显示';
            addOperation(menu, revealLabel, function () { openDir(encodeURIComponent(itemPath(file))); });
        }
        addOperation(menu, '移入回收站', function (menuEvent) {
            deleteItem({
                stopPropagation: function () {},
                preventDefault: function () {},
                currentTarget: trigger
            }, file.manage_quoted_path, file.name);
        }, true);

        document.body.appendChild(menu);
        state.operationMenu = menu;
        state.operationTrigger = trigger;
        var rect = trigger.getBoundingClientRect();
        // 按展开后的实际尺寸定位，避免动画的缩放值把末尾操作挤出窄屏。
        var left = Math.min(window.innerWidth - menu.offsetWidth - 8, rect.right - menu.offsetWidth);
        var top = rect.bottom + 4;
        if (top + menu.offsetHeight > window.innerHeight - 8) top = rect.top - menu.offsetHeight - 4;
        menu.style.left = Math.max(8, left) + 'px';
        menu.style.top = Math.max(8, top) + 'px';
        window.requestAnimationFrame(function () {
            if (state.operationMenu === menu) menu.classList.add('is-open');
        });
        var first = menu.querySelector('button');
        if (first) first.focus();
    }

    function closeOperationMenuForScroll() {
        var returnFocus = Boolean(state.operationMenu && state.operationMenu.contains(document.activeElement));
        closeOperationMenu(returnFocus);
    }

    function setOperationsVisible(visible) {
        state.operationsVisible = visible !== false;
        var view = elements().view;
        if (!view) return;
        if (!state.operationsVisible) {
            var activeElement = document.activeElement;
            var shouldMoveFocus = Boolean(activeElement && (
                (state.operationMenu && state.operationMenu.contains(activeElement)) ||
                (activeElement.closest && activeElement.closest('.column-item-actions'))
            ));
            closeOperationMenu(false);
            if (shouldMoveFocus) {
                var toggle = document.getElementById('columnOperationsToggle');
                if (toggle) toggle.focus();
            }
        }
        view.classList.toggle('operations-hidden', !state.operationsVisible);
        view.classList.toggle('column-ops-enabled', state.operationsVisible);
    }

    function navigateInto(parentPath, file, options) {
        options = options || {};
        if (!file || file.type !== 'dir' || file.link_broken) return;
        var parentIndex = state.trail.findIndex(function (path) { return samePath(path, parentPath); });
        if (parentIndex < 0) return;

        var childPath = itemPath(file);
        var version = ++state.requestVersion;
        state.trail = state.trail.slice(0, parentIndex + 1);
        state.selectedByPath[parentPath] = childPath;
        state.selectedKeyByPath[parentPath] = itemKey(file);
        updateHistory(true);
        state.trail.push(childPath);
        state.historyDepth += 1;
        setCurrentPath(childPath);
        render();
        if (options.history !== false) updateHistory(false);

        ensureDirectory(childPath).then(function (entry) {
            if (version !== state.requestVersion || !samePath(getActivePath(), childPath)) return;
            render();
            if (options.focusFirst) {
                window.requestAnimationFrame(function () {
                    var first = document.querySelector('.finder-column.is-active .column-item-main');
                    if (first) first.focus();
                });
            }
            announce('已打开目录 ' + basename(childPath) + '，共 ' + entry.files.length + ' 项');
        }).catch(function () {
            if (version === state.requestVersion && state.active) render();
        });
    }

    function makeEntry(path, file, isSelected, isTabStop, active) {
        var hasJmMeta = Boolean(file.meta);
        var isExternalMeta = hasJmMeta && file.meta.is_jm_source === false;
        var displayTitle = (hasJmMeta && file.meta.display_title) ? file.meta.display_title : file.name;
        var wrapper = document.createElement('div');
        wrapper.className = 'column-entry' + (isSelected ? ' is-selected' : '') + (hasJmMeta ? ' has-jm-meta' : '') + (isExternalMeta ? ' is-external-meta' : '');
        wrapper.dataset.managePath = decodeURIComponent(file.manage_quoted_path);
        wrapper.dataset.name = file.name;

        var main = document.createElement('button');
        main.type = 'button';
        main.className = 'column-item-main';
        main.setAttribute('role', 'option');
        main.setAttribute('aria-selected', isSelected ? 'true' : 'false');
        main.setAttribute('aria-label', displayTitle);
        if (file.is_link && file.target_path) {
            main.title = file.name + '\n目标：' + file.target_path;
        } else if (hasJmMeta) {
            var metaTip = displayTitle !== file.name ? (displayTitle + ' (' + file.name + ')') : displayTitle;
            if (file.meta.filename) metaTip += '\n来源：' + file.meta.filename;
            main.title = metaTip;
        } else {
            main.title = displayTitle;
        }
        main.dataset.path = itemPath(file);
        main.dataset.key = itemKey(file);
        main.dataset.type = file.type;
        main.tabIndex = isTabStop ? 0 : -1;

        var fileIcon = document.createElement('span');
        fileIcon.className = 'column-item-icon';
        if (file.is_link) fileIcon.innerHTML = icon('link');
        else if (hasJmMeta && file.type === 'dir') {
            fileIcon.classList.add('is-jm-stamp');
            if (isExternalMeta) fileIcon.classList.add('is-external');
            fileIcon.setAttribute('aria-hidden', 'true');
            fileIcon.textContent = file.meta.stamp_label || 'JM';
        } else if (file.type === 'dir') fileIcon.innerHTML = icon('folder');
        else fileIcon.innerHTML = isImageName(file.name) ? icon('images') : icon('file');

        if (file.first_img_url && file.first_img_url.thumbnail_source === 'system') {
            fileIcon.classList.add('has-video-thumbnail');
            main.classList.add('has-video-thumbnail');
            fileIcon.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="m10 8 6 4-6 4z"/></svg>';
            var preview = document.createElement('img');
            preview.alt = '';
            preview.loading = 'lazy';
            preview.decoding = 'async';
            preview.addEventListener('error', function () { window.JmvRetrySystemThumbnail(preview); });
            preview.src = file.first_img_url.data_thumb;
            fileIcon.appendChild(preview);
        }

        var name = document.createElement('span');
        name.className = 'column-item-name';
        name.textContent = displayTitle;

        var arrow = document.createElement('span');
        arrow.className = 'column-item-arrow';
        arrow.setAttribute('aria-hidden', 'true');
        arrow.textContent = file.type === 'dir' && !file.link_broken ? '›' : '';

        var hasPendingMeta = !hasJmMeta && file.type === 'dir' && Boolean(file.jm_view) && Boolean(file.inferred_jm_id);

        main.appendChild(fileIcon);
        main.appendChild(name);
        if (hasJmMeta && file.meta.format_badge) {
            main.classList.add('has-meta-fmt');
            var fmtTag = document.createElement('span');
            fmtTag.className = 'column-meta-fmt';
            fmtTag.setAttribute('aria-hidden', 'true');
            fmtTag.textContent = file.meta.format_badge;
            main.appendChild(fmtTag);
        }
        if (hasPendingMeta) {
            main.classList.add('has-pending-meta');
        } else {
            main.appendChild(arrow);
        }
        main.addEventListener('click', function () {
            selectEntry(path, file, file.type !== 'dir');
            if (file.type === 'dir') {
                navigateInto(path, file);
            } else if (typeof window.isMetadataFilename === 'function' && window.isMetadataFilename(file.name) && typeof window.openMetadataPreview === 'function') {
                window.openMetadataPreview(itemPath(file), file.name, main);
            }
        });
        main.addEventListener('dblclick', function () {
            if (file.type !== 'dir') openFile(file, main);
        });
        main.addEventListener('keydown', function (event) {
            handleItemKey(event, path, file, main);
        });
        wrapper.appendChild(main);

        if (hasPendingMeta) {
            wrapper.classList.add('has-pending-meta');
            var pendingBtn = document.createElement('button');
            pendingBtn.type = 'button';
            pendingBtn.className = 'column-pending-btn';
            pendingBtn.textContent = '补全';
            pendingBtn.title = '识别到编号 JM' + file.inferred_jm_id + '，点击补全漫画信息';
            pendingBtn.setAttribute('aria-label', '补全漫画信息');
            pendingBtn.tabIndex = active ? 0 : -1;
            pendingBtn.addEventListener('click', function (event) {
                event.stopPropagation();
                if (typeof backfillItemMetadata === 'function') {
                    backfillItemMetadata(file.quoted_path, file.name, file.inferred_jm_id, pendingBtn);
                }
            });
            arrow.addEventListener('click', function () {
                selectEntry(path, file, false);
                navigateInto(path, file);
            });
            wrapper.appendChild(pendingBtn);
            wrapper.appendChild(arrow);
        }

        var actions = document.createElement('div');
        actions.className = 'column-item-actions';
        var moreButton = document.createElement('button');
        moreButton.type = 'button';
        moreButton.className = 'column-more-button';
        moreButton.textContent = '⋯';
        moreButton.title = '更多操作';
        moreButton.setAttribute('aria-label', file.name + ' 的更多操作');
        moreButton.tabIndex = active ? 0 : -1;
        moreButton.addEventListener('click', function (event) {
            openOperationMenu(event, moreButton, path, file);
        });
        actions.appendChild(moreButton);
        wrapper.appendChild(actions);
        if (window.JmvRecyclePending && window.JmvRecyclePending.indexOf(wrapper.dataset.managePath) !== -1) {
            window.setRecycleItemPending(wrapper, true);
        }
        return wrapper;
    }

    function handleItemKey(event, path, file, main) {
        var list = main.closest('.finder-column-list');
        var items = Array.from(list.querySelectorAll('.column-item-main'));
        var index = items.indexOf(main);
        var target = null;
        if (event.key === 'ArrowDown') target = items[Math.min(items.length - 1, index + 1)];
        else if (event.key === 'ArrowUp') target = items[Math.max(0, index - 1)];
        else if (event.key === 'Home') target = items[0];
        else if (event.key === 'End') target = items[items.length - 1];
        else if (event.key === 'ArrowRight' || event.key === 'Enter') {
            event.preventDefault();
            selectEntry(path, file, false);
            if (file.type === 'dir') navigateInto(path, file, { focusFirst: true });
            else if (event.key === 'Enter') openFile(file);
            return;
        } else if (event.key === 'ArrowLeft') {
            event.preventDefault();
            goBack(true);
            return;
        } else return;
        event.preventDefault();
        if (target) focusSelection(path, target.dataset.key);
    }

    // 只有正在浏览的目录可以批量操作，父列仍用于导航。
    function makeBatchEntry(file, checked) {
        var hasJmMeta = Boolean(file.meta);
        var isExternalMeta = hasJmMeta && file.meta.is_jm_source === false;
        var displayTitle = (hasJmMeta && file.meta.display_title) ? file.meta.display_title : file.name;
        var row = document.createElement('label');
        row.className = 'column-entry column-choice' + (checked ? ' is-selected' : '') + (hasJmMeta ? ' has-jm-meta' : '') + (isExternalMeta ? ' is-external-meta' : '');
        row.dataset.managePath = decodeURIComponent(file.manage_quoted_path);
        row.dataset.name = file.name;
        row.dataset.type = file.type;
        var box = document.createElement('input');
        box.type = 'checkbox';
        box.className = 'row-select';
        box.dataset.path = file.manage_quoted_path;
        box.dataset.downloadPath = file.quoted_path;
        box.checked = checked;
        var glyph = document.createElement('span');
        glyph.className = 'column-item-icon';
        glyph.setAttribute('aria-hidden', 'true');
        if (hasJmMeta && !file.is_link && file.type === 'dir') {
            glyph.classList.add('is-jm-stamp');
            if (isExternalMeta) glyph.classList.add('is-external');
            glyph.textContent = file.meta.stamp_label || 'JM';
        } else {
            glyph.innerHTML = icon(file.is_link ? 'link' : file.type === 'dir' ? 'folder' : isImageName(file.name) ? 'images' : 'file');
        }
        var name = document.createElement('span');
        name.className = 'column-item-name';
        name.textContent = displayTitle;
        row.title = hasJmMeta && displayTitle !== file.name ? (displayTitle + ' (' + file.name + ')') : displayTitle;
        row.append(box, glyph, name);
        if (hasJmMeta && file.meta.format_badge) {
            row.classList.add('has-meta-fmt');
            var fmtTag = document.createElement('span');
            fmtTag.className = 'column-meta-fmt';
            fmtTag.setAttribute('aria-hidden', 'true');
            fmtTag.textContent = file.meta.format_badge;
            row.appendChild(fmtTag);
        }
        if (window.JmvRecyclePending && window.JmvRecyclePending.indexOf(row.dataset.managePath) !== -1) {
            window.setRecycleItemPending(row, true);
        }
        return row;
    }

    function renderColumn(path, active, batchSelection) {
        var entry = state.cache[path] || { status: 'loading', files: [] };
        var column = document.createElement('section');
        column.className = 'finder-column' + (active ? ' is-active' : '');
        column.dataset.path = path;
        column.setAttribute('aria-label', '目录 ' + basename(path));

        var head = document.createElement('div');
        head.className = 'finder-column-head';
        var title = document.createElement('div');
        title.className = 'finder-column-title';
        title.title = path;
        title.textContent = basename(path);
        var count = document.createElement('div');
        count.className = 'finder-column-count';
        var keyword = active ? String(elements().filter && elements().filter.value || '').trim().toLowerCase() : '';
        var sortedFiles = entry.status === 'ready'
            ? sortColumnFiles(entry.files, effectiveSortFor(path, entry))
            : [];
        var filteredFiles = entry.status === 'ready'
            ? sortedFiles.filter(function (file) {
                if (!keyword) return true;
                var meta = file.meta;
                return matchesFileQuery(keyword, file.name, meta ? (meta.display_title || meta.name) : '',
                    meta ? meta.authors.join(', ') : '', meta ? meta.tags.join(', ') : '',
                    meta ? meta.album_id : file.inferred_jm_id || '');
            })
            : [];
        if (entry.status === 'ready') {
            count.textContent = keyword ? (filteredFiles.length + '/' + entry.files.length + ' 项') : (entry.files.length + ' 项');
        }
        head.appendChild(title);
        head.appendChild(count);
        column.appendChild(head);

        var list = document.createElement('div');
        list.className = 'finder-column-list';
        list.setAttribute('role', batchSelection ? 'group' : 'listbox');
        list.setAttribute('aria-label', basename(path) + ' 的内容');
        if (entry.status === 'loading') {
            list.appendChild(makeLoadingSkeleton());
        } else if (entry.status === 'error') {
            list.appendChild(makeState(entry.error || '目录加载失败', path, true));
        } else {
            var files = filteredFiles;
            if (!files.length) {
                list.appendChild(makeState(keyword ? '没有匹配的文件或文件夹' : '当前目录没有文件或文件夹', path, false));
            } else if (batchSelection) {
                files.forEach(function (file) {
                    list.appendChild(makeBatchEntry(file, batchSelection.has(file.manage_quoted_path)));
                });
            } else {
                var selectedKey = selectedItemKey(path, files);
                var hasVisibleSelection = files.some(function (file) {
                    return selectedKey === itemKey(file);
                });
                files.forEach(function (file, index) {
                    var selected = selectedKey === itemKey(file);
                    var tabStop = active && (selected || (!hasVisibleSelection && index === 0));
                    list.appendChild(makeEntry(path, file, selected, tabStop, active));
                });
            }
        }
        column.appendChild(list);
        return column;
    }

    function renderPlaceholderColumn() {
        var column = document.createElement('section');
        column.className = 'finder-column is-placeholder';
        column.setAttribute('aria-hidden', 'true');
        return column;
    }

    var previousVisiblePaths = [];
    var lastActivePath = '';
    function render() {
        if (!state.active) return;
        var controls = elements();
        if (!controls.track) return;
        var activePath = getActivePath();
        if (lastActivePath && !samePath(activePath, lastActivePath) && controls.filter && controls.filter.value) {
            controls.filter.value = '';
            var filterClear = document.getElementById('filterClear');
            if (filterClear) filterClear.hidden = true;
        }
        lastActivePath = activePath;
        // 渲染前记录既有各列滚动位置，避免重建回顶
        var savedScroll = {};
        controls.track.querySelectorAll('.finder-column[data-path]').forEach(function (col) {
            var listEl = col.querySelector('.finder-column-list');
            if (listEl) savedScroll[normalized(col.dataset.path)] = listEl.scrollTop;
        });
        var paths = visibleTrail();
        var prevSet = {};
        previousVisiblePaths.forEach(function (p) { prevSet[normalized(p)] = true; });
        controls.view.style.setProperty('--column-count', String(state.visibleLimit));
        // 重排和筛选时只保留当前列仍可见的勾选，换目录不带入旧选择。
        var batchSelection = null;
        if (state.batchMode) {
            batchSelection = new Set();
            var previous = controls.track.querySelector('.finder-column.is-active');
            if (previous && previous.dataset.path === getActivePath()) {
                previous.querySelectorAll('.row-select:checked').forEach(function (box) {
                    batchSelection.add(box.dataset.path);
                });
            }
        }
        controls.track.innerHTML = '';
        paths.forEach(function (path, index) {
            var active = index === paths.length - 1;
            var colEl = renderColumn(path, active, active ? batchSelection : null);
            var key = normalized(path);
            if (previousVisiblePaths.length && !prevSet[key]) {
                colEl.classList.add('is-entering');
            }
            controls.track.appendChild(colEl);
            if (savedScroll[key]) {
                var listEl = colEl.querySelector('.finder-column-list');
                if (listEl) listEl.scrollTop = savedScroll[key];
            }
        });
        for (var index = paths.length; index < state.visibleLimit; index++) {
            controls.track.appendChild(renderPlaceholderColumn());
        }
        previousVisiblePaths = paths.slice();
        setCurrentPath(activePath);
        var activeEntry = state.cache[activePath];
        if (typeof window.syncMetaFilterBar === 'function') {
            window.syncMetaFilterBar(activeEntry && activeEntry.status === 'ready' ? activeEntry.files : []);
        }
        if (activeEntry && activeEntry.status === 'ready' && typeof window.syncSortSelectUI === 'function') {
            var activeSort = effectiveSortFor(activePath, activeEntry);
            window.syncSortSelectUI(activeSort.column, activeSort.direction);
        }
        renderColumnMetaStrip(controls.metaStrip, activeEntry, activePath);
        if (state.batchMode) updateBatchCount();
    }

    function renderColumnMetaStrip(strip, activeEntry, activePath) {
        if (!strip) return;
        var meta = activeEntry && activeEntry.status === 'ready' ? activeEntry.meta : null;
        if (!meta) {
            strip.innerHTML = '';
            strip.hidden = true;
            return;
        }
        strip.innerHTML = '';
        var left = document.createElement('div');
        left.className = 'column-meta-strip-info';
        if (meta.album_id) {
            var idBadge = document.createElement('span');
            idBadge.className = 'column-meta-strip-id';
            idBadge.textContent = 'JM' + meta.album_id;
            left.appendChild(idBadge);
        }
        var titleSpan = document.createElement('span');
        titleSpan.className = 'column-meta-strip-title';
        titleSpan.textContent = meta.name || basename(activePath);
        titleSpan.title = titleSpan.textContent;
        left.appendChild(titleSpan);
        var localCount = Number(activeEntry.dirImageCount) || 0;
        var totalPages = Number(meta.page_count) || 0;
        var statText = '';
        if (localCount > 0 && totalPages > 0 && localCount !== totalPages) {
            statText = localCount + '张 / ' + totalPages + 'P';
        } else if (totalPages > 0) {
            statText = totalPages + 'P';
        } else if (localCount > 0) {
            statText = localCount + ' 张';
        }
        if (statText) {
            var statSpan = document.createElement('span');
            statSpan.className = 'column-meta-strip-stat';
            statSpan.textContent = statText;
            left.appendChild(statSpan);
        }
        strip.appendChild(left);
        if (activeEntry.canJmView && activePath) {
            var readBtn = document.createElement('button');
            readBtn.type = 'button';
            readBtn.className = 'column-meta-strip-read';
            readBtn.textContent = '开始看本';
            readBtn.addEventListener('click', function () {
                if (typeof openJmView === 'function') openJmView(encodeURIComponent(activePath), 'dir');
            });
            strip.appendChild(readBtn);
        }
        strip.hidden = false;
    }

    function setSort(col, direction, savePref) {
        if (!state.active) return;
        var activePath = getActivePath();
        if (!activePath) return;
        var entry = state.cache[activePath];
        var nextSort = { column: col, direction: direction };
        state.sortOverrides[normalized(activePath)] = nextSort;
        if (savePref && typeof window.saveFolderSortPreference === 'function') {
            var defSort = {
                column: (entry && entry.defaultSortField) || 'date',
                direction: (entry && entry.defaultSortDir) || 'desc'
            };
            window.saveFolderSortPreference(activePath, nextSort, defSort);
        }
        render();
    }

    function loadVisible() {
        var version = ++state.requestVersion;
        render();
        return Promise.all(visibleTrail().map(function (path) {
            return ensureDirectory(path).catch(function () { return null; });
        })).then(function () {
            if (version === state.requestVersion && state.active) render();
        });
    }

    function restoreHistory(snapshot) {
        if (!snapshot || !snapshot.jmvColumn || !Array.isArray(snapshot.trail) || !snapshot.trail.length) {
            window.location.reload();
            return;
        }
        state.trail = snapshot.trail.slice();
        state.selectedByPath = Object.assign({}, snapshot.selectedByPath || {});
        state.selectedKeyByPath = Object.assign({}, snapshot.selectedKeyByPath || {});
        state.historyDepth = Number(snapshot.historyDepth) || 0;
        setCurrentPath(getActivePath());
        loadVisible().then(function () {
            if (!state.focusAfterHistory) return;
            state.focusAfterHistory = false;
            var activePath = getActivePath();
            var selected = selectedItemKey(activePath, (state.cache[activePath] || {}).files || []);
            if (selected) focusSelection(activePath, selected);
        });
    }

    function goBack(focusSelection) {
        if (state.trail.length <= 1) return false;
        ++state.requestVersion;
        var shouldFocus = Boolean(focusSelection);
        if (state.historyDepth > 0) {
            state.focusAfterHistory = shouldFocus;
            window.history.back();
            return true;
        }
        state.focusAfterHistory = false;
        var childPath = state.trail.pop();
        var parent = getActivePath();
        state.selectedByPath[parent] = childPath;
        setCurrentPath(parent);
        updateHistory(true);
        loadVisible().then(function () {
            if (!shouldFocus || !samePath(getActivePath(), parent)) return;
            window.requestAnimationFrame(function () {
                if (!samePath(getActivePath(), parent)) return;
                focusSelectedItem(parent);
            });
        });
        return true;
    }

    function getActivePath() {
        return state.trail[state.trail.length - 1] || state.initialPath;
    }

    function init() {
        if (state.initialized) return;
        var controls = elements();
        if (!controls.view) return;
        state.initialized = true;
        var savedHistory = window.history.state || {};
        state.initialPath = displayPath(controls.view.dataset.initialPath || getCurPath());
        state.rootPath = displayPath(controls.view.dataset.rootPath || state.initialPath);
        state.historyDepth = Number(savedHistory.historyDepth) || 0;
        state.trail = buildInitialTrail(state.rootPath, state.initialPath);
        restoreTrailSelection();
        if (savedHistory.jmvColumn && Array.isArray(savedHistory.trail) &&
                samePath(savedHistory.trail[savedHistory.trail.length - 1], state.initialPath)) {
            state.selectedByPath = Object.assign(state.selectedByPath, savedHistory.selectedByPath || {});
            state.selectedKeyByPath = Object.assign({}, savedHistory.selectedKeyByPath || {});
        }
        controls.back.addEventListener('click', function () { goBack(true); });
        if (controls.filter) controls.filter.addEventListener('input', function () {
            if (!state.active) return;
            updateHistory(true);
            render();
        });
        controls.track.addEventListener('scroll', closeOperationMenuForScroll, true);
        window.addEventListener('resize', function () {
            closeOperationMenuForScroll();
            recalculateVisibleLimit();
        });
        window.addEventListener('popstate', function (event) {
            if (state.active) restoreHistory(event.state);
        });
        document.addEventListener('click', function (event) {
            if (state.operationMenu && !state.operationMenu.contains(event.target) && event.target !== state.operationTrigger) {
                closeOperationMenu(false);
            }
        });
        document.addEventListener('keydown', function (event) {
            if (event.key === 'Escape' && state.operationMenu) closeOperationMenu(true);
        });
    }

    function activate() {
        init();
        var controls = elements();
        if (!controls.view) return;
        state.active = true;
        controls.view.hidden = false;
        setOperationsVisible(state.operationsVisible);
        recalculateVisibleLimit();
        setCurrentPath(getActivePath());
        updateHistory(true, { preserveQuery: true });
        return loadVisible();
    }

    function setBatchMode(enabled) {
        if (!state.active || state.batchMode === enabled) return;
        closeOperationMenu(false);
        state.batchMode = enabled;
        render();
    }

    function deactivate() {
        var controls = elements();
        if (!controls.view) return;
        controls.view.hidden = true;
        if (!state.initialized) return;
        state.active = false;
        lastActivePath = '';
        if (typeof window.syncMetaFilterBar === 'function') window.syncMetaFilterBar(null);
        if (typeof window.syncDirMetaCard === 'function') window.syncDirMetaCard();
        var pageBack = document.getElementById('btn-back');
        if (pageBack) {
            pageBack.disabled = state.initialPath.length <= 3;
            pageBack.style.opacity = pageBack.disabled ? '0.5' : '';
            pageBack.style.cursor = pageBack.disabled ? 'not-allowed' : '';
        }
        var activePath = getActivePath();
        if (activePath && !samePath(activePath, state.initialPath)) changeDir(activePath);
    }

    function removePaths(paths) {
        closeOperationMenu(false);
        Object.keys(state.cache).forEach(function(path) {
            if (paths.some(function(removed) {
                var key = normalized(path), prefix = normalized(removed);
                return key === prefix || key.indexOf(prefix + '/') === 0;
            })) { delete state.cache[path]; return; }
            var entry = state.cache[path];
            if (entry.status === 'loading') { delete state.cache[path]; return; }
            entry.files = entry.files.filter(function(file) {
                return paths.indexOf(decodeURIComponent(file.manage_quoted_path)) === -1;
            });
            if (!entry.files.some(function(file) { return itemKey(file) === state.selectedKeyByPath[path]; })) {
                delete state.selectedByPath[path];
                delete state.selectedKeyByPath[path];
            }
        });
        var removedLevel = state.trail.findIndex(function(path, index) {
            return index > 0 && paths.some(function(removed) { return samePath(path, removed); });
        });
        if (removedLevel > 0) {
            ++state.requestVersion;
            state.trail = state.trail.slice(0, removedLevel);
            setCurrentPath(getActivePath());
            updateHistory(true);
        }
        if (state.active) loadVisible();
    }

    window.JmvColumnView = {
        activate: activate,
        deactivate: deactivate,
        setBatchMode: setBatchMode,
        getActivePath: getActivePath,
        goBack: goBack,
        setOperationsVisible: setOperationsVisible,
        setSort: setSort,
        isActive: function () { return state.active; },
        retryPath: retryPath,
        removePaths: removePaths
    };
})();
