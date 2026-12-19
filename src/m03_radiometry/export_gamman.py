"""
Generate GammAn-ready CSV files from SPC data (step 3).

Creates two CSV files per flight:

  SPC_decoded.csv      : referencia:
      Todas las columnas escalares del SPC + Sa2 + espectro decodificado
      (ch000…ch255). Sralt, Sbaro y Stemp con sus valores originales.
      Timestamp en formato OLE2 (columna DateTime).

  SPC_gamman_ready.csv : para importar en GammAn:
      Idéntico al anterior pero con Sralt, Sbaro y Stemp reemplazados
      por sus versiones suavizadas (rolling median), DateTime sin saltos
      hacia atrás y una columna extra Sralt_m: la altura radar suavizada
      en metros (Sralt queda en pies, como la graba el instrumento).
      GammAn trabaja en metros: usar Sralt_m como columna de elevación.

Timestamp OLE2: float donde parte entera = días desde 30/12/1899
y parte fraccionaria = fracción del día (1 segundo = 1/86400).
GammAn requiere este formato según su documentación de "data headers".
"""

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from src.m00_preparation.read_survey_nav import RALT_TO_M
from src.m03_radiometry.read_spc import read_spc
from src.m03_radiometry.smooth_env import smooth_env

_OLE2_EPOCH = datetime(1899, 12, 30)

# M2clk se reemplaza por DateTime (OLE2); Sdate y Stime se conservan
# como referencia para verificación
_SCALAR_COLS = [
    'flight_id',
    'DateTime', 'Sdate', 'Stime', 'Swayp',
    'Sxgps', 'Sygps', 'Szgps',
    'Sralt', 'Sbaro', 'Stemp', 'Shumd',
    'Sreal', 'Slive', 'Srate',
    'Sk', 'Su', 'Sth',
    'Sa0', 'Sa1', 'Sa2',
]
_CHANNEL_COLS = [f'ch{i:03d}' for i in range(256)]


def _to_ole2(sdate: pd.Series, stime: pd.Series) -> pd.Series:
    """
    Convierte las columnas Sdate (YYYYMMDD) y Stime (HHMMSS.sss)
    al timestamp OLE2 que requiere GammAn.

    OLE2: float donde parte entera = días desde 30/12/1899,
          parte fraccionaria = fracción del día.
    """
    result = []
    for d, t in zip(sdate, stime):
        # --- fecha ---
        ds    = str(int(d))
        year, month, day = int(ds[:4]), int(ds[4:6]), int(ds[6:8])
        date  = datetime(year, month, day)
        days  = (date - _OLE2_EPOCH).days

        # --- hora: HHMMSS.sss ---
        tf      = float(t)
        hours   = int(tf / 10000)
        minutes = int((tf % 10000) / 100)
        seconds = tf % 100
        frac    = (hours * 3600 + minutes * 60 + seconds) / 86400.0

        result.append(days + frac)
    return pd.Series(result, dtype=float)


def fix_time_steps(date_time: pd.Series, m2clk: pd.Series, min_step_s: float = 0.5) -> tuple[pd.Series, list]:
    """
    Remove the backward steps of the GPS time label (DateTime) of the SPC file.

    M2clk (ms since the acquisition system started) advances one second per row, without jumps. The GPS time
    (Sdate/Stime) normally follows it, but in the raw files it sometimes jumps back by about 3 s (the GPS clock is
    re-synchronised): the same seconds then appear twice, e.g. 4608, 4606, 4607, 4608, 4609. The positions and the
    counts are continuous across the step, only the time label is wrong.

    The step is found in offset = DateTime - M2clk (it should only drift slowly). The rows BEFORE a step are shifted
    by its size, so they follow the later part of the flight, where the clock has settled. Only the rows before a
    step change; the others keep the original time. At midnight the date is added one or two rows late: that
    gives a pair of steps of -1 day and +1 day that corrects those rows. Returns (corrected DateTime, [(row, step in seconds), ...]).
    """
    offset = date_time * 86400.0 - m2clk / 1000.0
    step = offset.diff().fillna(0.0)
    jumps = []
    for i in np.where(step.abs() > min_step_s)[0]:
        s = float(step.iloc[i])
        if abs(s) > 43200:                      # midnight: Stime restarts one or two rows before Sdate adds a day
            s = round(s / 86400.0) * 86400.0    # whole days only: the rest is clock jitter, not a step
        jumps.append((int(i), s))
    corr = np.zeros(len(date_time))
    for i, s in jumps:
        corr[:i] += s
    return date_time + corr / 86400.0, jumps


def export_gamman(
    spc_path:     Path | str,
    out_dir:      Path | str,
    window_sralt: int = 5,
    window_env:   int = 5,
    keep_clocks=None,
) -> tuple[Path, Path]:
    """
    Generate SPC_gamman_ready.csv and SPC_decoded.csv for one flight.

    Parameters
    ----------
    spc_path      : path to the original SPC*.txt file
    out_dir       : output directory (created if it does not exist)
    window_sralt  : rolling-median window for Sralt  (samples = seconds)
    window_env    : rolling-median window for Sbaro and Stemp
    keep_clocks   : M2clk values of the rows to keep (the selected survey lines, see line_clip.py).
                    Rows outside them (turns, transits to and from the airport) are not written.
                    The smoothing is done on the whole flight first, so the edges of each line are not distorted.
                    None = write the whole flight.

    Returns
    -------
    (gamman_path, decoded_path)
    """
    spc_path = Path(spc_path)
    out_dir  = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    df = read_spc(spc_path, decode_spectrum=True)
    if df.empty:
        raise ValueError(f'No data parsed from {spc_path.name}')

    # Calcular DateTime OLE2 desde Sdate y Stime
    df['DateTime'] = _to_ole2(df['Sdate'], df['Stime'])

    df_smooth = smooth_env(df, window_sralt, window_env)
    # GammAn wants a time that does not go back; fix the GPS time steps on the whole flight, before clipping
    time_fixed, jumps = fix_time_steps(df['DateTime'], df['M2clk'])
    if jumps:
        print('    GPS time steps corrected (row, seconds): ' + ', '.join(f'{r} ({s:+.1f})' for r, s in jumps))
    if keep_clocks is not None:
        keep = df['M2clk'].isin(keep_clocks).to_numpy()
        df, df_smooth = df[keep].reset_index(drop=True), df_smooth[keep].reset_index(drop=True)
        if df.empty:
            raise ValueError(f'No SPC row of {spc_path.name} falls on a selected line')

    cols = [c for c in _SCALAR_COLS + _CHANNEL_COLS if c in df.columns]

    def _clean(frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy()
        if 'Swayp' in out.columns:
            out['Swayp'] = out['Swayp'].fillna('0').replace('', '0')
        return out

    # ── SPC_decoded.csv: valores originales ─────────────────────────
    decoded_path = out_dir / 'SPC_decoded.csv'
    _clean(df[cols]).to_csv(decoded_path, index=False)

    # ── SPC_gamman_ready.csv: Sralt/Sbaro/Stemp suavizados ──────────
    df_out = df[cols].copy()
    df_out['DateTime'] = time_fixed[keep].values if keep_clocks is not None else time_fixed.values
    df_out['Sralt'] = df_smooth['Sralt_smooth'].values
    # Sralt is in feet; GammAn works in metres. Same smoothed value, converted, right after Sralt.
    df_out.insert(df_out.columns.get_loc('Sralt') + 1, 'Sralt_m', df_out['Sralt'] * RALT_TO_M)
    df_out['Sbaro'] = df_smooth['Sbaro_smooth'].values
    df_out['Stemp'] = df_smooth['Stemp_smooth'].values

    gamman_path = out_dir / 'SPC_gamman_ready.csv'
    _clean(df_out).to_csv(gamman_path, index=False)

    return gamman_path, decoded_path
