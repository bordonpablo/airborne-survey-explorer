# Module 0 — Data Preparation

Reads raw files for each flight (MAG, GGA, SPC), synchronises sensors by timestamp,
clips each survey line to its planned extent, and saves the result as a Parquet file.
Also provides tools for visual verification in QGIS and for building the line selection
table that feeds into M1.

## Scripts

| Script | Role |
|---|---|
| `prepare.py` | **Main entry point.** Processes one or all flights. |
| `export_qgis.py` | **Visual verification.** Generates a GeoPackage for QGIS. |
| `build_line_selection.py` | **M0 → M1 bridge.** Builds `line_selection.csv` from processed parquets. |
| `export_selected.py` | **Deliverable export.** GeoPackage, CSV and Oasis Montaj-ready XYZ for the selected lines. |
| `inspect_segment.py` | **Segment inspection.** Plots altitude, magnetics and attitude for a flight or line. |
| `read_mag.py` | Internal — parses MAG files (~10 Hz, magnetometer + attitude) |
| `read_gga.py` | Internal — parses GGA files (~10 Hz, differential GPS) |
| `read_spc.py` | Internal — parses SPC files (~1 Hz, spectrometer) |
| `read_tagesgang.py` | Internal — parses magnetic base station files |
| `read_survey_nav.py` | Internal — reads `TestSurveyNav.csv` (planned lines) |
| `sync_sensors.py` | Internal — synchronises sensors with `merge_asof`, clips to planned line extents |

---

## Configuration

The active campaign, the processing run and every parameter are defined in
`config/project.yaml`. The values below are examples; adapt them to your survey:

```yaml
campaign:
  name: "My_Campaign"                 # one folder per campaign in runs/
  run_name: "test_001"                # processing variant; a new run_name = a separate set of results
  raw_data_path: "data/raw/My_Campaign/raw_folder"
  survey_nav_path: "data/raw/My_Campaign/raw_folder/TestSurveyNav.csv"   # planned lines + QC thresholds
  start_date: "2022-04-24"
  center_area: [107.57, 47.81]        # lon, lat
  projection: "EPSG:32648"            # fallback only: the zone is read from TestSurveyNav.csv (UTMZone)

survey_design:                        # parameters from the flight plan (survey geometry)
  line_spacing_m: 250                 # production line spacing (used by M2)
  tieline_spacing_m: 1500
  line_direction_deg: 90              # 90 = E-W

magnetics:
  diurnal_reference_nT: 59150         # fixed base value of the diurnal correction (nT)
  base_station_use: "raw"             # base station curve the correction uses: "raw" or "filtered"
  base_filter_window_s: 30            # moving-average window (s) of the filtered curve
  igrf_model: "IGRF-13"
  base_station_supplement: "data/reference/Nisleg/base_station_supplement.csv"   # base readings for periods without a Tagesgang

radiometry:
  max_altitude_m: 160                 # informative: M1 detail counts the points flown above this height

gridding:
  cell_size_m: 60
  method: "minimum_curvature"

line_editing:                         # manual, independent of TestSurveyNav's CrossTrack (M1 QC)
  turn_filter_m: 600                  # max lateral distance (m) from the planned line for a point
                                      # to stay 'line_valid' (see "turn_filter_m" below)
  # turn_filter_overrides:            # optional: a different value for specific flights
  #   "04.05.2022/00456": 600         # "<day folder>/<flight>": metres (null = no filter for that flight)
  # line_id_overrides:                # optional: fix a wrong Wayp label (see "line_id_overrides" below)
  #   "04.05.2022/00456": {10690: 10670}   # in this flight, rows labelled 10690 are really line 10670
```

### `line_id_overrides`

The `line_id` of each point comes from `Wayp`, written by the aircraft's navigation system.
Sometimes that system is left shifted by some lines, so a well flown pass carries the name of
another line. The label decides which planned line a point is compared with, so a wrong label
makes the pass look hundreds of metres off, and `turn_filter_m` discards it: the line is lost.

`line_id_overrides` renames labels per flight, **before** the turn filter:

```yaml
line_editing:
  line_id_overrides:
    "<day folder>/<flight>": {<label in the data>: <real line>}
```

- Check it first: measure the pass against the plan. The pass is at a few metres from the
  real line and hundreds of metres from the labelled one.
- All the renames of a flight use the original labels, so two labels can be swapped.
- `prepare` prints `Label correction: line_id A -> B (N rows)` for each rename, and warns if a key
  matches no flight when the whole campaign is processed.
- It changes the parquet of that flight: run `prepare` again for it, then `build_line_selection`.
- A pass you do not need (for example a duplicate of a line another flight covers well) can be
  left unrenamed: with the turn filter it ends with no valid points and is not in the selection.

### `turn_filter_m`

It is the only parameter of Module 0 that you set by hand. It looks at each point that has a
`line_id` and measures how far it is, sideways, from the **planned line** of that same
`line_id` (the A→B segment read from `TestSurveyNav.csv`). Points farther than `turn_filter_m`
become `line_valid = False`. Nothing is deleted.

- It removes points that carry a `line_id` but are clearly not on the line: Wayp switched on
  too early or too late (for example near the airport), or the approach to the line.
- It needs the survey plan: a line that is not in `TestSurveyNav.csv` is skipped.
- It is a trade-off. Too small and it cuts real stretches of a line that drifted; too large and
  it lets approach points through. With lines closer than the value, it cannot tell a point of
  one line from its neighbour.
- It is **not** the quality limit. `CrossTrack` in `TestSurveyNav.csv` (M1) is the tolerance of
  the flight and does not change data.

**Different value for some flights.** `turn_filter_m` applies to every flight, so one flight that
needs another value goes in `turn_filter_overrides`, with the key `"<day folder>/<flight>"`:

```yaml
line_editing:
  turn_filter_m: 500
  turn_filter_overrides:
    "04.05.2022/00456": 600
```

- Every other flight keeps `turn_filter_m`. The override only changes the flights it names.
- An exception for a flight you are not processing is ignored, and so is one for a flight that
  `line_selection.csv` does not select.
- When you process the whole campaign, an exception that matches no flight prints a warning
  (usually a typo in the day or the flight number). With a single day or flight it does not.
- The value is applied in `prepare`: after changing an exception, run `prepare` again for that
  flight. The snapshot `config.yaml` of the run records the exception.

More detail and the reasoning: `docs/m00_edicion_lineas.md` (sections 3 and 4).

---

## Execution

### Step 1 — Prepare flights

Process the entire active campaign (all days and all flights):

```powershell
python -m src.m00_preparation.prepare
```

Process a single day:

```powershell
python -m src.m00_preparation.prepare 22.04.2022
```

Process a single flight from a specific day:

```powershell
python -m src.m00_preparation.prepare 22.04.2022 00427
```

The date argument must match the folder name exactly (format `DD.MM.YYYY`).
The flight ID is the 5-digit number from the corresponding MAG file
(e.g. `MAG00427.txt` → `00427`).

For each processed flight the script:
1. Reads MAG, GGA and SPC files
2. Synchronises the three sensors onto the GGA time axis (`merge_asof`)
2b. Corrects wrong line labels, if `line_editing.line_id_overrides` names this flight
3. Clips each survey line to its planned A→B extent. It only looks *along* the line:
   a point is kept if its position falls between the start (A) and the end (B).
   Points outside that range are flagged `line_valid = False`.
4. Flags as `line_valid = False` the points that are too far to the *side* of the planned
   line. This happens when Wayp was switched on too early or too late, for example near
   the airport. Step 3 cannot catch these: a point far to the side can still fall between
   A and B along the line. The maximum distance is `line_editing.turn_filter_m` in
   `project.yaml`. It is looser than `CrossTrack` (M1): it only removes clearly wrong
   points, the fine quality check is done in M1. If `turn_filter_m` is empty, this step
   is skipped.
5. Saves to `runs/<campaign>/<run_name>/m00_preparation/step_1_prepare/<date>/flight_XXXXX_prepared.parquet`

A snapshot of the active `project.yaml` is saved to `runs/<campaign>/<run_name>/config.yaml`
at the start of each run so that results are always reproducible.

### Step 2 — Verify in QGIS

```powershell
python -m src.m00_preparation.export_qgis                    # all processed days
python -m src.m00_preparation.export_qgis 22.04.2022         # one day
python -m src.m00_preparation.export_qgis 22.04.2022 00447   # one flight
```

Output paths depend on the scope:
- All days: `runs/<campaign>/<run_name>/m00_preparation/step_2_qgis/<campaign>.gpkg`
- Single day: `runs/<campaign>/<run_name>/m00_preparation/step_2_qgis/<date>/<date>.gpkg`
- Single flight: `runs/<campaign>/<run_name>/m00_preparation/step_2_qgis/<date>/<flight_id>.gpkg`

Each file contains four layers:
- `survey_plan` — planned lines from TestSurveyNav.csv (campaign UTM zone, `campaign.projection` in `project.yaml`)
- `flight_tracks` — all GPS positions point by point, complete flight (WGS84)
- `line_points` — valid on-line points only (`line_valid = True`), point by point (WGS84)
- `flight_lines` — each `(flight_id, line_id)` segment as a LineString, valid rows only (WGS84)

Next to each `.gpkg` (full and `_light`) the script writes a QGIS project (`.qgs`) with the
layers already loaded: double-click the `.qgs` instead of adding layers by hand. The project
opens in the campaign UTM zone (read from `TestSurveyNav.csv`), zoomed on the flown area, with
the layers grouped by day and flight:

```
survey_plan                  <- once, shared by all days
<date>                       <- one group per flight day
    flight <flight_id>       <- one subgroup per flight
        flight_lines, line_points, flight_tracks
```

The day/flight layers are filters over the same `.gpkg` (no copy of the data). The `.qgs` and
the `.gpkg` must stay in the same folder. Set `WRITE_QGS = False` in `export_qgis.py` to skip the project.
At opening `survey_plan` and `line_points` (the valid points) are ticked, each flight in its own
colour (consecutive flights never share one), over a Google Hybrid base map (`BASEMAP_URL` in
`export_qgis.py`). `flight_lines` and `flight_tracks` (all GPS points, heavy) start unticked: tick
`flight_tracks` to compare the valid points against all GPS points and see the effect of the turn filter.

The point layers only carry a few data columns (`Mag1`, `Mag2`, `Ralt`, `Sk`, `Su`, `Sth`).
The other magnetic columns the aircraft delivers (`Mag1C`, `Mag2C`, `MagL`, `MagLC`,
`Mag1D`, `Mag2D`) are in the parquet and in `export_selected`; see
`docs/m02_correction_chain.md` ("Where to see these columns").

### Step 3 — Inspect a segment (optional)

Before committing to a selection, check whether each line was actually flown the
way it was planned:

```powershell
python -m src.m00_preparation.inspect_segment                           # the whole campaign
python -m src.m00_preparation.inspect_segment 22.04.2022                # every flight prepared for that day
python -m src.m00_preparation.inspect_segment 22.04.2022 00427          # all lines of one flight
python -m src.m00_preparation.inspect_segment 22.04.2022 00427 10010    # one specific line
```

Prints a summary table (n_points, mean altitude, altitude std) and saves one PNG
per line with six panels, all flight-plan compliance — nothing about sensor signal
quality, that's Module 1's job once a line is selected:

1. Radar altitude vs `RadarHeight`/`RadarMin`/`RadarMax`
2. Cross-track deviation vs `CrossTrack`, with sign: 0 = on the planned line, + = right and − = left of the direction flown
3. Ground speed vs `GroundSpeedMin`/`GroundSpeedMax`
4. Cross-angle deviation vs `CrossAngle`
5. Roll / Pitch
6. Yaw

All four thresholds in panels 1-4 are read live from the header of
`TestSurveyNav.csv` (`survey_nav_path`). They are global: one value per campaign,
the same for every line. Radar heights are stored in feet and converted to metres.
If a key is missing from the header, a built-in default is used silently. Nothing
here comes from `config/project.yaml`. The title shows the
flight heading (arrow + compass point + bearing) so it's clear which direction
that pass was flown. No interactive window opens — figures are only saved to
`runs/<campaign>/<run_name>/m00_preparation/step_3_inspect/<date>/`, separate from the
`.gpkg` files that step 2 (`export_qgis.py`) saves under `step_2_qgis/`.

### Step 4 — Build line selection (M0 → M1 bridge)

After inspecting flights in QGIS and/or with `inspect_segment`, run:

```powershell
python -m src.m00_preparation.build_line_selection                     # all flights
python -m src.m00_preparation.build_line_selection 22.04.2022          # one day
python -m src.m00_preparation.build_line_selection 22.04.2022 00447    # one flight
```

This scans the prepared parquets and writes (or updates):
`runs/<campaign>/<run_name>/m00_preparation/step_4_line_selection/line_selection.csv`

| Column | Description |
|---|---|
| `line_id` | Survey line number |
| `flight_id` | Which flight covers this line |
| `date` | Flight date folder |
| `n_valid_points` | Valid on-line points in this segment |
| `selected` | `True` = enters M1; `False` = skip |

When the same `line_id` was flown in multiple flights, the script auto-selects
the one with the most valid points. **Edit `selected` manually** in the CSV to
override any automatic choice. Re-running the script after adding new flights
preserves existing manual edits.

### Step 5 — Export selected lines (optional)

Exports the `selected=True` rows to `runs/<campaign>/<run_name>/m00_preparation/step_5_export/`:
a GeoPackage with its QGIS project (`.qgs`, open this one: one group per flight day, each with
`selected_points` ticked (one colour per flight) and `selected_lines` unticked, over the same base map; the day layers are filters over the same
`.gpkg`, not copies, so you can tick or untick whole days to review them), a CSV, and a native Geosoft `.xyz` for Oasis Montaj
(`Data > Import > XYZ`, no wizard: `/` channel header, `LINE <id>` tags, `*` for missing).
In the `.xyz` the date becomes the number `flight_date` (YYYYMMDD) and text columns are
dropped, because Montaj reads every channel as numeric. The binary `.gdb` is not written:
it needs Oasis Montaj and `geosoft.gxpy` on the same machine.

```powershell
python -m src.m00_preparation.export_selected              # everything
python -m src.m00_preparation.export_selected production   # line_id 1xxxx only
python -m src.m00_preparation.export_selected tielines      # line_id 3xxxx only
```

Each type goes to its own subfolder (`step_5_export/all/`, `step_5_export/production/`,
`step_5_export/tielines/`), so the three exports never mix or overwrite each other. The
filtered ones also keep a filename suffix (`..._production.gpkg`, `..._tielines.gpkg`, ...).

### Mixing flights from different run_names (manual)

Everything resolves paths from a single `run_name` — no built-in way to pull
one flight's parquet from a different run. Workaround: generate it under a
throwaway `run_name`, copy the parquet over manually, and leave a note in that
run folder saying which flight/parameter it came from.

### Viewing a parquet without QGIS

```powershell
python -c "import pandas as pd; df = pd.read_parquet('runs/<campaign>/<run_name>/m00_preparation/step_1_prepare/22.04.2022/flight_00447_prepared.parquet'); print(df.shape); print(df.head(10))"
```

The **Parquet Explorer** extension in VS Code can also browse `.parquet` files directly.

---

## What matters and what is temporary

**Important (used by the next modules):**
- `m00_preparation/step_1_prepare/<date>/flight_XXXXX_prepared.parquet` — the processed data.
- `step_4_line_selection/line_selection.csv` — which line of which flight enters M1.
- `config.yaml` — snapshot of the settings used.

**Temporary, for visualisation only (nothing reads them):**
- `step_2_qgis/` (`export_qgis`): `<date>.gpkg` and `<date>_light.gpkg` — to check in QGIS.
- `step_3_inspect/*.png` (`inspect_segment`) — to check how each line was flown.
- `step_5_export/` (`export_selected`) — copy for Oasis Montaj or QGIS.

The temporary files can be regenerated from the parquets and `line_selection.csv`.

## Outputs

| Path | Contents | Script |
|---|---|---|
| `runs/<campaign>/<run_name>/config.yaml` | Config snapshot for reproducibility | `prepare.py` |
| `runs/<campaign>/<run_name>/m00_preparation/step_1_prepare/<date>/flight_XXXXX_prepared.parquet` | Synchronised DataFrame, one per flight | `prepare.py` |
| `runs/<campaign>/<run_name>/m00_preparation/step_4_line_selection/line_selection.csv` | Line selection table — input for M1 | `build_line_selection.py` |
| `runs/<campaign>/<run_name>/m00_preparation/step_2_qgis/[<date>/]<scope>.gpkg` | GeoPackage for QGIS verification | `export_qgis.py` |
| `runs/<campaign>/<run_name>/m00_preparation/step_3_inspect/<date>/flight_X_line_Y.png` | Sensor profile plots per line | `inspect_segment.py` |
| `runs/<campaign>/<run_name>/m00_preparation/step_5_export/<all|production|tielines>/<campaign>_selected[_<type>].{gpkg,csv,xyz}` | Selected-lines deliverables (GIS, CSV, Oasis Montaj) | `export_selected.py` |
