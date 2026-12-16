"""
Module 4: Gridding and derived magnetic products.

Reads Mag_Final from all selected m02 parquets, reprojects to UTM,
interpolates to a regular grid, exports GeoTIFFs, and computes
standard magnetic derivative products.

Input:
    runs/<campaign>/<run_name>/m00_preparation/step_4_line_selection/line_selection.csv
    runs/<campaign>/<run_name>/m02_magnetics/data/<date>/flight_XXXXX_m02.parquet

Output (in runs/<campaign>/<run_name>/m04_gridding/):
    step_1_grid/Mag_Final.tif            : Residual Magnetic Anomaly grid
    step_1_grid/grid_info.json           : parameters of the grid (cell, extent, field direction...)
    step_2_products/rtp.tif              : Reduction to Pole
    step_2_products/analytic_signal.tif  : Analytic signal amplitude
    step_2_products/horizontal_gradient.tif, vertical_derivative.tif, tilt_derivative.tif
    step_2_products/Mag_products_map.png : Quick-look map of all products

Parameters from project.yaml:
    campaign.projection        : fallback CRS (the zone is read from TestSurveyNav.csv)
    campaign.center_area, start_date : field direction (IGRF-13) for the RTP
    survey_design.line_spacing_m : how far from the data the grid is filled
    gridding.cell_size_m       : grid cell size in metres
    gridding.method            : 'minimum_curvature' (default), or 'cubic', 'linear', 'nearest'

Usage (from the project root; PROJECT_CONFIG picks another campaign):
    python -m src.m04_gridding.run
    $env:PROJECT_CONFIG = "config/project_nisleg.yaml"; python -m src.m04_gridding.run
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import rasterio
from rasterio.transform import from_bounds
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.utils.colormaps import SURVEY_CMAP
from src.m04_gridding.grid import (load_mag_final, reproject_to_utm, make_grid,
                                   production_hull, inside_hull, TIE_MARGIN_M)
from src.m04_gridding.derivatives import compute_derivatives, field_direction


def load_line_selection(cfg: dict) -> pd.DataFrame:
    path = paths.line_selection_path(cfg)
    if not path.exists():
        raise FileNotFoundError(f"line_selection.csv not found: {path}")
    return pd.read_csv(path, dtype={'flight_id': str, 'line_id': int})


def write_geotiff(
    grid_z: np.ndarray,
    extent: dict,
    out_path: Path,
    crs: str,
    nodata: float = -9999.0,
) -> None:
    """Write a 2D masked array to a single-band GeoTIFF (rows of grid_z go from south to north)."""
    data = np.where(np.ma.getmaskarray(grid_z), nodata, np.ma.getdata(grid_z))
    data = np.flipud(data)                      # a GeoTIFF has the north in its first row
    transform = from_bounds(
        extent['xmin'], extent['ymin'],
        extent['xmax'], extent['ymax'],
        data.shape[1], data.shape[0],
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        out_path, 'w',
        driver='GTiff',
        height=data.shape[0], width=data.shape[1],
        count=1, dtype='float32',
        crs=crs, transform=transform,
        nodata=nodata,
        compress='lzw',
    ) as dst:
        dst.write(data.astype('float32'), 1)
    print(f"  Saved: {out_path.relative_to(PROJECT_ROOT)}")


def plot_quicklook(
    grid_e: np.ndarray,
    grid_n: np.ndarray,
    grids: dict[str, np.ndarray],
    out_path: Path,
) -> None:
    """Six-panel quick-look map of all gridded products."""
    titles = {
        'Mag_Final':           'Residual Magnetic Anomaly (nT)',
        'rtp':                 'Reduction to Pole (nT)',
        'analytic_signal':     'Analytic Signal (nT/m)',
        'horizontal_gradient': 'Horizontal Gradient (nT/m)',
        'vertical_derivative': 'Vertical Derivative (nT/m)',
        'tilt_derivative':     'Tilt Derivative (°)',
    }
    # every product uses the project colour scale (src/utils/colormaps.py)

    available = {k: v for k, v in titles.items() if k in grids}
    n    = len(available)
    ncols = 3
    nrows = (n + ncols - 1) // ncols

    E, N = np.meshgrid(grid_e / 1000, grid_n / 1000)
    fig, axes = plt.subplots(nrows, ncols, figsize=(8 * ncols, 7 * nrows))
    axes_flat = np.array(axes).flatten()
    titles = available   # reuse variable

    for ax, (key, title) in zip(axes_flat, titles.items()):
        z = grids.get(key)
        if z is None:
            ax.set_visible(False)
            continue
        cmap = SURVEY_CMAP
        data = np.ma.filled(z, np.nan)
        p2, p98 = np.nanpercentile(data[~np.isnan(data)], [2, 98])
        sym_keys = {'Mag_Final', 'rtp', 'vertical_derivative', 'tilt_derivative'}
        if key in sym_keys:
            vabs = max(abs(p2), abs(p98))
            vmin, vmax = -vabs, vabs
        else:
            vmin, vmax = p2, p98

        im = ax.pcolormesh(E, N, data, cmap=cmap,
                           vmin=vmin, vmax=vmax, shading='auto', rasterized=True)
        plt.colorbar(im, ax=ax, shrink=0.8, label=title.split('(')[-1].rstrip(')'))
        ax.set_title(title, fontsize=10)
        ax.set_xlabel('Easting (km)', fontsize=8)
        ax.set_ylabel('Northing (km)', fontsize=8)
        ax.set_aspect('equal')
        ax.tick_params(labelsize=7)

    fig.suptitle('Module 4: Magnetic gridded products', fontsize=12)
    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f"  Quick-look: {out_path.relative_to(PROJECT_ROOT)}")


def main() -> None:
    cfg          = paths.load_config()
    campaign     = cfg['campaign']['name']
    run_name     = cfg['campaign']['run_name']
    projection   = paths.projection(cfg)
    cell_size_m  = cfg['gridding']['cell_size_m']
    method       = cfg['gridding'].get('method', 'minimum_curvature')
    spacing_m    = cfg['survey_design']['line_spacing_m']

    grid_dir     = paths.step_dir(cfg, 'm04', paths.M4_GRID)
    out_root     = paths.step_dir(cfg, 'm04', paths.M4_PRODUCTS)
    grid_dir.mkdir(parents=True, exist_ok=True)
    out_root.mkdir(parents=True, exist_ok=True)

    print(f"Campaign   : {campaign}")
    print(f"Run        : {run_name}")
    print(f"Projection : {projection}")
    print(f"Cell size  : {cell_size_m} m")
    print(f"Method     : {method}")

    # ── Load data ─────────────────────────────────────────────────────────────
    print("\n── Loading Mag_Final from the M2 parquets ──────────────────────────")
    line_sel = load_line_selection(cfg)
    selected = line_sel[line_sel['selected'] == True].copy()
    df       = load_mag_final(selected, paths.m02_parquets(paths.run_dir(cfg)), col='Mag_Final')

    # ── Reproject and grid ────────────────────────────────────────────────────
    print("\n── Reprojecting and gridding ────────────────────────────────────────")
    east, north, values = reproject_to_utm(df, projection, col='Mag_Final')
    # tie-line points beyond the last production line cross no production data: not gridded
    hull = production_hull(east, north, df['line_id'].values)
    keep = inside_hull(east, north, hull, margin_m=TIE_MARGIN_M)
    print(f"  Dropped {int((~keep).sum()):,} tie-line points outside the production area")
    east, north, values = east[keep], north[keep], values[keep]
    grid_e, grid_n, grid_z, extent = make_grid(east, north, values, cell_size_m, method=method,
                                                line_spacing_m=spacing_m, hull=hull)

    # ── Compute derivatives ───────────────────────────────────────────────────
    print("\n── Computing derivative products ────────────────────────────────────")
    lon_c, lat_c   = cfg['campaign']['center_area']
    start_date     = cfg['campaign']['start_date']   # YYYY-MM-DD
    y, mo, d       = [int(x) for x in start_date.split('-')]
    inc_deg, dec_deg = field_direction(lon_c, lat_c, 0.1, y, mo, d)
    smooth_m = 0.5 * spacing_m          # noise between lines: low-pass with sigma = half the line spacing
    print(f"  Low-pass before deriving: sigma = {smooth_m:.0f} m (0.5 x line spacing)")
    derivs = compute_derivatives(grid_z, cell_size_m, inc_deg, dec_deg, smooth_m=smooth_m)

    # ── Export GeoTIFFs ───────────────────────────────────────────────────────
    print("\n── Exporting GeoTIFFs ───────────────────────────────────────────────")
    all_grids = {'Mag_Final': grid_z, **derivs}
    for name, grid in all_grids.items():
        write_geotiff(grid, extent, (grid_dir if name == 'Mag_Final' else out_root) / f'{name}.tif', crs=projection)
    info = dict(campaign=campaign, run_name=run_name, crs=projection, cell_size_m=cell_size_m, method=method,
                line_spacing_m=spacing_m, derivative_smoothing_sigma_m=smooth_m, n_points=int(len(values)), inclination_deg=inc_deg, declination_deg=dec_deg,
                igrf_date=start_date, extent=extent, shape=list(grid_z.shape),
                products=sorted(all_grids), note='rows of the GeoTIFFs go from north to south')
    (grid_dir / 'grid_info.json').write_text(json.dumps(info, indent=2, default=float), encoding='utf-8')

    # ── Quick-look map ────────────────────────────────────────────────────────
    print("\n── Quick-look map ───────────────────────────────────────────────────")
    plot_quicklook(grid_e, grid_n, all_grids, out_root / 'Mag_products_map.png')

    sep = '─' * 55
    print(f"\n{sep}")
    print(f"  M4 complete.")
    print(f"  Output: {paths.module_dir(cfg, 'm04').relative_to(PROJECT_ROOT)}")
    print(f"  step_1_grid    : Mag_Final.tif, grid_info.json")
    print(f"  step_2_products: rtp.tif, analytic_signal.tif, horizontal_gradient.tif,")
    print(f"                   vertical_derivative.tif, tilt_derivative.tif, Mag_products_map.png")
    print(f"{sep}")


if __name__ == '__main__':
    main()
