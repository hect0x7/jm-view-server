(function () {
  'use strict';
  const {byId, key, load, save, remember, rank, readerUrl, fetchJSON,
    state, errorState, showArt, shortcuts, swipe} = window.JmvDiscovery;
  const SESSION = 'jmv-radio-session';
  const RECENT = 'jmv-radio-recent';
  let sources, cards, cursor, album, page, activeRequest;
  let focused = false;

  function focusPicture(on) {
    if (on && byId('player').hidden) return;
    focused = on;
    const button = byId('radioFocus');
    button.setAttribute('aria-pressed', String(on));
    button.title = on ? '退出大图 (Esc)' : '只看画面 (F)';
    button.querySelector('[data-ds-icon]').innerHTML = icon(on ? 'fit' : 'fullscreen');
    document.querySelector('.ds-screen').classList.toggle('radio-focused', on);
  }

  function queue() {
    return rank(Array.from(sources.values()), load(RECENT, []))
      .map(item => ({source: key(item.path)}));
  }

  function restore(records, start) {
    sources = new Map(records.filter(item => typeof item.path === 'string' && item.path)
      .map(item => [key(item.path), item]));
    const saved = load(SESSION, {}, true);
    const previous = Array.isArray(saved.cards) ? saved.cards : [];
    cards = previous.filter(card => card && sources.has(card.source));
    const known = new Set(cards.map(card => card.source));
    cards.push(...queue().filter(card => !known.has(card.source)));
    cursor = cards.indexOf(previous[saved.cursor]);
    if (start && sources.has(key(start))) {
      const requested = key(start);
      if (cursor >= 0 && cards[cursor].source === requested) {
        delete cards[cursor].image;
      } else {
        // Opening an explicit pick must not fabricate history for unvisited cards.
        const remaining = cards.slice(cursor + 1).filter(card => card.source !== requested);
        cards = cards.slice(0, cursor + 1).concat({source: requested}, remaining);
        cursor++;
      }
    }
    cursor = Math.max(0, cursor);
    if (cursor > 48) {
      cards = cards.slice(cursor - 48);
      cursor = 48;
    }
  }

  function renderPage(direction) {
    const image = album.images[page];
    const anchor = page === album.index;
    byId('pageNo').textContent = page + 1;
    byId('pageTotal').textContent = album.images.length;
    byId('pagePrev').disabled = page === 0;
    byId('pageNext').disabled = page === album.images.length - 1;
    byId('radioOrigin').disabled = anchor;
    byId('originText').textContent = anchor ? '收藏页' : '回第 ' + (album.index + 1) + ' 页';
    byId('startReading').href = readerUrl(album.path, image, 'radio');
    showArt('/view_file?' + new URLSearchParams({path: image}), album.title + ' 第 ' + (page + 1) + ' 页', direction);
    cards[cursor].image = image;
    save(SESSION, {cards, cursor}, true);
  }

  function showTrack(index, context, direction) {
    album = context;
    cursor = index;
    const card = cards[cursor];
    page = album.images.indexOf(card.image);
    if (page < 0) page = album.index;
    const date = new Date(sources.get(card.source).created_at * 1000);
    byId('radioDate').textContent = Number.isFinite(+date) ? '收藏于 ' + date.toLocaleDateString() : '';
    byId('radioCount').textContent = sources.size + ' 张收藏';
    byId('bookTitle').title = byId('bookTitle').textContent = album.title;
    byId('radioPrev').disabled = cursor === 0 || sources.size < 2;
    byId('radioNext').disabled = sources.size < 2;
    byId('radioFocus').hidden = false;
    remember(RECENT, card.source);
    state();
    renderPage(direction);
  }

  async function tune(index, direction) {
    if (activeRequest) return;
    const controller = activeRequest = new AbortController();
    byId('player').setAttribute('aria-busy', 'true');
    try {
      // Remove broken links only from this queue. Never change the favorites file.
      for (let tries = 0; cards.length && tries < 8; tries++) {
        const entry = cards[index];
        const params = new URLSearchParams({path: sources.get(entry.source).path});
        try {
          const context = await fetchJSON('/api/radio/context?' + params, controller.signal);
          if (!controller.signal.aborted) {
            showTrack(index, context, direction);
            if (tries) toast('已跳过失效收藏，原记录仍保留', 'warning');
          }
          return;
        } catch (error) {
          if (error.status !== 404 && error.status !== 400) throw error;
          sources.delete(entry.source);
          const before = cards.slice(0, index).filter(card => card.source !== entry.source).length;
          cards = cards.filter(card => card.source !== entry.source);
          index = Math.max(0, Math.min(cards.length - 1, before - (direction === 'down' ? 1 : 0)));
        }
      }
      if (cards.length) {
        state('部分收藏已失效', '跳过失效记录，继续寻找可用的原图。', () => tune(index, direction),
          '/favorites', '整理收藏');
      } else {
        state('收藏的原图已失效', '原图可能已移动或删除，收藏记录仍保留。', () => boot(),
          '/favorites', '整理收藏');
      }
    } catch (error) {
      if (!controller.signal.aborted) errorState('无法读取原书', error, () => tune(index, direction));
    } finally {
      if (activeRequest === controller) {
        activeRequest = null;
        byId('player').removeAttribute('aria-busy');
        if (byId('player').hidden) {
          if (focused) focusPicture(false);
          byId('radioFocus').hidden = true;
        }
      }
    }
  }

  function changeTrack(step) {
    if (activeRequest || byId('player').hidden || sources.size < 2 || cursor + step < 0) return;
    if (cursor + step === cards.length) {
      // Retain a bounded back stack when the next randomized cycle starts.
      cards = cards.slice(-48);
      cursor = cards.length - 1;
      const next = queue();
      if (next[0].source === cards[cursor].source) next.push(next.shift());
      cards.push(...next);
    }
    tune(cursor + step, step < 0 ? 'down' : 'up');
  }

  function changePage(step) {
    if (activeRequest || byId('player').hidden || !album) return;
    const target = step === 0 ? album.index : page + step;
    if (target < 0 || target >= album.images.length || page === target) return;
    const direction = target < page ? 'right' : 'left';
    page = target;
    renderPage(direction);
  }

  async function boot(start) {
    if (activeRequest) return;
    if (focused) focusPicture(false);
    byId('radioFocus').hidden = true;
    const controller = activeRequest = new AbortController();
    state('正在读取收藏图片…');
    try {
      const {images} = await fetchJSON('/api/favorites', controller.signal);
      if (controller.signal.aborted) return;
      restore(images, start);
      if (start && sources.size && !sources.has(key(start))) toast('这张图片已不在收藏中', 'warning');
      if (!cards.length) {
        state('还没有收藏图片', '看本时长按喜欢的一页，再点「收藏图片」。', null, '/', '去浏览文件');
        return;
      }
      activeRequest = null;
      await tune(cursor);
    } catch (error) {
      if (!controller.signal.aborted) errorState('无法读取收藏', error, () => boot(start));
    } finally {
      if (activeRequest === controller) activeRequest = null;
    }
  }

  const prev = () => changeTrack(-1), next = () => changeTrack(1);
  const left = () => changePage(-1), right = () => changePage(1);
  byId('radioPrev').onclick = prev;
  byId('radioNext').onclick = next;
  byId('pagePrev').onclick = left;
  byId('pageNext').onclick = right;
  byId('radioOrigin').onclick = () => changePage(0);
  const toggleFocus = () => focusPicture(!focused);
  byId('radioFocus').onclick = toggleFocus;
  shortcuts({ArrowUp: prev, ArrowDown: next, ArrowLeft: left, ArrowRight: right,
    f: toggleFocus, F: toggleFocus, Escape: () => focusPicture(false)});
  swipe({up: next, down: prev, left: right, right: left, tap: toggleFocus});

  let lastWheel = 0;
  byId('stage').addEventListener('wheel', event => {
    if (event.ctrlKey || Math.abs(event.deltaY) < Math.max(Math.abs(event.deltaX), 1) ||
        document.querySelector('dialog[open]')) return;
    const now = Date.now();
    if (now - lastWheel > 220) changeTrack(event.deltaY > 0 ? 1 : -1);
    lastWheel = now;
  }, {passive: true});

  window.addEventListener('pagehide', () => {
    if (activeRequest) activeRequest.abort();
    activeRequest = null;
  });
  window.addEventListener('pageshow', event => { if (event.persisted) boot(); });
  const start = new URLSearchParams(location.search).get('image');
  if (start) history.replaceState(history.state, '', location.pathname);
  boot(start);
})();
