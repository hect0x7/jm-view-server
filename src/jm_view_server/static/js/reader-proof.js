/* 仅在用户点校对时检查当前画板。整批完成且排版未变时，才一次性插页。 */
(() => {
  'use strict';
  const button = document.getElementById('readerGridProof');
  if (!button) return;
  const label = button.querySelector('span');
  const title = button.title;
  const notice = document.getElementById('readerProofNotice');
  const message = document.getElementById('readerProofMessage');
  const undo = document.getElementById('readerProofUndo');
  const dismiss = document.getElementById('readerProofDismiss');
  let job = null, result = null;

  function progress(task) {
    return '正在校对 ' + task.done + ' / ' + task.total + ' 页';
  }

  function render() {
    const busy = !!job;
    label.textContent = busy ? '取消校对' : '智能校对';
    button.title = busy ? '停止本次检查，不改动插页' : title;
    button.setAttribute('aria-label', label.textContent);
    button.setAttribute('aria-busy', String(busy));
    notice.hidden = !busy && !result;
    undo.hidden = busy || !result?.ids;
    dismiss.hidden = busy;
    const text = busy ? progress(job) : result?.message || '';
    if (message.textContent !== text) message.textContent = text;
  }

  function finish(text, ids = null) {
    job = null;
    // 重查已对齐的页面、读取失败或主动取消时，仍可撤销上一次有效的插页。
    if (!ids && result?.revision === pageSequenceRevision) ids = result.ids;
    result = { message: text, ids, revision: pageSequenceRevision, direction: readingDirection };
    render();
  }

  function cancel(text) {
    if (!job) return;
    job.controller.abort();
    job = null;
    if (text) finish(text);
    else render();
  }

  function valid(task) {
    if (job !== task) return false;
    if (!readerGridOverlay.classList.contains('show')) {
      cancel();
      return false;
    }
    if (task.revision !== pageSequenceRevision || task.direction !== readingDirection ||
        pointerDragState || draggedSeqIndex !== null) {
      cancel('排版有变化，已停止校对。');
      return false;
    }
    return true;
  }

  function refresh() {
    if (result && (result.revision !== pageSequenceRevision ||
        (!result.ids && result.direction !== readingDirection))) result = null;
    if (!job) render();
    else valid(job);
  }

  // 只复用已解码的正文或画板图。远处未加载的页面只请求小图，禁止降级下载原图。
  async function withImage(index, signal, use) {
    const image = rawPages[index].querySelector('.page-img');
    const card = readerGridCards.get('page:' + index);
    const loaded = [image, card && card.querySelector('img')].find(img =>
      img && img.complete && img.naturalWidth > 1 && img.naturalHeight > 1);
    if (loaded) return use(loaded);

    const path = new URL(image.dataset.original, location.origin).searchParams.get('path');
    if (!path) throw new Error('Missing source');
    const request = new AbortController();
    let thumb, url;
    const abort = () => {
      request.abort();
      if (thumb) thumb.removeAttribute('src');
    };
    const timer = setTimeout(abort, 12000);
    signal.addEventListener('abort', abort, { once: true });
    try {
      const response = await fetch('/api/thumb?strict=1&w=300&h=400&path=' + encodeURIComponent(path),
        { signal: request.signal });
      if (!response.ok) throw new Error('Thumbnail unavailable');
      const blob = await response.blob();
      if (request.signal.aborted) throw new Error('Thumbnail cancelled');
      url = URL.createObjectURL(blob);
      thumb = new Image();
      thumb.src = url;
      await thumb.decode();
      if (request.signal.aborted) throw new Error('Thumbnail cancelled');
      return use(thumb);
    } finally {
      clearTimeout(timer);
      signal.removeEventListener('abort', abort);
      if (url) URL.revokeObjectURL(url);
    }
  }

  function commit(sequence, preview = false) {
    pageSequence = sequence;
    saveSequenceState();
    applySequenceToDOM({ blanksOnly: true });
    if (preview && !isGridDoublePreview) setReaderGridDoublePreview(true);
    else rebuildReaderGrid();
  }

  function apply(matches, missing) {
    if (!matches.length) {
      if (missing) finish('有 ' + missing + ' 页无法读取，已跳过相关区段，顺序未变。');
      else if (result?.ids) finish('跨页已经对齐，未重复插页。');
      else finish('没发现需要拼在一起的跨页，顺序未变。');
      return;
    }
    const before = new Set(matches.flatMap(match => match.before));
    const ids = new Set(), next = [];
    const prefix = 'proof_' + Date.now() + '_' + Math.random().toString(36).slice(2) + '_';
    pageSequence.forEach(item => {
      if (item.type === 'page' && before.has(item.pageIndex)) {
        const id = prefix + ids.size;
        ids.add(id);
        next.push({ type: 'blank', id });
      }
      next.push(item);
    });
    // 提交会同步触发画板更新，结束本次检查后再让界面接收新序列。
    job = null;
    commit(next, true);
    const { first, second } = matches[0];
    const pairs = matches.reduce((count, match) => count + match.pairs, 0);
    const pages = '第 ' + (first + 1) + '、' + (second + 1) + ' 页';
    let text = ids.size === 1 && pairs === 1 ?
      '已在第 ' + (first + 1) + ' 页前补 1 张空白页，' + pages + '现在并排。' :
      '已补 ' + ids.size + ' 张空白页，对齐 ' + pairs + ' 组跨页，首组为' + pages + '。';
    if (missing) text += '另有 ' + missing + ' 页无法读取。';
    finish(text, ids);
    const card = readerGridCards.get('page:' + first);
    if (card) card.scrollIntoView({ block: 'center', inline: 'nearest' });
  }

  async function check(task, sequence, albums) {
    const sample = document.createElement('canvas');
    sample.width = 160;
    sample.height = 224;
    const ctx = sample.getContext('2d', { willReadFrequently: true });
    if (!ctx) return finish('当前浏览器无法读取画面，仍可手动插页。');

    const scores = [], missing = new Set(), wide = [];
    let previous = null, failures = 0;
    let yieldAt = performance.now() + 8, announceAt = performance.now() + 200;
    for (let i = 0; i < sequence.length; i++) {
      if (!valid(task)) return;
      const item = sequence[i];
      if (item.type !== 'page') { previous = null; continue; }
      const page = item.pageIndex;
      try {
        const current = await withImage(page, task.controller.signal, image => {
          const aspect = image.naturalWidth / image.naturalHeight;
          if (aspect >= 1.2) {
            wide.push({ page, naturalWidth: image.naturalWidth, naturalHeight: image.naturalHeight });
            return null;
          }
          if (Number(rawPages[page].querySelector('.page-img').dataset.rotate)) return null;
          ctx.fillStyle = '#fff';
          ctx.fillRect(0, 0, sample.width, sample.height);
          ctx.drawImage(image, 0, 0, sample.width, sample.height);
          return ReaderProof.sample(ctx.getImageData(0, 0, sample.width, sample.height), aspect);
        });
        if (!valid(task)) return;
        if (previous && current && albums[sequence[i - 1].pageIndex] === albums[page]) {
          scores[i - 1] = ReaderProof.score(previous, current, task.direction);
        }
        previous = current;
        failures = 0;
      } catch (error) {
        if (!valid(task)) return;
        missing.add(page);
        previous = null;
        if (++failures >= 3) return finish('连续多页无法读取，请检查连接和原图后重试。');
      }
      task.done++;
      const now = performance.now();
      if (now >= announceAt) {
        message.textContent = progress(task);
        announceAt = now + 200;
      }
      if (now >= yieldAt) {
        await new Promise(resolve => requestAnimationFrame(resolve));
        yieldAt = performance.now() + 8;
      }
    }
    if (!valid(task)) return;
    // 只补充未识别的横图，优先保留正文已给出的分类，再按实际双页分组判断。
    wide.forEach(size => {
      const image = rawPages[size.page].querySelector('.page-img');
      if (!image.dataset.readerWide) updateImagePageType(image, size);
    });
    const matches = ReaderProof.plan(sequence, buildDoubleGroups(), scores, missing, albums);
    if (valid(task)) apply(matches, missing.size);
  }

  button.onclick = () => {
    if (job) return cancel('已取消校对，顺序未变。');
    if (pointerDragState || draggedSeqIndex !== null || !readerGridOverlay.classList.contains('show')) return;
    if (typeof ReaderProof === 'undefined') return finish('校对组件未加载，请刷新阅读页后重试。');
    const sequence = pageSequence.slice();
    const books = doublePageBooks(sequence);
    if (!books) return finish('不同册的页面已交错，请单独打开要校对的一册。');
    const albums = [];
    let total = 0;
    books.forEach((book, index) => book.forEach(item => {
      if (item.type !== 'page') return;
      albums[item.pageIndex] = index;
      total++;
    }));
    const task = job = {
      revision: pageSequenceRevision, direction: readingDirection,
      controller: new AbortController(), done: 0, total
    };
    render();
    check(task, sequence, albums).catch(() => {
      if (job === task) finish('校对未完成，请重试。');
    });
  };

  undo.onclick = () => {
    if (job || pointerDragState || draggedSeqIndex !== null) return;
    refresh();
    if (!result?.ids) return;
    const ids = result.ids;
    result = null;
    commit(pageSequence.filter(item => item.type !== 'blank' || !ids.has(item.id)));
    finish('已撤销校对，原来的顺序和插页已保留。');
    button.focus({ preventScroll: true });
  };
  dismiss.onclick = () => {
    result = null;
    cancel();
    render();
    button.focus({ preventScroll: true });
  };
  window.addEventListener('jmv:reader-grid-update', refresh);
  window.addEventListener('jmv:reader-grid-open', refresh);
  window.addEventListener('jmv:reader-grid-close', () => cancel());
  window.addEventListener('pagehide', () => cancel());
})();
