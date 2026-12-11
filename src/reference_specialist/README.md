# reference_specialist: maps and GIS files of a specialist's magnetic delivery

Reads the Geosoft delivery of a specialist (`magnetics.dat` + `magnetics.ddf`) and draws every
column of the processing chain (raw, compensated, diurnal, IGRF removal, heading, levelling...),
so each step can be inspected and compared with our own processing (M2).

## Input (not in git)

```
data/reference/<area>/magnetics.dat
data/reference/<area>/magnetics.ddf        # column layout (fixed-width .dat)
```

The campaigns and their delivery files are listed in `CAMPAIGNS` at the top of
`plot_specialist_magnetics.py`. Add an entry to use another delivery.

## Run (from the project root)

```powershell
python src/reference_specialist/plot_specialist_magnetics.py                      # all campaigns
python src/reference_specialist/plot_specialist_magnetics.py Nisleg_2022
python src/reference_specialist/plot_specialist_magnetics.py Nisleg_2022 --maps-only   # skip impact and GIS files
```

## Output: `runs/<campaign>/reference_specialist/`

| Folder | Content |
|---|---|
| `maps_points/` | one map per column, every sample drawn as a point |
| `maps_filled/` | the same maps interpolated to a 60 m grid (values between lines are interpolated, not measured) |
| `impact/` | difference maps, magnitude table and profile: what each step changes |
| `gis/` | QGIS project and GeoPackages (all columns in one layer, and one file per column) |
| `docs/` | notes about the delivery, kept by hand |

When a campaign has several deliveries (for example Mandalgobi: **RT** = real-time compensation,
**PMC** = post-mission compensation), each folder has one sub-folder per delivery.

All maps and the QGIS styles share one colour scale: blue (low), green, yellow, orange, red, magenta (high).
The limits of each map are the 2nd and 98th percentile, so outliers do not wash out the scale.
