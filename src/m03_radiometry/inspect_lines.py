"""
Module 3, step 1: per-line inspection of the spectrometer (SPC) data.

Looks at what the spectrometer recorded on each SELECTED line (line_selection.csv,
selected = True) before anything is processed in GammAn:

  Per line (one folder each, with detail.png):
    1. Altitude (Sralt) with the radiometric height limit; points above it in red
    2. Temperature (Stemp) and pressure (Sbaro)
    3. Live-time fraction (detector dead time)
    4. Gain (Sa0, Sa1): stability of the spectral calibration
    5. Window counts Sk, Su, Sth
    6. Mean spectrum of the line (256 channels, log scale)

  For the whole selection:
    lines_summary.csv       one row per line
    maps_points/map_K.png, map_U.png, map_Th.png      window counts (cps), one point per sample
    maps_filled/map_K_filled.png ...                  the same, interpolated between the lines
    maps_points/map_above_threshold.png               points above the height limit

IMPORTANT: Sk, Su, Sth are the counts per energy window recorded in real time (cps).
They are NOT concentrations (% / ppm): there is no altitude, radon or calibration
correction yet. Use them to see contrast and to spot problems, not as final values.

Sralt is recorded in feet; it is converted to metres here before comparing with the limit.

Points used: the valid points of M0 (line_valid = True) of each selected line, one per
second (the SPC rate). The height limit is radiometry.max_altitude_m in project.yaml.
Smoothing windows: radiometry.smooth_window_sralt / smooth_window_env (default 5 s).

Usage
-----
    python -m src.m03_radiometry.inspect_lines                       # all selected lines
    python -m src.m03_radiometry.inspect_lines 22.04.2022            # one day
    python -m src.m03_radiometry.inspect_lines 22.04.2022 00427      # one flight
    python -m src.m03_radiometry.inspect_lines 22.04.2022 00427 10010  # one line
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')                       # figures are only saved, never shown
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.utils.colormaps import SURVEY_CMAP
from src.utils.grid_fill import fill_lonlat
from src.m00_preparation.read_survey_nav import RALT_TO_M
from src.m03_radiometry.read_spc import read_spc
from src.m03_radiometry.smooth_env import smooth_env

CHANNELS = [f'ch{i:03d}' for i in range(256)]
LIVETIME_MIN = 0.99          # below this the detector loses pulses (same value as inspect_spc.py)


def load_config() -> dict:
    return paths.load_config()      # config/project.yaml or the file in PROJECT_CONFIG


def load_selection(path: Path, date, flight, line) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"line_selection.csv not found at {path}\n"
                                "Run build_line_selection.py first.")
    sel = pd.read_csv(path, dtype={'flight_id': str})
    sel['flight_id'] = sel['flight_id'].str.zfill(5)
    sel = sel[sel['selected'].astype(str).str.lower() == 'true']
    if date:
        sel = sel[sel['date'] == date]
    if flight:
        sel = sel[sel['flight_id'] == flight]
    if line is not None:
        sel = sel[sel['line_id'] == line]
    return sel.reset_index(drop=True)


def along_track_km(seg: pd.DataFrame) -> np.ndarray:
    lon, lat = np.radians(seg['Sxgps'].values), np.radians(seg['Sygps'].values)
    dlat, dlon = np.diff(lat), np.diff(lon)
    step = 6371.0 * np.sqrt(dlat ** 2 + (np.cos((lat[:-1] + lat[1:]) / 2) * dlon) ** 2)
    return np.concatenate([[0.0], np.nancumsum(step)])


def line_points(parquet: Path, spc: pd.DataFrame, line_id: int) -> pd.DataFrame:
    """
    1 Hz SPC rows of one line: the M2clk values of its valid M0 points, taken
    from the raw SPC file (which also has live time and the spectrum).
    """
    pq = pd.read_parquet(parquet, columns=['line_id', 'line_valid', 'M2clk'])
    on = pq[(pq['line_id'] == line_id) & pq['line_valid'] & pq['M2clk'].notna()]
    clocks = pd.Index(on['M2clk'].unique())
    seg = spc[spc['M2clk'].isin(clocks)].sort_values('M2clk').copy()
    return seg.dropna(subset=['Sxgps', 'Sygps']).reset_index(drop=True)


def plot_line(seg: pd.DataFrame, flight: str, line_id: int, max_alt_m: float,
              win_alt: int, win_env: int, out_path: Path) -> dict:
    """Six-panel figure for one line. Returns the numbers of its summary row."""
    seg = smooth_env(seg, win_alt, win_env)
    x = along_track_km(seg)
    alt = seg['Sralt_smooth'].values * RALT_TO_M       # Sralt is in FEET in the raw data
    above = alt > max_alt_m
    n_above, n_tot = int(above.sum()), int(np.isfinite(alt).sum())

    fig = plt.figure(figsize=(13, 17))
    gs = fig.add_gridspec(6, 1, hspace=0.35, left=0.08, right=0.92, top=0.95, bottom=0.04)
    axes = [fig.add_subplot(gs[0, 0])]
    axes += [fig.add_subplot(gs[i, 0], sharex=axes[0]) for i in range(1, 5)]
    ax_sp = fig.add_subplot(gs[5, 0])
    for a in axes[:-1]:
        plt.setp(a.get_xticklabels(), visible=False)
    fig.suptitle(f"M3 inspection: flight {flight}  ·  line {line_id}", fontsize=13, fontweight='bold')

    ax = axes[0]                                              # 1. altitude
    ax.plot(x, seg['Sralt'] * RALT_TO_M, color='0.6', lw=0.7, label='Sralt raw')
    ax.plot(x, alt, color='steelblue', lw=1.0, label=f'Sralt smoothed ({win_alt} s)')
    ax.axhline(max_alt_m, color='red', ls='--', lw=1.0, label=f'Height limit {max_alt_m:.0f} m')
    if n_above:
        ax.scatter(x[above], alt[above], color='red', s=8, zorder=5)
    ax.text(0.01, 0.95, f'Points above {max_alt_m:.0f} m: {n_above} of {n_tot} '
            f'({100 * n_above / max(n_tot, 1):.1f} %)', transform=ax.transAxes, va='top',
            fontsize=8, fontweight='bold', color='red' if n_above else 'seagreen')
    ax.set_ylabel('Altitude (m)')
    ax.legend(fontsize=7, loc='upper right', ncol=3)

    ax = axes[1]                                              # 2. temperature + pressure
    ax.plot(x, seg['Stemp_smooth'], color='tab:red', lw=1.0, label='Stemp (°C)')
    ax.set_ylabel('Temperature (°C)', color='tab:red')
    ax2 = ax.twinx()
    ax2.plot(x, seg['Sbaro_smooth'], color='tab:blue', lw=1.0, label='Sbaro')
    ax2.set_ylabel('Pressure (Sbaro)', color='tab:blue')

    ax = axes[2]                                              # 3. live time
    ax.plot(x, seg['livetime_frac'], color='tab:green', lw=0.9)
    ax.axhline(LIVETIME_MIN, color='red', ls='--', lw=0.9, label=f'Minimum {LIVETIME_MIN}')
    ax.set_ylabel('Live time (Slive / Sreal)')
    ax.legend(fontsize=7, loc='lower right')

    ax = axes[3]                                              # 4. gain
    ax.plot(x, seg['Sa0'], color='tab:purple', lw=0.9, label='Sa0')
    ax.set_ylabel('Sa0', color='tab:purple')
    ax2 = ax.twinx()
    ax2.plot(x, seg['Sa1'], color='tab:orange', lw=0.9, label='Sa1')
    ax2.set_ylabel('Sa1', color='tab:orange')

    ax = axes[4]                                              # 5. window counts
    for col, color in [('Sk', 'tab:blue'), ('Su', 'tab:orange'), ('Sth', 'tab:green')]:
        ax.plot(x, seg[col], color=color, lw=0.8, label=col)
    ax.set_ylabel('Window counts (cps)')
    ax.set_xlabel('Along-track distance (km)')
    ax.legend(fontsize=7, loc='upper right', ncol=3)

    mean_sp = seg[CHANNELS].apply(pd.to_numeric, errors='coerce').mean()
    ax_sp.semilogy(range(256), mean_sp.clip(lower=0.01), color='black', lw=0.9)   # 6. spectrum
    ax_sp.set_xlabel('Channel (0-255)')
    ax_sp.set_ylabel('Mean counts per second')
    ax_sp.set_title('Mean spectrum of the line', fontsize=9)

    for a in axes + [ax_sp]:
        a.grid(True, alpha=0.3)
        a.tick_params(labelsize=7)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=130, bbox_inches='tight')
    plt.close(fig)

    return {
        'n_seconds': n_tot,
        'alt_mean_m': round(float(np.nanmean(alt)), 1),
        'alt_max_m': round(float(np.nanmax(alt)), 1),
        'n_above': n_above,
        'pct_above': round(100 * n_above / max(n_tot, 1), 1),
        'stemp_mean_C': round(float(seg['Stemp_smooth'].mean()), 1),
        'sbaro_mean': round(float(seg['Sbaro_smooth'].mean()), 1),
        'livetime_min': round(float(seg['livetime_frac'].min()), 3),
        'Sk_mean_cps': round(float(seg['Sk'].mean()), 1),
        'Su_mean_cps': round(float(seg['Su'].mean()), 1),
        'Sth_mean_cps': round(float(seg['Sth'].mean()), 1),
    }


def plot_maps(points: pd.DataFrame, max_alt_m: float, out_dir: Path, prefix: str) -> None:
    """
    Window-count maps (K, U, Th) in two versions and the map of points above the height limit.

        maps_points/map_K.png ...        every sample drawn as a point
        maps_filled/map_K_filled.png ... the same, interpolated between the lines (60 m grid,
                                         cells farther than 300 m from a sample left empty)
        maps_points/map_above_threshold.png

    Both versions use the project colour scale (src/utils/colormaps.py) and the same limits (P2-P98).
    Values between lines in the filled version are interpolated, not measured.
    """
    dir_points, dir_filled = out_dir / 'maps_points', out_dir / 'maps_filled'
    dir_points.mkdir(parents=True, exist_ok=True)
    dir_filled.mkdir(parents=True, exist_ok=True)
    aspect = 1.0 / np.cos(np.radians(points['Sygps'].mean()))

    for col, name in [('Sk', 'K'), ('Su', 'U'), ('Sth', 'Th')]:
        v = points.dropna(subset=[col, 'Sxgps', 'Sygps'])
        lo, hi = np.nanpercentile(v[col], [2, 98])
        gx, gy, grid, _, _ = fill_lonlat(v['Sxgps'], v['Sygps'], v[col])
        for filled in (False, True):
            fig, ax = plt.subplots(figsize=(10, 8))
            if filled:
                sc = ax.pcolormesh(gx, gy, grid, cmap=SURVEY_CMAP, vmin=lo, vmax=hi, shading='nearest', rasterized=True)
            else:
                sc = ax.scatter(v['Sxgps'], v['Sygps'], c=v[col], s=1, cmap=SURVEY_CMAP, vmin=lo, vmax=hi, rasterized=True)
            plt.colorbar(sc, ax=ax, shrink=0.8).set_label(f'{col} window counts (cps)')
            ax.set_aspect(aspect)
            ax.set_title(f'{name}: preliminary window counts (cps), NOT concentrations'
                         f'{"  (filled: interpolated between lines)" if filled else ""}\n'
                         f'{len(v):,} points on selected lines, colour limits = P2-P98 ({lo:.0f}-{hi:.0f})', fontsize=9)
            ax.set_xlabel('Longitude (°)'); ax.set_ylabel('Latitude (°)'); ax.grid(alpha=0.3)
            target = dir_filled / f'{prefix}map_{name}_filled.png' if filled else dir_points / f'{prefix}map_{name}.png'
            fig.savefig(target, dpi=140, bbox_inches='tight')
            plt.close(fig)

    over = points['Salt_m'] > max_alt_m
    fig, ax = plt.subplots(figsize=(10, 8))
    ax.scatter(points['Sxgps'], points['Sygps'], c='0.8', s=1, rasterized=True, label='within the limit')
    ax.scatter(points.loc[over, 'Sxgps'], points.loc[over, 'Sygps'], c='red', s=3, rasterized=True,
               label=f'above {max_alt_m:.0f} m')
    ax.set_aspect(aspect)
    ax.set_title(f'Points above the height limit ({max_alt_m:.0f} m): {int(over.sum()):,} of {len(points):,} '
                 f'({100 * over.mean():.1f} %)', fontsize=9)
    ax.set_xlabel('Longitude (°)'); ax.set_ylabel('Latitude (°)'); ax.grid(alpha=0.3)
    ax.legend(fontsize=8, markerscale=4)
    fig.savefig(dir_points / f'{prefix}map_above_threshold.png', dpi=140, bbox_inches='tight')
    plt.close(fig)
    print(f"  Maps saved in: {dir_points} and {dir_filled}")


def main(date=None, flight=None, line=None) -> None:
    cfg = load_config()
    campaign, run_name = cfg['campaign']['name'], cfg['campaign']['run_name']
    raw_root = paths.raw_dir(cfg)
    parquet_root = paths.m00_parquets(paths.run_dir(cfg))
    out_root = paths.step_dir(cfg, 'm03', paths.M3_INSPECT_LINES)

    rad = cfg.get('radiometry') or {}
    max_alt_m = float(rad.get('max_altitude_m', 160.0))
    win_alt = int(rad.get('smooth_window_sralt', 5))
    win_env = int(rad.get('smooth_window_env', 5))

    print(f"Campaign : {campaign}\nRun      : {run_name}\nHeight limit: {max_alt_m:.0f} m")
    sel = load_selection(paths.line_selection_path(cfg), date, flight, line)
    if sel.empty:
        print("No selected lines match the given filters.")
        return
    print(f"Selected lines: {len(sel)}")

    summary, all_points, done = [], [], 0
    for (d, fid), grp in sel.groupby(['date', 'flight_id'], sort=True):
        spc_path = raw_root / d / f'SPC{fid}.txt'
        parquet = parquet_root / d / f'flight_{fid}_prepared.parquet'
        if not spc_path.exists() or not parquet.exists():
            print(f"  Skipping flight {fid} ({d}): SPC file or parquet not found")
            continue
        spc = read_spc(spc_path, decode_spectrum=True)
        for lid in sorted(grp['line_id'].unique()):
            seg = line_points(parquet, spc, int(lid))
            if len(seg) < 5:
                print(f"  Skipping line {lid} of flight {fid}: too few SPC points ({len(seg)})")
                continue
            done += 1
            print(f"[{done}/{len(sel)}] flight {fid}  line {lid}  ({len(seg)} s)")
            stats = plot_line(seg, fid, int(lid), max_alt_m, win_alt, win_env,
                              out_root / d / f'flight_{fid}_line_{lid}' / 'detail.png')
            summary.append({'date': d, 'flight_id': fid, 'line_id': int(lid), **stats})
            pts = smooth_env(seg, win_alt, win_env)
            pts['Salt_m'] = pts['Sralt_smooth'] * RALT_TO_M
            all_points.append(pts[['Sxgps', 'Sygps', 'Sk', 'Su', 'Sth', 'Salt_m']])

    if not summary:
        print("Nothing was processed.")
        return

    prefix = '_'.join(filter(None, [d_ for d_ in (date, flight, str(line) if line else None)])) + '_' \
        if (date or flight or line) else ''
    summary_df = pd.DataFrame(summary)
    out_root.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(out_root / f'{prefix}lines_summary.csv', index=False)
    print(f"\n  Summary saved: {out_root / (prefix + 'lines_summary.csv')}")
    plot_maps(pd.concat(all_points, ignore_index=True), max_alt_m, out_root, prefix)
    print(f"\nDone: {done} lines. Output: {out_root}")


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    main(args[0] if len(args) > 0 else None,
         args[1].zfill(5) if len(args) > 1 else None,
         int(args[2]) if len(args) > 2 else None)
