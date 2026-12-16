"""
Module 2: Step 8: Micro-levelling (decorrugation).

After tie-line levelling, short-wavelength line-parallel stripes often remain.
These are caused by small heading-dependent effects that vary rapidly along the
flight line and cannot be captured by a single DC offset per line. They appear
as a washboard or corrugation pattern on the final map.

Micro-levelling removes them by estimating and subtracting the corrugation
component of each line.

Algorithm
---------
The corrugation is the part of the signal that correlates with the survey line
direction but not with the across-line trend:

    1. For each production line, take the difference to its two neighbours
       (N and S in latitude), interpolated at the same longitude x:
           d_i(x) = Mag_IGRF_head_level_i(x) - mean( neighbour_{i-1}(x), neighbour_{i+1}(x) )

    2. Limit d_i to +-k sigma (non-linear filter). sigma is a robust estimate
       (1.4826 x MAD) of d over the whole survey. A real geological anomaly is
       larger than its two neighbours, so it shows up in d as a large value; the
       limit keeps it from being taken as a stripe (decorrugation, Minty 1991).

    3. Smooth the limited difference along the line:
           corrugation_i(x) = moving_average( clip(d_i, +-k sigma), window=W )
       where W = cutoff_wavelength / sample_spacing.

    4. Remove the corrugation from the original data:
           Mag_Final = Mag_IGRF_head_level - corrugation_i(x)

Parameters
----------
cutoff_wavelength_m : low-pass cutoff along the line (default = 4 x line_spacing).
    Controls what counts as "corrugation" vs "geology":
    - Too short -> geological features removed as corrugation
    - Too long  -> corrugation not fully suppressed
    Typical values: 3-5 x line_spacing. Comes from project.yaml (line_spacing_m).
clip_sigma : k of step 2 (default 3, project.yaml: magnetics.microlevel_clip_sigma).
    0 or None turns the limit off (plain neighbour difference: it removes real
    geology). The best k depends on the survey (see docs/findings_m02.md, Step 8).

Limitation
----------
Only the two immediate neighbors are used for the across-line trend. Lines at
the survey edges (northernmost and southernmost) only have one neighbor and
receive a less constrained correction. The eastern-edge issue from missing tie
lines (see levelling.py) may leave some residual artefacts that micro-levelling
can attenuate but not fully remove.

Adds column
-----------
    Mag_Final : Residual Magnetic Anomaly after all corrections (nT)
"""

import numpy as np
import pandas as pd

from src.m02_magnetics.levelling import _classify_heading


def _moving_average(x: np.ndarray, window: int) -> np.ndarray:
    """Centered moving average; edge effects handled by padding."""
    if window < 2:
        return x.copy()
    pad = window // 2
    padded = np.pad(x.astype(float), pad, mode='edge')
    kernel = np.ones(window) / window
    smooth = np.convolve(padded, kernel, mode='valid')
    return smooth[:len(x)]


def _sample_spacing_m(lons: np.ndarray, lats: np.ndarray) -> float:
    """Estimate median sample spacing in metres from lon/lat arrays."""
    dlat = np.diff(np.radians(lats))
    dlon = np.diff(np.radians(lons))
    lat_mid = np.radians(lats[:-1])
    d = 6_371_000.0 * np.sqrt(dlat**2 + (np.cos(lat_mid) * dlon)**2)
    return float(np.median(d[d > 0])) if len(d) > 0 else 10.0


def apply_microlevelling(
    df_all: pd.DataFrame,
    line_spacing_m: float,
    cutoff_wavelength_m: float | None = None,
    col: str = 'Mag_IGRF_head_level',
    clip_sigma: float | None = 3.0,
) -> pd.DataFrame:
    """
    Apply micro-levelling to all production lines and return a DataFrame
    with the new column Mag_Final added.

    Must be called with ALL production lines concatenated, the across-line
    trend requires neighboring lines to be present. Tie lines (N-S, classified by
    heading as in the levelling step) may be present in df_all: they are NOT
    micro-levelled and are not used as neighbours; they keep their levelled value
    (Mag_Final = col). A tie line has no E-W neighbour sequence and its corrugation
    cannot be estimated this way.

    Parameters
    ----------
    df_all              : concatenated DataFrame of all selected line segments
    line_spacing_m      : nominal line spacing (from project.yaml)
    cutoff_wavelength_m : along-line low-pass cutoff (default = 4 × line_spacing_m)
    col                 : input column (default: Mag_IGRF_head_level)
    clip_sigma          : limit of the difference to the neighbours, in robust sigmas (0/None: no limit)
    """
    if cutoff_wavelength_m is None:
        cutoff_wavelength_m = 4.0 * line_spacing_m

    df_all = df_all.copy()
    df_all['Mag_Final'] = np.nan

    if col not in df_all.columns:
        print(f"  [MICROLEV] Column '{col}' not found, skipping.")
        return df_all

    # Production (E-W) lines only: tie lines are left as they are and never act as neighbours
    if 'Yaw' in df_all.columns:
        direction = {key: _classify_heading(seg['Yaw'])
                     for key, seg in df_all.groupby(['flight_id', 'line_id'])}
    else:
        print("  [MICROLEV] No Yaw column: every line is treated as a production line.")
        direction = {}
    is_production = lambda key: direction.get(key, 'EW') == 'EW'

    # ── Step 1: values of each production line, sorted along the line ─────────
    line_info: dict[tuple, dict] = {}

    for (fid, lid), seg in df_all.groupby(['flight_id', 'line_id']):
        if not is_production((fid, lid)):
            continue
        seg_s = seg.dropna(subset=['Xgps', 'Ygps', col]).sort_values('Xgps')
        if len(seg_s) < 5:
            continue
        line_info[(fid, lid)] = {
            'lons':    seg_s['Xgps'].values,
            'vals':    seg_s[col].values,
            'lat_med': float(seg_s['Ygps'].median()),
            'spacing': _sample_spacing_m(seg_s['Xgps'].values, seg_s['Ygps'].values),
            'idx':     seg_s.index,
        }

    if not line_info:
        print("  [MICROLEV] No valid lines, skipping.")
        return df_all

    # Sort lines by latitude (N→S)
    sorted_keys = sorted(line_info.keys(), key=lambda k: line_info[k]['lat_med'])
    print(f"  [MICROLEV] Lines processed  : {len(sorted_keys)}")
    print(f"  [MICROLEV] Cutoff wavelength: {cutoff_wavelength_m:.0f} m")

    # ── Step 2: difference to the two neighbours (raw, before any limit) ──────
    diffs: dict[tuple, np.ndarray] = {}
    n_neighbours: dict[tuple, int] = {}
    for i, key in enumerate(sorted_keys):
        info = line_info[key]
        neighbours = [line_info[sorted_keys[j]] for j in (i - 1, i + 1) if 0 <= j < len(sorted_keys)]
        n_neighbours[key] = len(neighbours)
        if not neighbours:
            diffs[key] = np.zeros(len(info['lons']))
            continue
        across = np.array([np.interp(info['lons'], nb['lons'], nb['vals'],
                                     left=nb['vals'][0], right=nb['vals'][-1])
                           for nb in neighbours])
        diffs[key] = info['vals'] - across.mean(axis=0)

    # Robust sigma of the difference over the whole survey (lines with both neighbours)
    tol = None
    if clip_sigma:
        pool = [diffs[k] for k in sorted_keys if n_neighbours[k] == 2] or list(diffs.values())
        pool = np.concatenate(pool)
        sigma = 1.4826 * float(np.median(np.abs(pool - np.median(pool))))
        tol = clip_sigma * sigma
        print(f"  [MICROLEV] Difference limit : +-{clip_sigma:g} sigma = +-{tol:.2f} nT (robust sigma {sigma:.2f} nT)")
    else:
        print("  [MICROLEV] Difference limit : off")

    # ── Step 3 & 4: limit, smooth along the line, remove ──────────────────────
    for key in sorted_keys:
        info = line_info[key]
        d = np.clip(diffs[key], -tol, tol) if tol is not None else diffs[key]
        window = max(3, int(round(cutoff_wavelength_m / info['spacing'])))
        corrugation = _moving_average(d, window)
        df_all.loc[info['idx'], 'Mag_Final'] = info['vals'] - corrugation

    # Tie lines keep their levelled value
    is_tie = np.array([not is_production(k) for k in zip(df_all['flight_id'], df_all['line_id'])])
    if is_tie.any():
        df_all.loc[is_tie, 'Mag_Final'] = df_all.loc[is_tie, col]
        print(f"  [MICROLEV] Tie lines left unchanged: {sum(1 for v in direction.values() if v != 'EW')}")

    n_valid = df_all['Mag_Final'].notna().sum()
    rms_corr = float(np.sqrt(np.nanmean(
        (df_all['Mag_Final'] - df_all[col]).dropna()**2
    ))) if col in df_all.columns else 0.0
    print(f"  [MICROLEV] Valid samples    : {n_valid:,}")
    print(f"  [MICROLEV] RMS corrugation  : {rms_corr:.4f} nT")

    return df_all
