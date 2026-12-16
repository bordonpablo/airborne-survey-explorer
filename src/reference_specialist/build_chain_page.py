"""
Build an interactive HTML page that explains the specialist's magnetic processing chain.

Geophysical idea: the specialist delivers the magnetic data after every correction (raw -> compensation ->
diurnal -> IGRF -> heading -> sensor average -> tie-line levelling -> micro-levelling). The page shows, for
each step, the map before and after, the map of the correction itself (output minus input), the order of
magnitude of that correction (histogram of the change of every point, and an input-vs-output scatter)
and a short explanation. Because the chain is cumulative (checked on the data),
the final map is the raw map plus the sum of all corrections: the page lets the reader switch each
correction on and off and see the map that results.

How it works: the points of the delivery are averaged in 80 m cells and interpolated between the lines
(visual aid, NOT the gridding of module 4), 13 columns are stored in the page as 16-bit integers and drawn in
the browser with the project colour scale. The page is ONE self-contained file (no internet needed).

Input : data/reference/<area>/magnetics.dat + magnetics.ddf   (not in git)
Output: runs/<campaign>/reference_specialist/chain_corrections.html

Usage (from the project root):
    python src/reference_specialist/build_chain_page.py Nisleg_2022
"""

import base64
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.utils.colormaps import SURVEY_CMAP
from plot_specialist_magnetics import read_dat, normalise_ids, REF_ROOT, RUNS_ROOT
from compare_m02 import fill_grids

CELL_M = 80.0            # cell of the page maps
MAX_FILL_M = 300.0       # cells farther than this from any sample stay empty (nothing invented outside the survey)
HIST_BINS = 60           # bins of the histogram of each correction
SCATTER_N = 3000         # points of the input-vs-output scatter plots
TEMPLATE = Path(__file__).resolve().parent / 'chain_page_template.html'

CAMPAIGNS = {
    'Nisleg_2022': dict(area='Nisleg', title='Nisleg 2022'),
}

# The 13 columns of the chain: states of the data after each step
COLUMNS = ['Mag1_raw', 'Mag1_C', 'Mag1_Diurnal', 'Mag1_IGRF', 'Mag1_IGRF_head',
           'Mag2_raw', 'Mag2_C', 'Mag2_Diurnal', 'Mag2_IGRF', 'Mag2_IGRF_head',
           'Mag_IGRF_head', 'Mag_IGRF_head_level', 'Mag_Final']


def transitions(sensor: int) -> list[tuple[str, str]]:
    """(input, output) column of each of the 7 corrections for one sensor."""
    s = f'Mag{sensor}'
    return [(f'{s}_raw', f'{s}_C'), (f'{s}_C', f'{s}_Diurnal'), (f'{s}_Diurnal', f'{s}_IGRF'),
            (f'{s}_IGRF', f'{s}_IGRF_head'), (f'{s}_IGRF_head', 'Mag_IGRF_head'),
            ('Mag_IGRF_head', 'Mag_IGRF_head_level'), ('Mag_IGRF_head_level', 'Mag_Final')]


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


def main(campaign: str) -> None:
    ref = CAMPAIGNS[campaign]
    print(f"Reading the specialist's delivery ({ref['area']}) ...")
    df = normalise_ids(read_dat(REF_ROOT / ref['area'] / 'magnetics.dat', REF_ROOT / ref['area'] / 'magnetics.ddf'))

    # Size of each correction, per sensor
    stats = {}
    for sensor in (1, 2):
        for k, (cin, cout) in enumerate(transitions(sensor)):
            stats[f'{sensor}_{k}'] = stats_of(df, cin, cout, remove_median=(k == 2))
    n_points = int(len(df))

    # Maps: only the points where the 13 columns exist, so every correction is a difference of the same cells
    ok = df[COLUMNS + ['east', 'north']].notna().all(axis=1)
    sub = df[ok]
    print(f"Points with all {len(COLUMNS)} columns: {len(sub):,} of {n_points:,}")
    grids, extent = fill_grids(sub['east'].values, sub['north'].values, [sub[c].values for c in COLUMNS],
                               CELL_M, MAX_FILL_M)
    ny, nx = grids[0].shape
    print(f"Grid {nx} x {ny} cells of {CELL_M:.0f} m")

    cols = {}
    for name, g in zip(COLUMNS, grids):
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
    scatter = {c: [round(float(v), 2) for v in (pick[c] - sub[c].median()).clip(-600, 600)] for c in COLUMNS}

    # Values of every column (no median removed), over the same points for all of them
    colstats = {c: dict(mean=float(sub[c].mean()), median=float(sub[c].median()), min=float(sub[c].min()),
                        max=float(sub[c].max()), std=float(sub[c].std())) for c in COLUMNS}

    lut = [[int(round(255 * v)) for v in SURVEY_CMAP(i / 255)[:3]] for i in range(256)]
    payload = dict(title=ref['title'], nx=nx, ny=ny, extent=list(extent), cell=CELL_M, max_fill=MAX_FILL_M,
                   n_points=n_points, columns=cols, stats=stats, lut=lut, scatter=scatter, scatter_n=len(pick), colstats=colstats, n_common=int(len(sub)))

    html = TEMPLATE.read_text(encoding='utf-8').replace('/*__DATA__*/null', json.dumps(payload, separators=(',', ':')))
    out = RUNS_ROOT / campaign / 'reference_specialist' / 'chain_corrections.html'
    out.write_text(html, encoding='utf-8')
    print(f"Saved: {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'Nisleg_2022')
