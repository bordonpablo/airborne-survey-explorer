# Mongolia 2019 (Mandalgobi): results

Second campaign run through the pipeline. It shows that the same code, driven only by a different
`config/project.yaml` and survey file, works on another survey with a very different geometry.

- Area: Mandalgobi, central Mongolia (~105.37°E, 45.77°N), about 25 km by 6 km
- Production lines: E-W, **100 m** spacing (Nisleg: 250 m). Tie lines: N-S, about 2000 m
- Flights: April and May 2019, with repeated lines on different days
- Projection: WGS84 / UTM 48N (EPSG:32648)
- Processing run: `test_002 - matching specialist line selection`, the same lines the specialist used,
  so that the comparison is fair

**Interactive version:** the same process animated step by step, on a satellite basemap, at
<https://bordonpablo.github.io/airborne-survey-viewer/mandalgobi_2019/>.

## What is different from Nisleg

- **Repeated lines.** Some lines were flown on several days. A segment is identified by flight and line
  number, and the better one is chosen by the user after the quality control (`line_selection.csv`).
- **Tighter spacing.** With 100 m between lines, the gaps between lines are filled over a much
  shorter distance, and levelling and micro-levelling work with a 400 m cutoff.
- **Height.** The radar altitude varies a lot along each line (see the M0 figure) and only 6 of the
  79 selected lines pass the altitude test of the survey file.

The processing steps are the ones described in
[the Nisleg page](../Mongolia_2022_Nisleg/README.md#the-process-in-one-page); the figures below follow
one line, 10350 of flight 00388.

## M0: Data preparation

Sensors are joined by time, each point gets its line number, and the part outside the planned start
and end is flagged `line_valid = False` (grey). Nothing is deleted. Here the turn before the line
carries spikes in the compensated field, which stay out of the valid part.

![Untrimmed and trimmed line](figures/m0_line_trim.png)

## M1: Quality control

Share of each selected line outside the limits of the survey file. A line fails a metric when more than
20 % of its points are outside. Cross-track is almost always fine; altitude and ground speed fail on most
lines, which is information for the user rather than a verdict: the decision stays with
`line_selection.csv`.

![QC summary](figures/m1_qc_summary.png)

## M2: Magnetic corrections

The same chain as in Nisleg: diurnal, IGRF-13, heading, sensor average, levelling and
micro-levelling. On line 10350: the compensated field, the small daily correction, the smooth main
field that is removed, the residual after those steps, and the final anomaly.

![Correction chain](figures/m2_correction_chain.png)

## M4: Gridding and derived products

The final anomaly is interpolated onto a regular grid (minimum curvature) and the standard filters
are applied: reduction to the pole, analytic signal, horizontal gradient, vertical derivative and
tilt (what each one shows is explained in the
[Nisleg page](../Mongolia_2022_Nisleg/README.md#m4-gridding-and-derived-products)). With 100 m
between lines the cell is 25 m, about a quarter of the line spacing (Nisleg: 60 m for 250 m), and the
derivatives are smoothed with a 50 m low-pass. The stripes along the lines that remain after the
micro-levelling are amplified by the derivatives, most of all in the tilt.

![Gridded anomaly and derived products](figures/m4_products.png)

## Validation against the specialist

The same data were processed by a specialist and compared point by point at the same time stamp
(293,877 points; only the real-time compensated delivery). Left to right: ours, his, and the
difference on its own scale.

![Final anomaly, ours against the specialist's](figures/m2_final_vs_specialist.png)

**This comparison is not like for like.** His chain averages the two sensors before the heading
correction and then adds a *drape* step (the field is continued to an idealised surface to remove the
height differences between lines) that this pipeline does not have. His IGRF is also the model of 2013, not
of the flight dates, which leaves a constant of about 236 nT in his residual; it is subtracted before
comparing. The anomalies agree in shape; the differences are mostly the drape and the stripes along the lines.

![Difference by step](figures/m2_difference_by_step.png)

| Step | Mean (nT) | Std (nT) | 95 % of the points below (nT) |
|---|---|---|---|
| Input: compensated field | 0.00 | 0.98 | 1.82 |
| 3 Diurnal | +4.00 | 0.98 | 5.24 |
| 4 IGRF removal | -0.01 | 1.11 | 1.98 |
| Sensor average (his order, before heading) | -0.01 | 1.11 | 1.98 |
| 5 Heading (his includes the drape) | +1.25 | 4.01 | 7.84 |
| 7 Levelling (his includes the drape) | -0.46 | 5.96 | 12.34 |
| 8 Micro-levelling, final anomaly (his includes the drape) | -0.79 | 15.31 | 27.33 |

Up to the IGRF removal and the sensor average the two chains agree within about 1 nT. The +4 nT in the
diurnal step is only a difference in the reference level. From the heading step on, the two chains
contain different operations, so the growing difference cannot be read as an error of either one.
