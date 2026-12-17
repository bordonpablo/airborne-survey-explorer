"""
Module 3: points above the radiometric height limit, per flight.

The FSA correction of GammAn is only trustworthy up to a maximum height above ground
(radiometry.max_altitude_m in project.yaml). This script counts, for every flight, how many one-second
SPC points are above that limit, so the number can be compared with the one derived from the GammAn output.

The count is made on the points that GammAn receives: only the valid points of the SELECTED survey lines
(no turns, no transits to the airport; see line_clip.py). For reference, the same count on the whole flight is
given in the last columns.

Height used: Sralt (radar altimeter, recorded in FEET, converted to metres) smoothed with the same rolling median
that is written to SPC_gamman_ready.csv (radiometry.smooth_window_sralt), computed on the whole flight. The count
with the raw (unsmoothed) Sralt is given too.

Output: runs/<campaign>/<run_name>/m03_radiometry/step_2_inspect_flights/points_above_altitude.csv

Usage
-----
    python -m src.m03_radiometry.altitude_report
    PROJECT_CONFIG=config/project_mandalgobi.yaml python -m src.m03_radiometry.altitude_report
"""

import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.m00_preparation.read_survey_nav import RALT_TO_M
from src.m03_radiometry.read_spc import read_spc
from src.m03_radiometry.smooth_env import smooth_env
from src.m03_radiometry.inspect_lines import load_selection
from src.m03_radiometry.line_clip import selected_clocks, clip_to_lines


def _date_key(name: str):
    for fmt in ('%d.%m.%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(name, fmt)
        except ValueError:
            pass
    return datetime.max


def main() -> None:
    cfg = paths.load_config()
    rad = cfg.get('radiometry') or {}
    max_alt_m = float(rad.get('max_altitude_m', 160.0))
    win_alt = int(rad.get('smooth_window_sralt', 5))
    win_env = int(rad.get('smooth_window_env', 5))
    raw_root = paths.raw_dir(cfg)
    out_dir = paths.step_dir(cfg, 'm03', paths.M3_INSPECT_FLIGHTS)
    print(f"Campaign: {cfg['campaign']['name']}  Run: {cfg['campaign']['run_name']}")
    print(f"Height limit: {max_alt_m:.0f} m   Sralt smoothing: {win_alt} s   (selected survey lines only)")

    sel_path = paths.line_selection_path(cfg)
    sel = load_selection(sel_path, None, None, None) if sel_path.exists() else pd.DataFrame(columns=['date', 'flight_id', 'line_id'])

    rows = []
    date_dirs = sorted((d for d in raw_root.iterdir() if d.is_dir()), key=lambda d: _date_key(d.name))
    for date_dir in date_dirs:
        for spc_path in sorted(date_dir.glob('SPC*.txt')):
            fid = spc_path.stem[3:]
            df = read_spc(spc_path)
            if df.empty:
                continue
            df = smooth_env(df, win_alt, win_env)                      # on the whole flight, as in make_gamman_input
            df['alt_m'] = df['Sralt_smooth'] * RALT_TO_M
            df['alt_raw_m'] = df['Sralt'] * RALT_TO_M
            n_lines = int(len(sel[(sel['date'] == date_dir.name) & (sel['flight_id'] == fid)]['line_id'].unique()))
            clocks = selected_clocks(cfg, date_dir.name, fid)
            seg = clip_to_lines(df, clocks) if clocks is not None else df.iloc[0:0]
            n, n_above = len(seg), int((seg['alt_m'] > max_alt_m).sum())
            rows.append({
                'date': date_dir.name, 'flight_id': fid, 'threshold_m': max_alt_m, 'n_selected_lines': n_lines,
                'n_points': n, 'n_above': n_above, 'pct_above': round(100 * n_above / n, 1) if n else None,
                'n_above_raw_sralt': int((seg['alt_raw_m'] > max_alt_m).sum()),
                'alt_mean_m': round(float(seg['alt_m'].mean()), 1) if n else None,
                'alt_max_m': round(float(seg['alt_m'].max()), 1) if n else None,
                'n_points_whole_flight': len(df), 'n_above_whole_flight': int((df['alt_m'] > max_alt_m).sum()),
            })
            if n:
                print(f"  {date_dir.name}  flight {fid}: {n_above:5d} of {n:5d} above {max_alt_m:.0f} m  ({n_lines} lines)")

    out = pd.DataFrame(rows)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / 'points_above_altitude.csv'
    out.to_csv(out_path, index=False)
    tot = out[['n_points', 'n_above']].sum()
    print(f"\n{int((out['n_points'] > 0).sum())} flights with selected lines. "
          f"{int(tot['n_above']):,} of {int(tot['n_points']):,} points ({100 * tot['n_above'] / tot['n_points']:.1f} %) "
          f"above {max_alt_m:.0f} m")
    print(f"Saved: {out_path}")


if __name__ == '__main__':
    main()
