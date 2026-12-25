/* ============================================================
   蓝牙翻页器映射 + Gamepad API 手柄控制（无手柄接入时零轮询）
   ============================================================ */
(function() {
  var STICK_DEADZONE = 0.38;
  var REPEAT_INITIAL_DELAY_MS = 380;
  var REPEAT_INTERVAL_MS = 180;
  var ZOOM_INTERVAL_MS = 140;

  var NEXT_KEYS = {
    PageDown: true,
    ArrowDown: true,
    MediaTrackNext: true,
    Enter: true,
    ' ': true,
    Space: true,
    Spacebar: true
  };
  var PREV_KEYS = {
    PageUp: true,
    ArrowUp: true,
    MediaTrackPrevious: true
  };

  function mapBluetoothKey(key, options) {
    options = options || {};
    if (!options.enabled) return null;
    var step = 0;
    if (NEXT_KEYS[key]) step = 1;
    else if (PREV_KEYS[key]) step = -1;
    else return null;

    if (options.reverse) step = -step;
    return {
      action: options.isPaged ? 'page' : 'scroll',
      step: step
    };
  }

  function buttonPressed(pad, index, analogThreshold) {
    if (!pad || !pad.buttons || !pad.buttons[index]) return false;
    var btn = pad.buttons[index];
    if (typeof analogThreshold === 'number' && typeof btn.value === 'number') {
      return btn.pressed || btn.value >= analogThreshold;
    }
    return !!btn.pressed;
  }

  function createGamepadTracker() {
    return {
      pressed: {},
      repeatAt: {}
    };
  }

  function shouldFireRepeatable(tracker, id, isDown, now, initialDelay, interval) {
    var wasDown = !!tracker.pressed[id];
    tracker.pressed[id] = isDown;
    if (!isDown) {
      delete tracker.repeatAt[id];
      return false;
    }
    if (!wasDown) {
      tracker.repeatAt[id] = now + initialDelay;
      return true;
    }
    if (now >= (tracker.repeatAt[id] || 0)) {
      tracker.repeatAt[id] = now + interval;
      return true;
    }
    return false;
  }

  function shouldFireOnce(tracker, id, isDown) {
    var wasDown = !!tracker.pressed[id];
    tracker.pressed[id] = isDown;
    return isDown && !wasDown;
  }

  function evaluateGamepadState(pad, tracker, now, options) {
    var actions = [];
    if (!pad || !tracker) return actions;
    options = options || {};
    var isPaged = !!options.isPaged;
    var isDouble = !!options.isDouble;
    var isRtl = options.readingDirection === 'rtl';
    var deadzone = typeof options.deadzone === 'number' ? options.deadzone : STICK_DEADZONE;

    var axes = pad.axes || [];
    var axisX = typeof axes[0] === 'number' ? axes[0] : 0;
    var axisY = typeof axes[1] === 'number' ? axes[1] : 0;
    var absX = Math.abs(axisX);
    var absY = Math.abs(axisY);

    // Y（按钮 3）：切换阅读模式；Start（按钮 9）：呼出/收起工具栏
    if (shouldFireOnce(tracker, 'btnY', buttonPressed(pad, 3))) {
      actions.push({ action: 'cycle_mode' });
    }
    if (shouldFireOnce(tracker, 'btnStart', buttonPressed(pad, 9))) {
      actions.push({ action: 'toggle_toolbar' });
    }

    // LT / RT（按钮 6 / 7）：缩放画面
    if (shouldFireRepeatable(tracker, 'btnLT', buttonPressed(pad, 6, 0.35), now, REPEAT_INITIAL_DELAY_MS, ZOOM_INTERVAL_MS)) {
      actions.push({ action: 'zoom', step: -1 });
    }
    if (shouldFireRepeatable(tracker, 'btnRT', buttonPressed(pad, 7, 0.35), now, REPEAT_INITIAL_DELAY_MS, ZOOM_INTERVAL_MS)) {
      actions.push({ action: 'zoom', step: 1 });
    }

    // LB / RB（按钮 4 / 5）：上一页/下一页（下拉模式下整屏滚动）
    if (shouldFireRepeatable(tracker, 'btnLB', buttonPressed(pad, 4), now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
      actions.push({ action: isPaged ? 'page' : 'scroll', step: -1 });
    }
    if (shouldFireRepeatable(tracker, 'btnRB', buttonPressed(pad, 5), now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
      actions.push({ action: isPaged ? 'page' : 'scroll', step: 1 });
    }

    // 十字键：上下（12/13）、左右（14/15）
    if (shouldFireRepeatable(tracker, 'dpadUp', buttonPressed(pad, 12), now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
      actions.push({ action: isPaged ? 'page' : 'scroll', step: -1 });
    }
    if (shouldFireRepeatable(tracker, 'dpadDown', buttonPressed(pad, 13), now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
      actions.push({ action: isPaged ? 'page' : 'scroll', step: 1 });
    }

    var leftStep = (isDouble && isRtl) ? 1 : -1;
    var rightStep = (isDouble && isRtl) ? -1 : 1;
    var horizontalAction = (isPaged || isDouble) ? 'page' : 'scroll';

    if (shouldFireRepeatable(tracker, 'dpadLeft', buttonPressed(pad, 14), now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
      actions.push({ action: horizontalAction, step: leftStep });
    }
    if (shouldFireRepeatable(tracker, 'dpadRight', buttonPressed(pad, 15), now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
      actions.push({ action: horizontalAction, step: rightStep });
    }

    // 左摇杆：带死区且斜推仅取主轴，避免同时触发水平与垂直两次翻页
    var horizontalDominant = absX >= absY;
    var stickLeft = horizontalDominant && axisX < -deadzone;
    var stickRight = horizontalDominant && axisX > deadzone;
    var stickUp = !horizontalDominant && axisY < -deadzone;
    var stickDown = !horizontalDominant && axisY > deadzone;

    if (shouldFireRepeatable(tracker, 'stickLeft', stickLeft, now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
      actions.push({ action: horizontalAction, step: leftStep });
    }
    if (shouldFireRepeatable(tracker, 'stickRight', stickRight, now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
      actions.push({ action: horizontalAction, step: rightStep });
    }

    if (isPaged) {
      if (shouldFireRepeatable(tracker, 'stickUp', stickUp, now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
        actions.push({ action: 'page', step: -1 });
      }
      if (shouldFireRepeatable(tracker, 'stickDown', stickDown, now, REPEAT_INITIAL_DELAY_MS, REPEAT_INTERVAL_MS)) {
        actions.push({ action: 'page', step: 1 });
      }
    } else if (!horizontalDominant && absY > deadzone) {
      var norm = (absY - deadzone) / (1 - deadzone);
      var speed = Math.round(Math.sign(axisY) * norm * norm * 22);
      if (speed !== 0) {
        actions.push({ action: 'smooth_scroll', deltaY: speed });
      }
    }

    return actions;
  }

  // ---------- 浏览器运行期接入 ----------
  var btPagerEnabled = false;
  var btPagerReverse = false;
  var connectedPads = new Map();
  var trackers = new Map();
  var rafId = null;

  function isOverlayBlocking() {
    if (typeof document === 'undefined') return true;
    if (typeof readerConfig !== 'undefined' && readerConfig && readerConfig.archiveLocked) return true;
    if (document.querySelector('dialog[open]')) return true;
    var modePop = document.getElementById('readerModePop');
    if (modePop && !modePop.hidden) return true;
    var ids = ['imageActions', 'readerGridOverlay', 'readerMetaOverlay', 'readerHelp', 'jumpPop', 'morePop'];
    for (var i = 0; i < ids.length; i++) {
      var el = document.getElementById(ids[i]);
      if (el && el.classList.contains('show')) return true;
    }
    return false;
  }

  function isEditableElement(target) {
    if (!target) return false;
    var tag = target.tagName;
    return tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || target.isContentEditable;
  }

  function currentReaderOptions() {
    var mode = typeof readerMode !== 'undefined' ? readerMode : 'scroll';
    var dir = typeof readingDirection !== 'undefined' ? readingDirection : 'ltr';
    return {
      isPaged: typeof isPagedMode === 'function' ? isPagedMode() : (mode === 'single' || mode === 'double_paged'),
      isDouble: typeof isDoubleMode === 'function' ? isDoubleMode(mode) : (mode === 'double' || mode === 'double_paged'),
      readingDirection: dir
    };
  }

  function executeReaderAction(act) {
    if (!act) return;
    var mode = typeof readerMode !== 'undefined' ? readerMode : 'scroll';
    var reduced = window.jmvPrefersReducedMotion && window.jmvPrefersReducedMotion();
    if (act.action === 'page') {
      if (mode === 'double' || mode === 'double_paged') {
        if (typeof stepDoubleGroup === 'function') stepDoubleGroup(act.step);
      } else if (typeof gotoPage === 'function' && typeof adjacentPage === 'function' && typeof currentPageIdx === 'function') {
        gotoPage(adjacentPage(currentPageIdx(), act.step));
      }
    } else if (act.action === 'scroll') {
      var distance = Math.max(200, Math.round((window.innerHeight || 720) * 0.85));
      window.scrollBy({ top: act.step * distance, behavior: reduced ? 'auto' : 'smooth' });
    } else if (act.action === 'smooth_scroll') {
      window.scrollBy(0, act.deltaY);
    } else if (act.action === 'zoom') {
      if (mode === 'double' && typeof applyDoubleWidthScale === 'function' && typeof doubleWidthScale !== 'undefined') {
        applyDoubleWidthScale(doubleWidthScale + act.step * 4, true);
      } else if (mode === 'double_paged' && typeof applyDoublePagedScale === 'function' && typeof doublePagedScale !== 'undefined') {
        applyDoublePagedScale(doublePagedScale + act.step * 4, true);
      } else if (typeof applyImageSize === 'function') {
        var range = document.getElementById('tSizeRange');
        var cur = range ? parseInt(range.value, 10) || 800 : 800;
        applyImageSize(cur + act.step * 50, false);
      }
    } else if (act.action === 'cycle_mode') {
      if (typeof cycleReaderMode === 'function') cycleReaderMode();
    } else if (act.action === 'toggle_toolbar') {
      if (typeof activateToolbarHandle === 'function') activateToolbarHandle();
    }
  }

  function shortGamepadName(id) {
    if (!id) return '游戏手柄';
    return String(id).replace(/\s*\([^)]*Vendor[^)]*\)/gi, '').trim().slice(0, 28) || '游戏手柄';
  }

  function updateGamepadChip() {
    // 零常驻卡片：手柄即插即用，仅在 gamepadconnected 时弹出一次性轻量 Toast
  }

  function stopPolling() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  function pollFrame() {
    rafId = null;
    if (!connectedPads.size || document.visibilityState === 'hidden') return;
    var pads = (navigator.getGamepads && navigator.getGamepads()) || [];
    var now = Date.now();
    var opts = currentReaderOptions();
    var anyActive = false;

    for (var i = 0; i < pads.length; i++) {
      var pad = pads[i];
      if (!pad || !pad.connected) continue;
      anyActive = true;
      if (!trackers.has(pad.index)) trackers.set(pad.index, createGamepadTracker());
      if (isOverlayBlocking()) continue;
      var actions = evaluateGamepadState(pad, trackers.get(pad.index), now, opts);
      for (var k = 0; k < actions.length; k++) {
        if (typeof readerHasInteracted !== 'undefined') readerHasInteracted = true;
        if (typeof cancelReaderPageNavigation === 'function') cancelReaderPageNavigation();
        executeReaderAction(actions[k]);
      }
    }

    if (anyActive && connectedPads.size && document.visibilityState !== 'hidden') {
      rafId = requestAnimationFrame(pollFrame);
    }
  }

  function startPolling() {
    if (rafId !== null || !connectedPads.size) return;
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
    rafId = requestAnimationFrame(pollFrame);
  }

  function syncConnectedPads() {
    if (typeof navigator === 'undefined' || !navigator.getGamepads) return;
    var pads = navigator.getGamepads() || [];
    connectedPads.clear();
    for (var i = 0; i < pads.length; i++) {
      var pad = pads[i];
      if (pad && pad.connected) {
        connectedPads.set(pad.index, shortGamepadName(pad.id));
      }
    }
    updateGamepadChip();
    if (connectedPads.size) startPolling();
    else stopPolling();
  }

  if (typeof document !== 'undefined' && document.addEventListener) {
    document.addEventListener('keydown', function(e) {
      if (!btPagerEnabled) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (isEditableElement(e.target) || isOverlayBlocking()) return;
      // 如果当前焦点在按钮上且按下 Enter/Space，不劫持原生按钮触发
      if ((e.key === 'Enter' || e.key === ' ') && e.target && (e.target.tagName === 'BUTTON' || e.target.tagName === 'A')) return;
      var opts = currentReaderOptions();
      var mapped = mapBluetoothKey(e.key, {
        enabled: btPagerEnabled,
        reverse: btPagerReverse,
        isPaged: opts.isPaged,
        readingDirection: opts.readingDirection
      });
      if (!mapped) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (typeof readerHasInteracted !== 'undefined') readerHasInteracted = true;
      if (typeof cancelReaderPageNavigation === 'function') cancelReaderPageNavigation();
      executeReaderAction(mapped);
    }, true);

    document.addEventListener('visibilitychange', function() {
      if (document.visibilityState === 'hidden') stopPolling();
      else if (connectedPads.size) startPolling();
    });
  }

  if (typeof window !== 'undefined' && window.addEventListener) {
    window.addEventListener('gamepadconnected', function(e) {
      var pad = e && e.gamepad;
      if (pad) {
        connectedPads.set(pad.index, shortGamepadName(pad.id));
        trackers.set(pad.index, createGamepadTracker());
      } else {
        syncConnectedPads();
      }
      updateGamepadChip();
      startPolling();
      if (window.toast && pad) toast('已连接手柄：' + shortGamepadName(pad.id), 'success');
    });

    window.addEventListener('gamepaddisconnected', function(e) {
      var pad = e && e.gamepad;
      if (pad) {
        connectedPads.delete(pad.index);
        trackers.delete(pad.index);
      } else {
        syncConnectedPads();
      }
      updateGamepadChip();
      if (!connectedPads.size) stopPolling();
    });

    // 仅在加载后探测一次是否已有先前连接的手柄（无手柄时不启动任何 rAF 轮询）
    if (typeof navigator !== 'undefined' && navigator.getGamepads) {
      syncConnectedPads();
    }
  }

  var api = {
    mapBluetoothKey: mapBluetoothKey,
    evaluateGamepadState: evaluateGamepadState,
    createGamepadTracker: createGamepadTracker,
    isOverlayBlocking: isOverlayBlocking,
    setBtPagerMode: function(on) { btPagerEnabled = !!on; return btPagerEnabled; },
    setBtPagerReverse: function(on) { btPagerReverse = !!on; return btPagerReverse; },
    getState: function() {
      return {
        btPagerEnabled: btPagerEnabled,
        btPagerReverse: btPagerReverse,
        connectedCount: connectedPads.size,
        polling: rafId !== null
      };
    },
    updateGamepadChip: updateGamepadChip
  };

  if (typeof window !== 'undefined') window.JmvReaderInput = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})();
