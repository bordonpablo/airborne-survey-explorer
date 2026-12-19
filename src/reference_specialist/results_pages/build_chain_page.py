"""
Build interactive HTML pages that explain the specialist's magnetic processing chain, in Spanish and English.

Geophysical idea: the specialist delivers the magnetic data after every correction (raw -> compensation ->
diurnal -> IGRF -> heading -> sensor average -> tie-line levelling -> micro-levelling; the order and the steps
change per campaign, e.g. Mandalgobi averages the sensors before the heading correction and adds a
continuation to an idealised drape surface). The page shows, for each step, the map before and after, the map
of the correction itself (output minus input), the order of magnitude of that correction (histogram of the
change of every point, and an input-vs-output scatter) and a short explanation. The chain is cumulative
(checked on the data): each column is the previous one plus one correction.

How it works: the points of the delivery are averaged in cells (CAMPAIGNS[...]['cell']) and interpolated
between the lines (visual aid, NOT the gridding of module 4); every column of the chain is stored in the page
as 16-bit integers and drawn in the browser with the project colour scale. Each page is ONE self-contained
file (no internet needed).

Files of the page (all in this folder):
    chain_page.css                       style, shared
    chain_page_engine.js                 behaviour and fixed texts (es, en), shared
    chain_page_<area>_<lang>.html        texts of one campaign in one language (the template)

Input : data/reference/<area>/<delivery>.dat + .ddf   (not in git)
Output: runs/<campaign>/reference_specialist/<page>.html and <page>_en.html, one pair per delivery

Usage (from the project root):
    python src/reference_specialist/results_pages/build_chain_page.py Nisleg_2022
    python src/reference_specialist/results_pages/build_chain_page.py Mandalgobi_2019
"""

import base64
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.colormaps import SURVEY_CMAP
from src.reference_specialist.specialist_maps.plot_specialist_magnetics import read_dat, normalise_ids, REF_ROOT, RUNS_ROOT
from src.reference_specialist.comparison.compare_m02 import fill_grids

HERE = Path(__file__).resolve().parent
MAX_FILL_M = 300.0       # cells farther than this from any sample stay empty (nothing invented outside the survey)
HIST_BINS = 60           # bins of the histogram of each correction
SCATTER_N = 3000         # points of the input-vs-output scatter plots
LANGS = {'es': '', 'en': '_en'}      # language of the template -> suffix of the output page

# Each campaign: delivery files, chain (columns per sensor, then the columns shared by both sensors),
# the step that removes the IGRF (its ~58 000 nT constant is taken out of the statistics) and the page cell.
CAMPAIGNS = {
    'Nisleg_2022': dict(
        area='Nisleg', title='Nisleg 2022', template='nisleg', cell=80.0,
        deliveries=[dict(dat='magnetics', page='chain_corrections', title='',
                         sensor=['raw', 'C', 'Diurnal', 'IGRF', 'IGRF_head'],
                         shared=['Mag_IGRF_head', 'Mag_IGRF_head_level', 'Mag_Final'], igrf_step=2)]),
    'Mandalgobi_2019': dict(
        area='Mandalgobi', title='Mandalgobi 2019', template='mandalgobi', cell=40.0,   # 100 m line spacing
        deliveries=[dict(dat='magnetics', page='chain_corrections_RT', variant='RT',
                         sensor=['raw', 'comp', 'Diurnal', 'IGRF'],
                         shared=['Mag_IGRF', 'Mag_Drape_IGRF', 'Mag_Drape_head', 'Mag_Drape_level', 'Mag_Drape_final'],
                         igrf_step=2),
                    dict(dat='magnetics_PMC', page='chain_corrections_PMC', variant='PMC',
                         sensor=['raw', 'comp', 'comp_clean', 'Diurnal', 'IGRF'],
                         shared=['Mag_IGRF', 'Mag_Drape_IGRF', 'Mag_Drape_head', 'Mag_Drape_level', 'Mag_Drape_final'],
                         igrf_step=3)]),
}


def chain_states(dl: dict, sensor: int) -> list[str]:
    """Columns of the chain for one sensor, in processing order: the state of the data after each step."""
    return [f'Mag{sensor}_{c}' for c in dl['sensor']] + dl['shared']


def stats_of(df: pd.DataFrame, cin: str, cout: str, remove_median: bool) -> dict:
    """Size of one correction (output minus input, nT) over the points of the delivery."""
    d = (df[cout] - df[cin]).dropna()
    med = float(d.median())
    if remove_median:                       # IGRF removal: ~59 000 nT constant; its spatial part is what matters
        d = d - med
    a = d.abs()
    # histogram of the signed correction (all points), range = 0.2 to 99.8 percentile, always including 0
    lo, hi = np.percentile(d, [0.2, 99.8])
    lo, hi = min(float(lo), 0.0), max(float(hi), 0.0)
    pad = 0.05 * (hi - lo or 1.0)
    lo, hi = lo - pad, hi + pad
    counts, _ = np.histogram(d.clip(lo, hi), bins=HIST_BINS, range=(lo, hi))
    return dict(mean=float(d.mean()), std=float(d.std()), median_abs=float(a.median()),
                p95=float(a.quantile(.95)), constant=med if remove_median else None, n=int(len(d)),
                hist=dict(lo=lo, hi=hi, counts=[int(c) for c in counts]))


def build_payload(ref: dict, dl: dict) -> dict:
    """Read one delivery and compute everything the page draws (grids, statistics, scatter samples)."""
    print(f"Reading the specialist's delivery ({ref['area']}, {dl['dat']}) ...")
    base = REF_ROOT / ref['area'] / dl['dat']
    df = normalise_ids(read_dat(base.with_suffix('.dat'), base.with_suffix('.ddf')))
    states = {s: chain_states(dl, s) for s in (1, 2)}
    columns = list(dict.fromkeys(states[1] + states[2]))

    # Size of each correction, per sensor
    stats = {}
    for s in (1, 2):
        st = states[s]
        for k in range(len(st) - 1):
            stats[f'{s}_{k}'] = stats_of(df, st[k], st[k + 1], remove_median=(k == dl['igrf_step']))
    n_points = int(len(df))

    # Maps: only the points where every column exists, so every correction is a difference of the same cells
    ok = df[columns + ['east', 'north']].notna().all(axis=1)
    sub = df[ok]
    print(f"Points with all {len(columns)} columns: {len(sub):,} of {n_points:,}")
    grids, extent = fill_grids(sub['east'].values, sub['north'].values, [sub[c].values for c in columns],
                               ref['cell'], MAX_FILL_M)
    ny, nx = grids[0].shape
    print(f"Grid {nx} x {ny} cells of {ref['cell']:.0f} m")

    cols = {}
    for name, g in zip(columns, grids):
        centre = float(np.nanmedian(g))
        r = g - centre
        scale = float(np.nanmax(np.abs(r))) / 32000.0
        q = np.full(g.shape, -32768, dtype='<i2')
        valid = np.isfinite(r)
        q[valid] = np.round(r[valid] / scale).astype('<i2')
        cols[name] = dict(centre=centre, scale=scale, data=base64.b64encode(q.tobytes()).decode('ascii'))

    # Random sample of points for the scatter plots (input vs output), values relative to the median of each column
    rng = np.random.default_rng(0)
    pick = sub.iloc[rng.choice(len(sub), size=min(SCATTER_N, len(sub)), replace=False)]
    scatter = {c: [round(float(v), 2) for v in (pick[c] - sub[c].median()).clip(-600, 600)] for c in columns}

    # Values of every column (no median removed), over the same points for all of them
    colstats = {c: dict(mean=float(sub[c].mean()), median=float(sub[c].median()), min=float(sub[c].min()),
                        max=float(sub[c].max()), std=float(sub[c].std())) for c in columns}

    title = ref['title'] + (f" ({dl['variant']})" if dl.get('variant') else '')
    lut = [[int(round(255 * v)) for v in SURVEY_CMAP(i / 255)[:3]] for i in range(256)]
    return dict(title=title, variant=dl.get('variant', ''), nx=nx, ny=ny, extent=list(extent), cell=ref['cell'],
                max_fill=MAX_FILL_M, n_points=n_points, columns=cols, states={str(s): v for s, v in states.items()},
                igrf_step=dl['igrf_step'], n_cols=len(columns), stats=stats, lut=lut, scatter=scatter,
                scatter_n=len(pick), colstats=colstats, n_common=int(len(sub)))


def write_page(template: Path, payload: dict, out: Path) -> None:
    """Join template + shared style + shared engine + data into one self-contained HTML file."""
    html = template.read_text(encoding='utf-8')
    html = html.replace('/*__CSS__*/', (HERE / 'chain_page.css').read_text(encoding='utf-8'))
    html = html.replace('/*__ENGINE__*/', (HERE / 'chain_page_engine.js').read_text(encoding='utf-8'))
    html = html.replace('/*__DATA__*/null', json.dumps(payload, separators=(',', ':')))
    out.write_text(html, encoding='utf-8')
    print(f"Saved: {out} ({out.stat().st_size / 1e6:.1f} MB)")


def main(campaign: str) -> None:
    ref = CAMPAIGNS[campaign]
    out_dir = RUNS_ROOT / campaign / 'reference_specialist'
    for dl in ref['deliveries']:
        payload = build_payload(ref, dl)
        for lang, suffix in LANGS.items():
            write_page(HERE / f"chain_page_{ref['template']}_{lang}.html", payload, out_dir / f"{dl['page']}{suffix}.html")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'Nisleg_2022')
