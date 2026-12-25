$(document).ready(function () {
    // State
    let currentPath = INITIAL_PATH || DEFAULT_PATH;
    let currentArchiveState = {
        isArchive: false,
        isReadOnly: false,
        archiveLocked: false,
        archivePath: '',
        archiveName: '',
        archiveHasPassword: false,
    };
    let pendingUnlockAction = null;
    let spaUnlockRequestToken = 0;
    const BOOKMARKS_KEY = 'plugin_jm_bookmarks';

    console.log('JM View SPA v2.6 (Rich List & Hover Preview)');

    // Init
    initContextMenu();
    initResizer();
    loadDirectory(currentPath, false);
    renderBookmarks(); // Pre-render if using sidebar

    if ($('#hoverPreview').length === 0) {
        $('body').append('<div id="hoverPreview" class="hover-preview"></div>');
    }
    // updateBookmarkIconState will be called by loadDirectory success, so we are good.

    // Event Listeners
    window.onpopstate = function (event) {
        if (event.state && event.state.path) {
            loadDirectory(event.state.path, false);
        } else {
            loadDirectory(DEFAULT_PATH, false);
        }
    };

    $('#btn-refresh').click(() => loadDirectory(currentPath, true));
    $('#btn-parent-dir').click(() => goParentDir());
    $('#btn-home').click(() => loadDirectory(DEFAULT_PATH));
    $('#btn-view-album').click(() => loadAlbum(currentPath));
    $('#btn-back-legacy').click(() => {
        window.location.href = '/?path=' + encodeURIComponent(currentPath);
    });
    $('#btn-archive-forget').click(() => {
        if (!currentArchiveState.archivePath) return;
        $.ajax({
            url: '/api/archive/forget',
            method: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ path: currentArchiveState.archivePath }),
            success: function () {
                loadDirectory(currentPath, false);
            },
            error: function (err) {
                alert('清除密码失败: ' + (err.responseJSON?.error || err.statusText));
            }
        });
    });

    function openSpaUnlockModal(archivePath, archiveName, onUnlocked) {
        const token = ++spaUnlockRequestToken;
        pendingUnlockAction = { archivePath, onUnlocked, token };
        $('#spaUnlockName').text(archiveName || archivePath);
        $('#spaUnlockInput').val('');
        $('#spaUnlockRemember').prop('checked', true);
        $('#spaUnlockSubmit').prop('disabled', false);
        $('#spaUnlockError').hide().text('');
        $('#spaArchiveUnlockOverlay').fadeIn(120, () => $('#spaUnlockInput').focus());
    }

    function closeSpaUnlockModal() {
        spaUnlockRequestToken += 1;
        $('#spaUnlockInput').val('');
        $('#spaUnlockError').hide().text('');
        $('#spaUnlockSubmit').prop('disabled', false);
        $('#spaArchiveUnlockOverlay').fadeOut(120);
        pendingUnlockAction = null;
    }

    $('#spaUnlockCancel').click(() => closeSpaUnlockModal());
    $('#spaArchiveUnlockOverlay').click(function (e) {
        if (e.target === this) closeSpaUnlockModal();
    });
    $(document).on('keydown', function (e) {
        if (e.key === 'Escape' && $('#spaArchiveUnlockOverlay').is(':visible')) {
            closeSpaUnlockModal();
        }
    });
    $('#spaUnlockForm').on('submit', function (e) {
        e.preventDefault();
        if (!pendingUnlockAction) return;
        const pwd = $('#spaUnlockInput').val();
        if (!pwd) return;
        const remember = $('#spaUnlockRemember').is(':checked');
        const target = pendingUnlockAction;
        const reqToken = ++spaUnlockRequestToken;
        target.token = reqToken;
        $('#spaUnlockSubmit').prop('disabled', true);
        $('#spaUnlockError').hide().text('');
        $.ajax({
            url: '/api/archive/unlock',
            method: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ path: target.archivePath, password: pwd, remember }),
            success: function () {
                if (reqToken !== spaUnlockRequestToken) return;
                $('#spaUnlockSubmit').prop('disabled', false);
                closeSpaUnlockModal();
                if (typeof target.onUnlocked === 'function') target.onUnlocked();
            },
            error: function (err) {
                if (reqToken !== spaUnlockRequestToken) return;
                $('#spaUnlockSubmit').prop('disabled', false);
                $('#spaUnlockError').text(err.responseJSON?.error || '密码错误，请重试').show();
            }
        });
    });

    function updateArchiveHeaderUI() {
        $('#spaArchiveBadge').toggle(Boolean(currentArchiveState.isArchive && currentArchiveState.isReadOnly));
        $('#btn-archive-forget').toggle(Boolean(currentArchiveState.isArchive && currentArchiveState.archiveHasPassword));
    }

    // Path Input Navigation & Autocomplete
    const $pathInput = $('#currentPathDisplay');
    const $suggestions = $('#pathSuggestions');
    let suggestionDebounce;
    let cachedDir = null;
    let cachedFiles = [];

    $pathInput.on('keydown', function (e) {
        const $items = $suggestions.find('li');
        let activeIdx = $items.index($items.filter('.active'));

        if (e.key === 'ArrowDown') {
            e.preventDefault();
            if ($items.length > 0) {
                if (activeIdx < $items.length - 1) activeIdx++;
                else activeIdx = 0; // Cycle to top

                $items.removeClass('active');
                const $active = $items.eq(activeIdx).addClass('active');
                // Scroll into view if needed
                if ($active.length) {
                    $active[0].scrollIntoView({ block: 'nearest' });
                }
            }
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            if ($items.length > 0) {
                if (activeIdx > 0) activeIdx--;
                else activeIdx = $items.length - 1; // Cycle to bottom

                $items.removeClass('active');
                const $active = $items.eq(activeIdx).addClass('active');
                if ($active.length) {
                    $active[0].scrollIntoView({ block: 'nearest' });
                }
            }
        } else if (e.key === 'Enter') {
            // Check if an item is active
            if (activeIdx !== -1) {
                e.preventDefault();
                // Trigger click on the ACTIVE item
                $items.eq(activeIdx).trigger('click');
                return;
            }

            const path = $(this).val();
            if (path) {
                $suggestions.hide();
                $(this).blur();
                loadDirectory(path);
            }
        }
    });

    $pathInput.on('input focus', function () {
        const val = $(this).val();
        clearTimeout(suggestionDebounce);

        suggestionDebounce = setTimeout(() => {
            handleAutocomplete(val);
        }, 300);
    });

    // Hide when clicking outside
    $(document).on('click', function (e) {
        if (!$.contains($('.path-input-wrapper')[0], e.target)) {
            $suggestions.hide();
        }
    });

    function handleAutocomplete(inputVal) {
        if (!inputVal) {
            $suggestions.hide();
            return;
        }

        // Determine parent dir and query
        // Handle Windows and Unix separators
        const sep = inputVal.includes('/') ? '/' : '\\';
        let parentDir, query;

        // E.g. "D:\Downloads\Ani"
        const lastSepIndex = Math.max(inputVal.lastIndexOf('/'), inputVal.lastIndexOf('\\'));

        if (lastSepIndex === -1) {
            // Treat specific drive letters like 'C:'
            if (inputVal.endsWith(':')) {
                parentDir = inputVal + '\\';
                query = '';
            } else {
                // No separator? Maybe root or just typing name?
                // Assume relative to nothing? Hard to say. 
                // Let's assume we need to list drives or fail.
                // For safety, if length > 1 and looks like drive:
                if (/^[a-zA-Z]:$/.test(inputVal)) {
                    parentDir = inputVal + '\\';
                    query = '';
                } else {
                    $suggestions.hide();
                    return;
                }
            }
        } else {
            parentDir = inputVal.substring(0, lastSepIndex);
            // Handle root case "D:\" -> parent is "D:" which is weird in some APIs, 
            // but usually "D:\" is better.
            if (parentDir.endsWith(':')) parentDir += sep;

            // If input is exactly "D:\" then query is empty
            if (lastSepIndex === inputVal.length - 1) {
                query = '';
                // Fix parentDir to include the slash if it was stripped?
                // Actually substring(0, index) excludes slash.
                // So for "D:\" -> parent "D:", query ""
                parentDir = inputVal.substring(0, lastSepIndex + 1);
            } else {
                query = inputVal.substring(lastSepIndex + 1).toLowerCase();
                parentDir = inputVal.substring(0, lastSepIndex + 1);
            }
        }

        // Fetch if needed
        if (cachedDir !== parentDir) {
            $.ajax({
                url: '/api/list_files',
                data: { path: parentDir },
                method: 'GET',
                success: function (res) {
                    cachedDir = parentDir;
                    // Filter only dirs
                    cachedFiles = (res.files || []).filter(f => f.type === 'dir' || f.type === 'jm');
                    renderSuggestions(cachedFiles, query, parentDir);
                },
                error: function () {
                    // Fail silently or clear
                    cachedFiles = [];
                    cachedDir = null;
                }
            });
        } else {
            renderSuggestions(cachedFiles, query, parentDir);
        }
    }

    function renderSuggestions(files, query, parentPath) {
        // Files are children of parentPath. 
        // If the user has typed a valid path that equals parentPath (so query is empty), we should offer a way to "Confirm/Go" to parentPath.
        // OR if the user is typing, we show children.

        const matches = files.filter(f => f.name.toLowerCase().startsWith(query));

        $suggestions.empty();

        // 1. Confirm Option (Only if we are likely at a valid path or user wants to submit current input)
        // logic: if query is empty, it means input ends with slash (likely a dir). 
        // We can add a "Go to <parentPath>" item.
        if (query === '' && parentPath) {
            // Only show confirm if the path in input is NOT different from currentPath (meaning user hasn't moved yet)
            const inputVal = $pathInput.val();

            // Utility to decode HTML entities (e.g. for paths with special chars)
            const decodeHtml = (html) => {
                const txt = document.createElement("textarea");
                txt.innerHTML = html;
                return txt.value;
            };

            // Normalize slashes for comparison
            const normInput = inputVal.replace(/[\\/]+$/, '').replace(/\\/g, '/');
            // Decode currentPath 
            const decodedCurrent = decodeHtml(currentPath);
            const normCurrent = decodedCurrent.replace(/[\\/]+$/, '').replace(/\\/g, '/');

            // console.log(normInput, normCurrent); 

            if (normInput !== normCurrent) {
                const $start = $('<li class="autocomplete-item confirm-item">')
                    .attr('data-path', parentPath)
                    .append('<i class="fas fa-check-circle" style="color: #10b981;"></i>')
                    .append($('<span>').text('确认'));
                $start.on('mousedown click', function (e) {
                    e.preventDefault();
                    if ($pathInput) $pathInput.blur(); // Focus away
                    loadDirectory(parentPath);
                    $suggestions.hide();
                });
                $suggestions.append($start);
            }
        }

        // Always show ".." to go up, if we are not at root (logic could be refined but always showing is safe enough)
        // Only show if query doesn't conflict with it significantly? 
        // Actually best to show it if matches is empty OR if query is empty or starts with '.'
        // Let's just prepend it if parentPath has a parent.

        let parentOfParent = null;
        if (parentPath) {
            const sep = parentPath.includes('/') ? '/' : '\\';
            // parentPath usually ends with slash due to handleAutocomplete logic
            let clean = parentPath;
            if (clean.endsWith(sep)) clean = clean.slice(0, -1);

            const lastSep = Math.max(clean.lastIndexOf('/'), clean.lastIndexOf('\\'));
            if (lastSep > 0) {
                parentOfParent = clean.substring(0, lastSep + 1);
            } else if (clean.endsWith(':')) {
                // Root drive, no parent usually
            }
        }

        if (parentOfParent && (query === '' || '..'.startsWith(query))) {
            const $li = $(`
                <li class="autocomplete-item">
                    <i class="fas fa-level-up-alt" style="color: #6b7280;"></i>
                    <span>..</span>
                </li>
            `);
            $li.click(function () {
                $pathInput.val(parentOfParent);
                $pathInput.focus();
                $suggestions.hide();
                handleAutocomplete(parentOfParent);
            });
            $suggestions.append($li);
        }

        if (matches.length === 0 && $suggestions.children().length === 0) {
            $suggestions.hide();
            return;
        }

        matches.slice(0, 10).forEach(f => {
            const $li = $('<li class="autocomplete-item">')
                .append('<i class="fas fa-folder"></i>')
                .append($('<span>').text(f.name || ''));

            $li.click(function () {
                let newVal = f.path;

                // Direct navigation as requested
                $pathInput.val(newVal);
                if ($pathInput) $pathInput.blur(); // Focus away
                $suggestions.hide();
                loadDirectory(newVal);
            });
            $suggestions.append($li);
        });

        $suggestions.show();
    }

    // Bookmark Events
    $('#btn-add-bookmark').click(() => toggleCurrentBookmark());
    $('#btn-show-bookmarks').click(() => showBookmarksDrawer());
    $('#btnCloseBookmarks, #bookmarksOverlay').click(() => hideBookmarksDrawer());


    /**
     * Load Directory Content
     * @param {string} path 
     * @param {boolean} pushState 
     */
    function loadDirectory(path, pushState = true) {
        // If empty path, use default
        if (!path) path = DEFAULT_PATH;

        $.ajax({
            url: '/api/list_files',
            data: { path: path },
            method: 'GET',
            success: function (res) {
                currentPath = res.currentPath;
                currentArchiveState = {
                    isArchive: Boolean(res.isArchive),
                    isReadOnly: Boolean(res.isReadOnly),
                    archiveLocked: Boolean(res.archiveLocked),
                    archivePath: res.archivePath || '',
                    archiveName: res.archiveName || '',
                    archiveHasPassword: Boolean(res.archiveHasPassword),
                };
                updateBreadcrumb(currentPath);
                updateArchiveHeaderUI();

                if (res.archiveLocked) {
                    const $list = $('#fileList');
                    $list.empty().append('<li class="file-item spa-locked-hint"><i class="fas fa-lock"></i> 压缩包已加密，请输入密码解锁</li>');
                    openSpaUnlockModal(res.archivePath || currentPath, res.archiveName || '', () => {
                        loadDirectory(currentPath, false);
                    });
                } else {
                    renderFileList(res.files || []);
                }
                updateBookmarkIconState();

                if (pushState) {
                    history.pushState({ path: currentPath }, '', '/spa?path=' + encodeURIComponent(currentPath));
                }
            },
            error: function (err) {
                alert('Failed to load directory: ' + path);
                console.error(err);
            }
        });
    }

    /**
     * Render the File List in Sidebar
     * @param {Array} files 
     */
    function renderFileList(files) {
        const $list = $('#fileList');
        $list.empty();
        $('#hoverPreview').hide().empty();

        if (files.length === 0) {
            $list.append('<li class="file-item">Empty Directory</li>');
            return;
        }

        files.forEach(file => {
            // Determine Icon and Click Action
            let iconClass = 'fa-file';
            let clickAction, typeStr;

            // Priority 1: Directories & Archives (Navigate)
            if (file.type.includes('dir')) {
                iconClass = file.is_archive && !file.is_archive_entry
                    ? (file.archive_locked ? 'fa-lock' : 'fa-file-archive')
                    : 'fa-folder';
                typeStr = 'dir';
                if (file.archive_locked) {
                    clickAction = () => openSpaUnlockModal(file.archive_path || file.path, file.name, () => {
                        loadDirectory(file.path);
                    });
                } else {
                    clickAction = () => loadDirectory(file.path);
                }
            }
            // Priority 2: Files (Check extension)
            else {
                typeStr = 'file';
                if (isImageFile(file.name)) {
                    iconClass = 'fa-image'; // Use image icon
                    // Image: View in right pane
                    clickAction = () => loadSingleImage(file.path, file.name);

                    // For single image files, use themselves as reference for thumbnail
                    if (!file.first_img_url) {
                        file.first_img_url = file.path;
                    }
                } else {
                    // Other: Open/Download
                    clickAction = () => window.open(file.href, '_blank');
                }
            }

            if (file.is_link) {
                iconClass = 'fa-link';
            }

            // Thumbnail Logic
            const $thumb = $('<div class="file-thumb">');
            let thumbSrc = '';
            if (file.first_img_url && !file.is_link) {
                if (typeof file.first_img_url === 'object') {
                    thumbSrc = file.first_img_url.data_thumb || file.first_img_url.data_original || '';
                } else if (typeof file.first_img_url === 'string') {
                    thumbSrc = `/api/thumb?path=${encodeURIComponent(file.first_img_url)}`;
                }
            }
            if (thumbSrc) {
                $thumb.append($('<img alt="thumb" loading="lazy" />').attr('src', thumbSrc));
            } else {
                $thumb.append($('<i>').addClass('fas').addClass(iconClass));
            }

            const $fileName = $('<div class="file-name">').text(file.name || '');
            if (file.is_archive && !file.is_archive_entry) {
                $fileName.append($('<span class="spa-archive-tag">').text(file.archive_format || 'ZIP'));
                if (file.archive_locked) {
                    $fileName.append($('<span class="spa-archive-lock-tag">').append('<i class="fas fa-lock"></i>'));
                }
            }

            const $fileInfo = $('<div class="file-info">').append($fileName);
            if (file.is_link) {
                const targetPathText = file.target_path || '';
                const $linkTarget = $('<div class="file-link-target">')
                    .attr('title', targetPathText)
                    .append('<i class="fas fa-arrow-right"></i>')
                    .append(document.createTextNode(targetPathText));
                $fileInfo.append($linkTarget);
            }

            const $fileMeta = $('<div class="file-meta">').append($('<span>').text(file.size || ''));
            if (file.ctime) {
                $fileMeta.append($('<span>').text(`• ${file.ctime}`));
            }
            $fileInfo.append($fileMeta);

            const $li = $('<li class="file-item">')
                .attr('data-type', typeStr)
                .attr('title', file.name || '')
                .attr('data-path', file.path || '')
                .append($thumb, $fileInfo);

            // Left Click Handler
            $li.click(function () {
                $('.file-item').removeClass('active');
                $(this).addClass('active');
                $('#hoverPreview').hide().empty();
                clickAction();
            });

            // Right Click (Context Menu) Handler
            $li.on('contextmenu', function (e) {
                e.preventDefault();
                $('.file-item').removeClass('active');
                $(this).addClass('active');

                showContextMenu(
                    e.pageX,
                    e.pageY,
                    file.is_link ? file.link_path : file.path,
                    file.name,
                    typeStr,
                    currentPath
                );
            });

            // Hover Preview Logic (Folders Only)
            if ((typeStr === 'dir' || typeStr === 'jm') && file.first_img_url) {
                let hoverTimeout;
                const $preview = $('#hoverPreview');

                $li.hover(
                    function (e) {
                        // Mouse Enter
                        hoverTimeout = setTimeout(() => {
                            let src;
                            if (typeof file.first_img_url === 'object' && file.first_img_url.data_original) {
                                src = file.first_img_url.data_original;
                            } else {
                                const stringPath = typeof file.first_img_url === 'string' ? file.first_img_url : file.path;
                                src = `/view_file?path=${encodeURIComponent(stringPath)}`;
                            }

                            $preview.empty().append($('<img />').attr('src', src));

                            // Calculate position: to the right of sidebar
                            const rect = this.getBoundingClientRect();
                            const top = Math.min(rect.top, window.innerHeight - 300); // Prevent overflow bottom

                            $preview.css({
                                top: top + 'px',
                                left: (rect.right + 10) + 'px',
                                display: 'block'
                            });
                        }, 500); // 500ms delay
                    },
                    function () {
                        // Mouse Leave
                        clearTimeout(hoverTimeout);
                        $preview.hide().empty();
                    }
                );
            }

            $list.append($li);
        });
    }

    /**
     * Context Menu Logic
     */
    function initContextMenu() {
        // Remove existing if any (cleanup)
        $('#ctxBackdrop, #ctxMenu').remove();

        $('body').append(`
            <div class="context-menu-backdrop" id="ctxBackdrop"></div>
            <div class="context-menu" id="ctxMenu" style="display:none;">
                <div class="context-menu-item" id="ctxOpenAlbum">
                    <i class="fas fa-book-open"></i> 以本子模式打开
                </div>
                <div class="context-menu-item" id="ctxDeletePath" style="color: #ef4444;">
                    <i class="fas fa-trash-alt"></i> 移入回收站
                </div>
            </div>
        `);

        $('#ctxBackdrop').click(function () {
            hideContextMenu();
        });

        $('#ctxOpenAlbum').click(function () {
            const path = $('#ctxMenu').data('target-path');
            const parentPath = $('#ctxMenu').data('parent-path');
            const type = $('#ctxMenu').data('target-type');

            const openPath = (type === 'file' && parentPath) ? parentPath : path;
            if (openPath) {
                loadAlbum(openPath);
                hideContextMenu();
            }
        });

        $('#ctxDeletePath').click(function () {
            const path = $('#ctxMenu').data('target-path');
            const name = $('#ctxMenu').data('target-name');
            if (path) {
                let confirmRecycle = false;
                try {
                    const preference = localStorage.getItem('jmv-confirm-recycle');
                    confirmRecycle = preference === '1' || preference === 'true';
                } catch (error) {}
                if (!confirmRecycle || confirm(`确定要移入回收站 "${name}" 吗？（可在服务器电脑的回收站中恢复）`)) {
                    $.ajax({
                        url: '/api/delete',
                        method: 'POST',
                        data: { path: path },
                        success: function (res) {
                            hideContextMenu();
                            loadDirectory(currentPath, false);
                        },
                        error: function (err) {
                            alert('移入回收站失败: ' + (err.responseJSON?.error || err.statusText));
                        }
                    });
                } else {
                    hideContextMenu();
                }
            }
        });
    }

    function showContextMenu(x, y, path, name, type, parentPath) {
        $('#ctxMenu').data('target-path', path);
        $('#ctxMenu').data('target-name', name);
        $('#ctxMenu').data('target-type', type);
        $('#ctxMenu').data('parent-path', parentPath);

        $('#ctxOpenAlbum').show();
        $('#ctxDeletePath').toggle(!currentArchiveState.isReadOnly);

        $('#ctxMenu').css({
            top: y + 'px',
            left: x + 'px'
        }).show();
        $('#ctxBackdrop').show();
    }

    function hideContextMenu() {
        $('#ctxMenu').hide();
        $('#ctxBackdrop').hide();
    }

    /**
     * Resizer Logic
     */
    function initResizer() {
        const resizer = document.getElementById('dragMe');
        const leftSide = document.getElementById('fileSidebar');

        if (!resizer || !leftSide) return;

        let x = 0;
        let leftWidth = 0;

        const mouseDownHandler = function (e) {
            x = e.clientX;
            leftWidth = leftSide.getBoundingClientRect().width;

            document.addEventListener('mousemove', mouseMoveHandler);
            document.addEventListener('mouseup', mouseUpHandler);
            resizer.classList.add('resizing');
            $('body').css('cursor', 'col-resize');
        };

        const mouseMoveHandler = function (e) {
            const dx = e.clientX - x;
            const newLeftWidth = leftWidth + dx;

            if (newLeftWidth > 150 && newLeftWidth < window.innerWidth * 0.6) {
                leftSide.style.width = `${newLeftWidth}px`;
            }
        };

        const mouseUpHandler = function () {
            document.removeEventListener('mousemove', mouseMoveHandler);
            document.removeEventListener('mouseup', mouseUpHandler);
            resizer.classList.remove('resizing');
            $('body').css('cursor', '');
        };

        resizer.addEventListener('mousedown', mouseDownHandler);
    }

    function isImageFile(filename) {
        if (!filename) return false;
        const ext = filename.split('.').pop().toLowerCase();
        return ['jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp', 'avif', 'jfif'].includes(ext);
    }

    /**
     * Load Single Image
     */
    function loadSingleImage(path, name) {
        // Construct a fake image object
        const imgObj = {
            filename: name,
            data_original: `/view_file?path=${encodeURIComponent(path)}`
        };
        renderImages([imgObj]);
    }

    /**
     * Load Album Images into Main Viewer
     * @param {string} path 
     */
    function loadAlbum(path) {
        // Show loading state
        $('#imageContainer').hide().empty();
        $('.viewer-placeholder').html('<i class="fas fa-spinner fa-spin"></i><p>Loading Album...</p>').show();

        $.ajax({
            url: '/api/album_images',
            data: { path: path },
            method: 'GET',
            success: function (res) {
                renderImages(res.images);
            },
            error: function (err) {
                if (err.status === 403 && err.responseJSON?.code === 'ARCHIVE_LOCKED') {
                    const ap = err.responseJSON.archivePath || path;
                    const an = err.responseJSON.archiveName || '';
                    openSpaUnlockModal(ap, an, () => loadAlbum(path));
                    $('.viewer-placeholder').html('<i class="fas fa-lock"></i><p>压缩包已加密，请输入密码解锁</p>').show();
                    return;
                }
                $('.viewer-placeholder').html('<i class="fas fa-exclamation-triangle"></i><p>Error loading album</p>').show();
            }
        });
    }

    /**
     * Render Images
     * @param {Array} images 
     */
    function renderImages(images) {
        $('.viewer-placeholder').hide();
        const $container = $('#imageContainer');
        $container.empty().show();

        if (!images || images.length === 0) {
            $container.html('<div style="color:white;text-align:center;padding:2rem;">No images found</div>');
            return;
        }

        // Lazy Load Observer
        const observer = new IntersectionObserver((entries, obs) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    const img = entry.target;
                    const src = img.getAttribute('data-src');
                    if (src) {
                        img.src = src;
                        img.removeAttribute('data-src');
                    }
                    obs.unobserve(img);
                }
            });
        }, {
            rootMargin: '500px 0px', // Preload more aggressively
            threshold: 0.01
        });

        images.forEach(img => {
            const $img = $('<img class="comic-page" loading="lazy" />')
                .attr('data-src', img.data_original || '')
                .attr('alt', img.filename || '');
            $container.append($img);
            observer.observe($img[0]);
        });

        // Scroll to top
        $('#mainViewer').scrollTop(0);

        // Inject Menu
        injectFloatingMenu(images);
    }

    /**
     * Floating Menu Logic
     */
    function injectFloatingMenu(images) {
        // Remove existing
        $('.menu-bolock').remove();

        const menuHtml = `
        <div class="menu-bolock" style="display:block;">
            <ul style="list-style:none; padding:0;">
                <li>
                    <a href="javascript:void(0)" id="menuToggle"><i class="fas fa-sort-down"></i><span>双击隐藏</span></a>
                </li>
            </ul>
            <ul class="menu-bolock-ul" style="list-style:none; padding:0;">
                 <li style="margin-top: 15px;">
                    <a href="javascript:void(0)" id="menuLoadAll"><i class="fas fa-download"></i><span>加载全部</span></a>
                </li>
                <li>
                    <a href="javascript:void(0)" id="menuOpenExplorer"><i class="fas fa-folder-open"></i><span>打开文件夹</span></a>
                </li>
                <li>
                    <a href="javascript:void(0)" id="menuTop"><i class="far fa-caret-square-up"></i><span>回到顶端</span></a>
                </li>
                <li>
                    <a href="javascript:void(0)" id="menuBottom"><i class="far fa-caret-square-down"></i><span>跳到最后</span></a>
                </li>
                <div>
                     <select id="pageselect">
                        ${images.map((img, idx) => `<option value="${idx}">${idx + 1}/${images.length}</option>`).join('')}
                    </select>
                </div>
            </ul>
        </div>
        `;

        $('#mainViewer').append(menuHtml);

        const $menu = $('.menu-bolock');

        // Double Click to Toggle
        $('#mainViewer').off('dblclick').on('dblclick', function (e) {
            if ($(e.target).closest('.menu-bolock').length) return;
            $menu.toggle();
        });

        // Menu Handlers
        $('#menuToggle').click(() => $menu.hide());

        $('#menuOpenExplorer').click(() => {
            $.ajax({
                url: '/api/open_file',
                data: { path: currentPath },
                method: 'GET',
                success: function (res) {
                    // Feedback?
                    // console.log('Opened');
                },
                error: function (err) {
                    console.error('Failed to open explorer', err);
                }
            });
        });

        $('#menuLoadAll').click(() => {
            // Load all remaining images
            $('#imageContainer img').each(function () {
                const src = $(this).attr('data-src');
                if (src) {
                    $(this).attr('src', src).removeAttr('data-src');
                }
            });

        });

        $('#menuTop').click(() => {
            $('#mainViewer').animate({ scrollTop: 0 }, 300);
        });

        $('#menuBottom').click(() => {
            const d = document.getElementById('mainViewer');
            $(d).animate({ scrollTop: d.scrollHeight }, 300);
        });

        // Page Select
        $('#pageselect').change(function () {
            const idx = $(this).val();
            const $img = $('#imageContainer img').eq(idx);
            if ($img.length) {
                $img[0].scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
        });

        // Sync Page Select on Scroll
        const $viewer = $('#mainViewer');
        let scrollTimeout;
        $viewer.off('scroll.menu').on('scroll.menu', function () {
            if (scrollTimeout) clearTimeout(scrollTimeout);
            scrollTimeout = setTimeout(() => {
                const viewerTop = $viewer.scrollTop();
                const viewerHeight = $viewer.height();

                let found = -1;
                // Optimization: Binary search would be better, but linear is ok for <1000 items usually
                // Or just sample.
                $('#imageContainer img').each(function (index) {
                    // offsetTop is relative to the container usually?
                    // Verify context
                    const imgTop = this.offsetTop;
                    // We want image that is roughly at scrollTop.
                    if (imgTop >= viewerTop - viewerHeight / 2) {
                        found = index;
                        return false;
                    }
                });

                if (found !== -1) {
                    $('#pageselect').val(found);
                }
            }, 100); // Debounce 100ms
        });
    }

    /* Utils */
    function updateBreadcrumb(path) {
        // Decode entities just in case backend returned them encoded
        const decodeHtml = (html) => {
            const txt = document.createElement("textarea");
            txt.innerHTML = html;
            return txt.value;
        };

        $('#currentPathDisplay').val(decodeHtml(path));
    }

    function resetViewer() {
        $('#imageContainer').hide().empty();
        $('.viewer-placeholder').html(`
             <i class="fas fa-book-open"></i>
             <p>请在左侧选择一个相册(本子)进行阅读，或点击单个图片预览</p>
        `).show();
        $('.menu-bolock').remove();
    }

    function goParentDir() {
        let path = String(currentPath || '').replace(/\\/g, '/');
        const sepIdx = path.indexOf('::');
        if (sepIdx !== -1) {
            const archivePart = path.slice(0, sepIdx);
            const innerPart = path.slice(sepIdx + 2).replace(/^\/+|\/+$/g, '');
            if (!innerPart) {
                const lastSlash = archivePart.lastIndexOf('/');
                loadDirectory(lastSlash > 0 ? archivePart.slice(0, lastSlash) : archivePart);
                return;
            }
            const innerSlash = innerPart.lastIndexOf('/');
            loadDirectory(innerSlash > 0 ? (archivePart + '::' + innerPart.slice(0, innerSlash)) : archivePart);
            return;
        }
        if (path.endsWith('/')) path = path.slice(0, -1);
        const lastSlash = path.lastIndexOf('/');
        if (lastSlash > 0) {
            let parent = path.substring(0, lastSlash);
            if (/^[a-zA-Z]:$/.test(parent)) parent += '/';
            loadDirectory(parent);
        } else {
            loadDirectory(path);
        }
    }

    /* Bookmarks Logic */
    function getBookmarks() {
        try {
            const stored = localStorage.getItem(BOOKMARKS_KEY);
            return stored ? JSON.parse(stored) : [];
        } catch (e) { return []; }
    }

    function saveBookmarks(bookmarks) {
        localStorage.setItem(BOOKMARKS_KEY, JSON.stringify(bookmarks));
        renderBookmarks();
    }

    function toggleCurrentBookmark() {
        if (!currentPath) return;
        const bookmarks = getBookmarks();
        const idx = bookmarks.findIndex(b => b.path === currentPath);

        if (idx !== -1) {
            // Exists -> Remove
            bookmarks.splice(idx, 1);
            saveBookmarks(bookmarks);
            // Feedback
            /* updateBookmarkIconState(false); - handled by updateBookmarkIconState logic if called */
            $('#btn-add-bookmark').html('<i class="far fa-star"></i>');
        } else {
            // Not Exists -> Add
            bookmarks.unshift({ path: currentPath, timestamp: new Date().toISOString() });
            saveBookmarks(bookmarks);
            // Feedback
            $('#btn-add-bookmark').html('<i class="fas fa-star" style="color: #f59e0b;"></i>');
        }
    }

    function updateBookmarkIconState() {
        const bookmarks = getBookmarks();
        const exists = bookmarks.some(b => b.path === currentPath);
        if (exists) {
            $('#btn-add-bookmark').html('<i class="fas fa-star" style="color: #f59e0b;"></i>').attr('title', '取消收藏');
        } else {
            $('#btn-add-bookmark').html('<i class="far fa-star"></i>').attr('title', '收藏当前目录');
        }
    }

    function deleteBookmark(idx) {
        if (!confirm('确认删除此收藏?')) return;
        const bookmarks = getBookmarks();
        bookmarks.splice(idx, 1);
        saveBookmarks(bookmarks);
    }

    function renderBookmarks() {
        const bookmarks = getBookmarks();
        const $list = $('#bookmarksList');
        $list.empty();

        if (bookmarks.length === 0) {
            $list.html('<li style="padding:1rem;text-align:center;color:#999">暂无收藏</li>');
            return;
        }

        bookmarks.forEach((b, i) => {
            const timeStr = new Date(b.timestamp).toLocaleString();
            const $link = $('<div class="bookmark-link">')
                .attr('title', b.path || '')
                .append($('<div class="bookmark-path">').text(b.path || ''))
                .append($('<div class="bookmark-time">').text(timeStr));
            const $delBtn = $('<button class="bookmark-delete" title="删除">')
                .append('<i class="fas fa-times"></i>');
            const $li = $('<li class="bookmark-item">').append($link, $delBtn);

            $li.find('.bookmark-link').click(() => {
                loadDirectory(b.path);
                hideBookmarksDrawer();
            });

            $li.find('.bookmark-delete').click((e) => {
                e.stopPropagation();
                deleteBookmark(i);
            });

            $list.append($li);
        });
    }

    function showBookmarksDrawer() {
        renderBookmarks();
        $('#bookmarksOverlay').fadeIn(200);
        $('#bookmarksDrawer').addClass('open');
    }

    function hideBookmarksDrawer() {
        $('#bookmarksOverlay').fadeOut(200);
        $('#bookmarksDrawer').removeClass('open');
    }

    window.navigateTo = function (path) {
        loadDirectory(path);
    }
});
