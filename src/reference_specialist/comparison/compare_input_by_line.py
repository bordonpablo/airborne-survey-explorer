"""
Compare OUR raw and compensated magnetic data with the specialist's, line by line and sensor by sensor.

Geophysical idea: every correction of the chain starts from the compensated field. If the two chains do not
start from the same raw readings, any difference found later (diurnal, IGRF, levelling...) is partly an error
inherited from the input. The compensation itself (compensated minus raw: the magnetic signature of the
aircraft removed by the acquisition system) is the same value on both sides, so the question is whether the
RAW readings agree, and where they do not.

For each (flight, line, sensor) the script reports, over the points matched by time (never by position):
    raw diff   = our raw - his raw
    comp diff  = our compensated - his compensated
    comp-corr  = (our C - our raw) - (his C - his raw)   (difference between the two compensations)
as mean, std, 95th percentile of the absolute value, and maximum absolute value. A line is flagged when 95 %
of its points do not agree within FLAG_P95_NT, or when any point differs more than FLAG_MAX_NT.

Input : runs/<campaign>/<run_name>/m02_magnetics/data/ (ours), data/reference/<area>/magnetics.dat (his)
Output: runs/<campaign>/comparison_specialist/<run_name>/input_by_line/
            input_by_line.csv      one row per (flight, line, sensor)
            input_by_line.png      std of the raw difference per line, both sensors (labels in Spanish)
            input_points_map.png   where the points with a raw difference above FLAG_MAX_NT are

Usage (from the project root):
    python src/reference_specialist/comparison/compare_input_by_line.py Nisleg_2022 [run_name]
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

from src.reference_specialist.specialist_maps.plot_specialist_magnetics import read_dat, normalise_ids, REF_ROOT, RUNS_ROOT
from src.reference_specialist.comparison.compare_m02 import load_ours, match_points, CAMPAIGNS
from src.reference_specialist.comparison.build_comparison_page import find_run

FLAG_P95_NT = 0.5      # a line is flagged if 95 % of its points differ by more than this
FLAG_MAX_NT = 5.0      # ... or if any point differs by more than this
SENSORS = (1, 2)


def summary(d: np.ndarray, prefix: str) -> dict:
    """mean, std, p95 of |d| and max |d| of a difference, with a column prefix."""
    a = np.abs(d)
    return {f'{prefix}_mean': d.mean(), f'{prefix}_std': d.std(), f'{prefix}_p95': np.percentile(a, 95),
            f'{prefix}_max': a.max()}


def main(campaign: str, run_name: str | None) -> None:
    ref = CAMPAIGNS[campaign]
    run_name = find_run(campaign, run_name)
    out_dir = RUNS_ROOT / campaign / 'comparison_specialist' / run_name / 'input_by_line'
    out_dir.mkdir(parents=True, exist_ok=True)

    print("Reading the specialist's delivery and our M2 parquets ...")
    spec = normalise_ids(read_dat(REF_ROOT / ref['dat'], REF_ROOT / ref['ddf']))
    ours = load_ours(RUNS_ROOT / campaign / run_name)
    our_cols = [f'Mag{s}{c}' for s in SENSORS for c in ('', 'C')]
    m = match_points(ours, spec, our_cols, ref['utc_offset_s'])
    print(f"Matched points: {len(m):,}")

    rows = []
    for s in SENSORS:
        mm = m.dropna(subset=[f'our_Mag{s}', f'our_Mag{s}C', f'Mag{s}_raw', f'Mag{s}_C', 'Line'])
        raw = mm[f'our_Mag{s}'] - mm[f'Mag{s}_raw']
        comp = mm[f'our_Mag{s}C'] - mm[f'Mag{s}_C']
        cc = (mm[f'our_Mag{s}C'] - mm[f'our_Mag{s}']) - (mm[f'Mag{s}_C'] - mm[f'Mag{s}_raw'])
        tab = mm[['flight', 'Line']].assign(raw=raw.values, comp=comp.values, cc=cc.values)
        for (fl, ln), g in tab.groupby(['flight', 'Line']):
            r = dict(flight=int(fl), line=int(ln), sensor=s, n=len(g))
            r.update(summary(g['raw'].values, 'raw'))
            r.update(summary(g['comp'].values, 'comp'))
            r.update(summary(g['cc'].values, 'comp_corr'))
            rows.append(r)
    t = pd.DataFrame(rows).sort_values(['sensor', 'flight', 'line']).reset_index(drop=True)
    t['flag'] = (t['raw_p95'] > FLAG_P95_NT) | (t['raw_max'] > FLAG_MAX_NT)
    t.round(4).to_csv(out_dir / 'input_by_line.csv', index=False)

    for s in SENSORS:
        ts = t[t.sensor == s]
        print(f"\nMag{s}: {len(ts)} (flight, line) segments, {int(ts.flag.sum())} flagged "
              f"(raw p95 > {FLAG_P95_NT} nT or max > {FLAG_MAX_NT} nT)")
        print(f"  raw diff   : median of line std {ts.raw_std.median():.3f} nT, 90th percentile {ts.raw_std.quantile(.9):.3f}, max {ts.raw_std.max():.2f}")
        print(f"  comp-corr  : median of line std {ts.comp_corr_std.median():.3f} nT, max {ts.comp_corr_std.max():.3f}")
        print(ts.sort_values('raw_std', ascending=False).head(8)[['flight', 'line', 'n', 'raw_mean', 'raw_std', 'raw_max', 'comp_corr_std']].round(2).to_string(index=False))

    # figure 1: how much our raw differs from his, one bar per (flight, line)
    fig, axs = plt.subplots(2, 1, figsize=(16, 9))
    for ax, s in zip(axs, SENSORS):
        ts = t[t.sensor == s].reset_index(drop=True)
        ax.bar(ts.index, ts.raw_std.clip(lower=0.01), color=np.where(ts.flag, '#c0392b', '#33506b'), width=0.9)
        ax.set_yscale('log')
        ax.set_ylim(0.01, 20)
        ax.axhline(FLAG_P95_NT, color='grey', lw=0.7, ls='--')
        ax.text(len(ts) - 0.5, FLAG_P95_NT * 1.1, f'{FLAG_P95_NT} nT', ha='right', fontsize=7, color='grey')
        ax.set_ylabel(f'Mag{s}: desviación de la diferencia (nT, escala log)', fontsize=9)
        for i, r in ts.nlargest(8, 'raw_std').iterrows():
            ax.text(i, r.raw_std * 1.15, f'{int(r.flight)}/{int(r.line)}', ha='center', fontsize=7, rotation=90)
        flights = ts.flight.values
        edges = [0] + [i for i in range(1, len(ts)) if flights[i] != flights[i - 1]] + [len(ts)]
        ax.set_xticks([(a + b) / 2 for a, b in zip(edges[:-1], edges[1:])])
        ax.set_xticklabels([f'vuelo {int(flights[a])}' for a in edges[:-1]], rotation=60, fontsize=7)
        for e in edges[1:-1]:
            ax.axvline(e - 0.5, color='#cccccc', lw=0.5)
    fig.suptitle('Dato crudo del magnetómetro: nuestro menos el suyo. Una barra por línea de vuelo (agrupadas por vuelo).\n'
                 'Altura de la barra = cuánto varía la diferencia a lo largo de la línea (0,01 = idénticos; 1 o más = difieren). '
                 'Rojo: línea marcada. Rótulo: vuelo/línea de las 8 peores.', fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out_dir / 'input_by_line.png', dpi=110)
    plt.close(fig)

    # figure 2: where the points with a large raw difference are (axes in km)
    fig, axs = plt.subplots(1, 2, figsize=(15, 7.5))
    for ax, s in zip(axs, SENSORS):
        mm = m.dropna(subset=[f'our_Mag{s}', f'Mag{s}_raw'])
        d = mm[f'our_Mag{s}'] - mm[f'Mag{s}_raw']
        big = d.abs() > FLAG_MAX_NT
        ax.scatter(mm.east / 1000, mm.north / 1000, s=0.2, c='#dddddd', rasterized=True)
        sc = ax.scatter(mm.east[big] / 1000, mm.north[big] / 1000, s=3, c=d[big], cmap='coolwarm', vmin=-40, vmax=40, rasterized=True)
        plt.colorbar(sc, ax=ax, label='nuestro crudo menos el suyo (nT)', fraction=0.04)
        ax.set_aspect('equal')
        ax.set_xlabel('Este, UTM 48N (km)')
        ax.set_ylabel('Norte, UTM 48N (km)')
        ax.set_title(f'Mag{s}: en gris todos los puntos; en color los {int(big.sum()):,} puntos donde el crudo '
                     f'difiere más de {FLAG_MAX_NT:.0f} nT ({100 * big.mean():.2f} % del total)', fontsize=9)
    fig.tight_layout()
    fig.savefig(out_dir / 'input_points_map.png', dpi=110)
    plt.close(fig)
    print(f"\nSaved in: {out_dir}")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'Nisleg_2022', sys.argv[2] if len(sys.argv) > 2 else None)
