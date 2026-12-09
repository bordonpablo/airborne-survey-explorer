"""
Module 1 — QC metric computations.

Only the 3 metrics that TestSurveyNav.csv actually defines a threshold for are
computed: altitude, cross-track deviation, and ground speed. No thresholds are
ever read from project.yaml.

Computed values (informative):
    ralt_mean_m         mean radar altitude
    cross_track_max_m   max perpendicular distance from planned line
    speed_mean_kmh      mean ground speed

Share of points outside the limits (decides pass/fail):
    pct_outside_altitude     % of points with Ralt outside [RadarMin, RadarMax]
    pct_outside_cross_track  % of points farther than CrossTrack from the planned line
    pct_outside_speed        % of points outside [GroundSpeedMin, GroundSpeedMax]

Pass/fail flags (limits from TestSurveyNav; tolerated share from project.yaml):
    pass_altitude       pct_outside_altitude    <= qc.max_outside_pct
    pass_cross_track    pct_outside_cross_track <= qc.max_outside_pct
    pass_speed          pct_outside_speed       <= qc.max_outside_pct
    pass_all            all three above
"""

import numpy as np
import pandas as pd
from pathlib import Path
from pyproj import Transformer

from src.m00_preparation.read_survey_nav import RALT_TO_M


def _cross_track_signed_m(df: pd.DataFrame, A: np.ndarray, unit: np.ndarray,
                          transformer: Transformer) -> np.ndarray:
    """
    Signed perpendicular distance (m) from the planned A→B axis for each GPS point.

    0 is on the line. Positive = to the RIGHT of the direction the aircraft flew,
    negative = to the LEFT. The flown direction (A→B or B→A) is taken from how the
    along-track coordinate changes in time, so rows must be time-ordered (M3clk).
    """
    x, y = transformer.transform(df['Xgps'].values, df['Ygps'].values)
    rel  = np.column_stack([x, y]) - A
    t    = rel @ unit                                   # along-track coordinate
    side = rel @ np.array([-unit[1], unit[0]])          # + = left of A→B
    steps = np.diff(t)
    steps = steps[np.isfinite(steps)]
    direction = -1.0 if (len(steps) and np.median(steps) < 0) else 1.0
    return -direction * side


def _cross_track_m(df: pd.DataFrame, A: np.ndarray, unit: np.ndarray,
                   transformer: Transformer) -> np.ndarray:
    """Perpendicular distance (always >= 0) from the planned A→B axis for each GPS point."""
    return np.abs(_cross_track_signed_m(df, A, unit, transformer))


SPEED_SMOOTH_WINDOW = 7   # samples (~0.7 s at 10 Hz); odd rolling-median window


def _ground_speed_kmh(df: pd.DataFrame) -> np.ndarray:
    """
    Ground speed in km/h from consecutive GPS points and M3clk timestamps.

    Uses the differential GPS position (Xdgps/Ydgps, from GGA) when available,
    falling back to the standard GPS carried in MAG (Xgps/Ygps). Differencing
    position over a ~0.1 s step amplifies any position noise into speed —
    differential GPS has far less noise (dm-level vs metre-level), so it
    produces far fewer spurious spikes to begin with.

    The result is then passed through a short rolling median (odd window,
    SPEED_SMOOTH_WINDOW samples) to remove any remaining single-sample spikes.
    A median (not a mean) is used because it isn't pulled by an isolated
    outlier, while still tracking real speed changes, which unfold over
    several seconds (turns, throttle) rather than one sample to the next.
    """
    if 'Xdgps' in df.columns and 'Ydgps' in df.columns and df['Xdgps'].notna().any():
        lon = np.radians(df['Xdgps'].values)
        lat = np.radians(df['Ydgps'].values)
    else:
        lon = np.radians(df['Xgps'].values)
        lat = np.radians(df['Ygps'].values)
    dt_s = np.diff(df['M3clk'].values) / 1000.0
    dlat = np.diff(lat)
    dlon = np.diff(lon)
    lat_mid = (lat[:-1] + lat[1:]) / 2
    dist_m = 6371000.0 * np.sqrt(dlat ** 2 + (np.cos(lat_mid) * dlon) ** 2)
    valid = dt_s > 0.05           # ignore sub-50 ms intervals (duplicate timestamps)
    speed = np.full(len(dist_m), np.nan)
    speed[valid] = dist_m[valid] / dt_s[valid] * 3.6

    speed = pd.Series(speed).rolling(
        SPEED_SMOOTH_WINDOW, center=True, min_periods=1
    ).median().to_numpy()

    return speed


DEFAULT_MAX_OUTSIDE_PCT = 20.0   # used only if project.yaml has no qc.max_outside_pct


def _pct(outside_mask: np.ndarray) -> float:
    """Percentage (0-100, 1 decimal) of True values in a boolean mask."""
    return round(float(np.mean(outside_mask)) * 100.0, 1)


def compute_segment_metrics(
    seg: pd.DataFrame,
    A: np.ndarray,
    unit: np.ndarray,
    survey_thresholds: dict,
    transformer: Transformer,
    max_outside_pct: float = DEFAULT_MAX_OUTSIDE_PCT,
) -> dict:
    """
    Compute the 3 TestSurveyNav-thresholded QC metrics for one
    (flight_id, line_id) segment.

    For each metric the share of points outside its limits is computed; the flag
    passes when that share is at most max_outside_pct (permissive: a line is not
    rejected for a few bad points, only when too many of them are out).

        pass_altitude    : % of points with Ralt outside [RadarMin, RadarMax]
        pass_cross_track : % of points farther than CrossTrack from the planned line
        pass_speed       : % of points outside [GroundSpeedMin, GroundSpeedMax]
        pass_all         : all three above

    Parameters
    ----------
    seg               : DataFrame rows for this segment (line_valid=True)
    A, unit           : planned line origin and unit direction vector (UTM)
    survey_thresholds : output of read_survey_thresholds() from TestSurveyNav
    transformer        : pyproj Transformer WGS84→UTM
    max_outside_pct   : tolerated % of points outside the limits (project.yaml, qc.max_outside_pct)
    """
    seg = seg.dropna(subset=['Xgps', 'Ygps']).sort_values('M3clk')
    if len(seg) < 2:
        return {}

    ralt_min  = survey_thresholds.get('radar_min_m',    80.0)
    ralt_max  = survey_thresholds.get('radar_max_m',   110.0)
    spd_min   = survey_thresholds.get('speed_min_kmh',  90.0)
    spd_max   = survey_thresholds.get('speed_max_kmh', 150.0)
    ct_limit  = survey_thresholds.get('cross_track_m',  50.0)

    m = {}

    # ---- Altitude (pass/fail: % of points outside the TestSurveyNav band) --
    if 'Ralt' in seg.columns and seg['Ralt'].notna().any():
        ralt = seg['Ralt'].dropna().values * RALT_TO_M   # Ralt is in feet
        m['ralt_mean_m']          = round(float(np.mean(ralt)), 1)
        m['pct_outside_altitude'] = _pct((ralt < ralt_min) | (ralt > ralt_max))
        m['pass_altitude']        = m['pct_outside_altitude'] <= max_outside_pct
    else:
        m.update(ralt_mean_m=np.nan, pct_outside_altitude=np.nan, pass_altitude=None)

    # ---- Cross-track (pass/fail: % of points farther than CrossTrack) ------
    ct = _cross_track_m(seg, A, unit, transformer)
    m['cross_track_max_m']        = round(float(ct.max()), 1)
    m['pct_outside_cross_track']  = _pct(ct > ct_limit)
    m['pass_cross_track']         = m['pct_outside_cross_track'] <= max_outside_pct

    # ---- Ground speed (pass/fail: % of points outside the TestSurveyNav band)
    speed       = _ground_speed_kmh(seg)
    valid_speed = speed[~np.isnan(speed)]
    if len(valid_speed) > 0:
        m['speed_mean_kmh']     = round(float(np.mean(valid_speed)), 1)
        m['pct_outside_speed']  = _pct((valid_speed < spd_min) | (valid_speed > spd_max))
        m['pass_speed']         = m['pct_outside_speed'] <= max_outside_pct
    else:
        m.update(speed_mean_kmh=np.nan, pct_outside_speed=np.nan, pass_speed=None)

    # ---- Overall pass (TestSurveyNav criteria only) ------------------------
    flags   = [m.get('pass_altitude'), m.get('pass_cross_track'), m.get('pass_speed')]
    defined = [f for f in flags if f is not None]
    m['pass_all'] = all(defined) if defined else None

    return m


def run_qc(
    selected: pd.DataFrame,
    parquet_root: Path,
    survey_nav: pd.DataFrame,
    survey_thresholds: dict,
    projection: str,
    max_outside_pct: float = DEFAULT_MAX_OUTSIDE_PCT,
) -> pd.DataFrame:
    """
    Compute QC metrics for all selected (flight_id, line_id) segments.

    The limits come exclusively from survey_thresholds (TestSurveyNav); the tolerated
    share of points outside them is max_outside_pct (project.yaml, qc.max_outside_pct).

    Parameters
    ----------
    selected          : rows from line_selection.csv where selected=True
    parquet_root      : runs/<campaign>/<run_name>/m00_preparation/step_1_prepare/
    survey_nav        : DataFrame from read_survey_nav
    survey_thresholds : dict from read_survey_thresholds (TestSurveyNav)
    projection        : UTM CRS string
    max_outside_pct   : tolerated % of points outside the limits, per metric

    Returns
    -------
    DataFrame with one row per (flight_id, line_id) and all metric columns.
    """
    transformer = Transformer.from_crs('EPSG:4326', projection, always_xy=True)

    # Build planned line geometry index
    planned = {}
    for _, row in survey_nav.iterrows():
        lid = int(row['line_id'])
        A   = np.array([row['E_start'], row['N_start']])
        B   = np.array([row['E_end'],   row['N_end']])
        AB  = B - A
        length = np.linalg.norm(AB)
        unit   = AB / length if length > 0 else AB
        planned[lid] = (A, unit, length)

    rows = []
    for _, sel in selected.iterrows():
        date      = sel['date']
        flight_id = str(sel['flight_id'])
        line_id   = int(sel['line_id'])

        pq_path = parquet_root / date / f'flight_{flight_id}_prepared.parquet'
        if not pq_path.exists():
            print(f"  Skipping {date}/{flight_id} line {line_id}: parquet not found")
            continue

        df  = pd.read_parquet(pq_path)
        seg = df[(df['line_id'] == line_id) & df['line_valid']].copy()
        if seg.empty:
            print(f"  Skipping line {line_id} in {flight_id}: no valid data")
            continue

        if line_id not in planned:
            print(f"  Warning: line {line_id} not in survey plan, skipping cross-track")
        A, unit, _ = planned.get(line_id, (np.zeros(2), np.array([1.0, 0.0]), 0))

        print(f"  QC {date}  flight {flight_id}  line {line_id} ...", end='  ')
        metrics = compute_segment_metrics(
            seg, A, unit, survey_thresholds, transformer, max_outside_pct,
        )
        if metrics:
            row = {'date': date, 'flight_id': flight_id, 'line_id': line_id}
            row.update(metrics)
            rows.append(row)
            status = 'PASS' if metrics.get('pass_all') else 'FAIL'
            print(status)

    return pd.DataFrame(rows)
