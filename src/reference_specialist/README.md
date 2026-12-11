# reference_specialist: maps and GIS files of a specialist's delivery

Two scripts that read the Geosoft delivery of a specialist and draw every column of the processing chain,
so each step can be inspected and compared with our own processing:

- `plot_specialist_magnetics.py`: magnetics (raw, compensated, diurnal, IGRF removal, heading, levelling...), compared with M2.
- `plot_specialist_radiometrics.py`: radiometrics (K, U, Th, total counts, dose rate: raw, corrected, despiked, levelled), compared with M3.

## Input (not in git)

```
data/reference/<area>/magnetics.dat       + magnetics.ddf       (column layout of the fixed-width .dat)
data/reference/<area>/Radiometrics.dat    + Radiometrics.ddf
```

The campaigns and their delivery files are listed in `CAMPAIGNS` at the top of
`plot_specialist_magnetics.py` (the radiometric script uses the same list). Add an entry to use another delivery.

## Run (from the project root)

```powershell
python src/reference_specialist/plot_specialist_magnetics.py                      # all campaigns
python src/reference_specialist/plot_specialist_magnetics.py Nisleg_2022
python src/reference_specialist/plot_specialist_magnetics.py Nisleg_2022 --maps-only   # skip impact and GIS files
python src/reference_specialist/plot_specialist_radiometrics.py Nisleg_2022             # radiometrics (same options)
```

## Output: `runs/<campaign>/reference_specialist/`

| Folder | Content |
|---|---|
| `magnetics/maps_points/`, `radiometrics/maps_points/` | one map per column, every sample drawn as a point |
| `magnetics/maps_filled/`, `radiometrics/maps_filled/` | the same maps interpolated to a 60 m grid (values between lines are interpolated, not measured) |
| `magnetics/impact/`, `radiometrics/impact/` | difference maps and magnitude table: what each step changes |
| `radiometrics/profiles/` | per line (all stages of the line) and per flight (all lines overlaid), organised by date and flight |
| `magnetics/gis/`, `radiometrics/gis/` | QGIS project and GeoPackages (all columns in one layer, one file per column); the radiometric folder also has one GeoTIFF per column |
| `radiometrics/README.md` | what each radiometric column is and how the data were processed |
| `docs/` | notes about the delivery, kept by hand |

When a campaign has several deliveries (for example Mandalgobi: **RT** = real-time compensation,
**PMC** = post-mission compensation), each folder has one sub-folder per delivery.

All maps and the QGIS styles share one colour scale: blue (low), green, yellow, orange, red, magenta (high).
The limits of each map are the 2nd and 98th percentile, so outliers do not wash out the scale.
