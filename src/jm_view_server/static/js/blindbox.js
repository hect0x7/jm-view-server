(function () {
  'use strict';
  const {byId, key, load, save, remember, rank, readerUrl, thumb, fetchJSON,
    state, errorState, showArt, shortcuts, swipe} = window.JmvDiscovery;
  const SESSION = 'jmv-blindbox-session';
  const ORIGIN = 'jmv-blindbox-origin';
  const RECENT = 'jmv-blindbox-recent';
  const LATER = 'jmv-blindbox-later';
  const box = byId('blindboxDialog');
  const trigger = byId('blindboxCurrent');
  const refresh = byId('refreshPreviews');
  let source, openFromDir, previewRequest;
  const dialog = byId('laterDialog');
  const options = byId('boxOptions');
  let albums = [], cards = [], cursor = 0, limited = false, activeRequest, current, dismissToast;
  let interrupted = false;
  function notify(message, type, options) {
    return toast(message, type, {host: byId('boxMessages'), ...options});
  }

  function readBefore(item) {
    try {
      return localStorage.getItem('jmv-progress:' + item.path) !== null ||
        localStorage.getItem('jmv-sync-progress:' + key(item.path)) !== null;
    } catch (e) { return false; }
  }

  function readLater() {
    try {
      const items = JSON.parse(localStorage.getItem(LATER) || '[]');
      if (Array.isArray(items) && items.every(item => item && typeof item.path === 'string' &&
          typeof item.cover === 'string' && typeof item.title === 'string')) return items;
    } catch (e) {}
    return null;
  }

  function syncLater() {
    const list = readLater();
    byId('laterCount').textContent = list ? (list.length > 99 ? '99+' : list.length) : '–';
    byId('openLater').setAttribute('aria-label', list ? '我的待读，' + list.length + ' 本' : '我的待读');
    if (!current) return;
    const saved = list && list.some(item => key(item.path) === key(current.path));
    byId('saveLater').classList.toggle('saved', !!saved);
    byId('saveLabel').textContent = saved ? '已加入' : '加入待读';
    byId('saveLater').title = saved ? '查看待读 (B)' : '加入待读，留在这本书 (B)';
    byId('saveLater').setAttribute('aria-label', saved ? '已加入，查看待读' : '加入待读');
  }

  function writeLater(items) {
    if (!items || !save(LATER, items)) {
      const message = '未能保存，请检查浏览器存储空间和待读记录';
      if (dialog.open) byId('laterStatus').textContent = message;
      else notify(message, 'error');
      return false;
    }
    syncLater();
    return true;
  }

  function removeLater(path, index) {
    const items = readLater();
    const removed = items && items.find(item => key(item.path) === key(path));
    if (!removed || !writeLater(items.filter(item => item !== removed))) return;
    renderLater();
    const buttons = byId('laterList').querySelectorAll('button');
    (buttons[Math.min(index, buttons.length - 1)] || byId('closeLater')).focus({preventScroll: true});
    const undo = document.createElement('button');
    undo.type = 'button';
    undo.textContent = '撤销';
    undo.onclick = () => {
      const latest = readLater();
      if (latest && !latest.some(item => key(item.path) === key(path))) {
        latest.splice(index, 0, removed);
        if (writeLater(latest)) renderLater();
      }
    };
    byId('laterStatus').replaceChildren('已移出待读', undo);
  }

  function renderLater() {
    const items = readLater();
    const list = byId('laterList');
    list.replaceChildren();
    byId('laterStatus').textContent = '';
    if (!items || !items.length) {
      const empty = document.createElement('p');
      empty.className = 'later-empty';
      empty.textContent = items ? '还没有待读漫画，试试在书封上向右滑。' : '无法读取待读记录，请检查浏览器存储。';
      list.appendChild(empty);
      return;
    }
    items.forEach((item, index) => {
      const row = document.createElement('div');
      row.className = 'later-item';
      const link = document.createElement('a');
      link.href = readerUrl(item.path, item.cover, 'blindbox');
      link.title = item.path;
      link.onclick = rememberSource;
      const cover = document.createElement('img');
      cover.loading = 'lazy';
      cover.alt = '';
      cover.onerror = () => { cover.hidden = true; };
      cover.src = thumb(item.cover, 112, 156);
      const meta = document.createElement('div');
      const title = document.createElement('b');
      title.textContent = item.title;
      const count = document.createElement('span');
      count.textContent = item.count + ' 页 · ' + item.path;
      meta.append(title, count);
      link.append(cover, meta);
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'ds-icon-button';
      remove.innerHTML = icon('x');
      remove.setAttribute('aria-label', '移出待读 ' + item.title);
      remove.title = '移出待读';
      remove.onclick = () => removeLater(item.path, index);
      row.append(link, remove);
      list.appendChild(row);
    });
  }

  function openLater() {
    renderLater();
    dialog.showModal();
  }

  function rememberSource() {
    try { sessionStorage.setItem('jmv-blindbox-return', source); } catch (e) {}
    save(ORIGIN, {source, openFromDir}, true);
  }

  function bookTitleOf(item) {
    if (!item) return '';
    return String(item.display_title || item.album_title || item.title || '');
  }

  function addLater(gesture) {
    if (!current || byId('player').hidden) return;
    const items = readLater();
    if (items && items.some(item => key(item.path) === key(current.path))) {
      if (gesture && albums.length > 1) changeBook(1, 'right');
      else openLater();
      return;
    }
    if (items) items.unshift({path: current.path, title: bookTitleOf(current), count: current.count,
      cover: current.cover || current.previews[0].path, addedAt: Date.now()});
    if (!writeLater(items)) return;
    if (dismissToast) dismissToast();
    dismissToast = notify('已加入待读', 'success', {actionLabel: '查看', onAction: openLater, duration: 2200});
    // 按钮和 B 只标记当前书，只有右滑才继续抽下一本。
    if (gesture) changeBook(1, 'right');
  }

  function stepPreview(step) {
    if (!current || current.previews.length < 2 || byId('player').hidden) return;
    const count = current.previews.length;
    const index = (cards[cursor].sample + step + count) % count;
    choosePreview(index, step < 0 ? 'right' : 'left');
  }

  function choosePreview(index, direction) {
    if (!current || !current.previews[index] || byId('player').hidden) return;
    cancelPreview();
    const sample = current.previews[index];
    const card = cards[cursor];
    if (!direction && card.sample !== index) direction = card.sample > index ? 'right' : 'left';
    card.sample = index;
    Array.from(byId('previews').children).forEach((node, i) => {
      node.setAttribute('aria-pressed', String(index === i));
    });
    byId('startReading').href = readerUrl(current.path, sample.path, 'blindbox');
    byId('readLabel').textContent = sample.page === 1 ? '开始阅读' : '从第 ' + sample.page + ' 页读';
    showArt(thumb(sample.path, 960, 1440), bookTitleOf(current) + ' 第 ' + sample.page + ' 页', direction);
    save(SESSION, {source, albums, limited, cards, cursor}, true);
  }

  function renderBookMetaChips(item) {
    const host = byId('boxMetaChips');
    if (!host) return;
    host.replaceChildren();
    if (!item) { host.hidden = true; return; }
    const addChip = (text, cls) => {
      const span = document.createElement('span');
      span.className = 'box-chip' + (cls ? ' ' + cls : '');
      span.textContent = text;
      host.appendChild(span);
    };
    if (item.album_id) addChip('JM' + item.album_id, 'is-id');
    const authors = Array.isArray(item.authors) ? item.authors.filter(Boolean) : [];
    authors.slice(0, 2).forEach(a => addChip(String(a), 'is-author'));
    const tags = Array.isArray(item.tags) ? item.tags.filter(Boolean) : [];
    tags.slice(0, 4).forEach(t => addChip(String(t), 'is-tag'));
    if (tags.length > 4) addChip('+' + (tags.length - 4), 'is-more');
    host.hidden = host.childNodes.length === 0;
  }

  function draw(direction) {
    const card = cards[cursor];
    current = albums.find(item => item.path === card.path);
    const displayTitle = bookTitleOf(current);
    byId('bookTitle').textContent = displayTitle;
    byId('bookTitle').title = (current.title && current.title !== displayTitle)
      ? (displayTitle + ' (' + current.title + ')')
      : displayTitle;
    byId('bookSize').textContent = current.count + ' 页';
    byId('readState').textContent = readBefore(current) ? '读过' : '未读';
    renderBookMetaChips(current);
    byId('previousBook').disabled = cursor === 0;
    byId('nextBook').disabled = albums.length === 1;
    byId('shelf').href = '/?' + new URLSearchParams({path: source});
    byId('shelf').title = '抽取目录 ' + source;
    byId('shelfTitle').textContent = source.split(/[\\/]/).filter(Boolean).pop() || source;
    byId('shelfCount').textContent = (limited ? '已抽取 ' : '共 ') + albums.length + ' 本';
    byId('openOptions').hidden = false;
    const canPreview = current.previews.length > 1;
    byId('previewHead').hidden = byId('refreshKeys').hidden = current.count <= 4;
    byId('sampleKeys').hidden = !canPreview;
    byId('lastPreviewKey').textContent = current.previews.length;
    byId('stage').classList.toggle('can-preview', canPreview);
    byId('artwork').title = canPreview ? '轻点切换试读页' : '';
    byId('previewNav').hidden = !canPreview;
    byId('previews').replaceChildren();
    if (canPreview) current.previews.forEach((item, i) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.setAttribute('aria-keyshortcuts', String(i + 1));
      const image = document.createElement('img');
      image.alt = '';
      image.src = thumb(item.path, 160, 232);
      const label = document.createElement('span');
      const name = item.page === 1 ? '封面' : '第 ' + item.page + ' 页';
      label.textContent = item.page === 1 ? '封面' : item.page;
      if (item.page !== 1) label.className = 'box-page';
      button.setAttribute('aria-label', name);
      button.title = '试读' + name + ' (' + (i + 1) + ')';
      button.append(image, label);
      button.onclick = () => choosePreview(i);
      byId('previews').appendChild(button);
    });
    syncLater();
    remember(RECENT, current.path);
    state();
    choosePreview(card.sample, direction);
  }

  function cancelPreview() {
    if (!previewRequest) return;
    previewRequest.abort();
    previewRequest = null;
    refresh.removeAttribute('aria-busy');
  }

  async function refreshPreviews() {
    if (previewRequest || !current || current.count <= 4 || byId('player').hidden) return;
    const controller = previewRequest = new AbortController();
    refresh.setAttribute('aria-busy', 'true');
    const query = new URLSearchParams({path: current.path, refresh: '1',
      exclude: current.previews.map(item => item.page).join(',')});
    try {
      const album = await fetchJSON('/api/blindbox?' + query, controller.signal);
      if (controller.signal.aborted) return;
      // 保留抽书队列、待读封面和其他书的选择。这一组的首张也可能是内页。
      current.cover = album.cover;
      current.count = album.count;
      current.previews = album.previews;
      cards.forEach(card => { if (card.path === current.path) card.sample = 0; });
      draw('left');
    } catch (error) {
      if (!controller.signal.aborted) notify('试读图未更换，' +
        (error.status || error.name === 'TimeoutError' ? error.message : '请检查网络后重试'), 'error');
    } finally {
      if (previewRequest === controller) cancelPreview();
    }
  }

  function queue() {
    return rank(albums, load(RECENT, []), readBefore).map(item => ({path: item.path, sample: 0}));
  }

  function changeBook(step, direction) {
    if (byId('player').hidden || albums.length < 2 || cursor + step < 0) return;
    if (cursor + step === cards.length) {
      cards = cards.slice(-48);
      cursor = cards.length - 1;
      const next = queue();
      if (next[0].path === cards[cursor].path) next.push(next.shift());
      cards.push(...next);
    }
    cursor += step;
    draw(direction);
  }

  function restore() {
    const saved = load(SESSION, {}, true);
    if (saved.source !== source || !Array.isArray(saved.albums) || !Array.isArray(saved.cards) ||
        !saved.cards[saved.cursor] || !saved.cards.every(card => card && saved.albums.some(item =>
          item && item.path === card.path && Array.isArray(item.previews) &&
          item.previews[card.sample] && typeof item.previews[card.sample].path === 'string'))) return false;
    ({albums, limited, cards, cursor} = saved);
    draw();
    return true;
  }

  // 确认当前目录为空或已消失时才丢弃旧抽样。断网和其他目录的结果不影响它。
  function clearSample() {
    current = null;
    albums = [];
    cards = [];
    cursor = 0;
    if (load(SESSION, {}, true).source === source) {
      try { sessionStorage.removeItem(SESSION); } catch (e) {}
    }
  }

  async function sample() {
    if (activeRequest) return;
    cancelPreview();
    if (options.open) options.close();
    byId('openOptions').hidden = true;
    const controller = activeRequest = new AbortController();
    state('正在抽取漫画', '优先推荐还没有阅读进度的作品');
    try {
      const result = await fetchJSON('/api/blindbox?' + new URLSearchParams({path: source}), controller.signal);
      if (controller.signal.aborted) return;
      ({albums, limited} = result);
      if (!albums.length) {
        clearSample();
        state('没有找到可试读的漫画', limited ? '已达到本次抽取范围，试试更具体的目录。' :
          '请从包含图片的文件夹打开盲盒。', sample, '/?' + new URLSearchParams({path: source}), '查看目录');
        return;
      }
      cards = queue();
      if (current && cards.length > 1 && cards[0].path === current.path) cards.push(cards.shift());
      cursor = 0;
      draw('left');
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error.status === 404) clearSample();
      errorState('无法抽取漫画', error, sample);
    } finally {
      if (activeRequest === controller) activeRequest = null;
    }
  }

  const previousPreview = () => stepPreview(-1), nextPreview = () => stepPreview(1);
  const previousBook = () => changeBook(-1, 'down'), nextBook = () => changeBook(1, 'up');
  const saveLater = () => addLater(false);
  function startReading() {
    if (current && !byId('player').hidden) byId('startReading').click();
  }
  refresh.onclick = refreshPreviews;
  byId('previousPreview').onclick = previousPreview;
  byId('nextPreview').onclick = nextPreview;
  byId('previousBook').onclick = previousBook;
  byId('nextBook').onclick = nextBook;
  byId('saveLater').onclick = saveLater;
  byId('openLater').onclick = openLater;
  byId('closeLater').onclick = () => dialog.close();
  byId('openOptions').onclick = () => options.showModal();
  byId('closeOptions').onclick = () => options.close();
  byId('resample').onclick = sample;
  byId('startReading').onclick = rememberSource;
  shortcuts({ArrowLeft: previousPreview, ArrowRight: nextPreview,
    ArrowUp: previousBook, ArrowDown: nextBook,
    f: refreshPreviews, F: refreshPreviews,
    b: saveLater, B: saveLater, r: startReading, R: startReading,
    1: () => choosePreview(0), 2: () => choosePreview(1),
    3: () => choosePreview(2), 4: () => choosePreview(3)});
  swipe({left: () => changeBook(1, 'left'), right: () => addLater(true), tap: nextPreview});
  window.addEventListener('storage', event => {
    if (!box.open || (event.key !== LATER && event.key !== null)) return;
    syncLater();
    if (dialog.open) renderLater();
  });
  function stopRequests() {
    cancelPreview();
    if (activeRequest) activeRequest.abort();
    activeRequest = null;
  }
  window.addEventListener('pagehide', () => {
    interrupted = !!activeRequest;
    stopRequests();
  });
  window.addEventListener('pageshow', event => {
    if (!event.persisted || !box.open) return;
    syncLater();
    if (dialog.open) renderLater();
    // 「换一批」期间仍有上一本书，但播放器已隐藏。历史恢复时要重启被中止的抽取。
    if (interrupted || (!current && !dialog.open)) {
      interrupted = false;
      sample();
    } else if (current) byId('readState').textContent = readBefore(current) ? '读过' : '未读';
  });
  function openBox(path, later = false) {
    if (box.open) return;
    openFromDir = getCurPath();
    source = path || openFromDir;
    current = null;
    interrupted = false;
    byId('openOptions').hidden = true;
    state('正在抽取漫画');
    syncLater();
    box.showModal();
    trigger.setAttribute('aria-expanded', 'true');
    if (later) {
      dialog.addEventListener('close', () => {
        if (box.open && !restore()) sample();
      }, {once: true});
      openLater();
    } else if (!restore()) sample();
  }

  function closeBox() {
    if (dialog.open) dialog.close();
    if (options.open) options.close();
    stopRequests();
    box.close();
  }
  trigger.onclick = () => openBox();
  byId('closeBlindbox').onclick = closeBox;
  box.addEventListener('close', () => {
    if (box.open) return;
    stopRequests();
    byId('boxMessages').replaceChildren();
    trigger.setAttribute('aria-expanded', 'false');
    trigger.focus({preventScroll: true});
  });
  // 按下和抬起都在遮罩上才关闭，避免拖动试读图松手时误退或触发底层文件操作。
  function outside(node, event) {
    const rect = node.getBoundingClientRect();
    return event.clientX < rect.left || event.clientX >= rect.right ||
      event.clientY < rect.top || event.clientY >= rect.bottom;
  }
  [box, dialog, options].forEach(node => {
    let pressedOutside = false;
    node.addEventListener('pointerdown', event => {
      pressedOutside = event.target === node && event.button === 0 && outside(node, event);
    });
    node.addEventListener('pointercancel', () => { pressedOutside = false; });
    node.addEventListener('click', event => {
      const dismiss = pressedOutside && event.target === node && outside(node, event);
      pressedOutside = false;
      if (!dismiss) return;
      if (node === box || outside(box, event)) closeBox();
      else node.close();
    });
  });
  function returnToFolder(event) {
    if (key(source) !== key(openFromDir) || event.currentTarget.getAttribute('href') === '/login') return;
    event.preventDefault();
    closeBox();
  }
  byId('shelf').onclick = returnToFolder;
  byId('stateLink').onclick = returnToFolder;

  // 阅读器返回与旧书签恢复浮窗。正常浏览时不扫描目录，也不添加历史记录。
  const params = new URLSearchParams(location.search);
  if (params.has('blindbox')) {
    const path = params.get('blindbox');
    const later = params.get('later') === '1';
    params.delete('blindbox');
    params.delete('later');
    history.replaceState(history.state, '', location.pathname + (params.size ? '?' + params : '') + location.hash);
    openBox(path, later);
  }
})();
