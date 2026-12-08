# Module 3 — Radiometric Processing

Processes gamma-ray spectrometry data (Medusa 4.3 L CsI) through three stages:
**A** (Python pre-processing) → **B** (GammAn FSA, manual) → **C** (Python post-processing, pending).

---

## Scripts — Stage A

| Script | Status | Role |
|--------|--------|-----|
| `inspect_lines.py` | ✅ | **Step 1** — per-line inspection of the selected lines + K/U/Th and height-limit maps |
| `inspect_spc.py` | ✅ | Visual QC of raw SPC — per-flight figures + campaign map |
| `read_spc.py` | ✅ | Reads and parses `SPC*.txt` files |
| `smooth_env.py` | ✅ | Smooths `Sralt`, `Sbaro`, `Stemp` (rolling median) |
| `export_gamman.py` | ✅ | Generates the two CSVs with decoded spectrum |
| `run_a.py` | ✅ | Stage A orchestrator |
| `run_c.py` | pending | Stage C orchestrator |

---

## Step 1 — Inspect the selected lines

Prerequisite: `line_selection.csv` (Module 0, step 4). Works on the lines with `selected = True`,
using their valid points (`line_valid = True`), one per second.

```powershell
python -m src.m03_radiometry.inspect_lines                         # all selected lines
python -m src.m03_radiometry.inspect_lines 22.04.2022              # one day
python -m src.m03_radiometry.inspect_lines 22.04.2022 00427        # one flight
python -m src.m03_radiometry.inspect_lines 22.04.2022 00427 10010  # one line
```

Output in `runs/<campaign>/<run_name>/m03_radiometry/step_1_inspect_lines/`:

- `<date>/flight_X_line_Y/detail.png`, one per line, 6 panels:
  - Altitude (`Sralt`, in feet in the raw data, shown in m) with the height limit; points above it in red
  - Temperature (`Stemp`) and pressure (`Sbaro`)
  - Live time (`Slive / Sreal`), with the 0.99 minimum
  - Gain (`Sa0`, `Sa1`)
  - Window counts `Sk`, `Su`, `Sth`
  - Mean spectrum of the line (256 channels)
- `lines_summary.csv`: one row per line (mean and max altitude, % above the limit, mean temperature
  and pressure, minimum live time, mean `Sk`, `Su`, `Sth`)
- `map_K.png`, `map_U.png`, `map_Th.png`: maps of the window counts of the selected lines
- `map_above_threshold.png`: the points above the height limit

The height limit is `radiometry.max_altitude_m` in `project.yaml` (the same one the M1 detail uses).
Smoothing windows: `radiometry.smooth_window_sralt` and `smooth_window_env` (default 5 s).

`Sk`, `Su` and `Sth` are **window counts in cps, not concentrations** (% or ppm): they have no
altitude, radon or calibration correction yet. Use the maps to see contrast and to spot problems.

---

## Execution (flight-level inspection and GammAn files)

```powershell
# QC inspection before processing
python -m src.m03_radiometry.inspect_spc 02.05.2022 00447

# Generate files for GammAn
python -m src.m03_radiometry.run_a 02.05.2022 00447

# Whole campaign
python -m src.m03_radiometry.run_a
```

---

## Stage A outputs

**Figures** → `runs/<campaign>/<run_name>/m03_radiometry/inspect_flights/<date>/`

| File | What it shows |
|---------|-------------|
| `flight_XXXXX_spc.png` | Live time, gain, K/U/Th counts |
| `flight_XXXXX_smooth_qc.png` | Raw vs. smoothed Sralt/Sbaro/Stemp |
| `campaign_spc_map.png` | Total spatial count rate |

**CSVs for GammAn** → `runs/<campaign>/<run_name>/m03_radiometry/gamman_input/<date>/flight_XXXXX/`

| File | Sralt/Sbaro/Stemp | Spectrum |
|---------|-------------------|---------|
| `SPC_decoded.csv` | original | ch000…ch255 uint16 LE |
| `SPC_gamman_ready.csv` | smoothed | ch000…ch255 uint16 LE |

---

## Stage B — GammAn (manual)

1. Import `SPC_gamman_ready.csv` into GammAn
2. Energy calibration + FSA + radon correction (**9-sample** window)
3. Export → `runs/<campaign>/<run_name>/m03_radiometry/gamman_output/`

---

## Reference

- Specialist report: `data/reference/Nisleg/Readme_Especialista_02.txt`
- Output columns: `data/reference/Nisleg/Radiometrics.ddf`
