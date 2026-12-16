"""
Compare our M2 magnetic chain with the specialist's delivery, step by step.

Geophysical idea: the specialist delivers one column per correction (compensated -> diurnal ->
IGRF removal -> heading -> average -> levelling -> final). M2 produces the same columns. If both
processings were identical, ours minus his would be zero at every point. Looking at the difference
step by step shows WHERE the two chains separate: the step where the difference jumps is the step
that is done differently (or whose input already differed).

How the points are matched: never by position, always by time (as everywhere in this project). Our
flight time `utc_s` (written by M2 step 3) is matched to his date + `gtime` within 0.06 s, flight by
flight. Only points present in both are compared.

Output (not in git): runs/<campaign>/comparison_specialist/<run_name>/
    NN_<step>.png            three maps of points: ours | specialist | ours - specialist. Ours and his share
                             the colour scale of the field; the difference has its OWN symmetric scale
                             (a few nT would be one flat colour on the scale of the field)
    NN_<step>_filled.png     the same three maps filled (50 m cells, interpolated between the lines)
    NN_<step>_diff_zoom.png  the difference alone, bigger, same own scale
    summary_by_step.csv      mean, std, 95th percentile and maximum of the difference, per step
    summary_by_step.png      the same numbers as bars: where does the difference appear?
    README.md                what each step is, whether the specialist has an equivalent, how to read it

Colour scale: SURVEY_CMAP. The limits come from the SPECIALIST's column (2nd-98th percentile) and are
shared by every step of the same kind (total field, or residual field), so the maps of different steps
can be compared with each other.

Usage (from the project root, after running M2 for the run in config/project.yaml):
    python src/reference_specialist/compare_m02.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mpl_toolkits.axes_grid1 import make_axes_locatable

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.utils import paths
from src.utils.colormaps import SURVEY_CMAP
from plot_specialist_magnetics import read_dat, normalise_ids, REF_ROOT, RUNS_ROOT

GRID_CELL_M = 50.0          # cell of the filled maps (visual aid only; the real gridding is module 4)
MATCH_TOL_S = 0.06         # max time difference to call two samples "the same point" (10 Hz data)

# Per campaign: where the specialist's file is, and the constant his residual columns carry that we
# do not add. Nisleg: his Mag1_IGRF = Mag1_Diurnal - IGRF + 55 (see runs/Nisleg_2022/reference_specialist/README.md).
# It is subtracted from his residual columns so the comparison is fair.
CAMPAIGNS = {
    'Nisleg_2022': dict(dat='Nisleg/magnetics.dat', ddf='Nisleg/magnetics.ddf', residual_offset_nT=55.0,
                        utc_offset_s=28800.0),     # Mongolia local time = UTC+8; his YYYYMMDD / gtime_local are local
}

# (number, name, our column, his column, kind, title, equivalent?, explanation)
#   kind: 'total' = total field (~59000 nT), 'residual' = anomaly after the IGRF removal
NISLEG_STEPS = [
    ('00', 'start_compensated', 'Mag1C', 'Mag1_C', 'total', 'Start: compensated field (Mag1)',
     'yes',
     "Field after the aircraft's own magnetism is removed (compensation). It is the INPUT of the whole "
     "chain: ours comes from M0 (the compensated value of the acquisition system), his from his delivery. "
     "A difference here is not caused by any step of M2; everything after inherits it. His README says "
     "an older compensation was used."),
    ('03', 'diurnal', 'Mag1_Diurnal', 'Mag1_Diurnal', 'total', 'Step 3: diurnal correction (Mag1)',
     'yes',
     "Removes the daily variation of the field measured by the ground base station. Differences come "
     "from the base station used (we read the Tagesgang files, raw curve), from its reference level "
     "and from the time interpolation. His columns BaseMag and Diurnal are also in his file."),
    ('04', 'igrf', 'Mag1_IGRF', 'Mag1_IGRF', 'residual', 'Step 4: IGRF removal (Mag1)',
     'yes',
     "Subtracts the Earth's main field (IGRF) so only the anomaly remains. His column carries a constant "
     "+{off:.0f} nT that we do not add: it is subtracted from his values here, so a remaining mean "
     "difference is NOT that constant. A constant difference is expected from the IGRF model/height."),
    ('05', 'heading', 'Mag1_IGRF_head', 'Mag1_IGRF_head', 'residual', 'Step 5: heading correction (Mag1)',
     'yes',
     "Removes the small magnetic signature of the aircraft that depends on its flight direction. We "
     "estimate it from the data (E vs W lines); how he does it is not documented. Compare the "
     "difference of this step with the one of step 4: if it does not change, both corrections are tiny."),
    ('06', 'average', 'Mag_IGRF_head', 'Mag_IGRF_head', 'residual', 'Step 6: average of both sensors',
     'yes',
     "Combines Mag1 and Mag2 into one value (ours: mean, or the quieter sensor if one is clearly noisier). "
     "His rule is not documented."),
    ('07', 'levelling', 'Mag_IGRF_head_level', 'Mag_IGRF_head_level', 'residual', 'Step 7: tie-line levelling',
     'yes',
     "Adjusts each line by a constant so that production and tie lines agree at their crossings. He used "
     "artificial tie lines in the east (his README), we do not have them: expect differences there."),
    ('08', 'final', 'Mag_Final', 'Mag_Final', 'residual', 'Step 8: micro-levelling = final anomaly',
     'yes',
     "Removes the stripes parallel to the lines. His delivery has no column between levelling and this "
     "one, so micro-levelling is compared together with whatever differs before it."),
]

NISLEG_NO_EQUIVALENT = [
    ('01-02', 'GPS lag',
     "The specialist has NO column for the lag correction. We cannot tell whether he applied it: if he "
     "did, it is already inside his compensated column. It cannot be compared by itself."),
]

# Mandalgobi (RT delivery). His chain differs from ours: he averages the two sensors BEFORE the heading
# correction, and adds a "drape" step (continuation of the field to an idealised drape surface, to remove
# the height differences between lines) that we do not have. So from the heading step on his columns
# contain the drape and the comparison is NOT like for like: a difference there is partly the drape.
MANDALGOBI_STEPS = [
    ('00', 'start_compensated', 'Mag1C', 'Mag1_comp', 'total', 'Start: compensated field (Mag1)', 'yes',
     "Input of the chain. Ours is the real-time compensated field of the acquisition system (from M0); "
     "his RT column is the same compensation smoothed with a longer filter. His PMC delivery (recompensated "
     "after the survey) is a different input that we cannot reproduce."),
    ('03', 'diurnal', 'Mag1_Diurnal', 'Mag1_Diurnal', 'total', 'Step 3: diurnal correction (Mag1)', 'yes',
     "Removes the daily variation measured by the ground base station (Bodenstation files). Differences "
     "come from the base station curve and its reference level."),
    ('04', 'igrf', 'Mag1_IGRF', 'Mag1_IGRF', 'residual', 'Step 4: IGRF removal (Mag1)', 'yes',
     "Subtracts the main field. His column is Mag1_Diurnal - IGRF with no added constant, but his IGRF is "
     "the IGRF-13 of April 2013, not of the 2019 flights: about 240 nT lower than ours. That constant "
     "is subtracted from his residual columns here (see above), so the remaining mean difference is NOT it."),
    ('06', 'average_before_heading', 'Mag_IGRF_avg', 'Mag_IGRF', 'residual',
     'Average of both sensors (before heading, his order)', 'partly',
     "He averages Mag1_IGRF and Mag2_IGRF before the heading correction. We average after it, so the "
     "ours column here is computed as (Mag1_IGRF + Mag2_IGRF) / 2 for the comparison only."),
    ('05', 'heading', 'Mag_IGRF_head', 'Mag_Drape_head', 'residual', 'Heading correction (his column includes the drape)',
     'partly',
     "His heading column comes AFTER the drape step, ours does not have it: a difference here is the drape "
     "plus the heading method, and cannot be separated."),
    ('07', 'levelling', 'Mag_IGRF_head_level', 'Mag_Drape_level', 'residual', 'Tie-line levelling (his column includes the drape)',
     'partly', "Tie-line levelling. His input is drape-continued, ours is not."),
    ('08', 'final', 'Mag_Final', 'Mag_Drape_final', 'residual', 'Final anomaly (his column includes the drape)',
     'partly', "Final micro-levelled anomaly. His includes the drape; ours does not."),
]

MANDALGOBI_NO_EQUIVALENT = [
    ('01-02', 'GPS lag',
     "No column for the lag correction in his delivery: we cannot tell whether he applied it."),
    ('drape', 'Idealised drape (his step only)',
     "He continues the field to an idealised drape surface between the average and the heading steps "
     "(removes height differences between lines, large in this campaign). We have no equivalent step."),
]

CAMPAIGNS['Nisleg_2022'].update(steps=NISLEG_STEPS, no_equivalent=NISLEG_NO_EQUIVALENT,
                                offset_note="His residual columns (from the IGRF removal on) carry a constant +55 nT that we do not add "
                                            "(see `runs/Nisleg_2022/reference_specialist/README.md`).")
CAMPAIGNS['Mandalgobi_2019'] = dict(dat='Mandalgobi/magnetics.dat', ddf='Mandalgobi/magnetics.ddf',
                                    residual_offset_nT=236.3, utc_offset_s=28800.0,
                                    steps=MANDALGOBI_STEPS, no_equivalent=MANDALGOBI_NO_EQUIVALENT,
                                    offset_note=("His IGRF column is the IGRF-13 evaluated for April 2013, not for the 2019 flight dates "
                                                 "(best fit within 0.3 nT in all 10 flights; the reason is not documented by him), so "
                                                 "his residual columns are about 240 nT higher than ours. 236.3 nT = those 240.3 nT minus "
                                                 "the 4.0 nT of reference level that already differs in the diurnal step."))


def load_ours(run_root: Path) -> pd.DataFrame:
    """All M2 flight parquets of the run in one table (flight as integer, utc_s, our columns)."""
    parts = []
    for f in sorted((run_root / 'm02_magnetics' / 'data').glob('*/flight_*_m02.parquet')):
        d = pd.read_parquet(f)
        d = d[d['line_id'].notna()]
        d['flight'] = int(d['flight_id'].iloc[0])
        parts.append(d)
    if not parts:
        raise FileNotFoundError(f"No M2 parquets under {run_root / 'm02_magnetics' / 'data'}: run M2 first.")
    df = pd.concat(parts, ignore_index=True)
    if {'Mag1_IGRF', 'Mag2_IGRF'} <= set(df.columns):
        df['Mag_IGRF_avg'] = (df['Mag1_IGRF'] + df['Mag2_IGRF']) / 2     # only for campaigns whose specialist averages before heading
    return df


def match_points(ours: pd.DataFrame, spec: pd.DataFrame, our_cols: list[str],
                 utc_offset_s: float = 28800.0) -> pd.DataFrame:
    """
    Attach our columns (prefix 'our_') to the specialist's rows with the same flight and time.

    His time: his date (YYYYMMDD) is the LOCAL date, so it is combined with the LOCAL time of day
    (gtime_local) and the UTC offset of the campaign is removed. Using date + gtime (UTC time of day)
    would be one day off for every flight flown before 08:00 local time (UTC evening of the day before).
    Ours: utc_s. Nearest within MATCH_TOL_S.
    """
    day = pd.to_datetime(spec['date'].astype(int).astype(str), format='%Y%m%d')
    local_s = day.values.astype('datetime64[D]').astype('int64') * 86400 + spec['gtime_local']
    spec = spec.assign(utc_s=local_s - utc_offset_s)
    out = []
    for flight, s in spec.groupby('flight'):
        o = ours[ours['flight'] == int(flight)]
        if o.empty:
            continue
        o = o[['utc_s'] + our_cols].dropna(subset=['utc_s']).sort_values('utc_s')
        o = o.rename(columns={c: 'our_' + c for c in our_cols})
        m = pd.merge_asof(s.sort_values('utc_s'), o, on='utc_s', direction='nearest', tolerance=MATCH_TOL_S)
        out.append(m.dropna(subset=['our_' + our_cols[0]]))
    if not out:
        raise ValueError("No point matched by time: check that the flights of the run exist in the specialist file.")
    return pd.concat(out, ignore_index=True)


def limits(values: np.ndarray) -> tuple[float, float]:
    """2nd-98th percentile; symmetric around 0 when the field is centred near 0."""
    p2, p98 = np.nanpercentile(values, [2, 98])
    if abs(np.nanmedian(values)) < 0.5 * (p98 - p2):
        v = max(abs(p2), abs(p98))
        return -v, v
    return p2, p98


def draw(ax, east, north, values, title, vmin, vmax, unit='nT'):
    sc = ax.scatter(east, north, c=values, s=0.3, cmap=SURVEY_CMAP, vmin=vmin, vmax=vmax, rasterized=True)
    cax = make_axes_locatable(ax).append_axes('right', size='3%', pad=0.08)
    cb = plt.colorbar(sc, cax=cax)
    cb.set_label(unit, fontsize=7)
    cb.ax.tick_params(labelsize=6)
    ax.set_title(title, fontsize=8, pad=4)
    ax.set_aspect('equal')
    ax.tick_params(labelsize=6)
    ax.set_xlabel('Easting (m)', fontsize=6)
    ax.set_ylabel('Northing (m)', fontsize=6)


def fill_grids(east, north, value_list, cell_m, max_fill_m):
    """
    Turn point data into filled maps (visual aid, NOT the gridding of module 4).

    The samples are averaged in square cells of cell_m, the cell means are interpolated linearly
    (Delaunay) onto the regular grid, and grid nodes farther than max_fill_m from any data cell are
    left empty, so nothing is invented outside the surveyed area. The same triangulation is used for
    all value arrays. Returns (list of 2D arrays with NaN where empty, extent for imshow).
    """
    from scipy.interpolate import LinearNDInterpolator
    from scipy.spatial import cKDTree

    x0, y0 = east.min(), north.min()
    nx = int((east.max() - x0) / cell_m) + 1
    ny = int((north.max() - y0) / cell_m) + 1
    flat = ((north - y0) / cell_m).astype(int) * nx + ((east - x0) / cell_m).astype(int)
    count = np.bincount(flat, minlength=nx * ny)
    used = np.nonzero(count)[0]
    centres = np.column_stack([x0 + (used % nx + 0.5) * cell_m, y0 + (used // nx + 0.5) * cell_m])
    means = np.column_stack([np.bincount(flat, weights=v, minlength=nx * ny)[used] / count[used]
                             for v in value_list])

    gx, gy = np.meshgrid(x0 + (np.arange(nx) + 0.5) * cell_m, y0 + (np.arange(ny) + 0.5) * cell_m)
    nodes = np.column_stack([gx.ravel(), gy.ravel()])
    filled = LinearNDInterpolator(centres, means)(nodes)
    far = cKDTree(centres).query(nodes)[0] > max_fill_m
    filled[far] = np.nan
    grids = [filled[:, k].reshape(ny, nx) for k in range(len(value_list))]
    return grids, (x0, x0 + nx * cell_m, y0, y0 + ny * cell_m)


def draw_grid(ax, grid, extent, title, vmin, vmax, unit='nT'):
    """Same look as draw(), for a filled grid."""
    im = ax.imshow(np.ma.masked_invalid(grid), origin='lower', extent=extent, cmap=SURVEY_CMAP,
                   vmin=vmin, vmax=vmax, interpolation='nearest')
    cax = make_axes_locatable(ax).append_axes('right', size='3%', pad=0.08)
    cb = plt.colorbar(im, cax=cax)
    cb.set_label(unit, fontsize=7)
    cb.ax.tick_params(labelsize=6)
    ax.set_title(title, fontsize=8, pad=4)
    ax.tick_params(labelsize=6)
    ax.set_xlabel('Easting (m)', fontsize=6)
    ax.set_ylabel('Northing (m)', fontsize=6)


def main() -> None:
    cfg = paths.load_config()
    max_fill_m = float(cfg['survey_design']['line_spacing_m'])      # fill up to one line spacing from data
    campaign, run_name = cfg['campaign']['name'], cfg['campaign']['run_name']
    if campaign not in CAMPAIGNS:
        sys.exit(f"{campaign}: no specialist comparison configured (CAMPAIGNS in compare_m02.py).")
    ref = CAMPAIGNS[campaign]
    run_root = RUNS_ROOT / campaign / run_name
    out_dir = RUNS_ROOT / campaign / 'comparison_specialist' / run_name
    out_dir.mkdir(parents=True, exist_ok=True)
    off = ref['residual_offset_nT']
    STEPS = ref['steps']

    print(f"Reading the specialist's delivery ({ref['dat']}) ...")
    spec = normalise_ids(read_dat(REF_ROOT / ref['dat'], REF_ROOT / ref['ddf']))
    print(f"Reading our M2 parquets of {run_root.name} ...")
    ours = load_ours(run_root)

    our_cols = [s[2] for s in STEPS]
    m = match_points(ours, spec, our_cols, ref['utc_offset_s'])
    print(f"Matched points: {len(m):,} (ours: {len(ours):,}, specialist: {len(spec):,})")

    # Colour limits per kind, from his columns
    lim = {}
    for kind in ('total', 'residual'):
        cols = [s[3] for s in STEPS if s[4] == kind]
        vals = np.concatenate([(m[c] - (off if kind == 'residual' else 0)).dropna().values for c in cols])
        lim[kind] = limits(vals)
        print(f"  colour scale {kind}: {lim[kind][0]:+.1f} to {lim[kind][1]:+.1f} nT")

    rows = []
    for num, name, ocol, scol, kind, title, _eq, _txt in STEPS:
        ours_v = m['our_' + ocol]
        spec_v = m[scol] - (off if kind == 'residual' else 0)
        d = (ours_v - spec_v)
        ok = d.notna()
        e, n = m.loc[ok, 'east'], m.loc[ok, 'north']
        vmin, vmax = lim[kind]

        # The difference has its own symmetric scale (98th percentile of |diff|): on the scale of the
        # field (hundreds of nT) a difference of a few nT would be one flat colour.
        zv = max(float(np.nanpercentile(np.abs(d[ok].values), 98)), 0.05)
        t_ours = f'Ours: {ocol}'
        t_spec = f'Specialist: {scol}' + (f' - {off:.0f}' if kind == 'residual' else '')
        t_diff = f'Ours - specialist (OWN scale, +/-{zv:.2f} nT)'
        suptitle = (f'{title}   |   mean diff {d.mean():+.2f} nT, std {d.std():.2f} nT, '
                    f'95% of |diff| below {d.abs().quantile(.95):.2f} nT')

        # 1) points: every sample is a dot (what was measured, no interpolation)
        fig, axs = plt.subplots(1, 3, figsize=(21, 6.5))
        draw(axs[0], e, n, ours_v[ok], t_ours, vmin, vmax)
        draw(axs[1], e, n, spec_v[ok], t_spec, vmin, vmax)
        draw(axs[2], e, n, d[ok], t_diff, -zv, zv)
        fig.suptitle(suptitle, fontsize=11)
        fig.tight_layout()
        fig.savefig(out_dir / f'{num}_{name}.png', dpi=110)
        plt.close(fig)

        # 2) filled: same data averaged in cells and interpolated between the lines (visual aid only)
        grids, extent = fill_grids(e.values, n.values, [ours_v[ok].values, spec_v[ok].values, d[ok].values],
                                   GRID_CELL_M, max_fill_m)
        fig, axs = plt.subplots(1, 3, figsize=(21, 6.5))
        draw_grid(axs[0], grids[0], extent, t_ours, vmin, vmax)
        draw_grid(axs[1], grids[1], extent, t_spec, vmin, vmax)
        draw_grid(axs[2], grids[2], extent, t_diff, -zv, zv)
        fig.suptitle(suptitle + f'   |   filled: {GRID_CELL_M:.0f} m cells, interpolated up to {max_fill_m:.0f} m from data',
                     fontsize=10)
        fig.tight_layout()
        fig.savefig(out_dir / f'{num}_{name}_filled.png', dpi=110)
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(9, 6.5))
        draw(ax, e, n, d[ok], f'{title}: ours - specialist (own scale, +/-{zv:.2f} nT)', -zv, zv)
        fig.tight_layout()
        fig.savefig(out_dir / f'{num}_{name}_diff_zoom.png', dpi=110)
        plt.close(fig)

        rows.append(dict(step=num, name=name, our_column=ocol, specialist_column=scol, n_points=int(ok.sum()),
                         mean_diff_nT=d.mean(), std_diff_nT=d.std(), p95_abs_diff_nT=d.abs().quantile(.95),
                         max_abs_diff_nT=d.abs().max(), correlation=ours_v[ok].corr(spec_v[ok])))
        print(f"  step {num} {name:<18} mean {d.mean():+8.2f}  std {d.std():7.2f}  "
              f"p95|d| {d.abs().quantile(.95):7.2f}  corr {rows[-1]['correlation']:.4f}")

    table = pd.DataFrame(rows)
    table.round(3).to_csv(out_dir / 'summary_by_step.csv', index=False)

    fig, axs = plt.subplots(1, 2, figsize=(13, 4.5))
    x = np.arange(len(table))
    axs[0].bar(x, table['mean_diff_nT'], color='#4477aa')
    axs[0].set_title('Mean of (ours - specialist): constant offset (nT)', fontsize=9)
    axs[1].bar(x, table['std_diff_nT'], color='#cc6677')
    axs[1].set_title('Std of (ours - specialist): point-to-point disagreement (nT)', fontsize=9)
    for ax in axs:
        ax.set_xticks(x)
        ax.set_xticklabels(table['step'] + '\n' + table['name'], fontsize=7)
        ax.axhline(0, color='k', lw=0.5)
    fig.tight_layout()
    fig.savefig(out_dir / 'summary_by_step.png', dpi=110)
    plt.close(fig)

    write_readme(out_dir, table, off, run_name, STEPS, ref['no_equivalent'], ref.get('offset_note', ''))
    print(f"\nSaved in: {out_dir}")


def write_readme(out_dir: Path, table: pd.DataFrame, off: float, run_name: str, STEPS: list, NO_EQUIVALENT: list, offset_note: str = '') -> None:
    lines = [f"# Comparison with the specialist, step by step (run: {run_name})", "",
             "For every M2 step: **ours | specialist | ours - specialist**. Ours and his share the colour scale of the "
             "field; the difference has its OWN symmetric scale (shown in its title), because it is small compared with "
             "the field and would look flat on the same scale. `NN_<step>.png` shows the samples as points (what was "
             "measured); `NN_<step>_filled.png` shows the same maps filled (50 m cells, interpolated between lines, only "
             "up to one line spacing from data: a visual aid, not the gridding of module 4); `NN_<step>_diff_zoom.png` is "
             "the difference alone, bigger. Numbers: `summary_by_step.csv` and `summary_by_step.png`.", "",
             "**How to read the numbers.** *Mean* of the difference = constant offset between the two chains "
             "(a datum or reference-level choice). *Std* = how much the two disagree from point to point once the "
             "offset is gone (a different method or a different input). The step where the std jumps is where "
             "the two processings separate.", "",
             ((f"**Fair comparison.** {offset_note} It is subtracted from his residual columns here. ") if off
              else "**No constant is subtracted** from his columns. ")
             + "Points are matched by time (flight + UTC second), never by position.", "",
             "## Steps without an equivalent in his delivery", ""]
    for num, name, txt in NO_EQUIVALENT:
        lines += [f"- **Steps {num}, {name}.** {txt}"]
    lines += ["", "## Steps with an equivalent", ""]
    by_step = table.set_index('step')
    for num, name, ocol, scol, kind, title, _eq, txt in STEPS:
        r = by_step.loc[num]
        lines += [f"### {title}", "",
                  txt.format(off=off), "",
                  f"- Ours `{ocol}` vs his `{scol}`. Files: `{num}_{name}.png`, `{num}_{name}_filled.png`, `{num}_{name}_diff_zoom.png`.",
                  f"- Points {int(r.n_points):,}; mean {r.mean_diff_nT:+.2f} nT; std {r.std_diff_nT:.2f} nT; "
                  f"95% of |diff| below {r.p95_abs_diff_nT:.2f} nT; max {r.max_abs_diff_nT:.1f} nT; "
                  f"correlation {r.correlation:.4f}.", ""]
    (out_dir / 'README.md').write_text('\n'.join(lines), encoding='utf-8')


if __name__ == '__main__':
    main()
