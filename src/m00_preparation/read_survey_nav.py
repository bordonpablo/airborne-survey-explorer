"""
Parser for the TestSurveyNav.csv flight plan file.

The file uses a CSV format with descriptive header lines at the top.
Each 'Coord' record defines one survey line (or a special point like Apron/BeforePoint).
Coordinates are in the UTM zone given by the 'UTMZone' record (see read_survey_crs),
Easting/Northing in metres.

Coord record format:
    Coord, <flown>, <line_id>, <n_points>, <E1>, <N1>, <Z1>, <E2>, <N2>, <Z2>

where flown: 0=unflown, 1=flown, 2=currently flying.
"""

import pandas as pd
from pathlib import Path

_FT_TO_M = 0.3048
RALT_TO_M = _FT_TO_M   # MAG's Ralt/Raltr are in feet (Ralt/Lalt ≈ 3.28 in the data); Lalt is in metres


def read_survey_crs(path: Path | str) -> str | None:
    """
    UTM CRS of the plan coordinates, from the 'UTMZone,<zone>' record of TestSurveyNav.csv.

    The file states the zone as number + letter, e.g. '48N'. A plain 'N' / 'S' is the
    hemisphere; a latitude band letter (C-M south, N-X north) is also accepted.
    Returns an EPSG code string ('EPSG:32648' for 48N, 'EPSG:32747' for 47S),
    or None if the record is missing or cannot be read.
    """
    with open(Path(path), 'r') as f:
        for line in f:
            if line.startswith('UTMZone,'):
                value = line.split(',')[1].strip().upper()
                digits = ''.join(ch for ch in value if ch.isdigit())
                letters = ''.join(ch for ch in value if ch.isalpha())
                if not digits or not letters:
                    return None
                zone = int(digits)
                north = letters[0] >= 'N'
                if not 1 <= zone <= 60:
                    return None
                return f"EPSG:{(32600 if north else 32700) + zone}"
    return None


def read_survey_thresholds(path: Path | str) -> dict:
    """
    Read global QC thresholds from the header records of TestSurveyNav.csv.

    Radar heights are stored in feet in the file; this function converts them
    to metres. CrossTrack is in metres. CrossAngle is in degrees. GroundSpeed
    is in km/h.

    Returns a dict with keys:
        radar_height_m  — nominal flight altitude
        radar_min_m     — lower altitude limit
        radar_max_m     — upper altitude limit
        cross_track_m   — maximum lateral deviation from the planned line
        cross_angle_deg — maximum heading deviation from the planned line axis
        speed_min_kmh   — minimum ground speed
        speed_max_kmh   — maximum ground speed
    """
    raw = {}
    keys = ('RadarHeight', 'RadarMin', 'RadarMax',
            'CrossTrack', 'CrossAngle', 'GroundSpeedMin', 'GroundSpeedMax')
    with open(Path(path), 'r') as f:
        for line in f:
            line = line.strip()
            for key in keys:
                if line.startswith(key + ','):
                    parts = line.split(',')
                    try:
                        raw[key] = float(parts[1])
                    except (ValueError, IndexError):
                        pass
    return {
        'radar_height_m':  raw.get('RadarHeight', 100) * _FT_TO_M,
        'radar_min_m':     raw.get('RadarMin',     90) * _FT_TO_M,
        'radar_max_m':     raw.get('RadarMax',    110) * _FT_TO_M,
        'cross_track_m':   raw.get('CrossTrack',   50),
        'cross_angle_deg': raw.get('CrossAngle',   20),
        'speed_min_kmh':   raw.get('GroundSpeedMin', 90),
        'speed_max_kmh':   raw.get('GroundSpeedMax', 150),
    }


def read_survey_nav(path: Path | str) -> pd.DataFrame:
    """
    Read the survey navigation plan and return one row per survey line.

    Parameters
    ----------
    path : path to TestSurveyNav.csv

    Returns
    -------
    DataFrame with columns:
        line_id (Int64), flown (int),
        E_start, N_start, E_end, N_end  — UTM coordinates in metres (zone: read_survey_crs)

    Special points (Apron, BeforePoint) are excluded.
    """
    path = Path(path)
    rows = []

    with open(path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line.startswith('Coord'):
                continue
            parts = [p.strip() for p in line.split(',')]
            # Coord,<flown>,<label>,<n_pts>,<E1>,<N1>,<Z1>[,<E2>,<N2>,<Z2>]
            if len(parts) < 7:
                continue
            label = parts[2]
            # Skip non-numeric labels (Apron, BeforePoint, etc.)
            try:
                line_id = int(label)
            except ValueError:
                continue
            flown = int(parts[1])
            n_pts = int(parts[3])
            e1, n1 = float(parts[4]), float(parts[5])
            if n_pts >= 2 and len(parts) >= 10:
                e2, n2 = float(parts[7]), float(parts[8])
            else:
                e2, n2 = e1, n1
            rows.append([line_id, flown, e1, n1, e2, n2])

    df = pd.DataFrame(rows, columns=['line_id', 'flown', 'E_start', 'N_start', 'E_end', 'N_end'])
    df['line_id'] = df['line_id'].astype('Int64')
    return df.sort_values('line_id').reset_index(drop=True)
