"""
Module 2: Magnetic corrections: main entry point.

Reads line_selection.csv and applies the magnetic correction chain to all
segments selected in M1.

Input:
    runs/<campaign>/<run_name>/m00_preparation/step_4_line_selection/line_selection.csv
    runs/<campaign>/<run_name>/m00_preparation/step_1_prepare/<date>/flight_XXXXX_prepared.parquet  (M0)

Output:
    runs/<campaign>/<run_name>/m02_magnetics/data/<date>/flight_XXXXX_m02.parquet
    runs/<campaign>/<run_name>/m02_magnetics/step_01_02_lag/ (lag_report.json, lag_diagnosis_*.png,
                                                           lag_effect_map.png)
    runs/<campaign>/<run_name>/m02_magnetics/step_03_diurnal/ (diurnal_summary.txt, base station
                                                           csv and plot, before/after maps)
    runs/<campaign>/<run_name>/m02_magnetics/step_<NN>_<name>/ (one folder per later step)
    runs/<campaign>/<run_name>/m02_magnetics/campaign_m02.gpkg (all selected lines; only with step 8)

Steps implemented:
    1–2. GPS lag correction   (lag.py)
    3.   Diurnal correction   (diurnal.py)
    4.   IGRF removal         (igrf.py)
    5.   Heading correction   (heading.py)
    6.   Sensor average       (average_sensors.py)
    7.   Tie-line levelling   (levelling.py)
    8.   Micro-levelling      (microlevelling.py)

Each output folder also gets a README.md (output_notes.py) explaining its files and notes.

Usage:
    python -m src.m02_magnetics.run                        # all implemented steps, full campaign
    python -m src.m02_magnetics.run --steps 1,2            # lag only
    python -m src.m02_magnetics.run --steps 3              # diurnal only (lag must already be done)
    python -m src.m02_magnetics.run --steps 1,2,3          # lag + diurnal
    python -m src.m02_magnetics.run 22.04.2022 --steps 1,2 # lag only, one day
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import geopandas as gpd
from shapely.geometry import Point
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.utils.colormaps import SURVEY_CMAP
from src.m02_magnetics.lag import estimate_lag, apply_lag, plot_lag_diagnosis, lag_effect
from src.m02_magnetics.diurnal_report import run_diurnal_step
from src.m02_magnetics.igrf import apply_igrf
from src.m02_magnetics.heading import estimate_heading_bias, apply_heading, heading_summary
from src.m02_magnetics.average_sensors import apply_sensor_average
from src.m02_magnetics.levelling import compute_crossover_offsets, apply_levelling
from src.m02_magnetics.microlevelling import apply_microlevelling
from src.m02_magnetics.output_notes import write_readme
from src.m02_magnetics.impact import write_impact


def load_config() -> dict:
    with open(PROJECT_ROOT / 'config' / 'project.yaml') as f:
        return yaml.safe_load(f)


def load_line_selection(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(
            f"line_selection.csv not found: {path}\n"
            "Run build_line_selection.py first."
        )
    return pd.read_csv(path, dtype={'flight_id': str, 'line_id': int})


def plot_campaign_map(
    selected: pd.DataFrame,
    run_root: Path,
    lag_result: dict,
    out_path: Path,
) -> None:
    """
    Scatter map of all selected lines after lag correction, coloured by Mag1C.

    Shows spatial coverage and signal level across the campaign.
    A second panel shows Mag2C for quick sensor comparison.
    """
    parts = []
    for _, row in selected.iterrows():
        pq = paths.m02_parquets(run_root) / row['date'] / f"flight_{row['flight_id']}_m02.parquet"
        if not pq.exists():
            pq = paths.m00_parquets(run_root) / row['date'] / f"flight_{row['flight_id']}_prepared.parquet"
        if not pq.exists():
            continue
        df  = pd.read_parquet(pq)
        seg = df[(df['line_id'] == row['line_id']) & df['line_valid']].copy()
        if not seg.empty:
            parts.append(seg)

    if not parts:
        print("  [map] No data to plot.")
        return

    df_all   = pd.concat(parts, ignore_index=True)
    lat_mean = df_all['Ygps'].mean()
    aspect   = 1.0 / np.cos(np.radians(lat_mean))

    cols_to_plot = [(c, c) for c in ['Mag1C', 'Mag2C'] if c in df_all.columns]
    if not cols_to_plot:
        cols_to_plot = [('Mag1', 'Mag1')]

    fig, axes = plt.subplots(1, len(cols_to_plot), figsize=(9 * len(cols_to_plot), 8))
    if len(cols_to_plot) == 1:
        axes = [axes]

    decision = lag_result.get('decision', '')
    lag_s    = lag_result.get('lag_median_s', 0.0)

    for ax, (col, label) in zip(axes, cols_to_plot):
        valid = df_all[['Xgps', 'Ygps', col]].dropna()
        p2, p98 = np.nanpercentile(valid[col], [2, 98])
        sc = ax.scatter(
            valid['Xgps'], valid['Ygps'], c=valid[col],
            s=0.4, cmap=SURVEY_CMAP, vmin=p2, vmax=p98, rasterized=True,
        )
        cb = plt.colorbar(sc, ax=ax, shrink=0.8)
        cb.set_label('nT', fontsize=8)
        ax.set_aspect(aspect)
        ax.set_title(f'{label}: compensated total field', fontsize=9)
        ax.set_xlabel('Longitude (°)', fontsize=8)
        ax.set_ylabel('Latitude (°)', fontsize=8)
        ax.grid(alpha=0.3)

    n_lines  = df_all['line_id'].nunique()
    n_points = len(df_all)
    fig.suptitle(
        f'Campaign overview after lag correction  |  {n_lines} lines  |  {n_points:,} points\n'
        f'Lag: {lag_s:+.3f} s :  {decision}',
        fontsize=10,
    )
    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f"  Campaign map: {out_path.relative_to(PROJECT_ROOT)}")


def plot_lag_diagnostic(
    df_all: pd.DataFrame,
    lag_result: dict,
    out_root: Path,
) -> None:
    """
    Call plot_lag_diagnosis for the E/W pair with the highest point count.
    Skips silently if no pairs are available or lag is negligible.
    """
    from src.m02_magnetics.lag import _identificar_pares, _velocidad_media_ms

    if lag_result.get('decision') == 'LAG_UNKNOWN':
        return

    pares = _identificar_pares(df_all)
    if not pares:
        return

    vel_ms = _velocidad_media_ms(df_all)
    paso_m = vel_ms * 0.1

    # Pick the pair with the most combined points
    best_pair = max(
        pares,
        key=lambda p: len(df_all[
            (df_all['flight_id'] == p[0]['flight_id']) &
            (df_all['line_id']   == p[0]['line_id'])
        ]) + len(df_all[
            (df_all['flight_id'] == p[1]['flight_id']) &
            (df_all['line_id']   == p[1]['line_id'])
        ]),
    )
    fe, fo = best_pair
    seg_e = df_all[
        (df_all['flight_id'] == fe['flight_id']) &
        (df_all['line_id']   == fe['line_id']) &
        df_all['line_valid']
    ].copy()
    seg_o = df_all[
        (df_all['flight_id'] == fo['flight_id']) &
        (df_all['line_id']   == fo['line_id']) &
        df_all['line_valid']
    ].copy()

    out_path = out_root / f"lag_diagnosis_line{int(fe['line_id'])}_line{int(fo['line_id'])}.png"
    plot_lag_diagnosis(seg_e, seg_o, lag_result['lag_median_s'], out_path, paso_m)


def plot_lag_effect(
    selected: pd.DataFrame,
    run_root: Path,
    lag_result: dict,
    out_root: Path,
) -> None:
    """
    Map of how much the lag correction would change the magnetic value at each point
    (after − before, nT) for Mag1C and Mag2C, and the percentiles of that change.

    It uses the estimated lag even when the decision is LAG_NEGLIGIBLE, so the size of
    the effect can be judged; the data are not modified. The percentiles are added to
    lag_report.json.
    """
    lag_s = lag_result.get('lag_median_s', 0.0)
    cols  = ['Mag1C', 'Mag2C']
    need  = ['flight_id', 'line_id', 'line_valid', 'M3clk', 'Xgps', 'Ygps'] + cols

    parts, k = [], 0
    for (date, fid), rows in selected.groupby(['date', 'flight_id']):
        pq = paths.m00_parquets(run_root) / date / f"flight_{fid}_prepared.parquet"
        if not pq.exists():
            continue
        eff, k = lag_effect(pd.read_parquet(pq, columns=need), lag_s, tuple(cols))
        eff = eff[eff['line_id'].isin(rows['line_id']) & eff['line_valid']]
        parts.append(eff.dropna(subset=['Xgps', 'Ygps']))
    if not parts:
        return

    if k == 0:
        print(f"  Lag effect: {lag_s:+.3f} s is below one sample (0.1 s); nothing would change.")
        return
    eff = pd.concat(parts, ignore_index=True)

    stats = {}
    print(f"\n  Effect of shifting {k} samples ({lag_s:+.3f} s), |after − before| per point:")
    for c in cols:
        a = eff[f'd_{c}'].abs().dropna()
        stats[c] = {
            'median_nT': float(a.median()),
            'p95_nT':    float(a.quantile(0.95)),
            'p99_nT':    float(a.quantile(0.99)),
            'max_nT':    float(a.max()),
        }
        print(f"    {c}: median {stats[c]['median_nT']:.2f} nT | p95 {stats[c]['p95_nT']:.2f} "
              f"| p99 {stats[c]['p99_nT']:.2f} | max {stats[c]['max_nT']:.1f}")

    report_path = out_root / 'lag_report.json'
    if report_path.exists():
        with open(report_path) as f:
            report = json.load(f)
        report['effect_k_samples'] = k
        report['effect_nT'] = stats
        with open(report_path, 'w') as f:
            json.dump(report, f, indent=2)

    vmax   = float(np.nanmax([eff[f'd_{c}'].abs().quantile(0.99) for c in cols]))
    aspect = 1.0 / np.cos(np.radians(eff['Ygps'].mean()))
    fig, axes = plt.subplots(1, 2, figsize=(16, 7))
    for ax, c in zip(axes, cols):
        valid = eff[['Xgps', 'Ygps', f'd_{c}']].dropna()
        valid = valid.iloc[np.argsort(valid[f'd_{c}'].abs().values)]   # largest changes on top
        sc = ax.scatter(valid['Xgps'], valid['Ygps'], c=valid[f'd_{c}'], s=0.5,
                        cmap=SURVEY_CMAP, vmin=-vmax, vmax=vmax, rasterized=True)
        cb = plt.colorbar(sc, ax=ax, shrink=0.8)
        cb.set_label('nT (after − before)', fontsize=8)
        ax.set_aspect(aspect)
        ax.set_title(f"{c}: median {stats[c]['median_nT']:.2f} nT, "
                     f"max {stats[c]['max_nT']:.1f} nT", fontsize=10)
        ax.set_xlabel('Longitude (°)', fontsize=8)
        ax.set_ylabel('Latitude (°)', fontsize=8)
        ax.grid(alpha=0.3)
    fig.suptitle(f"Change in the magnetic value at each point if the lag were applied "
                 f"({lag_s:+.3f} s = {k} samples; colour scale clipped at the 99th percentile)",
                 fontsize=11)
    plt.tight_layout()
    out_path = out_root / 'lag_effect_map.png'
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f"  Lag effect map: {out_path.relative_to(PROJECT_ROOT)}")


def write_lag_summary(lag_dir: Path) -> None:
    """
    Plain-language summary of steps 1-2, printed and saved as lag_summary.txt:
    what was measured, what was (not) changed in the data, and what the lag would change.
    Reads lag_report.json, so it must run after plot_lag_effect.
    """
    with open(lag_dir / 'lag_report.json') as f:
        r = json.load(f)
    decision = r['decision']
    lag, tol = r['lag_median_s'], r['lag_tolerable_s']
    v        = r['velocity_median_ms']
    k        = int(r.get('effect_k_samples', 0))
    eff      = r.get('effect_nT')

    L = ["GPS-magnetometer lag - summary", "=" * 31, ""]
    if decision == 'LAG_UNKNOWN':
        L += ["Measured lag : could not be measured (no line flown in both directions)"]
    else:
        L += [f"Measured lag : {lag:+.3f} s  (median of {int(r['n_pairs'])} lines flown in both directions)",
              f"               = {abs(lag) * v:.1f} m of position error at {v:.0f} m/s",
              f"Tolerance    : {tol:.3f} s  (= {tol * v:.0f} m, a quarter of the line spacing)"]
    L += [f"Decision     : {decision}", ""]

    L += ["What this correction is",
          "  It is systematic: the magnetometer delay is the same for every reading, so one",
          "  value is measured for the whole campaign and applies to all flights. It moves the",
          "  GPS coordinates (Xgps, Ygps, Zgps) a few samples along the flight direction.",
          "  The magnetic values and the time are never changed.", ""]

    L += ["What was done in this run"]
    if decision == 'LAG_SIGNIFICANT':
        L += [f"  The GPS coordinates were shifted by {k} samples. The last {k} samples of each",
              "  flight lost their position and are marked line_valid = False. lag_applied = True."]
    elif decision == 'LAG_NEGLIGIBLE':
        L += ["  Nothing. The lag is below the tolerance, so the data were left exactly as they",
              "  are: coordinates unchanged, lag_applied = False."]
    else:
        L += ["  Nothing. No lag could be measured, so the data were left exactly as they are:",
              "  coordinates unchanged, lag_applied = False."]
    L += [""]

    if eff:
        verb = "changes" if decision == 'LAG_SIGNIFICANT' else "would change"
        worst = {m: max(s[m] for s in eff.values())
                 for m in ('median_nT', 'p95_nT', 'max_nT')}
        L += [f"How much it {verb} the data (lag_effect_map.png)",
              f"  Shifting {k} samples ({abs(lag) * v:.1f} m), the magnetic value at a point {verb} by:",
              f"  median {worst['median_nT']:.2f} nT, 95 % of the points under {worst['p95_nT']:.2f} nT,"
              f" maximum {worst['max_nT']:.1f} nT."]

    text = "\n".join(L) + "\n"
    (lag_dir / 'lag_summary.txt').write_text(text, encoding='utf-8')
    print("\n" + text)


def export_step_output(
    selected: pd.DataFrame,
    run_root: Path,
    out_root: Path,
    step_name: str,
    cols: list[str],
) -> None:
    """
    Generate a per-step GeoPackage and map PNG showing the columns produced
    at this correction step (typically: input column + output column).

    Files are named step_<step_name>.gpkg / step_<step_name>_map.png so they
    never overwrite outputs from other steps.

    Parameters
    ----------
    cols : columns to export, in order. First = before correction, last = after.
    """
    parts = []
    for _, row in selected.iterrows():
        pq = paths.m02_parquets(run_root) / row['date'] / f"flight_{row['flight_id']}_m02.parquet"
        if not pq.exists():
            continue
        df  = pd.read_parquet(pq)
        seg = df[(df['line_id'] == row['line_id']) & df['line_valid']].copy()
        if not seg.empty:
            parts.append(seg)

    if not parts:
        return

    df_all   = pd.concat(parts, ignore_index=True)
    df_all   = df_all.dropna(subset=['Xgps', 'Ygps'])
    available = [c for c in cols if c in df_all.columns]
    if not available:
        return

    # Difference "after − before" (last column minus first), shown as an extra panel/layer
    show_diff = len(available) >= 2
    if show_diff:
        df_all['delta'] = df_all[available[-1]] - df_all[available[0]]
    plot_cols = available + (['delta'] if show_diff else [])

    geometry = [Point(lon, lat) for lon, lat in zip(df_all['Xgps'], df_all['Ygps'])]
    id_base  = df_all[['flight_id', 'line_id']].copy()

    # ── GeoPackage ────────────────────────────────────────────────────────────
    step_dir  = out_root / f'step_{step_name}'
    step_dir.mkdir(parents=True, exist_ok=True)
    gpkg_path = step_dir / f'step_{step_name}.gpkg'
    if gpkg_path.exists():
        gpkg_path.unlink()
    first = True
    for col in plot_cols:
        sub  = id_base.copy()
        sub[col] = df_all[col].values
        gdf  = gpd.GeoDataFrame(sub, geometry=geometry, crs='EPSG:4326')
        gdf.to_file(gpkg_path, driver='GPKG', layer=col, mode='w' if first else 'a')
        first = False
    print(f"  Step GeoPackage: {gpkg_path.relative_to(PROJECT_ROOT)}")

    # ── Map PNG ───────────────────────────────────────────────────────────────
    lat_mean = df_all['Ygps'].mean()
    aspect   = 1.0 / np.cos(np.radians(lat_mean))
    n        = len(plot_cols)
    fig, axes = plt.subplots(1, n, figsize=(9 * n, 7))
    if n == 1:
        axes = [axes]

    sym_cols = {'Mag1_Diurnal', 'Mag2_Diurnal', 'Mag1_IGRF', 'Mag2_IGRF',
                'Mag1_IGRF_head', 'Mag2_IGRF_head', 'Mag_IGRF_head',
                'Mag_IGRF_head_level', 'Mag_Final', 'delta'}

    for ax, col in zip(axes, plot_cols):
        valid = df_all[['Xgps', 'Ygps', col]].dropna()
        p2, p98 = np.nanpercentile(valid[col], [2, 98])
        if col in sym_cols:
            vabs = max(abs(p2), abs(p98))
            vmin, vmax, cmap = -vabs, vabs, SURVEY_CMAP
        else:
            vmin, vmax, cmap = p2, p98, SURVEY_CMAP
        sc = ax.scatter(valid['Xgps'], valid['Ygps'], c=valid[col],
                        s=0.4, cmap=cmap, vmin=vmin, vmax=vmax, rasterized=True)
        cb = plt.colorbar(sc, ax=ax, shrink=0.8)
        cb.set_label('nT', fontsize=7)
        ax.set_aspect(aspect)
        ax.set_title(f'Δ = {available[-1]} − {available[0]}' if col == 'delta' else col,
                     fontsize=9)
        ax.set_xlabel('Longitude (°)', fontsize=7)
        ax.set_ylabel('Latitude (°)', fontsize=7)
        ax.grid(alpha=0.3)

    fig.suptitle(f'Step {step_name}: {" → ".join(available)}', fontsize=10)
    plt.tight_layout()
    map_path = step_dir / f'step_{step_name}_map.png'
    fig.savefig(map_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f"  Step map:        {map_path.relative_to(PROJECT_ROOT)}")

    # ── Per-line statistics of the change (after − before) ────────────────────
    if show_diff:
        stats = (df_all.groupby(['flight_id', 'line_id'])['delta']
                 .agg(mean='mean', std='std', max_abs=lambda s: s.abs().max())
                 .reset_index())
        stats_path = step_dir / f'step_{step_name}_line_stats.csv'
        stats.to_csv(stats_path, index=False)
        print(f"  Line stats:      {stats_path.relative_to(PROJECT_ROOT)}")
        print(f"  Change (after − before): mean {df_all['delta'].mean():+.3f} nT, "
              f"max |Δ| {df_all['delta'].abs().max():.3f} nT")
    write_readme(step_dir, step_name)


def export_geopackage(
    selected: pd.DataFrame,
    run_root: Path,
    out_path: Path,
    parquet_suffix: str = '_m02',
) -> None:
    """
    Export all selected lines from the m02 parquets as a consolidated
    GeoPackage (EPSG:4326). One layer per magnetic column.
    """
    # All magnetic columns in processing order, export whichever exist in the parquet
    mag_cols = [
        'Mag1',               'Mag2',               # raw
        'Mag1C',              'Mag2C',               # compensated (aircraft removed)
        'MagL',               'MagLC',               # gradient
        'Mag1_Diurnal',       'Mag2_Diurnal',        # after step 3
        'Mag1_IGRF',          'Mag2_IGRF',           # after step 4
        'Mag1_IGRF_head',     'Mag2_IGRF_head',      # after step 5
        'Mag_IGRF_head',                             # after step 6 (average)
        'Mag_IGRF_head_level',                       # after step 7
        'Mag_Final',                                 # after step 8
    ]
    id_cols  = ['flight_id', 'line_id', 'lag_applied']

    parts = []
    for _, row in selected.iterrows():
        pq = paths.m02_parquets(run_root) / row['date'] / f"flight_{row['flight_id']}{parquet_suffix}.parquet"
        if not pq.exists():
            continue
        df  = pd.read_parquet(pq)
        seg = df[(df['line_id'] == row['line_id']) & df['line_valid']].copy()
        if not seg.empty:
            parts.append(seg)

    if not parts:
        print("  [GeoPackage] No segments found, skipping.")
        return

    df_all   = pd.concat(parts, ignore_index=True)
    df_all   = df_all.dropna(subset=['Xgps', 'Ygps'])
    geometry = [Point(lon, lat) for lon, lat in zip(df_all['Xgps'], df_all['Ygps'])]

    keep_ids = [c for c in id_cols if c in df_all.columns]
    base     = df_all[keep_ids + ['Xgps', 'Ygps']].copy()

    if out_path.exists():
        out_path.unlink()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    first = True
    for col in mag_cols:
        if col not in df_all.columns:
            continue
        sub = base.copy()
        sub[col] = df_all[col].values
        gdf  = gpd.GeoDataFrame(sub, geometry=geometry, crs='EPSG:4326')
        mode = 'w' if first else 'a'
        gdf.to_file(out_path, driver='GPKG', layer=col, mode=mode)
        first = False

    print(f"  GeoPackage: {out_path.relative_to(PROJECT_ROOT)}  "
          f"({len(df_all):,} points, {df_all['line_id'].nunique()} lines)")


IMPLEMENTED_STEPS = {1, 2, 3, 4, 5, 6, 7, 8}


def main(target_date: str | None = None, steps: set[int] | None = None) -> None:
    if steps is None:
        steps = IMPLEMENTED_STEPS

    cfg          = load_config()
    campaign     = cfg['campaign']['name']
    run_name     = cfg['campaign']['run_name']
    run_root = paths.run_dir(cfg)
    out_root     = paths.module_dir(cfg, 'm02')
    out_root.mkdir(parents=True, exist_ok=True)
    lag_dir      = out_root / 'step_01_02_lag'

    print(f"Campaign : {campaign}")
    print(f"Run      : {run_name}")
    print(f"Steps    : {sorted(steps)}")

    line_sel = load_line_selection(paths.line_selection_path(cfg))
    selected = line_sel[line_sel['selected'] == True].copy()
    if target_date:
        selected = selected[selected['date'] == target_date]
    if selected.empty:
        print("No selected lines to process.")
        return
    print(f"Selected segments: {len(selected)}")

    flights = selected[['date', 'flight_id']].drop_duplicates()

    # ── Steps 1–2: Lag correction ─────────────────────────────────────────────
    if 1 in steps or 2 in steps:
        print("\n── Step 1: GPS–magnetometer lag estimation ─────────────────────────")
        # All lines of line_selection.csv, selected or not: the lines flown twice in opposite
        # directions are what the lag test needs, and only one of each pair is selected.
        lag_cols = ['flight_id', 'line_id', 'line_valid', 'Xgps', 'Ygps', 'M3clk',
                    'Mag1C', 'Mag2C', 'Yaw']
        parts = []
        for (date, fid), rows in line_sel.groupby(['date', 'flight_id']):
            pq = paths.m00_parquets(run_root) / date / f"flight_{fid}_prepared.parquet"
            if not pq.exists():
                print(f"  Not found: {pq}")
                continue
            df  = pd.read_parquet(pq, columns=lag_cols)
            seg = df[df['line_id'].isin(rows['line_id']) & df['line_valid']]
            if not seg.empty:
                parts.append(seg)

        if not parts:
            print("No segments loaded: cannot estimate lag.")
            return

        df_all     = pd.concat(parts, ignore_index=True)
        print(f"  {len(df_all):,} valid rows from {len(parts)} segments")
        lag_result = estimate_lag(df_all, cfg)

        lag_dir.mkdir(parents=True, exist_ok=True)
        report_path = lag_dir / 'lag_report.json'
        with open(report_path, 'w') as f:
            json.dump(
                {k: float(v) if hasattr(v, '__float__') else v
                 for k, v in lag_result.items()},
                f, indent=2,
            )
        print(f"  Lag report: {report_path.relative_to(PROJECT_ROOT)}")

        print("\n── Step 2: Applying lag correction ────────────────────────────────")
        for _, frow in flights.iterrows():
            date   = frow['date']
            fid    = frow['flight_id']
            pq_in  = paths.m00_parquets(run_root) / date / f"flight_{fid}_prepared.parquet"
            pq_out = paths.m02_parquets(run_root) / date / f"flight_{fid}_m02.parquet"

            if not pq_in.exists():
                print(f"  Skipping {date}/flight_{fid}: M0 parquet not found")
                continue

            df_full = pd.read_parquet(pq_in)
            if lag_result['decision'] == 'LAG_SIGNIFICANT':
                df_out = apply_lag(df_full, lag_result['lag_median_s'])
            else:
                df_out = df_full.copy()
                df_out['lag_applied'] = False

            pq_out.parent.mkdir(parents=True, exist_ok=True)
            df_out.to_parquet(pq_out, index=False)
            print(f"  Saved: {pq_out.relative_to(PROJECT_ROOT)}")

        print(f"\n  Lag decision : {lag_result['decision']}")
        print(f"  Lag value    : {lag_result['lag_median_s']:+.3f} s")

        plot_lag_diagnostic(df_all, lag_result, lag_dir)
        plot_lag_effect(selected, run_root, lag_result, lag_dir)
        write_lag_summary(lag_dir)
        write_readme(lag_dir, '01_02_lag')
    else:
        # Load lag result from previous run if skipping steps 1-2
        report_path = lag_dir / 'lag_report.json'
        if report_path.exists():
            with open(report_path) as f:
                lag_result = json.load(f)
        else:
            lag_result = {'decision': 'LAG_UNKNOWN', 'lag_median_s': 0.0}

    # ── Step 3: Diurnal correction ────────────────────────────────────────────
    if 3 in steps:
        print("\n── Step 3: Diurnal correction ───────────────────────────────────────")
        run_diurnal_step(
            selected, flights, run_root,
            out_root / 'step_03_diurnal',
            paths.raw_dir(cfg),
            cfg['magnetics']['diurnal_reference_nT'],
            PROJECT_ROOT / cfg['magnetics']['base_station_supplement'],
            cfg['magnetics']['base_station_use'],
            cfg['magnetics']['base_filter_window_s'],
            # optional, relative to campaign.raw_data_path; without it the files are searched everywhere
            (paths.raw_dir(cfg) / cfg['magnetics']['base_station_dir'])
            if cfg['magnetics'].get('base_station_dir') else None,
        )
        write_readme(out_root / 'step_03_diurnal', '03_diurnal')

    # ── Step 4: IGRF removal ──────────────────────────────────────────────────
    if 4 in steps:
        print("\n── Step 4: IGRF removal ─────────────────────────────────────────────")

        for _, frow in flights.iterrows():
            date = frow['date']
            fid  = frow['flight_id']
            pq   = paths.m02_parquets(run_root) / date / f"flight_{fid}_m02.parquet"

            if not pq.exists():
                print(f"  Skipping {date}/flight_{fid}: m02 parquet not found, run steps 1,2,3 first")
                continue

            df_full = pd.read_parquet(pq)

            if 'Mag1_Diurnal' not in df_full.columns:
                print(f"  Skipping {date}/flight_{fid}: Mag1_Diurnal not found, run step 3 first")
                continue

            df_out = apply_igrf(df_full, date, cfg['magnetics']['igrf_model'])
            df_out.to_parquet(pq, index=False)
            print(f"  Updated: {pq.relative_to(PROJECT_ROOT)}")

        export_step_output(selected, run_root, out_root,
                           '04_igrf', ['Mag1_Diurnal', 'Mag1_IGRF'])

    # ── Step 5: Heading correction ────────────────────────────────────────────
    if 5 in steps:
        print("\n── Step 5: Heading correction ───────────────────────────────────────")

        # Estimate bias from all selected lines combined
        parts_h = []
        for _, row in selected.iterrows():
            pq = paths.m02_parquets(run_root) / row['date'] / f"flight_{row['flight_id']}_m02.parquet"
            if not pq.exists():
                continue
            df  = pd.read_parquet(pq)
            seg = df[(df['line_id'] == row['line_id']) & df['line_valid']].copy()
            if not seg.empty:
                parts_h.append(seg)

        if not parts_h:
            print("  No segments loaded: skipping heading correction.")
        else:
            df_all_h = pd.concat(parts_h, ignore_index=True)

            if 'Mag1_IGRF' not in df_all_h.columns:
                print("  Mag1_IGRF not found: run step 4 first.")
            else:
                biases = {}
                for col in ('Mag1_IGRF', 'Mag2_IGRF'):
                    if col in df_all_h.columns:
                        print(f"  [HEADING] {col}")
                        biases[col] = estimate_heading_bias(df_all_h, col=col)

                for _, frow in flights.iterrows():
                    date = frow['date']
                    fid  = frow['flight_id']
                    pq   = paths.m02_parquets(run_root) / date / f"flight_{fid}_m02.parquet"
                    if not pq.exists():
                        continue
                    df_full = pd.read_parquet(pq)
                    df_out  = apply_heading(df_full, biases)
                    df_out.to_parquet(pq, index=False)
                    print(f"  Updated: {pq.relative_to(PROJECT_ROOT)}")

                export_step_output(selected, run_root, out_root,
                                   '05_heading', ['Mag1_IGRF', 'Mag1_IGRF_head'])

                summary = heading_summary(df_all_h, biases)
                print(summary)
                head_dir = out_root / 'step_05_heading'
                head_dir.mkdir(parents=True, exist_ok=True)
                (head_dir / 'heading_summary.txt').write_text(summary, encoding='utf-8')

    # ── Step 6: Sensor average ────────────────────────────────────────────────
    if 6 in steps:
        print("\n── Step 6: Sensor average ───────────────────────────────────────────")

        for _, frow in flights.iterrows():
            date = frow['date']
            fid  = frow['flight_id']
            pq   = paths.m02_parquets(run_root) / date / f"flight_{fid}_m02.parquet"

            if not pq.exists():
                print(f"  Skipping {date}/flight_{fid}: m02 parquet not found, run steps 1-5 first")
                continue

            df_full = pd.read_parquet(pq)

            if 'Mag1_IGRF_head' not in df_full.columns:
                print(f"  Skipping {date}/flight_{fid}: Mag1_IGRF_head not found, run step 5 first")
                continue

            df_out = apply_sensor_average(df_full, mode=cfg['magnetics'].get('sensor_average', 'auto'))
            df_out.to_parquet(pq, index=False)
            print(f"  Updated: {pq.relative_to(PROJECT_ROOT)}")

        export_step_output(selected, run_root, out_root,
                           '06_average', ['Mag1_IGRF_head', 'Mag2_IGRF_head', 'Mag_IGRF_head'])

    # ── Step 7: Tie-line levelling ────────────────────────────────────────────
    if 7 in steps:
        print("\n── Step 7: Tie-line levelling ───────────────────────────────────────")

        # Load all lines (production + tie) from all flights
        parts_lev = []
        for _, frow in flights.iterrows():
            pq = paths.m02_parquets(run_root) / frow['date'] / f"flight_{frow['flight_id']}_m02.parquet"
            if not pq.exists():
                continue
            df = pd.read_parquet(pq)
            on = df[df['line_id'].notna() & df['line_valid']].copy()
            if not on.empty:
                parts_lev.append(on)

        if not parts_lev:
            print("  No data loaded: skipping levelling.")
        else:
            df_all_lev = pd.concat(parts_lev, ignore_index=True)

            if 'Mag_IGRF_head' not in df_all_lev.columns:
                print("  Mag_IGRF_head not found: run step 6 first.")
            else:
                offsets = compute_crossover_offsets(df_all_lev, col='Mag_IGRF_head')

                for _, frow in flights.iterrows():
                    date = frow['date']
                    fid  = frow['flight_id']
                    pq   = paths.m02_parquets(run_root) / date / f"flight_{fid}_m02.parquet"
                    if not pq.exists():
                        continue
                    df_full = pd.read_parquet(pq)
                    df_out  = apply_levelling(df_full, offsets, col='Mag_IGRF_head')
                    df_out.to_parquet(pq, index=False)
                    print(f"  Updated: {pq.relative_to(PROJECT_ROOT)}")

                export_step_output(selected, run_root, out_root,
                                   '07_levelling', ['Mag_IGRF_head', 'Mag_IGRF_head_level'])

    # ── Step 8: Micro-levelling ───────────────────────────────────────────────
    if 8 in steps:
        print("\n── Step 8: Micro-levelling ──────────────────────────────────────────")

        parts_ml = []
        for _, row in selected.iterrows():
            pq = paths.m02_parquets(run_root) / row['date'] / f"flight_{row['flight_id']}_m02.parquet"
            if not pq.exists():
                continue
            df  = pd.read_parquet(pq)
            seg = df[(df['line_id'] == row['line_id']) & df['line_valid']].copy()
            if not seg.empty:
                parts_ml.append(seg)

        if not parts_ml:
            print("  No data loaded: skipping micro-levelling.")
        else:
            df_all_ml = pd.concat(parts_ml, ignore_index=True)

            if 'Mag_IGRF_head_level' not in df_all_ml.columns:
                print("  Mag_IGRF_head_level not found: run step 7 first.")
            else:
                line_spacing_m = cfg['survey_design']['line_spacing_m']
                clip_sigma     = cfg['magnetics'].get('microlevel_clip_sigma', 3.0)   # project.yaml, optional
                df_corrected   = apply_microlevelling(df_all_ml, line_spacing_m, clip_sigma=clip_sigma)

                # Write Mag_Final back to each flight parquet
                for (fid, lid), seg in df_corrected.groupby(['flight_id', 'line_id']):
                    # Find the date for this flight
                    date_rows = selected[selected['flight_id'] == fid]
                    if date_rows.empty:
                        continue
                    date = date_rows.iloc[0]['date']
                    pq   = paths.m02_parquets(run_root) / date / f"flight_{fid}_m02.parquet"
                    if not pq.exists():
                        continue
                    df_full = pd.read_parquet(pq)
                    # seg holds only the valid rows of the line, so the mask must too
                    df_full.loc[
                        (df_full['line_id'] == lid) & df_full['line_valid'], 'Mag_Final'
                    ] = seg['Mag_Final'].values
                    df_full.to_parquet(pq, index=False)

                print(f"  Mag_Final written to all flight parquets.")
                export_step_output(selected, run_root, out_root,
                                   '08_microlevelling',
                                   ['Mag_IGRF_head_level', 'Mag_Final'])

    # ── Consolidated GeoPackage + map (final product, only with the last step) ─
    if 8 in steps:
        print("\n── Consolidated GeoPackage ─────────────────────────────────────────")
        export_geopackage(selected, run_root, out_root / 'campaign_m02.gpkg')

        print("\n── Campaign map ────────────────────────────────────────────────────")
        plot_campaign_map(selected, run_root, lag_result, out_root / 'campaign_m02_map.png')
        write_readme(out_root, 'campaign')

        sep = '─' * 55
        print(f"\n{sep}")
        print(f"  GeoPackage  : {out_root / 'campaign_m02.gpkg'}")
        print(f"  Campaign map: {out_root / 'campaign_m02_map.png'}")
        print(f"{sep}")

    # ── Size of each correction: how much every step changed the data (nT) ────
    if steps & {3, 4, 5, 6, 7, 8}:
        print("\n── Size of each correction ─────────────────────────────────────────")
        try:
            write_impact(selected, run_root, out_root, campaign)
        except Exception as exc:     # a documentation side product must not break the run
            print(f"  [IMPACT] could not be written: {exc}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='M2 magnetic corrections')
    parser.add_argument('date', nargs='?', default=None,
                        help='Process one day only (DD.MM.YYYY)')
    parser.add_argument('--steps', default=None,
                        help='Comma-separated steps to run, e.g. 1,2 or 3 or 1,2,3')
    args = parser.parse_args()

    steps = None
    if args.steps:
        steps = {int(s.strip()) for s in args.steps.split(',')}
        # steps 1 and 2 are always together
        if 1 in steps or 2 in steps:
            steps |= {1, 2}

    main(target_date=args.date, steps=steps)
