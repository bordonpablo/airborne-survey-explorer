"""
Module 4, step 1: Gridding.

Interpolates the scattered flight-line data (Mag_Final) onto a regular grid.

Geophysical idea
----------------
Between two production lines (250 m apart in Nisleg) there are no measurements: the field has to be
estimated. The standard method in airborne geophysics is MINIMUM CURVATURE: of all the smooth surfaces
that pass through the data, take the one with the least bending (smallest integral of the squared second
derivative). It gives no invented peaks and no stripes in the direction of the lines.

Here it is done with a thin-plate spline, which is exactly that minimum-curvature surface:

    f(p) = a0 + a1*x + a2*y + sum_i w_i * r_i^2 * ln(r_i),        r_i = |p - p_i|

where p_i are the data points (cell means), r_i the distance to each one, a0..a2 a plane and w_i the
weights that make the surface pass through (or, with smoothing, near) the data. Each grid cell uses its
nearest neighbours only, so it scales to hundreds of thousands of cells.

In Oasis Montaj this is the "Minimum Curvature Gridding" tool (gridding of a channel with a cell size of
1/4 of the line spacing).

Steps
-----
1. Tie-line points outside the area covered by production lines are dropped: that stub crosses no
   production data, so it would only create a strip of grid with nothing to be tied to.
2. The points are averaged in cells of `cell_size_m` (along the line the data is much denser than
   between lines).
3. The spline is evaluated on the grid, only where there is data within `reach` of a data cell
   (0.7 x line spacing) and inside the production area.

Coordinate system
-----------------
Flight data arrives in WGS84 geographic coordinates (Xgps = lon, Ygps = lat). Gridding is performed in
the campaign projection (UTM zone read from TestSurveyNav.csv) so that cell_size_m is in metres and the
grid is isotropic.

Outputs
-------
A numpy masked array (grid) in UTM coordinates, plus the grid extent needed to write a GeoTIFF.
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy import ndimage
from scipy.interpolate import griddata, RBFInterpolator
from scipy.spatial import ConvexHull

NEIGHBORS = 100       # nearest data cells used by the spline at each grid cell
SMOOTHING = 1.0       # thin-plate smoothing, with distances in cells: absorbs the levelling noise between lines
REACH_FACTOR = 0.7    # the grid is filled up to this many line spacings from the nearest data
TIE_MARGIN_M = 80.0   # tie-line points this far outside the production area are kept (so ties end at the last line)


def load_mag_final(
    selected: pd.DataFrame,
    m02_dir: Path,
    col: str = 'Mag_Final',
) -> pd.DataFrame:
    """
    Load the selected line data from the M2 parquets and return a DataFrame
    with only the columns needed for gridding.

    Parameters
    ----------
    selected : rows from line_selection.csv where selected=True
    m02_dir  : runs/<campaign>/<run_name>/m02_magnetics/data/ (src.utils.paths.m02_parquets)
    col      : magnetic column to grid (default: Mag_Final)
    """
    parts = []
    for _, row in selected.iterrows():
        pq = m02_dir / row['date'] / f"flight_{row['flight_id']}_m02.parquet"
        if not pq.exists():
            continue
        df  = pd.read_parquet(pq, columns=['flight_id', 'line_id', 'line_valid',
                                            'Xgps', 'Ygps'] + [col])
        seg = df[(df['line_id'] == row['line_id']) & df['line_valid']].copy()
        if not seg.empty:
            parts.append(seg)

    if not parts:
        raise ValueError("No data loaded from the M2 parquets. Run M2 first.")

    df_all = pd.concat(parts, ignore_index=True)
    df_all = df_all.dropna(subset=['Xgps', 'Ygps', col])
    print(f"  Loaded {len(df_all):,} valid points from {len(parts)} segments")
    return df_all


def reproject_to_utm(
    df: pd.DataFrame,
    projection: str,
    col: str = 'Mag_Final',
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Reproject lon/lat to UTM and return (easting, northing, values).

    Parameters
    ----------
    projection : CRS string of the campaign (e.g. 'EPSG:32648')
    """
    transformer = Transformer.from_crs('EPSG:4326', projection, always_xy=True)
    east, north = transformer.transform(df['Xgps'].values, df['Ygps'].values)
    values      = df[col].values.astype(float)
    return east, north, values


def production_hull(east: np.ndarray, north: np.ndarray, line_id: np.ndarray) -> ConvexHull:
    """Convex hull of the production-line points (line_id 1xxxx; tie lines are 3xxxx)."""
    is_prod = np.array([str(int(i))[0] == '1' for i in line_id])
    pts = np.column_stack([east[is_prod], north[is_prod]])
    return ConvexHull(pts)


def inside_hull(east, north, hull: ConvexHull, margin_m: float = 0.0) -> np.ndarray:
    """True where a point is inside the hull (or less than margin_m outside it)."""
    eq = hull.equations                         # n . x + offset <= 0 inside
    return np.all(np.column_stack([east, north]) @ eq[:, :2].T + eq[:, 2] <= margin_m, axis=1)


def make_grid(
    east: np.ndarray,
    north: np.ndarray,
    values: np.ndarray,
    cell_size_m: float,
    method: str = 'minimum_curvature',
    line_spacing_m: float | None = None,
    hull: ConvexHull | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """
    Interpolate scattered points onto a regular UTM grid.

    Parameters
    ----------
    east, north    : UTM coordinates (m)
    values         : field values at each point
    cell_size_m    : grid cell size in metres (project.yaml: gridding.cell_size_m)
    method         : 'minimum_curvature' (thin-plate spline, default) or a scipy griddata
                     method ('cubic', 'linear', 'nearest')
    line_spacing_m : production line spacing (project.yaml: survey_design.line_spacing_m);
                     sets how far from the data the grid is filled
    hull           : production area (production_hull); the grid is masked outside it

    Returns
    -------
    grid_e  : 1D array of easting coordinates (cell centres)
    grid_n  : 1D array of northing coordinates (cell centres), increasing northwards
    grid_z  : 2D masked array (rows = northing, cols = easting)
    extent  : dict with xmin, xmax, ymin, ymax, cell_size, shape
    """
    xmin, xmax = east.min(),  east.max()
    ymin, ymax = north.min(), north.max()

    # Add a half-cell margin
    margin = cell_size_m / 2
    xmin -= margin; xmax += margin
    ymin -= margin; ymax += margin

    grid_e = xmin + (np.arange(int(np.ceil((xmax - xmin) / cell_size_m))) + 0.5) * cell_size_m
    grid_n = ymin + (np.arange(int(np.ceil((ymax - ymin) / cell_size_m))) + 0.5) * cell_size_m
    ny, nx = len(grid_n), len(grid_e)

    print(f"  Grid size    : {nx} x {ny} = {nx * ny:,} cells")
    print(f"  Cell size    : {cell_size_m} m")
    print(f"  Extent E     : {xmin:.0f} - {xmax:.0f} m")
    print(f"  Extent N     : {ymin:.0f} - {ymax:.0f} m")
    print(f"  Interpolating ({method})...")

    if method == 'minimum_curvature':
        # 1) mean of the points in each cell
        ci = np.clip(((east - xmin) / cell_size_m).astype(int), 0, nx - 1)
        cj = np.clip(((north - ymin) / cell_size_m).astype(int), 0, ny - 1)
        s_ = np.zeros((ny, nx)); n_ = np.zeros((ny, nx))
        np.add.at(s_, (cj, ci), values); np.add.at(n_, (cj, ci), 1)
        occ = n_ > 0
        jj, ii = np.nonzero(occ)
        pts  = np.column_stack([ii, jj]).astype(float)               # distances in cells
        vals = s_[jj, ii] / n_[jj, ii]
        # 2) where to evaluate: near the data and inside the production area
        reach_m = REACH_FACTOR * line_spacing_m if line_spacing_m else 3 * cell_size_m
        near = ndimage.distance_transform_edt(~occ) * cell_size_m <= reach_m
        # thin slivers left where a short piece of a line is missing are closed (the outer edge does not grow)
        k = 2 * int(round(reach_m / cell_size_m)) + 1
        near = ndimage.binary_closing(np.pad(near, k), structure=np.ones((k, k), bool))[k:-k, k:-k]
        GE, GN = np.meshgrid(grid_e, grid_n)
        if hull is not None:
            near &= inside_hull(GE.ravel(), GN.ravel(), hull, margin_m=cell_size_m).reshape(near.shape)
        ey, ex = np.nonzero(near)
        print(f"  {len(vals):,} data cells, {len(ey):,} cells to interpolate (reach {reach_m:.0f} m)")
        # 3) thin-plate spline with the nearest neighbours
        rbf = RBFInterpolator(pts, vals, kernel='thin_plate_spline', neighbors=NEIGHBORS, smoothing=SMOOTHING)
        q = np.column_stack([ex, ey]).astype(float); out = np.empty(len(q)); t0 = time.time()
        for a in range(0, len(q), 20000):
            out[a:a + 20000] = rbf(q[a:a + 20000])
            print(f"    {min(a + 20000, len(q)):,}/{len(q):,} ({time.time() - t0:.0f} s)", end='\r')
        print()
        grid_z = np.full((ny, nx), np.nan); grid_z[ey, ex] = out
    else:
        GE, GN = np.meshgrid(grid_e, grid_n)
        grid_z = griddata(np.column_stack([east, north]), values, (GE, GN), method=method)

    # Mask the cells without a value
    grid_z = np.ma.masked_invalid(grid_z)

    extent = {
        'xmin': xmin, 'xmax': xmax,
        'ymin': ymin, 'ymax': ymax,
        'cell_size': cell_size_m,
        'shape': grid_z.shape,
    }
    return grid_e, grid_n, grid_z, extent
