"""
Module 0 — Data preparation entry point.

Usage:
    python -m src.m00_preparation.prepare
    python -m src.m00_preparation.prepare 22.04.2022
    python -m src.m00_preparation.prepare 22.04.2022 00427

Processes one or all flight days under the raw data folder defined in
config/project.yaml. For each flight found in a day folder, it:
  1. Reads MAG, GGA, SPC files
  2. Synchronises sensors onto the GGA time axis
  3. Clips each line segment to the planned start/end coordinates (geometric)
  4. Flags turns using cross-track distance from the planned line
  5. Saves to runs/<campaign>/<run_name>/m00_preparation/step_1_prepare/<date>/flight_<N>_prepared.parquet
"""

import shutil
import sys
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.m00_preparation.read_mag import read_mag
from src.m00_preparation.read_gga import read_gga
from src.m00_preparation.read_spc import read_spc
from src.m00_preparation.read_survey_nav import read_survey_nav
from src.m00_preparation.sync_sensors import (
    sync_sensors, clip_to_line_extent, filter_by_cross_track, save_prepared
)


def load_config() -> dict:
    with open(PROJECT_ROOT / 'config' / 'project.yaml') as f:
        return yaml.safe_load(f)


def snapshot_config(run_root: Path) -> None:
    """Copy project.yaml into the run folder for reproducibility."""
    run_root.mkdir(parents=True, exist_ok=True)
    dest = run_root / 'config.yaml'
    shutil.copy2(PROJECT_ROOT / 'config' / 'project.yaml', dest)
    print(f"Config snapshot  : {dest}")


def parse_turn_filter_overrides(raw: dict | None) -> dict[str, float | None]:
    """
    Normalise line_editing.turn_filter_overrides from project.yaml.

    Keys are "<day folder>/<flight>", e.g. "04.05.2022/00456". The flight number is
    zero-padded to 5 digits, so "456" and "00456" mean the same flight.
    A value of null/0 disables the turn filter for that flight.
    """
    out = {}
    for key, value in (raw or {}).items():
        day, _, flight = str(key).strip().rpartition('/')
        if not day or not flight.strip().isdigit():
            raise ValueError(
                f"turn_filter_overrides: bad key '{key}'. Use '<day folder>/<flight>', "
                "e.g. '04.05.2022/00456'."
            )
        out[f"{day.strip()}/{flight.strip().zfill(5)}"] = value
    return out


def resolve_turn_filter(
    overrides: dict[str, float | None],
    day: str,
    flight_id: str,
    default: float | None,
) -> tuple[float | None, bool]:
    """Return (turn_filter_m for this flight, whether an override was used)."""
    key = f"{day}/{flight_id}"
    if key in overrides:
        return overrides[key], True
    return default, False


def parse_line_id_overrides(raw: dict | None) -> dict[str, dict[int, int]]:
    """
    Normalise line_editing.line_id_overrides from project.yaml.

    Keys are "<day folder>/<flight>", e.g. "04.05.2022/00456". Each value maps the
    line_id written by the aircraft (Wayp) to the real one: {10690: 10670} means
    "every row labelled 10690 in this flight is really line 10670".

    Geophysical reason: the navigation system occasionally leaves Wayp shifted by
    some lines. The label decides which planned line a point is compared with, so a
    wrong label makes a well-flown line look hundreds of metres off and the turn
    filter discards it. The label must be fixed BEFORE that filter.
    """
    out = {}
    for key, mapping in (raw or {}).items():
        day, _, flight = str(key).strip().rpartition('/')
        if not day or not flight.strip().isdigit():
            raise ValueError(
                f"line_id_overrides: bad key '{key}'. Use '<day folder>/<flight>', "
                "e.g. '04.05.2022/00456'."
            )
        if not isinstance(mapping, dict) or not mapping:
            raise ValueError(
                f"line_id_overrides: '{key}' needs a mapping like {{10690: 10670}}.")
        out[f"{day.strip()}/{flight.strip().zfill(5)}"] = {
            int(old): int(new) for old, new in mapping.items()}
    return out


def apply_line_id_map(df, line_id_map: dict[int, int]):
    """Replace line_id labels using line_id_map (all replacements use the ORIGINAL labels)."""
    df = df.copy()
    mask = df['line_id'].isin(list(line_id_map))
    for old, new in line_id_map.items():
        n = int((df['line_id'] == old).sum())
        print(f"  Label correction: line_id {old} -> {new} ({n:,} rows)")
    df.loc[mask, 'line_id'] = df.loc[mask, 'line_id'].map(line_id_map)
    return df


def find_flights(day_dir: Path) -> list[str]:
    """Return sorted list of flight IDs found in a day folder (from MAG files)."""
    return sorted(
        m.stem.replace('MAG', '').zfill(5)
        for m in day_dir.glob('MAG*.txt')
    )


def prepare_flight(
    day_dir: Path,
    flight_id: str,
    parquet_root: Path,
    survey_nav,
    projection: str,
    turn_filter_m: float | None,
    line_id_map: dict[int, int] | None = None,
) -> None:
    date_str = day_dir.name

    mag_path = day_dir / f'MAG{flight_id}.txt'
    gga_path = day_dir / f'GGA{flight_id}.txt'
    spc_path = day_dir / f'SPC{flight_id}.txt'

    missing = [p for p in [mag_path, gga_path, spc_path] if not p.exists()]
    if missing:
        print(f"  Skipping {flight_id}: missing {[p.name for p in missing]}")
        return

    print(f"  Reading MAG{flight_id}...")
    mag = read_mag(mag_path, flight_id)
    print(f"  Reading GGA{flight_id}...")
    gga = read_gga(gga_path, flight_id)
    print(f"  Reading SPC{flight_id}...")
    spc = read_spc(spc_path, flight_id)

    print(f"  Synchronising sensors...")
    merged = sync_sensors(mag, gga, spc)

    if line_id_map:
        merged = apply_line_id_map(merged, line_id_map)

    print(f"  Clipping to planned line extents...")
    filtered = clip_to_line_extent(merged, survey_nav, projection)

    if turn_filter_m:
        print(f"  Filtering points beyond {turn_filter_m:.0f} m from the line axis "
              f"(catches Wayp armed early/late, e.g. near the airport)...")
        filtered = filter_by_cross_track(filtered, survey_nav, turn_filter_m, projection)

    n_lines = filtered.loc[filtered['line_valid'], 'line_id'].nunique()
    n_valid = filtered['line_valid'].sum()
    n_total = len(filtered)
    print(f"  {n_lines} survey lines, {n_valid:,} valid rows of {n_total:,} total")

    out_path = parquet_root / date_str / f'flight_{flight_id}_prepared.parquet'
    save_prepared(filtered, out_path)


def main(target_date: str | None = None, target_flight: str | None = None) -> None:
    cfg = load_config()
    raw_root = paths.raw_dir(cfg)
    nav_path = paths.survey_nav_path(cfg)
    campaign = cfg['campaign']['name']
    run_name = cfg['campaign']['run_name']
    projection = paths.projection(cfg)
    parquet_root = paths.m00_parquets(paths.run_dir(cfg))

    print(f"Campaign : {campaign}")
    print(f"Run      : {run_name}")
    print(f"Run folder: {paths.run_dir(cfg)}")
    snapshot_config(paths.run_dir(cfg))

    print(f"Loading survey plan...")
    survey_nav = read_survey_nav(nav_path)
    print(f"  {len(survey_nav)} planned lines")

    line_editing  = cfg.get('line_editing') or {}
    turn_filter_m = line_editing.get('turn_filter_m')
    overrides     = parse_turn_filter_overrides(line_editing.get('turn_filter_overrides'))
    used_overrides: set[str] = set()
    label_overrides = parse_line_id_overrides(line_editing.get('line_id_overrides'))
    used_label_overrides: set[str] = set()
    if label_overrides:
        print(f"Line label corrections (project.yaml): {len(label_overrides)} flight(s)")
    if turn_filter_m:
        print(f"Turn filter (manual, project.yaml): {turn_filter_m:.0f} m")
    else:
        print("Turn filter: disabled (set line_editing.turn_filter_m in project.yaml to enable)")
    if overrides:
        print(f"Turn filter exceptions (project.yaml): {len(overrides)} flight(s)")

    if target_date:
        day_dirs = [raw_root / target_date]
    else:
        day_dirs = sorted(d for d in raw_root.iterdir() if d.is_dir())

    for day_dir in day_dirs:
        if not day_dir.exists():
            print(f"Day folder not found: {day_dir}")
            continue

        print(f"\n=== {day_dir.name} ===")
        flights = [target_flight] if target_flight else find_flights(day_dir)

        if not flights:
            print("  No MAG files found.")
            continue

        for fid in flights:
            flight_filter, is_override = resolve_turn_filter(
                overrides, day_dir.name, fid, turn_filter_m)
            if is_override:
                used_overrides.add(f"{day_dir.name}/{fid}")
                shown = f"{flight_filter:.0f} m" if flight_filter else "disabled"
                print(f"  Turn filter for {fid}: {shown} (exception in project.yaml)")
            label_key = f"{day_dir.name}/{fid}"
            line_id_map = label_overrides.get(label_key)
            if line_id_map:
                used_label_overrides.add(label_key)
            prepare_flight(
                day_dir, fid, parquet_root,
                survey_nav, projection, flight_filter, line_id_map,
            )

    # Only a full-campaign run can tell that an exception matches nothing;
    # with a day or a flight given, unused exceptions are expected.
    if not target_date and not target_flight:
        for key in sorted(set(overrides) - used_overrides):
            print(f"Warning: turn_filter_overrides '{key}' matched no flight "
                  f"(check the day folder name and the flight number).")
        for key in sorted(set(label_overrides) - used_label_overrides):
            print(f"Warning: line_id_overrides '{key}' matched no flight "
                  f"(check the day folder name and the flight number).")


if __name__ == '__main__':
    date_arg = sys.argv[1] if len(sys.argv) > 1 else None
    flight_arg = sys.argv[2].zfill(5) if len(sys.argv) > 2 else None
    main(date_arg, flight_arg)
