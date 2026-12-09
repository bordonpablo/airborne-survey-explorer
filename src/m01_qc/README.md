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

| Flag | Data used | Counts a point as "out" when... | Limits (`TestSurveyNav.csv`) |
|---|---|---|---|
| `pass_altitude` | `Ralt` (in feet in the raw data, converted to m) | outside `[RadarMin, RadarMax]` | 82.3 – 100.6 m |
| `pass_cross_track` | `Xgps`, `Ygps` | farther than `CrossTrack` from the planned line | 25 m |
| `pass_speed` | `Xgps`, `Ygps`, `M3clk` | outside `[GroundSpeedMin, GroundSpeedMax]` | 110 – 130 km/h |
| `pass_all` | | | all three pass |

A flag passes when the share of "out" points is **at most** `qc.max_outside_pct`
(`project.yaml`, default 20 %).

The limits come only from `TestSurveyNav.csv`, never from `project.yaml`. What
`project.yaml` holds is only the **tolerated share of points** outside them.

### How the verdict is decided

The criterion is the **percentage of the line's points that fall outside the limits**
(only `line_valid = True` points):

    pct_outside = 100 * (points outside the limits) / (points with a valid value)
    pass        = pct_outside <= qc.max_outside_pct

It is evaluated separately for altitude, cross-track and speed. It is deliberately
permissive: a few bad points (a GPS spike, a short climb, the start of the line) do
not reject a line; it fails a metric only when **more than `max_outside_pct` % of its
points** are out. Example with the default 20 %, line of 6000 points:

| Line | Points out | `pass_...` |
|---|---|---|
| Altitude, 100 points at 200 m, the rest inside the band | 1.7 % | `True` |
| Altitude, half the points at 70 m, half at 120 m (mean 95 m) | 100 % | `False` |
| Cross-track, one 10-point excursion to 60 m | 0.2 % | `True` |
| Cross-track, 25 % of the points at 60 m | 25 % | `False` |

Notes:

- Change the tolerance in `project.yaml` (`qc.max_outside_pct`). `0` means no point may
  be out; `100` never fails a line.
- The same share applies to the three metrics. If a metric cannot be computed (`Ralt`
  missing, speed not computable) its flags are empty and `pass_all` is decided with
  the remaining ones.
- `qc_report.csv` keeps `ralt_mean_m`, `cross_track_max_m` and `speed_mean_kmh` as
  information, and adds `pct_outside_altitude`, `pct_outside_cross_track` and
  `pct_outside_speed`. Only the `pct_outside_*` columns decide the flags.
- `pass_all = True` does not mean every point is inside: it means no metric exceeded
  the tolerated share. Use the detail figure (step 2) to look inside a line before
  deciding `selected`.

M0's `turn_filter_m` is a different, looser check: it only decides whether a point
belongs to the line. The QC limits above are the real flight-quality tolerance.

## Outputs

| Path | Contents |
|---|---|
| `runs/<campaign>/<run_name>/m01_qc/step_1_scan/qc_report.csv` (or `<date>_qc_report.csv` / `<date>_<flight>_qc_report.csv` for a narrower scan) | One row per line: `ralt_mean_m`, `cross_track_max_m`, `speed_mean_kmh`, `pct_outside_altitude`, `pct_outside_cross_track`, `pct_outside_speed`, and the 4 pass/fail flags |
| `runs/<campaign>/<run_name>/m01_qc/step_2_detail/<date>/flight_X_line_Y/detail.png` | Detail snapshot from step 2 |
| `runs/<campaign>/<run_name>/m01_qc/step_2_detail/<date>/flight_X_line_Y/README.md` | What the magnetic readouts mean and whether this line's values look normal |
