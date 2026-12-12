(function() {
  function remember(kind, album, value) {
    if (!album || album === 'favorites') return;
    var key = kind + ':' + JmvSync.canonicalPath(album);
    try { if (value === null) localStorage.removeItem('jmv-sync-' + key); else localStorage.setItem('jmv-sync-' + key, JSON.stringify(value)); } catch (error) {}
    JmvSync.setRecord(key, value);
  }
  function imagePath(image) {
    var source = image && (image.getAttribute('data-original') || image.getAttribute('data-src'));
    return source ? new URL(source, location.origin).searchParams.get('path') : null;
  }

  // 轮询只刷新缓存。画板继续沿用自己看过的顺序，不能借用其他设备的新版本覆盖它。
  var sequenceViews = new Map();
  var warningDialog = null, dismissWarning;
  function warnSequenceConflict() {
    if (!window.toast || warningDialog) return;
    warningDialog = document.querySelector('dialog[open]');
    if (warningDialog) {
      warningDialog.addEventListener('close', function() {
        warningDialog = null;
        warnSequenceConflict();
      }, {once: true});
      return;
    }
    if (dismissWarning) dismissWarning();
    dismissWarning = toast('排序已在别处更新。当前调整留在本机，请刷新后再编辑。', 'warning', {duration: 8000});
  }
  function sameSequence(a, b) {
    if (a === b) return true;
    if (!a || !b || a.items.length !== b.items.length) return false;
    return a.items.every(function(item, i) {
      var other = b.items[i];
      return item.type === other.type && (item.type === 'blank' ? item.id === other.id :
        JmvSync.canonicalPath(item.path) === JmvSync.canonicalPath(other.path));
    });
  }
  function saveSequence(album, value) {
    var key = 'sequence:' + JmvSync.canonicalPath(album);
    var view = sequenceViews.get(key);
    if (view && view.opening) {
      view.queued = value;
      return;
    }
    if (!JmvSync.allows('sequence')) {
      remember('sequence', album, value);
      return;
    }
    var server = JmvSync.getStatus().config.server_id;
    var current = JmvSync.getRecord(key);
    if (!view) {
      // 连播追加的册并未读取已有的共享排序。
      view = {server: server};
      sequenceViews.set(key, view);
    }
    var unchanged = sameSequence(value, current);
    if ((view.server && view.server !== server) || (!unchanged && !sameSequence(view.expected, current))) {
      warnSequenceConflict();
      return;
    }
    view.expected = value;
    if (unchanged) return;
    view.pending = true;
    remember('sequence', album, value);
  }
  function beginSequence(album, startingOrder, pages, persisted) {
    var key = 'sequence:' + JmvSync.canonicalPath(album);
    var view = {opening: true};
    sequenceViews.set(key, view);
    return function finishSequence(canAdopt) {
      var shared = JmvSync.getRecord(key);
      var adopt = canAdopt && view.queued === undefined;
      view.opening = false;
      view.server = JmvSync.getStatus().config.server_id;
      view.expected = shared;
      if (!adopt && shared !== undefined && (persisted || shared !== null)) {
        // 用户先于同步结果操作时，比较操作前的本机排序，不把迟到的共享记录当作已读。
        view.expected = {items: startingOrder.map(function(item) {
          return item.type === 'blank' ? item : {type: 'page', path: imagePath(pages[item.pageIndex].querySelector('.page-img'))};
        })};
      }
      if (view.queued !== undefined) {
        saveSequence(album, view.queued);
        delete view.queued;
      }
      return adopt ? shared : undefined;
    };
  }
  window.JmvReaderMemory = {
    imagePath: imagePath,
    beginSequence: beginSequence,
    progress: function(album, image) { var path = imagePath(image); if (path) remember('progress', album, {image: path}); },
    sequence: function(album, items) { saveSequence(album, items === null ? null : {items: items}); },
    get: function(kind, album) { return JmvSync.getRecord(kind + ':' + JmvSync.canonicalPath(album)); }
  };
  window.addEventListener('jmv:sync-before-enable', function() {
    var backup = {};
    for (var i = 0; i < localStorage.length; i++) {
      var key = localStorage.key(i);
      if (key.indexOf('jmv-sync-progress:') === 0 || key.indexOf('jmv-sync-sequence:') === 0) backup[key] = localStorage.getItem(key);
    }
    try { localStorage.setItem('jmv-reader-memory-backup', JSON.stringify(backup)); } catch (error) {}
  });
  window.addEventListener('jmv:sync-initialize', function() {
    var backup = {};
    try { backup = JSON.parse(localStorage.getItem('jmv-reader-memory-backup') || '{}'); } catch (error) {}
    Object.keys(backup).forEach(function(key) {
      var recordKey = key.slice('jmv-sync-'.length);
      if (JmvSync.getRecord(recordKey) !== undefined) return;
      try { JmvSync.setRecord(recordKey, JSON.parse(backup[key])); } catch (error) {}
    });
  });
  window.addEventListener('jmv:sync-applied', function(event) {
    if (!event.detail.enabled) return;
    if (event.detail.scopes.sequence) sequenceViews.forEach(function(view, key) {
      if (!view.pending) return;
      var record = event.detail.entries[key];
      if (record && 'base_revision' in record) return;
      view.pending = false;
      if (!sameSequence(view.expected, record && record.value)) warnSequenceConflict();
    });
    Object.keys(event.detail.entries).forEach(function(key) {
      if (key.indexOf('progress:') !== 0 && key.indexOf('sequence:') !== 0) return;
      var scope = key.indexOf('progress:') === 0 ? 'progress' : 'sequence';
      if (!event.detail.scopes[scope]) return;
      var value = event.detail.entries[key].value;
      try { if (value === null) localStorage.removeItem('jmv-sync-' + key); else localStorage.setItem('jmv-sync-' + key, JSON.stringify(value)); } catch (error) {}
    });
  });
})();
