"""Figures of the example pages in examples/<campaign>/figures/, made from a processing run.

Run from the repository root, for example:
    python examples/make_example_figures.py "Mandalgobi_2019" "test_002 - matching specialist line selection" \
        examples/Mongolia_Mandalgobi_2019/figures
    python examples/make_example_figures.py "Nisleg_2022" "test_001 - default line selection" \
        examples/Mongolia_2022_Nisleg/figures 10320
The optional 4th argument fixes the line to follow.

Follows ONE selected line through the modules (the line with the most points among the selected ones).
    m0_inspect_line.png      M0 step 3 (inspect_segment.py), copied as the pipeline wrote it: the line
                             against the TestSurveyNav.csv values
    (M1)                     no figure: prints the QC row of that line (qc_report.csv) for the README table
    m2_correction_chain.png  M2 on that line, profiles
    m2_maps_by_step.png      M2 on the whole survey, one map per step, each with its own 2-98 % range
The comparison figures are copied from runs/<campaign>/comparison_specialist/ by hand (see the README).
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


M2_STATES = [  # (column, title): the data after each step of M2, sensor 1 until the average
    ("Mag1C", "Input: compensated field"), ("Mag1_Diurnal", "3. Diurnal correction"), ("Mag1_IGRF", "4. IGRF removal"),
    ("Mag1_IGRF_head", "5. Heading correction"), ("Mag_IGRF_head", "6. Sensor average"),
    ("Mag_IGRF_head_level", "7. Tie-line levelling"), ("Mag_Final", "8. Micro-levelling (final anomaly)")]


def m2_maps_by_step(run, out, epsg):
    """One map per M2 step (the data after the step), all selected lines, real nT.

    Colour scale: each map its own range, 2nd to 98th percentile of its values, sequential (low blue, high
    magenta). Not symmetric around 0: the first two maps are the total field (~59 000 nT) and the
    anomaly is not centred on 0. The arrows of the colour bar mark that values beyond the range take the
    end colours. The title gives the size of the change made by that step (95 % of the points change less,
    impact_magnitudes.csv), because from step 5 on the changes are a few nT and the maps look alike.
    """
    import pyproj
    from matplotlib.ticker import ScalarFormatter
    sys.path.insert(0, str(Path.cwd()))
    from src.utils.colormaps import SURVEY_CMAP
    sel = pd.read_csv(run / "m00_preparation/step_4_line_selection/line_selection.csv", dtype={"flight_id": str})
    keep = set(zip(sel[sel.selected].flight_id, sel[sel.selected].line_id.astype(int)))
    cols = [c for c, _ in M2_STATES]
    parts = []
    for f in sorted((run / "m02_magnetics/data").glob("*/flight_*_m02.parquet")):
        d = pd.read_parquet(f, columns=["flight_id", "line_id", "line_valid", "Xgps", "Ygps"] + cols)
        d = d[d.line_valid.fillna(False).astype(bool) & d.line_id.notna()]
        d = d[[k in keep for k in zip(d.flight_id, d.line_id.astype(int))]]
        parts.append(d)
    d = pd.concat(parts, ignore_index=True)
    e, n = pyproj.Transformer.from_crs("EPSG:4326", epsg, always_xy=True).transform(d.Xgps.values, d.Ygps.values)
    e, n = np.asarray(e) / 1000, np.asarray(n) / 1000
    imp = pd.read_csv(run / "m02_magnetics/impact/impact_magnitudes.csv")
    imp = {r.output: r for r in imp.itertuples()}
    fig, axes = plt.subplots(2, 4, figsize=(22, 11.5))
    for ax, (c, title) in zip(axes.flat, M2_STATES):
        v = d[c].to_numpy(); ok = np.isfinite(v)
        lo, hi = np.percentile(v[ok], [2, 98])
        sc = ax.scatter(e[ok], n[ok], c=v[ok], s=0.15, cmap=SURVEY_CMAP, vmin=lo, vmax=hi, linewidths=0, rasterized=True)
        cb = fig.colorbar(sc, ax=ax, shrink=0.82, extend="both")
        fm = ScalarFormatter(useOffset=False); fm.set_scientific(False); cb.formatter = fm; cb.update_ticks()
        cb.set_label(f"nT   (range {lo:,.0f} to {hi:,.0f})", fontsize=9)
        r = imp.get(c)
        if r is None: size = "data entering M2"
        elif c == "Mag1_IGRF": size = f"subtracts {abs(r.mean_nT):,.0f} nT on average, varying by up to {r.p95_abs_nT:,.0f} nT"   # p95 of the part that varies
        else: size = f"change: 95 % of the points below {r.p95_abs_nT:,.1f} nT"
        ax.set_title(f"{title}  ({c})\n{size}", loc="left", fontsize=9.5)
        ax.set_aspect("equal"); ax.tick_params(labelsize=7)
        ax.set_xlabel("Easting (km)", fontsize=8); ax.set_ylabel("Northing (km)", fontsize=8)
    axes.flat[-1].set_visible(False)
    fig.suptitle(f"M2 step by step: the data after each correction ({len(d):,} points of the selected lines). "
                 "Each map has its own colour range: 2nd to 98th percentile of its values, in real nT.", x=.01, ha="left", fontsize=12)
    fig.tight_layout(); fig.savefig(out / "m2_maps_by_step.png", dpi=110); plt.close(fig)
    print(f"wrote {out / 'm2_maps_by_step.png'}")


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
    shutil.copy(m0, out / "m0_inspect_line.png"); print(f"copied {m0}")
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

    # M2: one map per step (projection of the run's config: only used to draw the maps in metres)
    import yaml
    epsg = yaml.safe_load((run / "config.yaml").read_text(encoding="utf-8"))["campaign"]["projection"]
    m2_maps_by_step(run, out, epsg)


if __name__ == "__main__":
    main(*sys.argv[1:5])
