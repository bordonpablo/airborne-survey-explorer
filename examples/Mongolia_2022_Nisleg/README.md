# Mongolia 2022 (Nisleg): results

Reference campaign of the pipeline: a light aircraft flew magnetometers and a gamma spectrometer
over central Mongolia, and the pipeline turns the raw files into a corrected magnetic map.

- Area: central Mongolia (~107.57°E, 47.81°N)
- Production lines: E-W, 250 m spacing. Tie lines: N-S, 1500 m spacing
- Nominal altitude: 100 m above terrain
- Production flown: ~2263 km (of 2368 planned)
- Projection: WGS84 / UTM 48N (EPSG:32648)

**Interactive version:** the same process animated step by step, on a satellite basemap, at
<https://bordonpablo.github.io/airborne-survey-viewer/nisleg_2022/>.

## The process in one page

```
raw files ─> M0 preparation ─> M1 quality control ─> M2 magnetic corrections ─> M4 gridding and products
 (GGA, MAG,   sync by time,     pass / fail per line    diurnal, IGRF, heading,    regular grid, RTP,
  SPC, base)  line numbers,     (consultation only)     sensor average,            derivatives
              trim to the plan                          levelling, micro-levelling
```

Why the order matters: every module reads the output of the previous one, and the user decides
which lines go on (`line_selection.csv`), so a bad line never contaminates the corrections.

The figures follow one line, 10320 of flight 00443, through the modules.

## M0: Data preparation

The sensors write their own clocks, so they are joined **by time, never by position**. Each point
gets the number of the survey line it was flown on, and the part outside the planned start and end
(turns, navigation armed early or late) is flagged `line_valid = False`. Nothing is deleted.

M0 step 3 then draws every segment against the values of the survey file `TestSurveyNav.csv`:
radar altitude against `RadarMin`, `RadarMax` and `RadarHeight`, the distance to the planned line
against `CrossTrack`, ground speed against `GroundSpeedMin` and `GroundSpeedMax`, and the angle to
the planned line against `CrossAngle`, plus the attitude of the aircraft. This is the figure the
pipeline writes for line 10320 (`m00_preparation/step_3_inspect/`).

![M0 inspection of line 10320 against the survey file](figures/m0_inspect_line.png)

## M1: Quality control

Each selected line is checked against three limits of the survey file: altitude, cross-track and
ground speed. A line fails a metric when more than 20 % of its points are outside
(`qc.max_outside_pct`). It is only a report: the decision stays with the user. Line 10320 in
`m01_qc/step_1_scan/qc_report.csv`:

| Metric | Limit in TestSurveyNav.csv | Measured on line 10320 | Points outside | Result |
|---|---|---|---|---|
| Radar altitude | 82 to 101 m | mean 114.1 m | 69.6 % | fail |
| Cross-track | ±25 m | max 42.9 m | 13.3 % | pass |
| Ground speed | 110 to 130 km/h | mean 160.0 km/h | 100 % | fail |

With the limits exactly as written in the file, almost no line passes altitude and speed (0 and 1 of
the 101 selected lines; cross-track: 92). The file itself calls the speed limits placeholders.
That is why M1 reports and does not decide. The per-line detail of M1 (`m01_qc/step_2_detail/`) adds
what has no limit in the file: the magnetic noise of both sensors, and a check that the spectrometer
(SPC) and VLF channels are recording.

## M2: Magnetic corrections

The magnetometer reads the total field, which is mostly the Earth's main field. What the geologist
wants is the small anomaly made by the rocks, so the rest is taken away in steps:

1. **Diurnal:** the field also changes during the day. A base station on the ground records it, and
   the change is removed from the flight.
2. **IGRF:** the model of the Earth's main field (IGRF-13) is subtracted, leaving the residual.
3. **Heading:** the aircraft itself is slightly magnetic, so the reading depends on the direction flown.
4. **Sensor average:** the two magnetometers are combined.
5. **Levelling:** the crossings of production and tie lines must agree, so each line gets a constant shift.
6. **Micro-levelling:** removes the faint stripes along the lines that levelling leaves.

The first steps on line 10320: the large values of the total field, the small daily correction, the
smooth main field, and the anomaly that is left.

![Correction chain](figures/m2_correction_chain.png)

The whole survey after each step, one map per step (sensor 1 until the average). Each map has its
own colour range, the 2nd to 98th percentile of its values in real nT: the first two maps are the total
field (about 59 050 to 59 200 nT), from the IGRF step on the anomaly (about -98 to +32 nT). The arrows
of the colour bar mean that the few values beyond the range take the end colours. Above each map, the
size of the change made by that step: from the heading correction on, a few nT, so the maps look
alike at this scale.

![M2 maps, step by step](figures/m2_maps_by_step.png)

## M4: Gridding and derived products

The anomaly is known only along lines, so it is interpolated onto a regular grid of 60 m cells
(minimum curvature). From the grid, standard filters give maps that stress different things:
the **reduction to the pole** (RTP) puts each anomaly over its source, the **analytic signal** and the
**horizontal gradient** mark the edges of the bodies, the **vertical derivative** sharpens shallow
sources and the **tilt** gives weak and strong anomalies a similar contrast.

![Gridded anomaly and derived products](figures/m4_products.png)

## Validation against Oasis Montaj

The same data were processed by a specialist in Oasis Montaj. The two results are compared point by
point at the same time stamp (579,569 points), after taking away the constant +55 nT his residual
carries. Left to right in the map: ours, his, and the difference on its own scale.

![Final anomaly, ours against the specialist's](figures/m2_final_vs_specialist.png)

The two maps show the same anomalies. What differs is small and sits where expected: along the strong
NE-SW anomalies (levelling and micro-levelling can treat a narrow anomaly that crosses the lines
differently) and in faint stripes along the lines.

How much the two disagree after each step (mean is a constant offset, std is the point-to-point
disagreement):

![Difference by step](figures/m2_difference_by_step.png)

| Step | Mean (nT) | Std (nT) | 95 % of the points below (nT) |
|---|---|---|---|
| Input: compensated field | -0.01 | 1.19 | 0.19 |
| 3 Diurnal | -0.01 | 1.20 | 0.25 |
| 4 IGRF removal | +1.57 | 1.20 | 1.74 |
| 5 Heading | +1.60 | 1.21 | 1.89 |
| 6 Sensor average | +2.24 | 1.41 | 2.92 |
| 7 Levelling | +1.17 | 1.77 | 2.72 |
| 8 Micro-levelling (final anomaly) | +0.99 | 2.60 | 4.81 |

Up to the sensor average the two chains agree within about 1.2 nT, and the constant of about +1.6 nT
after the IGRF step comes from the two IGRF versions. The chains separate at levelling and
micro-levelling, where each program makes its own choices; the correlation of the final anomalies is
0.997.
