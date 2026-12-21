/* Director's cuts: every edit commits against one revision, never against a stale index. */
(function () {
  'use strict';
  renderShell('files');
  const $ = id => document.getElementById(id);
  const {request, thumbnail} = JmvCuts;
  const pencil = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m4 15 12-12a2 2 0 0 1 3 0l2 2a2 2 0 0 1 0 3L9 20l-6 1zM14 5l5 5"/></svg>';
  const icons = {pencil};
  document.querySelectorAll('[data-cut-icon]').forEach(span => {
    span.setAttribute('aria-hidden', 'true');
    span.innerHTML = icons[span.dataset.cutIcon] || icon(span.dataset.cutIcon);
  });
  const items = $('cutItems');
  const workspace = $('cutsWorkspace');
  const viewport = document.querySelector('.cuts-scroll');
  const gallery = $('cutGallery');
  const sources = $('cutSources');
  const sourceStrip = $('cutSourceStrip');
  const search = $('cutSourceSearch');
  let library = [], current = null, busy = false, downloading = false;
  let previousId = null, favorites = null, sourceRequest, sourceError = '', expanded = false;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function art(url, label) {
    const frame = el('span', 'cuts-art');
    function placeholder() {
      frame.innerHTML = icon('images');
      frame.title = url ? '原图不可用' : '尚未添加图片';
    }
    if (url) {
      const image = new Image();
      image.loading = 'lazy';
      image.alt = label || '';
      image.addEventListener('error', placeholder, {once: true});
      image.src = url;
      frame.appendChild(image);
    } else placeholder();
    return frame;
  }

  function showError(error) {
    const alert = $('cutError');
    alert.hidden = false;
    alert.querySelector('span').textContent = error.message;
    alert.scrollIntoView({block: 'nearest'});
  }

  function block(on) {
    busy = on;
    workspace.inert = on;
    workspace.setAttribute('aria-busy', String(on));
    $('newCut').disabled = on || !$('cutLoading').hidden;
    $('cancelNewCut').disabled = on;
    $('retryCuts').disabled = on;
  }

  function syncCutSelect(selectedId) {
    const active = library.find(cut => cut.id === selectedId) || current;
    $('cutSelectValue').textContent = active ? active.title : '';
    $('cutSelectPanel').querySelectorAll('[role="menuitemradio"]').forEach(btn => {
      btn.setAttribute('aria-checked', String(!!active && btn.dataset.id === active.id));
    });
  }

  function closeCutMenu(restoreFocus) {
    const panel = $('cutSelectPanel');
    const trigger = $('cutSelect');
    if (!panel || panel.hidden) return;
    panel.hidden = true;
    trigger.setAttribute('aria-expanded', 'false');
    if (restoreFocus) trigger.focus({preventScroll: true});
  }

  function openCutMenu(edge) {
    const panel = $('cutSelectPanel');
    const trigger = $('cutSelect');
    if (!panel || !panel.children.length) return;
    panel.hidden = false;
    trigger.setAttribute('aria-expanded', 'true');
    const items = Array.from(panel.querySelectorAll('[role="menuitemradio"]'));
    let target = items.find(btn => btn.getAttribute('aria-checked') === 'true') || items[0];
    if (edge === 'first') target = items[0];
    else if (edge === 'last') target = items[items.length - 1];
    if (target) {
      target.focus({preventScroll: true});
      target.scrollIntoView({block: 'nearest'});
    }
  }

  function renderShelf() {
    closeCutMenu(false);
    $('cutList').replaceChildren();
    $('cutSelectPanel').replaceChildren();
    $('cutCount').textContent = library.length;
    library.forEach(cut => {
      const selected = cut.id === current.id;
      const pick = el('button', 'cuts-book');
      pick.type = 'button';
      pick.title = cut.title;
      pick.dataset.id = cut.id;
      pick.setAttribute('aria-pressed', String(selected));
      const text = el('span', 'cuts-book-info');
      text.append(el('b', '', cut.title), el('small', '', cut.clips + ' 个片段 · ' + cut.pages + ' 页'));
      pick.append(art(cut.cover), text);
      $('cutList').appendChild(pick);

      const menuItem = el('button', 'cuts-menu-item');
      menuItem.type = 'button';
      menuItem.setAttribute('role', 'menuitemradio');
      menuItem.setAttribute('aria-checked', String(selected));
      menuItem.dataset.id = cut.id;
      const label = el('span', 'cuts-menu-item-label', cut.title);
      const check = el('span', 'cuts-menu-item-check', '✓');
      check.setAttribute('aria-hidden', 'true');
      menuItem.append(label, check);
      $('cutSelectPanel').appendChild(menuItem);
    });
    syncCutSelect(current.id);
  }

  function tool(action, name, symbol, disabled) {
    const button = el('button', 'btn btn-ghost btn-icon');
    button.type = 'button';
    button.dataset.action = action;
    button.title = name;
    button.setAttribute('aria-label', name);
    button.disabled = !!disabled;
    button.innerHTML = icons[symbol] || icon(symbol);
    return button;
  }

  function row(item, index) {
    const line = el('li', 'card cuts-row');
    line.dataset.id = item.id;
    const grip = tool('position', '拖动排序或点击指定位置 · Alt + ↑ / ↓ 移动', '');
    grip.classList.add('cuts-grip');
    grip.textContent = String(index + 1).padStart(2, '0');
    grip.setAttribute('aria-label', '第 ' + (index + 1) + ' 项，拖动排序或点击指定位置');
    grip.setAttribute('aria-keyshortcuts', 'Alt+ArrowUp Alt+ArrowDown');
    grip.disabled = current.items.length === 1;
    line.appendChild(grip);
    const info = el(item.type === 'clip' ? 'button' : 'div', 'cuts-clip-info');
    if (item.type === 'blank') {
      line.classList.add('is-blank');
      const frame = el('span', 'cuts-blank');
      frame.innerHTML = icon('insertPage');
      line.appendChild(frame);
      info.append(el('b', '', '空白页'), el('small', '', '双页对齐'));
    } else {
      const n = item.paths.length;
      const end = item.start + n - 1;
      const preview = el('button', 'cuts-strip');
      preview.type = 'button';
      preview.title = '修改片段范围';
      preview.dataset.action = 'edit';
      preview.disabled = item.missing.length === n;
      preview.setAttribute('aria-label', '修改「' + item.title + '」片段范围');
      const samples = n === 1 ? [0] : n === 2 ? [0, 1] : [0, Math.floor(n / 2), n - 1];
      samples.forEach(i => preview.appendChild(art(item.missing.includes(i) ? '' : thumbnail(item.paths[i]))));
      line.appendChild(preview);
      const title = el('b', '', item.title);
      title.title = item.paths[0];
      const pageLabel = n === 1 ? '第 ' + item.start + ' 页' : '第 ' + item.start + '–' + end + ' 页 · 共 ' + n + ' 页';
      info.append(title, el('small', '', pageLabel));
      info.type = 'button';
      info.dataset.action = 'edit';
      info.disabled = preview.disabled;
      if (item.missing.length) info.appendChild(el('small', 'cuts-lost', item.missing.length + ' 页失效'));
      if (!preview.disabled) info.appendChild(el('small', 'cuts-edit-label', '修改页码'));
    }
    line.append(info, tool('remove', item.type === 'blank' ? '移除空白页' : '移除片段', 'trash'));
    return line;
  }

  function render(cut) {
    const switched = !current || !cut || current.id !== cut.id;
    current = cut;
    $('cutError').hidden = true;
    workspace.hidden = false;
    workspace.classList.toggle('is-starting', !cut);
    $('newCut').hidden = !cut;
    $('cancelNewCut').hidden = !!cut || !previousId;
    $('cutHero').hidden = $('cutTimeline').hidden = !cut;
    $('cutGuide').hidden = $('cutSetup').hidden = !!cut;
    $('cutMissing').hidden = true;
    history.replaceState(history.state, '', cut ? '/cuts?cut=' + cut.id : '/cuts');
    if (switched) {
      search.value = '';
      expanded = false;
      renderSources();
      viewport.scrollTop = 0;
    }
    if (!cut) return;
    previousId = null;
    renderShelf();
    $('cutTitle').textContent = cut.title;
    const blanks = cut.items.length - cut.clips;
    const stats = [cut.clips + ' 个片段', cut.pages + ' 张原图'];
    if (blanks) stats.push(blanks + ' 张插页');
    $('cutStats').replaceChildren(...stats.map(label => el('span', '', label)));
    $('cutArt').replaceChildren(art(cut.cover, cut.title));
    const unavailable = cut.pages === cut.missing;
    $('cutReadTools').hidden = !cut.pages;
    $('cutCover').disabled = unavailable;
    $('cutMissing').hidden = !cut.missing;
    $('cutMissing').textContent = '有 ' + cut.missing + ' 张原图已失效。阅读时将跳过这些页，恢复原图或移除相关片段后可导出。';
    $('downloadCut').disabled = downloading || !cut.pages || !!cut.missing;
    $('readCut').setAttribute('aria-disabled', String(unavailable));
    if (unavailable) $('readCut').removeAttribute('href');
    else $('readCut').href = '/jm_view?cut=' + cut.id;
    $('cutTip').textContent = !cut.clips ? '插入空白页可以对齐双页。' :
      cut.items.length > 1 ? '拖动左边的序号调整顺序，点片段修改页码。' :
        '点片段可以重新选页。再加一段，就能拖动序号排序。';
    items.replaceChildren(...cut.items.map(row));
  }

  function saved(cut) {
    const {items: detail, ...summary} = cut;
    library = [summary].concat(library.filter(entry => entry.id !== cut.id));
    render(cut);
  }

  async function load() {
    if (busy) return;
    block(true);
    try {
      const data = await request('/api/cuts');
      library = data.cuts;
      const id = new URLSearchParams(location.search).get('cut');
      const selected = library.find(cut => cut.id === id) || library[0];
      previousId = null;
      render(selected ? (await request('/api/cuts/' + selected.id)).cut : null);
      if (id && (!selected || id !== selected.id)) toast('原选集已不存在', 'warning');
    } catch (error) { showError(error); }
    finally { $('cutLoading').hidden = true; block(false); }
  }

  async function switchTo(id) {
    if (busy || current?.id === id) return;
    block(true);
    try {
      render((await request('/api/cuts/' + id)).cut);
      viewport.scrollTop = 0;
    } catch (error) {
      if (current) syncCutSelect(current.id);
      showError(error);
    } finally { block(false); }
  }

  async function change(data, focus) {
    if (busy) return;
    block(true);
    try {
      const result = await request('/api/cuts/' + current.id, 'PUT', {revision: current.revision, ...data});
      saved(result.cut);
    } catch (error) {
      showError(error);
      return;
    } finally { block(false); }
    if (focus) {
      const line = items.children[focus.index];
      if (line) {
        const button = line.querySelector('[data-action="' + focus.action + '"]');
        (button && !button.disabled ? button : line.querySelector('.cuts-grip')).focus({preventScroll: true});
        line.scrollIntoView({block: 'nearest'});
      }
    }
  }

  function nameCut(edit) {
    JmvModal.prompt({
      icon: edit ? 'book' : 'plus', title: edit ? '重命名选集' : '新建选集',
      defaultValue: edit ? current.title : '', placeholder: '输入选集名称',
      description: '选集在这台服务器上共享，只保存原图路径。',
      confirmText: edit ? '保存' : '新建',
      validate: value => !value || Array.from(value).length > 64 ? '请输入 1 至 64 个字符' : '',
      onConfirm: async title => {
        const result = edit ? await request('/api/cuts/' + current.id, 'PUT', {
          action: 'rename', revision: current.revision, title
        }) : await request('/api/cuts', 'POST', {title});
        saved(result.cut);
        viewport.scrollTop = 0;
      }
    });
  }

  $('deleteCut').addEventListener('click', async () => {
    const cut = current;
    const ok = await JmvModal.confirm({
      title: '删除「' + cut.title + '」？', danger: true, icon: 'trash',
      description: '其他设备也将看不到这个选集。原图和收藏记录都会保留。',
      confirmText: '删除选集',
      onConfirm: () => request('/api/cuts/' + cut.id, 'DELETE', {revision: cut.revision})
    });
    if (ok) {
      history.replaceState(history.state, '', '/cuts');
      await load();
    }
  });
  $('newCut').addEventListener('click', () => {
    previousId = current.id;
    render(null);
    (favorites?.length ? $('cutSourceTitle') : $('cutGuide').querySelector('h2')).focus({preventScroll: true});
  });
  $('cancelNewCut').addEventListener('click', () => switchTo(previousId));
  $('createEmptyCut').addEventListener('click', () => nameCut(false));
  $('renameCut').addEventListener('click', () => nameCut(true));
  $('retryCuts').addEventListener('click', load);
  $('cutSelect').addEventListener('click', event => {
    event.stopPropagation();
    if ($('cutSelectPanel').hidden) openCutMenu();
    else closeCutMenu(false);
  });
  $('cutSelect').addEventListener('keydown', event => {
    if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      openCutMenu();
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      openCutMenu('last');
    }
  });
  $('cutSelectPanel').addEventListener('click', event => {
    const item = event.target.closest('[role="menuitemradio"]');
    if (!item) return;
    closeCutMenu(true);
    switchTo(item.dataset.id);
  });
  $('cutSelectPanel').addEventListener('keydown', event => {
    const items = Array.from($('cutSelectPanel').querySelectorAll('[role="menuitemradio"]'));
    if (!items.length) return;
    const idx = items.indexOf(document.activeElement);
    if (event.key === 'Escape' || event.key === 'Esc') {
      event.preventDefault();
      closeCutMenu(true);
    } else if (event.key === 'ArrowDown') {
      event.preventDefault();
      const next = items[(idx + 1) % items.length];
      next.focus({preventScroll: true});
      next.scrollIntoView({block: 'nearest'});
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      const prev = items[(idx - 1 + items.length) % items.length];
      prev.focus({preventScroll: true});
      prev.scrollIntoView({block: 'nearest'});
    } else if (event.key === 'Home') {
      event.preventDefault();
      items[0].focus({preventScroll: true});
      items[0].scrollIntoView({block: 'nearest'});
    } else if (event.key === 'End') {
      event.preventDefault();
      items[items.length - 1].focus({preventScroll: true});
      items[items.length - 1].scrollIntoView({block: 'nearest'});
    } else if (event.key === 'Tab') {
      closeCutMenu(false);
    }
  });
  document.addEventListener('click', event => {
    if (!$('cutSelectPanel').hidden && !$('cutSelectWrap').contains(event.target)) {
      closeCutMenu(false);
    }
  });
  $('cutList').addEventListener('click', event => {
    const button = event.target.closest('[data-id]');
    if (button) switchTo(button.dataset.id);
  });
  $('cutBlank').addEventListener('click', () => change({action: 'blank'},
    {index: current.items.length, action: 'position'}));
  window.addEventListener('jmv:cut-saved', event => {
    const appended = current && current.id === event.detail.id && event.detail.items.length > current.items.length;
    saved(event.detail);
    if (appended) {
      if (expanded) collapseSources();
      items.lastElementChild.scrollIntoView({block: 'nearest'});
    }
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) { load(); loadSources(); }
  });

  // Favorites stay in the editor, so picking a second book takes just one more click.
  function renderSources(append = false) {
    const full = !current || expanded;
    const total = favorites?.length || 0;
    const toggle = $('toggleCutSources');
    const state = $('cutSourceState');
    const more = $('moreCutSources');
    sources.classList.toggle('is-expanded', full);
    $('cutSourceTitle').textContent = current ? '从收藏添加片段' : '点一张收藏图';
    $('cutSourceTitle').parentElement.hidden = !total;
    $('cutSteps').hidden = !!current;
    $('cutSourceHint').hidden = !total || !current;
    $('cutSourceHint').textContent = '点收藏图选页，再点「添加片段」接到末尾。';
    $('retryCutSources').hidden = !sourceError;
    $('noCutSources').hidden = !favorites || !!total;
    toggle.hidden = !current || total <= 3;
    toggle.textContent = expanded ? '收起' : '全部 ' + total + ' 张';
    toggle.setAttribute('aria-expanded', String(full));
    search.hidden = !full || total <= 6;
    if (!append) sourceStrip.replaceChildren();
    more.hidden = true;
    state.hidden = false;
    if (!favorites) {
      state.textContent = sourceError || '正在读取收藏图片…';
      return;
    }
    const term = search.hidden ? '' : search.value.trim().toLocaleLowerCase();
    const matches = term ? favorites.filter(item => item.label.toLocaleLowerCase().includes(term)) : favorites;
    state.hidden = !term || !!matches.length;
    state.textContent = '没有匹配的收藏，请换个作品名或文件名。';
    const limit = Math.min(matches.length, full ? sourceStrip.childElementCount + 48 : 12);
    for (let i = sourceStrip.childElementCount; i < limit; i++) {
      const item = matches[i];
      const choice = el('button', 'cuts-source');
      choice.type = 'button';
      choice.title = item.path;
      choice.dataset.source = item.path;
      choice.setAttribute('aria-label', '选择页码，' + item.label);
      const picture = art(thumbnail(item.path));
      const image = picture.querySelector('img');
      image.addEventListener('error', () => { picture.textContent = '预览不可用'; }, {once: true});
      choice.append(picture, el('b', '', item.title), el('small', '', item.name));
      sourceStrip.appendChild(choice);
    }
    more.hidden = !full || limit === matches.length;
  }
  async function loadSources() {
    if (sourceRequest) sourceRequest.abort();
    const controller = sourceRequest = new AbortController();
    sourceError = '';
    favorites = null;
    renderSources();
    try {
      const data = await request('/api/favorites', 'GET', null, controller.signal);
      if (controller.signal.aborted) return;
      favorites = data.images.map(({path}) => {
        const parts = path.split(/[\\/]/);
        const name = parts.pop(), title = parts.pop() || name;
        return {path, name, title, label: title + ' / ' + name};
      });
    } catch (error) {
      if (controller.signal.aborted) return;
      sourceError = error.message;
    }
    renderSources();
  }
  function collapseSources() {
    expanded = false;
    search.value = '';
    renderSources();
  }
  $('toggleCutSources').addEventListener('click', () => {
    if (expanded) return collapseSources();
    expanded = true;
    renderSources();
  });
  $('moreCutSources').addEventListener('click', () => renderSources(true));
  $('retryCutSources').addEventListener('click', loadSources);
  search.addEventListener('input', () => renderSources());
  sourceStrip.addEventListener('click', event => {
    const choice = event.target.closest('[data-source]');
    if (choice && !busy) JmvCuts.open(choice.dataset.source, null, current?.id || '');
  });

  // Covers are selected from the edition itself, even if a favorite was later removed.
  let galleryPages, galleryOffset;
  function moreImages() {
    const next = Math.min(galleryOffset + 48, galleryPages.length);
    for (; galleryOffset < next; galleryOffset++) {
      const path = galleryPages[galleryOffset];
      const choice = el('button');
      choice.type = 'button';
      choice.dataset.index = galleryOffset;
      const filename = path.split(/[\\/]/).slice(-2).join(' / ');
      choice.title = filename;
      choice.setAttribute('aria-label', filename);
      choice.setAttribute('aria-pressed', String(path === current.cover_path));
      choice.appendChild(art(thumbnail(path)));
      $('cutGalleryImages').appendChild(choice);
    }
    $('moreCutImages').hidden = next === galleryPages.length;
  }
  function openGallery() {
    galleryOffset = 0;
    $('cutGalleryImages').replaceChildren();
    const unique = new Set();
    current.items.filter(item => item.type === 'clip').forEach(item => {
      const missing = new Set(item.missing);
      item.paths.forEach((path, i) => { if (!missing.has(i)) unique.add(path); });
    });
    galleryPages = Array.from(unique);
    moreImages();
    gallery.showModal();
    gallery.querySelector('.cuts-gallery-scroll').scrollTop = 0;
  }
  gallery.addEventListener('click', event => { if (event.target === gallery) gallery.close(); });
  $('closeGallery').addEventListener('click', () => gallery.close());
  $('moreCutImages').addEventListener('click', moreImages);
  $('cutGalleryImages').addEventListener('click', event => {
    const choice = event.target.closest('button');
    if (!choice) return;
    const path = galleryPages[Number(choice.dataset.index)];
    gallery.close();
    change({action: 'cover', path});
  });
  $('cutCover').addEventListener('click', openGallery);

  function move(item, index, action) {
    if (index === current.items.indexOf(item) || index < 0 || index >= current.items.length) return;
    return change({action: 'move', item: item.id, index}, {index, action});
  }
  items.addEventListener('keydown', event => {
    const grip = event.target.closest('.cuts-grip');
    if (!grip || busy || !event.altKey || !['ArrowUp', 'ArrowDown'].includes(event.key)) return;
    event.preventDefault();
    const index = current.items.findIndex(item => item.id === grip.closest('.cuts-row').dataset.id);
    move(current.items[index], index + (event.key === 'ArrowUp' ? -1 : 1), 'position');
  });
  items.addEventListener('click', async event => {
    const button = event.target.closest('[data-action]');
    if (!button || busy) return;
    const line = button.closest('.cuts-row');
    const item = current.items.find(entry => entry.id === line.dataset.id);
    const index = current.items.indexOf(item);
    const action = button.dataset.action;
    if (action === 'position') {
      if (performance.now() < ignoreClickUntil) return;
      const total = current.items.length;
      const pos = await JmvModal.prompt({
        icon: 'list', title: '移动到第几位？', description: '输入 1 至 ' + total + '，或直接拖动序号调整顺序。',
        defaultValue: String(index + 1), confirmText: '移动',
        validate: value => /^\d+$/.test(value) && +value >= 1 && +value <= total ? '' : '请输入有效位置'
      });
      if (pos) move(item, +pos - 1, 'position');
      return;
    }
    if (action === 'edit') {
      const source = item.paths.find((path, i) => !item.missing.includes(i));
      if (source) JmvCuts.open(source, {cut: current, item});
      return;
    }
    if (action === 'remove') {
      if (item.type === 'clip' && !await JmvModal.confirm({
        title: '从选集中移除片段？', description: '将移除「' + item.title + '」的 ' + item.paths.length + ' 页。原图保留在原处。',
        confirmText: '移除', icon: 'trash', danger: true
      })) return;
      change({action: 'remove', item: item.id}, {index: Math.min(index, current.items.length - 2), action: 'position'});
    }
  });

  // Dragging is limited to the numbered handle, so the rest of each card scrolls normally.
  let drag, ignoreClickUntil = 0;
  function markDrop() {
    if (!drag || !drag.active) return;
    const rect = viewport.getBoundingClientRect();
    if (drag.y < rect.top + 44) viewport.scrollTop -= 10;
    if (drag.y > rect.bottom - 64) viewport.scrollTop += 10;
    const hit = document.elementFromPoint(drag.x, drag.y);
    const row = hit && hit.closest('.cuts-row');
    if (drag.target !== row) {
      if (drag.target) delete drag.target.dataset.drop;
      drag.target = row;
      if (row && row !== drag.line) {
        row.dataset.drop = row.offsetTop < drag.line.offsetTop ? 'before' : 'after';
      }
    }
    drag.raf = requestAnimationFrame(markDrop);
  }
  function finishDrag(commit) {
    if (!drag) return;
    const {active, line, target, raf} = drag;
    drag = null;
    cancelAnimationFrame(raf);
    line.classList.remove('is-moving');
    if (target) delete target.dataset.drop;
    if (!active) return;
    ignoreClickUntil = performance.now() + 400;
    if (commit && target && target !== line) {
      const item = current.items.find(entry => entry.id === line.dataset.id);
      move(item, current.items.findIndex(entry => entry.id === target.dataset.id), 'position');
    }
  }
  items.addEventListener('pointerdown', event => {
    const grip = event.target.closest('.cuts-grip');
    if (!event.isPrimary || drag) { finishDrag(false); return; }
    if (!grip || event.button !== 0 || busy) return;
    grip.setPointerCapture(event.pointerId);
    drag = {id: event.pointerId, line: grip.closest('.cuts-row'), start: event.clientY};
  });
  items.addEventListener('pointermove', event => {
    if (!drag || drag.id !== event.pointerId) return;
    drag.x = event.clientX;
    drag.y = event.clientY;
    if (!drag.active && Math.abs(drag.y - drag.start) > 6) {
      drag.active = true;
      drag.line.classList.add('is-moving');
      markDrop();
    }
  });
  ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(type => {
    items.addEventListener(type, event => {
      if (drag && drag.id === event.pointerId) finishDrag(type === 'pointerup');
    });
  });
  window.addEventListener('blur', () => finishDrag(false));
  window.addEventListener('keydown', event => { if (event.key === 'Escape') finishDrag(false); });

  // Download only after an explicit click. Server errors stay in the editor.
  $('downloadCut').addEventListener('click', async event => {
    const button = event.currentTarget;
    const cut = current;
    if (button.disabled) return;
    downloading = button.disabled = true;
    const old = Array.from(button.childNodes);
    button.textContent = '正在打包…';
    try {
      const response = await fetch('/api/cuts/' + cut.id + '/cbz?revision=' + cut.revision, {cache: 'no-store'});
      if (!response.ok) {
        const result = await response.json().catch(() => null);
        throw new Error(result && result.error || '导出失败，请稍后重试');
      }
      const file = await response.blob();
      const url = URL.createObjectURL(file);
      const link = el('a');
      link.href = url;
      link.download = cut.title.replace(/[\\/:*?"<>|]/g, '_') + '.cbz';
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (error) { showError(error); }
    finally {
      downloading = false;
      button.replaceChildren(...old);
      button.disabled = !current || !current.pages || !!current.missing;
    }
  });
  load();
  loadSources();
})();
