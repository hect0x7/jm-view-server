/* 双页校对的纯计算部分。输入是等高取样的像素，浏览器只需要保存相邻两页的边缘。 */
const ReaderProof = (() => {
  'use strict';
  const minimumScore = .72;

  function edge({ data, width, height }, x, step) {
    const margin = Math.ceil(height * .06);
    const length = height - margin * 2;
    const colors = new Float32Array(length * 3);
    const light = new Float32Array(length);
    let variation = 0, peaks = 0, white = 0, black = 0, firstPeak = length, lastPeak = 0;
    for (let y = 0; y < length; y++) {
      const pos = 4 * ((y + margin) * width + x);
      // 轻微平滑，容忍切图时丢失一两个像素或缩略图重编码产生的噪点。
      for (let c = 0; c < 3; c++) {
        const i = pos + c;
        colors[y * 3 + c] = (data[i] * 3 + data[i + 4 * step] +
          data[i - 4 * width] + data[i + 4 * width]) / 6;
      }
      const k = y * 3;
      light[y] = (colors[k] + 2 * colors[k + 1] + colors[k + 2]) / 4;
      if (light[y] > 245) white++;
      if (light[y] < 10) black++;
      if (!y) continue;
      const change = Math.abs(light[y] - light[y - 1]);
      variation += change;
      if (change > 12) {
        peaks++;
        firstPeak = Math.min(firstPeak, y);
        lastPeak = y;
      }
    }
    // 纯色、白边、黑边、单一水平分割线即使完全一致也不是拼接证据。
    if (Math.max(white, black) > length * .94 || lastPeak - firstPeak < length * .08) return null;
    return variation >= 180 && peaks >= 4 ? { colors, light } : null;
  }

  function continuity(a, b) {
    if (!a || !b) return 0;
    let best = 0;
    // 允许小幅纵向偏移，同时核对色差、明暗形状和笔画的变化方向。
    for (let offset = -2; offset <= 2; offset++) {
      let sumA = 0, sumB = 0, energy = 0, error = 0, color = 0, gradient = 0, gradientError = 0;
      const n = a.light.length - 6;
      for (let i = 3; i < n + 3; i++) {
        const j = i + offset;
        const x = a.light[i], y = b.light[j];
        sumA += x;
        sumB += y;
        energy += x * x + y * y;
        error += (x - y) ** 2;
        const dx = x - a.light[i - 1], dy = y - b.light[j - 1];
        gradient += Math.abs(dx) + Math.abs(dy);
        gradientError += Math.abs(dx - dy);
        for (let c = 0; c < 3; c++) color += Math.abs(a.colors[i * 3 + c] - b.colors[j * 3 + c]);
      }
      const variance = energy - (sumA ** 2 + sumB ** 2) / n;
      const difference = color / (3 * n);
      if (variance < n * 12 ** 2 || difference > 22 || !gradient) continue;
      const shape = 1 - error / variance;
      const detail = 1 - gradientError / gradient;
      if (shape < .72 || detail < .35) continue;
      best = Math.max(best, .5 * shape + .3 * detail + .2 * (1 - difference / 64));
    }
    return best;
  }

  function sample(pixels, aspect) {
    if (aspect >= 1.2) return null;
    const left = edge(pixels, 0, 1);
    const right = edge(pixels, pixels.width - 1, -1);
    return { left, right, aspect, repeated: continuity(left, right) };
  }

  function score(first, second, direction) {
    if (!first || !second || Math.abs(Math.log(first.aspect / second.aspect)) > .075) return 0;
    const [left, right] = direction === 'rtl' ? [second, first] : [first, second];
    const match = continuity(left.right, right.left);
    // 排版方向反过来也能拼、或同一页的左右边缘也吻合，多半是版框或重复底纹。
    if (match < minimumScore || match <= Math.max(left.repeated, right.repeated) + .05) return 0;
    return match > continuity(right.right, left.left) + .05 ? match : 0;
  }

  // scores[i] 只对应当前顺序下相邻的第 i 和 i+1 项。以正文实际分组为准，
  // 不假定页码奇偶，允许倒序、既有插页、封面留白和横图切断分组。
  function plan(sequence, groups, scores, missing, albums = []) {
    const groupByPage = new Map();
    groups.forEach(group => group.pages.forEach(page => groupByPage.set(page, group)));
    const proposals = [];
    let shift = null, uncertain = false, album;
    sequence.forEach((item, i) => {
      if (item.type !== 'page') return;
      const page = item.pageIndex, current = groupByPage.get(page);
      if (albums[page] !== album) {
        album = albums[page];
        shift = null;
        uncertain = false;
      }
      if (current.kind === 'wide') {
        shift = null;
        uncertain = false;
        return;
      }
      // 缺失页可能是横图。跳过所在区段，宁可放弃尚会影响后续配对的插页。
      if (missing.has(page)) {
        if (shift) proposals.pop();
        shift = null;
        uncertain = true;
      }
      if (uncertain || current.kind === 'cover' || (scores[i] || 0) < minimumScore) return;
      if (scores[i] <= Math.max(scores[i - 1] || 0, scores[i + 1] || 0) + .05) return;
      const next = sequence[i + 1];
      if (!next || next.type !== 'page' || missing.has(next.pageIndex) || albums[next.pageIndex] !== album) return;
      const other = groupByPage.get(next.pageIndex);
      if (other.kind === 'wide') return;
      if (current === other) {
        // 遇到已正确配对的跨页，需在它之前再补一页以保留原有对齐。
        if (shift) shift.before.push(page);
        shift = null;
      } else if (shift) {
        // 一次插页能修复这一整段，不能为每幅跨页重复插入。
        shift.pairs++;
      } else {
        shift = { first: page, second: next.pageIndex, before: [page], pairs: 1 };
        proposals.push(shift);
      }
    });
    return proposals;
  }

  return { sample, score, plan };
})();
