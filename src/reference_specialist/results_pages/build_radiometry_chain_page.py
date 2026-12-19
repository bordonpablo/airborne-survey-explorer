"""
Build an interactive HTML page that explains the specialist's RADIOMETRIC processing chain.

Geophysical idea: the specialist delivers, for K, eU, eTh and total counts, the data after each step:
raw window counts (cps, energy-calibrated spectrum) -> GammAn full spectrum analysis (ground concentration:
background, height, radon, temperature/pressure and sensitivity corrections all inside) -> despiked ->
tie-line levelled -> micro-levelled. The page shows, for each element and step, the map before and after,
the map of the change (when both columns have the same unit), the size of the change (histogram,
before-vs-after scatter), how the value depends on the flight height before and after GammAn, and the
profile of a whole line with all its stages.

How it works: the points of the delivery are averaged in 80 m cells and interpolated between the lines
(visual aid, NOT the gridding of module 4); the columns are stored in the page as 16-bit integers and
drawn in the browser with the project colour scale. The page is ONE self-contained file (no internet).

Input : data/reference/<area>/Radiometrics.dat + Radiometrics.ddf   (not in git)
Output: runs/<campaign>/reference_specialist/chain_corrections_radiometrics.html

Usage (from the project root):
    python src/reference_specialist/results_pages/build_radiometry_chain_page.py Nisleg_2022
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

CELL_M = 80.0            # cell of the page maps
MAX_FILL_M = 300.0       # cells farther than this from any sample stay empty
HIST_BINS = 60
SCATTER_N = 2500
ALT_LIMIT_M = 160.0      # maximum clearance of the project (radiometry.max_altitude_m)
ALT_BINS = np.arange(40, 231, 10)     # radar altitude bins (m) of the height plot
N_LINES = 6              # lines whose full profile is stored in the page
TEMPLATE = Path(__file__).resolve().parent / 'radiometry_chain_page_template.html'

CAMPAIGNS = {'Nisleg_2022': dict(area='Nisleg', title='Nisleg 2022')}

# element: key, name, unit of the corrected columns, states (column, label, unit)
ELEMENTS = [
    dict(key='K', name='Potasio (K)', unit='% K', states=[
        ('Pot_raw', 'Conteos de ventana (crudo)', 'cps'), ('Pot_corr', 'Tras GammAn (FSA)', '% K'),
        ('Pot_corr_clean', 'Sin picos', '% K'), ('Pot_level', 'Nivelado con tie lines', '% K'),
        ('Pot_final', 'Final (micronivelado)', '% K')]),
    dict(key='U', name='Uranio equivalente (eU)', unit='ppm eU', states=[
        ('Ura_raw', 'Conteos de ventana (crudo)', 'cps'), ('Ura_corr', 'Tras GammAn (FSA)', 'ppm eU'),
        ('Ura_corr_clean', 'Sin picos', 'ppm eU'), ('Ura_level', 'Nivelado con tie lines', 'ppm eU'),
        ('Ura_Final', 'Final (micronivelado)', 'ppm eU')]),
    dict(key='Th', name='Torio equivalente (eTh)', unit='ppm eTh', states=[
        ('Tho_raw', 'Conteos de ventana (crudo)', 'cps'), ('Tho_corr', 'Tras GammAn (FSA)', 'ppm eTh'),
        ('Tho_corr_clean', 'Sin picos', 'ppm eTh'), ('Tho_Level', 'Nivelado con tie lines', 'ppm eTh'),
        ('Tho_Final', 'Final (micronivelado)', 'ppm eTh')]),
    dict(key='Tot', name='Conteo total', unit='cps', states=[
        ('Tot_raw', 'Conteos totales (crudo)', 'cps'), ('Tot_corr', 'Tras GammAn', 'cps'),
        ('Tot_cps_level', 'Nivelado con tie lines', 'cps'), ('Tot_cps_Final', 'Final (micronivelado)', 'cps')]),
    dict(key='Dose', name='Tasa de dosis', unit='nGy/h', states=[
        ('Tot_nGyph_level', 'Nivelada con tie lines', 'nGy/h'), ('Tot_nGyph_Final', 'Final (micronivelada)', 'nGy/h')]),
]
ENV = ['Rad_Alt', 'Radon', 'Cosmics', 'Pressure', 'Temperature', 'LifeTime']


def stats_of(before: pd.Series, after: pd.Series) -> dict:
    """Size of one step (after minus before) over the points of the delivery, in the unit of the columns."""
    d = (after - before).dropna()
    a = d.abs()
    lo, hi = np.percentile(d, [0.2, 99.8])
    lo, hi = min(float(lo), 0.0), max(float(hi), 0.0)
    pad = 0.05 * (hi - lo or 1.0)
    lo, hi = lo - pad, hi + pad
    counts, _ = np.histogram(d.clip(lo, hi), bins=HIST_BINS, range=(lo, hi))
    ok = before.notna() & after.notna()
    return dict(mean=float(d.mean()), std=float(d.std()), median_abs=float(a.median()), p95=float(a.quantile(.95)),
                corr=float(np.corrcoef(before[ok], after[ok])[0, 1]), n=int(len(d)),
                hist=dict(lo=lo, hi=hi, counts=[int(c) for c in counts]))


def height_curves(df: pd.DataFrame, raw: str, corr: str) -> dict:
    """Median of the column by radar-altitude bin, relative to its overall median (%), before and after GammAn."""
    out = dict(alt=[], raw=[], corr=[], n=[])
    mr, mc = df[raw].median(), df[corr].median()
    for lo in ALT_BINS[:-1]:
        s = df[(df.Rad_Alt >= lo) & (df.Rad_Alt < lo + 10)]
        if len(s) < 150:
            continue
        out['alt'].append(float(lo + 5))
        out['raw'].append(round(float(s[raw].median() / mr * 100 - 100), 2))
        out['corr'].append(round(float(s[corr].median() / mc * 100 - 100), 2) if mc else None)
        out['n'].append(int(len(s)))
    return out


def pick_lines(df: pd.DataFrame) -> list[int]:
    """Production lines (type 2) of different flights with the largest variation of flight height."""
    prod = df[df.LineType == 2]
    g = prod.groupby('Line').agg(n=('Line', 'size'), astd=('Rad_Alt', 'std'), flight=('Flight', 'first'))
    g = g[g.n > 300].sort_values('astd', ascending=False)
    chosen, used = [], set()
    for line, r in g.iterrows():
        if r.flight in used:
            continue
        chosen.append(int(line)); used.add(r.flight)
        if len(chosen) == N_LINES:
            break
    return chosen


def main(campaign: str) -> None:
    ref = CAMPAIGNS[campaign]
    print(f"Reading the specialist's delivery ({ref['area']}) ...")
    df = read_dat(REF_ROOT / ref['area'] / 'Radiometrics.dat', REF_ROOT / ref['area'] / 'Radiometrics.ddf')
    df = normalise_ids(df)
    n_points = int(len(df))
    print(f"{n_points:,} points, {df.Line.nunique()} lines, {df.Flight.nunique()} flights")

    # steps of every element
    stats = {}
    for e in ELEMENTS:
        cols = [c for c, _, _ in e['states']]
        for k in range(len(cols) - 1):
            stats[f"{e['key']}_{k}"] = stats_of(df[cols[k]], df[cols[k + 1]])

    # maps
    map_cols = [c for e in ELEMENTS for c, _, _ in e['states']] + ['Rad_Alt', 'Radon']
    grids, extent = fill_grids(df['East'].values, df['North'].values, [df[c].values for c in map_cols], CELL_M, MAX_FILL_M)
    ny, nx = grids[0].shape
    print(f"Grid {nx} x {ny} cells of {CELL_M:.0f} m, {len(map_cols)} maps")
    cols = {}
    for name, g in zip(map_cols, grids):
        lo, hi = float(np.nanmin(g)), float(np.nanmax(g))
        centre, scale = (lo + hi) / 2, max((hi - lo) / 65000.0, 1e-12)
        q = np.full(g.shape, -32768, dtype='<i2')
        v = np.isfinite(g)
        q[v] = np.round((g[v] - centre) / scale).astype('<i2')
        cols[name] = dict(centre=centre, scale=scale, data=base64.b64encode(q.tobytes()).decode('ascii'))

    # scatter sample
    rng = np.random.default_rng(0)
    pick = df.iloc[rng.choice(n_points, size=min(SCATTER_N, n_points), replace=False)]
    scat_cols = [c for e in ELEMENTS for c, _, _ in e['states']] + ['Rad_Alt']
    scatter = {c: [round(float(v), 3) for v in pick[c]] for c in scat_cols}

    # height dependence
    height = {e['key']: height_curves(df, e['states'][0][0], e['states'][1][0]) for e in ELEMENTS if e['key'] != 'Dose'}

    # whole-line profiles
    lines = []
    prof_cols = [c for e in ELEMENTS for c, _, _ in e['states']] + ENV
    for line in pick_lines(df):
        s = df[df.Line == line].sort_values('fid')
        dist = np.r_[0, np.cumsum(np.hypot(np.diff(s.East.values), np.diff(s.North.values)))] / 1000.0
        step = max(1, len(s) // 700)
        lines.append(dict(line=line, flight=int(s.Flight.iloc[0]), date=int(s.YYYYMMDD.iloc[0]), n=int(len(s)),
                          dist=[round(float(v), 3) for v in dist[::step]],
                          cols={c: [round(float(v), 3) for v in s[c].values[::step]] for c in prof_cols}))

    # values of every column
    allc = [c for e in ELEMENTS for c, _, _ in e['states']] + ENV
    colstats = {c: dict(mean=float(df[c].mean()), median=float(df[c].median()), p2=float(df[c].quantile(.02)),
                        p98=float(df[c].quantile(.98)), min=float(df[c].min()), max=float(df[c].max()),
                        std=float(df[c].std())) for c in allc}

    facts = dict(
        n_points=n_points, n_lines=int(df.Line.nunique()), n_flights=int(df.Flight.nunique()),
        n_prod=int((df.LineType == 2).sum()), n_tie=int((df.LineType == 4).sum()),
        pct_over_limit=float((df.Rad_Alt > ALT_LIMIT_M).mean() * 100), alt_limit=ALT_LIMIT_M,
        alt_median=float(df.Rad_Alt.median()), alt_mean=float(df.Rad_Alt.mean()),
        u_corr_zero_pct=float((df.Ura_corr <= 1e-9).mean() * 100),
        u_level_neg_pct=float((df.Ura_level < 0).mean() * 100),
        despike_changed={k: float(((df[b] - df[a]).abs() > 1e-6).mean() * 100) for k, (a, b) in
                         dict(K=('Pot_corr', 'Pot_corr_clean'), U=('Ura_corr', 'Ura_corr_clean'),
                              Th=('Tho_corr', 'Tho_corr_clean')).items()},
        corr_alt={c: float(df[c].corr(df.Rad_Alt)) for c in
                  ['Pot_raw', 'Pot_corr', 'Ura_raw', 'Ura_corr', 'Tho_raw', 'Tho_corr', 'Tot_raw', 'Tot_corr']})

    lut = [[int(round(255 * v)) for v in SURVEY_CMAP(i / 255)[:3]] for i in range(256)]
    payload = dict(title=ref['title'], nx=nx, ny=ny, extent=list(extent), cell=CELL_M, max_fill=MAX_FILL_M, lut=lut,
                   elements=ELEMENTS, columns=cols, stats=stats, scatter=scatter, scatter_n=len(pick), height=height,
                   lines=lines, colstats=colstats, facts=facts, env=ENV)
    html = TEMPLATE.read_text(encoding='utf-8').replace('/*__DATA__*/null', json.dumps(payload, separators=(',', ':')))
    out = RUNS_ROOT / campaign / 'reference_specialist' / 'chain_corrections_radiometrics.html'
    out.write_text(html, encoding='utf-8')
    print(f"Saved: {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'Nisleg_2022')
