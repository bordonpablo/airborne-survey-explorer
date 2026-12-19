"""
Build an interactive HTML page that compares OUR module 2 (magnetics) with the specialist's, step by step.

Geophysical idea: both chains start from the same compensated field and apply the same kinds of correction
(diurnal, IGRF, heading, sensor average, tie-line levelling, micro-levelling). Comparing only the final map
says that the maps differ, not why. The page compares every STATE of the data (ours minus his) and, above
all, the CORRECTION each step applies (output minus input) on each side, so the reader can see where the two
chains separate and what causes it. Because the difference of states is cumulative,
    difference after step k = difference after step k-1 + (our correction k - his correction k),
so the final difference is the sum of the contribution of every step; the page lets the reader switch each
contribution on and off.

How it works: our M2 parquets and his delivery are matched by TIME (never by position), the points are
averaged in 80 m cells and interpolated between lines (visual aid, NOT the gridding of module 4), the 14
state grids (7 ours, 7 his) are stored in the page as 16-bit integers, and the browser computes every
difference. His residual columns (from the IGRF step on) carry a constant +55 nT that we do not add; it is
subtracted here so the comparison is fair. ONE self-contained file (no internet needed).

Input : runs/<campaign>/<run_name>/m02_magnetics/data/ (ours), data/reference/<area>/magnetics.dat (his)
Output: runs/<campaign>/comparison_specialist/<run_name>/comparacion_pasos.html

Usage (from the project root):
    python src/reference_specialist/comparison/build_comparison_page.py Nisleg_2022 [run_name]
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
from src.reference_specialist.comparison.compare_m02 import fill_grids, load_ours, match_points, CAMPAIGNS

CELL_M = 80.0
MAX_FILL_M = 300.0
HIST_BINS = 60
SCATTER_N = 3000
TEMPLATE = Path(__file__).resolve().parent / 'comparison_page_template.html'

# (our column, his column, is it a residual column (his carries the constant offset)?) in processing order
CHAIN = [('Mag1C', 'Mag1_C', False), ('Mag1_Diurnal', 'Mag1_Diurnal', False), ('Mag1_IGRF', 'Mag1_IGRF', True),
         ('Mag1_IGRF_head', 'Mag1_IGRF_head', True), ('Mag_IGRF_head', 'Mag_IGRF_head', True),
         ('Mag_IGRF_head_level', 'Mag_IGRF_head_level', True), ('Mag_Final', 'Mag_Final', True)]
# extra columns, only to quantify what the sensor-average step would do if we always averaged
EXTRA = [('Mag2_IGRF_head', 'Mag2_IGRF_head', True)]


def hist_of(d: np.ndarray) -> dict:
    """Histogram of a signed quantity: range 0.2 to 99.8 percentile, always including 0, 5 % padding."""
    lo, hi = np.percentile(d, [0.2, 99.8])
    lo, hi = min(float(lo), 0.0), max(float(hi), 0.0)
    pad = 0.05 * (hi - lo or 1.0)
    lo, hi = lo - pad, hi + pad
    counts, _ = np.histogram(np.clip(d, lo, hi), bins=HIST_BINS, range=(lo, hi))
    return dict(lo=lo, hi=hi, counts=[int(c) for c in counts])


def summ(d: np.ndarray) -> dict:
    """mean, std and p95 (95 % of the points change/differ less than this, absolute value) of a quantity."""
    return dict(mean=float(d.mean()), std=float(d.std()), p95=float(np.percentile(np.abs(d), 95)),
                max=float(np.abs(d).max()))


def pack(g: np.ndarray) -> dict:
    """Grid -> int16 relative to its median (centre) with a per-grid scale."""
    centre = float(np.nanmedian(g))
    r = g - centre
    scale = float(np.nanmax(np.abs(r))) / 32000.0
    q = np.full(g.shape, -32768, dtype='<i2')
    valid = np.isfinite(r)
    q[valid] = np.round(r[valid] / scale).astype('<i2')
    return dict(centre=centre, scale=scale, data=base64.b64encode(q.tobytes()).decode('ascii'))


def find_run(campaign: str, run_name: str | None) -> str:
    """The run folder of the campaign that has M2 data (the only one, unless the name is given)."""
    if run_name:
        return run_name
    cands = [p.name for p in (RUNS_ROOT / campaign).iterdir() if (p / 'm02_magnetics' / 'data').is_dir()]
    if len(cands) != 1:
        sys.exit(f"Give the run name: found {cands} under runs/{campaign}/")
    return cands[0]


def main(campaign: str, run_name: str | None) -> None:
    if campaign not in CAMPAIGNS or campaign != 'Nisleg_2022':
        sys.exit(f"{campaign}: only Nisleg_2022 is prepared (his chain order matches ours there).")
    ref = CAMPAIGNS[campaign]
    off = ref['residual_offset_nT']
    run_name = find_run(campaign, run_name)
    run_root = RUNS_ROOT / campaign / run_name

    print("Reading the specialist's delivery and our M2 parquets ...")
    spec = normalise_ids(read_dat(REF_ROOT / ref['dat'], REF_ROOT / ref['ddf']))
    ours = load_ours(run_root)
    our_cols = [c[0] for c in CHAIN + EXTRA] + ['sensor_used']
    m = match_points(ours, spec, our_cols, ref['utc_offset_s'])
    num = [c for c in CHAIN + EXTRA]
    ok = np.ones(len(m), bool)
    for o, s, _ in num:
        ok &= m['our_' + o].notna().values & m[s].notna().values
    m = m[ok].reset_index(drop=True)
    print(f"Matched points with every column: {len(m):,} (ours {len(ours):,}, specialist {len(spec):,})")

    S = [m['our_' + o].values for o, _, _ in CHAIN]                                   # our states
    H = [m[s].values - (off if r else 0.0) for _, s, r in CHAIN]                      # his states (offset removed)
    D = [a - b for a, b in zip(S, H)]

    stats = []
    for k in range(len(CHAIN)):
        e = dict(d=dict(summ(D[k]), hist=hist_of(D[k]), frac_gt5=float((np.abs(D[k]) > 5).mean())))
        if k > 0:
            c, h = S[k] - S[k - 1], H[k] - H[k - 1]
            c0, h0 = (c - np.median(c), h - np.median(h)) if k == 2 else (c, h)      # IGRF: remove the ~59 000 nT constant
            ek = c - h                                                                # difference of corrections (constant kept)
            e.update(ours=dict(summ(c0), constant=float(np.median(c)) if k == 2 else None),
                     his=dict(summ(h0), constant=float(np.median(h)) if k == 2 else None),
                     e=dict(summ(ek), hist=hist_of(ek)),
                     slope=float(np.polyfit(h0, c0, 1)[0]), corr=float(np.corrcoef(c0, h0)[0, 1]))
        stats.append(e)

    # what the sensor-average step would give if we always averaged both sensors (his rule)
    simple = (m['our_Mag1_IGRF_head'].values + m['our_Mag2_IGRF_head'].values) / 2 - H[4]
    use = m['our_sensor_used'].value_counts(normalize=True).to_dict()
    average_info = dict(use={k: float(v) for k, v in use.items()}, always_avg=summ(simple),
                        n_flights=int(m['flight'].nunique()),
                        flights_by_sensor={k: int(v) for k, v in m.groupby('our_sensor_used')['flight'].nunique().items()})

    print("Interpolating the 14 state grids ...")
    grids, extent = fill_grids(m['east'].values, m['north'].values, S + H, CELL_M, MAX_FILL_M)
    ny, nx = grids[0].shape
    n = len(CHAIN)
    packed = dict(ours=[pack(g) for g in grids[:n]], his=[pack(g) for g in grids[n:]])

    rng = np.random.default_rng(0)
    pick = rng.choice(len(m), size=min(SCATTER_N, len(m)), replace=False)
    scatter = []
    for k in range(1, n):
        c, h = S[k] - S[k - 1], H[k] - H[k - 1]
        if k == 2:
            c, h = c - np.median(c), h - np.median(h)
        scatter.append(dict(ours=[round(float(v), 2) for v in np.clip(c[pick], -150, 150)],
                            his=[round(float(v), 2) for v in np.clip(h[pick], -150, 150)]))

    lut = [[int(round(255 * v)) for v in SURVEY_CMAP(i / 255)[:3]] for i in range(256)]
    payload = dict(title=campaign.replace('_', ' '), run=run_name, nx=nx, ny=ny, extent=list(extent), cell=CELL_M,
                   max_fill=MAX_FILL_M, n_points=int(len(m)), n_ours=int(len(ours)), n_spec=int(len(spec)),
                   offset=off, grids=packed, stats=stats, average=average_info, scatter=scatter, scatter_n=len(pick),
                   lut=lut)
    html = TEMPLATE.read_text(encoding='utf-8').replace('/*__DATA__*/null', json.dumps(payload, separators=(',', ':')))
    out_dir = RUNS_ROOT / campaign / 'comparison_specialist' / run_name
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / 'comparacion_pasos.html'
    out.write_text(html, encoding='utf-8')
    print(f"Saved: {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'Nisleg_2022', sys.argv[2] if len(sys.argv) > 2 else None)
