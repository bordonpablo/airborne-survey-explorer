# Quick start: run a full campaign from scratch

## 0. Setup (once per machine)

```powershell
python -m venv airborne-env
airborne-env\Scripts\Activate.ps1
pip install -r requirements.txt
```

Edit `config/project.yaml`: set `campaign.name`, `run_name`, `raw_data_path`.

---

## 1. M0: Prepare flights

```powershell
python -m src.m00_preparation.prepare            # all flights
```

Check result in QGIS:

```powershell
python -m src.m00_preparation.export_qgis        # produces .gpkg per day
```

Build the line selection table:

```powershell
python -m src.m00_preparation.build_line_selection
```

Open `runs/<campaign>/<run_name>/m00_preparation/step_4_line_selection/line_selection.csv` and set
`selected = False` for any bad segments.

---

## 2. M1: Quality control

```powershell
python -m src.m01_qc.run                         # compute metrics for all selected lines
python -m src.m01_qc.run 22.04.2022 00427 10010  # detail snapshot for one line
```

After reviewing, update `selected` in `line_selection.csv` if needed.

Output: `runs/<campaign>/<run_name>/m01_qc/`

---

## 3. Reference data (once, before M2)

```powershell
python data/reference/Nisleg/plot_reference.py          # maps + GeoPackage of specialist data
python data/reference/Nisleg/plot_corrections_impact.py # how large was each correction?
```

Output: `outputs/<campaign>/<run_name>/reference/` (not migrated yet to `runs/`)

---

## 4. M2: Magnetic corrections

```powershell
# Inspect raw signal before any correction
python -m src.m02_magnetics.inspect_raw

# Run full correction chain (steps 1–8)
python -m src.m02_magnetics.run

# Run specific steps only
python -m src.m02_magnetics.run --steps 1,2      # lag only
python -m src.m02_magnetics.run --steps 3        # diurnal only
python -m src.m02_magnetics.run --steps 4        # IGRF only
python -m src.m02_magnetics.run --steps 5        # heading only
python -m src.m02_magnetics.run --steps 6        # sensor average only
python -m src.m02_magnetics.run --steps 7        # levelling only
python -m src.m02_magnetics.run --steps 8        # micro-levelling only
```

Output: `runs/<campaign>/<run_name>/m02_magnetics/`
Per-step GeoPackages + maps: `step_02_lag.gpkg`, `step_03_diurnal.gpkg`, etc.
Final column: `Mag_Final` in each `_m02.parquet`.

---

## 5. M4: Gridding

```powershell
python -m src.m04_gridding.run
```

Output: `outputs/<campaign>/<run_name>/m04/` (M4 not migrated yet to `runs/`)

| File | Contents |
|---|---|
| `Mag_Final.tif` | Residual Magnetic Anomaly, 60 m grid, EPSG:32648 |
| `rtp.tif` | Reduction to Pole |
| `analytic_signal.tif` | Analytic signal amplitude |
| `horizontal_gradient.tif` | Horizontal gradient magnitude |
| `vertical_derivative.tif` | First vertical derivative |
| `tilt_derivative.tif` | Tilt derivative (°) |
| `Mag_products_map.png` | Six-panel quick-look |

---

## Output folder structure

```
runs/<campaign>/<run_name>/                    ← everything of one run in one folder
├── config.yaml                                 ← config snapshot
├── m00_preparation/
│   ├── step_1_prepare/<date>/flight_XXXXX_prepared.parquet   ← output of M0 (the data)
│   ├── step_2_qgis/     GeoPackages to verify in QGIS
│   ├── step_3_inspect/  one figure per line
│   ├── step_4_line_selection/  line_selection.csv ← bridge M0→M1→M2→M3 (edit manually)
│   └── step_5_export/   <all|production|tielines>/ selected lines (.gpkg + .qgs project, .csv, Geosoft .xyz)
├── m01_qc/
│   ├── step_1_scan/     qc_report.csv
│   └── step_2_detail/   detail plots per line
├── m02_magnetics/
│   ├── data/<date>/flight_XXXXX_m02.parquet        ← output of M2 (Mag_Final inside)
│   └── step_NN_<name>/  per-step GeoPackages and maps
└── m03_radiometry/
    ├── step_1_inspect_lines/, step_2_inspect_flights/     SPC inspection, maps
    └── step_3_gamman_input/, step_4_gamman_output/   files for / from GammAn
```

M4 (`m04/`) and the specialist `reference/` still write to `outputs/<campaign>/<run_name>/`
(not migrated yet).

---

## Key files

| File | Purpose |
|---|---|
| `config/project.yaml` | All campaign parameters, edit before running anything |
| `runs/<campaign>/<run_name>/m00_preparation/step_4_line_selection/line_selection.csv` | Which segments enter M2, the only file you edit manually |
| `docs/m02_correction_chain.md` | What each M2 correction does and in what order |
| `src/m04_gridding/README.md` | Gridding method, parameters, outputs |
| `NOTES.md` | Detailed workflow notes and decisions |
