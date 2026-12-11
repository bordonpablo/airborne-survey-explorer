"""
Module 3: keep only the part of a flight that lies on the survey lines.

The raw SPC file covers the whole flight: take-off, transit to the area, turns between lines and the way back
to the airport. Only the valid points of the selected survey lines (M0: line_valid = True, lines with
selected = True in line_selection.csv) should go to GammAn and into the M3 inspection.

The link between the raw SPC file and the M0 result is the clock: M2clk (ms since the acquisition system started)
is in both. Rows of the SPC file whose M2clk is among the valid points of a selected line are kept; the rest
(turns, transits) are dropped. Sensors are matched by timestamp, never by GPS position.

    clocks = selected_clocks(cfg, '22.04.2022', '00427')       # None if the flight has no selected line
    clipped = clip_to_lines(spc_df, clocks)
"""

import numpy as np
import pandas as pd

from src.utils import paths


def selected_clocks(cfg: dict, date: str, flight_id: str) -> pd.Index | None:
    """
    M2clk of the valid points of the selected lines of one flight.
    Returns None when the flight has no selected line or its prepared parquet is missing.
    """
    sel_path = paths.line_selection_path(cfg)
    if not sel_path.exists():
        return None
    sel = pd.read_csv(sel_path, dtype={'flight_id': str})
    sel['flight_id'] = sel['flight_id'].str.zfill(5)
    sel = sel[(sel['selected'].astype(str).str.lower() == 'true') & (sel['date'] == date)
              & (sel['flight_id'] == flight_id)]
    parquet = paths.m00_parquets(paths.run_dir(cfg)) / date / f'flight_{flight_id}_prepared.parquet'
    if sel.empty or not parquet.exists():
        return None
    pq = pd.read_parquet(parquet, columns=['line_id', 'line_valid', 'M2clk'])
    on = pq[pq['line_id'].isin(sel['line_id'].unique()) & pq['line_valid'] & pq['M2clk'].notna()]
    return pd.Index(on['M2clk'].unique())


def clip_to_lines(df: pd.DataFrame, clocks: pd.Index) -> pd.DataFrame:
    """Rows of an SPC DataFrame (column M2clk) that belong to the selected lines, in time order."""
    return df[df['M2clk'].isin(clocks)].sort_values('M2clk').reset_index(drop=True)


def break_gaps(df: pd.DataFrame, max_gap_ms: float = 3000.0) -> pd.DataFrame:
    """
    Insert an empty (NaN) row wherever consecutive rows are more than max_gap_ms apart, so that a time-series plot
    shows a break between lines instead of a straight segment joining them. For plotting only.
    """
    m2 = df['M2clk'].to_numpy(dtype=float)
    gaps = np.where(np.diff(m2) > max_gap_ms)[0]
    if len(gaps) == 0:
        return df
    blanks = pd.DataFrame({'M2clk': m2[gaps] + 1.0}, columns=df.columns)
    return pd.concat([df, blanks], ignore_index=True).sort_values('M2clk').reset_index(drop=True)
