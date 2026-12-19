"""
Specialist radiometric columns -> maps (points and filled), profiles per line and flight, impact of the
levelling steps, GeoPackages and a QGIS project.

Works for every campaign that has the specialist's Geosoft delivery (Radiometrics.dat + .ddf) in
data/reference/<campaign_dir>/. Column names differ a little between deliveries (upper/lower case,
Mandalgobi has the extra *_raw_NASVD columns, Nisleg has Tot_corr), so columns are found by
case-insensitive name and the ones a delivery does not have are skipped.

Geophysical idea: a gamma-ray spectrometer counts photons in energy windows (K at 1.46 MeV, U via
Bi-214 at 1.76 MeV, Th via Tl-208 at 2.61 MeV). The specialist delivers the whole chain, per element:
    raw windowed counts (cps) -> ground concentration after full-spectrum processing (corr)
    -> despiked (corr_clean) -> tie-line levelled (level) -> micro-levelled (final).
Mapping every column, and the profiles line by line, shows what each step does. These are the figures
to compare with our own M3 results.

Output (not in git: runs/ is ignored) in runs/<campaign>/reference_specialist/radiometrics/:
    maps_points/    one map per column, drawn as points, + README.md of the folder
    maps_filled/    the same maps interpolated to a 60 m grid (fills the space between lines)
    profiles/<date>/flight_<N>/line_<L>.png        all stages of one line, one panel per quantity
    profiles/<date>/flight_<N>/overlay_<type>.png  all lines of the flight on top of each other
    impact/         what despiking and levelling change (difference maps, magnitudes)
    gis/            <campaign>_radiometrics.qgs, all_columns.gpkg, per_column/, filled/ (GeoTIFFs)
    README.md       what every column is

All maps use the colour scale of the project (src/utils/colormaps.py).

Usage (from the project root):
    python src/reference_specialist/specialist_maps/plot_specialist_radiometrics.py                  # all campaigns
    python src/reference_specialist/specialist_maps/plot_specialist_radiometrics.py Nisleg_2022
    python src/reference_specialist/specialist_maps/plot_specialist_radiometrics.py Nisleg_2022 --maps-only   # maps only
"""

import sys
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

from src.m00_preparation import export_qgis as eq
from src.utils.colormaps import SURVEY_CMAP
from src.utils.grid_fill import fill_grid
from src.reference_specialist.specialist_maps import plot_specialist_magnetics as pm   # same reader of the Geosoft files

REF_ROOT = pm.REF_ROOT
RUNS_ROOT = pm.RUNS_ROOT
LAYER = 'specialist_radiometrics'
DAT_NAME, DDF_NAME = 'Radiometrics.dat', 'Radiometrics.ddf'

# ---------------------------------------------------------------------------
# Columns: groups, units, descriptions (from the specialists' delivery notes)
# ---------------------------------------------------------------------------
# group -> columns in processing order (lower case; the real name in each delivery is looked up)
GROUPS = {
    'K':     ['pot_raw', 'pot_raw_nasvd', 'pot_corr', 'pot_corr_clean', 'pot_level', 'pot_final'],
    'U':     ['ura_raw', 'ura_raw_nasvd', 'ura_corr', 'ura_corr_clean', 'ura_level', 'ura_final'],
    'Th':    ['tho_raw', 'tho_raw_nasvd', 'tho_corr', 'tho_corr_clean', 'tho_level', 'tho_final'],
    'Total': ['tot_raw', 'tot_raw_nasvd', 'tot_corr', 'tot_cps_level', 'tot_cps_final'],
    'Dose':  ['tot_ngyph', 'tot_ngyph_level', 'tot_ngyph_final'],
    'Env':   ['radon', 'cosmics', 'gps_alt', 'rad_alt', 'rad_alt_clean', 'humidity', 'pressure',
              'pressure_clean', 'temperature', 'temperature_clean', 'lifetime', 'livetime'],
}
GROUP_TITLE = {'K': 'Potassium', 'U': 'Uranium', 'Th': 'Thorium', 'Total': 'Total counts',
               'Dose': 'Air absorbed dose rate', 'Env': 'Radon, cosmics and flight environment'}
ID_COLUMNS = ['line', 'linetype', 'linetype_', 'yyyymmdd', 'date', 'date_local', 'flight', 'fid', 'fiducial', 'time',
              'gtime', 'gtime_local', 'east', 'north', 'lon', 'lat', 'systemtime', 'lineno']


def unit_of(key: str) -> str:
    """Unit of a (lower case) column name."""
    if key.endswith(('_raw', '_raw_nasvd')) or key in ('tot_raw', 'tot_corr', 'cosmics') or key.startswith('tot_cps'):
        return 'cps'
    if key.startswith('pot_'):
        return '% K'
    if key.startswith('ura_'):
        return 'eppm U'
    if key.startswith('tho_'):
        return 'eppm Th'
    if key.startswith('tot_ngyph'):
        return 'nGy/h'
    return {'gps_alt': 'm', 'rad_alt': 'm', 'rad_alt_clean': 'm', 'humidity': '%', 'pressure': 'mBar',
            'pressure_clean': 'mBar', 'temperature': 'deg C', 'temperature_clean': 'deg C'}.get(key, '')


# What each column is. Keys are lower case; (campaign, key) entries override the general text.
DESCRIPTION = {
    'pot_raw': 'Potassium: counts in the K window of the energy-calibrated (stabilised) spectrum, before any correction',
    'ura_raw': 'Uranium: counts in the U window (Bi-214) of the energy-calibrated spectrum, before any correction',
    'tho_raw': 'Thorium: counts in the Th window (Tl-208) of the energy-calibrated spectrum, before any correction',
    'tot_raw': 'Total counts of the energy-calibrated spectrum, before any correction',
    'pot_raw_nasvd': 'Potassium window counts from the NASVD-smoothed spectra (delivered for reference, not used in the processing)',
    'ura_raw_nasvd': 'Uranium window counts from the NASVD-smoothed spectra (reference only)',
    'tho_raw_nasvd': 'Thorium window counts from the NASVD-smoothed spectra (reference only)',
    'tot_raw_nasvd': 'Total counts from the NASVD-smoothed spectra (reference only)',
    'pot_corr': 'Potassium ground concentration after the full-spectrum (FSA) processing: background, height, radon and temperature/pressure corrections included',
    'ura_corr': 'Uranium ground concentration (equivalent U) after the full-spectrum (FSA) processing',
    'tho_corr': 'Thorium ground concentration (equivalent Th) after the full-spectrum (FSA) processing',
    'pot_corr_clean': 'Pot_corr despiked (short adaptive non-linear filter)',
    'ura_corr_clean': 'Ura_corr despiked (short adaptive non-linear filter)',
    'tho_corr_clean': 'Tho_corr despiked (short adaptive non-linear filter)',
    'pot_level': 'Pot_corr_clean tie-line levelled', 'ura_level': 'Ura_corr_clean tie-line levelled',
    'tho_level': 'Tho_corr_clean tie-line levelled',
    'pot_final': 'Pot_level micro-levelled: final potassium', 'ura_final': 'Ura_level micro-levelled: final uranium',
    'tho_final': 'Tho_level micro-levelled: final thorium',
    'tot_corr': 'Total counts as reported by GammAn (the spectrometer processing software)',
    'tot_cps_level': 'Total counts tie-line levelled',
    'tot_cps_final': 'Tot_cps_level micro-levelled: final total counts',
    'tot_ngyph': 'Air absorbed dose rate computed from the radioelements',
    'tot_ngyph_level': 'Dose rate tie-line levelled (not in the specialist readme: inferred from the name)',
    'tot_ngyph_final': 'Dose rate micro-levelled: final dose rate',
    'radon': 'Radon channel (as delivered; the readme gives no unit)',
    'cosmics': 'Cosmic counts',
    'gps_alt': 'GPS elevation',
    'rad_alt': 'Radar ground clearance',
    'rad_alt_clean': 'Radar ground clearance, filtered',
    'humidity': 'Humidity', 'pressure': 'Air pressure', 'pressure_clean': 'Air pressure, filtered',
    'temperature': 'Air temperature', 'temperature_clean': 'Air temperature, filtered',
    'lifetime': 'Live time of the spectrometer (values in the data are around 1.0)',
    'livetime': 'Live time of the spectrometer (values in the data are around 1.0)',
}
CAMPAIGN_DESCRIPTION = {
    ('Nisleg_2022', 'tot_cps_level'): 'Tot_corr tie-line levelled',
    ('Mandalgobi_2019', 'tot_cps_level'): 'Tot_NASVD tie-line levelled (as written in the specialist readme)',
    ('Nisleg_2022', 'rad_alt'): 'Radar ground clearance, filtered (the specialist smoothed it before the FSA processing)',
    ('Nisleg_2022', 'pressure'): 'Air pressure, filtered', ('Nisleg_2022', 'temperature'): 'Air temperature, filtered',
}
IDENTIFICATION = {
    'line': 'Line number (10010-10890: production lines, 30010 and up: tie lines)',
    'lineno': 'Line number (10010-10890: production lines, 30010 and up: tie lines)',
    'linetype': 'Line type (2: traverses, 4: ties)', 'yyyymmdd': 'Date, YYYYMMDD', 'date': 'Date (UTC), YYYYMMDD',
    'date_local': 'Local date (UTC + 8), YYYYMMDD', 'flight': 'Flight number', 'fid': 'Fiducial (row number)',
    'fiducial': 'Fiducial (row number)', 'time': 'Time, HHMMSS.ss', 'gtime': 'Seconds after midnight UTC',
    'gtime_local': 'Local seconds after midnight (UTC + 8)', 'east': 'Easting from differential GPS, m (UTM 48N)',
    'north': 'Northing from differential GPS, m (UTM 48N)', 'lon': 'Longitude (WGS84), degrees',
    'lat': 'Latitude (WGS84), degrees', 'systemtime': 'Acquisition system time',
}
CAMPAIGN_NOTES = {
    'Nisleg_2022': ['Despiking only changes uranium: the specialist notes that only the uranium data are affected '
                    '(in the data, Pot_corr and Pot_corr_clean are identical).',
                    'Tot_corr is the GammAn total count; the delivery has no unlevelled dose rate column.'],
    'Mandalgobi_2019': ['The delivery adds the `*_raw_NASVD` columns: the windows computed from NASVD-smoothed spectra, '
                        'delivered for comparison only.',
                        'The specialist notes (readme, summary) that the radiometric data of both areas hardly show any '
                        'geological response, so do not expect strong contrasts in the maps.'],
}

# colours of the processing stages in the profiles
STAGE_STYLE = {'corr': ('#9a9a9a', 0.8), 'clean': ('#2f6fd8', 0.9), 'level': ('#f08a1c', 0.9), 'final': ('#000000', 1.3)}


def resolve(df: pd.DataFrame) -> dict:
    """lower case name -> the column's real name in this delivery."""
    real = {c.lower(): c for c in df.columns if c not in pm.ID_ALIASES}     # the delivery's own names first
    for c in df.columns:
        real.setdefault(c.lower(), c)                                       # then the normalised aliases
    return real


def groups_present(df: pd.DataFrame) -> dict:
    """{group: [real column names]} with only the columns the delivery has (and with data), in order."""
    real = resolve(df)
    out = {}
    for g, keys in GROUPS.items():
        cols = [real[k] for k in keys if k in real and df[real[k]].notna().any()]
        if cols:
            out[g] = cols
    return out


def date_label(value) -> str:
    s = f'{int(value):08d}'
    return f'{s[:4]}-{s[4:6]}-{s[6:]}'


def numbering(groups: dict) -> dict:
    """column -> file prefix like 1K_03 (group order, step in the chain), so files sort in processing order."""
    pre = {}
    for gi, (g, cols) in enumerate(groups.items(), 1):
        for n, c in enumerate(cols, 1):
            pre[c] = f'{gi}{g}_{n:02d}'
    return pre


# ---------------------------------------------------------------------------
# Maps
# ---------------------------------------------------------------------------

def save_maps(df: pd.DataFrame, groups: dict, out_dir: Path, tag: str, filled: bool) -> None:
    """One numbered PNG per column plus one summary per group. filled=True: interpolated between lines."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob('*.png'):
        old.unlink()
    pre = numbering(groups)
    for g, cols in groups.items():
        for c in cols:
            unit = unit_of(c.lower())
            fig, ax = plt.subplots(figsize=(10, 8))
            pm.draw_map(ax, df, df[c], f'{tag} | {pre[c]} | {c}', symmetric=False, unit=unit, filled=filled)
            fig.tight_layout()
            fig.savefig(out_dir / f'{pre[c]}_{c}.png', dpi=120, bbox_inches='tight')
            plt.close(fig)
        if len(cols) > 1:
            ncols = min(len(cols), 3)
            nrows = (len(cols) + ncols - 1) // ncols
            fig, axes = plt.subplots(nrows, ncols, figsize=(7 * ncols, 6.5 * nrows), squeeze=False)
            for ax, c in zip(axes.flat, cols):
                pm.draw_map(ax, df, df[c], f'{pre[c]} | {c}', symmetric=False, unit=unit_of(c.lower()), filled=filled)
            for ax in list(axes.flat)[len(cols):]:
                ax.set_visible(False)
            fig.suptitle(f'{tag} - {GROUP_TITLE[g]}', fontsize=12)
            fig.tight_layout()
            fig.savefig(out_dir / f'summary_{g}.png', dpi=90, bbox_inches='tight')
            plt.close(fig)
    n = sum(len(c) for c in groups.values())
    print(f'  {n} {"filled" if filled else "point"} maps -> {out_dir.relative_to(PROJECT_ROOT)}')
    kind = ('Filled maps: the along-line samples are averaged per 60 m cell and linearly interpolated between '
            'lines; cells farther than 300 m from any sample are left empty. Values between lines are interpolated, '
            'not measured.' if filled else 'Point maps: every sample drawn as a point, no interpolation.')
    lines = [f'# Specialist radiometric columns ({"filled" if filled else "points"})', '', kind, '',
             'Colour scale: the same for every map of the project (blue = low, green, yellow, orange, red, '
             'magenta = high), limits at the 2nd and 98th percentile of each column. `summary_*.png` put the stages of '
             'one quantity side by side. File names: group number + group + step of the chain.', '',
             '| file | column | unit | what it is |', '|---|---|---|---|']
    for g, cols in groups.items():
        for c in cols:
            lines.append(f'| {pre[c]}_{c}.png | {c} | {unit_of(c.lower())} | {describe(tag, c)} |')
    (out_dir / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def describe(campaign: str, col: str) -> str:
    key = col.lower()
    return CAMPAIGN_DESCRIPTION.get((campaign, key), DESCRIPTION.get(key, 'not described in the specialist readme'))


# ---------------------------------------------------------------------------
# Profiles per line and per flight
# ---------------------------------------------------------------------------

def add_distance(df: pd.DataFrame) -> pd.DataFrame:
    """Distance along each (date, flight, line) in metres, from East/North, in fiducial order."""
    d = df.sort_values(['date', 'flight', 'line', 'fid']).copy()
    step = np.hypot(d.groupby(['date', 'flight', 'line'])['east'].diff(), d.groupby(['date', 'flight', 'line'])['north'].diff())
    d['dist_m'] = step.fillna(0).groupby([d['date'], d['flight'], d['line']]).cumsum()
    return d


def line_figure(seg: pd.DataFrame, real: dict, title: str, out_path: Path) -> None:
    """
    All stages of one line, one panel per quantity (x = distance along the line, m).

    Panels K / U / Th / total counts / dose rate overlay the processing stages (grey: corrected, blue: despiked,
    orange: tie-line levelled, black: final), so what each step does to the profile is visible at once.
    Then the raw window counts, radon and cosmics, and the radar height (the corrections depend on it).
    """
    g = lambda k: real.get(k)
    panels = []
    for name, stems, unit in (('Potassium', ('pot_corr', 'pot_corr_clean', 'pot_level', 'pot_final'), '% K'),
                              ('Uranium', ('ura_corr', 'ura_corr_clean', 'ura_level', 'ura_final'), 'eppm U'),
                              ('Thorium', ('tho_corr', 'tho_corr_clean', 'tho_level', 'tho_final'), 'eppm Th'),
                              ('Total counts', ('tot_corr', None, 'tot_cps_level', 'tot_cps_final'), 'cps'),
                              ('Dose rate', ('tot_ngyph', None, 'tot_ngyph_level', 'tot_ngyph_final'), 'nGy/h')):
        curves = [(k, st) for k, st in zip(stems, ('corr', 'clean', 'level', 'final')) if k and g(k)]
        if curves:
            panels.append((name, unit, [(g(k), seg[g(k)], st) for k, st in curves]))
    raw = [(g(k), seg[g(k)], None) for k in ('pot_raw', 'ura_raw', 'tho_raw') if g(k)]
    if raw:
        panels.append(('Raw window counts', 'cps', raw))
    env = [(g(k), seg[g(k)], None) for k in ('radon', 'cosmics') if g(k)]
    if env:
        panels.append(('Radon and cosmics', '', env))
    alt = g('rad_alt_clean') or g('rad_alt')
    if alt:
        panels.append(('Radar ground clearance', 'm', [(alt, seg[alt], 'final')]))
    fig, axes = plt.subplots(len(panels), 1, figsize=(13, 2.1 * len(panels)), sharex=True, squeeze=False)
    cycle = [SURVEY_CMAP(v) for v in (0.05, 0.45, 0.8)]
    for ax, (name, unit, curves) in zip(axes[:, 0], panels):
        for i, (label, values, stage) in enumerate(curves):
            color, lw = STAGE_STYLE[stage] if stage else (cycle[i % 3], 1.0)
            ax.plot(seg['dist_m'], values, color=color, lw=lw, label=label)
        ax.set_ylabel(f'{name}\n{unit}', fontsize=8)
        ax.legend(fontsize=6, loc='upper right', ncol=4)
        ax.grid(alpha=0.3)
        ax.tick_params(labelsize=7)
    axes[-1, 0].set_xlabel('Distance along the line (m)', fontsize=9)
    fig.suptitle(title, fontsize=11)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=100)
    plt.close(fig)


def overlay_figure(flight_df: pd.DataFrame, real: dict, title: str, out_path: Path) -> None:
    """
    All the lines of one flight on top of each other (x = distance along the line), final column of each quantity.
    Lines are coloured in flight order with the project scale. Comparing lines of the same flight shows
    line-to-line differences (level, noise) that tie-line and micro-levelling try to remove.
    """
    quantities = [(k, u) for k, u in (('pot_final', '% K'), ('ura_final', 'eppm U'), ('tho_final', 'eppm Th'),
                                      ('tot_cps_final', 'cps'), ('tot_ngyph_final', 'nGy/h')) if k in real]
    alt = 'rad_alt_clean' if 'rad_alt_clean' in real else 'rad_alt'
    if alt in real:
        quantities.append((alt, 'm'))
    lines = sorted(flight_df['line'].unique())
    fig, axes = plt.subplots(len(quantities), 1, figsize=(13, 2.3 * len(quantities)), sharex=True, squeeze=False)
    for ax, (key, unit) in zip(axes[:, 0], quantities):
        for n, lid in enumerate(lines):
            seg = flight_df[flight_df['line'] == lid]
            ax.plot(seg['dist_m'], seg[real[key]], lw=0.8, color=SURVEY_CMAP(n / max(len(lines) - 1, 1)),
                    label=str(int(lid)))
        ax.set_ylabel(f'{real[key]}\n{unit}', fontsize=8)
        ax.grid(alpha=0.3)
        ax.tick_params(labelsize=7)
    if len(lines) <= 14:
        axes[0, 0].legend(fontsize=6, ncol=7, loc='upper right', title='line', title_fontsize=6)
    axes[-1, 0].set_xlabel('Distance along the line (m)', fontsize=9)
    fig.suptitle(title, fontsize=11)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=100)
    plt.close(fig)


def save_profiles(df: pd.DataFrame, out_dir: Path, tag: str) -> None:
    """profiles/<date>/flight_<N>/line_<L>.png for every line and overlay_<type>.png for every flight."""
    real = resolve(df)
    d = add_distance(df.dropna(subset=['east', 'north']))
    n_lines = 0
    for (date, flight), fl in d.groupby(['date', 'flight']):
        folder = out_dir / date_label(date) / f'flight_{int(flight):05d}'
        for lid, seg in fl.groupby('line'):
            line_figure(seg, real, f'{tag}: flight {int(flight):05d}, line {int(lid)}, {date_label(date)}',
                        folder / f'line_{int(lid)}.png')
            n_lines += 1
        for kind, sub in (('production', fl[fl['line'] < 30000]), ('tie', fl[fl['line'] >= 30000])):
            if not sub.empty:
                overlay_figure(sub, real, f'{tag}: flight {int(flight):05d}, {kind} lines, {date_label(date)}',
                               folder / f'overlay_{kind}.png')
    print(f'  {n_lines} line profiles -> {out_dir.relative_to(PROJECT_ROOT)}')


# ---------------------------------------------------------------------------
# Impact of despiking and levelling
# ---------------------------------------------------------------------------

def impact_steps(groups: dict) -> list[dict]:
    """Consecutive columns of a chain with the same unit: despiking, tie-line levelling, micro-levelling."""
    steps = []
    for g in ('K', 'U', 'Th', 'Total', 'Dose'):
        cols = [c for c in groups.get(g, []) if 'nasvd' not in c.lower() and not c.lower().endswith('_raw')
                and c.lower() not in ('tot_raw',)]
        for a, b in zip(cols, cols[1:]):
            kb = b.lower()
            action = ('despiking' if kb.endswith('clean') else 'tie-line levelling' if 'level' in kb
                      else 'micro-levelling' if kb.endswith('final') else 'step')
            steps.append(dict(group=g, a=a, b=b, action=action, unit=unit_of(kb)))
    return steps


def save_impact(df: pd.DataFrame, groups: dict, out_dir: Path, tag: str) -> None:
    """Difference maps (output minus input) and a table of the size of each step."""
    steps = impact_steps(groups)
    if not steps:
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob('*'):
        old.unlink()
    ncols = 3
    nrows = (len(steps) + ncols - 1) // ncols
    fig, axes = plt.subplots(nrows, ncols, figsize=(7 * ncols, 5.6 * nrows), squeeze=False)
    rows = []
    for ax, st in zip(axes.flat, steps):
        diff = df[st['b']] - df[st['a']]
        pm.draw_map(ax, df, diff, f"{st['action']}: {st['a']} -> {st['b']}", True, st['unit'])
        d = diff.dropna()
        rows.append(dict(step=st['action'], input=st['a'], output=st['b'], unit=st['unit'], mean=d.mean(),
                         std=d.std(), median_abs=d.abs().median(), p95_abs=float(np.percentile(d.abs(), 95))))
    for ax in list(axes.flat)[len(steps):]:
        ax.set_visible(False)
    fig.suptitle(f'{tag}: what despiking and levelling change (output minus input)', fontsize=12)
    fig.tight_layout()
    fig.savefig(out_dir / 'impact_diff_maps.png', dpi=90, bbox_inches='tight')
    plt.close(fig)
    stats = pd.DataFrame(rows)
    stats.round(4).to_csv(out_dir / 'impact_magnitudes.csv', index=False)
    fmt = lambda v: f'{v:,.3g}'
    lines = [f'# Size of each despiking and levelling step ({tag})', '',
             'Each step = output column minus input column, in the unit of the column. The step from the raw '
             'window counts (cps) to the ground concentration (corr) is not shown: they are different quantities.', '',
             '| step | input -> output | unit | mean | std | median abs | p95 abs |', '|---|---|---|---|---|---|---|']
    for r in stats.itertuples():
        lines.append(f'| {r.step} | {r.input} -> {r.output} | {r.unit} | {fmt(r.mean)} | {fmt(r.std)} | '
                     f'{fmt(r.median_abs)} | {fmt(r.p95_abs)} |')
    lines += ['', 'Files: `impact_diff_maps.png` (where each step acts), `impact_magnitudes.csv` (this table).']
    (out_dir / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'  impact figures -> {out_dir.relative_to(PROJECT_ROOT)}')


# ---------------------------------------------------------------------------
# GIS: GeoPackages, GeoTIFFs and QGIS project
# ---------------------------------------------------------------------------

def save_gis(df: pd.DataFrame, groups: dict, gis_dir: Path, campaign: str, crs: str) -> None:
    """
    gis_dir/all_columns.gpkg      one point layer, every column as attribute
    gis_dir/per_column/<n>.gpkg   one GeoPackage per mapped column (line, flight, date, fiducial + the column)
    gis_dir/filled/<n>.tif        the interpolated grid of every mapped column (GeoTIFF, project CRS)
    gis_dir/<campaign>_radiometrics.qgs   project: one group of filled rasters, one of points, same colours
    """
    import rasterio
    from rasterio.transform import from_origin
    pts_dir, ras_dir = gis_dir / 'per_column', gis_dir / 'filled'
    for d in (pts_dir, ras_dir):
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob('*'):
            old.unlink()
    ok = df['east'].notna() & df['north'].notna()
    geom = gpd.points_from_xy(df['east'], df['north'])
    all_gdf = gpd.GeoDataFrame(df.loc[ok].drop(columns=list(pm.ID_ALIASES), errors='ignore'),
                               geometry=geom[ok.to_numpy()], crs=crs)
    all_path = gis_dir / 'all_columns.gpkg'
    if all_path.exists():
        all_path.unlink()
    all_gdf.to_file(all_path, driver='GPKG', layer=LAYER, engine='pyogrio')
    print(f'  GeoPackage (all columns): {all_path.relative_to(PROJECT_ROOT)}  ({len(all_gdf):,} points)')

    pre = numbering(groups)
    ids = [c for c in ('line', 'flight', 'date', 'fid') if c in df.columns]
    n_colors = 12
    rgb = [SURVEY_CMAP(i / (n_colors - 1))[:3] for i in range(n_colors)]
    colors_rgb = [','.join(str(int(round(255 * v))) for v in c) for c in rgb]
    colors_hex = ['#' + ''.join(f'{int(round(255 * v)):02x}' for v in c) for c in rgb]

    root = eq.new_project_root(crs, (df['lon'].min(), df['lat'].min(), df['lon'].max(), df['lat'].max()))
    tree_root = eq.SubElement(root, 'layer-tree-group')
    eq.SubElement(tree_root, 'custom-order', enabled='0')
    projectlayers = eq.SubElement(root, 'projectlayers')
    grp_filled = eq.SubElement(tree_root, 'layer-tree-group', name='filled (interpolated between lines)',
                               checked='Qt::Checked', expanded='1')
    grp_points = eq.SubElement(tree_root, 'layer-tree-group', name='points (measured)', checked='Qt::Checked', expanded='1')
    for g in (grp_filled, grp_points):
        eq.SubElement(g, 'custom-order', enabled='0')
    default = groups['K'][-1] if 'K' in groups else next(iter(groups.values()))[-1]

    for g, cols in groups.items():
        for c in cols:
            name = f'{pre[c]}_{c}'
            vmin, vmax, _ = pm.color_limits(df[c].dropna(), symmetric=False)
            good = (ok & df[c].notna()).to_numpy()
            pgdf = gpd.GeoDataFrame(df.loc[good, ids + [c]].rename(columns={'fid': 'fiducial'}), geometry=geom[good], crs=crs)
            pgdf.to_file(pts_dir / f'{name}.gpkg', driver='GPKG', layer=c, engine='pyogrio')

            # raster
            v = df.loc[good]
            gx, gy, grid = fill_grid(v['east'].to_numpy(), v['north'].to_numpy(), v[c].to_numpy())
            data = np.flipud(np.where(np.isnan(grid), -9999.0, grid)).astype('float32')
            with rasterio.open(ras_dir / f'{name}.tif', 'w', driver='GTiff', height=data.shape[0], width=data.shape[1],
                               count=1, dtype='float32', crs=crs, nodata=-9999.0,
                               transform=from_origin(gx[0] - 30, gy[-1] + 30, 60, 60)) as dst:
                dst.write(data, 1)
            eq.add_raster_layer(grp_filled, projectlayers, f'{pre[c]} {c} filled', f'./filled/{name}.tif', crs,
                                vmin, vmax, colors_hex, checked=(c == default))

            # points: all layers read the same table of all_columns.gpkg, each styled on its own column
            source = f'./all_columns.gpkg|layername={LAYER}'
            layer_id = f'{LAYER}_{c}_{uuid.uuid4().hex}'
            eq.SubElement(grp_points, 'layer-tree-layer', id=layer_id, name=f'{pre[c]} {c}', checked='Qt::Unchecked',
                          expanded='0', providerKey='ogr', source=source)
            ml = eq.SubElement(projectlayers, 'maplayer', type='vector', geometry='Point')
            eq.SubElement(ml, 'id').text = layer_id
            eq.SubElement(ml, 'datasource').text = source
            eq.SubElement(ml, 'layername').text = f'{pre[c]} {c} points'
            eq.SubElement(ml, 'provider', encoding='UTF-8').text = 'ogr'
            eq.SubElement(ml, 'srs').append(eq._crs_element(crs))
            eq.SubElement(ml, 'layerGeometryType').text = '0'
            eq.add_graduated_point_renderer(ml, c, vmin, vmax, colors_rgb)
    eq.add_basemap(tree_root, projectlayers)
    qgs = eq.write_project(root, gis_dir / f'{campaign}_radiometrics.qgs')
    n = sum(len(c) for c in groups.values())
    print(f'  {n} GeoPackages and {n} GeoTIFFs -> {gis_dir.relative_to(PROJECT_ROOT)}')
    print(f'  QGIS project: {qgs.relative_to(PROJECT_ROOT)}')


# ---------------------------------------------------------------------------
# README of the campaign
# ---------------------------------------------------------------------------

def write_readme(df: pd.DataFrame, groups: dict, out_dir: Path, campaign: str) -> None:
    """radiometrics/README.md: folders, the processing chain, and what every column of this delivery is."""
    real = resolve(df)
    L = [f'# Specialist radiometric data: {campaign}', '',
         f'Everything here comes from `data/reference/<area>/{DAT_NAME}` (+ `{DDF_NAME}`) and the specialist\'s delivery readme. '
         'It shows, step by step, what the specialist did to the radiometric data, to compare with our processing (M3). '
         'Regenerate it with:', '', '```powershell',
         f'python src/reference_specialist/specialist_maps/plot_specialist_radiometrics.py {campaign}', '```', '',
         '## What is in this folder', '',
         '| Folder | Content |', '|---|---|',
         '| `maps_points/` | one map per column, every sample drawn as a point, + `README.md` |',
         '| `maps_filled/` | the same maps interpolated to a 60 m grid (values between lines are interpolated, not measured) |',
         '| `profiles/<date>/flight_<N>/` | `line_<L>.png`: all processing stages of one line; `overlay_production.png` / `overlay_tie.png`: all lines of the flight on top of each other |',
         '| `impact/` | what despiking and levelling change: difference maps and a table |',
         '| `gis/` | QGIS project, `all_columns.gpkg`, `per_column/` (one GeoPackage per column) and `filled/` (one GeoTIFF per column) |', '',
         'All maps and the QGIS styles use the project colour scale: blue (low), green, yellow, orange, red, magenta (high). '
         'The QGIS project opens with the final potassium (filled) ticked; the base map needs internet.', '',
         '## How the data were processed (from the specialist readme)', '',
         '- Detector: 4.3 litre CsI crystal (Medusa). Small volume, so few counts; this is compensated by using the whole '
         'spectrum (**Full Spectral Analysis, FSA**) instead of three windows.',
         '- FSA first energy-calibrates ("stabilises") every spectrum and then deconvolves it into the concentrations of '
         'K, U and Th with a model of the system response (Monte Carlo). Height dependence, radon removal and the '
         'correction to standard temperature and pressure are part of this step.',
         '- Only the radar altimeter, pressure and temperature were smoothed before FSA, so noise of the environment data '
         'does not pass into the concentrations.',
         '- Spikes are removed with a short adaptive non-linear filter (`*_corr_clean`), then the data are tie-line levelled '
         '(`*_level`) and micro-levelled (`*_final`).',
         '- NASVD (Noise Adjusted Singular Value Decomposition) spectra smoothing was applied for comparison only; those '
         'results are not used in the processing.', '',
         '**Chain per element:** `raw` (window counts, cps) -> `corr` (concentration) -> `corr_clean` (despiked) -> '
         '`level` (tie-line levelled) -> `final` (micro-levelled). K is `Pot_*` (% K), U is `Ura_*` (equivalent ppm U, eU), '
         'Th is `Tho_*` (equivalent ppm Th, eTh).', '']
    if CAMPAIGN_NOTES.get(campaign):
        L += ['## Notes for this campaign', ''] + [f'- {n}' for n in CAMPAIGN_NOTES[campaign]] + ['']
    L += ['## Columns of the delivery', '']
    for g, cols in groups.items():
        L += [f'### {GROUP_TITLE[g]}', '', '| column | unit | what it is |', '|---|---|---|']
        L += [f'| `{c}` | {unit_of(c.lower())} | {describe(campaign, c)} |' for c in cols]
        L += ['']
    L += ['### Identification and position', '', '| column | what it is |', '|---|---|']
    L += [f'| `{real[k]}` | {IDENTIFICATION[k]} |' for k in IDENTIFICATION if k in real]
    L += ['', 'The profiles use the fiducial order of each line and the distance computed from East/North.', '']
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / 'README.md').write_text('\n'.join(L), encoding='utf-8')


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def process_campaign(campaign: str, maps_only: bool = False) -> None:
    cfg = pm.CAMPAIGNS[campaign]
    out_dir = RUNS_ROOT / campaign / 'reference_specialist' / 'radiometrics'
    print(f'\n=== {campaign}: radiometrics ===', flush=True)
    ref = REF_ROOT / cfg['ref_dir']
    df = pm.normalise_ids(pm.read_dat(ref / DAT_NAME, ref / DDF_NAME))
    print(f'  {len(df):,} rows, {len(df.columns)} columns', flush=True)
    groups = groups_present(df)
    write_readme(df, groups, out_dir, campaign)
    save_maps(df, groups, out_dir / 'maps_points', campaign, filled=False)
    save_maps(df, groups, out_dir / 'maps_filled', campaign, filled=True)
    if maps_only:
        return
    save_profiles(df, out_dir / 'profiles', campaign)
    save_impact(df, groups, out_dir / 'impact', campaign)
    save_gis(df, groups, out_dir / 'gis', campaign, cfg['crs'])
    print(f'\nOutput folder: {out_dir}', flush=True)


def main() -> None:
    args = sys.argv[1:]
    maps_only = '--maps-only' in args
    wanted = [a for a in args if a != '--maps-only'] or list(pm.CAMPAIGNS)
    for campaign in wanted:
        if campaign not in pm.CAMPAIGNS:
            raise SystemExit(f'Unknown campaign {campaign!r}; choose from {list(pm.CAMPAIGNS)}')
        process_campaign(campaign, maps_only)


if __name__ == '__main__':
    main()
