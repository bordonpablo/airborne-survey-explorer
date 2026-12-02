# Module 1 — Quality Control

Checks **how the aircraft flew** each selected line against the thresholds in
`TestSurveyNav.csv` (altitude, distance off line, speed). Pass/fail uses only
these three flight metrics. The detail view also shows sensor values (magnetics,
radiometry, VLF) so you can inspect them, but they have no threshold and do not
affect pass/fail.

Prerequisite: `line_selection.csv` (Module 0, step 4).

## Workflow

1. Scan everything:

   ```powershell
   python -m src.m01_qc.run
   ```

   One day: `... run 22.04.2022`; one flight: `... run 22.04.2022 00427`.
   Prints a pass/fail table and saves `runs/<campaign>/<run_name>/m01_qc/step_1_scan/qc_report.csv`.

2. Inspect graphically, in detail per line. From general to particular:

   ```powershell
   python -m src.m01_qc.run --detail                      # all selected lines
   python -m src.m01_qc.run 22.04.2022 --detail           # one day
   python -m src.m01_qc.run 22.04.2022 00427 --detail     # one flight
   python -m src.m01_qc.run 22.04.2022 00427 10010        # one line (also opens the window)
   ```

   Each line gets its own folder,
   `runs/<campaign>/<run_name>/m01_qc/step_2_detail/<date>/flight_X_line_Y/`, with:

   - `detail.png`, 7 panels (informational only, no pass/fail):
     - Altitude: `Ralt` (blue), `Lalt` (purple), allowed band (dashed orange/red), radiometric
       height limit (dotted black) with the points above it in red
     - Roll / Pitch
     - Yaw
     - Mag1 / Mag2, with spike count
     - Mag1D / Mag2D, with rms and max
     - SPC and VLF (red when a channel looks flat or missing)
   - `README.md`, short: this line's values and whether they look normal.

   What the readouts mean (limits are rules of thumb, not `TestSurveyNav` thresholds):

   - **Mag1 spikes**: Mag1 points more than 100 nT away from a 21-sample median. Normal: 0.
   - **Mag1D / Mag2D**: 4th difference, the point-to-point noise of each magnetometer
     (geology removed).
     - **rms**: typical noise of the line. Normal up to 0.15 nT, high above 0.5 nT.
     - **max**: largest single jump. Normal up to 1.5 nT.
   - **Points above the height limit**: points with `Ralt` above `radiometry.max_altitude_m`
     (`project.yaml`). Gamma counts weaken with height, so check these
     before trusting the radiometry.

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
| `runs/<campaign>/<run_name>/m01_qc/step_1_scan/qc_report.csv` (or `<date>_qc_report.csv` / `<date>_<flight>_qc_report.csv` for a narrower scan) | One row per line: `ralt_mean_m`, `cross_track_max_m`, `speed_mean_kmh`, and the 4 pass/fail flags |
| `runs/<campaign>/<run_name>/m01_qc/step_2_detail/<date>/flight_X_line_Y/detail.png` | Detail snapshot from step 2 |
| `runs/<campaign>/<run_name>/m01_qc/step_2_detail/<date>/flight_X_line_Y/README.md` | What the magnetic readouts mean and whether this line's values look normal |
