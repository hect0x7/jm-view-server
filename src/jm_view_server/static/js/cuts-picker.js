/* Range selection for a favorite or an existing clip in the edition editor. */
(function () {
  'use strict';
  const mark = icon('clapper');

  async function request(url, method, data, signal) {
    const options = {method: method || 'GET', cache: 'no-store', signal};
    if (data) {
      options.headers = {'Content-Type': 'application/json'};
      options.body = JSON.stringify(data);
    }
    let response;
    try {
      response = await fetch(url, options);
    } catch (error) {
      if (error.name === 'AbortError') throw error;
      throw new Error('连接中断，请检查服务器后重试');
    }
    const result = await response.json().catch(() => null);
    if (!response.ok || !result) {
      const error = new Error(result && result.error || '无法读取选集，请刷新后重试');
      error.status = response.status;
      throw error;
    }
    return result;
  }

  function thumbnail(path) {
    return '/api/thumb?strict=1&path=' + encodeURIComponent(path);
  }

  function open(source, edit, preferredId) {
    if (document.getElementById('cutPicker')) return;
    const dialog = document.createElement('dialog');
    dialog.id = 'cutPicker';
    dialog.className = 'cut-picker';
    dialog.setAttribute('aria-labelledby', 'cutPickerTitle');
    dialog.innerHTML = `
      <form>
        <header>
          <span class="cut-picker-symbol">${mark}</span>
          <h2 id="cutPickerTitle">${edit ? '修改片段页码' : '选择要加入的页'}</h2>
          <button class="btn btn-ghost btn-icon" type="button" data-dismiss aria-label="关闭">${icon('x')}</button>
        </header>
        <fieldset hidden>
          <div>
            <div class="cut-picker-source"><b></b><span></span></div>
            <div class="cut-picker-strip">
              <button type="button" data-scroll="-1" aria-label="查看前面的页">${icon('chevronRight')}</button>
              <div class="cut-picker-frames"></div>
              <button type="button" data-scroll="1" aria-label="查看后面的页">${icon('chevronRight')}</button>
            </div>
            <p class="cut-picker-hint" id="cutRangeHint"></p>
            <div class="cut-picker-presets">
              <button type="button" data-range="single">仅此页</button>
              <button type="button" data-range="nearby">前后各 2 页</button>
              <button type="button" data-range="all">整本</button>
            </div>
          </div>
          <div>
            <div class="cut-picker-range">
              <label>起始页<input class="input" id="cutStart" required type="number" min="1" inputmode="numeric"></label>
              <span aria-hidden="true">—</span>
              <label>结束页<input class="input" id="cutEnd" required type="number" min="1" inputmode="numeric"></label>
              <output aria-live="polite"></output>
            </div>
            <div class="cut-picker-destination" ${edit ? 'hidden' : ''}>
              <div class="cut-picker-field" id="cutDestinationField" hidden>
                <span class="cut-picker-field-label" id="cutDestinationLabel">保存到</span>
                <div class="cut-picker-menu-anchor">
                  <button type="button" class="input cut-picker-menu-trigger" id="cutDestination" aria-haspopup="menu" aria-expanded="false" aria-controls="cutDestinationPanel" aria-labelledby="cutDestinationLabel cutDestinationText">
                    <span class="cut-picker-menu-text" id="cutDestinationText"></span>
                    <span class="cut-picker-menu-caret" aria-hidden="true">▾</span>
                  </button>
                  <div class="jmv-popover cut-picker-menu-panel" id="cutDestinationPanel" role="menu" aria-labelledby="cutDestinationLabel" hidden></div>
                </div>
              </div>
              <label hidden>选集名称<input class="input" id="cutNewTitle" placeholder="给这本选集起个名字" maxlength="64" autocomplete="off"></label>
            </div>
          </div>
        </fieldset>
        <p class="cut-picker-status" role="status">正在读取原书…</p>
        <footer>
          <button type="button" class="btn btn-outline" data-dismiss>取消</button>
          <button type="button" class="btn btn-outline" id="cutReload" hidden>重新读取</button>
          <button type="submit" class="btn btn-primary" id="cutSubmit" disabled>保存片段</button>
        </footer>
      </form>`;
    document.body.appendChild(dialog);
    const $ = selector => dialog.querySelector(selector);
    const fields = $('fieldset');
    const first = $('#cutStart');
    const last = $('#cutEnd');
    const destination = $('#cutDestination');
    const destinationField = $('#cutDestinationField');
    const destinationText = $('#cutDestinationText');
    const destinationPanel = $('#cutDestinationPanel');
    const name = $('#cutNewTitle');
    const status = $('.cut-picker-status');
    const submit = $('#cutSubmit');
    const reload = $('#cutReload');
    const frames = $('.cut-picker-frames');
    const controller = new AbortController();
    const small = window.matchMedia('(max-width: 460px), (min-width: 540px) and (max-width: 760px) and (max-height: 660px)');
    let album, cuts, startFrame, saving = false, rangeIssue = '';
    let destinationValue = '', destinationOptions = [];

    function syncDestinationTrigger() {
      const match = destinationOptions.find(opt => opt.value === destinationValue);
      if (destinationValue === 'missing' || !match) {
        destinationText.textContent = '请选择保存位置';
        destination.classList.add('is-placeholder');
      } else {
        destinationText.textContent = match.label;
        destination.classList.remove('is-placeholder');
      }
      destinationPanel.querySelectorAll('[role="menuitemradio"]').forEach(btn => {
        btn.setAttribute('aria-checked', String(btn.dataset.destValue === destinationValue));
      });
    }

    function positionDestinationMenu() {
      if (destinationPanel.hidden) return;
      const rect = destination.getBoundingClientRect();
      const margin = 12;
      const panelWidth = Math.min(Math.max(rect.width, 200), window.innerWidth - margin * 2);
      destinationPanel.style.width = Math.round(panelWidth) + 'px';
      const panelHeight = Math.min(destinationPanel.scrollHeight + 8, Math.min(260, window.innerHeight * 0.44));
      const spaceBelow = window.innerHeight - rect.bottom - margin;
      const spaceAbove = rect.top - margin;
      const openUp = spaceBelow < panelHeight && spaceAbove > spaceBelow;
      const top = openUp
        ? Math.max(margin, rect.top - panelHeight - 6)
        : Math.min(window.innerHeight - panelHeight - margin, rect.bottom + 6);
      const left = Math.max(margin, Math.min(window.innerWidth - panelWidth - margin, rect.left));
      destinationPanel.style.left = Math.round(left) + 'px';
      destinationPanel.style.top = Math.round(top) + 'px';
    }

    function closeDestinationMenu(restoreFocus) {
      if (destinationPanel.hidden) return;
      destinationPanel.hidden = true;
      destination.setAttribute('aria-expanded', 'false');
      if (restoreFocus && !destination.disabled) destination.focus({preventScroll: true});
    }

    function openDestinationMenu(edge) {
      if (destination.disabled || !destinationPanel.children.length) return;
      destinationPanel.hidden = false;
      destination.setAttribute('aria-expanded', 'true');
      positionDestinationMenu();
      const items = Array.from(destinationPanel.querySelectorAll('[role="menuitemradio"]'));
      let target = items.find(btn => btn.getAttribute('aria-checked') === 'true') || items[0];
      if (edge === 'first') target = items[0];
      else if (edge === 'last') target = items[items.length - 1];
      if (target) {
        target.focus({preventScroll: true});
        target.scrollIntoView({block: 'nearest'});
      }
    }

    function renderDestinationOptions(options) {
      destinationOptions = options;
      destinationPanel.replaceChildren();
      options.forEach(opt => {
        const item = document.createElement('button');
        item.type = 'button';
        item.className = 'cut-picker-menu-item';
        item.setAttribute('role', 'menuitemradio');
        item.setAttribute('aria-checked', String(opt.value === destinationValue));
        item.dataset.destValue = opt.value;
        const label = document.createElement('span');
        label.className = 'cut-picker-menu-item-label';
        label.textContent = opt.label;
        const check = document.createElement('span');
        check.className = 'cut-picker-menu-item-check';
        check.setAttribute('aria-hidden', 'true');
        check.textContent = '✓';
        item.append(label, check);
        destinationPanel.appendChild(item);
      });
      syncDestinationTrigger();
    }

    function note(text, error) {
      status.textContent = text;
      status.classList.toggle('is-error', !!error);
    }
    function handleError(error) {
      if (!dialog.open || error.name === 'AbortError') return;
      note(error.message, true);
      if (!album || error.status === 409 || error.status === 404) {
        reload.hidden = false;
        submit.disabled = true;
      }
    }
    function paintFrames(center) {
      const count = small.matches ? 3 : 5;
      startFrame = Math.max(1, Math.min(album.paths.length - count + 1, center - Math.floor(count / 2)));
      frames.replaceChildren();
      for (let page = startFrame; page <= Math.min(album.paths.length, startFrame + count - 1); page++) {
        const button = document.createElement('button');
        button.type = 'button';
        button.dataset.page = String(page);
        const label = rangeLabel(Math.min(page, album.current), Math.max(page, album.current));
        button.title = '选中' + label;
        button.setAttribute('aria-label', button.title);
        const image = new Image();
        image.alt = '';
        image.src = thumbnail(album.paths[page - 1]);
        const number = document.createElement('span');
        number.textContent = page;
        button.append(image, number);
        frames.appendChild(button);
      }
      $('[data-scroll="-1"]').disabled = startFrame === 1;
      $('[data-scroll="1"]').disabled = startFrame + count > album.paths.length;
    }
    function rangeLabel(start, end) {
      return '第 ' + (start === end ? start : start + '–' + end) + ' 页';
    }
    function update() {
      const start = first.valueAsNumber, end = last.valueAsNumber;
      const valid = first.validity.valid && last.validity.valid && start <= end;
      $('output').textContent = valid ? '共 ' + (end - start + 1) + ' 页' : '页码无效';
      submit.disabled = !valid || !reload.hidden || fields.disabled || saving ||
        !!rangeIssue || destinationValue === 'missing';
      submit.textContent = edit ? '保存修改' : !destinationValue ? '创建选集' : '添加片段';
      frames.querySelectorAll('button').forEach(button => {
        const page = Number(button.dataset.page);
        button.setAttribute('aria-pressed', String(valid && page >= start && page <= end));
      });
      dialog.querySelectorAll('[data-range]').forEach(button => {
        const range = preset(button.dataset.range);
        button.setAttribute('aria-pressed', String(!button.hidden && start === range[0] && end === range[1]));
      });
    }
    function preset(kind) {
      if (kind === 'all') return [1, album.paths.length];
      const radius = kind === 'nearby' ? 2 : 0;
      return [Math.max(1, album.current - radius), Math.min(album.paths.length, album.current + radius)];
    }
    function selectionNote() {
      if (!reload.hidden) return;
      const targetIssue = destinationValue === 'missing' ? '原选集已失效，请重新选择保存位置。' : '';
      if (targetIssue || rangeIssue) return note(targetIssue + rangeIssue, true);
      if (!first.validity.valid || !last.validity.valid) {
        return note('请输入 1 到 ' + album.paths.length + ' 之间的页码。', true);
      }
      if (first.valueAsNumber > last.valueAsNumber) return note('结束页不能早于起始页。', true);
      const pages = rangeLabel(first.valueAsNumber, last.valueAsNumber);
      if (edit) return note('保存后，用' + pages + '替换这个片段。');
      const target = cuts.find(cut => cut.id === destinationValue);
      if (target) return note('将' + pages + '加到「' + target.title + '」末尾。');
      note('先加入' + pages + '，之后还可以从其他漫画选页。');
    }
    function restoreRange(paths) {
      // The stored clip is a snapshot. Reusing its old page numbers could silently
      // include newly inserted pages or drop surviving pages after a deletion.
      const wanted = new Set(paths);
      let start = -1, end = -1;
      album.paths.forEach((path, index) => {
        if (!wanted.has(path)) return;
        if (start === -1) start = index;
        end = index;
      });
      first.value = start < 0 ? album.current : start + 1;
      last.value = end < 0 ? album.current : end + 1;
      const intact = start >= 0 && end - start + 1 === paths.length &&
        paths.every((path, index) => path === album.paths[start + index]);
      rangeIssue = intact ? '' : '原图缺失或页序有变，请点选缩略图或重新设置范围。';
    }
    function confirmRange() {
      rangeIssue = '';
      selectionNote();
      update();
    }
    function select(start, end) {
      first.value = start;
      last.value = end;
      confirmRange();
    }
    function onResize() {
      if (!album) return;
      paintFrames(album.current);
      update();
    }
    function chooseTarget() {
      const isNew = !edit && !destinationValue;
      name.parentElement.hidden = !isNew;
      name.required = isNew;
      selectionNote();
      update();
    }
    async function load() {
      closeDestinationMenu(false);
      reload.hidden = true;
      submit.disabled = fields.disabled = true;
      note('正在读取原书…');
      try {
        const data = await request('/api/cuts?source=' + encodeURIComponent(source), 'GET', null, controller.signal);
        if (!dialog.open) return;
        // The editor owns the target. Never silently redirect a clip to another edition.
        const previous = album ? destinationValue : preferredId || '';
        const firstLoad = !album;
        const previousPages = album && album.version !== data.album.version
          ? album.paths.slice(first.valueAsNumber - 1, last.valueAsNumber) : null;
        if (!album) first.value = last.value = data.album.current;
        album = data.album;
        cuts = data.cuts;
        if (edit) restoreRange(edit.item.paths);
        else if (previousPages) restoreRange(previousPages);
        const missingTarget = previous && !cuts.some(cut => cut.id === previous);
        const options = cuts.map(cut => ({value: cut.id, label: cut.title + ' · ' + cut.pages + ' 页'}));
        options.push({value: '', label: '＋ 新建选集'});
        destinationField.hidden = !missingTarget;
        destinationValue = missingTarget ? 'missing' : previous;
        renderDestinationOptions(options);
        if (firstLoad && !edit) {
          const titles = new Set(cuts.map(cut => cut.title));
          name.value = '我的选集';
          for (let n = 2; titles.has(name.value); n++) name.value = '我的选集 ' + n;
        }
        $('.cut-picker-source b').textContent = album.title;
        $('.cut-picker-source span').textContent = (edit ? '原书' : '收藏在') + '第 ' + album.current + ' / ' + album.paths.length + ' 页';
        $('#cutRangeHint').hidden = album.paths.length === 1;
        $('#cutRangeHint').textContent = '点缩略图，选中从第 ' + album.current + ' 页到该页的整段。';
        $('[data-range="single"]').textContent = '仅第 ' + album.current + ' 页';
        first.max = last.max = album.paths.length;
        fields.hidden = fields.disabled = false;
        const nearby = preset('nearby');
        $('[data-range="nearby"]').hidden = nearby[0] === 1 && nearby[1] === album.paths.length;
        $('[data-range="all"]').hidden = album.paths.length === 1;
        paintFrames(album.current);
        chooseTarget();
      } catch (error) {
        handleError(error);
        reload.hidden = false;
      }
    }
    $('form').addEventListener('submit', async event => {
      event.preventDefault();
      if (saving || submit.disabled || !album) return;
      const clip = {source, start: first.valueAsNumber, end: last.valueAsNumber, version: album.version};
      const target = edit ? edit.cut : cuts.find(cut => cut.id === destinationValue);
      if (!target && !name.value.trim()) {
        note('请填写选集名称', true);
        name.focus();
        return;
      }
      const data = target ? {revision: target.revision, action: edit ? 'replace' : 'append', clip}
                          : {title: name.value.trim(), clip};
      if (edit) data.item = edit.item.id;
      saving = true;
      closeDestinationMenu(false);
      fields.disabled = submit.disabled = true;
      dialog.querySelectorAll('[data-dismiss]').forEach(button => { button.disabled = true; });
      note('正在保存…');
      try {
        const result = await request('/api/cuts' + (target ? '/' + target.id : ''), target ? 'PUT' : 'POST', data);
        dialog.close();
        window.dispatchEvent(new CustomEvent('jmv:cut-saved', {detail: result.cut}));
        toast(edit ? '片段已更新' : '已加入「' + result.cut.title + '」', 'success');
      } catch (error) {
        saving = false;
        fields.disabled = submit.disabled = false;
        dialog.querySelectorAll('[data-dismiss]').forEach(button => { button.disabled = false; });
        handleError(error);
      }
    });
    [first, last].forEach(input => {
      input.addEventListener('input', () => {
        const page = input.valueAsNumber;
        if (input.validity.valid) {
          if (!frames.querySelector('[data-page="' + page + '"]')) paintFrames(page);
        }
        confirmRange();
      });
    });
    name.addEventListener('focus', () => name.select(), {once: true});
    destination.addEventListener('click', event => {
      event.stopPropagation();
      if (destinationPanel.hidden) openDestinationMenu();
      else closeDestinationMenu(false);
    });
    destination.addEventListener('keydown', event => {
      if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openDestinationMenu();
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        openDestinationMenu('last');
      }
    });
    destinationPanel.addEventListener('click', event => {
      const item = event.target.closest('[role="menuitemradio"]');
      if (!item) return;
      event.stopPropagation();
      destinationValue = item.dataset.destValue;
      syncDestinationTrigger();
      closeDestinationMenu(false);
      chooseTarget();
      if (!destinationValue) name.focus();
      else destination.focus({preventScroll: true});
    });
    destinationPanel.addEventListener('keydown', event => {
      const items = Array.from(destinationPanel.querySelectorAll('[role="menuitemradio"]'));
      if (!items.length) return;
      const idx = items.indexOf(document.activeElement);
      if (event.key === 'Escape' || event.key === 'Esc') {
        event.preventDefault();
        event.stopPropagation();
        closeDestinationMenu(true);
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
        closeDestinationMenu(false);
      }
    });
    const onViewportChange = () => { if (!destinationPanel.hidden) positionDestinationMenu(); };
    window.addEventListener('resize', onViewportChange);
    dialog.addEventListener('scroll', onViewportChange, {passive: true});
    reload.addEventListener('click', () => {
      if (edit) location.reload();
      else load();
    });
    dialog.addEventListener('click', event => {
      if (saving) return;
      if (!destinationPanel.hidden && !destinationPanel.contains(event.target) && !destination.contains(event.target)) {
        closeDestinationMenu(false);
      }
      if (event.target === dialog || event.target.closest('[data-dismiss]')) return dialog.close();
      if (destination.contains(event.target) || destinationPanel.contains(event.target)) return;
      const button = event.target.closest('button');
      if (!button || !album) return;
      const {page, range, scroll} = button.dataset;
      if (page) select(Math.min(+page, album.current), Math.max(+page, album.current));
      if (range) { paintFrames(album.current); select(...preset(range)); }
      if (scroll) {
        const count = frames.childElementCount;
        paintFrames(startFrame + Math.floor(count / 2) + count * Number(scroll));
        update();
      }
    });
    dialog.addEventListener('cancel', event => {
      if (!destinationPanel.hidden) {
        event.preventDefault();
        closeDestinationMenu(true);
        return;
      }
      if (saving) event.preventDefault();
    });
    dialog.addEventListener('close', () => {
      controller.abort();
      window.removeEventListener('resize', onViewportChange);
      small.removeEventListener('change', onResize);
      dialog.remove();
    });
    small.addEventListener('change', onResize);
    dialog.showModal();
    load();
  }

  window.JmvCuts = {open, request, thumbnail};
})();
