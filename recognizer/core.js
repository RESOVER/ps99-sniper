/* core.js — image logic for the PS99 trade calculator.
 * Pure functions over {data, width, height} RGBA images so the same code runs in the
 * browser and in Node tests. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.TradeCore = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const luma = (r, g, b) => 0.299 * r + 0.587 * g + 0.114 * b;

  /* ---------- 1. find the trade panel background (light green or white) ---------- */
  function findBackground(img) {
    const { data, width, height } = img;
    const bins = new Map();
    for (let y = 0; y < height; y += 2) {
      for (let x = 0; x < width; x += 2) {
        const i = (y * width + x) * 4;
        if (data[i + 3] < 200) continue;
        const r = data[i], g = data[i + 1], b = data[i + 2];
        if (luma(r, g, b) < 190) continue;
        const k = ((r >> 4) << 8) | ((g >> 4) << 4) | (b >> 4);
        let e = bins.get(k);
        if (!e) { e = [0, 0, 0, 0]; bins.set(k, e); }
        e[0]++; e[1] += r; e[2] += g; e[3] += b;
      }
    }
    let best = null;
    for (const e of bins.values()) if (!best || e[0] > best[0]) best = e;
    if (!best) return [255, 255, 255];
    return [best[1] / best[0], best[2] / best[0], best[3] / best[0]];
  }

  /* ---------- 2. connected components of "not background" ---------- */
  function findComponents(img, bg, thr, openK, strips) {
    const { data, width, height } = img;
    const n = width * height;
    const mask = new Uint8Array(n);
    for (let p = 0, i = 0; p < n; p++, i += 4) {
      const d = Math.abs(data[i] - bg[0]) + Math.abs(data[i + 1] - bg[1]) + Math.abs(data[i + 2] - bg[2]);
      if (d > thr && data[i + 3] > 128) mask[p] = 1;
    }
    // Panel margin: pure-white strips / bright-green frame lines that touch the image edge are not part of any pet,
    // but crowns overlapping them would otherwise join every pet into one giant blob.
    {
      const q = (i) => { const r = data[i], g = data[i + 1], b = data[i + 2];
        return (r > 235 && g > 235 && b > 235) || (g > 190 && r < 185 && b < 150 && g - b > 70); };
      const seen = new Uint8Array(n), st = [];
      const push = (x, y) => { const p = y * width + x; if (!seen[p] && mask[p] && q(p * 4)) { seen[p] = 1; st.push(p); } };
      for (let x = 0; x < width; x++) { push(x, 0); push(x, height - 1); }
      for (let y = 0; y < height; y++) { push(0, y); push(width - 1, y); }
      while (st.length) {
        const p = st.pop(), px = p % width, py = (p / width) | 0;
        mask[p] = 0;
        for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
          const nx = px + dx, ny = py + dy; if (nx >= 0 && ny >= 0 && nx < width && ny < height) push(nx, ny);
        }
      }
    }
    // page margins and panel borders are long straight strips of one flat colour, far longer than any icon (icons are at most half the picture):
    // clear them so they cannot chain a pet to the screenshot's edge
    if (strips) {
      const same = (i, j) => Math.abs(data[i] - data[j]) + Math.abs(data[i + 1] - data[j + 1]) + Math.abs(data[i + 2] - data[j + 2]) <= 24;
      const strip = (len, other, at, step, minRun) => {
        let start = 0;
        for (let t = 1; t <= len; t++) {
          if (t < len && same(at(t) * 4, at(t - 1) * 4)) continue;
          if (t - start >= minRun) for (let u = start; u < t; u++) mask[at(u)] = 0;
          start = t;
        }
      };
      const mx = Math.round(0.1 * width), my = Math.round(0.1 * height);   // margins hug the screenshot's edges
      for (let x = 0; x < width; x++) if (x < mx || x >= width - mx) strip(height, width, (t) => t * width + x, width, Math.max(60, 0.6 * height));
      for (let y = 0; y < height; y++) if (y < my || y >= height - my) strip(width, height, (t) => y * width + t, 1, Math.max(60, 0.6 * width));
    }
    for (let y = 0; y < height; y++) for (let e = 0; e < 2; e++) { mask[y * width + e] = 0; mask[y * width + width - 1 - e] = 0; }   // screenshot edge lines
    if (openK) {   // morphological opening: drops hairlines (panel outline, strokes) that would chain pets into one blob
      const r = openK >> 1, tmp = new Uint8Array(n), out = new Uint8Array(n);
      const pass = (src, dst, horiz, wantAll) => {
        for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
          let v = wantAll ? 1 : 0;
          for (let d = -r; d <= r; d++) {
            const xx = horiz ? x + d : x, yy = horiz ? y : y + d;
            const s = (xx < 0 || yy < 0 || xx >= width || yy >= height) ? 0 : (src[yy * width + xx] ? 1 : 0);
            if (wantAll) { if (!s) { v = 0; break; } } else if (s) { v = 1; break; }
          }
          dst[y * width + x] = v;
        }
      };
      pass(mask, tmp, true, true); pass(tmp, out, false, true);      // erode
      pass(out, tmp, true, false); pass(tmp, mask, false, false);    // dilate
    }
    const stack = new Int32Array(n);
    const comps = [];
    for (let s = 0; s < n; s++) {
      if (mask[s] !== 1) continue;
      let sp = 0;
      stack[sp++] = s; mask[s] = 2;
      let x0 = width, y0 = height, x1 = 0, y1 = 0, count = 0;
      while (sp) {
        const p = stack[--sp];
        const px = p % width, py = (p / width) | 0;
        count++;
        if (px < x0) x0 = px; if (px > x1) x1 = px;
        if (py < y0) y0 = py; if (py > y1) y1 = py;
        for (let dy = -1; dy <= 1; dy++) {
          const ny = py + dy; if (ny < 0 || ny >= height) continue;
          for (let dx = -1; dx <= 1; dx++) {
            const nx = px + dx; if (nx < 0 || nx >= width) continue;
            const q = ny * width + nx;
            if (mask[q] === 1) { mask[q] = 2; stack[sp++] = q; }
          }
        }
      }
      comps.push({ x0, y0, x1: x1 + 1, y1: y1 + 1, count });
    }
    return comps;
  }

  /* ---------- 3. locate the dark-outlined icon square inside a component ----------
   * The crown (top-left) and the "????" label (bottom-right) overlap the icon, so we find the
   * square from its long straight dark edges: left/right edges (vertical runs) and top edge. */
  function findIconBox(img, c, darkThr, closedSearch) {
    const { data, width } = img;
    const w = c.x1 - c.x0, h = c.y1 - c.y0;
    const isDark = (x, y) => {
      const i = (y * width + x) * 4;
      return luma(data[i], data[i + 1], data[i + 2]) < darkThr;
    };
    const colRun = new Int32Array(w), rowRun = new Int32Array(h);
    for (let x = 0; x < w; x++) {
      let run = 0, best = 0;
      for (let y = 0; y < h; y++) { if (isDark(c.x0 + x, c.y0 + y)) { run++; if (run > best) best = run; } else run = 0; }
      colRun[x] = best;
    }
    for (let y = 0; y < h; y++) {
      let run = 0, best = 0;
      for (let x = 0; x < w; x++) { if (isDark(c.x0 + x, c.y0 + y)) { run++; if (run > best) best = run; } else run = 0; }
      rowRun[y] = best;
    }
    const thrV = 0.42 * h, thrH = 0.42 * w;
    let left = -1, right = -1, top = -1;
    for (let x = 0; x < w; x++) if (colRun[x] >= thrV) { left = x; break; }
    for (let x = w - 1; x >= 0; x--) if (colRun[x] >= thrV) { right = x; break; }
    for (let y = 0; y < h; y++) if (rowRun[y] >= thrH) { top = y; break; }
    if (left < 0 || right <= left || top < 0) return null;
    // a blob that also swallowed something dark beside the pet (a page margin, an avatar ring) makes the outermost edges wrong:
    // when the outermost pair has no bottom frame, look for a narrower pair of edges whose square is closed top and bottom
    const rowCover = (y, a, b) => { let n = 0; if (y < 0 || y >= h) return 0; for (let x = a; x <= b; x++) if (isDark(c.x0 + x, c.y0 + y)) n++; return n / (b - a + 1); };
    const closed = (L, R) => {
      const sz = R - L + 1; let t = -1;
      for (let y = 0; y < h; y++) if (rowCover(y, L, R) >= 0.6) { t = y; break; }
      if (t < 0 || t + sz > h * 1.06) return -1;
      let b = 0; for (let d = -2; d <= 2; d++) b = Math.max(b, rowCover(t + sz - 1 + d, L, R));
      return b >= 0.5 ? t : -1;
    };
    if (closedSearch && closed(left, right) < 0) {
      const cols = []; for (let x = 0; x < w; x++) if (colRun[x] >= thrV) cols.push(x);
      outer: for (const L of cols) for (let k = cols.length - 1; k >= 0; k--) {
        const R = cols[k]; if (R - L + 1 < 0.5 * w || R <= L + 20) break;
        if (R - L + 1 > w * 1.02 || (L === left && R === right)) continue;
        const t = closed(L, R); if (t >= 0) { left = L; right = R; top = t; break outer; }
      }
    }
    const size = right - left + 1;
    if (size < 0.5 * w || size > w * 1.02 || top + size > h * 1.06) return null;
    return { x: c.x0 + left, y: c.y0 + top, size };
  }

  /* ---------- 4. detect every pet slot in a trade screenshot ----------
   * Each pet is one connected blob (icon + crown + label). Icon edges are read directly where
   * possible; sparkles and the crown can break an edge, so the remaining icons are inferred from
   * the clean ones in the same row (the grid is perfectly regular). */
  const median = (a) => { const s = a.slice().sort((x, y) => x - y); return s.length ? s[s.length >> 1] : 0; };

  // A dark icon can hide its own right/bottom frame so the box comes out short. Boxes of one tier
  // share a size, so a box clearly smaller than its tier's median is stretched back (its top-left corner is right).
  // Cells the grid had to guess (a pale frame, or a column cut by the screenshot's edge) can come out the wrong size or sit off the grid.
  // The label's "?" count tells the tier (4 = Titanic, 5 = Gargantuan), so such a cell takes the size and top of the solid cells of its own tier in the same row,
  // and a first-column cell that snapped onto the panel's dark border moves back to one grid step left of its neighbour.
  function alignGuessedCells(img, r) {
    const rows = [];
    for (const s of r.slots) {
      if (s.outer.size < 0.06 * img.width) continue;
      const cy = s.outer.y + s.outer.size / 2, row = rows.find((q) => Math.abs(q.cy - cy) < 0.4 * s.outer.size);
      if (row) row.items.push(s); else rows.push({ cy, items: [s] });
    }
    for (const row of rows) {
      row.items.sort((a, b) => a.outer.x - b.outer.x);
      const g = new Map(row.items.map((s) => [s, labelGlyphs(img, s.outer)]));
      for (const lg of [4, 5]) {
        const solid = row.items.filter((s) => g.get(s) === lg && !s.inferred && !s.grown);
        if (solid.length < 2) continue;
        const sz = median(solid.map((s) => s.outer.size)), ty = median(solid.map((s) => s.outer.y));
        for (const s of row.items) {
          if (g.get(s) !== lg || !(s.inferred || s.grown) || s.refined && !s.grown && !s.inferred) continue;
          if (s.outer.size > 1.04 * sz && s.outer.size < 1.2 * sz) setOuter(s, { x: s.outer.x, y: ty, size: sz }, true);
          else if (Math.abs(s.outer.y - ty) > 0.03 * sz && Math.abs(s.outer.size - sz) < 0.04 * sz) setOuter(s, { x: s.outer.x, y: ty, size: sz }, true);
        }
      }
      const [c0, c1, c2] = row.items;
      if (c2 && (c0.inferred || c0.grown) && c0.outer.x < 0.15 * c0.outer.size) {
        const pitch = c2.outer.x - c1.outer.x, ex = c1.outer.x - pitch;
        if (pitch > 0.9 * c1.outer.size && pitch < 1.6 * c1.outer.size && c0.outer.x < ex - 0.03 * c0.outer.size && ex - c0.outer.x < 0.15 * c0.outer.size &&
            Math.abs(c0.outer.size - c1.outer.size) < 0.12 * c1.outer.size)
          setOuter(c0, { x: ex, y: c0.outer.y, size: c1.outer.size }, true);
        // a guessed leading cell placed to the right of the row's grid: moved back when the grid position has frame on both edges and its own position does not
        else if (pitch > 0.9 * c1.outer.size && pitch < 1.6 * c1.outer.size && ex >= -1 && c0.outer.x > ex + 0.03 * c0.outer.size && c0.outer.x - ex < 0.2 * c0.outer.size &&
            Math.abs(c0.outer.size - c1.outer.size) < 0.12 * c1.outer.size) {
          const nb = { x: Math.max(0, ex), y: c0.outer.y, size: c1.outer.size };
          if (edgeFrame(img, c0.outer) < 0.5 && edgeFrame(img, nb) >= 0.8) setOuter(c0, nb, true);
        }
      }
    }
  }
  // share of the box's left and right edge (middle band, clear of crown and label) that is frame rather than light background (best of +-1 px)
  function edgeFrame(img, b) {
    let hit = 0, n = 0;
    for (const x0 of [b.x, b.x + b.size - 1]) for (let y = Math.round(b.y + 0.3 * b.size); y < b.y + 0.6 * b.size; y++, n++) {
      let ok = false;
      for (let x = x0 - 1; x <= x0 + 1 && !ok; x++) { if (x < 0 || x >= img.width) continue; const j = (y * img.width + x) * 4; ok = luma(img.data[j], img.data[j + 1], img.data[j + 2]) < 150; }
      if (ok) hit++;
    }
    return n ? hit / n : 0;
  }
  // a cleanly measured cell boxed a few px off its column (its edges on the light background) goes onto the column that the same-size cells of the other rows agree on
  function alignColumns(img, r) {
    const L = r.slots.filter((s) => s.outer.size >= 0.06 * img.width);
    for (const s of L) {
      const sz = s.outer.size, cx = s.outer.x + sz / 2;
      // (size within 8%: a silver frame measured from its inside comes out ~5% small, n1 #7 / #9)
      const col = L.filter((q) => q !== s && Math.abs(q.outer.size - sz) <= 0.08 * sz && Math.abs(q.outer.x + q.outer.size / 2 - cx) < 0.4 * sz && Math.abs(q.outer.y - s.outer.y) > 0.5 * sz);
      if (col.length < 2) continue;
      const mx = median(col.map((q) => q.outer.x)), agree = col.filter((q) => Math.abs(q.outer.x - mx) <= 1.5), ms = median(agree.map((q) => q.outer.size));
      if (agree.length < 2 || agree.length < 0.6 * col.length || Math.abs(s.outer.x - mx) < 0.05 * sz) continue;
      // top from the row's cells of the column size, when two of them agree
      const row = L.filter((q) => q !== s && Math.abs(q.outer.y - s.outer.y) < 0.3 * sz && Math.abs(q.outer.size - ms) <= 0.02 * ms), my = row.length >= 2 ? median(row.map((q) => q.outer.y)) : s.outer.y;
      const nb = { x: mx, y: Math.abs(my - s.outer.y) < 0.1 * sz ? my : s.outer.y, size: ms };
      if (edgeFrame(img, s.outer) < 0.5 && edgeFrame(img, nb) >= 0.8) setOuter(s, nb, true);
    }
  }
  function normaliseSizes(img, r) {
    const by = {};
    for (const s of r.slots) { if (s.outer.size < 0.06 * img.width) continue; const t = crownTier(img, s).tier; (by[t] = by[t] || []).push(s); }
    for (const t of Object.keys(by)) {
      const L = by[t]; if (L.length < 3) continue;
      const med = median(L.map((s) => s.outer.size));
      for (const s of L) if (s.outer.size < 0.9 * med && s.outer.size > 0.7 * med && s.outer.x + med <= img.width + 3 && s.outer.y + med <= img.height + 3)
        setOuter(s, { x: s.outer.x, y: s.outer.y, size: med }, true);
    }
  }
  // a Gargantuan whose blob merged with the page (a dark corner, the panel edge) is not found directly, and the grid fills its place at the Titanics' size,
  // inside its real frame: its light art then reads as a silver (shiny) frame (r2 #1 Matryoshka Bear: cell 108 px, real frame 118 px).
  // Measure a grid-filled Gargantuan's frame from its centre and use it when it is a complete frame 4-25% bigger that still holds the cell's centre.
  function fitGargantuans(img, r) {
    for (const s of r.slots) {
      if (!(s.inferred || s.grown) || s.outer.size < 0.06 * img.width || crownTier(img, s).tier !== 'gargantuan') continue;
      const o = s.outer, cx = o.x + o.size / 2, cy = o.y + o.size / 2;
      const b = refineBox(img, cx, cy, 1.1 * o.size, 95);
      if (b && b.size >= 1.04 * o.size && b.size <= 1.25 * o.size && b.x < cx && b.x + b.size > cx && b.y < cy && b.y + b.size > cy && frameSides(img, b, 130) >= 4) setOuter(s, b, true);
    }
  }
  // a cell found only by the grid can have a crown too dark to read; when it is exactly a Gargantuan's size
  // (and clearly bigger than the Titanics) and carries a little lavender, it is a Gargantuan
  function hintTiers(img, r) {
    const big = r.slots.filter((s) => s.outer.size >= 0.06 * img.width), by = {};
    for (const s of big) (by[crownTier(img, s).tier] = by[crownTier(img, s).tier] || []).push(s);
    // five "?" on the label = Gargantuan; trusted only together with the size (a Gargantuan icon is clearly bigger than a Titanic one)
    if (by.titanic) {
      const lgs = new Map(by.titanic.map((s) => [s, labelGlyphs(img, s.outer)]));
      const fours = by.titanic.filter((s) => lgs.get(s) === 4).map((s) => s.outer.size);
      if (fours.length >= 2) {
        const tm = median(fours);
        for (const s of by.titanic) if (lgs.get(s) === 5 && s.outer.size >= 1.06 * tm) s.tierHint = 'gargantuan';
      }
    }
    if (by.titanic && by.titanic.length >= 2) {
      // grid-found cells clearly bigger than the Titanics that were found directly, with a little lavender at the crown, are Gargantuans
      const solid = by.titanic.filter((s) => !s.grown && !s.inferred).map((s) => s.outer.size);
      if (solid.length >= 2) {
        const sm = median(solid);
        for (const s of by.titanic) if ((s.grown || s.inferred) && s.outer.size >= 1.045 * sm && (purpleFrac(img, s) >= 0.004 || s.outer.size >= 1.08 * sm)) s.tierHint = 'gargantuan';
      }
    }
    if (by.gargantuan && by.gargantuan.length >= 3 && by.titanic) {
      const gm0 = median(by.gargantuan.map((s) => s.outer.size));
      // (size is the real signal here: the crown itself can be hidden by the panel edge or too dark to read)
      const others = by.titanic.filter((s) => Math.abs(s.outer.size - gm0) >= 0.025 * gm0).map((s) => s.outer.size);
      const om = others.length ? median(others) : 0;
      // (but not when the cell shows a clear Titanic crown: in a low-resolution screenshot the two tiers have the same icon size, so size says nothing)
      const crownIsTitanic = (s) => crownDist(crownMask(img, s), CROWN.titanic) < 0.05;
      for (const s of by.titanic) if (Math.abs(s.outer.size - gm0) < 0.025 * gm0 && (purpleFrac(img, s) >= 0.004 || (!s.inferred && !s.grown && (!om || gm0 >= 1.04 * om) && !crownIsTitanic(s)))) s.tierHint = 'gargantuan';
    }
    if (!by.gargantuan || by.gargantuan.length < 2 || !by.titanic) return;
    const gm = median(by.gargantuan.map((s) => s.outer.size));
    const tm = median(by.titanic.map((s) => s.outer.size));
    if (!(tm > 0) || gm < 1.05 * tm) return;
    for (const s of by.titanic) if ((s.grown || s.inferred) && Math.abs(s.outer.size - gm) < 0.025 * gm && purpleFrac(img, s) >= 0.008) s.tierHint = 'gargantuan';
  }
  function findSlots(img, opts) {
    const r = findSlotsRetry(img, opts);
    if (!(opts && opts.noNorm)) { alignGuessedCells(img, r); normaliseSizes(img, r); alignColumns(img, r); fitGargantuans(img, r); }
    hintTiers(img, r);
    return r;
  }
  function findSlotsRetry(img, opts) {
    const r = findSlotsOnce(img, opts);
    if (opts && opts.openK) return r;
    // retry with hairlines removed when nothing was found, or when something huge (a panel outline chaining pets together) was skipped
    const W = img.width, real = (x) => x.slots.filter((s) => s.outer.size >= 0.06 * W).length;
    // (a lone small "pet" next to a chained blob is a gem or button, not a real find)
    const maxSize = Math.max(0, ...r.slots.map((s) => s.outer.size));
    if (real(r) && !(r.chained && r.slots.length <= 2 && maxSize < 0.1 * W)) return r;
    const r2 = findSlotsOnce(img, Object.assign({}, opts, { openK: 11 }));
    if (real(r2) > real(r)) return r2;
    // a pet whose crown touches the page margin / panel border / an avatar: cut those strips away and read the frame itself
    const r2s = findSlotsOnce(img, Object.assign({}, opts, { strips: true, openK: 11 }));
    if (real(r2s) > real(r)) return r2s;
    // pale (silver/shiny) frames on a white panel: allow lighter "dark" lines
    const r3 = findSlotsOnce(img, Object.assign({}, opts, { silver: true }));
    if (real(r3) > real(r)) return r3;
    const r4 = findSlotsOnce(img, Object.assign({}, opts, { silver: true, openK: 11 }));
    return real(r4) > real(r) ? r4 : r;
  }
  function findSlotsOnce(img, opts) {
    opts = Object.assign({ bgThreshold: 60, darkThreshold: 95 }, opts || {});
    const W = img.width;
    const bg = findBackground(img);
    const allComps = findComponents(img, bg, opts.bgThreshold, opts.openK, opts.strips);
    const oversize = allComps.some(c => c.count > 4000 && ((c.x1 - c.x0) > 0.55 * W || (c.y1 - c.y0) > 0.55 * W));
    const comps = allComps.filter(c => {
      const w = c.x1 - c.x0, h = c.y1 - c.y0;
      return w >= 24 && h >= 24 && w <= 0.5 * W && h <= 0.5 * W &&
        w / h > 0.7 && w / h < 1.5 && c.count / (w * h) > (opts.silver ? 0.25 : 0.4);
    });
    const bgL = luma(bg[0], bg[1], bg[2]);
    const tryThr = opts.darkThreshold >= 95 && opts.silver ? [opts.darkThreshold, Math.min(165, bgL - 75), Math.min(200, bgL - 45)] : [opts.darkThreshold];
    for (const c of comps) { for (const t of tryThr) { c.box = findIconBox(img, c, t, opts.strips); if (c.box) { c.boxThr = t; break; } } }
    // a pale (silver / shiny) frame fails the strict black-frame search, so the cell is later guessed from the crown's blob, which can sit several px off
    // when the blob's top differs from the row above (a taller label, a different crown angle). Keep the lenient measurement of such a cell as its better first guess.
    // (it never joins the clean boxes that set the row's size / offsets, so cells that were found cleanly are untouched)
    if (!opts.silver) for (const c of comps) if (!c.box) c.soft = findIconBox(img, c, Math.min(165, bgL - 75), opts.strips);
    // pets whose crowns touch their neighbours form one wide blob that opening cannot cut: split it between the long vertical frame edges
    const splitFrom = comps.length;
    for (const c of allComps) {
      if (comps.slice(0, splitFrom).some((q) => q.box && q.box.size >= 0.1 * W)) break;   // real icons were already found: leave the rest to the grid
      const w = c.x1 - c.x0, h = c.y1 - c.y0;
      if (comps.includes(c) || c.count < 4000 || w < 1.5 * h || h < 0.06 * W || w > 0.97 * W || h > 0.5 * W) continue;
      const run = new Int32Array(w);
      for (let x = 0; x < w; x++) {
        let r = 0, best = 0;
        for (let y = 0; y < h; y++) {
          const i = ((c.y0 + y) * img.width + c.x0 + x) * 4;
          if (luma(img.data[i], img.data[i + 1], img.data[i + 2]) < 95) { r++; if (r > best) best = r; } else r = 0;
        }
        run[x] = best;
      }
      const edges = []; let a = -1;
      for (let x = 0; x <= w; x++) {
        if (x < w && run[x] >= 0.55 * h) { if (a < 0) a = x; } else if (a >= 0) { edges.push([a, x - 1]); a = -1; }
      }
      let s1 = 0;
      for (let k = 0; k < edges.length; k++) {
        const L = edges[k][0];
        const R = edges.slice(k + 1).find((e) => (e[1] - e[0] <= 0.1 * h) && (s1 ? Math.abs(e[1] - L + 1 - s1) <= 0.04 * s1 : (e[1] - L + 1 >= Math.max(0.06 * W, 0.6 * h) && e[1] - L + 1 <= 1.2 * h)));
        if (!R) continue;
        s1 = s1 || (R[1] - L + 1);
        comps.push({ x0: c.x0 + L, y0: c.y0, x1: c.x0 + R[1] + 1, y1: c.y1, count: s1 * s1 });
        k = edges.indexOf(R);
      }
    }
    for (const c of comps.slice(splitFrom)) { for (const t of tryThr) { c.box = findIconBox(img, c, t, opts.strips); if (c.box) { c.boxThr = t; break; } } }
    const good = comps.filter(c => c.box);
    // a big blob that is not icon-shaped is usually pets chained together by a panel outline: worth a retry with hairlines removed
    const chained = allComps.some((c) => c.count > 8000 && !comps.includes(c));
    if (!good.length) return { bg, slots: [], oversize, chained };

    // dominant blob size among clean detections
    let ref = [];
    for (const a of good) {
      const g = good.filter(b => Math.abs(b.box.size - a.box.size) / a.box.size < 0.2);
      if (g.length > ref.length) ref = g;
    }
    const near = (v, r) => Math.abs(v - r) / r < 0.15;
    const cw = median(ref.map(c => c.x1 - c.x0)), ch = median(ref.map(c => c.y1 - c.y0));
    // slots = every blob shaped like the clean ones (rejects gems, buttons, text)
    const nearW = (v, r) => Math.abs(v - r) / r < 0.3;
    const slotsC = comps.filter(c => near(c.x1 - c.x0, cw) && near(c.y1 - c.y0, ch) ||
      (c.box && ref.includes(c)) || (nearW(c.x1 - c.x0, cw) && nearW(c.y1 - c.y0, ch)));
    const refAll = slotsC.filter(c => c.box && ref.includes(c));
    const gSize = median(refAll.map(c => c.box.size));
    const gOffX = median(refAll.map(c => c.box.x - c.x0));
    const gOffY = median(refAll.map(c => c.box.y - c.y0));

    // reading order
    slotsC.sort((a, b) => a.y0 - b.y0);
    const rows = [];
    for (const c of slotsC) {
      const row = rows.find(r => Math.abs(r.y - c.y0) < 0.45 * ch);
      if (row) row.items.push(c); else rows.push({ y: c.y0, items: [c] });
    }
    rows.sort((a, b) => a.y - b.y);
    const slots = [];
    rows.forEach((r, ri) => {
      const ok = r.items.filter(c => c.box && ref.includes(c));
      const rowSize = ok.length ? median(ok.map(c => c.box.size)) : gSize;
      const rowOffX = ok.length ? median(ok.map(c => c.box.x - c.x0)) : gOffX;
      // detected tops can only err downward (a covered edge), so take the highest
      // (but a wrong guess can also land too high on a neighbour's label or the crown: keep the highest top that has a real frame under it)
      let rowTop = null;
      if (ok.length) {
        const dT = Math.max(95, Math.min(165, luma(bg[0], bg[1], bg[2]) - 75));
        let bestN = -1;
        for (const t of [...new Set(ok.map(c => c.box.y))].sort((a, b) => a - b)) {
          const n = ok.reduce((a, c) => a + frameSides(img, { x: c.box.x, y: t, size: rowSize }, dT), 0);
          if (n > bestN) { bestN = n; rowTop = t; }
        }
      }
      r.items.sort((a, b) => a.x0 - b.x0);
      r.items.forEach((c, ci) => {
        // a row mixing sizes (a Huge icon next to Titanics) must not size its guessed cells from the cells of the other size:
        // when no clean cell of the row has this blob's shape, take size and offsets from the clean cells of other rows that do
        let size = rowSize, offX = rowOffX, top = rowTop, offY = gOffY;
        if (!(c.box && ref.includes(c)) && ok.length) {
          const bw = c.x1 - c.x0, bh = c.y1 - c.y0;
          const sim = (q) => Math.abs((q.x1 - q.x0) - bw) < 0.08 * bw && Math.abs((q.y1 - q.y0) - bh) < 0.08 * bh;
          const okSim = ok.filter(sim);
          if (okSim.length < ok.length) {
            const m = okSim.length ? okSim : refAll.filter(sim);
            if (m.length) { size = median(m.map((q) => q.box.size)); offX = median(m.map((q) => q.box.x - q.x0)); offY = median(m.map((q) => q.box.y - q.y0)); top = okSim.length ? Math.min(...okSim.map((q) => q.box.y)) : null; }
          }
        }
        let bx = c.box && ref.includes(c) ? c.box.x : c.x0 + offX;
        let by = top !== null ? top : c.y0 + offY;
        // a cleanly measured cell whose frame is clearly another size than its row's (a Gargantuan beside Titanics) keeps its own measurement
        // (only when at least two cells of the row agree on that size: a lone cell is as likely a mismeasurement)
        if (c.box && ref.includes(c) && Math.abs(c.box.size - size) >= 0.04 * size && ok.filter((q) => Math.abs(q.box.size - c.box.size) <= 0.02 * c.box.size).length >= 2) { size = c.box.size; by = c.box.y; }
        // the lenient measurement only replaces a guess that is clearly off (>4% of the icon): a pixel or two either way is within the guess's own error
        if (c.soft && Math.abs(c.soft.size - size) < 0.08 * size && !(c.box && ref.includes(c)) && (Math.abs(c.soft.x - bx) > 0.04 * size || Math.abs(c.soft.y - by) > 0.04 * size)) { bx = c.soft.x; if (top === null) by = c.soft.y; }
        const inset = Math.max(2, Math.round(0.045 * size));
        slots.push({
          index: slots.length, row: ri, col: ci, inferred: !(c.box && ref.includes(c)),
          weak: !(near(c.x1 - c.x0, cw) && near(c.y1 - c.y0, ch)) && !(c.box && ref.includes(c)),
          outer: { x: bx, y: by, size },
          x: bx + inset, y: by + inset, size: size - 2 * inset,
        });
      });
    });
    const darkT = Math.max(95, Math.min(165, luma(bg[0], bg[1], bg[2]) - 75));   // also catches silver (shiny) frames
    const median0 = median(slots.map((s) => s.outer.size));
    // snap every slot onto its real frame (icon sizes differ by tier, so row consensus can be a few px off)
    for (const s of slots) {
      let b = snapBox(img, s.outer, median0, opts.darkThreshold, darkT, (s.weak || s.inferred) ? 0.35 : 0.2, s.weak ? 4 : 3);
      // pale (silver / sheen) frames fail the strict edge search; retry leniently, and only accept a clearly smaller box
      // (a Huge icon sitting in a row sized for Titanics keeps the row's size otherwise)
      if (!b && !s.weak) { const b2 = snapBox(img, s.outer, median0, darkT, Math.min(205, luma(bg[0], bg[1], bg[2]) - 45), 0.2, 3); if (b2 && b2.size < 0.93 * s.outer.size && b2.size > 0.8 * s.outer.size) b = b2; }
      if (!b) continue;
      // a snap that balloons a guessed cell (it latched onto a panel's border or a neighbour's label) is not a frame: keep the guess
      if (s.inferred && !s.weak && b.size > 1.03 * s.outer.size) {
        // the blob's own x is polluted too (border on one side, a label on the other): put the cell on the row's grid, the pitch of the cleanly detected cells
        const row = slots.filter((q) => !q.inferred && !q.weak && Math.abs(q.outer.y - s.outer.y) < 0.2 * s.outer.size).sort((p, q) => p.outer.x - q.outer.x);
        if (row.length >= 2) {
          const gaps = row.slice(1).map((q, i) => q.outer.x - row[i].outer.x).filter((d) => d > 0.9 * s.outer.size), dmin = Math.min(...gaps);
          const pitch = gaps.length ? median(gaps.map((d) => d / Math.round(d / dmin))) : 0;
          if (pitch) {
            const ref = row.reduce((m, q) => Math.abs(q.outer.x - s.outer.x) < Math.abs(m.outer.x - s.outer.x) ? q : m);
            const gx = ref.outer.x - Math.round((ref.outer.x - s.outer.x) / pitch) * pitch;
            if (Math.abs(gx - s.outer.x) < 0.15 * s.outer.size) { const nb = snapBox(img, { x: gx, y: s.outer.y, size: s.outer.size }, median0, opts.darkThreshold, darkT, 0.1, 3); setOuter(s, nb && nb.size <= 1.03 * s.outer.size ? nb : { x: gx, y: s.outer.y, size: s.outer.size }, true); }
          }
        }
        continue;
      }
      const close = (v, w) => Math.abs(v - w) < 0.04 * s.outer.size;
      // a cleanly detected box that is already right keeps its exact numbers
      if (!s.inferred && !s.weak && close(b.x, s.outer.x) && close(b.y, s.outer.y) && close(b.size, s.outer.size)) { s.refined = true; continue; }
      setOuter(s, b, true);
    }
    // wide-tolerance candidates are only kept when a real frame was found for them
    for (let i = slots.length - 1; i >= 0; i--) if (slots[i].weak && (!slots[i].refined || !hasCrown(img, slots[i].outer))) slots.splice(i, 1);
    growGrid(img, slots, opts.darkThreshold, darkT, median0);
    // a bogus seed (a panel edge fused with a pet) makes the whole grid come out too big: when most cells agree on
    // one smaller size, drop the oversized ones and grow the grid again at the size the majority agrees on
    if (slots.length >= 5) {
      let D = 0, bestN = 0;
      for (const a of slots) {
        const n = slots.filter((b) => Math.abs(b.outer.size - a.outer.size) < 0.04 * a.outer.size).length;
        if (n > bestN || (n === bestN && a.outer.size < D)) { bestN = n; D = a.outer.size; }
      }
      const bad = slots.filter((b) => b.outer.size > 1.12 * D);
      if (bestN >= 4 && bestN >= 2 * bad.length && bad.length) {
        for (const b of bad) slots.splice(slots.indexOf(b), 1);
        growGrid(img, slots, opts.darkThreshold, darkT, D);
      }
    }
    return { bg, slots, oversize, chained };
  }

  /* Some pets (e.g. Gargantuans) draw bigger and merge with their crown, so the blob filter can drop
     them. These helpers look for the black / silver frame directly. */
  function lumaAt(img, x, y) {
    x = Math.round(x); y = Math.round(y);
    if (x < 0 || y < 0 || x >= img.width || y >= img.height) return 255;
    const i = (y * img.width + x) * 4; return luma(img.data[i], img.data[i + 1], img.data[i + 2]);
  }
  function refineBox(img, cx, cy, s, dark, again) {
    const L = (x, y) => lumaAt(img, x, y);
    const edge = (sx, sy, dx, dy, ts, perpX, perpY) => {   // outermost dark pixel along a ray, median over several rays
      const out = [];
      for (const t of ts) {
        let best = -1;
        // the frame is the first dark run that has plain background right behind it (so a neighbour's
        // crown, or dark artwork inside the icon, is never mistaken for the edge)
        for (let d = 0.40 * s; d <= 0.60 * s; d += 0.5) {
          const x = sx + dx * d + perpX * t * s, y = sy + dy * d + perpY * t * s;
          if (L(x, y) < dark && L(x - dx, y - dy) < dark && L(x + dx, y + dy) >= dark &&
              L(x + 2.5 * dx, y + 2.5 * dy) > 170 && L(x + 3.5 * dx, y + 3.5 * dy) > 170) { best = d; break; }
        }
        if (best > 0) out.push(best);
      }
      return out.length >= 2 ? median(out) : null;
    };
    const lo = [0.1, 0.2, 0.3, 0.4];
    const dl = edge(cx, cy, -1, 0, lo, 0, 1);      // left: lower half (crown sits top-left)
    const dr = edge(cx, cy, 1, 0, lo, 0, -1);      // right: upper half (label sits bottom-right)
    const dt = edge(cx, cy, 0, -1, lo, 1, 0);      // top: right half
    const db = edge(cx, cy, 0, 1, [0.30, 0.35, 0.40, 0.44], -1, 0);   // bottom: far-left only (the label sits bottom-right)
    const ds = [dl, dr, dt, db].filter((v) => v != null);
    if (ds.length < 3) return null;
    let box;
    if (dl != null && dr != null && dt != null && db != null) {
      // all four edges known: place the box on the real frame instead of assuming the centre
      const Wd = dl + dr + 1, Hd = dt + db + 1;
      // a frame is square: a top edge that makes the box much taller than wide has run into a dark band above the icon
      // (the window's own border, only possible when the box touches the top of the screenshot); trust the width and the bottom edge then
      if (Hd > Wd + 0.06 * s && Hd < Wd + 0.3 * s && cy - dt < 0.15 * s) box = { x: cx - dl, y: cy + db + 1 - Wd, size: Wd };
      else box = { x: cx - dl, y: cy - dt, size: (Wd + Hd) / 2 };
    } else {
      const size = 2 * ds.reduce((a, b) => a + b, 0) / ds.length + 1;
      box = { x: cx - size / 2, y: cy - size / 2, size };
    }
    // the first centre can be a few px off: re-measure once from the new centre
    if (!again) {
      const b2 = refineBox(img, box.x + box.size / 2, box.y + box.size / 2, box.size, dark, true);
      if (b2) return b2;
    }
    return box;
  }
  // number of sides (0-4) that carry a continuous frame (the crown / label corners are skipped);
  // a sparkle can hide one side, so existing slots only need three
  function frameSides(img, b, dark) {
    const s = b.size, sides = [
      (t, d) => [b.x + d, b.y + t * s], (t, d) => [b.x + s - 1 - d, b.y + t * s],
      (t, d) => [b.x + t * s, b.y + d], (t, d) => [b.x + t * s, b.y + s - 1 - d],
    ], ranges = [[0.5, 0.85], [0.12, 0.55], [0.5, 0.9], [0.1, 0.5]];
    let good = 0;
    for (let k = 0; k < 4; k++) {
      let ok = 0, n = 0;
      for (let i = 0; i < 8; i++) {
        const t = ranges[k][0] + (ranges[k][1] - ranges[k][0]) * i / 7; n++;
        let dk = false;
        for (const d of [-1, 0, 1, 2]) { const p = sides[k](t, d); if (lumaAt(img, p[0], p[1]) < dark) { dk = true; break; } }
        if (dk) ok++;
      }
      if (ok >= 0.75 * n) good++;
    }
    return good;
  }
  // try the guessed box, then a few shifted centres, until a validated frame is found.
  // The edge search uses a strict (black) threshold so labels and neighbours are not mistaken for the
  // frame; validation also accepts silver (shiny) frames. maxShift limits how far the result may move.
  function snapBox(img, o, medSize, strict, wide, maxShift, minSides) {
    const s = o.size, cx = o.x + s / 2, cy = o.y + s / 2;
    const near = [[0, 0], [-0.05, 0], [0.05, 0], [0, -0.05], [0, 0.05], [-0.08, -0.05], [0.08, 0.05], [-0.1, 0], [0.1, 0]];
    // a row guessed too high or too low (a crown or a neighbour's label mistaken for the top edge) needs bigger vertical jumps;
    // those starts count for less so they only win when the near ones find nothing sensible
    const far = [[0, 0.1], [0, 0.15], [0, 0.2], [0, -0.1], [0, -0.15], [0, -0.2]];
    const lim = (maxShift == null ? 0.3 : maxShift) * medSize;
    const cands = [];
    // (only when the guessed box does not already sit on a complete frame)
    const guessOk = frameSides(img, o, wide) >= 4;
    for (const [tries, w] of guessOk ? [[near, 1]] : [[near, 1], [far, 0.55]]) {
      for (const [ox, oy] of tries) {
        const b = refineBox(img, cx + ox * s, cy + oy * s, s, strict);
        if (b && b.size > 0.72 * medSize && b.size < 1.3 * medSize && Math.abs(b.x - o.x) < lim && Math.abs(b.y - o.y) < lim &&
            Math.abs(b.size - o.size) < lim && frameSides(img, b, wide) >= (minSides || 4) && (w === 1 || hasCrown(img, b, 5))) cands.push(Object.assign({}, b, { w }));
      }
    }
    if (!cands.length) return null;
    // several start points agreeing on one box beats a single lucky one (dark artwork can fake an edge)
    let best = cands[0], bestN = -1;
    for (const a of cands) {
      const n = cands.filter((b) => Math.abs(b.x - a.x) < 2 && Math.abs(b.y - a.y) < 2 && Math.abs(b.size - a.size) < 2).reduce((t, b) => t + b.w, 0);
      if (n > bestN + 1e-9) { bestN = n; best = a; }
    }
    return { x: best.x, y: best.y, size: best.size };
  }
  function setOuter(s, b, refined) {
    const inset = Math.max(2, Math.round(0.045 * b.size));
    s.outer = { x: b.x, y: b.y, size: b.size }; s.x = b.x + inset; s.y = b.y + inset; s.size = b.size - 2 * inset;
    if (refined) s.refined = true;
  }

  // every pet carries a gold crown at its top-left corner (Titanic, Gargantuan and Huge alike)
  function hasCrown(img, b, min) {
    const slot = { outer: { x: b.x, y: b.y, size: b.size } };
    let n = 0; const m = crownMask(img, slot);
    for (let i = 0; i < m.length; i++) n += m[i];
    return n >= (min || 8);
  }

  // Fill in every grid cell that the blob finder missed: gaps, leading cells, and whole rows
  // (e.g. a row made only of Gargantuans next to a Titanic row).
  // The trade window's black border runs down the screenshot's left edge. A cell right against it has its dark frame fused with that border, so a snap
  // lands on the border's outer edge: the left dark run is several pixels thicker than the right frame's. Such a box is not the cell's frame.
  function barFused(img, b) {
    const run = (x0, dir) => {
      const rs = [];
      for (let t = 0.3; t <= 0.701; t += 0.05) {
        const y = Math.round(b.y + t * b.size); let x = Math.round(x0), skip = 0, n = 0;
        const dark = () => { const j = (y * img.width + x) * 4; return luma(img.data[j], img.data[j + 1], img.data[j + 2]) < 100; };
        while (skip < 5 && x >= 0 && x < img.width && !dark()) { x += dir; skip++; }
        while (n < 30 && x >= 0 && x < img.width && dark()) { x += dir; n++; }
        rs.push(n);
      }
      rs.sort((p, q) => p - q); return rs[rs.length >> 1];
    };
    const L = run(b.x, 1), R = run(b.x + b.size - 1, -1);
    return L >= 6 && L - R >= 5;
  }

  // right edge of the trade window's black border: a run of >= 3 columns, in the left fifth of the screenshot, that are dark from top to bottom (0 when none)
  const barEdgeCache = new WeakMap();
  function barEdge(img) {
    if (barEdgeCache.has(img)) return barEdgeCache.get(img);
    const lim = Math.floor(0.2 * img.width); let run = 0, end = 0;
    for (let x = 0; x < lim && !end; x++) {
      let dark = 0;
      for (let y = 0; y < img.height; y++) { const j = (y * img.width + x) * 4; if (luma(img.data[j], img.data[j + 1], img.data[j + 2]) < 100) dark++; }
      if (dark >= 0.92 * img.height) run++; else { if (run >= 3) end = x; run = 0; }
    }
    barEdgeCache.set(img, end); return end;
  }
  function growGrid(img, slots, strict, wide, size) {
    if (!slots.length) return;
    const H = img.height, W = img.width;
    const dxs = [], dys = [];
    const rows = [];
    for (const s of [...slots].sort((a, b) => a.outer.y - b.outer.y)) {
      const cy = s.outer.y + s.outer.size / 2, row = rows.find((r) => Math.abs(r.cy - cy) < 0.4 * size);
      if (row) row.items.push(s); else rows.push({ cy, items: [s] });
    }
    for (const r of rows) {
      r.items.sort((a, b) => a.outer.x - b.outer.x);
      for (let i = 1; i < r.items.length; i++) { const d = r.items[i].outer.x - r.items[i - 1].outer.x; if (d > 0.9 * size && d < 1.7 * size) dxs.push(d); }
    }
    for (let i = 1; i < rows.length; i++) { const d = rows[i].cy - rows[i - 1].cy; if (d > 0.9 * size && d < 1.8 * size) dys.push(d); }
    const px = dxs.length ? median(dxs) : 1.25 * size, py = dys.length ? median(dys) : 1.28 * size;
    for (const r of rows) r.cy = median(r.items.map((s) => s.outer.y + s.outer.size / 2));
    // candidate row centres: the known ones, plus rows above and below
    const rowCys = rows.map((r) => r.cy);
    for (let k = 1; k <= 4; k++) { const y = rows[0].cy - k * py; if (y - 0.5 * size > -0.2 * size) rowCys.unshift(y); }
    for (let k = 1; k <= 8; k++) { const y = rows[rows.length - 1].cy + k * py; if (y + 0.5 * size < H + 0.2 * size) rowCys.push(y); }
    const allX = slots.map((s) => s.outer.x + s.outer.size / 2).sort((a, b) => a - b);
    const x0c = allX[0];
    const added = [];
    for (const cyRow of rowCys.concat(rowCys)) {   // (second sweep: cells found on the first vouch for an edge-cut leading cell)
      const have = slots.concat(added).filter((s) => Math.abs(s.outer.y + s.outer.size / 2 - cyRow) < 0.45 * size);
      let last = null, misses = 0;
      // walk left to right from far enough left; known cells re-anchor the walk
      // (a second walk lets the cells found on the first one vouch for a leading cell cut off by the screenshot's edge)
      for (let j = -4; j < 14; j++) {
        let cx = last == null ? x0c + j * px : last + px;
        const hit = have.find((s) => Math.abs(s.outer.x + s.outer.size / 2 - cx) < 0.45 * px);
        if (hit) { last = hit.outer.x + hit.outer.size / 2; misses = 0; continue; }
        if (cx - 0.5 * size < -0.2 * size || cx + 0.5 * size > W + 0.2 * size) { if (last != null) last = cx; continue; }
        let b = snapBox(img, { x: cx - size / 2, y: cyRow - size / 2, size }, size, strict, wide, 0.3);
        // pale (silver / sheen) frames defeat the strict search; try the lenient one before falling back to a guess from the neighbour
        if (!b) { const pale = Math.min(205, wide + 40), b3 = snapBox(img, { x: cx - size / 2, y: cyRow - size / 2, size }, size, wide, pale, 0.3, 3); if (b3 && hasCrown(img, b3) && crownTier(img, { outer: b3 }).tier !== 'huge') b = b3; }
        // a snap that comes out larger than the grid's cell latched onto the trade window's black border (or a label): use the neighbour's position instead
        if (b && b.x < 0.5 * b.size && (barFused(img, b) || (barEdge(img) && b.x < barEdge(img) - 1.5 && b.x + 0.5 * b.size > barEdge(img)))) b = null;
        if (b && (hasCrown(img, b) || (frameSides(img, b, wide) >= 4 && hasCrown(img, b, 5))) && !have.some((s) => Math.abs(s.outer.x - b.x) < 0.4 * size && Math.abs(s.outer.y - b.y) < 0.4 * size)) {
          const o = { inferred: true, grown: true, outer: {}, x: 0, y: 0, size: 0 };
          setOuter(o, b, true); added.push(o); have.push(o);
          last = b.x + b.size / 2; misses = 0;
        } else {
          // dark icon touching a dark edge (e.g. the trade window's black border) can defeat the frame search:
          // trust the grid position when a gold crown sits where this cell's crown should be, right next to a known cell
          let nb = null, nd = 1e9;
          for (const s of have) { const d = Math.abs(s.outer.x + s.outer.size / 2 - cx); if (d < nd) { nd = d; nb = s; } }
          if (nb && nd < 1.3 * px && Math.abs(nb.outer.y + nb.outer.size / 2 - cyRow) < 0.2 * size) {
            const ncx = nb.outer.x + nb.outer.size / 2 + (cx < nb.outer.x + nb.outer.size / 2 ? -px : px);
            const f = { x: ncx - nb.outer.size / 2, y: nb.outer.y, size: nb.outer.size };
            // a row (or column) cut off by the edge of the screenshot shows only part of its crowns
            const clipped = f.y < 0.2 * f.size || f.x < 0.12 * f.size, cm = crownMask(img, { outer: f });
            let cn = 0; for (let q = 0; q < cm.length; q++) cn += cm[q];
            // a cell cut off at the screenshot's left edge loses its crown: a known cell directly above/below in the same column plus a real frame vouches for it
            const colCut = f.x < 0.12 * f.size && slots.concat(added).some((q) => Math.abs(q.outer.x - f.x) < 0.1 * f.size && Math.abs(q.outer.y - f.y) > 0.5 * f.size) && frameSides(img, f, wide) >= 2;
            if (f.x > -0.1 * f.size && (hasCrown(img, f) || (clipped && cn >= 5) || colCut) && crownTier(img, { outer: f }).tier !== 'huge' && !have.some((s) => Math.abs(s.outer.x - f.x) < 0.4 * size && Math.abs(s.outer.y - f.y) < 0.4 * size)) {
              const o = { inferred: true, grown: true, outer: {}, x: 0, y: 0, size: 0 };
              setOuter(o, f, true); added.push(o); have.push(o);
              last = ncx; misses = 0; continue;
            }
          }
          if (last != null) last = cx; if (++misses > 6 && last != null && j > 6) break;
        }
      }
    }
    if (!added.length) return;
    slots.push(...added);
    // reading order: rows by centre y, then x
    const all = slots.map((s) => ({ s, cy: s.outer.y + s.outer.size / 2 }));
    all.sort((a, b) => a.cy - b.cy);
    const rowsOut = [];
    for (const it of all) { const r = rowsOut.find((q) => Math.abs(q.cy - it.cy) < 0.45 * size); if (r) r.items.push(it); else rowsOut.push({ cy: it.cy, items: [it] }); }
    slots.length = 0;
    rowsOut.forEach((r, ri) => { r.items.sort((a, b) => a.s.outer.x - b.s.outer.x); r.items.forEach((it, ci) => { it.s.row = ri; it.s.col = ci; it.s.index = slots.length; slots.push(it.s); }); });
  }

  /* ---------- 5. sampling / descriptors ---------- */
  function sampleArea(img, x, y, size, N) {
    const { data, width, height } = img;
    const out = new Float32Array(N * N * 3);
    const step = size / N;
    for (let j = 0; j < N; j++) {
      const ya = y + j * step, yb = ya + step;
      for (let i = 0; i < N; i++) {
        const xa = x + i * step, xb = xa + step;
        let r = 0, g = 0, b = 0, ws = 0;
        for (let py = Math.floor(ya); py < Math.ceil(yb); py++) {
          const wy = Math.min(py + 1, yb) - Math.max(py, ya);
          const cy = Math.min(height - 1, Math.max(0, py));
          for (let px = Math.floor(xa); px < Math.ceil(xb); px++) {
            const wx = Math.min(px + 1, xb) - Math.max(px, xa);
            const cx = Math.min(width - 1, Math.max(0, px));
            const k = (cy * width + cx) * 4, w = wx * wy;
            let a = data[k + 3] / 255;
            // composite transparent pixels over white
            r += (data[k] * a + 255 * (1 - a)) * w;
            g += (data[k + 1] * a + 255 * (1 - a)) * w;
            b += (data[k + 2] * a + 255 * (1 - a)) * w;
            ws += w;
          }
        }
        const o = (j * N + i) * 3;
        out[o] = r / ws; out[o + 1] = g / ws; out[o + 2] = b / ws;
      }
    }
    return out;
  }

  // Cells that are NOT covered by the crown (top-left) or the "????" label (bottom-right).
  function validMask(N) {
    const m = new Uint8Array(N * N);
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const cx = (i + 0.5) / N, cy = (j + 0.5) / N;
      const crown = cx < 0.44 && cy < 0.32;
      const label = cx > 0.26 && cy > 0.68;
      m[j * N + i] = crown || label ? 0 : 1;
    }
    return m;
  }

  function describe(rgb, N) {
    const L = new Float32Array(N * N), G = new Float32Array(N * N);
    for (let p = 0; p < N * N; p++) L[p] = luma(rgb[p * 3], rgb[p * 3 + 1], rgb[p * 3 + 2]);
    for (let j = 1; j < N - 1; j++) for (let i = 1; i < N - 1; i++) {
      const a = (y, x) => L[y * N + x];
      const gx = (a(j - 1, i + 1) + 2 * a(j, i + 1) + a(j + 1, i + 1)) - (a(j - 1, i - 1) + 2 * a(j, i - 1) + a(j + 1, i - 1));
      const gy = (a(j + 1, i - 1) + 2 * a(j + 1, i) + a(j + 1, i + 1)) - (a(j - 1, i - 1) + 2 * a(j - 1, i) + a(j - 1, i + 1));
      G[j * N + i] = Math.sqrt(gx * gx + gy * gy);
    }
    // high-pass luminance: removes smooth overlays (rainbow / shiny sheen) and keeps the pet's own detail
    const H = new Float32Array(N * N), R = 3;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      let s = 0, n = 0;
      for (let y = Math.max(0, j - R); y <= Math.min(N - 1, j + R); y++) for (let x = Math.max(0, i - R); x <= Math.min(N - 1, i + R); x++) { s += L[y * N + x]; n++; }
      H[j * N + i] = L[j * N + i] - s / n;
    }
    return { rgb, L, G, H, N };
  }

  // Per-array statistics are computed once and cached (references never change; a screenshot sample is reused for every pet), in the SAME order of
  // arithmetic as the plain formula, so every score is bit-for-bit identical to computing it from scratch each time.
  const nccCache = new WeakMap();
  function nccPrep(a, mask) {
    let e = nccCache.get(a);
    if (e && e.mask === mask) return e;
    let n = 0, sa = 0;
    for (let p = 0; p < a.length; p++) if (mask[p]) { n++; sa += a[p]; }
    if (!n) e = { mask, n: 0, c: null, v: 0 };
    else {
      const ma = sa / n, c = new Float64Array(n); let va = 0, k = 0;
      for (let p = 0; p < a.length; p++) if (mask[p]) { const da = a[p] - ma; c[k++] = da; va += da * da; }
      e = { mask, n, c, v: va };
    }
    nccCache.set(a, e);
    return e;
  }
  function ncc(a, b, mask) {
    const ea = nccPrep(a, mask), eb = nccPrep(b, mask);
    if (!ea.n) return 0;
    if (ea.v < 1e-6 || eb.v < 1e-6) return 0;
    const ca = ea.c, cb = eb.c; let cv = 0;
    for (let k = 0; k < ca.length; k++) cv += ca[k] * cb[k];
    return cv / Math.sqrt(ea.v * eb.v);
  }

  // How alike are two icons' *shapes* (ignores most colour changes: golden / rainbow tints).
  function identityScore(s, r, mask) {
    return 0.34 * ncc(s.L, r.L, mask) + 0.33 * ncc(s.G, r.G, mask) + 0.33 * ncc(s.H, r.H, mask);
  }

  /* ---------- 6. variant (normal / golden / rainbow) ---------- */
  function rgb2hsv(r, g, b) {
    r /= 255; g /= 255; b /= 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    let h = 0;
    if (d > 0) {
      if (mx === r) h = ((g - b) / d + 6) % 6; else if (mx === g) h = (b - r) / d + 2; else h = (r - g) / d + 4;
      h *= 60;
    }
    return [h, mx ? d / mx : 0, mx];
  }

  function colourStats(rgb, mask) {
    let sx = 0, sy = 0, wsum = 0, gold = 0, cnt = 0;
    for (let p = 0; p < mask.length; p++) if (mask[p]) {
      const [h, s, v] = rgb2hsv(rgb[p * 3], rgb[p * 3 + 1], rgb[p * 3 + 2]);
      cnt++;
      if (s > 0.35 && v > 0.5 && h >= 25 && h <= 65) gold++;
      if (s > 0.2 && v > 0.25) {
        const w = s * v, a = h * Math.PI / 180;
        sx += Math.cos(a) * w; sy += Math.sin(a) * w; wsum += w;
      }
    }
    return { hueSpread: wsum ? 1 - Math.sqrt(sx * sx + sy * sy) / wsum : 0, gold: cnt ? gold / cnt : 0 };
  }

  function meanAbsDiff(a, b, mask) {
    let n = 0, s = 0;
    for (let p = 0; p < mask.length; p++) if (mask[p]) {
      s += (Math.abs(a[p * 3] - b[p * 3]) + Math.abs(a[p * 3 + 1] - b[p * 3 + 1]) + Math.abs(a[p * 3 + 2] - b[p * 3 + 2])) / 3;
      n++;
    }
    return n ? s / n : 0;
  }

  const DEFAULTS = { shiftMin: 14, goldFrac: 0.5, goldCoherence: 0.55, glintMin: 4, shinyMin: 85 };

  // Colour shift between the slot and the plain reference icon, in opponent-colour space
  // (u = R-G, v = B-(R+G)/2). Independent of the pet's own colours:
  //   normal  -> tiny shift;  golden -> large, uniform, pointing toward gold;
  //   rainbow -> large, direction changes across the icon (low coherence).
  const GOLD_DIR = (() => { const u = 55, v = 60 - 227.5, l = Math.hypot(u, v); return [u / l, v / l]; })();
  function chromaShift(s, r, mask) {
    let n = 0, sm = 0, su = 0, sv = 0, gn = 0;
    for (let p = 0; p < mask.length; p++) if (mask[p]) {
      const su1 = s[p * 3] - s[p * 3 + 1], sv1 = s[p * 3 + 2] - (s[p * 3] + s[p * 3 + 1]) / 2;
      const ru = r[p * 3] - r[p * 3 + 1], rv = r[p * 3 + 2] - (r[p * 3] + r[p * 3 + 1]) / 2;
      const du = su1 - ru, dv = sv1 - rv;
      sm += Math.hypot(du, dv); su += du; sv += dv; n++; gn += Math.hypot(su1, sv1) - Math.hypot(ru, rv);
    }
    if (!n) return { mag: 0, coherence: 0, goldDot: 0 };
    const res = Math.hypot(su, sv);
    return { mag: sm / n, coherence: sm ? res / sm : 0, goldDot: res ? (su * GOLD_DIR[0] + sv * GOLD_DIR[1]) / res : 0, gain: gn / n };
  }

  function classifyVariant(sRgb, nRgb, gRgb, mask, o) {
    o = Object.assign({}, DEFAULTS, o || {});
    const cs = chromaShift(sRgb, nRgb, mask);
    const dN = meanAbsDiff(sRgb, nRgb, mask);
    const dG = gRgb ? meanAbsDiff(sRgb, gRgb, mask) : null;
    let variant;
    let csG = null;
    if (gRgb) {
      // real golden art is available: is the slot closer to it than to the plain icon?
      csG = chromaShift(sRgb, gRgb, mask);
      if (csG.mag < cs.mag * 0.6 && csG.mag < o.shiftMin) variant = 'golden';
    }
    if (!variant) {
      const ss = colourStats(sRgb, mask);
      // golden = a big, uniform shift that leaves the icon dominated by one gold hue;
      // rainbow = a big shift that spreads many hues across the icon.
      if (cs.mag < o.shiftMin) variant = 'normal';
      // (orange pets look gold-ish, so when the real golden icon is no closer than the plain one it is not golden)
      else if (ss.gold >= o.goldFrac && ss.hueSpread < 0.18 && cs.coherence >= o.goldCoherence && (!csG || csG.mag < cs.mag)) variant = 'golden';
      else variant = 'rainbow';
    }
    return { variant, metrics: { shift: cs.mag, gain: cs.gain, coherence: cs.coherence, goldDot: cs.goldDot, dN, dG } };
  }

  /* ---------- 7. shiny = extra white glints that the plain icon does not have ---------- */
  function newWhiteCount(s, r, N, mask) {
    const L = new Float32Array(N * N), mn = new Float32Array(N * N), rmn = new Float32Array(N * N);
    for (let p = 0; p < N * N; p++) {
      L[p] = luma(s[p * 3], s[p * 3 + 1], s[p * 3 + 2]);
      mn[p] = Math.min(s[p * 3], s[p * 3 + 1], s[p * 3 + 2]);
      rmn[p] = Math.min(r[p * 3], r[p * 3 + 1], r[p * 3 + 2]);
    }
    const R = Math.max(3, Math.round(N / 12)), A = 3; // local-contrast radius, alignment tolerance
    let count = 0;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const p = j * N + i;
      if (!mask[p] || mn[p] < 205) continue;
      let sum = 0, n = 0;
      for (let y = Math.max(0, j - R); y <= Math.min(N - 1, j + R); y++)
        for (let x = Math.max(0, i - R); x <= Math.min(N - 1, i + R); x++) { sum += L[y * N + x]; n++; }
      if (L[p] - sum / n < 25) continue;
      let refMax = 0;
      for (let y = Math.max(0, j - A); y <= Math.min(N - 1, j + A); y++)
        for (let x = Math.max(0, i - A); x <= Math.min(N - 1, i + A); x++) if (rmn[y * N + x] > refMax) refMax = rmn[y * N + x];
      if (refMax < 190) count++;
    }
    return count;
  }

  // colour change on the pixels that are white in the plain art, the share of the plain art that is dark, and how many hues those pixels now carry
  function whiteShift(s, r, mask) {
    let n = 0, sum = 0, dark = 0, tot = 0; const bins = new Array(12).fill(0);
    for (let q = 0; q < mask.length; q++) if (mask[q]) {
      const R = r[q * 3], G = r[q * 3 + 1], B = r[q * 3 + 2]; tot++;
      if (luma(R, G, B) < 60) dark++;
      if (Math.min(R, G, B) < 170) continue;
      const a = s[q * 3], b = s[q * 3 + 1], c = s[q * 3 + 2];
      sum += Math.hypot((a - b) - (R - G), (c - (a + b) / 2) - (B - (R + G) / 2)); n++;
      const mx = Math.max(a, b, c), mn = Math.min(a, b, c);
      if (mx - mn > 30) { const h = mx === a ? ((b - c) / (mx - mn) + 6) % 6 : mx === b ? (c - a) / (mx - mn) + 2 : (a - b) / (mx - mn) + 4; bins[Math.floor(h * 2) % 12]++; }
    }
    return { dark: tot ? dark / tot : 0, n, shift: n ? sum / n : 0, bins: bins.filter((x) => x >= Math.max(2, 0.05 * n)).length };
  }

  /* ---------- 8. matching pipeline: identify the pet, then its variant ---------- */
  const N = 24, NG = 64;
  const MASK = validMask(N), MASKG = validMask(NG);
  // The game's icon may sit a few pixels / a few percent differently from the library art,
  // so each slot is sampled at 3 scales x 3x3 positions (the middle one, index 13, is "exact").
  const SAMPLES = [];
  for (const sc of [0.94, 1, 1.06]) for (const dy of [-1, 0, 1]) for (const dx of [-1, 0, 1]) SAMPLES.push([dx * 0.03, dy * 0.03, sc]);
  const CENTER = 13;

  // Build the reference record for one library thumbnail (ImageData-like).
  function prepareRef(d) {
    const s = Math.min(d.width, d.height), inset = 0.015 * s;
    const x = (d.width - s) / 2 + inset, y = (d.height - s) / 2 + inset, sz = s - 2 * inset;
    const rgb = sampleArea(d, x, y, sz, N);
    return { rgb, desc: describe(rgb, N), rgb64: sampleArea(d, x, y, sz, NG) };
  }

  function sampleRegion(slot, [fx, fy, sc]) {
    const size = slot.size * sc;
    return { x: slot.x + (slot.size - size) / 2 + fx * slot.size, y: slot.y + (slot.size - size) / 2 + fy * slot.size, size };
  }

  // best sample for one pet: shape match (colour-tint tolerant) plus a small colour tie-breaker
  // Sparkle stars sit on top of the art and swamp the shape comparison on dark, low-detail icons:
  // paint them over with the surrounding colour and score that copy too.
  function despeckle(rgb, n) {
    const L = new Float32Array(n * n), flag = new Uint8Array(n * n), R = 3;
    for (let p = 0; p < n * n; p++) L[p] = luma(rgb[p * 3], rgb[p * 3 + 1], rgb[p * 3 + 2]);
    let any = 0;
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
      const p = j * n + i;
      if (Math.min(rgb[p * 3], rgb[p * 3 + 1], rgb[p * 3 + 2]) < 190) continue;
      let s = 0, c = 0;
      for (let y = Math.max(0, j - R); y <= Math.min(n - 1, j + R); y++) for (let x = Math.max(0, i - R); x <= Math.min(n - 1, i + R); x++) { s += L[y * n + x]; c++; }
      if (L[p] - s / c >= 30) { flag[p] = 1; any++; }
    }
    if (!any) return null;
    const out = Float32Array.from(rgb);
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
      const p = j * n + i; if (!flag[p]) continue;
      let r = 0, g = 0, b = 0, c = 0;
      for (let y = Math.max(0, j - 4); y <= Math.min(n - 1, j + 4); y++) for (let x = Math.max(0, i - 4); x <= Math.min(n - 1, i + 4); x++) {
        const q = y * n + x; if (flag[q]) continue; r += rgb[q * 3]; g += rgb[q * 3 + 1]; b += rgb[q * 3 + 2]; c++;
      }
      if (c) { out[p * 3] = r / c; out[p * 3 + 1] = g / c; out[p * 3 + 2] = b / c; }
    }
    return out;
  }

  function petScore(samples, pet) {
    let best = -2, bi = CENTER, rank = -9;
    samples.forEach((s, i) => {
      let sc = identityScore(s.desc, pet.ref.n.desc, MASK);
      if (pet.ref.g) sc = Math.max(sc, identityScore(s.desc, pet.ref.g.desc, MASK));
      if (s.desc2) {
        sc = Math.max(sc, identityScore(s.desc2, pet.ref.n.desc, MASK));
        if (pet.ref.g) sc = Math.max(sc, identityScore(s.desc2, pet.ref.g.desc, MASK));
      }
      if (sc > best) { best = sc; bi = i; }
    });
    if (samples.boost && samples.boost[pet.name] > best) best = samples.boost[pet.name];   // see chromaRescue
    // colour agreement breaks ties between pets that share a shape but differ in colour
    let cd = meanAbsDiff(samples[bi].rgb, pet.ref.n.rgb, MASK);
    if (pet.ref.g) cd = Math.min(cd, meanAbsDiff(samples[bi].rgb, pet.ref.g.rgb, MASK)); // a golden pet must not be penalised for differing from the plain icon
    rank = best - 0.0015 * Math.min(120, cd);
    return { score: best, shift: bi, rank };
  }

  // identity against ONE of a pet's two icons (the plain one or the golden one), for telling apart twins once the variant is known
  function refScore(samples, pet, golden) {
    const r = golden ? pet.ref.g : pet.ref.n;
    if (!r) return { score: -2, rank: -9 };
    let best = -2, bi = CENTER;
    samples.forEach((s, i) => {
      let sc = identityScore(s.desc, r.desc, MASK);
      if (s.desc2) sc = Math.max(sc, identityScore(s.desc2, r.desc, MASK));
      if (sc > best) { best = sc; bi = i; }
    });
    return { score: best, rank: best - 0.0015 * Math.min(120, meanAbsDiff(samples[bi].rgb, r.rgb, MASK)) };
  }
  // A rainbow overlay repaints the whole icon, which wrecks the brightness comparison but barely touches
  // edges and fine detail: for rainbow pets judge identity by those alone.
  function shapeOnlyScore(samples, pet) {
    let best = -2;
    for (const s of samples) for (const d of [s.desc, s.desc2]) {
      if (!d) continue;
      best = Math.max(best, 0.5 * ncc(d.G, pet.ref.n.desc.G, MASK) + 0.5 * ncc(d.H, pet.ref.n.desc.H, MASK));
    }
    return best;
  }
  function rescoreShape(samples, pets, cands) {
    return cands.map((c) => Object.assign({}, c, { score: shapeOnlyScore(samples, pets[c.pi]) })).sort((a, b) => b.score - a.score);
  }

  // A heavy shiny sheen whitens a DARK icon into grey with hard bright bands, which wrecks the brightness / edge comparison (matches fall to ~0.5)
  // while the icon's few saturated colours (e.g. red spirals on black) survive the white sheen. For a silver-framed slot whose best shape match is weak,
  // compare the colourfulness (max-min channel) maps instead; a pet that matches that clearly better than every other pet is taken as the identity.
  function chromaMap(rgb) {
    const o = new Float32Array(rgb.length / 3);
    for (let p = 0; p < o.length; p++) { const r = rgb[p * 3], g = rgb[p * 3 + 1], b = rgb[p * 3 + 2]; o[p] = Math.max(r, g, b) - Math.min(r, g, b); }
    return o;
  }
  function chromaRescue(img, slot, samples, pets, want, scored) {
    if (!scored.length || scored[0].score >= 0.72 || frameLuma(img, slot) < DEFAULTS.shinyMin) return;
    const sc = samples.map((s) => chromaMap(s.rgb)), rows = [];
    pets.forEach((p, pi) => {
      if (want && p.tier !== want) return;
      let b = -2;
      for (const r of [p.ref.n, p.ref.g]) { if (!r) continue; const rc = chromaMap(r.rgb); for (const s of sc) b = Math.max(b, ncc(s, rc, MASK)); }
      rows.push({ pi, c: b });
    });
    rows.sort((a, b) => b.c - a.c);
    if (rows.length < 2 || rows[0].c < 0.8 || rows[0].c - rows[1].c < 0.15) return;
    const top = rows[0], boosted = top.c - 0.1, hit = scored.find((x) => x.pi === top.pi);
    if (!hit || hit.score >= boosted) return;
    (samples.boost = samples.boost || {})[pets[top.pi].name] = boosted;
    hit.rank += boosted - hit.score; hit.score = boosted;
    scored.sort((a, b) => b.rank - a.rank);
  }

  // Rank all library pets for one slot. pets[i].ref = {n, g|null}
  function analyseSlot(img, slot, pets, topK, tier) {
    const samples = SAMPLES.map((p) => {
      const r = sampleRegion(slot, p);
      const rgb = sampleArea(img, r.x, r.y, r.size, N);
      const ds = despeckle(rgb, N);
      return { rgb, desc: describe(rgb, N), desc2: ds ? describe(ds, N) : null, region: r };
    });
    const want = tier ? tier[0].toUpperCase() + tier.slice(1) : null;
    const scored = [];
    pets.forEach((p, pi) => { if (want && p.tier !== want) return; const s = petScore(samples, p); scored.push({ pi, score: s.score, rank: s.rank }); });
    scored.sort((a, b) => b.rank - a.rank);
    chromaRescue(img, slot, samples, pets, want, scored);
    return { samples, cands: scored.slice(0, topK || 6) };
  }

  function variantKey(variant, shiny) {
    if (variant === 'golden') return shiny ? 'shinyGolden' : 'golden';
    if (variant === 'rainbow') return shiny ? 'shinyRainbow' : 'rainbow';
    return shiny ? 'shiny' : 'normal';
  }

  // Given a chosen pet, work out normal / golden / rainbow and whether it is shiny.
  function decide(img, slot, samples, pets, pi, settings) {
    const p = pets[pi], ps = petScore(samples, p), smp = samples[ps.shift];
    const o = Object.assign({}, DEFAULTS, settings || {});
    const cls = classifyVariant(smp.rgb, p.ref.n.rgb, p.ref.g ? p.ref.g.rgb : null, MASK, o);
    const r = smp.region;
    const s64 = sampleArea(img, r.x, r.y, r.size, NG), g = newWhiteCount(s64, p.ref.n.rgb64, NG, MASKG);
    const fl = frameLuma(img, slot);
    let variant = cls.variant;
    // a rainbow shiny keeps its silver frame, but the rainbow's colour bleed leaves it a touch dimmer / tinted than a plain shiny's:
    // flat grey (saturation <= 6) and clearly lighter than any plain rainbow's dark frame (those stay under ~55) counts too
    // a rainbow icon whose frame measures 68-92 is a rainbow shiny: a plain rainbow's frame is dark (30-53 in every confirmed sample), a plain shiny's bright (98+);
    // the rainbow's colour bleed tints that frame, so it need not pass the flat-grey test
    const dimFrame = variant === 'rainbow' && ps.score >= 0.7 && ((fl >= 68 && fl < 93) || (fl >= 93 && fl < 100 && hueBins(smp.rgb, N) >= 4));
    const shiny = fl >= o.shinyMin || (fl >= 65 && frameIsGrey(img, slot)) || (variant === 'rainbow' && fl >= 60 && cls.metrics.shift >= 50 && frameIsGrey(img, slot, 60, 6)) || (dimFrame && cls.metrics.shift >= 50);
    // a real rainbow overlay spreads across many hues; a plain washed-out (e.g. shiny) icon does not
    // (pastel rainbows on a bright icon have few saturated hues, but a big, direction-changing shift on a clear match is still rainbow)
    if (variant === 'rainbow' && hueBins(smp.rgb, N) < 3 && !(dimFrame && ps.score >= 0.75 && cls.metrics.shift >= 35) && !(fl < o.shinyMin && ((ps.score >= 0.9 && cls.metrics.shift >= 50 && cls.metrics.coherence < 0.5) || (ps.score >= 0.8 && cls.metrics.shift >= 60) || (ps.score >= 0.9 && cls.metrics.shift >= 35 && fl >= 20) || (ps.score >= 0.7 && cls.metrics.shift >= 50 && fl >= 20 && fl < 60) ||
    // (a Titanic's rainbow overlay with a clear match and a grey frame needs a little less shift: h1 Horseshoe Capybara 47.6; the confusable plain Titanic icons measure < 43 or have a black frame)
    (p.tier === 'Titanic' && ps.score >= 0.8 && cls.metrics.shift >= 45 && fl >= 20 && fl < 60)))) variant = 'normal';
    // a small shift that points one way across the whole icon is a brightness/colour-rendering difference (pink or blue glasses, say), not a rainbow overlay
    if (variant === 'rainbow' && !shiny && cls.metrics.shift < 30 && cls.metrics.coherence > 0.6) variant = 'normal';
    // rainbow pets also carry a greyish frame; a small shift with a plain black frame is just the icon rendering a little differently
    if (variant === 'rainbow' && !shiny && cls.metrics.shift < 30 && fl < 20) variant = 'normal';
    // a barely-there shift that points nowhere in particular is the art's own colours (multicoloured pets), not a rainbow overlay
    if (variant === 'rainbow' && !shiny && cls.metrics.shift < 20 && cls.metrics.coherence < 0.2) variant = 'normal';
    // a moderate shift that LOSES colour is blur / compression washing the icon out (low-resolution screenshots), not a rainbow overlay, which adds colour
    if (variant === 'rainbow' && !shiny && cls.metrics.shift < 40 && cls.metrics.gain < -12) variant = 'normal';
    // a weak shift that loses colour (a multicoloured pet's own art, slightly washed) is not a rainbow overlay
    if (variant === 'rainbow' && !shiny && cls.metrics.shift < 30) variant = 'normal';
    // a middling shift on a doubtful match is the icon's own shimmer, not a rainbow overlay
    if (variant === 'rainbow' && ps.score < 0.75 && cls.metrics.shift < 50) variant = 'normal';
    // a shiny sheen whitens/brightens the whole icon uniformly (coherence ~1, no gold); a real rainbow overlay changes direction across the icon
    if (variant === 'rainbow' && shiny && !dimFrame && cls.metrics.coherence > 0.93) variant = 'normal';
    // a shiny sheen washes the colours out (the icon ends up with LESS colour than the plain art); a rainbow overlay adds colour
    // ...unless the icon plainly carries many different hues (a washed-out sheen has one or two)
    // (a dim frame, 68-92, already says rainbow shiny: those sheens also lose colour, so the loss alone proves nothing there)
    if (variant === 'rainbow' && shiny && !dimFrame && cls.metrics.gain < -12 && !(hueBins(smp.rgb, N) >= 3 && cls.metrics.shift >= 40)) variant = 'normal';
    // a rainbow shiny's frame measures dim (75-82 in every confirmed sample) while a plain shiny's is bright (107-116): a bright frame means a plain shiny whose art is simply multi-coloured (Blurred Dominus)
    if (variant === 'rainbow' && shiny && fl >= 95 && !dimFrame) variant = 'normal';
    // a mostly black icon (>= 70% dark) dilutes the whole-icon shift, and a rainbow overlay can only colour its light parts:
    // judge the parts that are white in the plain art (m3 Dot Matrix Kitsune: 51 over 6 hues; every plain dark icon measures <= 22 over <= 1 hue)
    // on any icon those white parts turn strongly multicoloured under a rainbow overlay even when the whole-icon shift is faint
    // (q2 green Mucki: 76 over 5 hues; every confirmed rainbow >= 56; every plain read with >= 4 hues <= 28)
    if (variant === 'normal' && ps.score >= 0.85) { const w = whiteShift(s64, p.ref.n.rgb64, MASKG); if (w.n >= 40 && w.bins >= 4 && (w.shift >= 55 || (w.dark >= 0.7 && w.shift >= 35))) variant = 'rainbow'; }
    // variants removed from the library (library.json "allowed") are still reported as seen,
    // but they carry no value, so they are never priced
    const restricted = !!(p.allowed && !p.allowed.includes(variantKey(variant, shiny)));
    return {
      pet: pi, score: ps.score, variant, shiny, restricted,
      metrics: Object.assign({ newWhite: g, frame: fl, hb: hueBins(smp.rgb, N) }, cls.metrics),
    };
  }

  /* ---------- 9. crown = rarity tier (Titanic / Gargantuan / Huge) ---------- */
  const CROWN_N = 14;
  // gold crown outline outside the icon box, 14x14 digit templates learned from real screenshots
  const CROWN = { titanic: '0000000000000000000000000000000000000000000000000880000000008808908800000899899889000088900000000000099000000000000990000000000000900000000000008000000000000000000000000000000000000000000000000000', huge: '0000000000000000000000000000000000000000000002310013310000399933399310019869999769400692000000000000993000000000006780000000000001000000000000000000000000000000000000000000000000000000000000000000' };
  function outsideIcon(slot, px, py) { const s = slot.outer.size; return px < slot.outer.x + 0.03 * s || py < slot.outer.y + 0.03 * s; }
  function crownMask(img, slot) {
    const s = slot.outer.size, S = 0.56 * s, x0 = slot.outer.x - 0.16 * s, y0 = slot.outer.y - 0.22 * s;
    const rgb = sampleArea(img, x0, y0, S, CROWN_N), m = new Float32Array(CROWN_N * CROWN_N);
    for (let j = 0; j < CROWN_N; j++) for (let i = 0; i < CROWN_N; i++) {
      const p = j * CROWN_N + i;
      if (!outsideIcon(slot, x0 + (i + 0.5) * S / CROWN_N, y0 + (j + 0.5) * S / CROWN_N)) continue;
      const [h, sa, v] = rgb2hsv(rgb[p * 3], rgb[p * 3 + 1], rgb[p * 3 + 2]);
      m[p] = h >= 18 && h <= 58 && sa > 0.4 && v > 0.45 ? 1 : 0;
    }
    return m;
  }
  function crownDist(m, tpl) { let s = 0; for (let p = 0; p < m.length; p++) s += Math.abs(m[p] - (+tpl[p]) / 9); return s / m.length; }
  // Gargantuan crowns carry lavender gems; nothing else in the crown area is that colour
  function purpleFrac(img, slot) {
    const N = 48, s = slot.outer.size, S = 0.54 * s, x0 = slot.outer.x - 0.16 * s, y0 = slot.outer.y - 0.17 * s;
    const rgb = sampleArea(img, x0, y0, S, N); let c = 0, all = 0;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      if (!outsideIcon(slot, x0 + (i + 0.5) * S / N, y0 + (j + 0.5) * S / N)) continue;
      all++; const p = j * N + i, [h, sa, v] = rgb2hsv(rgb[p * 3], rgb[p * 3 + 1], rgb[p * 3 + 2]);
      if (h >= 245 && h <= 295 && sa > 0.2 && v > 0.8) c++;
    }
    return all ? c / all : 0;
  }
  // -> {tier: 'gargantuan' | 'titanic' | 'huge', ...}
  // The purple "????" label at an icon's bottom-right carries one "?" per rarity step: 5 Gargantuan, 4 Titanic, 3 Huge, 2 Exclusive.
  // Counting the white glyphs inside it gives the tier even when the crown is cut off by the screenshot's edge. Returns 0 when unsure.
  function labelGlyphs(img, outer) {
    const os = outer.size, x0 = Math.max(0, Math.floor(outer.x + 0.25 * os)), x1 = Math.min(img.width, Math.ceil(outer.x + 1.45 * os));
    const y0 = Math.max(0, Math.floor(outer.y + 0.72 * os)), y1 = Math.min(img.height, Math.ceil(outer.y + 1.35 * os));
    const w = x1 - x0, h = y1 - y0; if (w < 8 || h < 8) return 0;
    const d = img.data, dark = new Uint8Array(w * h), white = new Uint8Array(w * h);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const k = ((y0 + y) * img.width + x0 + x) * 4, r = d[k], g = d[k + 1], b = d[k + 2];
      if (b > r + 12 && b > g + 18 && r >= g - 3 && r < 100 && g < 90 && b < 170) dark[y * w + x] = 1;
      else if (r > 200 && g > 200 && b > 200) white[y * w + x] = 1;
    }
    const flood = (mask, start, lab, id) => {
      const st = [start], out = []; lab[start] = id;
      while (st.length) {
        const p = st.pop(); out.push(p); const px = p % w, py = (p / w) | 0;
        for (const q of [px > 0 ? p - 1 : -1, px < w - 1 ? p + 1 : -1, py > 0 ? p - w : -1, py < h - 1 ? p + w : -1])
          if (q >= 0 && mask[q] && !lab[q]) { lab[q] = id; st.push(q); }
      }
      return out;
    };
    const lab = new Int32Array(w * h); let best = null, id = 0;
    for (let p = 0; p < w * h; p++) if (dark[p] && !lab[p]) { const c = flood(dark, p, lab, ++id); if (!best || c.length > best.length) best = c; }
    if (!best || best.length < 60) return 0;
    let bx0 = w, bx1 = 0, by0 = h, by1 = 0;
    for (const p of best) { const px = p % w, py = (p / w) | 0; bx0 = Math.min(bx0, px); bx1 = Math.max(bx1, px); by0 = Math.min(by0, py); by1 = Math.max(by1, py); }
    // white blobs that sit inside the label (not touching its bounding box): the "?" strokes and dots
    const lab2 = new Int32Array(w * h); let comps = 0;
    for (let y = by0 + 1; y < by1; y++) for (let x = bx0 + 1; x < bx1; x++) {
      const p = y * w + x; if (!white[p] || lab2[p]) continue;
      const c = flood(white, p, lab2, ++comps); let touches = false;
      for (const q of c) { const qx = q % w, qy = (q / w) | 0; if (qx <= bx0 || qx >= bx1 || qy <= by0 || qy >= by1) { touches = true; break; } }
      if (touches) comps--;
    }
    labelGlyphs.last = { w: bx1 - bx0 + 1, h: by1 - by0 + 1, comps };
    // a label cut off by the screenshot's edge, or running past the area searched, cannot be counted
    if (y0 + by1 >= img.height - 1 || x0 + bx1 >= img.width - 1 || by1 >= h - 1 || bx1 >= w - 1) return 0;
    // a real label is a solid rounded block hanging off the icon's bottom-right corner (a dark pet filling the corner is neither)
    if (best.length < 0.35 * (bx1 - bx0 + 1) * (by1 - by0 + 1) || y0 + by1 < outer.y + 0.97 * os || x0 + bx1 < outer.x + 0.9 * os) return 0;
    // the label's own proportions must agree with the glyph count (width / height: Exclusive ~1.1, Huge ~1.6, Titanic ~2.0, Gargantuan ~2.4)
    const ratio = (bx1 - bx0 + 1) / (by1 - by0 + 1), n = comps / 2;
    const want = n === 2 ? [0.95, 1.4] : n === 3 ? [1.4, 1.85] : n === 4 ? [1.8, 2.25] : n === 5 ? [2.2, 2.8] : null;
    if (!want || comps % 2 || ratio < want[0] || ratio > want[1]) return 0;
    return n;
  }
  function crownTier(img, slot) {
    const pf = purpleFrac(img, slot), m = crownMask(img, slot), dT = crownDist(m, CROWN.titanic), dH = crownDist(m, CROWN.huge);
    // Huge only when clearly closer to the Huge crown (when unsure it counts as a normal pet and can be switched)
    // (a Huge crown that is clearly the coin cluster stays Huge even when purple glow from the icon spills beside it)
    const hugeLike = dH < 0.085 && dH < dT - 0.015;
    const lg = labelGlyphs(img, slot.outer);
    if (lg === 2) return { tier: 'exclusive', purple: pf, dTitanic: dT, dHuge: dH, glyphs: lg };
    if (lg === 3) return { tier: 'huge', purple: pf, dTitanic: dT, dHuge: dH, glyphs: lg };
    if (slot.tierHint && !hugeLike) return { tier: slot.tierHint, purple: pf, dTitanic: dT, dHuge: dH };
    const tier = (!hugeLike && (pf >= 0.0185 || (pf >= 0.012 && dT > 0.06))) ? 'gargantuan' : (dT > 0.055 && dH < 0.11 && dH < dT - 0.01) ? 'huge' : 'titanic';
    return { tier, purple: pf, dTitanic: dT, dHuge: dH };
  }

  function hueBins(rgb, n) {
    const b = new Float32Array(6); let tot = 0;
    for (let p = 0; p < n * n; p++) {
      const [h, s, v] = rgb2hsv(rgb[p * 3], rgb[p * 3 + 1], rgb[p * 3 + 2]); tot++;
      if (s > 0.22 && v > 0.4) b[Math.floor(h / 60) % 6]++;
    }
    let k = 0; for (const x of b) if (x / tot >= 0.06) k++;
    return k;
  }

  /* ---------- 10. shiny = silver frame (normal pets have a solid black frame) ---------- */
  function frameLuma(img, slot) {
    const r = slot.outer, m = r.size, side = [];
    for (const sd of ['L', 'R', 'T']) {
      const per = [];
      for (let t = 0.2; t <= 0.801; t += 0.04) {
        let mn = 255;   // darkest pixel of the thin outer band = the frame itself (even on 2px frames)
        for (let k = 0; k < 8; k++) {
          const d = (-0.03 + k * 0.01) * m;   // wide window: the box can be 1-2px off
          let x, y;
          if (sd === 'L') { x = r.x + d; y = r.y + t * m; } else if (sd === 'R') { x = r.x + m - 1 - d; y = r.y + t * m; } else { x = r.x + t * m; y = r.y + d; }
          x = Math.max(0, Math.min(img.width - 1, Math.round(x))); y = Math.max(0, Math.min(img.height - 1, Math.round(y)));
          const i = (y * img.width + x) * 4; mn = Math.min(mn, luma(img.data[i], img.data[i + 1], img.data[i + 2]));
        }
        per.push(mn);
      }
      per.sort((a, b) => a - b);
      side.push(per[Math.floor(per.length / 2)]);
    }
    // a cell against the screenshot's left edge has the trade window's black border where its left frame should be: judge it by the other two sides
    if (r.x < 0.5 * m && side[0] < 10) return (side[1] + side[2]) / 2;
    side.sort((a, b) => a - b);
    return side[1];   // median of left / right / top (the sheen can leave one side dark)
  }

  // A frame that is a uniform neutral grey on all three sides is a shiny's silver frame even when it is dimmed just under the usual
  // brightness cut (small / blurry screenshots). Colour bleed from a bright rainbow pet tints the frame, so it never passes.
  function frameIsGrey(img, slot, minLuma, maxSat) {
    const r = slot.outer, m = r.size, meds = [];
    for (const sd of ['L', 'R', 'T']) {
      const per = [], sat = [];
      for (let t = 0.2; t <= 0.801; t += 0.04) {
        let mn = 255, sp = 0;
        for (let k = 0; k < 8; k++) {
          const d = (-0.03 + k * 0.01) * m;
          let x, y;
          if (sd === 'L') { x = r.x + d; y = r.y + t * m; } else if (sd === 'R') { x = r.x + m - 1 - d; y = r.y + t * m; } else { x = r.x + t * m; y = r.y + d; }
          x = Math.max(0, Math.min(img.width - 1, Math.round(x))); y = Math.max(0, Math.min(img.height - 1, Math.round(y)));
          const i = (y * img.width + x) * 4, l = luma(img.data[i], img.data[i + 1], img.data[i + 2]);
          if (l < mn) { mn = l; sp = Math.max(img.data[i], img.data[i + 1], img.data[i + 2]) - Math.min(img.data[i], img.data[i + 1], img.data[i + 2]); }
        }
        per.push(mn); sat.push(sp);
      }
      per.sort((a, b) => a - b); sat.sort((a, b) => a - b);
      meds.push([per[Math.floor(per.length / 2)], sat[Math.floor(sat.length / 2)]]);
    }
    return Math.min(...meds.map((q) => q[0])) >= (minLuma || 70) && Math.max(...meds.map((q) => q[1])) <= (maxSat === undefined ? 1 : maxSat);
  }

  return {
    luma, frameIsGrey, findBackground, findComponents, findIconBox, findSlots, sampleArea, validMask,
    describe, ncc, identityScore, classifyVariant, newWhiteCount, chromaShift, colourStats, meanAbsDiff, DEFAULTS,
    prepareRef, analyseSlot, rescoreShape, refScore, decide, variantKey, MASK, MASKG, crownTier, labelGlyphs, frameLuma, refineBox, frameSides, snapBox, hasCrown, crownMask,
  };
});
