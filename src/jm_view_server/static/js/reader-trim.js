/* ============================================================
   非破坏性自动切白边 / 黑边引擎（纯前端离屏采样 + 可逆容器裁剪）
   绝不修改原图文件、data-original、收藏、导演剪辑版、缩略图或智能校对。
   ============================================================ */
(function() {
  var MAX_SAMPLE_SIDE = 480;
  var MAX_CACHE_SIZE = 600;
  var DEFAULT_OPTIONS = {
    whiteThreshold: 240,
    blackThreshold: 16,
    maxVariance: 28,
    maxUniformMismatchRatio: 0.02,
    maxEdgeRatio: 0.22,
    minRemainingRatio: 0.55,
    minEffectiveTrim: 0.004,
    blankPageRatio: 0.90
  };
  var ZERO_TRIM = Object.freeze({ top: 0, right: 0, bottom: 0, left: 0, trimmed: false, reason: 'none' });

  var enabled = false;
  var cache = new Map();
  var sharedCanvas = null;
  var sharedCtx = null;

  function mergeOptions(opts) {
    if (!opts) return DEFAULT_OPTIONS;
    return {
      whiteThreshold: typeof opts.whiteThreshold === 'number' ? opts.whiteThreshold : DEFAULT_OPTIONS.whiteThreshold,
      blackThreshold: typeof opts.blackThreshold === 'number' ? opts.blackThreshold : DEFAULT_OPTIONS.blackThreshold,
      maxVariance: typeof opts.maxVariance === 'number' ? opts.maxVariance : DEFAULT_OPTIONS.maxVariance,
      maxUniformMismatchRatio: typeof opts.maxUniformMismatchRatio === 'number' ? opts.maxUniformMismatchRatio : DEFAULT_OPTIONS.maxUniformMismatchRatio,
      maxEdgeRatio: typeof opts.maxEdgeRatio === 'number' ? opts.maxEdgeRatio : DEFAULT_OPTIONS.maxEdgeRatio,
      minRemainingRatio: typeof opts.minRemainingRatio === 'number' ? opts.minRemainingRatio : DEFAULT_OPTIONS.minRemainingRatio,
      minEffectiveTrim: typeof opts.minEffectiveTrim === 'number' ? opts.minEffectiveTrim : DEFAULT_OPTIONS.minEffectiveTrim,
      blankPageRatio: typeof opts.blankPageRatio === 'number' ? opts.blankPageRatio : DEFAULT_OPTIONS.blankPageRatio
    };
  }

  function classifyLine(data, width, height, horizontal, index, cfg) {
    var len = horizontal ? width : height;
    if (len <= 0) return null;
    var sum = 0;
    var sumSq = 0;
    var whiteCount = 0;
    var blackCount = 0;
    var counted = 0;
    for (var i = 0; i < len; i++) {
      var x = horizontal ? i : index;
      var y = horizontal ? index : i;
      var offset = (y * width + x) * 4;
      var a = data[offset + 3];
      if (a < 16) continue;
      var lum = 0.299 * data[offset] + 0.587 * data[offset + 1] + 0.114 * data[offset + 2];
      sum += lum;
      sumSq += lum * lum;
      if (lum > cfg.whiteThreshold) whiteCount++;
      if (lum < cfg.blackThreshold) blackCount++;
      counted++;
    }
    if (counted === 0) return null;
    var mean = sum / counted;
    var variance = Math.max(0, sumSq / counted - mean * mean);
    if (variance > cfg.maxVariance) return null;
    var minMatch = 1 - cfg.maxUniformMismatchRatio;
    if (mean > cfg.whiteThreshold && whiteCount / counted >= minMatch) return 'white';
    if (mean < cfg.blackThreshold && blackCount / counted >= minMatch) return 'black';
    return null;
  }

  function scanEdge(data, width, height, horizontal, start, step, limit, cfg) {
    var polarity = classifyLine(data, width, height, horizontal, start, cfg);
    if (!polarity) return { count: 0, polarity: null };
    var count = 1;
    while (count < limit) {
      var idx = start + step * count;
      if (classifyLine(data, width, height, horizontal, idx, cfg) !== polarity) break;
      count++;
    }
    return { count: count, polarity: polarity };
  }

  function analyzeImageData(imageData, options) {
    if (!imageData || !imageData.data || imageData.width < 16 || imageData.height < 16) {
      return ZERO_TRIM;
    }
    var cfg = mergeOptions(options);
    var w = imageData.width;
    var h = imageData.height;
    var data = imageData.data;

    // 先做无上限探测（提前终止于全图范围），用于拦截纯白天空页 / 整页留白 / 全黑过场页
    var fullTop = scanEdge(data, w, h, true, 0, 1, h, cfg);
    if (fullTop.count / h >= cfg.blankPageRatio) {
      return { top: 0, right: 0, bottom: 0, left: 0, trimmed: false, reason: 'blank' };
    }
    var fullBottom = scanEdge(data, w, h, true, h - 1, -1, h - fullTop.count, cfg);
    if ((fullTop.count + fullBottom.count) / h >= cfg.blankPageRatio) {
      return { top: 0, right: 0, bottom: 0, left: 0, trimmed: false, reason: 'blank' };
    }
    var fullLeft = scanEdge(data, w, h, false, 0, 1, w, cfg);
    if (fullLeft.count / w >= cfg.blankPageRatio) {
      return { top: 0, right: 0, bottom: 0, left: 0, trimmed: false, reason: 'blank' };
    }
    var fullRight = scanEdge(data, w, h, false, w - 1, -1, w - fullLeft.count, cfg);
    if ((fullLeft.count + fullRight.count) / w >= cfg.blankPageRatio) {
      return { top: 0, right: 0, bottom: 0, left: 0, trimmed: false, reason: 'blank' };
    }

    // 留出 1px 采样保护边，避免切掉纤细的漫画分镜黑线
    var padTop = fullTop.count > 1 ? fullTop.count - 1 : 0;
    var padBottom = fullBottom.count > 1 ? fullBottom.count - 1 : 0;
    var padLeft = fullLeft.count > 1 ? fullLeft.count - 1 : 0;
    var padRight = fullRight.count > 1 ? fullRight.count - 1 : 0;

    var top = Math.min(cfg.maxEdgeRatio, padTop / h);
    var bottom = Math.min(cfg.maxEdgeRatio, padBottom / h);
    var left = Math.min(cfg.maxEdgeRatio, padLeft / w);
    var right = Math.min(cfg.maxEdgeRatio, padRight / w);

    // 强制保障主体宽高占比 >= minRemainingRatio（默认 55%）
    var maxAxisTotal = Math.max(0, 1 - cfg.minRemainingRatio);
    if (top + bottom > maxAxisTotal && (top + bottom) > 0) {
      var scaleV = maxAxisTotal / (top + bottom);
      top *= scaleV;
      bottom *= scaleV;
    }
    if (left + right > maxAxisTotal && (left + right) > 0) {
      var scaleH = maxAxisTotal / (left + right);
      left *= scaleH;
      right *= scaleH;
    }

    if (top < cfg.minEffectiveTrim) top = 0;
    if (bottom < cfg.minEffectiveTrim) bottom = 0;
    if (left < cfg.minEffectiveTrim) left = 0;
    if (right < cfg.minEffectiveTrim) right = 0;

    if (!top && !bottom && !left && !right) {
      return { top: 0, right: 0, bottom: 0, left: 0, trimmed: false, reason: 'negligible' };
    }

    return {
      top: Number(top.toFixed(4)),
      right: Number(right.toFixed(4)),
      bottom: Number(bottom.toFixed(4)),
      left: Number(left.toFixed(4)),
      trimmed: true,
      polarity: fullTop.polarity || fullBottom.polarity || fullLeft.polarity || fullRight.polarity || 'white'
    };
  }

  function cacheKeyFor(img) {
    if (!img) return '';
    return img.getAttribute('data-original') || img.getAttribute('data-src') || img.currentSrc || img.src || '';
  }

  function setCache(key, value) {
    if (!key) return;
    if (cache.size >= MAX_CACHE_SIZE) {
      var firstKey = cache.keys().next().value;
      if (firstKey !== undefined) cache.delete(firstKey);
    }
    cache.set(key, value);
  }

  function getCanvasContext(w, h) {
    if (!sharedCanvas && typeof document !== 'undefined' && document.createElement) {
      sharedCanvas = document.createElement('canvas');
      sharedCtx = sharedCanvas.getContext('2d', { willReadFrequently: true });
    }
    if (!sharedCanvas || !sharedCtx) return null;
    if (sharedCanvas.width !== w) sharedCanvas.width = w;
    if (sharedCanvas.height !== h) sharedCanvas.height = h;
    return sharedCtx;
  }

  function isAnimatedImage(img) {
    if (!img) return false;
    var candidates = [
      img.getAttribute && img.getAttribute('data-original'),
      img.getAttribute && img.getAttribute('data-src'),
      img.currentSrc,
      img.src
    ];
    for (var i = 0; i < candidates.length; i++) {
      var raw = candidates[i];
      if (!raw) continue;
      if (/^data:image\/gif\b/i.test(raw)) return true;
      var decoded = raw;
      try { decoded = decodeURIComponent(raw); } catch (e) {}
      var pathPart = decoded.split('#')[0];
      if (/\.gif(?:$|[?&#])/i.test(pathPart)) return true;
    }
    return false;
  }

  function detectImageTrim(img, options) {
    if (!img || !img.complete || !img.naturalWidth || !img.naturalHeight) return ZERO_TRIM;
    if (isAnimatedImage(img)) return ZERO_TRIM;
    var currentSrc = img.currentSrc || img.src || '';
    if (currentSrc.indexOf('data:image/') === 0) return ZERO_TRIM;
    if (img.naturalWidth < 16 || img.naturalHeight < 16) return ZERO_TRIM;

    var key = cacheKeyFor(img);
    if (!options && key && cache.has(key)) {
      return cache.get(key);
    }

    var maxDim = Math.max(img.naturalWidth, img.naturalHeight);
    var scale = maxDim > MAX_SAMPLE_SIDE ? (MAX_SAMPLE_SIDE / maxDim) : 1;
    var w = Math.max(16, Math.round(img.naturalWidth * scale));
    var h = Math.max(16, Math.round(img.naturalHeight * scale));
    var ctx = getCanvasContext(w, h);
    if (!ctx) return ZERO_TRIM;

    var result = ZERO_TRIM;
    try {
      ctx.clearRect(0, 0, w, h);
      ctx.drawImage(img, 0, 0, w, h);
      var imageData = ctx.getImageData(0, 0, w, h);
      result = analyzeImageData(imageData, options);
    } catch (e) {
      // 跨域污染或其他解码边界，静默降级为不裁剪，绝不报错
      result = ZERO_TRIM;
    }

    if (!options && key) setCache(key, result);
    return result;
  }

  function unwrapImage(img) {
    if (!img) return;
    var parent = img.parentNode;
    img.classList.remove('jmv-trimmed-img');
    img.style.removeProperty('--jmv-trim-scale-x');
    img.style.removeProperty('--jmv-trim-scale-y');
    img.style.removeProperty('--jmv-trim-offset-x');
    img.style.removeProperty('--jmv-trim-offset-y');
    delete img.dataset.jmvTrimmed;
    if (parent && parent.classList && parent.classList.contains('jmv-trim-frame')) {
      var grandParent = parent.parentNode;
      if (grandParent) {
        grandParent.insertBefore(img, parent);
        grandParent.removeChild(parent);
      }
    }
  }

  function applyTrimToImage(img) {
    if (!img || !img.isConnected) return;
    if (!enabled) {
      unwrapImage(img);
      return;
    }
    // 已旋转的图片不套裁剪框，避免旋转缩放与溢出裁切冲突
    if (Number(img.dataset.rotate)) {
      unwrapImage(img);
      return;
    }
    var trim = detectImageTrim(img);
    if (!trim || !trim.trimmed) {
      unwrapImage(img);
      return;
    }
    var remW = Math.max(0.55, 1 - trim.left - trim.right);
    var remH = Math.max(0.55, 1 - trim.top - trim.bottom);
    var croppedW = img.naturalWidth * remW;
    var croppedH = img.naturalHeight * remH;
    if (!(croppedW > 0 && croppedH > 0)) {
      unwrapImage(img);
      return;
    }
    var ratio = croppedW / croppedH;

    var frame = img.parentNode;
    if (!frame || !frame.classList || !frame.classList.contains('jmv-trim-frame')) {
      frame = document.createElement('div');
      frame.className = 'jmv-trim-frame';
      var host = img.parentNode;
      if (!host) return;
      host.insertBefore(frame, img);
      frame.appendChild(img);
    }

    frame.style.setProperty('--jmv-trim-ratio', String(Number(ratio.toFixed(5))));
    img.style.setProperty('--jmv-trim-scale-x', (100 / remW).toFixed(4) + '%');
    img.style.setProperty('--jmv-trim-scale-y', (100 / remH).toFixed(4) + '%');
    img.style.setProperty('--jmv-trim-offset-x', (-trim.left / remW * 100).toFixed(4) + '%');
    img.style.setProperty('--jmv-trim-offset-y', (-trim.top / remH * 100).toFixed(4) + '%');
    img.classList.add('jmv-trimmed-img');
    img.dataset.jmvTrimmed = '1';
  }

  function refreshAll(root) {
    var scope = root || (typeof document !== 'undefined' ? document.getElementById('stream') || document : null);
    if (!scope || !scope.querySelectorAll) return;
    scope.querySelectorAll('.page-img').forEach(function(img) {
      if (enabled) applyTrimToImage(img);
      else unwrapImage(img);
    });
  }

  function setEnabled(on) {
    var next = !!on;
    if (enabled === next) {
      if (enabled) refreshAll();
      return enabled;
    }
    enabled = next;
    if (typeof document !== 'undefined' && document.body) {
      document.body.classList.toggle('reader-auto-trim', enabled);
    }
    refreshAll();
    return enabled;
  }

  function isEnabled() {
    return enabled;
  }

  function clearCache() {
    cache.clear();
  }

  if (typeof window !== 'undefined' && window.addEventListener) {
    window.addEventListener('jmv:reader-image-replaced', function(e) {
      if (!e || !e.detail) return;
      if (e.detail.previous) unwrapImage(e.detail.previous);
      if (e.detail.image) unwrapImage(e.detail.image);
    });
  }

  var api = {
    analyzeImageData: analyzeImageData,
    isAnimatedImage: isAnimatedImage,
    detectImageTrim: detectImageTrim,
    applyTrimToImage: applyTrimToImage,
    unwrapImage: unwrapImage,
    refreshImage: applyTrimToImage,
    refreshAll: refreshAll,
    setEnabled: setEnabled,
    isEnabled: isEnabled,
    clearCache: clearCache
  };

  if (typeof window !== 'undefined') window.JmvAutoTrim = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})();
