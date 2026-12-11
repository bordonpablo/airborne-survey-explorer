"""
Module 2: Raw signal inspection (before any correction).

Generates a 5-panel PNG per survey line, x-axis = cumulative distance along the line (m):
    Panel 1: Total field: Mag1 / Mag1C and Mag2 / Mag2C (raw vs compensated)
    Panel 2: Gradient: MagL / MagLC (raw vs compensated)
    Panel 3: 4th difference as recorded: Mag1D / Mag2D (noise of each sensor)
    Panel 4: Aircraft attitude: Roll, Pitch (left axis) and Yaw (right axis)
    Panel 5: Altimetry: Ralt (radar), Lalt (laser, if valid), nominal drape altitude

Also generates one summary PNG per flight (Panel 1 thumbnails for every line).

Column reference
----------------
Mag1, Mag2   : raw total-field readings from the two scalar magnetometers (nT)
Mag1C, Mag2C : compensated field, aircraft interference removed by the onboard
               FOM/compensation system during flight (nT)
MagL         : raw gradient between the two wingtip sensors (nT/m): (Mag1 − Mag2) / 10.56
               exactly (checked on two flights); 10.56 m = distance between the sensors
MagLC        : compensated gradient (nT/m)
Mag1D, Mag2D : 4th difference of Mag1 / Mag2 as recorded by the system (noise of
               each sensor); plotted as recorded, not recomputed
Ralt         : radar altimeter: height above ground, in FEET in the raw data
               (converted to m with RALT_TO_M for plotting)
Lalt         : laser altimeter: height above ground (m), if fitted

Note: there is no pre-averaged magnetometer output from the aircraft.
The sensor average (step 6) is computed during M2 processing.

Usage
-----
    # All selected lines (reads line_selection.csv)
    python -m src.m02_magnetics.inspect_raw

    # One specific day
    python -m src.m02_magnetics.inspect_raw 22.04.2022

    # One specific flight
    python -m src.m02_magnetics.inspect_raw 22.04.2022 00447

    # One specific line
    python -m src.m02_magnetics.inspect_raw 22.04.2022 00447 1001

    # Only the campaign-wide maps and GeoPackage (no per-line PNGs)
    python -m src.m02_magnetics.inspect_raw maps
"""

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import geopandas as gpd
from shapely.geometry import Point
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.utils.colormaps import SURVEY_CMAP
from src.utils.grid_fill import fill_lonlat
from src.m00_preparation import export_qgis as eq
from src.m00_preparation.read_survey_nav import read_survey_thresholds, RALT_TO_M


def load_config() -> dict:
    """config/project.yaml, or the file named in the PROJECT_CONFIG environment variable (e.g. config/project_mandalgobi.yaml)."""
    with open(PROJECT_ROOT / os.environ.get('PROJECT_CONFIG', 'config/project.yaml'), encoding='utf-8') as f:
        return yaml.safe_load(f)


def _cumulative_distance_m(df: pd.DataFrame) -> np.ndarray:
    """Distancia haversine acumulada a lo largo de la línea (metros)."""
    lon = np.radians(df['Xgps'].values)
    lat = np.radians(df['Ygps'].values)
    dlat = np.diff(lat)
    dlon = np.diff(lon)
    lat_mid = (lat[:-1] + lat[1:]) / 2
    d = 6_371_000.0 * np.sqrt(dlat**2 + (np.cos(lat_mid) * dlon)**2)
    return np.concatenate([[0.0], np.cumsum(d)])


def _has_data(seg: pd.DataFrame, col: str) -> bool:
    return col in seg.columns and seg[col].notna().any()


def plot_line(seg: pd.DataFrame, survey_thresholds: dict, out_path: Path) -> None:
    """
    PNG de 5 paneles para una línea de vuelo: campo total, gradiente, 4ª diferencia,
    actitud, altimetría.

    El geofísico usa esta figura para evaluar la calidad de la compensación en tiempo
    real antes de aplicar correcciones adicionales.
    """
    seg = seg.sort_values('M3clk').dropna(subset=['Xgps', 'Ygps'])
    dist = _cumulative_distance_m(seg)
    flight_id = seg['flight_id'].iloc[0]
    line_id = int(seg['line_id'].iloc[0])

    fig, axes = plt.subplots(5, 1, figsize=(16, 15), sharex=True)
    fig.suptitle(
        f"Flight {flight_id}  |  Line {line_id}  |  Raw vs Compensated",
        fontsize=13,
    )

    # --- Panel 1: Total field ---
    ax = axes[0]
    if _has_data(seg, 'Mag1'):
        ax.plot(dist, seg['Mag1'].values, color='#c0c0c0', linewidth=0.7, label='Mag1 raw')
    if _has_data(seg, 'Mag1C'):
        ax.plot(dist, seg['Mag1C'].values, color='steelblue', linewidth=0.9, label='Mag1C compensated')
    if _has_data(seg, 'Mag2'):
        ax.plot(dist, seg['Mag2'].values, color='#d8d8d8', linewidth=0.7, label='Mag2 raw')
    if _has_data(seg, 'Mag2C'):
        ax.plot(dist, seg['Mag2C'].values, color='darkorange', linewidth=0.9, label='Mag2C compensated')

    notes = []
    if _has_data(seg, 'Mag1') and _has_data(seg, 'Mag1C'):
        d1 = seg['Mag1C'].mean() - seg['Mag1'].mean()
        notes.append(f'ΔMag1C−Mag1 = {d1:+.1f} nT')
    if _has_data(seg, 'Mag2') and _has_data(seg, 'Mag2C'):
        d2 = seg['Mag2C'].mean() - seg['Mag2'].mean()
        notes.append(f'ΔMag2C−Mag2 = {d2:+.1f} nT')
    if notes:
        ax.annotate('   '.join(notes), xy=(0.02, 0.97), xycoords='axes fraction',
                    va='top', fontsize=8)

    ax.set_ylabel('Total field (nT)')
    ax.legend(fontsize=8, loc='upper right', ncol=2)
    ax.grid(True, alpha=0.3)

    # --- Panel 2: Vertical gradient ---
    ax = axes[1]
    if _has_data(seg, 'MagL'):
        ax.plot(dist, seg['MagL'].values, color='#bbbbbb', linewidth=0.7, label='MagL raw')
    if _has_data(seg, 'MagLC'):
        ax.plot(dist, seg['MagLC'].values, color='seagreen', linewidth=0.9, label='MagLC compensated')
    ax.axhline(0, color='gray', linewidth=0.5, linestyle='--')

    if _has_data(seg, 'MagLC'):
        std_lc = seg['MagLC'].std()
        ax.annotate(f'std(MagLC) = {std_lc:.2f} nT', xy=(0.02, 0.97),
                    xycoords='axes fraction', va='top', fontsize=8, color='seagreen')

    ax.set_ylabel('Gradient (nT/m)')
    ax.legend(fontsize=8, loc='upper right')
    ax.grid(True, alpha=0.3)

    # --- Panel 3: 4th difference as recorded (noise of each sensor) ---
    ax = axes[2]
    if _has_data(seg, 'Mag1D'):
        ax.plot(dist, seg['Mag1D'].values, color='steelblue', linewidth=0.7, label='Mag1D')
    if _has_data(seg, 'Mag2D'):
        ax.plot(dist, seg['Mag2D'].values, color='darkorange', linewidth=0.7, label='Mag2D')
    ax.axhline(0, color='gray', linewidth=0.5, linestyle='--')

    notes = [f'{col}  rms={np.sqrt(np.nanmean(seg[col].values ** 2)):.3f}'
             f'  max|.|={np.nanmax(np.abs(seg[col].values)):.2f}'
             for col in ('Mag1D', 'Mag2D') if _has_data(seg, col)]
    if notes:
        ax.annotate('   '.join(notes), xy=(0.02, 0.97), xycoords='axes fraction',
                    va='top', fontsize=8)

    ax.set_ylabel('4th difference (as recorded)')
    ax.legend(fontsize=8, loc='upper right')
    ax.grid(True, alpha=0.3)

    # --- Panel 4: Aircraft attitude ---
    ax = axes[3]
    ax_yaw = ax.twinx()

    if _has_data(seg, 'Roll'):
        ax.plot(dist, seg['Roll'].values, color='steelblue', linewidth=0.8, label='Roll')
    if _has_data(seg, 'Pitch'):
        ax.plot(dist, seg['Pitch'].values, color='darkorange', linewidth=0.8, label='Pitch')
    ax.axhline(0, color='gray', linewidth=0.5, linestyle='--')
    ax.set_ylabel('Roll / Pitch (°)')

    if _has_data(seg, 'Yaw'):
        ax_yaw.plot(dist, seg['Yaw'].values, color='seagreen', linewidth=0.8,
                    label='Yaw', alpha=0.7)
    ax_yaw.set_ylabel('Yaw (°)', color='seagreen')
    ax_yaw.tick_params(axis='y', labelcolor='seagreen')

    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax_yaw.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, fontsize=8, loc='upper right')
    ax.grid(True, alpha=0.3)

    # --- Panel 5: Altimetry ---
    ax = axes[4]
    if _has_data(seg, 'Ralt'):
        ax.plot(dist, seg['Ralt'].values * RALT_TO_M, color='steelblue', linewidth=0.8, label='Ralt (radar)')

    if 'Lalt' in seg.columns:
        lalt_valid = seg['Lalt'].dropna()
        if len(lalt_valid) > 10 and lalt_valid.std() > 0.1:
            ax.plot(dist, seg['Lalt'].values, color='darkorange', linewidth=0.8,
                    label='Lalt (laser)', alpha=0.9)

    r_height = survey_thresholds.get('radar_height_m')
    r_min    = survey_thresholds.get('radar_min_m')
    r_max    = survey_thresholds.get('radar_max_m')
    if r_height is not None:
        ax.axhline(r_height, color='green', linewidth=0.9, linestyle='-',
                   label=f'RadarHeight {r_height:.0f} m')
    if r_min is not None:
        ax.axhline(r_min, color='darkorange', linewidth=0.8, linestyle='--',
                   label=f'RadarMin {r_min:.0f} m')
    if r_max is not None:
        ax.axhline(r_max, color='red', linewidth=0.8, linestyle='--',
                   label=f'RadarMax {r_max:.0f} m')
    ax.set_ylabel('Altitude (m)')
    ax.set_xlabel('Cumulative distance (m)')
    ax.legend(fontsize=8, loc='upper right')
    ax.grid(True, alpha=0.3)

    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f"  [M2] Saved: {out_path}")


def plot_summary(on_line: pd.DataFrame, flight_id: str, out_path: Path) -> None:
    """
    PNG resumen por vuelo: Panel 1 (campo total) en miniatura para cada línea.

    Permite ver de un vistazo si la compensación es consistente entre líneas
    y detectar líneas problemáticas antes de inspeccionar en detalle.
    """
    line_ids = sorted(on_line['line_id'].unique())
    n = len(line_ids)
    if n == 0:
        return

    ncols = min(3, n)
    nrows = (n + ncols - 1) // ncols

    fig, axes = plt.subplots(nrows, ncols, figsize=(6 * ncols, 3 * nrows), squeeze=False)
    fig.suptitle(f"Flight {flight_id}: Total field summary (all lines)", fontsize=12, y=0.995)

    for idx, lid in enumerate(line_ids):
        r, c = divmod(idx, ncols)
        ax = axes[r][c]
        seg = on_line[on_line['line_id'] == lid].sort_values('M3clk').dropna(
            subset=['Xgps', 'Ygps']
        )
        dist = _cumulative_distance_m(seg)

        for col, color, lw, label in (
            ('Mag1',  '#9ecae1',   0.7, 'Mag1 (raw)'),
            ('Mag1C', 'steelblue',  0.8, 'Mag1C (compensated)'),
            ('Mag2',  '#fdae6b',    0.7, 'Mag2 (raw)'),
            ('Mag2C', 'darkorange',     0.8, 'Mag2C (compensated)'),
        ):
            if _has_data(seg, col):
                ax.plot(dist, seg[col].values, color=color, linewidth=lw, label=label)

        ax.set_title(f"Line {int(lid)}", fontsize=8)
        ax.grid(True, alpha=0.3)
        ax.tick_params(labelsize=7)

    # Ocultar subplots vacíos
    for idx in range(n, nrows * ncols):
        r, c = divmod(idx, ncols)
        axes[r][c].set_visible(False)

    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper center', ncol=4, fontsize=9,
               bbox_to_anchor=(0.5, 0.965))
    fig.supxlabel('Distance along the line (m)')
    fig.supylabel('Total field (nT)')
    plt.tight_layout(rect=[0.02, 0.02, 1, 0.93])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=120, bbox_inches='tight')
    plt.close(fig)
    print(f"  [M2] Summary saved: {out_path}")


def print_summary(on_line: pd.DataFrame, flight_id: str, date: str) -> None:
    rows = []
    for lid, seg in on_line.groupby('line_id'):
        row = {'line_id': int(lid), 'n_points': len(seg)}
        if _has_data(seg, 'Mag1'):
            row['mag1_range_nT'] = round(seg['Mag1'].max() - seg['Mag1'].min(), 1)
        if _has_data(seg, 'Mag1C'):
            row['mag1c_std_nT'] = round(seg['Mag1C'].std(), 2)
        if _has_data(seg, 'MagLC'):
            row['maglc_std_nT'] = round(seg['MagLC'].std(), 2)
        rows.append(row)
    print(f"\n[M2] Flight {flight_id}: {date}  ({on_line['line_id'].nunique()} lines)\n")
    print(pd.DataFrame(rows).to_string(index=False))
    print()


# Columns to map spatially. (sym=True → limits symmetric around 0; False → percentile limits)
_MAP_COLS = [
    ('Mag1',  'Mag1: Raw total field (nT)',                False),
    ('Mag1C', 'Mag1C: Compensated total field (nT)',       False),
    ('Mag2',  'Mag2: Raw total field (nT)',                False),
    ('Mag2C', 'Mag2C: Compensated total field (nT)',       False),
    ('MagL',  'MagL: Raw gradient (nT/m)',          True),
    ('MagLC', 'MagLC: Compensated gradient (nT/m)', True),
    ('Mag1D', 'Mag1D: 4th difference of Mag1 (as recorded)', True),
    ('Mag2D', 'Mag2D: 4th difference of Mag2 (as recorded)', True),
]


# Columns whose maps share one colour scale, one group per row, so the maps of a row
# can be compared directly.
_SCALE_GROUPS = [
    ['Mag1', 'Mag2', 'Mag1C', 'Mag2C'],   # total field
    ['MagL', 'MagLC'],                     # gradients
    ['Mag1D', 'Mag2D'],                    # 4th differences
]


def _available_groups(on_line: pd.DataFrame) -> list[list[str]]:
    """The groups of _SCALE_GROUPS restricted to the columns that have data."""
    groups = []
    for group in _SCALE_GROUPS:
        cols = [c for c in group if c in on_line.columns and on_line[c].notna().any()]
        if cols:
            groups.append(cols)
    return groups


def _group_scale(on_line: pd.DataFrame, cols: list[str]) -> tuple[float, float, object]:
    """Colour limits and colormap shared by the columns of one group."""
    symmetric = {col: sym for col, _, sym in _MAP_COLS}
    pooled  = np.concatenate([on_line[c].dropna().values for c in cols])
    p2, p98 = np.nanpercentile(pooled, [2, 98])
    if symmetric[cols[0]]:
        vabs = max(abs(p2), abs(p98))
        return -vabs, vabs, SURVEY_CMAP
    return p2, p98, SURVEY_CMAP


def _draw_map(ax, on_line: pd.DataFrame, col: str, group: list[str],
              aspect: float, fs: int = 7) -> None:
    """Scatter map of one column, coloured with the scale shared by its group."""
    titles = {c: t for c, t, _ in _MAP_COLS}
    vmin, vmax, cmap = _group_scale(on_line, group)
    valid = on_line[['Xgps', 'Ygps', col]].dropna()
    sc = ax.scatter(valid['Xgps'], valid['Ygps'], c=valid[col],
                    s=0.5, cmap=cmap, vmin=vmin, vmax=vmax, rasterized=True)
    cb = plt.colorbar(sc, ax=ax, shrink=0.8)
    cb.set_label({'Mag1': 'nT', 'MagL': 'nT/m'}.get(group[0], 'as recorded'), fontsize=fs)
    cb.ax.tick_params(labelsize=fs - 1)
    ax.set_aspect(aspect)
    ax.set_title(titles[col], fontsize=fs + 1, pad=4)
    ax.set_xlabel('Longitude (°)', fontsize=fs)
    ax.set_ylabel('Latitude (°)', fontsize=fs)
    ax.tick_params(labelsize=fs - 1)
    ax.grid(alpha=0.3)


def graficar_mapas_campo(on_line: pd.DataFrame, flight_id: str, out_path: Path) -> None:
    """
    Scatter maps of the magnetic columns in geographic coordinates (lon/lat).

    One row per group in _SCALE_GROUPS (total field / gradients / 4th differences),
    one subplot per column; x = longitude, y = latitude. The columns of a row share
    one colour scale (pooled 2nd–98th percentile, so outliers do not wash it out):
    blue = low, red = high. Gradients and 4th differences are centred on 0.
    """
    rows = _available_groups(on_line)
    if not rows:
        return

    ncols  = max(len(r) for r in rows)
    aspect = 1.0 / np.cos(np.radians(on_line['Ygps'].mean()))   # correct for lat compression

    fig, axes = plt.subplots(len(rows), ncols, figsize=(7 * ncols, 6 * len(rows)),
                             squeeze=False)

    for r, cols in enumerate(rows):
        for i, col in enumerate(cols):
            _draw_map(axes[r, i], on_line, col, cols, aspect)
        for j in range(len(cols), ncols):
            axes[r, j].set_visible(False)

    fig.suptitle(f'{flight_id}: magnetic columns from the aircraft '
                 f'(one colour scale per row)', fontsize=11)
    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'  [M2] Field maps: {out_path}')


def graficar_mapas_individuales(on_line: pd.DataFrame, out_dir: Path) -> None:
    """
    One PNG per magnetic column (campaign_map_<column>.png): the same maps as the
    mosaic, each in its own image. Maps of the same group keep the same colour scale.
    """
    groups = _available_groups(on_line)
    if not groups:
        return

    aspect = 1.0 / np.cos(np.radians(on_line['Ygps'].mean()))
    out_dir.mkdir(parents=True, exist_ok=True)
    for cols in groups:
        for col in cols:
            fig, ax = plt.subplots(figsize=(11, 7))
            _draw_map(ax, on_line, col, cols, aspect, fs=10)
            plt.tight_layout()
            out_path = out_dir / f'campaign_map_{col}.png'
            fig.savefig(out_path, dpi=150, bbox_inches='tight')
            plt.close(fig)
            print(f'  [M2] Map: {out_path}')


def exportar_geopackage(on_line: pd.DataFrame, flight_id: str, out_path: Path) -> None:
    """
    GeoPackage with one layer per magnetic column (WGS84 / EPSG:4326).
    Each layer contains all on-line points for the flight with that column's values.
    Open in QGIS to toggle layers and adjust colour scales independently.
    """
    base = on_line[['Xgps', 'Ygps', 'line_id', 'flight_id']].dropna(subset=['Xgps', 'Ygps']).copy()
    geometry = [Point(lon, lat) for lon, lat in zip(base['Xgps'], base['Ygps'])]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    first = True
    for col, _, _ in _MAP_COLS:
        if col not in on_line.columns:
            continue
        sub = base.copy()
        sub[col] = on_line.loc[base.index, col].values
        gdf  = gpd.GeoDataFrame(sub, geometry=geometry, crs='EPSG:4326')
        mode = 'w' if first else 'a'
        gdf.to_file(out_path, driver='GPKG', layer=col, mode=mode)
        first = False

    print(f'  [M2] GeoPackage:  {out_path}')


def _fill_columns(on_line: pd.DataFrame) -> dict:
    """
    Interpolate every mapped column onto a regular lon/lat grid (60 m cells, see src/utils/grid_fill.py).
    Returns {column: (lon_centres, lat_centres, grid, cell_lon_deg, cell_lat_deg)}.
    """
    grids = {}
    for col, _, _ in _MAP_COLS:
        if col not in on_line.columns:
            continue
        valid = on_line[['Xgps', 'Ygps', col]].dropna()
        if valid.empty:
            continue
        print(f'  [M2] Filling {col} ...')
        grids[col] = fill_lonlat(valid['Xgps'], valid['Ygps'], valid[col])
    return grids


def graficar_mapas_rellenos(on_line: pd.DataFrame, grids: dict, out_dir: Path) -> None:
    """
    One PNG per column like the point maps, but interpolated between the flight lines.
    Same colour scale and limits as the point maps; values between lines are interpolated, not measured.
    """
    aspect = 1.0 / np.cos(np.radians(on_line['Ygps'].mean()))
    titles = {c: t for c, t, _ in _MAP_COLS}
    out_dir.mkdir(parents=True, exist_ok=True)
    for group in _available_groups(on_line):
        vmin, vmax, cmap = _group_scale(on_line, group)
        for col in group:
            if col not in grids:
                continue
            lon, lat, grid, _, _ = grids[col]
            fig, ax = plt.subplots(figsize=(11, 7))
            sc = ax.pcolormesh(lon, lat, grid, cmap=cmap, vmin=vmin, vmax=vmax, shading='nearest',
                               rasterized=True)
            cb = plt.colorbar(sc, ax=ax, shrink=0.8)
            cb.set_label({'Mag1': 'nT', 'MagL': 'nT/m'}.get(group[0], 'as recorded'), fontsize=10)
            ax.set_aspect(aspect)
            ax.set_title(f'{titles[col]}  (filled)', fontsize=11, pad=4)
            ax.set_xlabel('Longitude (°)', fontsize=10)
            ax.set_ylabel('Latitude (°)', fontsize=10)
            ax.grid(alpha=0.3)
            out_path = out_dir / f'campaign_map_{col}_filled.png'
            fig.savefig(out_path, dpi=150, bbox_inches='tight')
            plt.close(fig)
            print(f'  [M2] Filled map: {out_path}')


def exportar_gis(on_line: pd.DataFrame, grids: dict, gis_dir: Path, cfg: dict) -> None:
    """
    Everything for QGIS in gis_dir, one file per column so the layers can be switched on and off
    and compared with other layers:
        per_column/<col>.gpkg   points (WGS84), attributes line_id, flight_id and the column
        filled/<col>.tif        the interpolated grid (GeoTIFF, WGS84, empty cells = nodata)
        raw_magnetics.qgs       project with both kinds of layers, coloured with the project scale
    The colour limits of each layer are the same as in the PNG maps.
    """
    import rasterio
    from rasterio.transform import from_origin

    pts_dir, ras_dir = gis_dir / 'per_column', gis_dir / 'filled'
    for d in (pts_dir, ras_dir):
        d.mkdir(parents=True, exist_ok=True)
    base = on_line[['Xgps', 'Ygps', 'line_id', 'flight_id']].dropna(subset=['Xgps', 'Ygps'])
    geometry = [Point(lon, lat) for lon, lat in zip(base['Xgps'], base['Ygps'])]

    n_colors = 12
    rgb = [SURVEY_CMAP(i / (n_colors - 1))[:3] for i in range(n_colors)]
    colors_rgb = [','.join(str(int(round(255 * v))) for v in c) for c in rgb]
    colors_hex = ['#' + ''.join(f'{int(round(255 * v)):02x}' for v in c) for c in rgb]

    crs = paths.projection(cfg)
    root = eq.new_project_root(crs, (base['Xgps'].min(), base['Ygps'].min(), base['Xgps'].max(), base['Ygps'].max()))
    tree_root = eq.SubElement(root, 'layer-tree-group')
    eq.SubElement(tree_root, 'custom-order', enabled='0')
    projectlayers = eq.SubElement(root, 'projectlayers')
    grp_filled = eq.SubElement(tree_root, 'layer-tree-group', name='filled (interpolated between lines)',
                               checked='Qt::Checked', expanded='1')
    grp_points = eq.SubElement(tree_root, 'layer-tree-group', name='points (measured)',
                               checked='Qt::Checked', expanded='1')
    for g in (grp_filled, grp_points):
        eq.SubElement(g, 'custom-order', enabled='0')

    for group in _available_groups(on_line):
        vmin, vmax, _ = _group_scale(on_line, group)
        for col in group:
            # points
            gdf = gpd.GeoDataFrame(base.copy(), geometry=geometry, crs='EPSG:4326')
            gdf[col] = on_line.loc[base.index, col].values
            gdf = gdf[gdf[col].notna()]
            gpkg = pts_dir / f'{col}.gpkg'
            if gpkg.exists():
                gpkg.unlink()
            gdf.to_file(gpkg, driver='GPKG', layer=col)
            source = f'./per_column/{col}.gpkg|layername={col}'
            layer_id = f'raw_points_{col}_{eq.uuid.uuid4().hex}'
            eq.SubElement(grp_points, 'layer-tree-layer', id=layer_id, name=col, checked='Qt::Unchecked',
                          expanded='0', providerKey='ogr', source=source)
            ml = eq.SubElement(projectlayers, 'maplayer', type='vector', geometry='Point')
            eq.SubElement(ml, 'id').text = layer_id
            eq.SubElement(ml, 'datasource').text = source
            eq.SubElement(ml, 'layername').text = f'{col} points'
            eq.SubElement(ml, 'provider', encoding='UTF-8').text = 'ogr'
            eq.SubElement(ml, 'srs').append(eq._crs_element('EPSG:4326'))
            eq.SubElement(ml, 'layerGeometryType').text = '0'
            eq.add_graduated_point_renderer(ml, col, vmin, vmax, colors_rgb)

            # filled raster
            if col in grids:
                lon, lat, grid, dlon, dlat = grids[col]
                tif = ras_dir / f'{col}.tif'
                data = np.flipud(np.where(np.isnan(grid), -9999.0, grid)).astype('float32')   # row 0 = north
                with rasterio.open(tif, 'w', driver='GTiff', height=data.shape[0], width=data.shape[1], count=1,
                                   dtype='float32', crs='EPSG:4326', nodata=-9999.0,
                                   transform=from_origin(lon[0] - dlon / 2, lat[-1] + dlat / 2, dlon, dlat)) as dst:
                    dst.write(data, 1)
                eq.add_raster_layer(grp_filled, projectlayers, f'{col} filled', f'./filled/{col}.tif', 'EPSG:4326',
                                    vmin, vmax, colors_hex, checked=(col == 'Mag1C'))
    eq.add_basemap(tree_root, projectlayers)
    qgs = eq.write_project(root, gis_dir / 'raw_magnetics.qgs')
    print(f'  [M2] QGIS project: {qgs}')


def inspect(date: str, flight_id: str, line_id: int | None = None) -> None:
    cfg      = load_config()
    campaign = cfg['campaign']['name']
    run_name = cfg['campaign']['run_name']
    nav_path = paths.survey_nav_path(cfg)

    survey_thresholds = read_survey_thresholds(nav_path)

    parquet_path = paths.prepared_parquet(cfg, date, flight_id)
    if not parquet_path.exists():
        raise FileNotFoundError(
            f"Parquet not found: {parquet_path}\n"
            "Run prepare.py first."
        )

    df      = pd.read_parquet(parquet_path)
    on_line = df[df['line_id'].notna() & df['line_valid']].copy()

    if line_id is not None:
        on_line = on_line[on_line['line_id'] == line_id]
        if on_line.empty:
            raise ValueError(f"No valid data for line {line_id} in flight {flight_id}.")

    out_base = paths.module_dir(cfg, 'm02') / 'step_00_inspection' / date

    print_summary(on_line, flight_id, date)

    for lid, seg in on_line.groupby('line_id'):
        out_path = out_base / f"flight_{flight_id}_line_{int(lid)}.png"
        plot_line(seg, survey_thresholds, out_path)

    if line_id is None:
        out_resumen = out_base / f"flight_{flight_id}_summary.png"
        plot_summary(on_line, flight_id, out_resumen)


def inspect_all(per_line: bool = True) -> None:
    """
    Load all selected lines from line_selection.csv, generate per-line profile
    PNGs (skipped when per_line=False), and produce ONE consolidated field-map
    PNG and GeoPackage for the entire campaign.

    The consolidated outputs are what matters at M2 stage, line selection was
    already decided in M0/M1.
    """
    cfg          = load_config()
    campaign     = cfg['campaign']['name']
    run_name     = cfg['campaign']['run_name']
    run_root = paths.run_dir(cfg)
    out_base     = paths.module_dir(cfg, 'm02') / 'step_00_inspection'
    sel_path     = paths.line_selection_path(cfg)

    if not sel_path.exists():
        print(f"line_selection.csv not found: {sel_path}")
        sys.exit(1)

    sel     = pd.read_csv(sel_path, dtype={'flight_id': str})
    sel     = sel[sel['selected'] == True]
    flights = sel[['date', 'flight_id']].drop_duplicates()
    print(f"Selected: {len(sel)} lines across {len(flights)} flights.")

    # ── Per-line profile PNGs ─────────────────────────────────────────────────
    print("\n── Per-line profile plots ──────────────────────────────────────────")
    all_segments = []
    for _, row in flights.iterrows():
        if per_line:
            inspect(row['date'], row['flight_id'])

        # Collect selected segments for consolidated outputs
        pq = paths.m00_parquets(run_root) / row['date'] / f"flight_{row['flight_id']}_prepared.parquet"
        if not pq.exists():
            continue
        df       = pd.read_parquet(pq)
        line_ids = sel[sel['flight_id'] == row['flight_id']]['line_id'].tolist()
        seg      = df[df['line_id'].isin(line_ids) & df['line_valid']].copy()
        if not seg.empty:
            all_segments.append(seg)

    if not all_segments:
        print("No segments loaded: nothing to consolidate.")
        return

    df_all = pd.concat(all_segments, ignore_index=True)
    n_lines = df_all['line_id'].nunique()
    print(f"\n── Consolidated outputs ({len(df_all):,} points, {n_lines} lines) ──────")

    # ── Consolidated field maps ───────────────────────────────────────────────
    out_maps = out_base / 'campaign_field_maps.png'
    graficar_mapas_campo(df_all, 'campaign', out_maps)
    graficar_mapas_individuales(df_all, out_base / 'maps')

    # ── Filled maps (interpolated between lines) ──────────────────────────────
    grids = _fill_columns(df_all)
    graficar_mapas_rellenos(df_all, grids, out_base / 'maps_filled')

    # ── GIS: one GeoPackage and one GeoTIFF per column, QGIS project, all-columns GeoPackage ──
    gis_dir = out_base / 'gis'
    exportar_geopackage(df_all, 'campaign', gis_dir / 'all_columns.gpkg')
    exportar_gis(df_all, grids, gis_dir, cfg)


if __name__ == '__main__':
    if len(sys.argv) == 1:
        inspect_all()
    elif sys.argv[1] == 'maps':
        inspect_all(per_line=False)
    elif len(sys.argv) == 2:
        inspect(sys.argv[1], None)
    else:
        date_arg   = sys.argv[1]
        flight_arg = sys.argv[2].zfill(5)
        line_arg   = int(sys.argv[3]) if len(sys.argv) > 3 else None
        inspect(date_arg, flight_arg, line_arg)
