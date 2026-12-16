# Module 2: Magnetic corrections

Applies the chain of magnetic corrections to the selected survey lines. Starts from the
compensated field (`Mag1C` / `Mag2C`) delivered by M0 and ends in `Mag_Final`
(Residual Magnetic Anomaly).

Concepts, formulas and column names: [docs/m02_correction_chain.md](../../docs/m02_correction_chain.md).
Results and problems found in the campaign: [docs/findings_m02.md](../../docs/findings_m02.md).

`run.py` is the entry point: it reads `line_selection.csv` and runs the steps.

---

## The chain at a glance

| Step | Name | Script | Column it adds |
|---|---|---|---|
| 0 | Raw inspection | `inspect_raw.py` | none |
| 1 | GPS lag: estimate | `lag.py` | none |
| 2 | GPS lag: apply | `lag.py` | `lag_applied` |
| 3 | Diurnal correction | `diurnal.py`, `diurnal_report.py` | `Mag1_Diurnal`, `Mag2_Diurnal` |
| 4 | IGRF removal | `igrf.py` | `Mag1_IGRF`, `Mag2_IGRF` |
| 5 | Heading correction | `heading.py` | `Mag1_IGRF_head`, `Mag2_IGRF_head` |
| 6 | Sensor average | `average_sensors.py` | `Mag_IGRF_head` |
| 7 | Tie-line levelling | `levelling.py` | `Mag_IGRF_head_level` |
| 8 | Micro-levelling | `microlevelling.py` | `Mag_Final` |

Each step writes its own folder under `runs/<campaign>/<run_name>/m02_magnetics/` (see [Outputs](#outputs))
and, at the end of a run, the size of every correction is written to `impact/` (see
[Size of each correction](#size-of-each-correction)).

---

## Run

```powershell
python -m src.m02_magnetics.inspect_raw            # step 0, whole campaign
python -m src.m02_magnetics.inspect_raw 22.04.2022 00447 1001   # one line
python -m src.m02_magnetics.run                    # steps 1-8, whole campaign
python -m src.m02_magnetics.run --steps 3          # only one step (needs the previous ones done)
python -m src.m02_magnetics.run --steps 4,5,6,7,8  # from step 4 on
python -m src.m02_magnetics.run 22.04.2022 --steps 1,2   # one day only
python -m src.m02_magnetics.impact                 # only the size of each correction
```

Parameters come from `config/project.yaml` (`magnetics`, `campaign`).

---

## Step 0: Raw inspection

| | |
|---|---|
| Script | `inspect_raw.py` |
| Does | Draws the raw magnetic columns of each line and of the campaign. No correction. |
| Output | `step_00_inspection/`: per-line PNGs, campaign maps, GeoPackage |

---

## Step 1: GPS lag (estimate)

| | |
|---|---|
| Script | `lag.py` |
| Does | Measures how late the magnetometer reports each value, using lines flown in both directions |
| Reads | `Mag1C`, `Mag2C`, `Yaw`, positions |
| Output | `step_01_02_lag/`: `lag_summary.txt` (start here), `lag_report.json`, diagnosis plots |

The shifted values move the anomalies along the line. The result is one of:
`LAG_NEGLIGIBLE` (nothing changed), `LAG_SIGNIFICANT` (GPS positions shifted) or
`LAG_UNKNOWN` (no lines in both directions).

## Step 2: GPS lag (apply)

| | |
|---|---|
| Script | `lag.py` |
| Does | Applies the shift only if it is larger than the tolerance (`lag_tolerable_s`, a quarter of the line spacing) |
| Adds | `lag_applied` (True/False). No magnetic value changes. |
| Output | same folder as step 1 |

---

## Step 3: Diurnal correction

| | |
|---|---|
| Script | `diurnal.py`, `diurnal_report.py` |
| Does | Subtracts the daily variation of the field, measured at a base station on the ground |
| Reads | `Mag1C`, `Mag2C`, base station files (`Tagesgang*`) |
| Adds | `BaseMag`, `Diurnal`, `Mag1_Diurnal`, `Mag2_Diurnal`, `utc_s` |
| Output | `step_03_diurnal/`: `diurnal_summary.txt` (start here), base-station plot and table, correction-vs-time plot, maps before and after |
| Oasis Montaj | Process > Diurnal > Apply Base Station Correction |

- `BaseMag`: field measured by the base station at that instant (nT).
- `Diurnal`: correction to add = reference - `BaseMag`.
- `Mag1_Diurnal` / `Mag2_Diurnal`: `Mag1C` / `Mag2C` + `Diurnal`.
- `utc_s`: UTC time of the sample (seconds since 1970-01-01).

Settings in `project.yaml`:
- `diurnal_reference_nT`: fixed reference level of the correction. Use the mean of the base station readings of the campaign.
- `base_station_use`: `raw` or `filtered` (moving average of `base_filter_window_s`) curve to subtract.
- `base_station_dir` (optional, relative to `raw_data_path`): folder that holds all the base station files.
  If empty or missing, they are searched in the whole raw data folder. Files are matched to each flight by
  absolute UTC time, never by day folder. A file without a date in its header takes the date of its name.
- `base_station_supplement`: table of readings that fills flights with no recording of their own (readings in red in `diurnal_base_station.png`).

---

## Step 4: IGRF removal

| | |
|---|---|
| Script | `igrf.py` |
| Does | Subtracts the main field of the model named in `igrf_model` at each sample's position, GPS height and date |
| Reads | `Mag1_Diurnal`, `Mag2_Diurnal` |
| Adds | `IGRF`, `Mag1_IGRF`, `Mag2_IGRF` |
| Output | `step_04_igrf/`: map, GeoPackage, per-line statistics |
| Oasis Montaj | Process > IGRF > Remove IGRF |

- `IGRF`: main field of the model at the sample (nT).
- `Mag1_IGRF` / `Mag2_IGRF`: `Mag1_Diurnal` / `Mag2_Diurnal` - `IGRF`, the residual anomaly.

---

## Step 5: Heading correction

| | |
|---|---|
| Script | `heading.py` |
| Does | Removes the effect of the flight direction, one bias per sensor, estimated from the data (no calibration flight) |
| Reads | `Mag1_IGRF`, `Mag2_IGRF`, `Yaw` |
| Adds | `Mag1_IGRF_head`, `Mag2_IGRF_head`, `Mag1_heading_bias_nT`, `Mag2_heading_bias_nT` |
| Output | `step_05_heading/`: `heading_summary.txt`, map, GeoPackage, per-line statistics |

How it works: each line is classified E or W by its mean `Yaw`. The bias of each sensor is
`(mean_E - mean_W) / 2`, subtracted on E samples and added on W samples. N-S lines are not corrected.
It assumes the geology is the same on average for E and W lines.
---

## Step 6: Sensor average

| | |
|---|---|
| Script | `average_sensors.py` |
| Does | Combines the two magnetometers into one |
| Reads | `Mag1_IGRF_head`, `Mag2_IGRF_head` |
| Adds | `Mag_IGRF_head`, `sensor_used` |
| Output | `step_06_average/`: map, GeoPackage |

`Mag_IGRF_head` is the mean of both sensors, or only the quieter one if the other is clearly noisier
(more than twice the noise, measured with the fourth difference). `sensor_used` records the choice per flight.

The rule is optional and set in `config/project.yaml`, key `magnetics.sensor_average` (default `auto`):

| Value | Result |
|---|---|
| `auto` | mean of both, or only the quieter sensor if the other has more than twice its noise |
| `always` | mean of both sensors in every flight |
| `mag1` / `mag2` | that sensor only |

To change it, edit the key and re-run from this step (it also needs steps 7 and 8, which depend on it):
`python -m src.m02_magnetics.run --steps 6,7,8`.

---

## Step 7: Tie-line levelling

| | |
|---|---|
| Script | `levelling.py` |
| Does | Adjusts each production line by a constant so that production and tie lines agree at their crossings |
| Reads | `Mag_IGRF_head`, tie lines (N-S) |
| Adds | `Mag_IGRF_head_level`, `level_offset_nT` |
| Output | `step_07_levelling/`: map, GeoPackage |

It needs the tie lines. Where they are missing, the line stays unlevelled.

---

## Step 8: Micro-levelling

| | |
|---|---|
| Script | `microlevelling.py` |
| Does | Removes the line-parallel stripes left after levelling |
| Reads | `Mag_IGRF_head_level`, `line_spacing_m` |
| Adds | `Mag_Final` (the residual magnetic anomaly) |
| Output | `step_08_microlevelling/`: map, GeoPackage. Also the consolidated `campaign_m02.gpkg` and campaign map |

Each production line is compared with its two neighbours. The difference is limited to +-k robust sigmas
(`magnetics.microlevel_clip_sigma` in `project.yaml`, default 3, 0 = off), smoothed along the line
(cutoff 4 x `line_spacing_m`) and subtracted. The limit keeps real geology, which is larger than its
neighbours, from being removed as stripes. Tie lines are not changed.

---

## Size of each correction

Every step turns one column into the next, so the change it makes is `output - input` (nT). At the end of
each run, `impact/` records how large each change is, step by step, so you can see which corrections move
the data by tens of nT and which by a fraction of a nT. It is the same table that
[`reference_specialist`](../reference_specialist/README.md) writes for the specialist's delivery, so the two
can be compared step by step.

| File in `impact/` | What it is |
|---|---|
| `README.md` | The table in plain language: mean, spread and order of magnitude of each step |
| `impact_magnitudes.csv` / `.png` | The same table as data and as a chart |
| `impact_diff_maps.png` | One map per step of where it acts |
| `impact_profile.png` | The change of each step along one production line |

The IGRF removal subtracts the regional field (~58 000 nT), so only its spatial variation is drawn in the
maps and profile. Steps 1-2 change no magnetic value and are not in the table. A step that has not been run
is left out.

---

## Outputs

| Path | Contents |
|---|---|
| `runs/<campaign>/<run_name>/m02_magnetics/step_00_inspection/` | Step 0: per-line PNGs, campaign maps, GeoPackage |
| `.../step_01_02_lag/` | Steps 1-2: `lag_summary.txt` (start here), `lag_report.json`, diagnosis plots |
| `.../step_03_diurnal/` | Step 3: `diurnal_summary.txt` (start here), base station plot and table, correction plot, maps |
| `.../step_<NN>_<name>/` | Steps 4-8: one GeoPackage and one map each |
| `.../impact/` | Size of each correction (see above) |
| `.../data/<date>/flight_XXXXX_m02.parquet` | Per-flight data, columns added step by step |
| `.../**/README.md` | Written in every output folder: what each file or plot is, and notes |

Steps 1-2 and 3 write a `*_summary.txt` in plain language: read that first. Steps 4-8 write a map and a
GeoPackage; their `README.md` explains how to read them.

---

## Re-running

Steps 1-2 rebuild the per-flight parquet from M0 and erase the columns of steps 3-8, so after them run
everything again. Steps 3-8 overwrite their own columns but not the later ones: after repeating a step,
repeat the steps that follow. Output folders are not emptied; files with the same name are overwritten, so
you only need to delete a folder to remove stale files.
