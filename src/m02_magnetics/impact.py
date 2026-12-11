"""
Module 2: Size of each magnetic correction ("impact" of every step).

Every step of M2 turns one magnetic column into the next one. The change it makes is simply

    change = output column - input column      (nT)

so the final anomaly is the compensated field plus all these changes, one after the other.
Writing down how large each change is answers a practical question: which steps move the
data by tens of nT (diurnal, heading, levelling) and which by a fraction of a nT, and whether
a step did something much bigger than expected. It is the same table that is made for the
specialist's delivery (src/reference_specialist), so the two can be compared step by step.

The IGRF removal subtracts the regional field (~58 000 nT), so only its spatial variation
(change minus its median) is drawn in the maps and the profile.

Steps 1-2 (GPS lag) shift the positions along the line and change no magnetic column, so they
are not in the table.

Output: runs/<campaign>/<run_name>/m02_magnetics/impact/
    impact_magnitudes.csv / .png   size of each step (table and chart)
    impact_diff_maps.png           where each step acts (one map per step)
    impact_profile.png             the change of each step along one production line
    README.md                      the table in plain language

Run (after the steps, the project root):
    python -m src.m02_magnetics.impact

It is also written at the end of `python -m src.m02_magnetics.run` when steps 3-8 ran.
Which columns exist depends on the steps already run; missing steps are left out.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pyarrow.parquet as pq

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths

# (M2 step, action, input column, output column, sensor)
CHAIN = [
    (3, 'Diurnal correction',  'Mag1C',              'Mag1_Diurnal',        'Mag1'),
    (3, 'Diurnal correction',  'Mag2C',              'Mag2_Diurnal',        'Mag2'),
    (4, 'IGRF removal',        'Mag1_Diurnal',       'Mag1_IGRF',           'Mag1'),
    (4, 'IGRF removal',        'Mag2_Diurnal',       'Mag2_IGRF',           'Mag2'),
    (5, 'Heading correction',  'Mag1_IGRF',          'Mag1_IGRF_head',      'Mag1'),
    (5, 'Heading correction',  'Mag2_IGRF',          'Mag2_IGRF_head',      'Mag2'),
    (6, 'Sensor average',      'Mag1_IGRF_head',     'Mag_IGRF_head',       'Mag1 -> mean'),
    (7, 'Tie-line levelling',  'Mag_IGRF_head',      'Mag_IGRF_head_level', 'mean'),
    (8, 'Micro-levelling',     'Mag_IGRF_head_level', 'Mag_Final',          'mean'),
]


def _collect(selected: pd.DataFrame, run_root: Path) -> pd.DataFrame:
    """Valid on-line rows of the selected segments of every flight, with every chain column found."""
    wanted = {c for _, _, a, b, _ in CHAIN for c in (a, b)}
    keep = [('flight_id'), 'line_id', 'line_valid', 'Xgps', 'Ygps']
    pairs = set(zip(selected['flight_id'].astype(str).str.zfill(5), selected['line_id'].astype(int)))
    parts = []
    for _, fr in selected[['date', 'flight_id']].drop_duplicates().iterrows():
        path = paths.m02_parquets(run_root) / fr['date'] / f"flight_{fr['flight_id']}_m02.parquet"
        if not path.exists():
            continue
        names = set(pq.ParquetFile(path).schema.names)
        cols = [c for c in keep if c in names] + [c for c in sorted(wanted) if c in names]
        df = pd.read_parquet(path, columns=cols)
        df = df[df['line_id'].notna() & df['line_valid'].astype(bool)].copy()
        if df.empty:
            continue
        fid = df['flight_id'].astype(str).str.zfill(5)
        df = df[[(f, int(l)) in pairs for f, l in zip(fid, df['line_id'])]]
        parts.append(df)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def _steps_present(df: pd.DataFrame) -> list[dict]:
    out = []
    for step, action, a, b, sensor in CHAIN:
        if a in df.columns and b in df.columns and (df[a].notna() & df[b].notna()).any():
            out.append(dict(step=step, action=action, a=a, b=b, sensor=sensor,
                            label=f"Step {step} {action} ({sensor})"))
    return out


def impact_table(df: pd.DataFrame, steps: list[dict]) -> pd.DataFrame:
    """Size of the change of every step: mean, spread and the order of magnitude of the largest changes."""
    rows = []
    for st in steps:
        d = (df[st['b']] - df[st['a']]).dropna()
        igrf = st['action'] == 'IGRF removal'
        p95 = float(np.percentile(np.abs(d - d.median() if igrf else d), 95)) if len(d) else np.nan
        rows.append(dict(step=st['step'], action=st['action'], sensor=st['sensor'],
                         input=st['a'], output=st['b'], n_points=len(d),
                         mean_nT=d.mean(), std_nT=d.std(), median_abs_nT=d.abs().median(),
                         p95_abs_nT=p95,
                         order_of_magnitude_nT=10.0 ** np.floor(np.log10(p95)) if p95 and p95 > 0 else np.nan))
    return pd.DataFrame(rows)


def _fmt(v: float) -> str:
    return f'{v:,.3g}' if abs(v) < 1000 else f'{v:,.0f}'


def write_readme(out_dir: Path, tag: str, stats: pd.DataFrame, n_rows: int) -> None:
    lines = [f'# Size of each correction ({tag})', '',
             'Each step is `output column - input column` (nT). The chain is cumulative: the final column '
             'is the compensated field plus all these changes, one after the other. '
             f'Computed on {n_rows:,} valid points of the selected lines.', '',
             '`order` is the order of magnitude of the typical largest change (95th percentile of |change|). '
             'The IGRF removal subtracts the regional field (~58 000 nT): its spatial part is what the map '
             'shows (median removed) and it is left out of the profile. "Sensor average" is shown as '
             'average minus Mag1, i.e. half of (Mag2 - Mag1) when both sensors are used.', '',
             'Steps 1-2 (GPS lag) shift positions and change no magnetic column. A step that has not been '
             'run is not in the table; where a step ran on only some flights, `n_points` says how many '
             'points it covers.', '',
             '| Step | What | Sensor | Input -> output | Points | Mean | Std | Median abs | p95 abs | Order |',
             '|---|---|---|---|---|---|---|---|---|---|']
    for r in stats.itertuples():
        order = (f'~{abs(r.mean_nT):,.0f} nT (spatial part ~{_fmt(r.order_of_magnitude_nT)} nT)'
                 if r.action == 'IGRF removal' else f'~{_fmt(r.order_of_magnitude_nT)} nT')
        lines.append(f'| {r.step} | {r.action} | {r.sensor} | {r.input} -> {r.output} | {r.n_points:,} | '
                     f'{_fmt(r.mean_nT)} | {_fmt(r.std_nT)} | {_fmt(r.median_abs_nT)} | '
                     f'{_fmt(r.p95_abs_nT)} | {order} |')
    lines += ['', 'Files: `impact_magnitudes.csv` / `.png` (this table), `impact_diff_maps.png` (where each step '
                  'acts), `impact_profile.png` (each step along one production line).']
    (out_dir / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def write_impact(selected: pd.DataFrame, run_root: Path, out_root: Path, tag: str = '') -> None:
    """Build the impact table, chart, maps and profile of the steps already run."""
    out_dir = out_root / 'impact'
    df = _collect(selected, run_root)
    if df.empty:
        print('  [IMPACT] no M2 data found: nothing written.')
        return
    steps = _steps_present(df)
    if not steps:
        print('  [IMPACT] no correction step found in the data: nothing written.')
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob('*'):
        old.unlink()

    stats = impact_table(df, steps)
    stats.round(3).to_csv(out_dir / 'impact_magnitudes.csv', index=False)
    write_readme(out_dir, tag or out_root.parent.name, stats, len(df))

    print('\n  Size of each correction (output - input, nT):')
    for r in stats.itertuples():
        print(f"    Step {r.step} {r.action:<19s} {r.sensor:<12s} mean {r.mean_nT:>11,.2f}   "
              f"std {r.std_nT:>7.2f}   p95 |.| {r.p95_abs_nT:>7.2f}   ({r.n_points:,} points)")

    # chart: mean +- std of each step, in processing order
    fig, ax = plt.subplots(figsize=(10, 0.45 * len(steps) + 1.8))
    y = np.arange(len(stats))[::-1]
    ax.barh(y, stats['mean_nT'], xerr=stats['std_nT'], color='#3b6ea5', ecolor='#555', capsize=2)
    ax.set_yticks(y)
    ax.set_yticklabels([s['label'] for s in steps], fontsize=8)
    ax.set_xscale('symlog', linthresh=1)
    ax.axvline(0, color='k', lw=0.6)
    ax.set_xlabel('mean +- std of (output - input), nT   [symlog axis: the IGRF removal is ~58 000 nT]')
    ax.set_title('Size of each correction, in processing order')
    fig.tight_layout()
    fig.savefig(out_dir / 'impact_magnitudes.png', dpi=130)
    plt.close(fig)

    # one map per step (Mag1 chain and the steps after the average)
    mapped = [s for s in steps if s['sensor'] != 'Mag2']
    sample = df.iloc[::5]
    ncols = 2
    nrows = (len(mapped) + ncols - 1) // ncols
    fig, axes = plt.subplots(nrows, ncols, figsize=(7 * ncols, 5.4 * nrows), squeeze=False)
    for ax, st in zip(axes.flat, mapped):
        d = sample[st['b']] - sample[st['a']]
        if st['action'] == 'IGRF removal':
            d = d - d.median()
        ok = d.notna()
        lim = float(np.nanpercentile(np.abs(d[ok]), 98)) or 1.0
        sc = ax.scatter(sample.loc[ok, 'Xgps'], sample.loc[ok, 'Ygps'], c=d[ok], s=0.6, cmap='RdBu_r',
                        vmin=-lim, vmax=lim, linewidths=0, rasterized=True)
        ax.set_title(st['label'] + ('  (median removed)' if st['action'] == 'IGRF removal' else ''), fontsize=9)
        ax.set_aspect(1 / np.cos(np.radians(sample['Ygps'].mean())))
        ax.tick_params(labelsize=7)
        fig.colorbar(sc, ax=ax, shrink=0.8, label='nT')
    for ax in list(axes.flat)[len(mapped):]:
        ax.set_visible(False)
    fig.suptitle('What each step changes (output minus input, nT)', fontsize=11)
    fig.tight_layout()
    fig.savefig(out_dir / 'impact_diff_maps.png', dpi=90, bbox_inches='tight')
    plt.close(fig)

    # profile along the production line with most points
    last = steps[-1]['b']
    prod = df[(df['line_id'] < 30000) & df[last].notna()]      # a line the last step reached
    if not prod.empty:
        line = prod['line_id'].value_counts().idxmax()
        sel = prod[prod['line_id'] == line].sort_values('Xgps')
        shown = [s for s in steps if s['action'] != 'IGRF removal' and s['sensor'] != 'Mag2'
                 and (sel[s['b']] - sel[s['a']]).notna().any()]
        fig, axes = plt.subplots(len(shown) + 1, 1, figsize=(11, 1.7 * (len(shown) + 1)), sharex=True,
                                 squeeze=False)
        axes = axes.ravel()
        axes[0].plot(sel['Xgps'], sel[last], lw=0.7, color='k')
        axes[0].set_ylabel(last, fontsize=7)
        axes[0].set_title(f'Line {int(line)}: last column and the change of each step '
                          f'(the IGRF removal is left out, it is ~58 000 nT)', fontsize=9)
        for ax, st in zip(axes[1:], shown):
            ax.plot(sel['Xgps'], sel[st['b']] - sel[st['a']], lw=0.7, color='#b2182b')
            ax.set_ylabel(f"Step {st['step']}\n{st['action']}", fontsize=7)
            ax.axhline(0, color='#999', lw=0.4)
            ax.tick_params(labelsize=7)
        axes[-1].set_xlabel('Longitude (deg)')
        fig.tight_layout()
        fig.savefig(out_dir / 'impact_profile.png', dpi=110)
        plt.close(fig)
    print(f"  [IMPACT] written to {out_dir.relative_to(PROJECT_ROOT)}")


if __name__ == '__main__':
    cfg = paths.load_config()
    sel_all = pd.read_csv(paths.line_selection_path(cfg), dtype={'flight_id': str})
    sel_all = sel_all[sel_all['selected'] == True]
    write_impact(sel_all, paths.run_dir(cfg), paths.module_dir(cfg, 'm02'), cfg['campaign']['name'])
