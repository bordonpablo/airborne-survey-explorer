"""
Copy the theory slides and the specialist's results pages into one folder (and a .zip) to send to students,
each one as HTML (interactive) and as PDF (static, opens anywhere).

Every page is a single self-contained HTML file (figures and data are inside it, nothing is loaded from the
internet), so the folder works offline in any browser. The only change made to the HTML copies is the relative
links between the pages, which are rewritten for the folder layout:

    material_especialista/
        00_LEEME_README.html        index, Spanish and English
        teoria/                     theory slides (magnetics es/en, radiometry es)
        nisleg/                     specialist's Nisleg 2022 results (magnetics es/en, radiometry es)
        mandalgobi/                 specialist's Mandalgobi 2019 results (RT and PMC, es/en)

How the PDF is made. Many viewers (Google Drive, Teams, Moodle, e-mail previews) do not run the pages' scripts,
so the maps and the slides do not show there. For each page a temporary copy gets a "print mode" script, and
Edge (or Chrome) in headless mode prints it to PDF:
    slides        : every slide on its own page (normally only one is visible at a time);
    results pages : every step of the chain one after the other (normally one step is shown and the others are
                    opened with a click), sensor Mag1 and "real values" scale (the page's defaults);
                    radiometry: potassium, uranium and thorium one after the other;
                    scatter dots are drawn into one image, other semi-transparent marks get their solid colour over
                    white (thousands of vector dots make the PDF heavy);
    links         : a PDF cannot open another file reliably, so each link becomes plain text naming the PDF
                    to look at (and the slide number, for the links to the theory).

Pages that do not exist yet are skipped with a message. Regenerate the pages first if needed:
    python src/reference_specialist/results_pages/build_chain_page.py Nisleg_2022
    python src/reference_specialist/results_pages/build_chain_page.py Mandalgobi_2019

Usage (from the repository root):
    python src/reference_specialist/student_export/export_student_folder.py
    python src/reference_specialist/student_export/export_student_folder.py --no-pdf
    python src/reference_specialist/student_export/export_student_folder.py --out "D:/somewhere/material_especialista"

Default output: outputs/material_especialista/ (outputs/ is not tracked in git) and outputs/material_especialista.zip
"""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = 'src/reference_specialist/theory/'
NIS = 'runs/Nisleg_2022/reference_specialist/'
MAN = 'runs/Mandalgobi_2019/reference_specialist/'

# (source path from the repo root, subfolder in the export, kind of page for the print mode)
FILES = [
    (SRC + 'theory_deck.html', 'teoria', 'deck'),
    (SRC + 'theory_deck_en.html', 'teoria', 'deck'),
    (SRC + 'radiometry_theory_deck.html', 'teoria', 'deck'),
    (NIS + 'chain_corrections.html', 'nisleg', 'chain'),
    (NIS + 'chain_corrections_en.html', 'nisleg', 'chain'),
    (NIS + 'chain_corrections_radiometrics.html', 'nisleg', 'radio'),
    (MAN + 'chain_corrections_RT.html', 'mandalgobi', 'chain'),
    (MAN + 'chain_corrections_RT_en.html', 'mandalgobi', 'chain'),
    (MAN + 'chain_corrections_PMC.html', 'mandalgobi', 'chain'),
    (MAN + 'chain_corrections_PMC_en.html', 'mandalgobi', 'chain'),
]

# Relative links as written in the repo -> as they must be inside the export
LINKS = [
    ('../../../runs/Nisleg_2022/reference_specialist/', '../nisleg/'),        # theory slides -> results
    ('../../../runs/Mandalgobi_2019/reference_specialist/', '../mandalgobi/'),
    ('../../../src/reference_specialist/theory/', '../teoria/'),              # results -> theory slides
]

BROWSERS = [
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/microsoft-edge',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
]

# ---------------------------------------------------------------- print mode (injected in a temporary copy)

PRINT_CSS_COMMON = """
*{-webkit-print-color-adjust:exact!important;print-color-adjust:exact!important}
.pr-link{font-weight:600}
"""

PRINT_CSS_DECK = PRINT_CSS_COMMON + """
@page{size:1280px 720px;margin:0}
html,body{height:auto!important;overflow:visible!important;background:#fff!important}
#wrap{position:static!important;display:block!important}
#stage{transform:none!important;height:auto!important;width:1280px!important}
.slide{display:flex!important;position:relative!important;inset:auto!important;width:1280px;height:720px;
       break-after:page;page-break-after:always;border:none!important;overflow:hidden}
#bar{display:none!important}
"""

PRINT_CSS_PAGE = PRINT_CSS_COMMON + """
@page{size:1500px 1060px;margin:28px}
header.top,.seg,.ctrl,.stepper,.readout,#theoryLink:empty{display:none!important}
section{break-before:page;page-break-before:always}
section.first{break-before:auto;page-break-before:auto}
.maps,.mapbox,.note,.snode,.states,tr,.two>div,figure{break-inside:avoid;page-break-inside:avoid}
.mapbody img.pc{min-width:0;height:auto;display:block;align-self:flex-start;width:calc(100% - 58px)}
.snode img.pc,.tn img.pc{display:block;width:100%;height:auto}
.pr-note{border:1px solid #c9ced3;background:#f3f5f7;padding:8px 14px;font-size:13px;margin:8px 0 14px}
main{zoom:.84}
.pr-el{font-size:22px;margin:0 0 6px;padding:6px 0;border-bottom:2px solid #33506b}
"""

# Shared by every page: turn links to other files into text naming the PDF (and the slide, for the theory)
PRINT_JS_LINKS = r"""
(function () {
  const ES = (document.documentElement.lang || 'es').startsWith('es');
  const NUMS = window.__DECK_NUMS || {};
  document.querySelectorAll('details').forEach(d => d.open = true);
  // Scatter plots: thousands of dots as vector paths weigh ~0.4 MB per page; draw them into one image (3x)
  document.querySelectorAll('svg').forEach(svg => {
    const cs = svg.querySelectorAll('circle'), vb = svg.viewBox && svg.viewBox.baseVal;
    if (cs.length < 200 || !vb || !vb.width) return;
    const k = 3, cv = document.createElement('canvas'); cv.width = vb.width * k; cv.height = vb.height * k;
    const g = cv.getContext('2d'); g.scale(k, k);
    cs.forEach(c => {
      g.globalAlpha = c.hasAttribute('opacity') ? +c.getAttribute('opacity') : 1; g.fillStyle = c.getAttribute('fill') || '#000';
      g.beginPath(); g.arc(+c.getAttribute('cx'), +c.getAttribute('cy'), +c.getAttribute('r'), 0, 2 * Math.PI); g.fill();
    });
    const im = document.createElementNS('http://www.w3.org/2000/svg', 'image');
    [['x', vb.x], ['y', vb.y], ['width', vb.width], ['height', vb.height]].forEach(([n, v]) => im.setAttribute(n, v));
    im.setAttribute('href', cv.toDataURL('image/png'));
    cs[0].parentNode.insertBefore(im, cs[0]); cs.forEach(c => c.remove());
  });
  // Semi-transparent SVG marks (thousands of scatter dots) become one PDF object each: give them the solid colour
  // they have over a white background instead.
  document.querySelectorAll('svg [opacity]').forEach(e => {
    const a = parseFloat(e.getAttribute('opacity')), f = e.getAttribute('fill') || '';
    const m = /^#([0-9a-f]{6})$/i.exec(f);
    if (!m || !(a >= 0 && a < 1)) return;
    const c = [0, 2, 4].map(i => Math.round(255 - (255 - parseInt(m[1].substr(i, 2), 16)) * a));
    e.setAttribute('fill', '#' + c.map(v => v.toString(16).padStart(2, '0')).join('')); e.removeAttribute('opacity');
  });
  document.querySelectorAll('a[href]').forEach(a => {
    const h = a.getAttribute('href');
    if (!/\.html/.test(h)) return;
    const [file, hash] = h.split('#'), name = file.split('/').pop(), pdf = name.replace(/\.html$/, '.pdf');
    let ref = pdf;
    if (hash && NUMS[name]) {
      const n = /^s\d+$/.test(hash) ? +hash.slice(1) : NUMS[name][hash];
      if (n) ref += ES ? `, diapositiva ${n}` : `, slide ${n}`;
    }
    const s = document.createElement('span');
    s.className = 'pr-link';
    s.textContent = a.textContent.replace(/\s*→\s*$/, '') + ` (${ref})`;
    a.replaceWith(s);
  });
})();
"""

PRINT_JS_SNAP = r"""
function __snap(sec) {
  const c = sec.cloneNode(true), a = sec.querySelectorAll('canvas'), b = c.querySelectorAll('canvas');
  b.forEach((cv, i) => { const im = new Image(); im.src = a[i].toDataURL('image/png'); im.className = 'pc'; im.style.cssText = a[i].style.cssText; cv.replaceWith(im); });
  c.querySelectorAll('[id]').forEach(e => e.removeAttribute('id')); c.removeAttribute('id');
  return c;
}
function __note(html) {
  const p = document.createElement('div'); p.className = 'pr-note'; p.innerHTML = html;
  const sub = document.getElementById('subtitle'); sub.parentNode.insertBefore(p, sub.nextSibling);
}
"""

# Magnetic results pages (chain_page_engine.js): one copy of the step section per step
PRINT_JS_CHAIN = PRINT_JS_SNAP + r"""
(function () {
  const ES = (document.documentElement.lang || 'es').startsWith('es');
  const paso = document.getElementById('paso');
  for (let k = 0; k < STEPS.length; k++) {
    state.step = k; refreshDetail();
    const c = __snap(paso); c.querySelectorAll('details.deep').forEach(d => d.remove());  // explains the scale buttons
    paso.parentNode.insertBefore(c, paso);
  }
  paso.remove();
  state.step = 0; refreshChain(); refreshTable();
  __note(ES
    ? '<b>Versión PDF</b> de una página interactiva: todos los pasos uno tras otro, sensor <b>Mag1</b>, escala «valores reales». En la versión HTML se puede cambiar de sensor y de escala, y leer el valor de cada punto con el cursor.'
    : '<b>PDF version</b> of an interactive page: every step one after the other, sensor <b>Mag1</b>, "real values" scale. In the HTML version you can change the sensor and the scale, and read the value of each point with the cursor.');
})();
"""

# Radiometric results page: potassium, uranium, thorium one after the other
PRINT_JS_RADIO = PRINT_JS_SNAP + r"""
(function () {
  const ids = ['cadena', 'paso', 'altura', 'linea'], secs = ids.map(i => document.getElementById(i));
  const anchor = secs[0], keep = ['K', 'U', 'Th'];
  const names = {K: 'Potasio (K)', U: 'Uranio (eU)', Th: 'Torio (eTh)'};
  D.elements.forEach((e, i) => {
    if (!keep.includes(e.key)) return;
    state.el = i; state.step = 0; state.line = 0; refreshAll();
    const nst = ST().length - 1;
    const first = __snap(secs[0]);
    const h = document.createElement('h2'); h.className = 'pr-el'; h.textContent = names[e.key];
    first.insertBefore(h, first.firstChild);
    anchor.parentNode.insertBefore(first, anchor);
    for (let k = 0; k < nst; k++) { state.step = k; refreshDetail(); anchor.parentNode.insertBefore(__snap(secs[1]), anchor); }
    anchor.parentNode.insertBefore(__snap(secs[2]), anchor);
    anchor.parentNode.insertBefore(__snap(secs[3]), anchor);
  });
  secs.forEach(s => s.remove());
  state.el = 0; state.step = 0; refreshValues();
  __note('<b>Versión PDF</b> de una página interactiva: potasio, uranio y torio uno tras otro, con todos sus pasos y la primera línea de ejemplo. El conteo total, la tasa de dosis y las otras líneas están en la versión HTML.');
})();
"""

DECK_NUM_JS = "const __p = document.createElement('pre'); __p.id = '__num'; __p.textContent = JSON.stringify(NUM); document.body.append(__p);"

INDEX = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Material: teoría y resultados del especialista</title>
<style>
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;max-width:880px;margin:40px auto;padding:0 20px;
     color:#1f2a33;background:#fafaf8;line-height:1.55}
h1{font-size:26px;margin-bottom:4px} h2{font-size:19px;margin-top:34px;border-bottom:1px solid #ddd;padding-bottom:4px}
.sub{color:#5a6670;margin-top:0}
ol li{margin:12px 0} a{color:#1d4f8a} .lang{color:#5a6670;font-size:14px}
.note{background:#f1f4f6;border-left:4px solid #34495e;padding:10px 16px;font-size:15px}
</style></head><body>

<h1>Teoría y resultados del especialista</h1>
<p class="sub">Theory and the specialist's results · Nisleg 2022 y Mandalgobi 2019</p>

<div class="note">
<p><b>Dos formatos.</b> Cada material está en <b>HTML</b> (interactivo: se abre con un navegador, Chrome, Edge o Firefox,
después de descomprimir la carpeta) y en <b>PDF</b> (estático: se abre en cualquier lado, también en el celular).
Las vistas previas de Google Drive, Teams, Moodle o el correo no muestran bien los HTML: para esos casos, el PDF.</p>
<p><b>Two formats.</b> Each item comes as <b>HTML</b> (interactive: open it in a browser, Chrome, Edge or Firefox,
after unzipping the folder) and as <b>PDF</b> (static: opens anywhere, also on a phone). The previews of Google Drive,
Teams, Moodle or e-mail do not show the HTML files properly: use the PDF there.</p>
</div>

<h2>Orden sugerido · Suggested order</h2>
<ol>
<li><b>Teoría de la cadena de corrección magnética</b> (presentación, 52 diapositivas; en el HTML, flechas del teclado para avanzar)<br>
  Español: <a href="teoria/theory_deck.html">HTML</a> · <a href="teoria/theory_deck.pdf">PDF</a> &nbsp;|&nbsp;
  English: <a href="teoria/theory_deck_en.html">HTML</a> · <a href="teoria/theory_deck_en.pdf">PDF</a>
  <br><span class="lang">Theory of the magnetic correction chain (slides; in the HTML, arrow keys to move)</span></li>
<li><b>Nisleg 2022: la cadena del especialista paso a paso</b> (mapas antes y después de cada corrección)<br>
  Español: <a href="nisleg/chain_corrections.html">HTML</a> · <a href="nisleg/chain_corrections.pdf">PDF</a> &nbsp;|&nbsp;
  English: <a href="nisleg/chain_corrections_en.html">HTML</a> · <a href="nisleg/chain_corrections_en.pdf">PDF</a>
  <br><span class="lang">The specialist's chain, step by step</span></li>
<li><b>Mandalgobi 2019: la cadena del especialista</b>. Hay dos entregas: RT (compensación en tiempo real) y PMC
  (compensación recalculada después del vuelo). Conviene empezar por RT.<br>
  RT, español: <a href="mandalgobi/chain_corrections_RT.html">HTML</a> · <a href="mandalgobi/chain_corrections_RT.pdf">PDF</a> &nbsp;|&nbsp;
  English: <a href="mandalgobi/chain_corrections_RT_en.html">HTML</a> · <a href="mandalgobi/chain_corrections_RT_en.pdf">PDF</a><br>
  PMC, español: <a href="mandalgobi/chain_corrections_PMC.html">HTML</a> · <a href="mandalgobi/chain_corrections_PMC.pdf">PDF</a> &nbsp;|&nbsp;
  English: <a href="mandalgobi/chain_corrections_PMC_en.html">HTML</a> · <a href="mandalgobi/chain_corrections_PMC_en.pdf">PDF</a>
  <br><span class="lang">Two deliveries: real-time (RT) and post-mission (PMC) compensation; start with RT</span></li>
<li><b>Radiometría</b> (solo en español · Spanish only)<br>
  Teoría de la radiometría y de GammAn: <a href="teoria/radiometry_theory_deck.html">HTML</a> · <a href="teoria/radiometry_theory_deck.pdf">PDF</a><br>
  Resultados radiométricos del especialista, Nisleg 2022: <a href="nisleg/chain_corrections_radiometrics.html">HTML</a> · <a href="nisleg/chain_corrections_radiometrics.pdf">PDF</a></li>
</ol>

<h2>Para tener presente · Keep in mind</h2>
<p>El especialista es una referencia, no la verdad: en los pasos con libertad de método, dos procesamientos
razonables pueden dar resultados distintos. Cada paso de las páginas de resultados remite a la diapositiva
de teoría que lo explica.</p>
<p class="lang">The specialist is a reference, not the truth: in the steps with freedom of method, two reasonable
processings can give different results. Every step of the results pages points to the slide that explains it.</p>
</body></html>
"""


def find_browser(given):
    """Edge or Chrome: both print a page to PDF in headless mode."""
    for p in ([given] if given else BROWSERS):
        if p and Path(p).exists():
            return p
    return shutil.which('msedge') or shutil.which('google-chrome') or shutil.which('chromium')


def run_browser(browser, args, timeout=600):
    return subprocess.run([browser, '--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars',
                           *args], capture_output=True, timeout=timeout)


def drop_narrow_layout(html):
    """Remove the '@media (max-width:...)' blocks (layout for narrow screens). Chrome evaluates them against its
    default paper size, not the @page size, so the print would get the one-column phone layout."""
    while True:
        i = html.find('@media (max-width:')
        if i < 0:
            return html
        j, depth = html.index('{', i), 0
        for k in range(j, len(html)):
            depth += {'{': 1, '}': -1}.get(html[k], 0)
            if depth == 0:
                break
        html = html[:i] + html[k + 1:]


def inject(html, css, js):
    """Add a print stylesheet and a script after the page's own scripts (just before </body>)."""
    i = html.rfind('</body>')
    return html[:i] + (f'<style>{css}</style>' if css else '') + f'<script>{js}</script>\n' + html[i:]


def deck_slide_numbers(browser, deck, tmp):
    """Slide number of each named slide (the deck's NUM table), so a link 'theory_deck.html#igrf' can say 'slide 12'."""
    t = tmp / ('num_' + deck.name)
    t.write_text(inject(deck.read_text(encoding='utf-8'), '', DECK_NUM_JS), encoding='utf-8')
    out = run_browser(browser, ['--virtual-time-budget=5000', '--dump-dom', t.as_uri()]).stdout.decode('utf-8', 'replace')
    m = re.search(r'<pre id="__num">(.*?)</pre>', out, re.S)
    return json.loads(m.group(1).replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')) if m else {}


def make_pdfs(out, pages, browser):
    js_for = {'chain': PRINT_JS_CHAIN, 'radio': PRINT_JS_RADIO, 'deck': ''}
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        nums = {p.name: deck_slide_numbers(browser, p, tmp) for p, kind in pages if kind == 'deck'}
        pre = f'window.__DECK_NUMS = {json.dumps(nums)};\n'
        for p, kind in pages:
            css = PRINT_CSS_DECK if kind == 'deck' else PRINT_CSS_PAGE
            t = tmp / p.name
            html = p.read_text(encoding='utf-8')
            if kind != 'deck':
                html = drop_narrow_layout(html)
            t.write_text(inject(html, css, pre + js_for[kind] + PRINT_JS_LINKS), encoding='utf-8')
            pdf = p.with_suffix('.pdf')
            r = run_browser(browser, ['--no-pdf-header-footer', '--virtual-time-budget=30000', '--window-size=1500,1060',
                                      f'--print-to-pdf={pdf}', t.as_uri()])
            if pdf.exists():
                print(f'  {pdf.relative_to(out).as_posix()}  ({pdf.stat().st_size / 1e6:.1f} MB)')
            else:
                print(f'  PDF FAILED: {p.name}\n{r.stderr.decode("utf-8", "replace")[-800:]}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--out', default=str(ROOT / 'outputs' / 'material_especialista'),
                    help='output folder (default: outputs/material_especialista)')
    ap.add_argument('--no-pdf', action='store_true', help='copy the HTML pages only')
    ap.add_argument('--browser', help='path to msedge.exe or chrome.exe (found automatically if omitted)')
    a = ap.parse_args()
    out = Path(a.out)

    if out.exists():
        print(f'Removing the previous export: {out}')
        shutil.rmtree(out)
    out.mkdir(parents=True)

    print('HTML pages:')
    pages = []
    for rel, sub, kind in FILES:
        src = ROOT / rel
        if not src.exists():
            print(f'  SKIPPED (not generated yet): {rel}')
            continue
        html = src.read_text(encoding='utf-8')
        for old, new in LINKS:
            html = html.replace(old, new)
        dst = out / sub / src.name
        dst.parent.mkdir(exist_ok=True)
        dst.write_text(html, encoding='utf-8', newline='')
        print(f'  {sub}/{src.name}  ({dst.stat().st_size / 1e6:.1f} MB)')
        pages.append((dst, kind))
    (out / '00_LEEME_README.html').write_text(INDEX, encoding='utf-8')

    if not a.no_pdf:
        browser = find_browser(a.browser)
        if not browser:
            print('No Edge or Chrome found: PDFs skipped (give the path with --browser).')
        else:
            print(f'PDF versions (printed with {Path(browser).name}, about half a minute each):')
            make_pdfs(out, pages, browser)

    zip_path = out.with_suffix('.zip')
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(out.rglob('*')):
            if f.is_file():
                z.write(f, Path(out.name) / f.relative_to(out))
    print(f'{len(pages)} pages exported to {out}')
    print(f'Zip: {zip_path} ({zip_path.stat().st_size / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
