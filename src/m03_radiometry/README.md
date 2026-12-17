# Module 3: Radiometric processing

Gamma-ray spectrometry (Medusa 4.3 L CsI crystal). The module prepares the data in Python, hands them to
GammAn for the spectral processing, and takes them back for levelling.

```
 raw SPC files      step 1-2         step 3                step 4                 step 5
 256-channel   ──>  inspect      ──>  export CSV       ──>  GammAn: calibrate, ──>  despike, level,
 spectra            (figures)         for GammAn           FSA, radon:            micro-level
                                      (Python)             K %, eU ppm, eTh ppm   (Python, pending)
                                                           (manual)
```

## The steps, in order

Each step has its own folder in the run, with the same number as here. Steps 1 to 3 are done, step 4 is manual and
step 5 is pending.

| Step | Folder in the run | Tool | What happens | Status |
|---|---|---|---|---|
| **1** | `step_1_inspect_lines/` | Python | Figures and count maps of each selected line | done |
| **2** | `step_2_inspect_flights/` | Python | Figures of the raw spectrometer data, per flight and campaign | done |
| **3** | `step_3_gamman_input/` | Python | Keep the selected lines, smooth the environment channels, write the two CSV for GammAn | done |
| **4** | `step_4_gamman_output/` | GammAn (manual) | Energy calibration, full spectrum analysis (FSA), radon removal, height and pressure/temperature correction, concentrations | manual, not run yet |
| **5** | `step_5_levelling/` | Python | Despike, tie-line levelling, micro-levelling of K, eU, eTh | pending |

Everything is saved in `runs/<campaign>/<run_name>/m03_radiometry/`.

---

## Steps 1 to 3: inspecting and preparing the data (Python)

### Commands

| I want to... | Command |
|---|---|
| Step 1: look at each selected line (figures and maps) | `python -m src.m03_radiometry.inspect_lines` |
| Step 2: check the raw spectrometer data of one flight | `python -m src.m03_radiometry.inspect_spc 02.05.2022 00447` |
| Step 3: make the files for GammAn, one flight | `python -m src.m03_radiometry.make_gamman_input 02.05.2022 00447` |
| Step 3: make the files for GammAn, whole campaign | `python -m src.m03_radiometry.make_gamman_input` |
| Step 2: only the campaign maps (skip per-flight figures) | `python -m src.m03_radiometry.inspect_spc --maps-only` |
| Step 2: count the points above the height limit | `python -m src.m03_radiometry.altitude_report` |

`inspect_lines` also accepts a day, a flight and a line: `... inspect_lines 22.04.2022 00427 10010`.
To run another campaign without editing `config/project.yaml`, set `PROJECT_CONFIG`, for example
`PROJECT_CONFIG=config/project_mandalgobi.yaml`.

### Scripts

| Script | Role |
|---|---|
| `read_spc.py` | Reads the `SPC*.txt` files and decodes the 256-channel spectrum |
| `line_clip.py` | Keeps only the rows on the selected survey lines |
| `smooth_env.py` | Smooths height, pressure and temperature (rolling median) |
| `export_gamman.py` | Writes the two CSV files for GammAn |
| `make_gamman_input.py` | Step 3: runs the four scripts above in order |
| `inspect_spc.py` | Step 2: figures of the raw data, per flight and for the campaign |
| `inspect_lines.py` | Step 1: figures of each selected line and campaign maps |
| `altitude_report.py` | Step 2: points above the height limit, per flight |

### Which data are used

- **Only the selected lines.** The rows of the lines with `selected = True` in `line_selection.csv` (M0, step 4),
  and only their valid points. No take-off, transit, turns or way back.
- **Matched by time, never by position.** The SPC rows are joined to the M0 result by `M2clk` (`line_clip.py`).
- **Smooth first, clip after.** The smoothing runs on the whole flight and the rows are clipped afterwards, so the
  edges of each line are not distorted.
- Flights with no selected line are skipped. `--whole-flight` (in `make_gamman_input.py` and `inspect_spc.py`) turns the
  clipping off.

### Step 1: what `inspect_lines` makes

Folder `step_1_inspect_lines/`:

| Output | Content |
|---|---|
| `<date>/flight_X_line_Y/detail.png` | One figure per line with 6 panels (see below) |
| `lines_summary.csv` | One row per line: altitude, % above the limit, temperature, pressure, minimum live time, mean `Sk`, `Su`, `Sth` |
| `maps_points/map_K.png`, `map_U.png`, `map_Th.png` | Window counts, one point per sample |
| `maps_filled/map_K_filled.png`, ... | The same maps interpolated between the lines (60 m grid; the values between lines are interpolated, not measured) |
| `maps_points/map_above_threshold.png` | Points above the height limit |

The 6 panels of `detail.png`: height (`Sralt`, in metres, with the limit and the points above it in red),
temperature and pressure, live time (minimum 0.99), gain, window counts `Sk`, `Su`, `Sth`, and the mean
spectrum of the line.

The height limit is `radiometry.max_altitude_m` in `project.yaml` (the same one the M1 detail uses). The smoothing
windows are `radiometry.smooth_window_sralt` and `smooth_window_env` (5 s by default).

> **These are counts, not concentrations.** `Sk`, `Su` and `Sth` are window counts in cps. They have no
> altitude, radon or calibration correction yet, and they are integers of a few counts per second, so the maps
> look noisy. That is the data, not the interpolation. The first real K, eU and eTh maps come after GammAn.

### Step 2: what `inspect_spc` makes

Folder `step_2_inspect_flights/`:

| Output | Content |
|---|---|
| `<date>/flight_XXXXX_spc.png` | 7 panels: height in feet and in metres, pressure and temperature, live time, gain, total count rate `Srate`, window counts |
| `<date>/flight_XXXXX_smooth_qc.png` | Raw against smoothed height, pressure and temperature |
| `<date>/tables/` | The same data as CSV, to open in a spreadsheet (not for GammAn) |
| `maps_points/`, `maps_filled/` | Campaign maps: total count rate and the K, U, Th windows |
| `points_above_altitude.csv` | One row per flight: points on the selected lines and how many are above the limit |

The radar altimeter records feet: the 160 m limit is 525 ft.

### Step 3: the files for GammAn

Folder `step_3_gamman_input/<date>/flight_XXXXX/`. Both files have one row per second, the same rows (the selected
lines of the flight), the scalar fields of the SPC file and the 256 channels `ch000` to `ch255`.

| File | Height, pressure, temperature | Time label | Use |
|---|---|---|---|
| `SPC_decoded.csv` | as recorded | as recorded | Reference: what the instrument wrote, as numbers |
| `SPC_gamman_ready.csv` | **smoothed** | **corrected** so it never goes back | **Import this one into GammAn** |

Two things to know:

- **What is smoothed, and why.** Only `Sralt` (radar height), `Sbaro` (pressure) and `Stemp` (temperature), with a
  rolling median. GammAn uses them second by second, so a spike of the altimeter over rough terrain would pass
  straight into the concentrations. The median ignores isolated spikes and keeps the real trend. The spectrum and
  the counts are never smoothed.
- **The GPS time jump.** In every raw SPC file the time label jumps back 3 s once, while `M2clk` keeps advancing,
  so the same seconds appear twice (positions and counts are fine, only the label is wrong). At midnight the date
  is also added one or two rows late. `export_gamman.py` corrects the `DateTime` column of `SPC_gamman_ready.csv`.
  `SPC_decoded.csv` keeps the original values. Details in `docs/m03_gps_time_steps.md`.

> **Comparing with the specialist.** His `time` column has the same jumps (it was not corrected). Match the rows by
> position (`Sxgps`, `Sygps` against `lon`, `lat`, rounded to 6 decimals), not by `DateTime`.

### Output tree

```
m03_radiometry/
├── step_1_inspect_lines/        figures and maps of the selected lines
├── step_2_inspect_flights/      figures and maps of the raw data (to look at; nothing goes into GammAn)
│   ├── <date>/                  flight figures and tables/
│   ├── maps_points/  maps_filled/
│   └── points_above_altitude.csv
├── step_3_gamman_input/         what goes INTO GammAn
│   └── <date>/flight_XXXXX/     SPC_decoded.csv, SPC_gamman_ready.csv
├── step_4_gamman_output/        what comes OUT of GammAn (manual)
└── step_5_levelling/            levelled K, eU, eTh (pending)
```

---

## Step 4: GammAn (manual)

1. Import `SPC_gamman_ready.csv` into GammAn.
2. Energy calibration, FSA and radon correction (**9-sample** window).
3. Export to `runs/<campaign>/<run_name>/m03_radiometry/step_4_gamman_output/`.

FSA (full spectrum analysis) uses the whole 256-channel spectrum instead of three windows, which suits a small
crystal with few counts. The output is the ground concentration of K (%), eU (ppm) and eTh (ppm), with the
background, height, radon and temperature/pressure corrections already included.

---

## Step 5: levelling the GammAn output (Python, pending)

Nothing of this is written yet; the output will go to `step_5_levelling/`. It follows what the specialist did to his own data, in the same order:

| Step | What it does | In the specialist's delivery |
|---|---|---|
| 1. Despike | Removes isolated spikes with a short adaptive non-linear filter | `*_corr` becomes `*_corr_clean` (he notes that only uranium is affected) |
| 2. Tie-line levelling | One constant per line, so that production and tie lines agree at their crossings | `*_level` |
| 3. Micro-levelling | Removes the faint stripes along the lines | `*_final` |

- **Input:** the K, eU and eTh concentrations exported by GammAn into `step_4_gamman_output/`.
- **Output:** levelled K, eU and eTh per point, the input of the gridding (module 4: maps, ternary K-eTh-eU,
  ratios, dose rate).
- **Reuse:** the levelling and micro-levelling of the magnetic module (`src/m02_magnetics/`) work on a value per
  point along each line, so the same code can be tried here.
- **Testing before GammAn:** the specialist delivers his GammAn output (`*_corr`), so the step can be written and
  checked with it as input. His `*_corr_clean`, `*_level` and `*_final` are the reference to compare with, as was
  done in M2. His data and the analysis of each column are in
  `runs/<campaign>/reference_specialist/radiometrics/`.

---

## Reference

- Specialist report: `data/reference/Nisleg/Readme_Especialista_02.txt`
- Output columns: `data/reference/Nisleg/Radiometrics.ddf`
