"""
Module 2: Step 5: Heading correction.

After the onboard compensation system removes the bulk of the aircraft's magnetic
interference, a small residual remains that depends on the aircraft's heading relative
to Earth's field. This shows up as a systematic offset between lines flown in opposite
directions (E vs W for E-W surveys).

Method: empirical DC correction by heading direction
-----------------------------------------------------
The rigorous approach (Tolles-Lawson, 16-term model) requires a dedicated calibration
flight. When no such flight is available, an empirical correction is applied:

    1. Classify every survey line by its mean heading direction (E or W).
    2. For each line, compute the mean of Mag1_IGRF (the line DC level).
    3. Compare each line with the mean of its two neighbours, which fly the opposite
       way (lines sorted across the flight direction). Neighbouring lines see almost
       the same geology, so their difference E − W is the heading effect, even when
       there is a strong regional gradient. The estimate is the mean of these
       differences over all triplets.
       (The simple alternative, (mean of all E lines − mean of all W lines), is only
       used when there are no triplets: with a regional gradient and E and W lines
       not evenly spread over it, the geology leaks into that difference. In the
       Mandalgobi campaign it gave +4.6 nT where the neighbour estimate gives +0.5.)
    4. The heading bias is half the difference:
           bias = mean(E − W) / 2
    5. Apply a constant offset per direction:
           E lines: Mag1_IGRF_head = Mag1_IGRF − bias
           W lines: Mag1_IGRF_head = Mag1_IGRF + bias

Rationale: if two adjacent antiparallel lines fly over the same geology, their
field difference can only come from heading-dependent aircraft interference. The
factor of 1/2 comes from the fact that both lines are equally offset from the
true geological value but in opposite directions.

Each sensor is corrected with its own bias: the two sensors sit at different places on the
aircraft and can have different heading responses, so the bias is estimated separately
from the Mag1 and from the Mag2 line levels.

Limitations
-----------
- Assumes the mean geological signal is the same for E and W lines across the
  survey. This holds for dense, regular surveys but can introduce errors in areas
  with strong geological gradients.
- Only corrects the DC (mean) component of the heading effect. High-frequency
  heading noise (e.g. from banking) is not addressed here.
- Tie lines (N-S) are not used in this implementation but could improve the
  correction by providing independent crossover-based estimates.

Adds columns
------------
    Mag1_IGRF_head       : Mag1_IGRF after heading correction (nT)
    Mag2_IGRF_head       : Mag2_IGRF after heading correction (nT)
    Mag1_heading_bias_nT : the correction added to Mag1_IGRF at each sample (nT)
    Mag2_heading_bias_nT : the correction added to Mag2_IGRF at each sample (nT)
"""

import numpy as np
import pandas as pd


def _classify_heading(yaw: np.ndarray) -> str:
    """
    Classify the mean heading of a line as 'E', 'W', 'N', 'S', or 'ND'.

    Uses circular mean of Yaw angles.
    """
    rad = np.radians(yaw % 360)
    mean_angle = float(np.degrees(np.arctan2(
        np.nanmean(np.sin(rad)), np.nanmean(np.cos(rad))
    ))) % 360

    if 45 <= mean_angle < 135:
        return 'E'
    if 225 <= mean_angle < 315:
        return 'W'
    if mean_angle < 45 or mean_angle >= 315:
        return 'N'
    return 'S'


def estimate_heading_bias(
    df_all: pd.DataFrame,
    col: str = 'Mag1_IGRF',
) -> float:
    """
    Estimate the heading bias from all selected lines.

    Parameters
    ----------
    df_all : concatenated DataFrame of all selected line segments,
             must have columns: line_id, flight_id, Yaw, and col
    col    : magnetic column to use for DC-level estimation

    Returns
    -------
    bias : float
        Half the mean difference between E and W line DC levels (nT).
        Positive means E lines read higher than W lines.
    """
    if col not in df_all.columns or 'Yaw' not in df_all.columns:
        return 0.0

    means_e, means_w = [], []
    lines = []                                    # (position across the lines, direction, line mean)
    pos_col = 'Ygps' if 'Ygps' in df_all.columns else None

    for (fid, lid), seg in df_all.groupby(['flight_id', 'line_id']):
        seg_valid = seg.dropna(subset=['Yaw', col])
        if len(seg_valid) < 10:
            continue
        direction = _classify_heading(seg_valid['Yaw'].values)
        line_mean = float(seg_valid[col].mean())
        if direction == 'E':
            means_e.append(line_mean)
        elif direction == 'W':
            means_w.append(line_mean)
        if direction in ('E', 'W') and pos_col:
            lines.append((float(seg_valid[pos_col].mean()), direction, line_mean))

    if not means_e or not means_w:
        print(f"  [HEADING] Not enough E/W lines to estimate bias, correction skipped.")
        return 0.0

    mu_e = float(np.mean(means_e))
    mu_w = float(np.mean(means_w))
    bias_global = (mu_e - mu_w) / 2.0

    print(f"  [HEADING] E lines ({len(means_e)}): mean = {mu_e:.3f} nT")
    print(f"  [HEADING] W lines ({len(means_w)}): mean = {mu_w:.3f} nT")
    print(f"  [HEADING] Global estimate (μ_E − μ_W) / 2 = {bias_global:+.3f} nT")

    bias_nb = _neighbour_bias(lines)
    if bias_nb is None:
        print("  [HEADING] Not enough triplets of neighbouring lines: using the global estimate.")
        return bias_global

    print(f"  [HEADING] Neighbour estimate = {bias_nb:+.3f} nT  (used; the global estimate differs by "
          f"{bias_global - bias_nb:+.3f} nT, a large difference means regional geology leaks into it)")
    return bias_nb


def _neighbour_bias(lines: list[tuple[float, str, float]], max_gap_factor: float = 3.0):
    """
    Heading bias from each line compared with its two neighbours of opposite direction.

    Lines are sorted by position across the flight direction. A line and the mean of its two
    neighbours (which fly the opposite way) see almost the same geology, whatever the regional
    gradient, so their difference is the heading effect only:
        E line:  d = m(line) − mean(m(neighbours W))     →  E − W
        W line:  d = mean(m(neighbours E)) − m(line)     →  E − W
    bias = mean(d) / 2. Triplets whose neighbours are farther than max_gap_factor × the median
    line spacing are skipped (missing lines). Returns None if there is no valid triplet.

    lines : list of (position, direction 'E'/'W', line mean)
    """
    if len(lines) < 3:
        return None
    lines = sorted(lines)
    pos = np.array([p for p, _, _ in lines])
    max_gap = max_gap_factor * float(np.median(np.diff(pos)))
    d = []
    for i in range(1, len(lines) - 1):
        (p0, d0, m0), (p1, d1, m1), (p2, d2, m2) = lines[i - 1], lines[i], lines[i + 1]
        if d0 == d1 or d2 == d1 or p2 - p0 > 2 * max_gap:
            continue
        diff = m1 - (m0 + m2) / 2
        d.append(diff if d1 == 'E' else -diff)
    if not d:
        return None
    return float(np.mean(d)) / 2.0


def heading_summary(df_all: pd.DataFrame, biases: dict[str, float]) -> str:
    """
    Text table of the E and W line-mean levels before and after the heading
    correction, per sensor. The bias comes from neighbouring lines, so after the
    correction the global E and W means do not need to coincide: any remaining
    separation is the geology (E and W lines not evenly spread over a gradient),
    not the aircraft.

    Parameters
    ----------
    df_all : concatenated selected line segments (flight_id, line_id, Yaw, cols)
    biases : {'Mag1_IGRF': bias_nT, ...} as returned by estimate_heading_bias
    """
    lines = ["Heading correction summary (line-mean levels, nT)", ""]
    for col, bias in biases.items():
        if col not in df_all.columns or 'Yaw' not in df_all.columns:
            continue
        means = {'E': [], 'W': []}
        for _, seg in df_all.groupby(['flight_id', 'line_id']):
            seg = seg.dropna(subset=['Yaw', col])
            if len(seg) < 10:
                continue
            d = _classify_heading(seg['Yaw'].values)
            if d in means:
                means[d].append(float(seg[col].mean()))
        if not means['E'] or not means['W']:
            lines.append(f"{col}: not enough E/W lines")
            continue
        mu_e, mu_w = np.mean(means['E']), np.mean(means['W'])
        lines += [
            f"{col}  (bias = {bias:+.3f} nT; {len(means['E'])} E lines, {len(means['W'])} W lines)",
            f"  before: mean E = {mu_e:+.3f}   mean W = {mu_w:+.3f}   E−W = {mu_e - mu_w:+.3f}",
            f"  after : mean E = {mu_e - bias:+.3f}   mean W = {mu_w + bias:+.3f}   "
            f"E−W = {(mu_e - bias) - (mu_w + bias):+.3f}",
            "",
        ]
    return "\n".join(lines)


def apply_heading(
    df: pd.DataFrame,
    biases: dict[str, float],
) -> pd.DataFrame:
    """
    Apply the heading correction to one flight's DataFrame, each sensor with its own bias.

    Each sample is corrected based on the instantaneous Yaw:
        E heading → subtract bias
        W heading → add bias
        N/S       → no correction (tie lines or transitional headings)

    Parameters
    ----------
    df     : flight DataFrame with Yaw and the columns named in biases
    biases : heading bias in nT of each column, e.g. {'Mag1_IGRF': 0.6, 'Mag2_IGRF': 1.7}
             (from estimate_heading_bias). The output column is the same name with
             'IGRF' replaced by 'IGRF_head'.
    """
    df = df.copy()

    if 'Yaw' in df.columns:
        rad = np.radians(df['Yaw'].values % 360)
        mean_angle = np.degrees(np.arctan2(np.sin(rad), np.cos(rad))) % 360
        is_east = (mean_angle >= 45) & (mean_angle < 135)       # per-sample sign follows heading
        is_west = (mean_angle >= 225) & (mean_angle < 315)
    else:
        is_east = is_west = np.zeros(len(df), dtype=bool)

    for col, bias in biases.items():
        if col not in df.columns:
            continue
        correction = np.zeros(len(df))
        correction[is_east] = -bias
        correction[is_west] = +bias
        sensor = col.split('_')[0]                              # 'Mag1' or 'Mag2'
        df[f'{sensor}_heading_bias_nT'] = correction
        df[col.replace('IGRF', 'IGRF_head')] = df[col] + correction

    return df
