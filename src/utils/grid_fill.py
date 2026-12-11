"""
Fill the space between flight lines: interpolate along-line samples onto a regular grid.

Geophysical idea: the aircraft samples the field only along the flight lines (e.g. 250 m apart);
gridding estimates the field between them. Samples are averaged per cell, then linearly
interpolated (Delaunay triangulation). Cells farther than max_gap_m from any sample are left
empty (NaN), so nothing is invented outside the surveyed area.

    gx, gy, grid = fill_grid(east_m, north_m, values)             # coordinates in metres
    gx, gy, grid = fill_lonlat(lon, lat, values)                   # coordinates in degrees
"""

import numpy as np
import pandas as pd

CELL_M = 60          # grid cell (m), same as gridding.cell_size_m in project.yaml
MAX_GAP_M = 300      # cells farther than this from any sample stay empty


def fill_grid(east, north, values, cell: float = CELL_M, max_gap: float = MAX_GAP_M):
    """Grid of values on cell-sized cells (metres). Returns cell-centre x, cell-centre y, 2-D grid [y, x]."""
    from scipy.interpolate import griddata
    from scipy.spatial import cKDTree
    east, north, values = (np.asarray(a, dtype=float) for a in (east, north, values))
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


def fill_lonlat(lon, lat, values, cell_m: float = CELL_M, max_gap_m: float = MAX_GAP_M):
    """
    Same as fill_grid for longitude/latitude in degrees: the grid is built in local metres
    (equirectangular around the mean latitude) and returned as degrees, so it is rectangular in lon/lat.
    Returns (lon_centres, lat_centres, grid[lat, lon], cell_lon_deg, cell_lat_deg).
    """
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    lon0, lat0 = lon.mean(), lat.mean()
    kx, ky = 111_320.0 * np.cos(np.radians(lat0)), 110_540.0      # metres per degree
    gx, gy, grid = fill_grid((lon - lon0) * kx, (lat - lat0) * ky, values, cell_m, max_gap_m)
    return lon0 + gx / kx, lat0 + gy / ky, grid, cell_m / kx, cell_m / ky
