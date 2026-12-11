# Airborne Survey Explorer

Python pipeline for processing airborne geophysical data (magnetics and radiometry) acquired
by light aircraft. Covers the full processing chain from raw sensor files to corrected,
gridded products, implemented in modular, reusable code.

The pipeline is fully parametrised via `config/project.yaml` and designed for reuse across
future campaigns.

**Tested on real campaigns.** The tool has been run on several survey campaigns; the
reference one is **Mongolia 2022 (Nisleg)**, with ~2263 km of production lines flown.
Its results were **validated against the output of commercial software (Oasis Montaj)**.
See the results: **[examples/Mongolia_2022_Nisleg](examples/Mongolia_2022_Nisleg/README.md)**.

---

## Pipeline

| Module | Folder | Description |
|--------|--------|-------------|
| M0: Preparation | `src/m00_preparation/` | File parsing, sensor synchronisation, line identification and trimming |
| M1: QC | `src/m01_qc/` | Pass/fail vs. TestSurveyNav thresholds (altitude, cross-track, speed); per-line detail view (magnetic noise, SPC/VLF presence) |
| M2: Magnetics | `src/m02_magnetics/` | GPS lag, diurnal, IGRF, heading, sensor average, levelling, micro-levelling → `Mag_Final` |
| M3: Radiometry | `src/m03_radiometry/` | FSA corrections: dead-time, background, radon, altitude; concentrations |
| M4: Gridding | `src/m04_gridding/` | Interpolation to 60 m grid; analytic signal, vertical derivative, tilt derivative → GeoTIFF |
| M5: Export | `src/m05_export/` | Maps, profiles, GeoTIFF, Shapefile, final report |

---

## Project structure

```
airborne-survey-explorer/
├── config/
│   └── project.yaml                    ← active survey parameters (campaign, run_name, etc.)
├── data/                               ← never committed to git
│   ├── raw/Mongolia_2022/
│   │   └── Daten_Nisleg_2022/
│   │       ├── TestSurveyNav.csv       ← survey plan
│   │       └── <date>/                 ← raw flight files (GGA, MAG, SPC, Tagesgang)
│   └── reference/                      ← specialist / reference material
├── runs/                               ← never committed to git: ONE folder per processing run
│   └── <campaign>/
│       └── <run_name>/                 ← everything of that run (paths: src/utils/paths.py)
│           ├── config.yaml             ← config snapshot for reproducibility
│           ├── m00_preparation/
│           │   ├── step_1_prepare/     ← prepared parquets, one per flight
│           │   ├── step_2_qgis/        ← GeoPackages to verify in QGIS
│           │   ├── step_3_inspect/     ← one figure per line
│           │   ├── step_4_line_selection/ ← line_selection.csv: which lines enter M1/M2/M3 (edit manually)
│           │   └── step_5_export/      ← <all|production|tielines>/ selected lines (.gpkg + .qgs, .csv, Geosoft .xyz)
│           ├── m01_qc/
│           │   ├── step_1_scan/        ← qc_report.csv
│           │   └── step_2_detail/      ← detail per line (figure + short README)
│           ├── m02_magnetics/
│           │   ├── data/               ← corrected parquets with Mag_Final
│           │   └── step_NN_<name>/     ← per-step GeoPackages and maps
│           └── m03_radiometry/
│               ├── step_1_inspect_lines/  ← per-line figures, K/U/Th maps
│               ├── inspect_flights/       ← per-flight SPC figures
│               └── gamman_input/, gamman_output/
└── src/
    ├── m00_preparation/
    ├── m01_qc/
    ├── m02_magnetics/
    ├── m03_radiometry/
    ├── m04_gridding/
    ├── m05_export/
    └── utils/
```

---

## Setup

```powershell
python -m venv airborne-env
airborne-env\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## Configuration

Edit `config/project.yaml` before running any module:

```yaml
campaign:
  name: "Mongolia_2022"              # campaign identifier, used in output paths
  run_name: "2022-04-24"             # processing variant label
  raw_data_path: "data/raw/Mongolia_2022/Daten_Nisleg_2022"
  survey_nav_path: "data/raw/Mongolia_2022/Daten_Nisleg_2022/TestSurveyNav.csv"
  start_date: "2022-04-24"
  center_area: [107.57, 47.81]       # lon, lat (used for IGRF and map centering)
  projection: "EPSG:32648"           # fallback only: the zone is read from TestSurveyNav.csv (UTMZone)

survey_design:                       # flight plan geometry
  line_spacing_m: 250
  tieline_spacing_m: 1500
  line_direction_deg: 90             # 90 = E-W production lines

magnetics:
  diurnal_reference_nT: 59150        # fixed base value of the diurnal correction
  igrf_model: "IGRF-13"

gridding:
  cell_size_m: 60
  method: "minimum_curvature"
```

---

## Data

Fixed-width ASCII files produced by the GeoDuster acquisition system.
One day may contain multiple flights; one flight may contain multiple survey lines.

| File | Rate | Content |
|------|------|---------|
| `GGA*` | ~10 Hz | Differential GPS navigation |
| `MAG*` | ~10 Hz | Magnetometers, radar altimeter, attitude (Roll/Pitch/Yaw) |
| `SPC*` | ~1 Hz | Gamma-ray spectrometer, VLF channels |
| `Tagesgang*` | ~0.3 Hz | Magnetic base station (diurnal variation) |
| `Cfg*.xml` | - | Acquisition system configuration snapshot |

Sensors are **always synchronised by timestamp** (M1clk/M2clk/M3clk), never by GPS coordinates.

---

## Usage

Each implemented module has its own `README.md` with detailed execution instructions,
script descriptions, and usage examples.

| Module | README |
|---|---|
| M0: Data Preparation | [src/m00_preparation/README.md](src/m00_preparation/README.md) |
| M1: Quality Control | [src/m01_qc/README.md](src/m01_qc/README.md) |
| M2: Magnetics | [src/m02_magnetics/README.md](src/m02_magnetics/README.md) |
| M3: Radiometry | [src/m03_radiometry/README.md](src/m03_radiometry/README.md) |
| M4: Gridding | [src/m04_gridding/README.md](src/m04_gridding/README.md) |
| Reference data | [data/reference/README.md](data/reference/Nisleg/README.md) |

### Example results

Processed results of real campaigns, with figures and the comparison against Oasis Montaj.
Each campaign has its own folder.

| Campaign | Results |
|---|---|
| Mongolia 2022 (Nisleg) | [examples/Mongolia_2022_Nisleg](examples/Mongolia_2022_Nisleg/README.md) |
