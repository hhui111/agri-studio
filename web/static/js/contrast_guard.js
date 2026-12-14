/**
 * 浅色工作台对比度兜底。
 * 深色主题遗留的浅色字、以及浅字被改深后仍压在半透明深底上的文字，
 * 在这里按实际渲染底色拉到 WCAG AA（正文 4.5:1，大字 3:1）。
 * 渐变按钮按色标最差一档判断，避免把白字按钮改花。
 */
(function () {
  const PAGE_BG = [243, 246, 243, 1];
  const DARK_INK = [0, 0, 0];
  const LIGHT_INK = [255, 255, 255];

  function lin(c) {
    c = c / 255;
    return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  }
  function rel(rgb) {
    return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2]);
  }
  function contrast(a, b) {
    const l1 = rel(a);
    const l2 = rel(b);
    const hi = Math.max(l1, l2);
    const lo = Math.min(l1, l2);
    return (hi + 0.05) / (lo + 0.05);
  }
  function parseColor(input) {
    if (!input) return null;
    const s = String(input).trim();
    if (s === 'transparent') return [0, 0, 0, 0];
    const rgb = s.match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,\s/]+([\d.]+%?))?\s*\)/i);
    if (rgb) {
      let a = rgb[4] == null ? 1 : rgb[4].endsWith('%') ? parseFloat(rgb[4]) / 100 : parseFloat(rgb[4]);
      return [+rgb[1], +rgb[2], +rgb[3], a];
    }
    const hex = s.match(/^#([0-9a-f]{3,8})$/i);
    if (!hex) return null;
    let h = hex[1];
    if (h.length === 3 || h.length === 4) h = h.split('').map(ch => ch + ch).join('');
    const n = parseInt(h.slice(0, 6), 16);
    const a = h.length === 8 ? parseInt(h.slice(6, 8), 16) / 255 : 1;
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255, a];
  }
  function composite(fg, bg) {
    const a = fg[3] == null ? 1 : fg[3];
    return [
      Math.round(fg[0] * a + bg[0] * (1 - a)),
      Math.round(fg[1] * a + bg[1] * (1 - a)),
      Math.round(fg[2] * a + bg[2] * (1 - a)),
      1,
    ];
  }
  function gradientStops(image) {
    if (!image || image === 'none') return null;
    if (image.indexOf('url(') !== -1) return 'media';
    if (image.indexOf('gradient') === -1) return null;
    const out = [];
    const re = /rgba?\([^)]+\)|#[0-9a-fA-F]{3,8}/g;
    let m;
    while ((m = re.exec(image))) {
      const c = parseColor(m[0]);
      if (c) out.push(c);
    }
    return out;
  }
  function opaqueStops(stops) {
    if (!stops || stops === 'media') return null;
    const solid = [];
    for (let i = 0; i < stops.length; i++) {
      if ((stops[i][3] == null || stops[i][3] > 0.9)) solid.push(stops[i]);
    }
    return solid.length ? solid : null;
  }
  function candidateBackgrounds(el) {
    const layers = [];
    let node = el;
    let hops = 0;
    while (node && node.nodeType === 1 && hops < 10) {
      const cs = getComputedStyle(node);
      const stops = gradientStops(cs.backgroundImage);
      if (stops === 'media') return null;
      const painted = opaqueStops(stops);
      if (painted) {
        return painted.map(function (stop) { return [stop[0], stop[1], stop[2]]; });
      }
      if (stops && stops.length) layers.push({ type: 'grad', stops: stops });
      const bg = parseColor(cs.backgroundColor);
      if (bg && bg[3] > 0.01) layers.push({ type: 'solid', color: bg });
      if (bg && bg[3] >= 0.98 && !stops) break;
      node = node.parentElement;
      hops += 1;
    }
    let base = PAGE_BG.slice();
    const solids = [];
    for (let i = 0; i < layers.length; i++) {
      if (layers[i].type === 'solid') solids.push(layers[i].color);
    }
    for (let i = solids.length - 1; i >= 0; i--) base = composite(solids[i], base);
    const candidates = [base.slice(0, 3)];
    for (let i = 0; i < layers.length; i++) {
      if (layers[i].type !== 'grad') continue;
      const grad = layers[i].stops;
      for (let s = 0; s < grad.length; s++) {
        candidates.push(composite(grad[s], base).slice(0, 3));
      }
    }
    return candidates;
  }
  function worst(fg, bgs) {
    let value = 99;
    for (let i = 0; i < bgs.length; i++) value = Math.min(value, contrast(fg, bgs[i]));
    return value;
  }
  function mixToward(fg, toward, bgs, min) {
    let chosen = null;
    for (let t = 0.12; t <= 1.001; t += 0.04) {
      const next = [
        Math.round(fg[0] + (toward[0] - fg[0]) * t),
        Math.round(fg[1] + (toward[1] - fg[1]) * t),
        Math.round(fg[2] + (toward[2] - fg[2]) * t),
      ];
      chosen = next;
      if (worst(next, bgs) >= min) return next;
    }
    return null;
  }
  function readable(fg, bgs, min) {
    if (worst(fg, bgs) >= min - 0.02) return null;
    let lum = 0;
    for (let i = 0; i < bgs.length; i++) lum += rel(bgs[i]);
    const order = lum / bgs.length > 0.32 ? [DARK_INK, LIGHT_INK] : [LIGHT_INK, DARK_INK];
    for (let i = 0; i < order.length; i++) {
      const next = mixToward(fg, order[i], bgs, min);
      if (next) return next;
    }
    return lum / bgs.length > 0.32 ? DARK_INK.slice() : LIGHT_INK.slice();
  }
  function hasOwnText(el) {
    if (el.matches('input, textarea')) return !!(el.value || el.getAttribute('placeholder'));
    if (el.matches('select')) return true;
    const nodes = el.childNodes;
    for (let i = 0; i < nodes.length; i++) {
      if (nodes[i].nodeType === 3 && nodes[i].textContent.trim()) return true;
    }
    return false;
  }
  function shouldSkip(el) {
    if (!el || el.nodeType !== 1) return true;
    if (el.closest('.cr-terminal-container, .log-panel, [id*="Console"], [id$="LiveBody"], [data-contrast-skip]')) return true;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return true;
    if (parseFloat(cs.opacity) < 0.75) return true;
    const fill = cs.webkitTextFillColor || cs.getPropertyValue('-webkit-text-fill-color');
    if (fill === 'transparent' || fill === 'rgba(0, 0, 0, 0)') return true;
    const rect = el.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) return true;
    return false;
  }

  function repair(root) {
    if (!root) return;
    const nodes = root.querySelectorAll('h1,h2,h3,h4,h5,h6,p,span,a,button,label,li,td,th,div,small,strong,b,em,option,select,input,textarea,code,pre,summary');
    for (let i = 0; i < nodes.length; i++) {
      const el = nodes[i];
      try {
        if (shouldSkip(el) || !hasOwnText(el)) continue;
        const cs = getComputedStyle(el);
        const fg = parseColor(cs.color);
        if (!fg) continue;
        const bgs = candidateBackgrounds(el);
        if (!bgs) continue;
        const size = parseFloat(cs.fontSize) || 12;
        const weight = parseInt(cs.fontWeight, 10) || 400;
        const large = size >= 18 || (size >= 14 && weight >= 700);
        const min = large ? 3 : 4.5;
        const bgKey = bgs.map(b => b.join(',')).join(';');
        if (el.dataset.contrastKey === bgKey && el.dataset.contrastMin === String(min)) continue;
        const next = readable([fg[0], fg[1], fg[2]], bgs, min);
        if (!next) {
          el.dataset.contrastKey = bgKey;
          el.dataset.contrastMin = String(min);
          continue;
        }
        if (worst(next, bgs) < min - 0.02) continue;
        el.style.setProperty('color', 'rgb(' + next[0] + ', ' + next[1] + ', ' + next[2] + ')', 'important');
        el.dataset.contrastKey = bgKey;
        el.dataset.contrastMin = String(min);
      } catch (err) {
        /* 单个节点失败不影响其余文字 */
      }
    }
  }

  let timer = 0;
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(function () {
      repair(document.querySelector('.container') || document.body);
    }, 70);
  }

  function start() {
    schedule();
    const root = document.getElementById('tab-container') || document.body;
    const obs = new MutationObserver(schedule);
    obs.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ['style', 'class'] });
    const header = document.querySelector('.header');
    if (header) obs.observe(header, { childList: true, subtree: true, attributes: true, attributeFilter: ['style', 'class'] });
    document.querySelectorAll('.tab-nav, .sub-tab-nav').forEach(function (nav) {
      obs.observe(nav, { attributes: true, attributeFilter: ['class'] });
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
  window.agriContrastRepair = schedule;
})();
