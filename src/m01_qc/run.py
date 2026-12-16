"""
Module 1: QC entry point.

Reads line_selection.csv, loads the prepared parquets for all selected
(flight_id, line_id) segments, and computes the 3 TestSurveyNav-thresholded
QC metrics (altitude, cross-track, speed).

Modes
-----
No line_id   → summary: pass/fail table printed to console + full CSV report.
With line_id → detail: 7-panel profile snapshot (altitude, roll/pitch, yaw, Mag1/Mag2,
               Mag1D/Mag2D, radiometry, VLF) for that one segment, saved as PNG and shown
               on screen, plus a README (.md) explaining the magnetic readouts and whether
               this line's values look acceptable.

Usage
-----
    python -m src.m01_qc.run                                   # all selected lines
    python -m src.m01_qc.run 22.04.2022                        # one day
    python -m src.m01_qc.run 22.04.2022 00427                  # one flight
    python -m src.m01_qc.run 22.04.2022 00427 10010            # detail snapshot (one line)
    python -m src.m01_qc.run --detail                          # detail of every selected line
    python -m src.m01_qc.run 22.04.2022 --detail               # ... of one day
    python -m src.m01_qc.run 22.04.2022 00427 --detail         # ... of one flight

Each detail goes to its own folder: m01/<date>/flight_<N>_line_<L>/{detail.png, README.md}.
With --detail no figure window is opened.
"""

import sys
from pathlib import Path

import pandas as pd
import yaml

# Windows consoles default to cp1252, which cannot print the box-drawing characters used below.
# Switch stdout/stderr to UTF-8 and replace anything unprintable instead of crashing.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'):
        _stream.reconfigure(encoding='utf-8', errors='replace')

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.m00_preparation.read_survey_nav import read_survey_nav, read_survey_thresholds
from src.m01_qc.metrics import run_qc, DEFAULT_MAX_OUTSIDE_PCT
from src.m01_qc.viz import detail_figure, _channel_status
from src.m01_qc.detail_notes import write_detail_readme
from src.m01_qc.flying_height import compute_height_report, print_summary, height_map


def load_config() -> dict:
    with open(PROJECT_ROOT / 'config' / 'project.yaml') as f:
        return yaml.safe_load(f)


def load_line_selection(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(
            f"line_selection.csv not found at {path}\n"
            "Run build_line_selection.py first."
        )
    return pd.read_csv(path, dtype={'flight_id': str, 'line_id': int})


def filter_selection(
    df: pd.DataFrame,
    target_date: str | None,
    target_flight: str | None,
    target_line: int | None,
) -> pd.DataFrame:
    sel = df[df['selected'] == True].copy()
    if target_date:
        sel = sel[sel['date'] == target_date]
    if target_flight:
        sel = sel[sel['flight_id'] == target_flight]
    if target_line:
        sel = sel[sel['line_id'] == target_line]
    return sel.reset_index(drop=True)



def save_line_detail(
    seg: pd.DataFrame,
    flight_id: str,
    line_id: int,
    date: str,
    out_root: Path,
    survey_thresholds: dict,
    show: bool,
    alt_limit_m: float | None = None,
) -> str:
    """
    Save the detail figure and its README for one line, in its own folder:
    <out_root>/<date>/flight_<flight_id>_line_<line_id>/{detail.png, README.md}.
    Returns the README text.
    """
    rad_ok, rad_msg = _channel_status(seg, ['Sk', 'Su', 'Sth'])
    vlf_ok, vlf_msg = _channel_status(seg, ['Vlf1', 'Vlf2', 'Vlf3', 'Vlf4'])
    if not rad_ok:
        print(f"  Warning: radiometric (SPC) channel, {rad_msg}")
    if not vlf_ok:
        print(f"  Warning: VLF channel: {vlf_msg}")

    line_dir = out_root / date / f"flight_{flight_id}_line_{line_id}"
    notes = write_detail_readme(seg, flight_id, line_id, line_dir / 'README.md', alt_limit_m)
    print(f"  Readout notes saved: {line_dir / 'README.md'}")
    detail_figure(seg, survey_thresholds, line_dir / 'detail.png', show=show,
                  alt_limit_m=alt_limit_m)
    return notes


def main(
    target_date: str | None = None,
    target_flight: str | None = None,
    target_line: int | None = None,
    detail_all: bool = False,
) -> None:
    cfg      = load_config()
    campaign = cfg['campaign']['name']
    run_name = cfg['campaign']['run_name']
    proj     = paths.projection(cfg)
    nav_path = paths.survey_nav_path(cfg)
    parquet_root = paths.m00_parquets(paths.run_dir(cfg))
    out_root     = paths.step_dir(cfg, 'm01', paths.M1_DETAIL)   # step 2: detail per line
    scan_root    = paths.step_dir(cfg, 'm01', paths.M1_SCAN)     # step 1: qc_report.csv

    survey_nav        = read_survey_nav(nav_path)
    survey_thresholds = read_survey_thresholds(nav_path)
    alt_limit_m       = cfg.get('radiometry', {}).get('max_altitude_m')   # informative, project.yaml
    max_outside_pct   = cfg.get('qc', {}).get('max_outside_pct', DEFAULT_MAX_OUTSIDE_PCT)   # project.yaml

    print(f"Campaign : {campaign}")
    print(f"Run      : {run_name}")

    line_selection = load_line_selection(paths.line_selection_path(cfg))
    selected       = filter_selection(line_selection, target_date, target_flight, target_line)

    if selected.empty:
        print("No selected lines match the given filters.")
        return

    print(f"Selected segments : {len(selected)}")

    # -------------------------------------------------------------------------
    # Detail mode (single line, all variables at once)
    # -------------------------------------------------------------------------
    if target_line is not None:
        row = selected.iloc[0]
        pq  = parquet_root / row['date'] / f"flight_{row['flight_id']}_prepared.parquet"
        df  = pd.read_parquet(pq)
        seg = df[(df['line_id'] == target_line) & df['line_valid']].copy()
        if seg.empty:
            print(f"No valid data for line {target_line}.")
            return

        notes = save_line_detail(seg, row['flight_id'], target_line, row['date'],
                                 out_root, survey_thresholds, show=True,
                                 alt_limit_m=alt_limit_m)
        print(notes)
        return

    # -------------------------------------------------------------------------
    # Detail for every selected line (no figure windows are opened)
    # -------------------------------------------------------------------------
    if detail_all:
        total, done = len(selected), 0
        for (date, fid), grp in selected.groupby(['date', 'flight_id'], sort=True):
            pq = parquet_root / date / f"flight_{fid}_prepared.parquet"
            if not pq.exists():
                print(f"  Skipping flight {fid} ({date}): parquet not found")
                continue
            df = pd.read_parquet(pq)
            for lid in sorted(grp['line_id'].unique()):
                seg = df[(df['line_id'] == lid) & df['line_valid']].copy()
                if seg.empty:
                    print(f"  Skipping line {lid} of flight {fid}: no valid data")
                    continue
                done += 1
                print(f"[{done}/{total}] flight {fid}  line {lid}")
                save_line_detail(seg, fid, int(lid), date, out_root, survey_thresholds,
                                 show=False, alt_limit_m=alt_limit_m)
        print(f"\nDetail done for {done} lines. Folders under: {out_root}")
        return

    # -------------------------------------------------------------------------
    # Summary mode (all selected lines)
    # -------------------------------------------------------------------------
    print("Computing QC metrics...")
    qc_df = run_qc(
        selected, parquet_root,
        survey_nav, survey_thresholds, proj, max_outside_pct,
    )

    if qc_df.empty:
        print("No metrics computed: check that parquets exist.")
        return

    # Print summary table
    pass_cols = [c for c in qc_df.columns if c.startswith('pass_')]
    print(f"\n{'─'*60}")
    print(qc_df[['date', 'flight_id', 'line_id'] + pass_cols].to_string(index=False))
    n_pass = int(qc_df['pass_all'].sum()) if 'pass_all' in qc_df.columns else 0
    print(f"\n  {n_pass} / {len(qc_df)} lines pass all QC checks.")
    print(f"{'─'*60}\n")

    # Flying height (informative, not part of pass/fail): columns added to the report, crossings and map
    print("Computing flying height QC...")
    height_line, height_cross, height_pts = compute_height_report(selected, parquet_root, proj)
    print_summary(height_line, height_cross)
    if not height_line.empty:
        qc_df = qc_df.merge(height_line, on=['date', 'flight_id', 'line_id'], how='left')

    # Save report
    scope = '_'.join(filter(None, [target_date, target_flight, 'qc_report']))
    report_path = scan_root / f"{scope}.csv"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    qc_df.to_csv(report_path, index=False)
    print(f"  Report saved: {report_path}")

    height_prefix = '_'.join(filter(None, [target_date, target_flight, 'height']))
    if len(height_cross):
        height_cross.round(2).to_csv(scan_root / f"{height_prefix}_crossings.csv", index=False)
        print(f"  Crossings saved: {scan_root / f'{height_prefix}_crossings.csv'}")
    height_map(height_pts, height_cross, scan_root / f"{height_prefix}_map.png", title=f"{campaign} | {run_name}")



if __name__ == '__main__':
    detail_flag = '--detail' in sys.argv
    args        = [a for a in sys.argv[1:] if not a.startswith('--')]
    date_arg    = args[0] if len(args) > 0 else None
    flight_arg  = args[1].zfill(5) if len(args) > 1 else None
    line_arg    = int(args[2]) if len(args) > 2 else None
    main(date_arg, flight_arg, line_arg, detail_flag)
