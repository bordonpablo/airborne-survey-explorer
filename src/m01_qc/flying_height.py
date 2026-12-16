"""
Module 1: Flying height (informative QC, no pass/fail).

Two heights describe how the aircraft flew, and they are not the same thing:

    flying height     altitude of the aircraft above sea level (here: dGPS height, `Zdgps`).
                      It follows the terrain, so it varies by hundreds of metres over a survey.
    ground clearance  distance between the aircraft and the ground below it (radar, `Ralt`).
                      Nominally constant (100 m here). This is what the TestSurveyNav
                      altitude band (RadarMin / RadarMax) checks, and what pass_altitude uses.

Why the flying height matters for magnetics: the magnetic field changes with height, with the
vertical gradient G (nT per km; about 32 nT/km in Nisleg). Where two lines cross, or where two
neighbouring lines are compared, they measure the same ground point only if they flew at the same
height. If they flew at heights that differ by dh, the field differs by about G * dh even if
everything else is perfect. That difference is real physics, not an instrument error, and tie-line
levelling (M2, step 7) cannot tell it apart from a line offset. So the height difference at the
crossings is the number to look at before trusting the levelling.

What this module computes, from the selected segments (never changes any data):
    per line   flying_height_mean_m / _std_m       mean and variation along the line
               height_diff_neighbours_m             mean |height difference| to the neighbouring
                                                    production lines at the same easting
               height_diff_crossings_mean_m / _max_m   |height difference| at the crossings of the
                                                    line with the tie lines (mean and maximum)
    per crossing (height_crossings.csv)            where, which two lines, height of each, difference
    map (height_map.png)                            flying height | ground clearance | height
                                                    difference at the crossings

Crossing = intersection of the straight lines fitted to the two segments (tie lines are not exactly
N-S: using their median longitude would place the crossing hundreds of metres away); each line's
height there is the mean of its samples within CROSSING_WINDOW_M.

Production / tie classification: by geometry (a segment that extends more east-west than
north-south is a production line, the other a tie line), the same criterion for any campaign.
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path
from pyproj import Transformer
from mpl_toolkits.axes_grid1 import make_axes_locatable

from src.m00_preparation.read_survey_nav import RALT_TO_M
from src.utils.colormaps import SURVEY_CMAP

CROSSING_WINDOW_M = 50.0     # radius around the crossing in which each line's height is averaged
MIN_POINTS = 10              # shortest segment used
NEIGHBOUR_FACTOR = 3.0       # neighbours farther than this x the median line spacing are ignored
HEIGHT_SPIKE_M = 50.0        # a sample farther than this from the running median of the height is a GPS dropout
HEIGHT_LINE_RANGE_M = 300.0  # ... or farther than this from the median height of its whole line


def _load_segments(selected: pd.DataFrame, parquet_root: Path, transformer: Transformer) -> dict:
    """
    {(date, flight_id, line_id): DataFrame(e, n, h, clear)} for every selected segment, in UTM metres.
    h = dGPS height (Zdgps; Zgps if the segment has no Zdgps), clear = radar height above ground (m).
    """
    segs = {}
    n_bad, n_all = [0], [0]
    for (date, fid), grp in selected.groupby(['date', 'flight_id'], sort=True):
        pq = parquet_root / date / f'flight_{fid}_prepared.parquet'
        if not pq.exists():
            print(f"  [HEIGHT] Skipping flight {fid} ({date}): parquet not found")
            continue
        df = pd.read_parquet(pq)
        for lid in sorted(grp['line_id'].unique()):
            s = df[(df['line_id'] == lid) & df['line_valid']]
            hcol = 'Zdgps' if 'Zdgps' in s.columns and s['Zdgps'].notna().any() else 'Zgps'
            s = s.dropna(subset=['Xgps', 'Ygps', hcol]).sort_values('M3clk')
            if len(s) < MIN_POINTS:
                continue
            # GPS dropouts give impossible heights (0 m, a few hundred metres) in the middle of a line.
            # Keep only samples that are positive, close to the running median (spikes) and close to the
            # median of the whole line (longer dropouts).
            h = s[hcol]
            run_med = h.rolling(51, center=True, min_periods=5).median()
            good = (h > 0) & ((h - run_med).abs() <= HEIGHT_SPIKE_M) & ((h - h.median()).abs() <= HEIGHT_LINE_RANGE_M)
            n_bad[0] += int((~good).sum())
            n_all[0] += len(s)
            s = s[good]
            if len(s) < MIN_POINTS:
                continue
            e, n = transformer.transform(s['Xgps'].values, s['Ygps'].values)
            clear = s['Ralt'].values * RALT_TO_M if 'Ralt' in s.columns else np.full(len(s), np.nan)
            segs[(date, str(fid), int(lid))] = pd.DataFrame(
                {'e': e, 'n': n, 'h': s[hcol].values, 'clear': clear})
    if n_all[0]:
        print(f"  [HEIGHT] GPS height samples discarded as impossible: {n_bad[0]:,} of {n_all[0]:,} "
              f"({100 * n_bad[0] / n_all[0]:.2f} %)")
    return segs


def _is_production(seg: pd.DataFrame) -> bool:
    """East-west extent larger than north-south extent."""
    return (seg['e'].max() - seg['e'].min()) >= (seg['n'].max() - seg['n'].min())


def _crossing(p: pd.DataFrame, q: pd.DataFrame):
    """Intersection (e, n) of the production segment p and the tie segment q, or None if they do not cross."""
    a, b = np.polyfit(p['e'], p['n'], 1)          # production: n = a e + b
    c, d = np.polyfit(q['n'], q['e'], 1)          # tie:        e = c n + d
    n_c = (a * d + b) / (1 - a * c)
    e_c = c * n_c + d
    if (p['e'].min() - 50 <= e_c <= p['e'].max() + 50) and (q['n'].min() - 50 <= n_c <= q['n'].max() + 50):
        return e_c, n_c
    return None


def _height_near(seg: pd.DataFrame, e_c: float, n_c: float):
    """Mean height of the samples within CROSSING_WINDOW_M of (e_c, n_c), or None."""
    near = np.hypot(seg['e'].values - e_c, seg['n'].values - n_c) <= CROSSING_WINDOW_M
    return float(seg['h'].values[near].mean()) if near.sum() >= 3 else None


def compute_height_report(selected: pd.DataFrame, parquet_root: Path, projection: str):
    """
    Flying-height QC of the selected segments.

    Returns (per_line, crossings, points):
        per_line  DataFrame, one row per segment (date, flight_id, line_id + the columns of the module docstring)
        crossings DataFrame, one row per production x tie crossing
        points    DataFrame with e, n, h, clear of every sample (for the map)
    """
    transformer = Transformer.from_crs('EPSG:4326', projection, always_xy=True)
    segs = _load_segments(selected, parquet_root, transformer)
    prod = {k: v for k, v in segs.items() if _is_production(v)}
    ties = {k: v for k, v in segs.items() if not _is_production(v)}
    print(f"  [HEIGHT] {len(prod)} production and {len(ties)} tie segments")

    # Crossings
    rows = []
    for kp, p in prod.items():
        for kt, t in ties.items():
            xy = _crossing(p, t)
            if xy is None:
                continue
            hp, ht = _height_near(p, *xy), _height_near(t, *xy)
            if hp is None or ht is None:
                continue
            rows.append(dict(date=kp[0], flight_id=kp[1], line_id=kp[2], tie_date=kt[0], tie_flight_id=kt[1],
                             tie_line_id=kt[2], easting=xy[0], northing=xy[1], height_line_m=hp, height_tie_m=ht,
                             height_diff_m=hp - ht))
    crossings = pd.DataFrame(rows)

    # Neighbouring production lines (sorted across the flight direction)
    order = sorted(prod, key=lambda k: prod[k]['n'].median())
    n_med = np.array([prod[k]['n'].median() for k in order])
    spacing = float(np.median(np.diff(n_med))) if len(order) > 1 else np.inf
    nb_diff = {}
    for i, k in enumerate(order):
        s = prod[k].sort_values('e')
        vals = []
        for j in (i - 1, i + 1):
            if 0 <= j < len(order) and abs(n_med[j] - n_med[i]) <= NEIGHBOUR_FACTOR * spacing:
                o = prod[order[j]].sort_values('e')
                h_o = np.interp(s['e'].values, o['e'].values, o['h'].values, left=np.nan, right=np.nan)
                d = np.abs(s['h'].values - h_o)
                if np.isfinite(d).any():
                    vals.append(float(np.nanmean(d)))
        nb_diff[k] = float(np.mean(vals)) if vals else np.nan

    # Per line table
    out = []
    for k, s in segs.items():
        r = dict(date=k[0], flight_id=k[1], line_id=k[2],
                 flying_height_mean_m=round(float(s['h'].mean()), 1),
                 flying_height_std_m=round(float(s['h'].std()), 1),
                 height_diff_neighbours_m=round(nb_diff.get(k, np.nan), 1) if k in nb_diff else np.nan)
        if len(crossings):
            c = crossings[(crossings['date'] == k[0]) & (crossings['flight_id'] == k[1]) & (crossings['line_id'] == k[2])]
            c_t = crossings[(crossings['tie_date'] == k[0]) & (crossings['tie_flight_id'] == k[1]) & (crossings['tie_line_id'] == k[2])]
            c = pd.concat([c, c_t])['height_diff_m'].abs()
        else:
            c = pd.Series(dtype=float)
        r['height_diff_crossings_mean_m'] = round(float(c.mean()), 1) if len(c) else np.nan
        r['height_diff_crossings_max_m'] = round(float(c.max()), 1) if len(c) else np.nan
        out.append(r)
    per_line = pd.DataFrame(out)

    points = pd.concat([s[['e', 'n', 'h', 'clear']] for s in segs.values()], ignore_index=True) if segs else pd.DataFrame()
    return per_line, crossings, points


def print_summary(per_line: pd.DataFrame, crossings: pd.DataFrame) -> None:
    """Short console summary of the height QC."""
    if per_line.empty:
        return
    print(f"\n  [HEIGHT] Flying height: {per_line['flying_height_mean_m'].min():.0f} to "
          f"{per_line['flying_height_mean_m'].max():.0f} m (line means)")
    d = per_line['height_diff_neighbours_m'].dropna()
    if len(d):
        print(f"  [HEIGHT] Difference to neighbouring lines: median {d.median():.1f} m, max {d.max():.1f} m")
    if len(crossings):
        a = crossings['height_diff_m'].abs()
        print(f"  [HEIGHT] Crossings: {len(a)}; |height difference| median {a.median():.1f} m, "
              f"95 % below {a.quantile(.95):.1f} m, max {a.max():.1f} m")


def height_map(points: pd.DataFrame, crossings: pd.DataFrame, out_path: Path, title: str = '') -> None:
    """
    Three maps: flying height | ground clearance | height difference at the crossings.
    Colour scale of the project (SURVEY_CMAP): the limits of each map are written next to its bar.
    """
    if points.empty:
        return
    fig, axs = plt.subplots(1, 3, figsize=(21, 7))

    def panel(ax, x, y, v, label, vmin, vmax, size, ttl):
        sc = ax.scatter(x, y, c=v, s=size, cmap=SURVEY_CMAP, vmin=vmin, vmax=vmax, rasterized=True)
        cb = plt.colorbar(sc, cax=make_axes_locatable(ax).append_axes('right', size='3%', pad=0.08))
        cb.set_label(label, fontsize=8)
        cb.ax.tick_params(labelsize=7)
        ax.set_title(ttl, fontsize=10)
        ax.set_aspect('equal')
        ax.tick_params(labelsize=7)

    h = points['h'].values
    lo, hi = np.nanpercentile(h, [2, 98])
    panel(axs[0], points['e'], points['n'], h, 'm above sea level (dGPS)', lo, hi, 0.3,
          'Flying height (altitude of the aircraft)')

    cl = points['clear'].values
    cl = np.where((cl > 0) & (cl < 1000), cl, np.nan)
    if np.isfinite(cl).any():
        lo, hi = np.nanpercentile(cl, [2, 98])
        panel(axs[1], points['e'], points['n'], cl, 'm above ground (radar)', lo, hi, 0.3,
              'Ground clearance (what the altitude band checks)')

    if len(crossings):
        a = crossings['height_diff_m'].values
        v = max(float(np.nanpercentile(np.abs(a), 98)), 1.0)
        ax = axs[2]
        ax.scatter(points['e'], points['n'], c='#e6e6e6', s=0.1, rasterized=True)
        panel(ax, crossings['easting'], crossings['northing'], a, 'm (line minus tie line)', -v, v, 22,
              f"Height difference at the {len(a)} crossings (scale +/-{v:.0f} m)")
    else:
        axs[2].set_title('No crossings found', fontsize=10)

    if title:
        fig.suptitle(title, fontsize=12)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=110)
    plt.close(fig)
    print(f"  [HEIGHT] Map saved: {out_path}")
