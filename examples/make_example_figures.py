"""Figures of the example pages in examples/<campaign>/figures/, made from a processing run.

Run from the repository root, for example:
    python examples/make_example_figures.py "Mandalgobi_2019" "test_002 - matching specialist line selection" \
        examples/Mongolia_Mandalgobi_2019/figures
    python examples/make_example_figures.py "Nisleg_2022" "test_001 - default line selection" \
        examples/Mongolia_2022_Nisleg/figures 10320
The optional 4th argument fixes the line to follow.

Follows ONE selected line through the modules (the line with the most points among the selected ones).
M0 and M1 use the figures the pipeline itself wrote for that line, copied as they are:
    m0_inspect_line.png  M0 step 3 (inspect_segment.py): the line against the TestSurveyNav.csv values
    m1_qc_detail.png     M1 step 2 (detail view): altitude, attitude, magnetic noise, SPC and VLF check
and prints the QC row of that line (qc_report.csv) for the table of the README.
M2 correction chain: drawn here. The comparison figures are copied from
runs/<campaign>/comparison_specialist/ by hand (see the README).
"""
import shutil
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BLUE, ORANGE, GREY = "#1f5aa6", "#d97a1f", "#b8c2c0"


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(alpha=.3)


def main(campaign, run_name, out, line=None):
    run = Path("runs") / campaign / run_name
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    sel = pd.read_csv(run / "m00_preparation/step_4_line_selection/line_selection.csv", dtype={"flight_id": str})
    sel = sel[sel.selected]
    if line is not None:                     # optional 4th argument: the line to follow (its selected pass)
        sel = sel[sel.line_id == int(line)]
    sel = sel.sort_values("n_valid_points", ascending=False).iloc[0]
    fid, lid = sel.flight_id, int(sel.line_id)
    print(f"line {lid}, flight {fid}")
    d = pd.read_parquet(next((run / "m02_magnetics/data").glob(f"*/flight_{fid}_m02.parquet")))
    d = d[d.line_id.astype(float) == lid].sort_values("utc_s")
    x, y = d.Xgps.to_numpy(), d.Ygps.to_numpy()
    # along-track distance in km (Xgps, Ygps are degrees: small-area flat approximation)
    dist = np.r_[0, np.cumsum(np.hypot(np.diff(x) * 111.32 * np.cos(np.radians(y[:-1])), np.diff(y) * 110.57))]

    ok = d.line_valid.to_numpy(bool)

    # M0 and M1: the pipeline's own figures of this line, copied as they are
    m0 = next((run / "m00_preparation/step_3_inspect").glob(f"*/flight_{fid}_line_{lid}.png"))
    m1 = next((run / "m01_qc/step_2_detail").glob(f"*/flight_{fid}_line_{lid}/detail.png"))
    shutil.copy(m0, out / "m0_inspect_line.png"); print(f"copied {m0}")
    shutil.copy(m1, out / "m1_qc_detail.png"); print(f"copied {m1}")
    q = pd.read_csv(run / "m01_qc/step_1_scan/qc_report.csv", dtype={"flight_id": str})
    r = q[(q.flight_id == fid) & (q.line_id == lid)].iloc[0]
    print(f"QC of line {lid}: altitude mean {r.ralt_mean_m:.1f} m, {r.pct_outside_altitude:.1f} % outside, pass {r.pass_altitude} | "
          f"cross-track max {r.cross_track_max_m:.1f} m, {r.pct_outside_cross_track:.1f} % outside, pass {r.pass_cross_track} | "
          f"speed mean {r.speed_mean_kmh:.1f} km/h, {r.pct_outside_speed:.1f} % outside, pass {r.pass_speed}")
    print(f"lines that pass, of {len(q)}: altitude {int(q.pass_altitude.sum())}, cross-track {int(q.pass_cross_track.sum())}, speed {int(q.pass_speed.sum())}")

    # M2: correction chain
    v = d[ok]; dv = dist[ok]
    rows = [(v.Mag1C, "Compensated field\n(from M0) (nT)"), (v.Diurnal, "Diurnal correction\nadded (nT)"),
            (v.IGRF, "IGRF-13 field\nremoved (nT)"), (v.Mag_IGRF_head, "After diurnal, IGRF,\nheading, average (nT)"),
            (v.Mag_Final, "Final anomaly, after levelling\nand micro-levelling (nT)")]
    fig, ax = plt.subplots(len(rows), 1, figsize=(11, 9), sharex=True)
    for a, (s, lab) in zip(ax, rows):
        a.plot(dv, s, color=BLUE, lw=1); a.set_ylabel(lab, fontsize=8); style(a)
    ax[0].set_title(f"M2 correction chain on line {lid}, flight {fid}", loc="left")
    ax[-1].set_xlabel("Along-track distance (km)")
    fig.tight_layout(); fig.savefig(out / "m2_correction_chain.png", dpi=110); plt.close(fig)


if __name__ == "__main__":
    main(*sys.argv[1:5])
