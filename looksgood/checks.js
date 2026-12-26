// Runs inside the page. Measures layout and readability problems and returns them as data.
// Every issue carries a selector, a short HTML snippet and a rectangle in page coordinates,
// so a person can see it on the screenshot and a coding agent can find it in the source.
(options) => {
  const opts = Object.assign({ minTap: 24, minFont: 12, contrastAA: 4.5, contrastLarge: 3, limit: 60 }, options || {});
  const vw = document.documentElement.clientWidth;
  const sx = window.scrollX, sy = window.scrollY;
  const issues = [];
  const counts = {};

  const add = (rule, severity, el, message, details) => {
    counts[rule] = (counts[rule] || 0) + 1;
    if (counts[rule] > opts.limit) return;
    const r = el ? el.getBoundingClientRect() : null;
    issues.push({
      rule, severity, message,
      selector: el ? selectorOf(el) : null,
      snippet: el ? snippetOf(el) : null,
      text: el ? (el.innerText || el.getAttribute('aria-label') || el.getAttribute('alt') || '').trim().slice(0, 80) : '',
      rect: r ? { x: Math.round(r.left + sx), y: Math.round(r.top + sy), w: Math.round(r.width), h: Math.round(r.height) } : null,
      details: details || {},
    });
  };

  // ------------------------------------------------------------------ helpers
  function selectorOf(el) {
    if (el.id && /^[A-Za-z][\w-]*$/.test(el.id) && document.querySelectorAll('#' + el.id).length === 1) return '#' + el.id;
    const parts = [];
    let node = el;
    while (node && node.nodeType === 1 && node !== document.body && parts.length < 5) {
      let part = node.tagName.toLowerCase();
      if (node.id && /^[A-Za-z][\w-]*$/.test(node.id)) { parts.unshift('#' + node.id); break; }
      const classes = [...node.classList].filter(c => /^[A-Za-z_-][\w-]*$/.test(c) && c.length < 40).slice(0, 2);
      if (classes.length) part += '.' + classes.join('.');
      const parent = node.parentElement;
      if (parent) {
        const same = [...parent.children].filter(c => c.tagName === node.tagName);
        if (same.length > 1) part += `:nth-of-type(${same.indexOf(node) + 1})`;
      }
      parts.unshift(part);
      node = node.parentElement;
    }
    return parts.join(' > ');
  }

  function snippetOf(el) {
    const clone = el.cloneNode(false);
    let html = clone.outerHTML;
    const inner = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 60);
    const close = `</${el.tagName.toLowerCase()}>`;
    if (html.endsWith(close)) html = html.slice(0, -close.length) + inner + close;
    return html.length > 220 ? html.slice(0, 217) + '…' : html;
  }

  function visible(el) {
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none' || parseFloat(style.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    // A skip link parked off the screen until it gets focus is not a layout problem.
    if ((r.bottom + sy <= 0 || r.right + sx <= 0) && ['absolute', 'fixed'].includes(style.position)) return false;
    for (let n = el; n && n !== document.documentElement; n = n.parentElement) {
      const s = getComputedStyle(n);
      if (parseFloat(s.opacity) === 0) return false;
      if (screenReaderOnly(n, s)) return false;
      if (n.getAttribute && n.getAttribute('aria-hidden') === 'true' && n !== el) return false;
    }
    return true;
  }

  // The usual ways to keep text for screen readers while hiding it from the eye.
  function screenReaderOnly(n, s) {
    if (s.position !== 'absolute' && s.position !== 'fixed') return false;
    const r = n.getBoundingClientRect();
    if ((r.width <= 1 || r.height <= 1) && s.overflow !== 'visible') return true;
    return /^rect\((0px|1px)[, ]+(0px|1px)[, ]+(0px|1px)[, ]+(0px|1px)\)$/.test(s.clip) || /inset\((50%|100%)\)/.test(s.clipPath);
  }

  // A photo or video laid behind the text (not as a CSS background) hides the real colour behind it.
  function overMedia(el) {
    const r = el.getBoundingClientRect();
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    for (let n = el.parentElement, up = 0; n && n !== document.body && up < 4; n = n.parentElement, up++) {
      for (const m of n.querySelectorAll(':scope > img, :scope > video, :scope > canvas, :scope > picture > img, :scope > * > video')) {
        if (m.contains(el) || !['absolute', 'fixed'].includes(getComputedStyle(m).position)) continue;
        const b = m.getBoundingClientRect();
        if (x >= b.left && x <= b.right && y >= b.top && y <= b.bottom) return true;
      }
    }
    return false;
  }

  function ownText(el) {
    let t = '';
    for (const c of el.childNodes) if (c.nodeType === 3) t += c.textContent;
    return t.replace(/\s+/g, ' ').trim();
  }

  function positioned(el) {
    for (let n = el; n && n !== document.body; n = n.parentElement) {
      const p = getComputedStyle(n).position;
      if (p === 'fixed' || p === 'sticky') return true;
    }
    return false;
  }

  function parseColor(c) {
    const m = c && c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const v = m[1].split(/[\s,\/]+/).filter(Boolean).map(parseFloat);
    return { r: v[0], g: v[1], b: v[2], a: v.length > 3 ? v[3] : 1 };
  }
  const blend = (top, bottom) => ({
    r: top.r * top.a + bottom.r * (1 - top.a),
    g: top.g * top.a + bottom.g * (1 - top.a),
    b: top.b * top.a + bottom.b * (1 - top.a), a: 1,
  });
  const lum = c => {
    const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };

  // The colour behind an element, or null when an image or gradient makes it unknowable.
  function backgroundOf(el) {
    const layers = [];
    for (let n = el; n; n = n.parentElement) {
      const s = getComputedStyle(n);
      if (s.backgroundImage && s.backgroundImage !== 'none') return null;
      if (n.tagName === 'VIDEO' || n.tagName === 'CANVAS') return null;
      const c = parseColor(s.backgroundColor);
      if (c && c.a > 0) { layers.push(c); if (c.a >= 1) break; }
    }
    let base = { r: 255, g: 255, b: 255, a: 1 };
    for (let i = layers.length - 1; i >= 0; i--) base = blend(layers[i], base);
    return base;
  }

  const all = [...document.body.querySelectorAll('*')].filter(el => !['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'SVG', 'PATH'].includes(el.tagName.toUpperCase()));
  const shown = all.filter(visible);

  // ------------------------------------------------------------------ page level
  const meta = {
    title: document.title, url: location.href, viewport: { w: vw, h: window.innerHeight },
    pageHeight: document.documentElement.scrollHeight, lang: document.documentElement.lang || '',
    dir: (document.documentElement.dir || document.body.dir || getComputedStyle(document.body).direction || '').toLowerCase(),
    elements: all.length,
  };
  if (!document.querySelector('meta[name="viewport"]')) {
    add('missing-viewport', 'error', null, 'No <meta name="viewport">: phones show the desktop layout shrunk to fit.');
  }
  if (!meta.lang) add('missing-lang', 'warning', null, 'The <html> element has no lang attribute: screen readers and translators guess the language.');

  const bodyText = (document.body.innerText || '').slice(0, 20000);
  const rtlChars = (bodyText.match(/[\u0590-\u08FF\uFB1D-\uFEFC]/g) || []).length;
  const latinChars = (bodyText.match(/[A-Za-z]/g) || []).length;
  if (rtlChars > 40 && rtlChars > latinChars && meta.dir !== 'rtl') {
    add('rtl-missing', 'error', document.documentElement, 'The page is mostly Arabic, Hebrew or Persian text but is laid out left-to-right. Add dir="rtl" to <html>.');
  }

  // ------------------------------------------------------------------ horizontal overflow
  if (document.documentElement.scrollWidth > vw + 1) {
    const culprits = shown.filter(el => {
      const r = el.getBoundingClientRect();
      if (r.right <= vw + 1 && r.left >= -1) return false;
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const s = getComputedStyle(p);
        if (['hidden', 'clip', 'auto', 'scroll'].includes(s.overflowX)) return false;
      }
      const parent = el.parentElement;
      if (!parent || parent === document.body) return true;
      const pr = parent.getBoundingClientRect();
      return pr.right <= vw + 1 && pr.left >= -1; // the element itself sticks out, not just its container
    });
    add('horizontal-scroll', 'error', null,
      `The page scrolls sideways: it is ${document.documentElement.scrollWidth}px wide in a ${vw}px window.`,
      { pageWidth: document.documentElement.scrollWidth, viewportWidth: vw, culprits: culprits.length });
    culprits.slice(0, 8).forEach(el => {
      const r = el.getBoundingClientRect();
      add('overflowing-element', 'error', el, `Sticks out of the screen by ${Math.round(Math.max(r.right - vw, -r.left))}px.`,
        { overflowBy: Math.round(Math.max(r.right - vw, -r.left)) });
    });
  }

  // ------------------------------------------------------------------ text
  const textEls = shown.filter(el => ownText(el).length > 0 && !['OPTION'].includes(el.tagName));
  for (const el of textEls) {
    const s = getComputedStyle(el);
    const size = parseFloat(s.fontSize);
    const weight = parseInt(s.fontWeight, 10) || 400;

    if (size < opts.minFont && ownText(el).length > 2) {
      add('small-text', 'warning', el, `Text is ${size}px; below ${opts.minFont}px it is hard to read on a phone.`, { fontSize: size });
    }

    const fg = parseColor(s.color);
    const bg = backgroundOf(el);
    // WCAG exempts disabled controls.
    if (fg && bg && !el.closest(':disabled, [aria-disabled="true"]') && !overMedia(el)) {
      const color = fg.a < 1 ? blend(fg, bg) : fg;
      const r = ratio(color, bg);
      const large = size >= 24 || (size >= 18.66 && weight >= 700);
      const need = large ? opts.contrastLarge : opts.contrastAA;
      if (r < need - 0.01) {
        const hex = c => '#' + [c.r, c.g, c.b].map(v => Math.round(v).toString(16).padStart(2, '0')).join('');
        add('low-contrast', 'error', el, `Contrast ${r.toFixed(2)}:1 is below ${need}:1 (WCAG AA). Text ${hex(color)} on ${hex(bg)}.`,
          { ratio: +r.toFixed(2), required: need, color: hex(color), background: hex(bg) });
      }
    }

    const clipX = ['hidden', 'clip'].includes(s.overflowX) && el.scrollWidth > el.clientWidth + 2 && s.textOverflow !== 'ellipsis';
    const clipY = ['hidden', 'clip'].includes(s.overflowY) && el.scrollHeight > el.clientHeight + 2 && s.webkitLineClamp === 'none';
    if (clipX || clipY) {
      add('clipped-text', 'error', el, 'Text is cut off: its box is smaller than the text and the rest is hidden.',
        { box: [el.clientWidth, el.clientHeight], content: [el.scrollWidth, el.scrollHeight] });
    }
  }

  // Overlapping text: two separate pieces of text drawn on top of each other.
  const boxes = [];
  for (const el of textEls.slice(0, 1500)) {
    if (positioned(el)) continue;
    for (const node of el.childNodes) {
      if (node.nodeType !== 3 || !node.textContent.trim()) continue;
      const range = document.createRange(); range.selectNodeContents(node);
      for (const r of range.getClientRects()) if (r.width > 2 && r.height > 2) boxes.push({ el, r });
    }
  }
  const reported = new Set();
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      if (a.el === b.el || a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
      const h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
      if (w <= 2 || h <= 2) continue;
      const small = Math.min(a.r.width * a.r.height, b.r.width * b.r.height);
      if ((w * h) / small < 0.3) continue;
      const key = selectorOf(a.el) + '|' + selectorOf(b.el);
      if (reported.has(key)) continue;
      reported.add(key);
      add('overlapping-text', 'error', a.el, `Text is drawn on top of other text (${selectorOf(b.el)}).`, { other: selectorOf(b.el) });
    }
  }

  // ------------------------------------------------------------------ tap targets and names
  const interactive = shown.filter(el => el.matches('a[href], button, input:not([type=hidden]), select, textarea, [role=button], [role=link], [onclick], summary'));
  for (const el of interactive) {
    const r = el.getBoundingClientRect();
    const inlineLink = el.tagName === 'A' && getComputedStyle(el).display === 'inline' && el.parentElement &&
      ownText(el.parentElement).length > 20;
    if (!inlineLink && (r.width < opts.minTap || r.height < opts.minTap) && !['checkbox', 'radio', 'range', 'hidden'].includes(el.type)) {
      add('small-tap-target', 'warning', el, `Only ${Math.round(r.width)}×${Math.round(r.height)}px: hard to tap. Make it at least ${opts.minTap}×${opts.minTap}px.`,
        { width: Math.round(r.width), height: Math.round(r.height) });
    }
    const name = (el.innerText || '').trim() || el.getAttribute('aria-label') || el.getAttribute('title') ||
      (el.getAttribute('aria-labelledby') && document.getElementById(el.getAttribute('aria-labelledby'))?.innerText) ||
      [...el.querySelectorAll('img[alt]')].map(i => i.alt).join('').trim() || el.value || el.placeholder ||
      [...el.querySelectorAll('[aria-label],[title]')].map(n => n.getAttribute('aria-label') || n.getAttribute('title')).join('').trim() ||
      [...el.querySelectorAll('svg title')].map(t => t.textContent).join('').trim() ||
      (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`)?.innerText);
    if (!name || !String(name).trim()) {
      add('missing-name', 'warning', el, 'This control has no name: screen readers announce it as just "button" or "link".');
    }
  }

  // ------------------------------------------------------------------ images
  const dpr = window.devicePixelRatio || 1;
  const transfer = {};
  for (const e of performance.getEntriesByType('resource')) transfer[e.name] = e.transferSize || e.encodedBodySize || 0;
  for (const img of document.images) {
    if (!img.hasAttribute('alt')) add('missing-alt', 'warning', img, 'Image has no alt attribute.');
    if (img.complete && img.naturalWidth === 0 && img.currentSrc) {
      add('broken-image', 'error', img, `Image did not load: ${img.currentSrc.slice(0, 120)}`, { src: img.currentSrc });
      continue;
    }
    if (!visible(img) || !img.naturalWidth) continue;
    const r = img.getBoundingClientRect();
    const bytes = transfer[img.currentSrc] || 0;
    if (bytes > 400 * 1024) {
      add('heavy-image', 'warning', img, `Image is ${(bytes / 1024).toFixed(0)} KB. Compress it or serve a smaller size.`, { bytes, src: img.currentSrc });
    } else if (img.naturalWidth > r.width * dpr * 2.5 && img.naturalWidth > 1200) {
      add('oversized-image', 'warning', img, `Image is ${img.naturalWidth}px wide but shown at ${Math.round(r.width)}px.`,
        { natural: img.naturalWidth, shown: Math.round(r.width), src: img.currentSrc });
    }
  }

  const links = [...document.querySelectorAll('a[href]')].map(a => a.href).filter(h => /^https?:/.test(h));
  return { meta, issues, counts, links: [...new Set(links)] };
}
