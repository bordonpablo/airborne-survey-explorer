# Module 4: Gridding and magnetic derivative products

Interpolates the Residual Magnetic Anomaly (`Mag_Final`) from scattered flight-line
points onto a regular UTM grid, then computes standard magnetic derivative products.

## Scripts

| Script | Role |
|---|---|
| `run.py` | **Main entry point.** Loads m02 data, grids, exports GeoTIFFs and quick-look map. |
| `grid.py` | Data loading, UTM reprojection, scipy gridding. |
| `derivatives.py` | Analytic signal, vertical derivative, tilt derivative (FFT domain). |

---

## Parameters (project.yaml)

```yaml
campaign:
  projection: "EPSG:32648"    # output CRS: gridding in metres

gridding:
  cell_size_m: 60             # grid cell size
  method: "minimum_curvature" # thin-plate spline (see below); 'cubic', 'linear', 'nearest' use scipy griddata

survey_design:
  line_spacing_m: 250         # how far from the data the grid is filled (0.7 x line spacing)
```

---

## Usage

```powershell
python -m src.m04_gridding.run
```

For another campaign, point `PROJECT_CONFIG` to its config first:

```powershell
$env:PROJECT_CONFIG = "config/project_nisleg.yaml"; python -m src.m04_gridding.run
```

---

## Outputs (`runs/<campaign>/<run_name>/m04_gridding/`)

| File | Contents |
|---|---|
| `step_1_grid/Mag_Final.tif` | Residual Magnetic Anomaly grid (nT), GeoTIFF in the campaign UTM zone |
| `step_1_grid/grid_info.json` | Cell size, extent, method, field direction used for the RTP, smoothing |
| `step_2_products/rtp.tif` | Reduction to Pole (nT) |
| `step_2_products/analytic_signal.tif` | Analytic signal amplitude (nT/m) |
| `step_2_products/horizontal_gradient.tif` | Horizontal gradient magnitude (nT/m) |
| `step_2_products/vertical_derivative.tif` | First vertical derivative (nT/m) |
| `step_2_products/tilt_derivative.tif` | Tilt derivative (degrees, ±90°) |
| `step_2_products/Mag_products_map.png` | Six-panel quick-look map |

---

## Gridding method

Minimum curvature, done with a thin-plate spline (`scipy.interpolate.RBFInterpolator`): of all the smooth
surfaces through the data, the one with the least bending. In Oasis Montaj: *Minimum Curvature Gridding*.

1. Tie-line points outside the area covered by the production lines are dropped (they cross no production data).
2. The points are averaged in cells of `cell_size_m`.
3. Each grid cell is estimated with its 100 nearest data cells, only up to 0.7 line spacings from the nearest
   data and inside the production area. The smoothing (`SMOOTHING` in `grid.py`) absorbs the levelling noise
   between lines.

The grid is saved with the north in the first row, as a GeoTIFF expects.

## Derivative products

All derivatives are computed in the wavenumber (FFT) domain:

| Product | Formula | Use |
|---|---|---|
| RTP | Stabilised phase filter (Blakely 1995) | Reposition anomalies over sources |
| Analytic signal | `sqrt((dB/dx)² + (dB/dy)² + (dB/dz)²)` | Body edges, contacts |
| Horizontal gradient | `sqrt((dB/dx)² + (dB/dy)²)` | Contacts and faults |
| Vertical derivative | `dB/dz` | Enhance shallow sources |
| Tilt derivative | `atan(dB/dz / HGM)` | Geological contacts |

Inclination and declination for RTP are computed automatically from IGRF-13
at the survey centre (`campaign.center_area`) and start date (`campaign.start_date`).

Before the FFT the grid is made fit for it: the empty cells are filled with the nearest values (smoothed) and a
mirrored margin of 25 % is added on every side, so neither the holes nor the borders create false anomalies.
The derivatives (not the RTP) also get a Gaussian low-pass with sigma = half the line spacing, because a
derivative amplifies the short-wavelength noise between lines the most.
