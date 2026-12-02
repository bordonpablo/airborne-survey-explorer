"""
Module 1 — short README written next to every detail figure.

It lists this line's values (Mag1 spikes, Mag1D/Mag2D rms and max, points above the
radiometric height limit) with a reading (normal / review) and a one-line overall result.
What each readout means is explained once, in src/m01_qc/README.md.

The limits below are INFORMATIVE rules of thumb, not TestSurveyNav thresholds and not
pass/fail: they are typical noise levels of the Mag1D/Mag2D channels (rms 0.05-0.15 nT,
maxima below ~1 nT). Edit the constants if a survey needs other limits.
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


def _rms_reading(rms: float) -> tuple[bool, str]:
    if rms <= D4_RMS_NORMAL_NT:
        return True, 'normal'
    if rms <= D4_RMS_HIGH_NT:
        return False, 'elevated'
    return False, 'HIGH'


def write_detail_readme(
    seg: pd.DataFrame,
    flight_id: str,
    line_id: int,
    out_path: Path,
    alt_limit_m: float | None = None,
) -> str:
    """Write the short README for one detail figure to out_path and return its text."""
    s = line_noise_summary(seg)
    rows, review = [], []

    def add(label: str, value: str, ok: bool, reading: str) -> None:
        rows.append(f"| {label} | {value} | {reading} |")
        if not ok:
            review.append(label)

    if alt_limit_m is not None and 'Ralt' in seg.columns:
        ralt_m = seg['Ralt'].values * RALT_TO_M
        n_over = int((ralt_m > alt_limit_m).sum())
        n_tot  = int(np.isfinite(ralt_m).sum())
        add(f"Points above {alt_limit_m:.0f} m", f"{n_over} of {n_tot} ({100 * n_over / max(n_tot, 1):.1f} %)",
            n_over == 0, 'none' if n_over == 0 else 'review (red dots)')

    if 'mag1_spikes' in s:
        n = s['mag1_spikes']
        add('Mag1 spikes', str(n), n == 0, 'normal' if n == 0 else 'review (red dots)')

    for col in ('Mag1D', 'Mag2D'):
        if f'{col}_rms' in s:
            ok, reading = _rms_reading(s[f'{col}_rms'])
            add(f'{col} rms (nT)', f"{s[f'{col}_rms']:.2f}", ok, reading)
            mx_ok = s[f'{col}_max'] <= D4_MAX_NORMAL_NT
            add(f'{col} max (nT)', f"{s[f'{col}_max']:.2f}", mx_ok, 'normal' if mx_ok else 'jumps')

    overall = 'All readouts normal.' if not review else 'Review: ' + ', '.join(review) + '.'
    footer = ''
    if alt_limit_m is not None:
        footer = f"\nRadiometric height limit: {alt_limit_m:.0f} m (`radiometry.max_altitude_m` in `project.yaml`).\n"

    text = (
        f"# M1 detail - flight {flight_id}, line {line_id}\n\n"
        "| Readout | Value | Reading |\n|---|---|---|\n"
        + "\n".join(rows)
        + f"\n\n**{overall}**\n{footer}\n"
        "Informative only. What each readout means and its limits: see the M1 README.\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding='utf-8')
    return text
