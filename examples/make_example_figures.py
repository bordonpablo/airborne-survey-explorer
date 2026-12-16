"""Figures of the example pages in examples/<campaign>/figures/, made from a processing run.

Run from the repository root, for example:
    python examples/make_example_figures.py "Mandalgobi_2019" "test_002 - matching specialist line selection" \
        examples/Mongolia_Mandalgobi_2019/figures

Makes three figures that follow ONE selected line through the modules (the line with the most points
among the selected ones): M0 trim, M1 QC summary of all selected lines, M2 correction chain.
The comparison figures are copied from runs/<campaign>/comparison_specialist/ by hand (see the README).
"""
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


def main(campaign, run_name, out):
    run = Path("runs") / campaign / run_name
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    sel = pd.read_csv(run / "m00_preparation/step_4_line_selection/line_selection.csv", dtype={"flight_id": str})
    sel = sel[sel.selected].sort_values("n_valid_points", ascending=False).iloc[0]
    fid, lid = sel.flight_id, int(sel.line_id)
    print(f"line {lid}, flight {fid}")
    d = pd.read_parquet(next((run / "m02_magnetics/data").glob(f"*/flight_{fid}_m02.parquet")))
    d = d[d.line_id.astype(float) == lid].sort_values("utc_s")
    x, y = d.Xgps.to_numpy(), d.Ygps.to_numpy()
    # along-track distance in km (Xgps, Ygps are degrees: small-area flat approximation)
    dist = np.r_[0, np.cumsum(np.hypot(np.diff(x) * 111.32 * np.cos(np.radians(y[:-1])), np.diff(y) * 110.57))]

    # M0: trim
    ok = d.line_valid.to_numpy(bool)
    fig, ax = plt.subplots(2, 1, figsize=(11, 5.2), sharex=True)
    for a, c, lab in ((ax[0], "Ralt", "Radar altitude (m)"), (ax[1], "Mag1C", "Compensated field Mag1C (nT)")):
        a.plot(dist, d[c], color=GREY, lw=1, label="outside the planned line (flagged)")
        a.plot(dist[ok], d[c].to_numpy()[ok], ".", color=BLUE, ms=1.5, label="valid")
        a.set_ylabel(lab); style(a)
    lo, hi = np.percentile(d.Mag1C.to_numpy()[ok], [0.5, 99.5]); ax[1].set_ylim(lo - 0.15 * (hi - lo), hi + 0.15 * (hi - lo))  # spikes of the turn stay out of the scale
    ax[0].legend(loc="upper right", frameon=False, markerscale=6)
    ax[0].set_title(f"M0: line {lid}, flight {fid}: valid and flagged points", loc="left")
    ax[1].set_xlabel("Along-track distance (km)")
    fig.tight_layout(); fig.savefig(out / "m0_line_trim.png", dpi=130); plt.close(fig)

    # M1: QC summary
    q = pd.read_csv(run / "m01_qc/step_1_scan/qc_report.csv")
    fig, ax = plt.subplots(1, 3, figsize=(11.5, 3.8), sharey=True)
    for a, (c, p, t) in zip(ax, (("pct_outside_altitude", "pass_altitude", "Altitude"),
                                  ("pct_outside_cross_track", "pass_cross_track", "Cross-track"),
                                  ("pct_outside_speed", "pass_speed", "Ground speed"))):
        a.hist(q[c], bins=np.arange(0, 105, 5), color=BLUE, edgecolor="white")
        a.axvline(20, color=ORANGE, lw=2); style(a)
        a.set_title(f"{t}: {int(q[p].sum())} of {len(q)} lines pass", loc="left", fontsize=10)
        a.set_xlabel("% of the line outside the limit")
    ax[0].set_ylabel("Number of lines"); ax[2].text(22, ax[2].get_ylim()[1] * .75, "tolerated\nshare 20 %", fontsize=8)
    fig.suptitle("M1 QC: share of each selected line outside the TestSurveyNav limits", x=.01, ha="left", fontsize=11)
    fig.tight_layout(); fig.savefig(out / "m1_qc_summary.png", dpi=130); plt.close(fig)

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
    main(*sys.argv[1:4])
