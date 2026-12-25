(function () {
  var overlay = document.getElementById('readerMetaOverlay');
  var cardEl = overlay ? overlay.querySelector('.reader-meta-card') : null;
  var triggerBtn = document.getElementById('tMeta');
  var closeBtn = document.getElementById('readerMetaClose');
  var bodyEl = document.getElementById('readerMetaBody');
  var cfgEl = document.getElementById('readerConfig');
  if (!overlay || !bodyEl) return;

  function syncMetaScrollHint() {
    if (!cardEl || !bodyEl) return;
    var hasMoreBelow = (bodyEl.scrollHeight - bodyEl.clientHeight - bodyEl.scrollTop) > 6;
    cardEl.classList.toggle('has-overflow-bottom', hasMoreBelow);
  }

  var cfg = {};
  try {
    cfg = cfgEl ? JSON.parse(cfgEl.textContent || '{}') : {};
  } catch (e) {
    cfg = {};
  }

  var state = {
    albumPath: cfg.albumPath || '',
    albumTitle: cfg.albumId || '',
    metadata: cfg.metadata || null,
    inferredJmId: cfg.inferredJmId || '',
    dirImageCount: Number(cfg.dirImageCount) || 0,
    activeRange: null,
    opener: null,
    loading: false,
  };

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

  function getActiveAlbumRange() {
    if (typeof ALBUM_RANGES === 'undefined' || !ALBUM_RANGES || !ALBUM_RANGES.length) {
      return null;
    }
    var idx = typeof currentPageIdx === 'function' ? currentPageIdx() : 0;
    for (var i = 0; i < ALBUM_RANGES.length; i++) {
      var range = ALBUM_RANGES[i];
      if (idx >= range.start && idx <= range.end) return range;
    }
    return ALBUM_RANGES[0];
  }

  function syncActiveAlbumState() {
    var range = getActiveAlbumRange();
    if (!range) return;
    state.activeRange = range;
    state.albumPath = range.path || cfg.albumPath || '';
    state.albumTitle = range.title || cfg.albumId || '';
    state.metadata = range.metadata !== undefined ? range.metadata : (cfg.metadata || null);
    state.inferredJmId = range.inferredJmId !== undefined ? range.inferredJmId : (cfg.inferredJmId || '');
    var rangeLen = (typeof range.end === 'number' && typeof range.start === 'number') ? (range.end - range.start + 1) : 0;
    state.dirImageCount = Number(range.dirImageCount || rangeLen || cfg.dirImageCount) || 0;
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function formatFilterToken(prefix, value) {
    var text = String(value == null ? '' : value).trim();
    if (!text) return '';
    if (/[\s"\\]/.test(text)) {
      return prefix + '"' + text.replace(/\\/g, '\\\\').replace(/"/g, '\\"') + '"';
    }
    return prefix + text;
  }

  function isArchivePathString(p) {
    var s = String(p || '');
    return s.indexOf('::') >= 0 || /\.(zip|cbz)$/i.test(s);
  }

  function isCurrentAlbumArchive() {
    if (state.albumPath && isArchivePathString(state.albumPath)) return true;
    if (cfg.isArchive && (!state.albumPath || state.albumPath === cfg.albumPath)) return true;
    return false;
  }

  function addSection(parent, label, items, kind) {
    if (!items || !items.length) return;
    var row = el('div', 'reader-meta-row');
    row.appendChild(el('div', 'reader-meta-label', label));
    var list = el('div', 'reader-meta-pills');
    var linkPrefix = kind === 'author' ? '作者:' : (kind === 'tag' ? '标签:' : '');
    items.forEach(function (item) {
      var node;
      if (linkPrefix) {
        var token = formatFilterToken(linkPrefix, item);
        node = el('a', 'reader-meta-pill is-link is-' + kind, item);
        node.href = '/?home=1&q=' + encodeURIComponent(token);
        node.title = '在书架筛选 ' + token;
      } else {
        node = el('span', 'reader-meta-pill' + (kind ? ' is-' + kind : ''), item);
      }
      node.setAttribute('data-no-i18n', '1');
      list.appendChild(node);
    });
    row.appendChild(list);
    parent.appendChild(row);
  }

  function renderPanel() {
    bodyEl.innerHTML = '';
    var meta = state.metadata;
    var isArchiveAlbum = isCurrentAlbumArchive();

    if (!meta) {
      var empty = el('div', 'reader-meta-empty');
      empty.appendChild(el('p', 'reader-meta-empty-title', '当前目录还没有漫画信息'));
      empty.appendChild(el('p', 'reader-meta-empty-desc',
        isArchiveAlbum
          ? '压缩包为只读模式，仅展示内置元数据（如 ComicInfo.xml）。'
          : '可输入 JM 编号在线获取并保存为 meta_jm.yml。'));
      bodyEl.appendChild(empty);
    } else {
      var hero = el('div', 'reader-meta-hero');
      var titleEl = el('h3', 'reader-meta-name', meta.name || state.albumTitle || cfg.albumId || '未命名漫画');
      titleEl.setAttribute('data-no-i18n', '1');
      hero.appendChild(titleEl);

      var badges = el('div', 'reader-meta-badges');
      if (meta.album_id) {
        badges.appendChild(el('span', 'reader-meta-badge is-brand', 'JM' + meta.album_id));
      }
      if (meta.filename) {
        badges.appendChild(el('span', 'reader-meta-badge', meta.filename));
      }
      var pageBadge = formatPageBadge(meta.page_count, state.dirImageCount);
      if (pageBadge && pageBadge.text) {
        badges.appendChild(el('span', pageBadge.isWarn ? 'reader-meta-badge is-warn' : 'reader-meta-badge', pageBadge.text));
      }
      var episodeCount = Math.max((meta.episodes && meta.episodes.length) || 0, Number(meta.episode_count || 0));
      if (episodeCount > 1) {
        badges.appendChild(el('span', 'reader-meta-badge', '共 ' + episodeCount + ' 话'));
      }
      if (meta.source_url) {
        var link = el('a', 'reader-meta-link', '打开禁漫原页 ↗');
        link.href = meta.source_url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        badges.appendChild(link);
      }
      hero.appendChild(badges);
      bodyEl.appendChild(hero);

      var facts = [];
      if (meta.pub_date && meta.pub_date !== '0') facts.push(['发布日期', meta.pub_date]);
      if (meta.update_date && meta.update_date !== '0') facts.push(['更新日期', meta.update_date]);
      if (meta.stats && meta.stats.likes) facts.push(['喜欢', meta.stats.likes]);
      if (meta.stats && meta.stats.views) facts.push(['观看', meta.stats.views]);
      if (meta.stats && typeof meta.stats.comment_count === 'number' && meta.stats.comment_count > 0) {
        facts.push(['评论', String(meta.stats.comment_count)]);
      }
      if (facts.length) {
        var grid = el('div', 'reader-meta-facts');
        grid.dataset.factCount = String(facts.length);
        facts.forEach(function (pair) {
          var cell = el('div', 'reader-meta-fact');
          cell.appendChild(el('span', 'reader-meta-fact-label', pair[0]));
          cell.appendChild(el('strong', 'reader-meta-fact-value', pair[1]));
          grid.appendChild(cell);
        });
        bodyEl.appendChild(grid);
      }

      addSection(bodyEl, '作者', meta.authors, 'author');
      addSection(bodyEl, '作品', meta.works, 'work');
      addSection(bodyEl, '角色', meta.actors, 'actor');
      addSection(bodyEl, '标签', meta.tags, 'tag');

      if (meta.description) {
        var descRow = el('div', 'reader-meta-row');
        descRow.appendChild(el('div', 'reader-meta-label', '简介'));
        descRow.appendChild(el('p', 'reader-meta-desc', meta.description));
        bodyEl.appendChild(descRow);
      }

      if (meta.photo && (meta.photo.photo_id || meta.photo.index || meta.photo.title)) {
        var chText = '第 ' + (meta.photo.index || 1) + ' 话'
          + (meta.photo.title ? (' · ' + meta.photo.title) : '')
          + (meta.photo.photo_id ? (' (JM' + meta.photo.photo_id + ')') : '');
        var chRow = el('div', 'reader-meta-row');
        chRow.appendChild(el('div', 'reader-meta-label', '当前章节'));
        chRow.appendChild(el('div', 'reader-meta-text', chText));
        bodyEl.appendChild(chRow);
      }

      if (meta.episodes && meta.episodes.length > 1) {
        var epRow = el('div', 'reader-meta-row');
        epRow.appendChild(el('div', 'reader-meta-label', '全部章节（共 ' + meta.episodes.length + ' 话）'));
        var epList = el('ul', 'reader-meta-episodes');
        meta.episodes.forEach(function (ep) {
          var isCur = !!(meta.photo && String(ep.photo_id) === String(meta.photo.photo_id));
          if (!isCur && ep.local_path && state.albumPath && ep.local_path === state.albumPath) {
            isCur = true;
          }
          var isDownloaded = !!(ep.downloaded && ep.local_path);
          var titleText = '#' + (ep.index || 1) + ' ' + (ep.title || ('JM' + ep.photo_id));
          var li = el('li', 'reader-meta-ep' + (isCur ? ' is-current' : '') + (isDownloaded ? ' is-downloaded' : (isCur ? '' : ' is-missing')));
          if (isDownloaded) {
            var a = el('a', 'reader-meta-ep-link');
            a.href = '/jm_view?path=' + encodeURIComponent(ep.local_path);
            if (isCur) {
              a.setAttribute('aria-current', 'page');
              a.addEventListener('click', function (e) {
                e.preventDefault();
                closeReaderMeta();
              });
            }
            a.appendChild(el('span', 'reader-meta-ep-title', titleText));
            if (isCur) {
              a.appendChild(el('span', 'reader-meta-ep-badge is-current', '当前'));
            } else {
              var arrow = el('span', 'reader-meta-ep-arrow', '›');
              arrow.setAttribute('aria-hidden', 'true');
              a.appendChild(arrow);
            }
            li.appendChild(a);
          } else {
            var epInner = el('span', 'reader-meta-ep-row');
            if (isCur) epInner.setAttribute('aria-current', 'page');
            epInner.appendChild(el('span', 'reader-meta-ep-title', titleText));
            epInner.appendChild(el('span', 'reader-meta-ep-badge ' + (isCur ? 'is-current' : 'is-missing'), isCur ? '当前' : '未下载'));
            li.appendChild(epInner);
          }
          epList.appendChild(li);
        });
        epRow.appendChild(epList);
        bodyEl.appendChild(epRow);
      }
    }

    // 存量补写 / 刷新表单（收藏、导演剪辑版与只读压缩包模式不显示）
    if (!cfg.favorites && !cfg.cut && !isArchiveAlbum && state.albumPath) {
      var form = el('form', 'reader-meta-backfill');
      var formTitle = el('div', 'reader-meta-label', meta ? '更新漫画信息' : '补全漫画信息');
      form.appendChild(formTitle);

      var controls = el('div', 'reader-meta-backfill-row');
      var input = document.createElement('input');
      input.type = 'text';
      input.className = 'reader-meta-input';
      input.id = 'readerMetaJmIdInput';
      input.placeholder = '输入 JM ID（如 422866）';
      input.value = (meta && (meta.photo.photo_id || meta.album_id)) || state.inferredJmId || '';

      var submitBtn = el('button', 'reader-meta-submit', meta ? '重新获取' : '获取并保存');
      submitBtn.type = 'submit';
      submitBtn.disabled = state.loading;

      var statusEl = el('div', 'reader-meta-status');
      statusEl.setAttribute('role', 'status');
      statusEl.setAttribute('aria-live', 'polite');

      controls.appendChild(input);
      controls.appendChild(submitBtn);
      form.appendChild(controls);
      form.appendChild(statusEl);

      form.addEventListener('submit', function (e) {
        e.preventDefault();
        if (state.loading) return;
        var cleaned = String(input.value || '').trim().replace(/^jm/i, '');
        if (!cleaned || !/^\d+$/.test(cleaned)) {
          statusEl.textContent = '请输入有效的纯数字 JM ID';
          statusEl.className = 'reader-meta-status is-error';
          input.focus();
          return;
        }
        state.loading = true;
        submitBtn.disabled = true;
        submitBtn.textContent = '获取中…';
        statusEl.textContent = '';
        statusEl.className = 'reader-meta-status';

        var targetPath = state.albumPath;
        var targetRange = state.activeRange;
        fetch('/api/metadata/backfill', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            path: targetPath,
            jm_id: cleaned,
            overwrite: true,
          }),
        })
          .then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (d) {
              return { ok: r.ok, data: d };
            });
          })
          .then(function (res) {
            state.loading = false;
            if (!res.ok || res.data.status !== 'ok') {
              submitBtn.disabled = false;
              submitBtn.textContent = meta ? '重新获取' : '获取并保存';
              statusEl.textContent = (res.data && res.data.error) || '补全漫画信息失败';
              statusEl.className = 'reader-meta-status is-error';
              return;
            }
            var updatedMeta = res.data.metadata || null;
            if (targetRange) targetRange.metadata = updatedMeta;
            if (state.albumPath === targetPath) state.metadata = updatedMeta;
            if (typeof toast === 'function') toast('已更新漫画信息：JM' + res.data.jm_id, 'success');
            renderPanel();
          })
          .catch(function (err) {
            state.loading = false;
            submitBtn.disabled = false;
            submitBtn.textContent = meta ? '重新获取' : '获取并保存';
            statusEl.textContent = '网络请求失败：' + (err && err.message ? err.message : '未知错误');
            statusEl.className = 'reader-meta-status is-error';
          });
      });

      bodyEl.appendChild(form);
    }

    requestAnimationFrame(syncMetaScrollHint);
  }

  function openReaderMeta(fromKeyboard) {
    if (typeof closeJump === 'function') closeJump();
    if (typeof closeMore === 'function') closeMore();
    if (typeof closeReaderModePop === 'function') closeReaderModePop();
    syncActiveAlbumState();
    state.opener = document.activeElement;
    renderPanel();
    bodyEl.scrollTop = 0;
    overlay.inert = false;
    overlay.classList.add('show');
    overlay.setAttribute('aria-hidden', 'false');
    if (fromKeyboard && closeBtn) closeBtn.focus({ preventScroll: true });
    else if (cardEl) cardEl.focus({ preventScroll: true });
    requestAnimationFrame(syncMetaScrollHint);
  }

  function closeReaderMeta() {
    if (!overlay.classList.contains('show')) return;
    overlay.classList.remove('show');
    overlay.setAttribute('aria-hidden', 'true');
    overlay.inert = true;
    if (cardEl) cardEl.classList.remove('has-overflow-bottom');
    if (state.opener && state.opener.isConnected && state.opener.focus) {
      state.opener.focus({ preventScroll: true });
    }
    state.opener = null;
  }

  function isReaderMetaOpen() {
    return overlay.classList.contains('show');
  }

  overlay.inert = true;
  if (triggerBtn) triggerBtn.addEventListener('click', function (e) {
    if (isReaderMetaOpen()) closeReaderMeta();
    else openReaderMeta(e && e.detail === 0);
  });
  bodyEl.addEventListener('scroll', syncMetaScrollHint, { passive: true });
  window.addEventListener('resize', function () {
    if (isReaderMetaOpen()) syncMetaScrollHint();
  });
  if (closeBtn) closeBtn.addEventListener('click', closeReaderMeta);
  overlay.addEventListener('click', function (e) {
    if (e.target === overlay) closeReaderMeta();
  });
  overlay.addEventListener('keydown', function (e) {
    if (typeof trapOverlayTab === 'function') trapOverlayTab(overlay, e);
  });

  window.openReaderMeta = openReaderMeta;
  window.closeReaderMeta = closeReaderMeta;
  window.isReaderMetaOpen = isReaderMetaOpen;
})();
