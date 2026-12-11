# Mongolia 2022 (Nisleg): results

Reference campaign of the pipeline.

- Area: central Mongolia (~107.57°E, 47.81°N)
- Production lines: E-W, 250 m spacing. Tie lines: N-S, 1500 m spacing
- Nominal altitude: 100 m above terrain
- Production flown: ~2263 km (of 2368 planned)
- Projection: WGS84 / UTM 48N (EPSG:32648)

## Results

The same line is followed through the modules: line 10320 of flight 00443.

### M0: Data preparation

Line 10320 before and after trimming. Points that are too far from the planned line (turns,
Wayp armed early or late) or outside the planned start and end are flagged
`line_valid = False` (grey); the data are never deleted. Radar altitude and the compensated
magnetic field are shown as examples of the variables carried along.

![Untrimmed and trimmed line](figures/m0_line_trim.png)

### M1: Quality control

Share of each selected line outside the `TestSurveyNav.csv` limits for altitude, cross-track
and ground speed. A line fails a metric when more than 20 % of its points are outside.

![QC summary](figures/m1_qc_summary.png)

### M2: Magnetic corrections

Correction chain on line 10320: compensated field, diurnal correction, IGRF-13 field and the
result after diurnal, IGRF, heading and sensor average.

![Correction chain](figures/m2_correction_chain.png)

More products (levelled and micro-levelled anomaly, K / eU / eTh, ternary map) are added as
the modules are run.

## Validation against Oasis Montaj

The same data were processed in Oasis Montaj and compared with the output of this pipeline.

| Step | Comparison | Result |
|---|---|---|
| _to add_ | _to add_ | _to add_ |
