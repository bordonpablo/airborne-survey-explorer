# Module 1 — Quality Control

Checks **how the aircraft flew** each selected line against the thresholds in
`TestSurveyNav.csv` (altitude, distance off line, speed). Pass/fail uses only
these three flight metrics. The detail view also shows sensor values (magnetics,
radiometry, VLF) so you can inspect them, but they have no threshold and do not
affect pass/fail.

Prerequisite: `line_selection.csv` (Module 0, step 3).

## Workflow

1. Scan everything:

   ```powershell
   python -m src.m01_qc.run
   ```

   One day: `... run 22.04.2022`; one flight: `... run 22.04.2022 00427`.
   Prints a pass/fail table and saves `outputs/<campaign>/<run_name>/m01/qc_report.csv`.

2. Look closer at one line, or at all of them:

   ```powershell
   # one line (opens the figure window)
   python -m src.m01_qc.run 22.04.2022 00427 10010

   # ALL selected lines, one folder per line (no windows are opened)
   python -m src.m01_qc.run --detail
   python -m src.m01_qc.run 22.04.2022 --detail           # only one day
   python -m src.m01_qc.run 22.04.2022 00427 --detail     # only one flight
   ```

   Each line gets its own folder, `outputs/<campaign>/<run_name>/m01/<date>/flight_X_line_Y/`,
   with `detail.png` and `README.md`.

   The figure is a 7-panel snapshot: altitude (`Ralt` blue, `Lalt` purple, allowed band
   dashed orange/red, and a dotted black line at the radiometric height limit,
   `radiometry.max_altitude_m` in `project.yaml`, with the points above it in red and their
   count in the corner), Roll/Pitch, Yaw, Mag1/Mag2 (with spike count), Mag1D/Mag2D
   (4th-difference channels as recorded, with rms and max), SPC and VLF (red when a
   channel looks flat or missing). Informational only: it does not affect pass/fail.

   The `README.md` of each line (also printed on screen for a single line) explains
   what the Mag1/Mag2 spike count and the Mag1D/Mag2D rms and max mean, and whether this
   line's values look normal. The limits it uses are rules of thumb (see
   `detail_notes.py`), not `TestSurveyNav` thresholds.

3. Decide: set `selected = False` in `line_selection.csv` for lines that should
   not enter Module 2. A failed line that is the only flight for its `line_id`
   can be kept; note why.

## Pass/fail

| Flag | Data used | Passes when... | Threshold |
|---|---|---|---|
| `pass_altitude` | `Ralt` (in feet in the raw data, converted to m) | mean within `[RadarMin, RadarMax]` | 82.3 – 100.6 m |
| `pass_cross_track` | `Xgps`, `Ygps` | max deviation from planned line ≤ `CrossTrack` | 25 m |
| `pass_speed` | `Xgps`, `Ygps`, `M3clk` | mean within `[GroundSpeedMin, GroundSpeedMax]` | 110 – 130 km/h |
| `pass_all` | | all three pass | |

Thresholds come only from `TestSurveyNav.csv`, never from `project.yaml`.

M0's `turn_filter_m` is a different, looser check: it only decides whether a point
belongs to the line. `pass_cross_track` is the real tolerance, applied to the whole line.

## Outputs

| Path | Contents |
|---|---|
| `outputs/<campaign>/<run_name>/m01/qc_report.csv` (or `<date>_qc_report.csv` / `<date>_<flight>_qc_report.csv` for a narrower scan) | One row per line: `ralt_mean_m`, `cross_track_max_m`, `speed_mean_kmh`, and the 4 pass/fail flags |
| `outputs/<campaign>/<run_name>/m01/<date>/flight_X_line_Y/detail.png` | Detail snapshot from step 2 |
| `outputs/<campaign>/<run_name>/m01/<date>/flight_X_line_Y/README.md` | What the magnetic readouts mean and whether this line's values look normal |
