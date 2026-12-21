renderShell('favorites');

/* ---------- 收藏目录（与文件浏览页书签抽屉及多端同步共用 plugin_jm_bookmarks） ---------- */
(function initFavoriteDirectories() {
  var BOOKMARKS_KEY = 'plugin_jm_bookmarks';
  var listEl = document.getElementById('favoriteDirsList');
  var emptyEl = document.getElementById('favoriteDirsEmpty');
  var countEl = document.getElementById('favoriteDirCount');
  if (!listEl || !emptyEl) return;

  function canonicalPath(path) {
    if (window.JmvSync && typeof window.JmvSync.canonicalPath === 'function') {
      return window.JmvSync.canonicalPath(path);
    }
    var value = String(path || '').replace(/\\/g, '/').replace(/\/+$/, '');
    return /^[a-z]:/i.test(value) ? value.toLowerCase() : value;
  }

  function getBookmarks() {
    try {
      var parsed = JSON.parse(localStorage.getItem(BOOKMARKS_KEY) || '[]');
      return Array.isArray(parsed) ? parsed.filter(function(item) { return item && typeof item.path === 'string' && item.path; }) : [];
    } catch (e) {
      return [];
    }
  }

  function saveBookmarks(nextList) {
    var prevList = getBookmarks();
    try { localStorage.setItem(BOOKMARKS_KEY, JSON.stringify(nextList)); } catch (e) {}
    renderFavoriteDirs();
    if (window.JmvSync && typeof window.JmvSync.setRecord === 'function') {
      var keyFor = function(item) { return 'bookmark:' + canonicalPath(item.path); };
      nextList.forEach(function(item) {
        if (!prevList.some(function(old) { return keyFor(old) === keyFor(item); })) {
          window.JmvSync.setRecord(keyFor(item), item);
        }
      });
      prevList.forEach(function(item) {
        if (!nextList.some(function(cur) { return keyFor(cur) === keyFor(item); })) {
          window.JmvSync.setRecord(keyFor(item), null);
        }
      });
    }
  }

  function dirBaseName(path) {
    var clean = String(path || '').replace(/\\/g, '/').replace(/\/+$/, '');
    if (!clean) return '/';
    var parts = clean.split('/');
    return parts[parts.length - 1] || clean;
  }

  function shortDate(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    var y = d.getFullYear();
    var m = String(d.getMonth() + 1).padStart(2, '0');
    var day = String(d.getDate()).padStart(2, '0');
    return y + '-' + m + '-' + day;
  }

  function removeBookmarkAt(index) {
    var items = getBookmarks();
    if (index < 0 || index >= items.length) return;
    var removed = items[index];
    items.splice(index, 1);
    saveBookmarks(items);
    if (typeof window.toast === 'function') {
      toast('已移除收藏目录', 'default', {
        actionLabel: '撤销',
        onAction: function() {
          var current = getBookmarks();
          var targetCanon = canonicalPath(removed.path);
          if (!current.some(function(b) { return canonicalPath(b.path) === targetCanon; })) {
            current.splice(Math.min(index, current.length), 0, removed);
            saveBookmarks(current);
            toast('已恢复收藏目录', 'success');
          }
        }
      });
    }
  }

  function renderFavoriteDirs() {
    var items = getBookmarks();
    if (countEl) countEl.textContent = String(items.length);
    emptyEl.hidden = items.length > 0;
    listEl.hidden = items.length === 0;
    listEl.innerHTML = '';
    if (!items.length) return;

    items.forEach(function(item, idx) {
      var href = '/?path=' + encodeURIComponent(item.path);
      var card = document.createElement('div');
      card.className = 'favorite-dir-card';

      var mainLink = document.createElement('a');
      mainLink.className = 'favorite-dir-main';
      mainLink.href = href;
      mainLink.title = item.path;

      var ico = document.createElement('span');
      ico.className = 'favorite-dir-ico';
      ico.setAttribute('aria-hidden', 'true');
      ico.innerHTML = typeof icon === 'function' ? icon('folderBookmark') : '';

      var text = document.createElement('div');
      text.className = 'favorite-dir-text';

      var nameEl = document.createElement('div');
      nameEl.className = 'favorite-dir-name';
      nameEl.textContent = dirBaseName(item.path);

      var pathEl = document.createElement('div');
      pathEl.className = 'favorite-dir-path';
      var dateStr = shortDate(item.timestamp);
      pathEl.textContent = dateStr ? (item.path + ' · ' + dateStr) : item.path;

      text.appendChild(nameEl);
      text.appendChild(pathEl);
      mainLink.appendChild(ico);
      mainLink.appendChild(text);

      var actions = document.createElement('div');
      actions.className = 'favorite-dir-actions';

      var openLink = document.createElement('a');
      openLink.className = 'favorite-dir-open';
      openLink.href = href;
      openLink.textContent = '打开';

      var removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'favorite-dir-remove';
      removeBtn.title = '移除收藏目录';
      removeBtn.setAttribute('aria-label', '移除收藏目录 ' + dirBaseName(item.path));
      removeBtn.innerHTML = typeof icon === 'function' ? icon('x') : '×';
      removeBtn.addEventListener('click', function() { removeBookmarkAt(idx); });

      actions.appendChild(openLink);
      actions.appendChild(removeBtn);

      card.appendChild(mainLink);
      card.appendChild(actions);
      listEl.appendChild(card);
    });
  }

  window.renderBookmarks = renderFavoriteDirs;
  renderFavoriteDirs();
  window.addEventListener('storage', function(e) {
    if (e.key === BOOKMARKS_KEY) renderFavoriteDirs();
  });
})();

document.querySelectorAll('[data-favorite-time]').forEach(function(element) {
  var date = new Date(Number(element.dataset.favoriteTime) * 1000);
  if (isNaN(date.getTime())) { element.textContent = '未知'; return; }
  element.dateTime = date.toISOString();
  element.textContent = date.toLocaleString();
});

function bumpCounter(el, nextValue) {
  if (!el) return;
  var prev = el.textContent;
  el.textContent = String(nextValue);
  if (prev !== String(nextValue)) {
    el.classList.remove('is-bumped');
    void el.offsetWidth;
    el.classList.add('is-bumped');
    setTimeout(function() { el.classList.remove('is-bumped'); }, 240);
  }
}

function updateFavoriteCounts() {
  var total = document.querySelectorAll('.favorite-card:not(.is-removing)').length;
  var available = document.querySelectorAll('.favorite-card:not(.is-removing)[data-available="1"]').length;
  bumpCounter(document.getElementById('favoriteTotalCount'), total);
  bumpCounter(document.getElementById('favoriteAvailableCount'), available);
  var empty = document.getElementById('favoritesEmpty');
  if (empty) empty.hidden = total > 0;
  document.querySelectorAll('.favorites-library-actions .btn').forEach(function(link) {
    link.hidden = available === 0;
  });
}

document.addEventListener('jmv:favorites-cleared', function(event) {
  var paths = new Set(event.detail.paths);
  document.querySelectorAll('.favorite-card').forEach(function(card) {
    if (paths.has(card.dataset.path)) card.remove();
  });
  updateFavoriteCounts();
});

document.querySelector('.favorites-grid').addEventListener('click', async function(event) {
  var button = event.target.closest('button');
  if (!button || button.disabled) return;
  var card = button.closest('.favorite-card');
  if (!card) return;

  if (button.dataset.favoriteAction === 'copy-path') {
    var copied = false;
    if (typeof window.jmvCopyText === 'function') {
      copied = await window.jmvCopyText(card.dataset.path);
    } else {
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(card.dataset.path);
          copied = true;
        }
      } catch (e) { copied = false; }
    }
    if (copied) {
      toast('原图路径已复制', 'success');
      var iconWrap = button.querySelector('[data-favorite-icon]');
      if (iconWrap) {
        iconWrap.innerHTML = icon('check');
        button.classList.add('is-copied');
        clearTimeout(button._copyTimer);
        button._copyTimer = setTimeout(function() {
          iconWrap.innerHTML = icon('copy');
          button.classList.remove('is-copied');
        }, 1400);
      }
    } else {
      toast('无法复制，请从卡片中选择路径复制', 'error');
    }
    return;
  }

  var grid = card.parentElement;
  var nextSibling = card.nextElementSibling;
  var imagePath = card.dataset.path;
  var isAvailable = card.dataset.available === '1';
  button.disabled = true;
  card.classList.add('is-pending');
  try {
    var response = await fetch('/api/favorites', {
      method: 'DELETE', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({path: imagePath})
    });
    if (!response.ok) throw new Error();
    card.classList.remove('is-pending');
    card.classList.add('is-removing');
    updateFavoriteCounts();
    var delay = (window.jmvPrefersReducedMotion && window.jmvPrefersReducedMotion()) ? 0 : 200;
    clearTimeout(card._removeTimer);
    card._removeTimer = setTimeout(function() {
      card._removeTimer = null;
      if (card.classList.contains('is-removing')) {
        card.remove();
        updateFavoriteCounts();
      }
    }, delay);
    if (!isAvailable) {
      toast('已移除失效收藏记录', 'default');
      return;
    }
    toast('已取消收藏', 'default', {
      actionLabel: '撤销',
      onAction: async function() {
        try {
          var restoreResp = await fetch('/api/favorites', {
            method: 'PUT', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({path: imagePath})
          });
          if (!restoreResp.ok) throw new Error();
          var restoredData = await restoreResp.json().catch(function() { return {}; });
          clearTimeout(card._removeTimer);
          card._removeTimer = null;
          card.classList.remove('is-removing', 'is-pending');
          card.classList.add('is-restored');
          button.disabled = false;
          var createdTimeEl = card.querySelector('.favorite-metadata time[data-favorite-time]');
          var ts = restoredData && restoredData.record && restoredData.record.created_at;
          if (createdTimeEl && ts) {
            var d = new Date(Number(ts) * 1000);
            if (!isNaN(d.getTime())) {
              createdTimeEl.dataset.favoriteTime = String(ts);
              createdTimeEl.dateTime = d.toISOString();
              createdTimeEl.textContent = d.toLocaleString();
            }
          }
          if (grid) {
            if (ts && grid.firstElementChild && grid.firstElementChild !== card) {
              grid.insertBefore(card, grid.firstElementChild);
            } else if (!card.isConnected) {
              if (nextSibling && nextSibling.parentElement === grid) grid.insertBefore(card, nextSibling);
              else grid.appendChild(card);
            }
          }
          updateFavoriteCounts();
          toast('已恢复收藏', 'success');
        } catch (err) {
          toast('恢复收藏失败，原图可能已不存在', 'error');
        }
      }
    });
  } catch (error) {
    card.classList.remove('is-pending');
    toast('取消收藏失败，请重试', 'error');
    button.disabled = false;
  }
});
