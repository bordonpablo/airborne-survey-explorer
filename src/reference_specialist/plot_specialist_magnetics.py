"""
Specialist magnetic columns -> maps, step-by-step impact figures, GeoPackage and QGIS project.

Works for every campaign that has the specialist's Geosoft delivery (magnetics.dat + .ddf) in
data/reference/<campaign_dir>/. The columns are read from the .ddf, so the same script copes with
the different column names of each delivery (Nisleg: Mag1_C, Mag_Final ...; Mandalgobi:
Mag1_comp, Mag_Drape_* ...; Mandalgobi PMC adds *_comp_clean). Columns a delivery does not have
are skipped.

Geophysical idea: the specialist delivers every intermediate column of the magnetic chain
(raw -> compensated -> diurnal -> IGRF removal -> heading -> averaging -> levelling -> ...).
Plotting each column, and the DIFFERENCE between consecutive columns, shows what each step
changes and where. Those are the figures to compare with our own M2 steps.

Output (not in git: runs/ is ignored) in runs/<campaign>/reference_specialist/:
    maps_points/[<variant>/]   one map per column, numbered in processing order, drawn as points
    maps_filled/[<variant>/]   the same maps interpolated to a 60 m grid (fills the space between lines)
    impact/[<variant>/]        what each step changes: difference maps, magnitudes, profile
    gis/                       <campaign>_specialist.qgs, all_columns[_<variant>].gpkg, per_column[_<variant>]/
    docs/                      notes about the delivery (line lists, line selection) - kept by hand
(<variant> sub-folders exist only when a campaign has more than one delivery, e.g. RT and PMC.)

All maps and the QGIS styles use the same colour scale: SURVEY_CMAP (blue = low values, then green,
yellow, orange, red, magenta = high values).

Usage (from the project root):
    python src/reference_specialist/plot_specialist_magnetics.py                    # all campaigns
    python src/reference_specialist/plot_specialist_magnetics.py Nisleg_2022
    python src/reference_specialist/plot_specialist_magnetics.py Mandalgobi_2019
    python src/reference_specialist/plot_specialist_magnetics.py Nisleg_2022 --maps-only   # skip impact and GIS
"""

import re
import sys
import uuid
from pathlib import Path
from xml.etree.ElementTree import SubElement

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from mpl_toolkits.axes_grid1 import make_axes_locatable
import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.m00_preparation import export_qgis as eq    # reuse the .qgs helpers of M0

REF_ROOT = PROJECT_ROOT / 'data' / 'reference'
RUNS_ROOT = PROJECT_ROOT / 'runs'

# campaign (runs/ folder name) -> reference folder, UTM CRS and the deliveries to process
CAMPAIGNS = {
    'Nisleg_2022': dict(
        ref_dir='Nisleg', crs='EPSG:32648',
        variants=[('specialist', 'magnetics.dat', 'magnetics.ddf')]),
    'Mandalgobi_2019': dict(
        ref_dir='Mandalgobi', crs='EPSG:32648',
        variants=[('RT', 'magnetics.dat', 'magnetics.ddf'),
                  ('PMC', 'magnetics_PMC.dat', 'magnetics_PMC.ddf')]),
}

# ---------------------------------------------------------------------------
# Processing chains, in order. Names not present in a delivery are skipped.
# ---------------------------------------------------------------------------
MAG1 = ['Mag1_raw', 'Mag1_C', 'Mag1_comp', 'Mag1_comp_clean', 'Mag1_Diurnal', 'Mag1_IGRF', 'Mag1_IGRF_head']
MAG2 = ['Mag2_raw', 'Mag2_C', 'Mag2_comp', 'Mag2_comp_clean', 'Mag2_Diurnal', 'Mag2_IGRF', 'Mag2_IGRF_head']
FINAL = ['Mag_IGRF', 'Mag_IGRF_head', 'Mag_IGRF_head_level', 'Mag_Final',
         'Mag_Drape_IGRF', 'Mag_Drape_head', 'Mag_Drape_level', 'Mag_Drape_final']
OTHER = ['Mag_Grad', 'Mag_Grad_C', 'Mag_Grad_raw', 'Mag_Grad_comp', 'Mag_grad_comp', 'IGRF']
# BaseMag / Diurnal are NOT mapped: the base station is a fixed ground point, its signal is a time
# series, a map of it would only show flight timing. They stay as attributes in the GeoPackage.

DESCRIPTION = {
    'raw': 'raw field', 'C': 'compensated (aircraft interference removed)',
    'comp': 'compensated (aircraft interference removed)', 'comp_clean': 'compensated and cleaned',
    'Diurnal': 'after diurnal correction', 'IGRF': 'residual after IGRF removal',
    'IGRF_head': 'residual after heading correction',
}

ID_ALIASES = {                      # normalised name -> candidates in the .ddf
    'line': ['Line', 'LineNo'], 'line_type': ['LineType'],
    'date': ['YYYYMMDD', 'Date_local', 'Date'], 'flight': ['Flight'],
    'fid': ['fid', 'fiducial'], 'east': ['East'], 'north': ['North'],
    'lon': ['Lon'], 'lat': ['Lat'],
}


def describe(col: str) -> str:
    """Short title: the column name plus its meaning when it is certain."""
    key = col.split('_', 1)[1] if col.startswith(('Mag1_', 'Mag2_')) else None
    return f'{col} - {DESCRIPTION[key]}' if key in DESCRIPTION else col


# ---------------------------------------------------------------------------
# Read .ddf / .dat
# ---------------------------------------------------------------------------

def parse_ddf(path: Path) -> list[dict]:
    """
    Read the column definitions of a Geosoft .ddf file.

    Line format:  NAME  START-END  TYPE  [MISSING(value)] ...
    START-END are 1-indexed inclusive byte positions of the fixed-width .dat file.
    """
    cols = []
    for line in path.read_text(encoding='latin-1').splitlines():
        tokens = line.strip().split()
        if len(tokens) < 3 or tokens[0] in ('TYPE(LINE)', 'GROUP'):
            continue
        m = re.match(r'(\d+)-(\d+)$', tokens[1])
        if not m:
            continue
        missing = None
        for tok in tokens[3:]:
            mm = re.match(r'MISSING\(([^)]+)\)', tok)
            if mm:
                missing = float(mm.group(1))
                break
        cols.append(dict(name=tokens[0], colspec=(int(m.group(1)) - 1, int(m.group(2))), missing=missing))
    return cols


def read_dat(dat_path: Path, ddf_path: Path) -> pd.DataFrame:
    """Read the fixed-width .dat with the .ddf layout; the .ddf missing value becomes NaN."""
    cols = parse_ddf(ddf_path)
    df = pd.read_fwf(dat_path, colspecs=[c['colspec'] for c in cols],
                     names=[c['name'] for c in cols], header=None)
    for c in cols:
        df[c['name']] = pd.to_numeric(df[c['name']], errors='coerce')
        if c['missing'] is not None:
            df.loc[np.isclose(df[c['name']].fillna(np.inf), c['missing'], rtol=0, atol=0.05), c['name']] = np.nan
    return df


def normalise_ids(df: pd.DataFrame) -> pd.DataFrame:
    """Add line / line_type / date / flight / fid / east / north / lon / lat under one name each."""
    for new, candidates in ID_ALIASES.items():
        for c in candidates:
            if c in df.columns:
                df[new] = df[c]
                break
    return df


def present(chain: list[str], df: pd.DataFrame) -> list[str]:
    return [c for c in chain if c in df.columns]


# ---------------------------------------------------------------------------
# Maps
# ---------------------------------------------------------------------------

# One colour scale for every map and every QGIS style: blue (low) -> green -> yellow -> orange -> red -> magenta (high)
SURVEY_CMAP = LinearSegmentedColormap.from_list(
    'survey', ['#2f3fc4', '#1e90d8', '#21b36b', '#a6d93a', '#f7e51c', '#f7a21b', '#e8341c', '#d11f6b', '#b0179e'])
FILL_CELL_M = 60            # grid cell of the filled maps (same as gridding.cell_size_m)
FILL_MAX_GAP_M = 300        # cells farther than this from any data point stay empty


def color_limits(values: pd.Series, symmetric: bool | None = None) -> tuple[float, float, LinearSegmentedColormap]:
    """
    2nd-98th percentile limits (outliers do not wash out the scale) and the colormap (always SURVEY_CMAP).

    symmetric True  -> limits symmetric around 0 (differences between steps), so 0 is the middle colour.
    symmetric False -> limits are the percentiles themselves.
    symmetric None  -> decided from the data: symmetric only if the column is centred near 0
                       (|median| less than half of the 2nd-98th spread). A residual such as
                       Mandalgobi's Mag_Drape_final (~+450 nT) is NOT centred, limits around 0
                       would waste half of the scale.
    """
    p2, p98 = np.nanpercentile(values, [2, 98])
    if symmetric is None:
        symmetric = abs(np.nanmedian(values)) < 0.5 * (p98 - p2)
    if symmetric:
        v = max(abs(p2), abs(p98))
        return -v, v, SURVEY_CMAP
    return p2, p98, SURVEY_CMAP


def fill_grid(east: np.ndarray, north: np.ndarray, values: np.ndarray,
              cell: float = FILL_CELL_M, max_gap: float = FILL_MAX_GAP_M):
    """
    Interpolate the along-line samples onto a regular grid to fill the space between lines.

    Geophysical idea: the aircraft samples the field only along the flight lines (250 m apart);
    gridding estimates the field between them. Here: samples are averaged per cell, then
    linearly interpolated (Delaunay triangulation). Cells farther than max_gap from any sample
    are masked, so nothing is invented outside the surveyed area.
    """
    from scipy.interpolate import griddata
    from scipy.spatial import cKDTree
    ix = np.floor((east - east.min()) / cell).astype(int)
    iy = np.floor((north - north.min()) / cell).astype(int)
    cells = pd.DataFrame({'ix': ix, 'iy': iy, 'v': values}).groupby(['ix', 'iy'], as_index=False).mean()
    cx = east.min() + (cells['ix'].to_numpy() + 0.5) * cell
    cy = north.min() + (cells['iy'].to_numpy() + 0.5) * cell
    gx = east.min() + (np.arange(ix.max() + 1) + 0.5) * cell
    gy = north.min() + (np.arange(iy.max() + 1) + 0.5) * cell
    xx, yy = np.meshgrid(gx, gy)
    grid = griddata((cx, cy), cells['v'].to_numpy(), (xx, yy), method='linear')
    dist, _ = cKDTree(np.c_[cx, cy]).query(np.c_[xx.ravel(), yy.ravel()])
    grid[(dist > max_gap).reshape(grid.shape)] = np.nan
    return gx, gy, grid


def draw_map(ax, df: pd.DataFrame, values: pd.Series, title: str, symmetric: bool | None = None,
             unit: str = 'nT', filled: bool = False) -> None:
    """Scatter map over UTM East/North of one series (aligned with df); filled=True grids it instead."""
    ok = values.notna() & df['east'].notna()
    if not ok.any():
        ax.set_title(f'{title}\n(no data)', fontsize=8)
        return
    vmin, vmax, cmap = color_limits(values[ok], symmetric)
    if filled:
        gx, gy, grid = fill_grid(df.loc[ok, 'east'].to_numpy(), df.loc[ok, 'north'].to_numpy(),
                                 values[ok].to_numpy())
        sc = ax.pcolormesh(gx, gy, grid, cmap=cmap, vmin=vmin, vmax=vmax, shading='nearest',
                           rasterized=True)
    else:
        sc = ax.scatter(df.loc[ok, 'east'], df.loc[ok, 'north'], c=values[ok], s=0.3,
                        cmap=cmap, vmin=vmin, vmax=vmax, rasterized=True)
    cax = make_axes_locatable(ax).append_axes('right', size='3%', pad=0.08)   # colour bar as tall as the map
    cb = plt.colorbar(sc, cax=cax)
    cb.set_label(unit, fontsize=7)
    cb.ax.tick_params(labelsize=6)
    ax.set_title(title, fontsize=8, pad=4)
    ax.set_aspect('equal')
    ax.tick_params(labelsize=6)
    ax.set_xlabel('Easting (m)', fontsize=6)
    ax.set_ylabel('Northing (m)', fontsize=6)


# What each column is, from the specialists' delivery notes (Readme_Especialista_*.txt).
COLUMN_INFO = {
    'raw': 'raw data',
    'C': 'compensated: aircraft interference removed',
    'comp': 'compensated: aircraft interference removed',
    'comp_clean': 'compensated and filtered (post-mission compensation only)',
    'Diurnal': 'previous column + Diurnal (diurnal variation removed)',
    'IGRF': 'previous column - IGRF (regional field removed, residual anomaly)',
    'IGRF_head': 'heading corrected',
    'Mag_IGRF': 'average of Mag1_IGRF and Mag2_IGRF',
    'Mag_IGRF_head': 'average of Mag1_IGRF_head and Mag2_IGRF_head',
    'Mag_IGRF_head_level': 'tie-line levelled',
    'Mag_Final': 'micro-levelled: final magnetic data',
    'Mag_Drape_IGRF': 'Mag_IGRF calculated for the idealised drape surface (height effects removed by up/down continuation)',
    'Mag_Drape_head': 'heading corrected',
    'Mag_Drape_level': 'tie-line levelled',
    'Mag_Drape_final': 'micro-levelled: final magnetic data',
    'Mag_Grad': 'magnetic gradient, raw', 'Mag_Grad_C': 'magnetic gradient, compensated',
    'Mag_Grad_raw': 'magnetic gradient, raw', 'Mag_Grad_comp': 'magnetic gradient, compensated',
    'Mag_grad_comp': 'magnetic gradient, compensated',
}


def column_info(col: str) -> str:
    key = col.split('_', 1)[1] if col.startswith(('Mag1_', 'Mag2_')) else col
    return COLUMN_INFO.get(key, COLUMN_INFO.get(col, ''))


def action_of(a: str, b: str) -> str:
    """Name of the processing step that turns column a into column b."""
    if b.endswith('comp_clean'):
        return 'filter'
    if b.endswith(('_C', '_comp')):
        return 'compensation'
    if b.endswith('Diurnal'):
        return 'diurnal correction'
    if a.startswith(('Mag1_', 'Mag2_')) and b.startswith('Mag_') and not b.startswith('Mag_Drape'):
        return 'average of the two sensors'
    if b.startswith(('Mag1_', 'Mag2_')) and b.endswith('_IGRF'):
        return 'IGRF removal'
    if b == 'Mag_Drape_IGRF':
        return 'continuation to the idealised drape'
    if b.endswith(('IGRF_head', 'Drape_head')):
        return 'heading correction'
    if b.endswith(('head_level', 'Drape_level')):
        return 'tie-line levelling'
    if b in ('Mag_Final', 'Mag_Drape_final'):
        return 'micro-levelling'
    return 'step'


def stage_prefixes(df: pd.DataFrame) -> dict[str, str]:
    """
    Number every column by its place in the processing order, so the files sort in order.
    Mag1 and Mag2 are two parallel chains: same number, letter a / b (01a_Mag1_raw, 01b_Mag2_raw).
    The final chain continues the numbering; the rest (gradients, IGRF field) get x1, x2 ...
    """
    m1, m2, fin = present(MAG1, df), present(MAG2, df), present(FINAL, df)
    pre = {c: f'{i + 1:02d}a' for i, c in enumerate(m1)}
    pre.update({c: f'{i + 1:02d}b' for i, c in enumerate(m2)})
    pre.update({c: f'{len(m1) + 1 + j:02d}' for j, c in enumerate(fin)})
    pre.update({c: f'x{j + 1}' for j, c in enumerate(present(OTHER, df))})
    return pre


def ordered_columns(df: pd.DataFrame) -> list[str]:
    pre = stage_prefixes(df)
    return sorted(pre, key=lambda c: pre[c])


def save_maps(df: pd.DataFrame, out_dir: Path, tag: str, filled: bool = False) -> None:
    """One numbered PNG per column (01a_Mag1_raw.png ...), summary panels, and a README. filled: gridded maps."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob('*.png'):          # remove files of earlier runs (other numbering)
        old.unlink()
    pre = stage_prefixes(df)
    columns = ordered_columns(df)
    for col in columns:
        fig, ax = plt.subplots(figsize=(10, 8))
        draw_map(ax, df, df[col], f'{tag} | {pre[col]} | {describe(col)}', filled=filled)
        fig.tight_layout()
        fig.savefig(out_dir / f'{pre[col]}_{col}.png', dpi=130, bbox_inches='tight')
        plt.close(fig)
    print(f'  {len(columns)} column maps -> {out_dir.relative_to(PROJECT_ROOT)}')

    for name, chain in (('mag1', MAG1), ('mag2', MAG2), ('final', FINAL), ('other', OTHER)):
        cols = present(chain, df)
        if len(cols) < 2:
            continue
        ncols = min(len(cols), 3)
        nrows = (len(cols) + ncols - 1) // ncols
        fig, axes = plt.subplots(nrows, ncols, figsize=(7 * ncols, 6.5 * nrows), squeeze=False)
        for ax, col in zip(axes.flat, cols):
            draw_map(ax, df, df[col], f'{pre[col]} | {describe(col)}', filled=filled)
        for ax in list(axes.flat)[len(cols):]:
            ax.set_visible(False)
        fig.suptitle(f'{tag} - {name} chain', fontsize=12)
        fig.tight_layout()
        fig.savefig(out_dir / f'summary_{name}.png', dpi=100, bbox_inches='tight')
        plt.close(fig)
    write_maps_readme(df, out_dir, tag, pre, columns, filled)


def write_maps_readme(df, out_dir: Path, tag: str, pre: dict, columns: list[str], filled: bool) -> None:
    fin = present(FINAL, df)
    order = ('average of the two sensors -> idealised drape -> heading -> tie-line levelling -> micro-levelling'
             if 'Mag_Drape_IGRF' in df.columns else
             'heading (per sensor) -> average of the two sensors -> tie-line levelling -> micro-levelling')
    note = {'PMC': '\nPMC = post-mission compensation: the compensation was recalculated after the survey with '
                   'a cloverleaf flight; it is unfiltered and Geointrepid then filters it (the *_comp_clean columns); '
                   'every later column derives from the filtered one.\n',
            'RT': '\nRT = real-time compensation (coefficients stored in the acquisition system, smoothed in real time).\n'
            }.get(tag, '')
    kind = ('Filled maps: the along-line samples are averaged per 60 m cell and linearly interpolated between '
            'lines; cells farther than 300 m from any sample are left empty. Values between lines are '
            'interpolated, not measured.' if filled else
            'Point maps: every sample drawn as a point, no interpolation.')
    lines = [f'# Specialist columns in processing order ({tag}, {"filled" if filled else "points"})', '', kind, '',
             'Files are numbered by step. `a` / `b` = sensor Mag1 / Mag2: two parallel chains with the same steps, '
             f'merged at step {pre[fin[0]] if fin else "?"}.', '',
             'The chain is **cumulative**: each column is built from the previous one of its chain '
             '(checked on the data: `Mag1_Diurnal = Mag1_comp + Diurnal`, `Mag1_IGRF = Mag1_Diurnal - IGRF`).',
             f'Order after raw/compensation/diurnal/IGRF: {order}.', note,
             'Colour scale: the same for every map (blue = low, green, yellow, orange, red, magenta = high), '
             'limits at the 2nd-98th percentile; symmetric around 0 if the column is centred near 0. '
             '`summary_*.png` show each chain side by side. One GeoPackage per column is in the `gis/` folder.', '',
             '| file | column | what it is |', '|---|---|---|']
    lines += [f'| {pre[c]}_{c}.png | {c} | {column_info(c)} |' for c in columns]
    (out_dir / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


# ---------------------------------------------------------------------------
# Step-by-step impact
# ---------------------------------------------------------------------------

def build_steps(df: pd.DataFrame) -> list[dict]:
    """
    Every step of the chain, numbered S01, S02 ... in processing order (output minus input).
    Mag1 and Mag2 steps alternate (same step of both sensors next to each other), then the link
    from the sensors to the averaged column, then the final chain.
    """
    m1, m2, fin = present(MAG1, df), present(MAG2, df), present(FINAL, df)
    pairs = []
    for k in range(max(len(m1), len(m2)) - 1):
        for chain in (m1, m2):
            if k + 1 < len(chain):
                pairs.append((chain[k], chain[k + 1]))
    if m1 and fin:
        pairs.append((m1[-1], fin[0]))
    pairs += list(zip(fin, fin[1:]))
    return [dict(num=f'S{n:02d}', a=a, b=b, action=action_of(a, b),
                 label=f'S{n:02d} {action_of(a, b)}: {a} -> {b}')
            for n, (a, b) in enumerate(pairs, 1)]


def save_impact(df: pd.DataFrame, out_dir: Path, tag: str) -> None:
    """Difference maps, magnitude chart + table and profile of every numbered step."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob('*'):
        old.unlink()
    steps = build_steps(df)
    if not steps:
        return
    diffs = {st['num']: df[st['b']] - df[st['a']] for st in steps}
    is_igrf = lambda st: st['action'] == 'IGRF removal'

    # 1. difference maps (own symmetric scale per panel: the steps differ by orders of magnitude)
    ncols = 2
    nrows = (len(steps) + ncols - 1) // ncols
    fig, axes = plt.subplots(nrows, ncols, figsize=(7 * ncols, 5.6 * nrows), squeeze=False)
    for ax, st in zip(axes.flat, steps):
        d = diffs[st['num']]
        if is_igrf(st):
            # this step subtracts the IGRF field (~58 000 nT): show only its spatial variation
            draw_map(ax, df, d - d.median(), f"{st['label']}  (minus its median {d.median():.0f} nT)", True)
        else:
            draw_map(ax, df, d, st['label'], True)
    for ax in list(axes.flat)[len(steps):]:
        ax.set_visible(False)
    fig.suptitle(f'{tag} - what each step changes (output minus input, nT)', fontsize=12)
    fig.tight_layout()
    fig.savefig(out_dir / 'impact_diff_maps.png', dpi=90, bbox_inches='tight')
    plt.close(fig)

    # 2. magnitude of each step: table + chart
    rows = []
    for st in steps:
        d = diffs[st['num']].dropna()
        p95 = float(np.percentile(np.abs(d - d.median() if is_igrf(st) else d), 95)) if len(d) else np.nan
        rows.append(dict(step=st['num'], action=st['action'], input=st['a'], output=st['b'],
                         mean_nT=d.mean(), std_nT=d.std(), median_abs_nT=d.abs().median(), p95_abs_nT=p95,
                         order_of_magnitude_nT=10.0 ** np.floor(np.log10(p95)) if p95 and p95 > 0 else np.nan))
    stats = pd.DataFrame(rows)
    stats.round(3).to_csv(out_dir / 'impact_magnitudes.csv', index=False)
    fig, ax = plt.subplots(figsize=(10, 0.45 * len(steps) + 2))
    ypos = np.arange(len(stats))[::-1]
    ax.barh(ypos, stats['mean_nT'], xerr=stats['std_nT'], color='#3b6ea5', ecolor='#555', capsize=2)
    ax.set_yticks(ypos)
    ax.set_yticklabels([st['label'] for st in steps], fontsize=7)
    ax.set_xscale('symlog', linthresh=1)
    ax.axvline(0, color='k', lw=0.6)
    ax.set_xlabel('mean +- std of (output - input), nT   [symlog axis: the IGRF removal is ~58 000 nT]')
    ax.set_title(f'{tag} - magnitude of each step, in processing order')
    fig.tight_layout()
    fig.savefig(out_dir / 'impact_magnitudes.png', dpi=130)
    plt.close(fig)
    write_impact_readme(out_dir, tag, stats)

    # 3. profile along the production line with most points
    prod = df[(df['line'] < 30000) & df['east'].notna()]
    if prod.empty:
        return
    line_id = prod['line'].value_counts().idxmax()
    sel = prod[prod['line'] == line_id].sort_values('east')
    shown = [st for st in steps if not is_igrf(st)]
    fig, axes = plt.subplots(len(shown) + 1, 1, figsize=(11, 1.6 * (len(shown) + 1)), sharex=True)
    last = present(FINAL, df)[-1]
    axes[0].plot(sel['east'], sel[last], lw=0.7, color='k')
    axes[0].set_ylabel(last, fontsize=7)
    axes[0].set_title(f'{tag} - line {int(line_id)}: final column and the change of each step '
                      f'(the IGRF removal is left out, it is ~58 000 nT)', fontsize=9)
    for ax, st in zip(axes[1:], shown):
        ax.plot(sel['east'], sel[st['b']] - sel[st['a']], lw=0.7, color='#b2182b')
        ax.set_ylabel(st['label'], fontsize=6, rotation=0, ha='right', va='center')
        ax.axhline(0, color='#999', lw=0.4)
        ax.tick_params(labelsize=6)
    axes[-1].set_xlabel('Easting (m)')
    fig.tight_layout()
    fig.savefig(out_dir / 'impact_profile.png', dpi=110)
    plt.close(fig)
    print(f'  impact figures -> {out_dir.relative_to(PROJECT_ROOT)}  (profile: line {int(line_id)})')


def write_impact_readme(out_dir: Path, tag: str, stats: pd.DataFrame) -> None:
    """Steps in processing order with the size of each change (order of magnitude)."""
    fmt = lambda v: f'{v:,.3g}' if abs(v) < 1000 else f'{v:,.0f}'
    lines = [f'# Size of each correction, in processing order ({tag})', '',
             'Each step = output column minus input column (nT). The chain is cumulative, so the final '
             'column is the raw field plus all these steps, one after the other.', '',
             '`order` is the order of magnitude of the typical largest change (95th percentile of |change|). '
             'The IGRF removal subtracts the regional field (~58 000 nT); its spatial part is what the map shows '
             '(median removed), and it is left out of the profile. The "average of the two sensors" step is '
             'shown as average minus Mag1, i.e. half of (Mag2 - Mag1).', '',
             '| step | what | input -> output | mean | std | median abs | p95 abs | order |', '|---|---|---|---|---|---|---|---|']
    for r in stats.itertuples():
        order = (f'~{abs(r.mean_nT):,.0f} nT (spatial part ~{fmt(r.order_of_magnitude_nT)} nT)'
                 if r.action == 'IGRF removal' else f'~{fmt(r.order_of_magnitude_nT)} nT')
        lines.append(f'| {r.step} | {r.action} | {r.input} -> {r.output} | {fmt(r.mean_nT)} | {fmt(r.std_nT)} | '
                     f'{fmt(r.median_abs_nT)} | {fmt(r.p95_abs_nT)} | {order} |')
    lines += ['', 'Files: `impact_diff_maps.png` (where each step acts), `impact_magnitudes.png/.csv` (this table), '
                  '`impact_profile.png` (each step along one production line).']
    (out_dir / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


# ---------------------------------------------------------------------------
# GeoPackage
# ---------------------------------------------------------------------------

LAYER = 'specialist_magnetics'


def save_geopackage(df: pd.DataFrame, path: Path, crs: str) -> None:
    """One point layer, every column of the delivery as an attribute (UTM easting/northing)."""
    ok = df['east'].notna() & df['north'].notna()
    # drop the normalised aliases: SQLite column names are case-insensitive ('line' would clash with 'Line')
    data = df.loc[ok].drop(columns=list(ID_ALIASES), errors='ignore')
    gdf = gpd.GeoDataFrame(data, geometry=gpd.points_from_xy(df.loc[ok, 'east'], df.loc[ok, 'north']), crs=crs)
    if path.exists():
        path.unlink()
    gdf.to_file(path, driver='GPKG', layer=LAYER, engine='pyogrio')
    print(f'  GeoPackage (all columns): {path.relative_to(PROJECT_ROOT)}  ({len(gdf):,} points)')


def save_correction_geopackages(df: pd.DataFrame, out_dir: Path, crs: str) -> None:
    """
    One GeoPackage per column, named like the maps (01a_Mag1_raw.gpkg ...), to open each step on
    its own in QGIS. Layer = the column name; attributes = line, flight, date, fiducial + the column.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob('*.gpkg'):
        old.unlink()
    ids = [c for c in ('line', 'flight', 'date', 'fid') if c in df.columns]
    pre = stage_prefixes(df)
    geom = gpd.points_from_xy(df['east'], df['north'])
    for col in ordered_columns(df):
        ok = (df['east'].notna() & df['north'].notna() & df[col].notna()).to_numpy()
        attrs = df.loc[ok, ids + [col]].rename(columns={'fid': 'fiducial'})   # 'fid' is reserved in GeoPackage
        gdf = gpd.GeoDataFrame(attrs, geometry=geom[ok], crs=crs)
        gdf.to_file(out_dir / f'{pre[col]}_{col}.gpkg', driver='GPKG', layer=col, engine='pyogrio')
    print(f'  {len(pre)} GeoPackages (one per column) -> {out_dir.relative_to(PROJECT_ROOT)}')


# ---------------------------------------------------------------------------
# QGIS project
# ---------------------------------------------------------------------------

N_CLASSES = 12


def ramp(cmap, n: int) -> list[str]:
    """n 'r,g,b' strings sampled from a matplotlib colormap (QGIS classes with the same colours as the maps)."""
    return [','.join(str(int(round(255 * v))) for v in cmap(i / (n - 1))[:3]) for i in range(n)]


def add_graduated_renderer(maplayer, col: str, values: pd.Series) -> None:
    """Graduated point renderer on column col, classes between the 2nd and 98th percentile."""
    vmin, vmax, cmap = color_limits(values.dropna())
    edges = np.linspace(vmin, vmax, N_CLASSES + 1)
    colors = ramp(cmap, N_CLASSES)
    rend = SubElement(maplayer, 'renderer-v2', type='graduatedSymbol', attr=col,
                      graduatedMethod='GraduatedColor', symbollevels='0', enableorderby='0', forceraster='0')
    ranges = SubElement(rend, 'ranges')
    symbols = SubElement(rend, 'symbols')
    for k in range(N_CLASSES):
        lower = -1e12 if k == 0 else edges[k]                 # open ends: values beyond the percentiles
        upper = 1e12 if k == N_CLASSES - 1 else edges[k + 1]  # keep the end colours
        label = f'{edges[k]:.1f} - {edges[k + 1]:.1f}'
        SubElement(ranges, 'range', lower=f'{lower:.6f}', upper=f'{upper:.6f}', symbol=str(k),
                   label=label, render='true', uuid='{' + uuid.uuid4().hex + '}')
        eq._marker_symbol(symbols, str(k), colors[k])


def build_project(out_dir: Path, name: str, crs: str, parts: list[dict]) -> Path:
    """
    QGIS project of one campaign. parts: one dict per delivery with gpkg (file name), tag,
    columns (to show), default (the one ticked) and df (colour classes and extent).

    One group per delivery; one layer per column. They all point to the SAME GeoPackage table,
    each with a graduated style on its column, so the data is not copied. Only the final product
    of each delivery is ticked when the project opens.
    """
    lon = pd.concat([p['df']['lon'] for p in parts]).dropna()
    lat = pd.concat([p['df']['lat'] for p in parts]).dropna()
    root = eq.new_project_root(crs, (lon.min(), lat.min(), lon.max(), lat.max()))
    tree_root = SubElement(root, 'layer-tree-group')
    SubElement(tree_root, 'custom-order', enabled='0')
    projectlayers = SubElement(root, 'projectlayers')

    for part in parts:
        group = SubElement(tree_root, 'layer-tree-group', name=part['tag'], checked='Qt::Checked', expanded='1')
        SubElement(group, 'custom-order', enabled='0')
        source = f"./{part['gpkg']}|layername={LAYER}"
        for col in part['columns']:
            layer_id = f'{LAYER}_{part["tag"]}_{col}_{uuid.uuid4().hex}'
            checked = 'Qt::Checked' if col == part['default'] else 'Qt::Unchecked'
            SubElement(group, 'layer-tree-layer', id=layer_id, name=f"{part['pre'][col]} {col}", checked=checked,
                       expanded='0', providerKey='ogr', source=source)
            ml = SubElement(projectlayers, 'maplayer', type='vector', geometry='Point')
            SubElement(ml, 'id').text = layer_id
            SubElement(ml, 'datasource').text = source
            SubElement(ml, 'layername').text = f"{part['tag']} {part['pre'][col]} {col}"
            SubElement(ml, 'provider', encoding='UTF-8').text = 'ogr'
            SubElement(ml, 'srs').append(eq._crs_element(crs))
            SubElement(ml, 'layerGeometryType').text = '0'
            add_graduated_renderer(ml, col, part['df'][col])
    eq.add_basemap(tree_root, projectlayers)
    path = eq.write_project(root, out_dir / f'{name}_specialist.qgs')
    print(f'  QGIS project: {path.relative_to(PROJECT_ROOT)}')
    return path


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def sub(base: Path, variant: str, multi: bool) -> Path:
    """base/<variant> when the campaign has several deliveries (RT and PMC), otherwise base itself."""
    return base / variant if multi else base


def process_campaign(campaign: str, maps_only: bool = False) -> None:
    """Maps (points and filled) for every delivery of the campaign; then impact figures and GIS files."""
    cfg = CAMPAIGNS[campaign]
    out_dir = RUNS_ROOT / campaign / 'reference_specialist'
    gis_dir = out_dir / 'gis'
    multi = len(cfg['variants']) > 1
    gis_dir.mkdir(parents=True, exist_ok=True)
    print(f'\n=== {campaign} ===', flush=True)
    parts = []
    for variant, dat_name, ddf_name in cfg['variants']:
        ref = REF_ROOT / cfg['ref_dir']
        print(f'\n[{variant}] reading {dat_name} ...', flush=True)
        df = normalise_ids(read_dat(ref / dat_name, ref / ddf_name))
        print(f'  {len(df):,} rows, {len(df.columns)} columns', flush=True)
        save_maps(df, sub(out_dir / 'maps_points', variant, multi), variant)
        save_maps(df, sub(out_dir / 'maps_filled', variant, multi), variant, filled=True)
        if maps_only:
            continue
        save_impact(df, sub(out_dir / 'impact', variant, multi), variant)
        gpkg = f'all_columns_{variant}.gpkg' if multi else 'all_columns.gpkg'
        save_geopackage(df, gis_dir / gpkg, cfg['crs'])
        save_correction_geopackages(df, gis_dir / (f'per_column_{variant}' if multi else 'per_column'), cfg['crs'])
        pre = stage_prefixes(df)
        final = present(FINAL, df)
        columns = ordered_columns(df)
        parts.append(dict(tag=variant, gpkg=gpkg, columns=columns, df=df, pre=pre,
                          default=final[-1] if final else columns[-1]))
    if parts:
        build_project(gis_dir, campaign, cfg['crs'], parts)
    print(f'\nOutput folder: {out_dir}', flush=True)


def main() -> None:
    args = sys.argv[1:]
    maps_only = '--maps-only' in args
    wanted = [a for a in args if a != '--maps-only'] or list(CAMPAIGNS)
    for campaign in wanted:
        if campaign not in CAMPAIGNS:
            raise SystemExit(f'Unknown campaign {campaign!r}; choose from {list(CAMPAIGNS)}')
        process_campaign(campaign, maps_only)


if __name__ == '__main__':
    main()
