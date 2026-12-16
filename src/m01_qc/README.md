# Module 1: Quality Control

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

The limits come only from `TestSurveyNav.csv` (they change from survey to survey).
For each line and each metric, the percentage of points outside the limits is computed:

| Flag | Data used | A point is "out" when... |
|---|---|---|
| `pass_altitude` | `Ralt` (feet in the raw data, converted to m) | outside `[RadarMin, RadarMax]` |
| `pass_cross_track` | `Xgps`, `Ygps` | farther than `CrossTrack` from the planned line |
| `pass_speed` | `Xgps`, `Ygps`, `M3clk` | outside `[GroundSpeedMin, GroundSpeedMax]` |
| `pass_all` | | all three flags pass |

A flag passes when **at most `qc.max_outside_pct` % of the points are out**
(`project.yaml`, default 20 %). It is permissive on purpose: a few bad points (a GPS
spike, the start of the line) do not reject a line. Example: with 20 %, a line with 1 %
of points too high passes altitude; one with 25 % of points off the line fails cross-track.

- `qc_report.csv` has `pct_outside_altitude`, `pct_outside_cross_track` and
  `pct_outside_speed` (these decide the flags), plus `ralt_mean_m`, `cross_track_max_m`
  and `speed_mean_kmh` as information only.
- If a metric cannot be computed (e.g. `Ralt` missing) its flag is empty and `pass_all`
  uses the other two.
- `pass_all = True` does not mean every point is inside: check the detail figure
  (step 2) before deciding `selected`.

M0's `turn_filter_m` is a different, looser check: it only decides whether a point
belongs to the line.

## Flying height (informative, not part of pass/fail)

Two heights describe how the aircraft flew:

- **Ground clearance**: distance to the ground below (radar, `Ralt`). Nominally constant. This is what
  `pass_altitude` checks.
- **Flying height**: altitude above sea level (dGPS, `Zdgps`). It follows the terrain, so it changes by
  hundreds of metres over a survey.

The flying height matters for magnetics because the field changes with height. Where two lines cross
(or where two neighbouring lines are compared) they measure the same ground point only if they flew at the
same height. If the heights differ by `dh`, the readings differ by about `dh x (vertical gradient of the
anomaly field)`. The gradient is local: close to zero over a quiet field, large over strong anomalies (the
regional gradient of the main field is already handled by the IGRF removal, which is evaluated at the
height of each point). Tie-line levelling (M2, step 7) cannot tell this difference from a line offset.

`run.py` (summary mode) computes from the selected segments, without changing any data:

| Column of `qc_report.csv` | Meaning |
|---|---|
| `flying_height_mean_m`, `flying_height_std_m` | mean and variation of the flying height along the line |
| `height_diff_neighbours_m` | mean absolute height difference to the neighbouring production lines at the same easting |
| `height_diff_crossings_mean_m`, `height_diff_crossings_max_m` | absolute height difference at the crossings of the line with the tie lines |

`height_crossings.csv` lists every crossing (position, the two lines, the height of each, the difference) and
`height_map.png` shows flying height, ground clearance and the height difference at the crossings.
The crossing is the intersection of the straight lines fitted to both segments; each height is the mean of the
samples within 50 m. GPS dropouts (impossible heights) are discarded before computing. See
`src/m01_qc/flying_height.py`.

## Outputs

| Path | Contents |
|---|---|
| `runs/<campaign>/<run_name>/m01_qc/step_1_scan/qc_report.csv` (or `<date>_qc_report.csv` / `<date>_<flight>_qc_report.csv` for a narrower scan) | One row per line: `ralt_mean_m`, `cross_track_max_m`, `speed_mean_kmh`, `pct_outside_altitude`, `pct_outside_cross_track`, `pct_outside_speed`, and the 4 pass/fail flags, plus the flying-height columns (informative) |
| `runs/<campaign>/<run_name>/m01_qc/step_1_scan/height_crossings.csv`, `height_map.png` (same prefix rule as the report) | Flying-height crossings and the three-panel map |
| `runs/<campaign>/<run_name>/m01_qc/step_2_detail/<date>/flight_X_line_Y/detail.png` | Detail snapshot from step 2 |
| `runs/<campaign>/<run_name>/m01_qc/step_2_detail/<date>/flight_X_line_Y/README.md` | What the magnetic readouts mean and whether this line's values look normal |
