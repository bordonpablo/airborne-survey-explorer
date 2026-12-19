/* Engine of the "specialist's chain" page (chain_corrections*.html), shared by every campaign and language.
   build_chain_page.py inserts it into the page template. The template defines, before this script:
     D    : the data (columns as 16-bit grids, statistics, states per sensor), written by build_chain_page.py
     LANG : 'es' or 'en' (fixed texts of this file)
     CH   : the campaign content: step texts (CH.steps), state names, notes (see the templates)
   Nothing here is specific to one campaign: the number of steps comes from D.states. */
const L = {
  es: {
    locale: 'es', to: 'a', thousand: 'mil',
    changeAxis: 'cambio de cada punto (nT)', changeAxisBig: ': salida menos entrada',
    before: 'antes', after: 'después', relMedian: 'nT, relativo a la mediana',
    smallCorr: (p, r) => `La corrección típica (${p} nT) es chica frente al rango de colores (${r} nT): antes y después se ven casi iguales. Mira la corrección (derecha).`,
    bigCorr: (p, r) => `La corrección típica (${p} nT) es apreciable frente al rango de colores (${r} nT): antes y después se ven distintos.`,
    noData: m => `sin dato (más de ${m} m de una línea)`,
    sizeAxis: 'tamaño de la corrección (p95, nT, sin signo)', meanHead: 'cambio medio (con signo)',
    sizeCut: v => `tamaño ${v} nT (barra cortada)`, size: v => `tamaño ${v} nT`, meanChange: v => `cambio medio ${v} nT`,
    tip: (k, n, p, m, s) => `Paso ${k}: ${n}. p95 ${p} nT, media ${m} nT, desviación ${s} nT`,
    flowReal: 'ESTADO DE LOS DATOS (valores reales en nT, sin quitar nada; cada mapa con su propia escala)',
    flowCen: 'ESTADO DE LOS DATOS (nT relativos a la mediana de cada mapa; la mediana quitada figura bajo cada mapa; la escala se elige arriba)',
    median: 'mediana', medianOff: 'mediana quitada',
    example: (name, sens, p, m) => `<b>Ejemplo, paso 1 (${name.toLowerCase()}, ${sens}):</b> el 95 % de los puntos cambia menos de ${p} nT (tamaño), y en promedio el cambio es ${m} nT (con signo). Son dos cosas distintas: la primera dice cuánto se mueve el dato, la segunda hacia dónde se mueve en promedio.`,
    stepOf: (k, n, name) => `2. Paso ${k} de ${n}: ${name}`,
    columns: 'Columnas', kind: 'Tipo de corrección', theory: 'Ver la teoría de este paso en la presentación →',
    beforeT: 'Antes', afterT: 'Después', scale: 'escala', corrName: 'corrección',
    corrReal: r => `Corrección <span>(después − antes, sin quitar la mediana, ${r})</span>`,
    corrCen: v => `Corrección <span>(después − antes, ±${v} nT)</span>`,
    c0Real: m => `Valores reales, sin quitar nada. Mediana de este mapa: ${m} nT.`, c0Cen: m => `Mediana quitada: ${m} nT.`,
    plain: 'En simple', ownScale: 'Con escala propia no se comparan amplitudes con el mapa de la izquierda.', howRead: 'Cómo leerlo.',
    hist: 'Cada barra cuenta puntos con ese cambio. Zona sombreada: el 95 % de los puntos. Línea roja: la media.', constOff: v => ` Se quitó la constante de ${v} nT.`,
    scTitle: 'Dispersión: antes contra después',
    scCap: n => `Cada punto es una muestra (${n} al azar). En la diagonal roja no cambió; cuanto más pegada a ella, más chica la corrección.`,
    sP95: 'el 95 % de los puntos cambia menos que esto.', sMean: 'promedio con signo (puede dar ~0 aunque el cambio sea grande).', sStd: 'cuánto varía de un punto a otro.',
    lP95: 'p95', lMean: 'Media', lStd: 'Desviación',
    watch: 'A tener en cuenta', ours: 'En nuestro procesamiento (módulo 2)',
    tblHead: ['Paso', 'Entrada → salida', 'Media (nT)', 'Desv. (nT)', 'p95 (nT)', 'Tamaño (log)'],
    valHead: ['Estado (tras el paso)', 'Columna', 'Media', 'Mediana', 'Mínimo', 'Máximo', 'Desv.', 'Cambio de la media'],
    subtitle: (t, n) => `Campaña ${t} · de la lectura cruda al mapa final · ${n} mil puntos`,
    hover: 'Pasa el cursor sobre un mapa para leer el valor y la posición.'
  },
  en: {
    locale: 'en-US', to: 'to', thousand: 'thousand',
    changeAxis: 'change of each point (nT)', changeAxisBig: ': output minus input',
    before: 'before', after: 'after', relMedian: 'nT, relative to the median',
    smallCorr: (p, r) => `The typical correction (${p} nT) is small against the colour range (${r} nT): before and after look almost the same. Look at the correction (right).`,
    bigCorr: (p, r) => `The typical correction (${p} nT) is noticeable against the colour range (${r} nT): before and after look different.`,
    noData: m => `no data (more than ${m} m from a line)`,
    sizeAxis: 'size of the correction (p95, nT, unsigned)', meanHead: 'mean change (signed)',
    sizeCut: v => `size ${v} nT (bar cut)`, size: v => `size ${v} nT`, meanChange: v => `mean change ${v} nT`,
    tip: (k, n, p, m, s) => `Step ${k}: ${n}. p95 ${p} nT, mean ${m} nT, std ${s} nT`,
    flowReal: 'STATE OF THE DATA (real values in nT, nothing removed; each map with its own scale)',
    flowCen: 'STATE OF THE DATA (nT relative to the median of each map; the median removed is shown under each map; the scale is chosen above)',
    median: 'median', medianOff: 'median removed',
    example: (name, sens, p, m) => `<b>Example, step 1 (${name.toLowerCase()}, ${sens}):</b> 95 % of the points change by less than ${p} nT (size), and on average the change is ${m} nT (signed). They are two different things: the first says how much the data move, the second in which direction they move on average.`,
    stepOf: (k, n, name) => `2. Step ${k} of ${n}: ${name}`,
    columns: 'Columns', kind: 'Kind of correction', theory: 'See the theory of this step in the slides →',
    beforeT: 'Before', afterT: 'After', scale: 'scale', corrName: 'correction',
    corrReal: r => `Correction <span>(after − before, median not removed, ${r})</span>`,
    corrCen: v => `Correction <span>(after − before, ±${v} nT)</span>`,
    c0Real: m => `Real values, nothing removed. Median of this map: ${m} nT.`, c0Cen: m => `Median removed: ${m} nT.`,
    plain: 'In plain words', ownScale: 'With its own scale the amplitudes cannot be compared with the map on the left.', howRead: 'How to read it.',
    hist: 'Each bar counts the points with that change. Shaded area: 95 % of the points. Red line: the mean.', constOff: v => ` The constant of ${v} nT was removed.`,
    scTitle: 'Scatter: before against after',
    scCap: n => `Each dot is a sample (${n} at random). On the red diagonal nothing changed; the closer to it, the smaller the correction.`,
    sP95: '95 % of the points change by less than this.', sMean: 'signed average (can be ~0 even if the change is large).', sStd: 'how much it varies from point to point.',
    lP95: 'p95', lMean: 'Mean', lStd: 'Std',
    watch: 'Keep in mind', ours: 'In our processing (module 2)',
    tblHead: ['Step', 'Input → output', 'Mean (nT)', 'Std (nT)', 'p95 (nT)', 'Size (log)'],
    valHead: ['State (after the step)', 'Column', 'Mean', 'Median', 'Minimum', 'Maximum', 'Std', 'Change of the mean'],
    subtitle: (t, n) => `Campaign ${t} · from the raw reading to the final map · ${n} thousand points`,
    hover: 'Move the cursor over a map to read the value and the position.'
  }
}[LANG];

const NX = D.nx, NY = D.ny, N = NX * NY;
const NSTEP = D.states['1'].length - 1;          // number of corrections of this chain
const FINAL = D.states['1'][NSTEP];               // column of the final map
const fmt = (x, d = 1) => x.toLocaleString(L.locale, {minimumFractionDigits: d, maximumFractionDigits: d});
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html !== undefined) e.innerHTML = html; return e; };
const $ = id => document.getElementById(id);

/* ---------- data ---------- */
function decode(c) {
  const bin = atob(c.data), u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  const q = new Int16Array(u8.buffer), out = new Float64Array(N);
  for (let i = 0; i < N; i++) out[i] = q[i] === -32768 ? NaN : q[i] * c.scale + c.centre;
  return out;
}
const FULL = {}, CEN = {};
for (const k in D.columns) {
  FULL[k] = decode(D.columns[k]);
  CEN[k] = FULL[k].map(v => v - D.columns[k].centre);
}
const _srt = new WeakMap();
function sorted(arr) {
  if (!_srt.has(arr)) { const f = []; for (let i = 0; i < arr.length; i++) if (arr[i] === arr[i]) f.push(arr[i]); _srt.set(arr, Float64Array.from(f).sort()); }
  return _srt.get(arr);
}
const pct = (arr, p) => { const s = sorted(arr); return s[Math.min(s.length - 1, Math.floor(p / 100 * s.length))]; };
const median = arr => pct(arr, 50);
const diff = (a, b) => a.map((v, i) => v - b[i]);
function center(arr) { const m = median(arr); return arr.map(v => v - m); }
function symLimit(arr) { return Math.max(pct(arr.map(Math.abs), 98), 0.01); }

const STATES = s => D.states[String(s)];
const _corr = {};
function corr(s, k) {
  const key = s + '_' + k;
  if (!_corr[key]) { const st = STATES(s); _corr[key] = center(diff(FULL[st[k + 1]], FULL[st[k]])); }
  return _corr[key];
}
const FIELD_V = symLimit(CEN[FINAL]);
let _gr = null;
function fullRange() {
  if (!_gr) { let lo = Infinity, hi = -Infinity; for (const k in CEN) { const s = sorted(CEN[k]); lo = Math.min(lo, s[0]); hi = Math.max(hi, s[s.length - 1]); } _gr = [lo, hi]; }
  return _gr;
}
function scaleFor(arr) {
  if (state.stScale === 'full') return fullRange();
  if (state.stScale === 'own' || state.stScale === 'real') return [pct(arr, 2), pct(arr, 98)];
  return [-FIELD_V, FIELD_V];
}
const rngTxt = r => `${fmt(r[0], 0)} ${L.to} ${fmt(r[1], 0)} nT`;

/* ---------- nice ticks ---------- */
function niceTicks(lo, hi, n = 5) {
  const raw = (hi - lo) / Math.max(1, n - 1), mag = Math.pow(10, Math.floor(Math.log10(raw))), nm = raw / mag;
  const step = (nm < 1.5 ? 1 : nm < 3 ? 2 : nm < 7 ? 5 : 10) * mag, t = [];
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) t.push(Math.abs(v) < step * 1e-6 ? 0 : v);
  return {ticks: t, step};
}
const tickFmt = (v, step) => Math.abs(v) >= 10000 ? String(Math.round(v)) : fmt(Math.round(v * 1e6) / 1e6 || 0, step >= 1 ? 0 : Math.min(3, Math.ceil(-Math.log10(step) - 1e-9)));

/* ---------- SVG plots ---------- */
function histSVG(h, st, W, H, big) {
  const m = {l: 8, r: 8, t: 8, b: big ? 40 : 34}, iw = W - m.l - m.r, ih = H - m.t - m.b, fs = big ? 11 : 9.5;
  const x = v => m.l + (v - h.lo) / (h.hi - h.lo) * iw, mx = Math.max(...h.counts), bw = iw / h.counts.length;
  const a = Math.max(-st.p95, h.lo), b = Math.min(st.p95, h.hi);
  let s = `<svg class="plot" viewBox="0 0 ${W} ${H}" role="img">`;
  s += `<rect x="${x(a)}" y="${m.t}" width="${Math.max(0, x(b) - x(a))}" height="${ih}" fill="#33506b" opacity=".12"/>`;
  h.counts.forEach((c, i) => { const bh = c / mx * ih; s += `<rect x="${m.l + i * bw + .3}" y="${m.t + ih - bh}" width="${Math.max(.5, bw - .6)}" height="${bh}" fill="#33506b" opacity=".85"/>`; });
  s += `<line x1="${m.l}" y1="${m.t + ih}" x2="${m.l + iw}" y2="${m.t + ih}" stroke="#8a949d" stroke-width=".8"/>`;
  s += `<line x1="${x(0)}" y1="${m.t}" x2="${x(0)}" y2="${m.t + ih}" stroke="#8a949d" stroke-width=".6"/>`;
  if (st.mean >= h.lo && st.mean <= h.hi) s += `<line x1="${x(st.mean)}" y1="${m.t}" x2="${x(st.mean)}" y2="${m.t + ih}" stroke="#c0392b" stroke-width="1.2" stroke-dasharray="3 2"/>`;
  const nt = niceTicks(h.lo, h.hi, big ? 7 : 4);
  nt.ticks.forEach(v => { s += `<line x1="${x(v)}" y1="${m.t + ih}" x2="${x(v)}" y2="${m.t + ih + 3}" stroke="#8a949d" stroke-width=".8"/><text x="${x(v)}" y="${m.t + ih + 3 + fs + 1}" font-size="${fs}" text-anchor="middle">${tickFmt(v, nt.step)}</text>`; });
  s += `<text x="${m.l + iw / 2}" y="${H - 3}" font-size="${fs}" text-anchor="middle">${L.changeAxis}${big ? L.changeAxisBig : ''}</text>`;
  return s + '</svg>';
}
function scatterSVG(xs, ys, W, H, lxn, lyn) {
  const m = {l: 46, r: 10, t: 10, b: 42}, iw = W - m.l - m.r, ih = H - m.t - m.b, fs = 11;
  const all = Float64Array.from(xs.concat(ys)).sort(), lo0 = all[Math.floor(all.length * .005)], hi0 = all[Math.floor(all.length * .995)];
  const pad = (hi0 - lo0) * .04, lo = lo0 - pad, hi = hi0 + pad;
  const X = v => m.l + (v - lo) / (hi - lo) * iw, Y = v => m.t + ih - (v - lo) / (hi - lo) * ih;
  let s = `<svg class="plot" viewBox="0 0 ${W} ${H}" role="img">`;
  const nt = niceTicks(lo, hi, 6);
  nt.ticks.forEach(v => {
    s += `<line x1="${X(v)}" y1="${m.t}" x2="${X(v)}" y2="${m.t + ih}" stroke="#eceff2"/><line x1="${m.l}" y1="${Y(v)}" x2="${m.l + iw}" y2="${Y(v)}" stroke="#eceff2"/>`;
    s += `<text x="${X(v)}" y="${m.t + ih + 15}" font-size="${fs}" text-anchor="middle">${tickFmt(v, nt.step)}</text><text x="${m.l - 6}" y="${Y(v) + 4}" font-size="${fs}" text-anchor="end">${tickFmt(v, nt.step)}</text>`;
  });
  s += `<rect x="${m.l}" y="${m.t}" width="${iw}" height="${ih}" fill="none" stroke="#8a949d" stroke-width=".8"/>`;
  s += `<line x1="${X(lo)}" y1="${Y(lo)}" x2="${X(hi)}" y2="${Y(hi)}" stroke="#c0392b" stroke-width="1" stroke-dasharray="4 3"/>`;
  for (let i = 0; i < xs.length; i++) { if (xs[i] < lo || xs[i] > hi || ys[i] < lo || ys[i] > hi) continue; s += `<circle cx="${X(xs[i]).toFixed(1)}" cy="${Y(ys[i]).toFixed(1)}" r="1.5" fill="#33506b" opacity=".35"/>`; }
  s += `<text x="${m.l + iw / 2}" y="${H - 6}" font-size="${fs}" text-anchor="middle">${L.before}: ${lxn} (${L.relMedian})</text>`;
  s += `<text transform="translate(12 ${m.t + ih / 2}) rotate(-90)" font-size="${fs}" text-anchor="middle">${L.after}: ${lyn} (nT)</text>`;
  return s + '</svg>';
}

/* ---------- steps ---------- */
const STEPS = CH.steps;
if (STEPS.length !== NSTEP) console.warn(`The template describes ${STEPS.length} steps, the data have ${NSTEP}`);
function ratioText(k) {
  const p = statOf(k).p95, r = p / FIELD_V;
  return r < 0.1 ? L.smallCorr(fmt(p, 1), fmt(2 * FIELD_V, 0)) : L.bigCorr(fmt(p, 1), fmt(2 * FIELD_V, 0));
}

/* ---------- state ---------- */
const state = {sensor: 1, step: 0, stScale: 'real', coScale: 'own'};
const statOf = k => D.stats[state.sensor + '_' + k];

/* ---------- map widget ---------- */
const LUT_CSS = dir => `linear-gradient(${dir},` + [0, 32, 64, 96, 128, 160, 192, 224, 255].map(i => { const c = D.lut[i]; return `rgb(${c[0]},${c[1]},${c[2]}) ${Math.round(i / 255 * 100)}%`; }).join(',') + ')';
function paint(cv, arr, vmin, vmax) {
  cv.width = NX; cv.height = NY;
  const ctx = cv.getContext('2d'), img = ctx.createImageData(NX, NY), d = img.data, span = (vmax - vmin) || 1;
  for (let r = 0; r < NY; r++) {
    const gr = NY - 1 - r;
    for (let c = 0; c < NX; c++) {
      const v = arr[gr * NX + c], o = (r * NX + c) * 4;
      if (v !== v) continue;
      let t = (v - vmin) / span; t = t < 0 ? 0 : t > 1 ? 1 : t;
      const l = D.lut[Math.round(t * 255)];
      d[o] = l[0]; d[o + 1] = l[1]; d[o + 2] = l[2]; d[o + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
}
function makeMap(parent, opts = {}) {
  parent.innerHTML = '';
  const body = el('div', 'mapbody'), cv = document.createElement('canvas');
  const cb = el('div', 'cbar'), u = el('div', 'u', 'nT'), row = el('div', 'row'), g = el('div', 'g'), lab = el('div', 'l');
  g.style.background = LUT_CSS('to top'); row.append(g, lab); cb.append(u, row); body.append(cv);
  const hbar = el('div', 'hbar'), hlab = el('div', 'hlab', '');
  hbar.style.background = LUT_CSS('to right');
  if (!opts.thumb) body.append(cb);
  else { body.style.display = 'block'; cv.style.width = '100%'; }
  parent.append(body);
  if (opts.thumb) parent.append(hbar, hlab);
  const m = {cv, arr: null, name: '', set(arr, vmin, vmax, name) {
    m.arr = arr; m.name = name || '';
    paint(cv, arr, vmin, vmax);
    if (opts.thumb) {
      const dec = (vmax - vmin) < 10 ? 1 : 0, fv = v => Math.abs(v) >= 10000 ? String(Math.round(v)) : fmt(Math.round(v * 10 ** dec) / 10 ** dec || 0, dec);
      const tk = [vmin, vmax]; if (vmin < 0 && vmax > 0 && -vmin / (vmax - vmin) > .25 && vmax / (vmax - vmin) > .25) tk.splice(1, 0, 0);
      hlab.innerHTML = tk.map(v => { const q = (v - vmin) / (vmax - vmin) * 100; return `<span style="left:${q}%;transform:translateX(-${q}%)">${fv(v)}</span>`; }).join('');
      return;
    }
    const nt = niceTicks(vmin, vmax, 6);
    lab.innerHTML = nt.ticks.map(v => `<span style="bottom:${(v - vmin) / (vmax - vmin) * 100}%">${tickFmt(v, nt.step)}</span>`).join('');
  }};
  if (!opts.thumb) {
    cv.addEventListener('mousemove', e => {
      if (!m.arr) return;
      const r = cv.getBoundingClientRect();
      const c = Math.min(NX - 1, Math.max(0, Math.floor((e.clientX - r.left) / r.width * NX)));
      const row = Math.min(NY - 1, Math.max(0, Math.floor((e.clientY - r.top) / r.height * NY)));
      const v = m.arr[(NY - 1 - row) * NX + c];
      const E = D.extent[0] + (c + .5) * D.cell, Nn = D.extent[2] + (NY - 1 - row + .5) * D.cell;
      $('readout').textContent = (v === v ? `${m.name}: ${fmt(v, 2)} nT` : `${m.name}: ${L.noData(D.max_fill)}`) + `   |   E ${fmt(E, 0)}  N ${fmt(Nn, 0)}`;
    });
  }
  return m;
}

/* ---------- section 1: flow ---------- */
const stateThumbs = [];
function buildChain() {
  const S = $('states'), n = NSTEP + 1;
  S.style.setProperty('--ncol', n <= 8 ? n : Math.ceil(n / 2));     // more than 8 states: two rows
  for (let i = 0; i < n; i++) {
    const c = el('div', 'snode'), t = el('div', 'thumb'), nm = el('div', 'nm', CH.stateNames[i]), col = el('div', 'col', '');
    const holder = el('div'); t.append(holder);
    c.append(t, nm, col);
    let arr = null;
    if (i < NSTEP) { arr = el('div', 'arr', `<b>${i + 1}</b><i>→</i>`); c.append(arr); }
    S.append(c);
    t.onclick = () => select(i === 0 ? 0 : i - 1);
    stateThumbs.push({m: makeMap(holder, {thumb: true}), col, arr});
  }
  $('chainPlot').addEventListener('click', e => { const g = e.target.closest('[data-k]'); if (g) select(+g.dataset.k); });
}
const barPct = p => Math.max(3, Math.min(100, (Math.log10(Math.max(p, 0.1)) + 1) / (Math.log10(20) + 1) * 100));
function chainSVG() {
  const KC = {sys: '#5b8f6f', mid: '#8a949d', free: '#c39a45'};
  const W = 1132, rowH = 44, top = 24, left = 270, right = 250, bw = W - left - right, H = top + NSTEP * rowH + 34;
  const ks = [...Array(NSTEP).keys()], p = ks.map(k => statOf(k).p95), rest = p.filter((v, k) => k !== D.igrf_step), cap = Math.max(...rest) * 1.1;
  const nt = niceTicks(0, cap, 6), X = v => left + Math.min(v, cap) / cap * bw;
  let s = `<svg class="plot" viewBox="0 0 ${W} ${H}" role="img">`;
  nt.ticks.filter(v => v >= 0 && v <= cap).forEach(v => { s += `<line x1="${X(v)}" y1="${top - 6}" x2="${X(v)}" y2="${top + NSTEP * rowH}" stroke="#eceff2"/><text x="${X(v)}" y="${top + NSTEP * rowH + 16}" font-size="11" text-anchor="middle">${tickFmt(v, nt.step)}</text>`; });
  s += `<text x="${left + bw / 2}" y="${H - 2}" font-size="11" text-anchor="middle">${L.sizeAxis}</text>`;
  s += `<text x="${W - right + 60}" y="12" font-size="11" fill="#5a6672">${L.meanHead}</text>`;
  for (const k of ks) {
    const y = top + k * rowH, st = statOf(k), cut = p[k] > cap, bx = X(p[k]);
    if (k === state.step) s += `<rect x="0" y="${y}" width="${W}" height="${rowH}" fill="#e8edf2" opacity=".7"/>`;
    s += `<text x="${left - 12}" y="${y + rowH / 2 + 5}" font-size="13" font-weight="600" text-anchor="end" style="fill:#1f2328">${k + 1}. ${STEPS[k].name}</text>`;
    s += `<rect x="${left}" y="${y + 9}" width="${Math.max(2, bx - left)}" height="${rowH - 18}" fill="${KC[STEPS[k].kind[0]]}"/>`;
    if (cut) s += `<rect x="${bx - 26}" y="${y + 5}" width="7" height="${rowH - 10}" fill="#fff"/><rect x="${bx - 14}" y="${y + 5}" width="7" height="${rowH - 10}" fill="#fff"/>`;
    s += cut ? `<text x="${bx - 40}" y="${y + rowH / 2 + 5}" font-size="13" font-weight="600" text-anchor="end" style="fill:#fff">${L.sizeCut(fmt(st.p95, 1))}</text>`
             : `<text x="${bx + 10}" y="${y + rowH / 2 + 5}" font-size="13" font-weight="600" style="fill:#1f2328">${L.size(fmt(st.p95, st.p95 < 10 ? 2 : (st.p95 < 1000 ? 1 : 0)))}</text>`;
    s += `<text x="${W - right + 60}" y="${y + rowH / 2 + 5}" font-size="12">${L.meanChange((st.mean > 0 ? '+' : '') + fmt(st.mean, st.mean > 1000 || st.mean < -1000 ? 0 : 2))}</text>`;
    s += `<rect data-k="${k}" x="0" y="${y}" width="${W}" height="${rowH}" fill="transparent"><title>${L.tip(k + 1, STEPS[k].name, fmt(st.p95, 2), fmt(st.mean, 2), fmt(st.std, 2))}</title></rect>`;
  }
  return s + '</svg>';
}
function refreshChain() {
  const st = STATES(state.sensor);
  const real = state.stScale === 'real';
  $('flowhead').textContent = real ? L.flowReal : L.flowCen;
  stateThumbs.forEach((s, i) => {
    const A = real ? FULL[st[i]] : CEN[st[i]], r = scaleFor(A);
    s.m.set(A, r[0], r[1], st[i]);
    s.col.innerHTML = `${st[i]}<br>${real ? L.median : L.medianOff}: ${fmt(Math.round(median(FULL[st[i]])) || 0, 0)} nT`;
    if (s.arr) s.arr.classList.toggle('sel', i === state.step);
  });
  $('chainPlot').innerHTML = chainSVG();
  const e0 = statOf(0); $('chainEx').innerHTML = L.example(STEPS[0].name, state.sensor === 1 ? 'Mag1' : 'Mag2', fmt(e0.p95, 2), fmt(e0.mean, 2));
}

/* ---------- section 2: detail ---------- */
let dm0, dm1, dm2;
function refreshDetail() {
  const k = state.step, s = state.sensor, st = STATES(s), S = STEPS[k], stt = statOf(k);
  $('detTitle').textContent = L.stepOf(k + 1, NSTEP, S.name);
  $('stepper').innerHTML = STEPS.map((x, i) => `<button class="stp${i === k ? ' on' : ''}" data-k="${i}"><b>${i + 1}</b> ${x.short}</button>`).join('');
  $('detSub').innerHTML = `${L.columns}: <span class="mono">${st[k]}</span> → <span class="mono">${st[k + 1]}</span>`;
  $('detKind').innerHTML = `<span class="kind ${S.kind[0]}">${L.kind}: ${S.kind[1]}</span>`;
  $('theoryLink').innerHTML = S.slide ? `<a href="${CH.deck}#${S.slide}" target="_blank">${L.theory}</a>` : '';
  $('sizeLine').innerHTML = S.size();
  const own = state.stScale === 'own';
  const real = state.stScale === 'real';
  const a0 = real ? FULL[st[k]] : CEN[st[k]], a1 = real ? FULL[st[k + 1]] : CEN[st[k + 1]], ac = real ? diff(FULL[st[k + 1]], FULL[st[k]]) : corr(s, k);
  const r0 = scaleFor(a0), r1 = scaleFor(a1);
  let c0, c1;
  if (real) { const m = median(ac); c0 = state.coScale === 'own' ? [pct(ac, 2), pct(ac, 98)] : [m - parseFloat(state.coScale), m + parseFloat(state.coScale)]; c1 = c0[1]; c0 = c0[0]; }
  else { const vc = state.coScale === 'own' ? symLimit(ac) : parseFloat(state.coScale); c0 = -vc; c1 = vc; }
  dm0.set(a0, r0[0], r0[1], st[k]); dm1.set(a1, r1[0], r1[1], st[k + 1]); dm2.set(ac, c0, c1, L.corrName);
  $('t0').innerHTML = `${L.beforeT} <span>(${L.scale} ${rngTxt(r0)})</span>`;
  $('t1').innerHTML = `${L.afterT} <span>(${L.scale} ${rngTxt(r1)})</span>`;
  $('t2').innerHTML = real ? L.corrReal(rngTxt([c0, c1])) : L.corrCen(fmt(c1, c1 < 10 ? 2 : 1));
  $('c0').innerHTML = real ? L.c0Real(fmt(median(FULL[st[k]]), 0)) : L.c0Cen(fmt(Math.round(median(FULL[st[k]])) || 0, 0));
  $('plainBox').innerHTML = S.plain ? `<div class="note" style="margin-top:10px"><h3>${L.plain}</h3>${S.plain}</div>` : '';
  $('c1').innerHTML = (own || real) ? L.ownScale : ratioText(k);
  $('c2').innerHTML = `<b>${L.howRead}</b> ${S.readCorr}`;
  const cons = stt.constant !== null;
  $('histBig').innerHTML = histSVG(stt.hist, stt, 360, 250, true);
  $('ch').innerHTML = L.hist + (cons ? L.constOff(fmt(Math.abs(stt.constant), 0)) : '');
  $('scTitle').innerHTML = L.scTitle;
  $('scBig').innerHTML = scatterSVG(D.scatter[st[k]], D.scatter[st[k + 1]], 360, 290, st[k], st[k + 1]);
  $('cs').innerHTML = L.scCap(D.scatter_n.toLocaleString(L.locale));
  $('statlist').innerHTML =
    `<li><span class="big">${fmt(stt.p95, 2)} nT</span><b>${L.lP95}:</b> ${L.sP95}</li>` +
    `<li><span class="big">${fmt(stt.mean, 2)} nT</span><b>${L.lMean}:</b> ${L.sMean}</li>` +
    `<li><span class="big">${fmt(stt.std, 2)} nT</span><b>${L.lStd}:</b> ${L.sStd}</li>`;
  $('watchBox').innerHTML = `<div class="note"><h3>${L.watch}</h3><p>${S.watch}</p></div>`;
  $('oursBox').innerHTML = S.ours ? `<div class="note"><h3>${L.ours}</h3><p>${S.ours}</p></div>` : '';
}
function select(k) { state.step = k; refreshChain(); refreshDetail(); refreshTable(); $('paso').scrollIntoView({behavior: 'smooth'}); }

/* ---------- section 3: tables ---------- */
function refreshTable() {
  const st = STATES(state.sensor), H = L.tblHead;
  let h = `<tr><th>${H[0]}</th><th>${H[1]}</th><th class="n">${H[2]}</th><th class="n">${H[3]}</th><th class="n">${H[4]}</th><th style="width:22%">${H[5]}</th></tr>`;
  STEPS.forEach((S, k) => {
    const x = statOf(k);
    h += `<tr class="row" data-k="${k}"${k === state.step ? ' style="background:#f3f5f7"' : ''}><td>${k + 1}. ${S.name}</td><td class="mono">${st[k]} → ${st[k + 1]}</td><td class="n">${fmt(x.mean, 2)}</td><td class="n">${fmt(x.std, 2)}</td><td class="n"><b>${fmt(x.p95, 2)}</b></td><td><div class="bar"><i style="width:${barPct(x.p95)}%"></i></div></td></tr>`;
  });
  const t = $('tbl'); t.innerHTML = h;
  t.querySelectorAll('tr.row').forEach(r => r.onclick = () => select(+r.dataset.k));
  $('tblNote').innerHTML = CH.tblNote(fmt(Math.abs(D.stats[state.sensor + '_' + D.igrf_step].constant), 0));
}
function refreshValues() {
  const st = STATES(state.sensor), H = L.valHead;
  $('valN').textContent = D.n_common.toLocaleString(L.locale);
  let h = `<tr><th>${H[0]}</th><th>${H[1]}</th>` + H.slice(2).map(x => `<th class="n">${x}</th>`).join('') + '</tr>';
  st.forEach((c, i) => {
    const x = D.colstats[c], pr = i ? D.colstats[st[i - 1]] : null, dm = pr ? x.mean - pr.mean : null;
    h += `<tr><td>${i}. ${CH.stateNames[i]}</td><td class="mono">${c}</td><td class="n">${fmt(x.mean, 2)}</td><td class="n">${fmt(x.median, 2)}</td><td class="n">${fmt(x.min, 1)}</td><td class="n">${fmt(x.max, 1)}</td><td class="n">${fmt(x.std, 2)}</td><td class="n">${dm === null ? '' : (dm > 0 ? '+' : '') + fmt(dm, 2)}</td></tr>`;
  });
  $('tblv').innerHTML = h;
  $('valNote').innerHTML = CH.valNote;
}

/* ---------- wiring ---------- */
function seg(id, key, after) {
  document.querySelectorAll('#' + id + ' button').forEach(b => b.onclick = () => {
    document.querySelectorAll('#' + id + ' button').forEach(x => x.classList.toggle('on', x === b));
    state[key] = key === 'sensor' ? +b.dataset.s : b.dataset.v; after();
  });
}
function refreshAll() { refreshChain(); refreshDetail(); refreshTable(); refreshValues(); }
function init() {
  $('subtitle').textContent = L.subtitle(D.title, (D.n_points / 1000).toFixed(0));
  $('readout').textContent = L.hover;
  document.querySelectorAll('.cellTxt').forEach(e => e.textContent = D.cell);
  document.querySelectorAll('.fillTxt').forEach(e => e.textContent = D.max_fill);
  document.querySelectorAll('.nCols').forEach(e => e.textContent = D.n_cols);
  document.querySelectorAll('.fieldV').forEach(e => e.textContent = fmt(FIELD_V, 0));
  document.querySelectorAll('.nPts').forEach(e => e.textContent = D.n_points.toLocaleString(L.locale));
  buildChain();
  dm0 = makeMap($('m0')); dm1 = makeMap($('m1')); dm2 = makeMap($('m2'));
  seg('sensorSeg', 'sensor', refreshAll); ['stSeg', 'stSeg2'].forEach(id => document.querySelectorAll('#' + id + ' button').forEach(b => b.onclick = () => {
    state.stScale = b.dataset.v;
    ['stSeg', 'stSeg2'].forEach(i2 => document.querySelectorAll('#' + i2 + ' button').forEach(x => x.classList.toggle('on', x.dataset.v === state.stScale)));
    refreshChain(); refreshDetail();
  }));
  seg('coSeg', 'coScale', refreshDetail);
  $('stepper').addEventListener('click', e => { const b = e.target.closest('[data-k]'); if (b) select(+b.dataset.k); });
  refreshAll();
}
init();
