"""
Module 3, step 3: prepare SPC files for GammAn import.

For each flight generates two CSV files, with ONLY the rows on the selected survey lines (no turns, no transits;
use --whole-flight for the complete flight), in
  runs/<campaign>/<run_name>/m03_radiometry/step_3_gamman_input/<date>/flight_XXXXX/:

  SPC_decoded.csv      : todas las columnas SPC + ch000…ch255 (valores originales)
  SPC_gamman_ready.csv : ídem con Sralt/Sbaro/Stemp suavizados (para GammAn)

Usage
-----
    python -m src.m03_radiometry.make_gamman_input                  # all flights
    python -m src.m03_radiometry.make_gamman_input 02.05.2022       # one day
    python -m src.m03_radiometry.make_gamman_input 02.05.2022 00447 # one flight
    python -m src.m03_radiometry.make_gamman_input --whole-flight   # no clipping
"""

import argparse
import sys
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.m03_radiometry.export_gamman import export_gamman
from src.m03_radiometry.line_clip import selected_clocks
from src.m03_radiometry.read_spc import read_spc


def load_config() -> dict:
    return paths.load_config()      # config/project.yaml or the file in PROJECT_CONFIG


def main(
    target_date:   str | None = None,
    target_flight: str | None = None,
    whole_flight:  bool = False,
) -> None:
    cfg      = load_config()
    campaign = cfg['campaign']['name']
    run_name = cfg['campaign']['run_name']
    raw_root = paths.raw_dir(cfg)
    out_root = paths.step_dir(cfg, 'm03', paths.M3_GAMMAN_INPUT)

    rad_cfg      = cfg.get('radiometry', {})
    window_sralt = int(rad_cfg.get('smooth_window_sralt', 5))
    window_env   = int(rad_cfg.get('smooth_window_env',   5))

    print(f'Campaign     : {campaign}')
    print(f'Run          : {run_name}')
    print(f'Smooth Sralt : {window_sralt} s')
    print(f'Smooth env   : {window_env} s  (Sbaro, Stemp)')
    print(f'Output root  : {out_root.relative_to(PROJECT_ROOT)}')

    date_dirs = sorted(d for d in raw_root.iterdir() if d.is_dir())
    if target_date:
        date_dirs = [d for d in date_dirs if d.name == target_date]
    if not date_dirs:
        print('No date folders found.')
        return

    total = 0

    for date_dir in date_dirs:
        date      = date_dir.name
        spc_files = sorted(date_dir.glob('SPC*.txt'))
        if target_flight:
            spc_files = [f for f in spc_files if target_flight in f.stem]
        if not spc_files:
            continue

        print(f'\n{date}  ({len(spc_files)} SPC file(s))')

        for spc_path in spc_files:
            stem      = spc_path.stem
            flight_id = stem[3:] if stem.upper().startswith('SPC') else stem
            out_dir   = out_root / date / f'flight_{flight_id}'

            print(f'  {spc_path.name}')
            clocks = None
            if not whole_flight:
                clocks = selected_clocks(cfg, date, flight_id)
                if clocks is None:
                    print('    [skipped] no selected line in this flight (line_selection.csv)')
                    continue
                n_all = len(read_spc(spc_path))
                print(f'    only the selected lines: {len(clocks):,} of {n_all:,} rows of the flight')
            try:
                gamman_path, decoded_path = export_gamman(
                    spc_path, out_dir, window_sralt, window_env, keep_clocks=clocks,
                )
                print(f'    decoded      -> {decoded_path.relative_to(PROJECT_ROOT)}')
                print(f'    gamman_ready -> {gamman_path.relative_to(PROJECT_ROOT)}')
                total += 1
            except ValueError as e:
                print(f'    [skipped] {e}')

    print(f'\nDone.  {total} flight(s)')
    print(f'Output: {out_root}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='M3 step 3, prepare SPC for GammAn')
    parser.add_argument('date',   nargs='?', default=None,
                        help='One day only  (DD.MM.YYYY)')
    parser.add_argument('flight', nargs='?', default=None,
                        help='One flight only  (e.g. 00447)')
    parser.add_argument('--whole-flight', action='store_true',
                        help='Do not clip: write every row of the flight (turns and transits included)')
    args = parser.parse_args()
    main(target_date=args.date, target_flight=args.flight, whole_flight=args.whole_flight)
