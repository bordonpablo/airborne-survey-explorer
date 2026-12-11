# Module 3: Radiometric Processing

Processes gamma-ray spectrometry data (Medusa 4.3 L CsI) through three stages:
**A** (Python pre-processing) → **B** (GammAn FSA, manual) → **C** (Python post-processing, pending).

---

## Scripts: Stage A

| Script | Status | Role |
|--------|--------|-----|
| `inspect_lines.py` | ✅ | **Step 1**, per-line inspection of the selected lines + K/U/Th and height-limit maps |
| `inspect_spc.py` | ✅ | Visual QC of raw SPC (selected lines only), per-flight figures + campaign map (points and filled) |
| `line_clip.py` | ✅ | Keeps only the SPC rows on the selected survey lines (no turns, no transits) |
| `altitude_report.py` | ✅ | Number of points above the height limit, per flight |
| `read_spc.py` | ✅ | Reads and parses `SPC*.txt` files |
| `smooth_env.py` | ✅ | Smooths `Sralt`, `Sbaro`, `Stemp` (rolling median) |
| `export_gamman.py` | ✅ | Generates the two CSVs with decoded spectrum |
| `run_a.py` | ✅ | Stage A orchestrator |
| `run_c.py` | pending | Stage C orchestrator |

---

## Step 1: Inspect the selected lines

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
- `maps_points/map_K.png`, `map_U.png`, `map_Th.png`: maps of the window counts of the selected lines, one point per sample
- `maps_filled/map_K_filled.png`, ...: the same maps interpolated between the lines (60 m grid; values between lines are interpolated, not measured)
- `maps_points/map_above_threshold.png`: the points above the height limit

All maps use the project colour scale (blue = low, green, yellow, orange, red, magenta = high; `src/utils/colormaps.py`).
The counts are integers of a few cps per second, so the maps are noisy; this is the data, not the interpolation.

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

# Only the campaign maps (points and filled), skipping the per-flight figures
python -m src.m03_radiometry.inspect_spc --maps-only

# Points above the height limit, per flight
python -m src.m03_radiometry.altitude_report
```

**What data each script uses.** All of them use only the part of the flight that lies on the **selected survey lines**
(valid points of the lines with `selected = True` in `line_selection.csv`): no take-off, transit to the area, turns
between lines or way back to the airport. The raw SPC rows are matched to the M0 result by `M2clk` (never by GPS position)
in `line_clip.py`. The smoothing of `Sralt`, `Sbaro` and `Stemp` is done on the whole flight first and the rows are clipped
afterwards, so the edges of each line are not distorted. Flights with no selected line are skipped. The CSVs for GammAn therefore
contain only the rows on the lines, with their original `DateTime`. `--whole-flight` (in `run_a.py` and `inspect_spc.py`)
turns the clipping off.

**GPS time steps.** In every raw SPC file the GPS time label (`Sdate`/`Stime`) jumps back 3.0 s once, while `M2clk` keeps
advancing one second per row, so the same seconds appear twice (positions and counts are continuous: only the label is wrong).
At midnight the date is also added one or two rows late. `run_a.py` corrects this in the `DateTime` column of
`SPC_gamman_ready.csv` (`fix_time_steps` in `export_gamman.py`): the rows before the step are shifted by its size, so `DateTime`
never goes back; the rows after it keep the original value. `SPC_decoded.csv`, and the `Sdate` and `Stime` columns of both files,
keep the original values. The specialist's `time` column has the same steps (it was not corrected), so to compare with the specialist
match rows by position (`Sxgps`, `Sygps` against `lon`, `lat`, rounded to 6 decimals) or by `Stime` plus position, not by `DateTime`.

To run another campaign without editing `config/project.yaml`, set `PROJECT_CONFIG`
(e.g. `PROJECT_CONFIG=config/project_mandalgobi.yaml`).

---

## Stage A outputs

Everything below is under `runs/<campaign>/<run_name>/m03_radiometry/`, and uses only the selected survey lines.

```
m03_radiometry/
├── inspect_flights/              ← to LOOK at the data (nothing here goes into GammAn)
│   ├── <date>/
│   │   ├── flight_XXXXX_spc.png         7-panel QC figure of the flight
│   │   ├── flight_XXXXX_smooth_qc.png   raw vs. smoothed Sralt, Sbaro, Stemp
│   │   └── tables/flight_XXXXX_spc_raw.csv, flight_XXXXX_spc_smooth.csv   (see below)
│   ├── maps_points/   campaign_{spc,sk,su,sth}_map.png            one point per sample
│   ├── maps_filled/   campaign_{spc,sk,su,sth}_map_filled.png     interpolated between the lines
│   └── points_above_altitude.csv
└── gamman_input/                 ← what goes INTO GammAn
    └── <date>/flight_XXXXX/
        ├── SPC_decoded.csv
        └── SPC_gamman_ready.csv
```

**The 7 panels of `flight_XXXXX_spc.png`**: ① height in feet (the unit the radar altimeter records), ② the same height in metres
(1 ft = 0.3048 m; the 160 m limit is 525 ft), ③ pressure and temperature, ④ live time, ⑤ gain stability, ⑥ total count rate
`Srate`, ⑦ counts per window `Sk`, `Su`, `Sth`.

**Maps.** `spc` is the total count rate `Srate`. `sk`, `su`, `sth` are the raw counts per second of the potassium, uranium and
thorium windows. They are NOT concentrations: no dead-time, background, radon or height correction yet. They are integers of a few
counts per second, so the maps look like noise at the scale of one sample. That is the data, not the interpolation. The first
real K, eU and eTh maps come after GammAn.

### What goes into GammAn, and what is the difference between the files

Both files are in `gamman_input/<date>/flight_XXXXX/`, have one row per second, and contain the same rows: the selected lines of the
flight. The columns are the scalar fields of the SPC file plus the 256 channels of the spectrum (`ch000` to `ch255`).

| File | `Sralt`, `Sbaro`, `Stemp` | `DateTime` | Use |
|------|---------------------------|------------|-----|
| `SPC_decoded.csv` | original, as recorded | original | Reference: what the instrument wrote, decoded to numbers. |
| `SPC_gamman_ready.csv` | **smoothed** (rolling median, window `smooth_window_sralt` / `smooth_window_env` in the yaml, centred) | corrected so it never goes back (see `docs/m03_gps_time_steps.md`) | **This is the file you import into GammAn.** |

"Decoded" means the spectrum was stored as a binary block in the raw file and `read_spc.py` converts it into the 256 numbers `ch000..ch255`
(uint16 little endian). "Gamman ready" means decoded, plus the smoothing and the time correction. The spectrum and the counts
(`Sk`, `Su`, `Sth`, `Srate`...) are never smoothed.

**What is smoothed, and why.** Only three channels, `Sralt` (radar height), `Sbaro` (pressure) and `Stemp` (temperature). GammAn uses
them second by second for the height and pressure/temperature corrections, so their noise (for example altimeter spikes over
rough terrain) would go straight into the corrected concentrations. A rolling median ignores isolated spikes and keeps the real trend.
The smoothing is computed on the whole flight and the rows are clipped afterwards, so the edges of each line are not distorted.

### The `tables/` files (`spc_raw.csv`, `spc_smooth.csv`)

Only to look at the smoothing in a spreadsheet. They hold the scalar columns without the spectrum:
`spc_raw.csv` the original values and `spc_smooth.csv` the same plus `Sralt_smooth`, `Sbaro_smooth`, `Stemp_smooth` as separate
columns. They are NOT GammAn input. They used to be written in `gamman_input/`, which was confusing; they are now here.

`points_above_altitude.csv` (from `altitude_report.py`) has one row per flight, counted on the rows GammAn receives (the selected
lines only, `Sralt` smoothed as in `SPC_gamman_ready.csv`): `n_selected_lines`, `n_points`, `n_above`, `pct_above`,
`n_above_raw_sralt` (unsmoothed `Sralt`), `alt_mean_m`, `alt_max_m`. The last two columns, `n_points_whole_flight` and
`n_above_whole_flight`, are the same count on the complete flight, for reference only. Use it to compare with the same count
taken from the GammAn output.

---

## Stage B: GammAn (manual)

1. Import `SPC_gamman_ready.csv` into GammAn
2. Energy calibration + FSA + radon correction (**9-sample** window)
3. Export → `runs/<campaign>/<run_name>/m03_radiometry/gamman_output/`

---

## Reference

- Specialist report: `data/reference/Nisleg/Readme_Especialista_02.txt`
- Output columns: `data/reference/Nisleg/Radiometrics.ddf`
