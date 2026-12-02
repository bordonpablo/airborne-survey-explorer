"""
Module 1 — README written next to every detail figure.

For one line it explains what the magnetic readouts of the detail figure mean
(Mag1/Mag2 spike count, Mag1D/Mag2D 4th difference with rms and max) and says whether
this line's values look acceptable.

The limits below are INFORMATIVE rules of thumb, not TestSurveyNav thresholds and not
pass/fail: they were set from the spread of Mag1D/Mag2D over the lines of the Mongolia
Nisleg 2022 and Mandalgobi 2019 campaigns (typical rms 0.05-0.15 nT, maxima below ~1 nT).
Edit the constants if a campaign needs other limits.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from src.m00_preparation.read_survey_nav import RALT_TO_M
from src.m01_qc.viz import _spike_mask

D4_RMS_NORMAL_NT = 0.15    # rms up to this: normal sensor noise
D4_RMS_HIGH_NT   = 0.50    # rms above this: high noise, look at the line
D4_MAX_NORMAL_NT = 1.50    # largest excursion up to this: no isolated jumps


def line_noise_summary(seg: pd.DataFrame) -> dict:
    """
    Spike count of Mag1 and rms / max|.| of Mag1D and Mag2D for one segment.

    A spike is a Mag1 point more than 100 nT away from the 21-sample rolling median.
    The 4th difference removes the slow (geological) part of the signal and leaves the
    point-to-point noise: rms is the typical noise of the line, max|.| the largest jump.
    """
    seg = seg.sort_values('M3clk').dropna(subset=['Xgps', 'Ygps'])
    out = {'n_points': len(seg)}
    if 'Mag1' in seg.columns:
        out['mag1_spikes'] = int(_spike_mask(seg['Mag1'].values).sum())
    for col in ('Mag1D', 'Mag2D'):
        if col in seg.columns and seg[col].notna().any():
            v = seg[col].values.astype(float)
            out[f'{col}_rms'] = float(np.sqrt(np.nanmean(v ** 2)))
            out[f'{col}_max'] = float(np.nanmax(np.abs(v)))
    return out


def _rms_verdict(rms: float) -> str:
    if rms <= D4_RMS_NORMAL_NT:
        return 'normal'
    if rms <= D4_RMS_HIGH_NT:
        return 'elevated'
    return 'HIGH - check this sensor on the line'


def _max_verdict(mx: float) -> str:
    return 'normal' if mx <= D4_MAX_NORMAL_NT else 'isolated jumps - check where they are'


def write_detail_readme(
    seg: pd.DataFrame,
    flight_id: str,
    line_id: int,
    out_path: Path,
    alt_limit_m: float | None = None,
) -> str:
    """Write the README for one detail figure to out_path and return its text."""
    s = line_noise_summary(seg)
    rows = []

    if alt_limit_m is not None and 'Ralt' in seg.columns:
        ralt_m = seg['Ralt'].values * RALT_TO_M
        n_over = int((ralt_m > alt_limit_m).sum())
        n_tot  = int(np.isfinite(ralt_m).sum())
        rows.append(
            f"| Points above {alt_limit_m:.0f} m (Ralt) | {n_over} of {n_tot} "
            f"({100 * n_over / max(n_tot, 1):.1f} %) | "
            f"{'none' if n_over == 0 else 'flown higher than the radiometric height limit - red dots in the figure'} |"
        )

    if 'mag1_spikes' in s:
        n = s['mag1_spikes']
        rows.append(f"| Mag1 spikes | {n} | {'normal' if n == 0 else 'review - see the red dots in the figure'} |")
    for col in ('Mag1D', 'Mag2D'):
        if f'{col}_rms' in s:
            rows.append(f"| {col} rms (nT) | {s[f'{col}_rms']:.2f} | {_rms_verdict(s[f'{col}_rms'])} |")
            rows.append(f"| {col} max abs (nT) | {s[f'{col}_max']:.2f} | {_max_verdict(s[f'{col}_max'])} |")

    text = f"""# M1 detail - flight {flight_id}, line {line_id}

Informative only: nothing here affects pass/fail or `line_selection.csv`.

## What the readouts mean

- **Points above the radiometric height limit**: how many valid points of the line have a radar
  altitude (`Ralt`) above `radiometry.max_altitude_m` in `project.yaml`. They are the red dots in
  the altitude panel. The points stay in the data; the count only tells how much of the line was
  flown higher than that limit. Gamma-ray counts weaken with height, so those points are the
  ones to look at before trusting the radiometry.

- **Mag1 / Mag2**: total field of each magnetometer (nT) along the line.
- **Mag1 spikes**: number of Mag1 points that are more than 100 nT away from a 21-sample
  (about 2 s) rolling median. They are drawn as red dots. It only catches gross jumps
  (corrupt samples, strong interference), not small noise. Mag2 is not counted.
- **Mag1D / Mag2D**: 4th difference of each sensor, as recorded by the system. It removes the
  slow part of the signal (the geology) and keeps the point-to-point noise, so a clean sensor
  stays close to zero.
  - **rms**: typical noise of the whole line.
  - **max abs**: largest single excursion. A high max with a low rms means one or a few jumps;
    a high rms means constant noise.

## This line

| Readout | Value | Reading |
|---|---|---|
{chr(10).join(rows)}

## Criterion used for "Reading"

Rules of thumb, not standards and not TestSurveyNav thresholds (they come from the spread of
Mag1D/Mag2D over the Nisleg 2022 and Mandalgobi 2019 lines):

| Readout | Normal | Look at it |
|---|---|---|
| Mag1 spikes | 0 | 1 or more |
| Mag1D / Mag2D rms | up to {D4_RMS_NORMAL_NT} nT | {D4_RMS_NORMAL_NT}-{D4_RMS_HIGH_NT} nT elevated; above {D4_RMS_HIGH_NT} nT high |
| Mag1D / Mag2D max abs | up to {D4_MAX_NORMAL_NT} nT | above {D4_MAX_NORMAL_NT} nT |

If only one sensor is high (for example Mag2D) while the other is normal, that sensor is the
problem, not the line. Module 2 averages both magnetometers, so check this before using the line.
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding='utf-8')
    return text
