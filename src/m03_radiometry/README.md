# Module 3: Radiometric processing

Gamma-ray spectrometry (Medusa, 4.3 L CsI). Python prepares the input, GammAn does the spectral processing
(full spectrum analysis), Python levels the output.

```
SPC (256 ch) ──> steps 1-2: inspect ──> step 3: GammAn input ──> step 4: GammAn ──> step 5: level
                 (Python)               (Python)                 (manual)           (Python, pending)
```

| Step | Run folder (`runs/<campaign>/<run_name>/m03_radiometry/`) | Tool | Content | Status |
|---|---|---|---|---|
| 1 | `step_1_inspect_lines/` | Python | Figures and window-count maps of the selected lines | done |
| 2 | `step_2_inspect_flights/` | Python | Raw-data figures per flight and campaign | done |
| 3 | `step_3_gamman_input/` | Python | Clip to selected lines, smooth environment channels, write GammAn CSV | done |
| 4 | `step_4_gamman_output/` | GammAn | Energy calibration, FSA, radon, height, P/T; K %, eU ppm, eTh ppm | manual, not run |
| 5 | `step_5_levelling/` | Python | Despike, tie-line levelling, micro-levelling | pending |

Slide version of this flow (Spanish, with figures): `docs/presentaciones/flujo_radiometria.html`.

## Steps 1 to 3 (Python)

| Step | Command | Scripts |
|---|---|---|
| 1 | `python -m src.m03_radiometry.inspect_lines [date flight line]` | `inspect_lines.py` |
| 2 | `python -m src.m03_radiometry.inspect_spc [date flight] [--maps-only]` | `inspect_spc.py`, `altitude_report.py` |
| 3 | `python -m src.m03_radiometry.make_gamman_input [date flight] [--whole-flight]` | `read_spc.py`, `smooth_env.py`, `line_clip.py`, `export_gamman.py` |

`PROJECT_CONFIG=config/project_mandalgobi.yaml` selects another campaign without editing `config/project.yaml`.

Parameters (`radiometry` in the config): `max_altitude_m` (informative height limit, 160 m = 525 ft of `Sralt`),
`smooth_window_sralt` and `smooth_window_env` (rolling median, 5 s by default).

### Input selection

- Rows of lines with `selected = True` in `line_selection.csv` and `line_valid = True` (M0). Take-off, transits,
  turns and the parts of a line outside A-B are dropped. Flights with no selected line are skipped.
- SPC rows are joined to the M0 result by `M2clk`, never by position.
- Smoothing runs on the whole flight, clipping afterwards, so line edges are not distorted.

### Step 1 and 2 outputs

| Output | Content |
|---|---|
| `step_1.../<date>/flight_X_line_Y/detail.png` | Height, T and P, live time, gain, `Sk`/`Su`/`Sth`, mean spectrum |
| `step_1.../lines_summary.csv` | Per line: height, % above limit, T, P, min live time, mean `Sk`, `Su`, `Sth` |
| `step_1.../maps_points/`, `maps_filled/` | K, U, Th window counts (cps) per point and interpolated (60 m grid) |
| `step_2.../<date>/flight_X_spc.png`, `flight_X_smooth_qc.png` | Raw flight data; raw vs smoothed height, P, T |
| `step_2.../points_above_altitude.csv` | Per flight: points on selected lines and above the limit |

The maps are window counts, not concentrations: no height, radon or calibration correction yet.

### Step 3 output

`step_3_gamman_input/<date>/flight_XXXXX/`, one row per second, scalar SPC fields plus `ch000` to `ch255`:

| File | `Sralt`, `Sbaro`, `Stemp` | `DateTime` | Use |
|---|---|---|---|
| `SPC_decoded.csv` | as recorded | as recorded | Reference |
| `SPC_gamman_ready.csv` | rolling median | corrected | **GammAn input** |

- Only `Sralt`, `Sbaro`, `Stemp` are smoothed (GammAn uses them second by second). Spectrum and counts are not.
- `Sralt` is in feet (as the altimeter records it). `SPC_gamman_ready.csv` adds `Sralt_m`, the same smoothed
  value in metres: use it as the elevation column in GammAn, which works in metres. `SPC_decoded.csv` has no
  `Sralt_m`.
- The raw SPC time label steps back 3 s once per file while `M2clk` keeps advancing, and the date is added one or
  two rows late at midnight. `export_gamman.py` corrects `DateTime` in `SPC_gamman_ready.csv`.
  See `docs/m03_gps_time_steps.md`.
- The specialist's `time` column has the same jumps. Match his rows by position (`Sxgps`, `Sygps` against
  `lon`, `lat`, 6 decimals), not by `DateTime`.

## Step 4: GammAn (manual)

Operating guide with the exact settings: `docs/m03_guia_gamman.md` (Spanish, local only: `docs/` is not in git).

1. Import `SPC_gamman_ready.csv`.
2. Energy calibration, FSA, radon correction (9-sample window).
3. Export to `step_4_gamman_output/`.

Output: ground concentration of K (%), eU (ppm), eTh (ppm), with background, height, radon and P/T corrections
included.

## Step 5: levelling (Python, pending)

Follows the specialist's sequence. Output goes to `step_5_levelling/` and feeds module 4.

| Stage | Action | Specialist's column |
|---|---|---|
| Despike | Short adaptive non-linear filter | `*_corr` to `*_corr_clean` (only uranium changes) |
| Tie-line levelling | One constant per line | `*_level` |
| Micro-levelling | Removes stripes along the lines | `*_final` |

- Input: GammAn concentrations. The levelling code of `src/m02_magnetics/` is a candidate to reuse.
- Test input before GammAn: the specialist's `*_corr`; reference: his `*_corr_clean`, `*_level`, `*_final`.
  His data are in `runs/<campaign>/reference_specialist/`.

## Reference

- Specialist report: `data/reference/Nisleg/Readme_Especialista_02.txt`
- Output columns: `data/reference/Nisleg/Radiometrics.ddf`
