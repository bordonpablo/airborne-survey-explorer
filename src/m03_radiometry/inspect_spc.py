"""
Module 3: SPC inspection: QC visualization before GammAn import.

Only the part of each flight on the selected survey lines is used (no turns, no transits to the airport):
the SPC rows are matched by M2clk to the valid points of the selected lines (line_selection.csv, see line_clip.py).
The smoothing is done on the whole flight first. Flights without a selected line are skipped.
Use --whole-flight to inspect the complete flight.

Generates one multi-panel figure per flight with five panels:

  ① Altimetry (Sralt): flight altitude profile and smoothing quality.
     Marks the maximum radiometry threshold; segments above it will produce
     degraded concentrations after FSA.

  ② Pressure and temperature (Sbaro, Stemp), pre-GammAn smoothing.
     GammAn uses these values for the altitude correction (HSTP).
     Insufficient smoothing lets noise migrate into the final concentrations.

  ③ Live-time fraction (Slive / Sreal), detector dead-time indicator.
     Values < 0.99 mean the detector lost pulses due to a high count rate.
     GammAn cannot recover lost pulses → underestimated concentrations in
     those stretches.

  ④ Gain stability (Sa0, Sa1), spectral calibration parameters.
     A sustained drift indicates gain instability in the CsI crystal
     (typically from temperature changes). GammAn compensates for this
     during spectral stabilisation, but a large drift makes the process harder.

  ⑤ Raw counts per IAEA window (Sk, Su, Sth), first geological look.
     These are not FSA concentrations: they're simple window counts applied
     in real time, noisy and without altitude or radon correction. Useful to
     verify the detector registered signal and for a visual inspection of
     geological variability before entering GammAn.

Also generates a campaign map with the total count rate (Srate).

Usage
-----
    python -m src.m03_radiometry.inspect_spc                  # whole campaign
    python -m src.m03_radiometry.inspect_spc 02.05.2022       # one day
    python -m src.m03_radiometry.inspect_spc 02.05.2022 00447 # one flight
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import matplotlib
import matplotlib.pyplot as plt
import pandas as pd
import yaml

matplotlib.rcParams['figure.max_open_warning'] = 0

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.utils.colormaps import SURVEY_CMAP
from src.utils.grid_fill import fill_lonlat
from src.m00_preparation.read_survey_nav import RALT_TO_M
from src.m03_radiometry.read_spc import read_spc
from src.m03_radiometry.smooth_env import smooth_env
from src.m03_radiometry.line_clip import selected_clocks, clip_to_lines, break_gaps


def load_config() -> dict:
    return paths.load_config()      # config/project.yaml or the file in PROJECT_CONFIG


def _minutes(m2clk: pd.Series) -> pd.Series:
    """M2clk (ms) → minutes elapsed since first sample."""
    return (m2clk - m2clk.iloc[0]) / 60_000.0


def _on_line_mask(swayp: pd.Series) -> pd.Series:
    """True when Swayp is non-blank (aircraft is on a named survey line)."""
    return swayp.astype(str).str.strip() != ''


def _shade_on_line(ax, t: pd.Series, on_line: pd.Series) -> None:
    """
    Shade x-axis spans where the aircraft is on a survey line.
    Green tint makes it easy to separate production data from transits.
    """
    t   = t.reset_index(drop=True)
    on  = on_line.astype(int).reset_index(drop=True)
    chg = on.diff().fillna(on.iloc[0])

    starts = t[chg == 1].values
    ends   = t[chg == -1].values

    if on.iloc[0] == 1:
        starts = np.concatenate([[t.iloc[0]], starts])
    if on.iloc[-1] == 1:
        ends = np.concatenate([ends, [t.iloc[-1]]])

    for s, e in zip(starts, ends):
        ax.axvspan(s, e, alpha=0.10, color='tab:green', lw=0)


def plot_flight(
    df: pd.DataFrame,
    flight_id: str,
    date: str,
    out_path: Path,
    window_sralt: int,
    window_env: int,
    max_alt_m: float,
) -> None:
    """
    Five-panel QC figure for one flight.

    Parameters
    ----------
    df          : DataFrame from read_spc
    flight_id   : e.g. '00447'
    date        : e.g. '02.05.2022'
    out_path    : output PNG path
    window_sralt: smoothing window for Sralt (samples)
    window_env  : smoothing window for Sbaro / Stemp
    max_alt_m   : maximum usable altitude for radiometry, drawn as reference line
    """
    df  = smooth_env(df, window_sralt, window_env)
    t   = _minutes(df['M2clk'])
    on  = _on_line_mask(df['Swayp'])
    t_max = t.max()

    fig = plt.figure(figsize=(16, 21))
    gs  = fig.add_gridspec(
        4, 2,
        height_ratios=[1.0, 1.0, 1.0, 1.2],
        hspace=0.50, wspace=0.32,
        left=0.07, right=0.97, top=0.93, bottom=0.04,
    )
    ax_alt_ft = fig.add_subplot(gs[0, 0])
    ax_alt    = fig.add_subplot(gs[0, 1])
    ax_env    = fig.add_subplot(gs[1, 0])
    ax_lt     = fig.add_subplot(gs[1, 1])
    ax_sa0    = fig.add_subplot(gs[2, 0])
    ax_rate   = fig.add_subplot(gs[2, 1])
    ax_win    = fig.add_subplot(gs[3, :])

    # ── ① Altimetry in feet (the unit in which the radar altimeter records Sralt) ───
    max_alt_ft = max_alt_m / RALT_TO_M
    above_ft = df['Sralt_smooth'] > max_alt_ft
    ax_alt_ft.plot(t, df['Sralt'], color='0.50', lw=1.0, label='Sralt raw')
    ax_alt_ft.plot(t, df['Sralt_smooth'], color='tab:blue', lw=1.3,
                   label=f'Sralt smoothed  (window {window_sralt} s)')
    ax_alt_ft.axhline(max_alt_ft, color='tab:red', ls='--', lw=1.1,
                      label=f'Max radiometry threshold  ({max_alt_ft:.0f} ft = {max_alt_m:.0f} m)')
    ax_alt_ft.fill_between(t, df['Sralt_smooth'], max_alt_ft, where=above_ft, color='tab:red', alpha=0.18, lw=0,
                           label=f'{above_ft.mean()*100:.1f}% above threshold')
    _shade_on_line(ax_alt_ft, t, on)
    ax_alt_ft.set_xlim(0, t_max)
    ax_alt_ft.set_xlabel('Time from start (min)', fontsize=8)
    ax_alt_ft.set_ylabel('Height AGL  (ft)', fontsize=8)
    ax_alt_ft.set_title(
        '① Altimetry in FEET (as recorded): Sralt raw vs. smoothed\n'
        'Red = segments above threshold → FSA less reliable there.',
        fontsize=8, loc='left',
    )
    ax_alt_ft.legend(fontsize=6.5, loc='upper right')
    ax_alt_ft.grid(alpha=0.3)
    ax_alt_ft.tick_params(labelsize=7)

    # ── ② Altimetry in metres (the same data, converted: 1 ft = 0.3048 m) ───────
    alt_raw_m = df['Sralt'] * RALT_TO_M
    alt_sm_m  = df['Sralt_smooth'] * RALT_TO_M
    ax_alt.plot(t, alt_raw_m, color='0.50', lw=1.0, label='Sralt raw')
    ax_alt.plot(t, alt_sm_m,  color='tab:blue', lw=1.3,
                label=f'Sralt smoothed  (window {window_sralt} s)')
    ax_alt.axhline(max_alt_m, color='tab:red', ls='--', lw=1.1,
                   label=f'Max radiometry threshold  ({max_alt_m:.0f} m)')
    above = alt_sm_m > max_alt_m
    ax_alt.fill_between(t, alt_sm_m, max_alt_m,
                        where=above, color='tab:red', alpha=0.18, lw=0,
                        label=f'{above.mean()*100:.1f}% above threshold')
    _shade_on_line(ax_alt, t, on)
    ax_alt.set_xlim(0, t_max)
    ax_alt.set_xlabel('Time from start (min)', fontsize=8)
    ax_alt.set_ylabel('Height AGL  (m)', fontsize=8)
    ax_alt.set_title(
        '② Altimetry in METRES (same data, 1 ft = 0.3048 m)\n'
        'Red = segments above threshold → FSA less reliable there.',
        fontsize=8, loc='left',
    )
    ax_alt.legend(fontsize=6.5, loc='upper right')
    ax_alt.grid(alpha=0.3)
    ax_alt.tick_params(labelsize=7)

    # ── ② Pressure and temperature ────────────────────────────────────────────
    ax2b = ax_env.twinx()
    ax_env.plot(t, df['Sbaro'],        color='tab:blue', alpha=0.60, lw=1.0, label='Sbaro raw')
    ax_env.plot(t, df['Sbaro_smooth'], color='tab:blue', lw=2.2,
                label=f'Sbaro smoothed  ({window_env} s)')
    ax2b.plot(t, df['Stemp'],          color='tab:orange', alpha=0.60, lw=1.0, label='Stemp raw')
    ax2b.plot(t, df['Stemp_smooth'],   color='tab:orange', lw=2.2,
              label=f'Stemp smoothed  ({window_env} s)')
    _shade_on_line(ax_env, t, on)
    ax_env.set_xlim(0, t_max)
    ax_env.set_xlabel('Time from start (min)', fontsize=8)
    ax_env.set_ylabel('Pressure  (mBar)', fontsize=8, color='tab:blue')
    ax2b.set_ylabel('Temperature  (°C)', fontsize=8, color='tab:orange')
    ax_env.tick_params(axis='y', labelcolor='tab:blue', labelsize=7)
    ax2b.tick_params(axis='y', labelcolor='tab:orange', labelsize=7)
    ax_env.tick_params(axis='x', labelsize=7)
    ax_env.set_title(
        '③ Pressure (Sbaro) and temperature (Stemp), pre-GammAn smoothing\n'
        'GammAn uses these for the altitude correction and HSTP.',
        fontsize=8, loc='left',
    )
    # combined legend
    lines_a, labs_a = ax_env.get_legend_handles_labels()
    lines_b, labs_b = ax2b.get_legend_handles_labels()
    ax_env.legend(lines_a + lines_b, labs_a + labs_b, fontsize=6.5, loc='lower right')
    ax_env.grid(alpha=0.3)

    # ── ③ Live-time fraction ──────────────────────────────────────────────────
    lt = df['livetime_frac'].clip(0, 1)
    ax_lt.plot(t, lt, color='tab:green', lw=0.8)
    ax_lt.axhline(0.99, color='tab:red', ls='--', lw=1.1,
                  label='Minimum threshold  (0.99)')
    ax_lt.fill_between(t, lt, 0.99, where=(lt < 0.99),
                       color='tab:red', alpha=0.30, lw=0,
                       label='High dead-time')
    _shade_on_line(ax_lt, t, on)
    lo = max(0.90, lt.min() - 0.005)
    ax_lt.set_ylim(lo, 1.005)
    ax_lt.set_xlim(0, t_max)
    ax_lt.set_xlabel('Time from start (min)', fontsize=8)
    ax_lt.set_ylabel('Slive / Sreal', fontsize=8)
    ax_lt.set_title(
        '④ Live-time fraction  (Slive / Sreal)\n'
        'Drops below 0.99 = lost pulses → underestimated concentrations.',
        fontsize=8, loc='left',
    )
    ax_lt.legend(fontsize=6.5)
    ax_lt.grid(alpha=0.3)
    ax_lt.tick_params(labelsize=7)

    # ── ④ Gain stability ──────────────────────────────────────────────────────
    ax_sa0.plot(t, df['Sa0'], color='tab:purple', lw=0.8, label='Sa0 (gain)')
    ax_sa0.plot(t, df['Sa1'], color='tab:cyan',   lw=0.8, alpha=0.8, label='Sa1 (offset)')
    mean0, std0 = df['Sa0'].mean(), df['Sa0'].std()
    ax_sa0.axhline(mean0, color='tab:purple', ls='--', lw=0.8, alpha=0.5)
    ax_sa0.fill_between(t,
                        mean0 - 2 * std0, mean0 + 2 * std0,
                        alpha=0.12, color='tab:purple', label='±2σ  Sa0')
    _shade_on_line(ax_sa0, t, on)
    ax_sa0.set_xlim(0, t_max)
    ax_sa0.set_xlabel('Time from start (min)', fontsize=8)
    ax_sa0.set_ylabel('Spectral stabilisation coef.', fontsize=8)
    ax_sa0.set_title(
        '⑤ Gain stability  (Sa0, Sa1)\n'
        'Drift indicates a CsI gain shift; GammAn will need to compensate for it.',
        fontsize=8, loc='left',
    )
    ax_sa0.legend(fontsize=6.5)
    ax_sa0.grid(alpha=0.3)
    ax_sa0.tick_params(labelsize=7)

    # ── ⑥ Total count rate ────────────────────────────────────────────────────
    ax_rate.plot(t, df['Srate'], color='tab:red', lw=0.7)
    _shade_on_line(ax_rate, t, on)
    ax_rate.set_xlim(0, t_max)
    ax_rate.set_xlabel('Time from start (min)', fontsize=8)
    ax_rate.set_ylabel('Srate  (cps)', fontsize=8)
    ax_rate.set_title('⑥ Total count rate  (Srate)\nAll energies, before any correction.', fontsize=8, loc='left')
    ax_rate.grid(alpha=0.3)
    ax_rate.tick_params(labelsize=7)

    # ── ⑦ Raw counts per IAEA window ──────────────────────────────────────────
    ax_win.plot(t, df['Sk'],  color='tab:blue',   lw=0.9, label='K   (Sk, cps)')
    ax_win.plot(t, df['Su'],  color='tab:orange',  lw=0.9, label='U   (Su, cps)')
    ax_win.plot(t, df['Sth'], color='tab:green',   lw=0.9, label='Th  (Sth, cps)')
    _shade_on_line(ax_win, t, on)
    ax_win.set_xlim(0, t_max)
    ax_win.set_xlabel('Time from start (min)', fontsize=8)
    ax_win.set_ylabel('Counts per IAEA window  (cps)', fontsize=8)
    ax_win.set_title(
        '⑦ Raw counts: Sk (K), Su (U), Sth (Th)\n'
        'NOT FSA concentrations. First look at the geological signal, without altitude or radon correction.\n'
        'Green shading = production-line segments.',
        fontsize=8, loc='left',
    )
    ax_win.legend(fontsize=8)
    ax_win.grid(alpha=0.3)
    ax_win.tick_params(labelsize=7)

    # ── Suptitle with flight statistics ───────────────────────────────────────
    pct_above = (df['Sralt_smooth'] * RALT_TO_M > max_alt_m).mean() * 100
    lt_min    = lt.min()
    fig.suptitle(
        f'SPC: Flight {flight_id}  |  {date}\n'
        f'{int(df["Srate"].notna().sum()):,} samples  ·  {t_max:.1f} min  ·  '   # blank rows (breaks between lines) not counted
        f'Mean Srate: {df["Srate"].mean():.0f} cps  ·  '
        f'{pct_above:.1f}% above altimetry threshold ({max_alt_m:.0f} m)  ·  '
        f'Min live time: {lt_min:.4f}',
        fontsize=9.5, weight='bold',
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'    → {out_path.relative_to(PROJECT_ROOT)}')


MAP_VARIABLES = [
    # (column, short name, colour bar label, file prefix)
    ('Srate', 'Total count rate', 'Srate  (cps)', 'campaign_spc_map'),
    ('Sk',    'Potassium window (K)', 'Sk  (counts per second, K window)', 'campaign_sk_map'),
    ('Su',    'Uranium window (U)', 'Su  (counts per second, U window)', 'campaign_su_map'),
    ('Sth',   'Thorium window (Th)', 'Sth  (counts per second, Th window)', 'campaign_sth_map'),
]


def plot_campaign_map(
    all_data: list[tuple[str, pd.DataFrame]],
    out_path: Path,
    filled: bool = False,
    column: str = 'Srate',
    name: str = 'Total count rate',
    label: str = 'Srate  (cps)',
) -> None:
    """
    Map of one SPC column for the whole campaign (only the selected lines, as in the GammAn CSVs).
    filled=False: one point per sample. filled=True: interpolated between the lines (60 m grid).

    column: Srate (total count rate) or one of the raw IAEA window counts Sk, Su, Sth. These are NOT
    concentrations (no dead-time, background, radon or height correction yet) and they are integer counts
    of a few cps per second, so the maps are noisy: that is the data, not the interpolation.
    Colour limits are the 2nd and 98th percentile.
    """
    combined = pd.concat([df for _, df in all_data], ignore_index=True)
    valid    = combined.dropna(subset=['Sxgps', 'Sygps', column])

    if valid.empty:
        return

    fig, ax = plt.subplots(figsize=(10, 8))
    p2, p98 = np.nanpercentile(valid[column], [2, 98])
    if filled:
        gx, gy, grid, _, _ = fill_lonlat(valid['Sxgps'], valid['Sygps'], valid[column])
        sc = ax.pcolormesh(gx, gy, grid, cmap=SURVEY_CMAP, vmin=p2, vmax=p98, shading='nearest', rasterized=True)
    else:
        sc = ax.scatter(
            valid['Sxgps'], valid['Sygps'],
            c=valid[column],
            s=0.5, cmap=SURVEY_CMAP,
            vmin=p2, vmax=p98,
            rasterized=True,
        )
    cb = plt.colorbar(sc, ax=ax, shrink=0.8)
    cb.set_label(label, fontsize=9)

    lat_mean = valid['Sygps'].mean()
    ax.set_aspect(1.0 / np.cos(np.radians(lat_mean)))
    ax.set_xlabel('Longitude  (°)', fontsize=9)
    ax.set_ylabel('Latitude  (°)', fontsize=9)
    ax.set_title(
        f'Campaign map: {name}  ({column}){"  (filled: interpolated between lines)" if filled else ""}\n'
        f'{len(all_data)} flights  ·  {len(valid):,} samples  ·  '
        f'P2–P98 range: {p2:.0f}–{p98:.0f}\n'
        'Raw window counts, before FSA: first look at coverage and signal.',
        fontsize=9,
    )
    ax.grid(alpha=0.3)
    ax.tick_params(labelsize=8)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'    → {out_path.relative_to(PROJECT_ROOT)}')


def plot_smoothing_qc(
    df: pd.DataFrame,
    flight_id: str,
    date: str,
    out_path: Path,
    window_sralt: int,
    window_env: int,
) -> None:
    """
    Dedicated 3-panel figure: raw vs. smoothed for Sralt, Sbaro, Stemp.

    X-axis is trimmed to the survey period (first to last on-line sample
    ± 10 min buffer) so the scale is not dominated by ground initialization.
    Y-axis uses P2–P98 limits to prevent outliers from compressing the signal.

    This is the figure to use for deciding whether the smoothing window is
    appropriate: not too short (leaves noise) and not too long (distorts trends).
    """
    df  = smooth_env(df, window_sralt, window_env)
    t   = _minutes(df['M2clk'])
    on  = _on_line_mask(df['Swayp'])

    # Trim x-axis to survey period ± 10 min
    on_idx = np.where(on.values)[0]
    if len(on_idx) > 0:
        x_lo = max(0.0,    t.values[on_idx[0]]  - 10.0)
        x_hi = min(t.max(), t.values[on_idx[-1]] + 10.0)
    else:
        x_lo, x_hi = 0.0, t.max()

    mask  = (t >= x_lo) & (t <= x_hi)
    t_win = t[mask].reset_index(drop=True)
    on_win = on[mask].reset_index(drop=True)

    VARS = [
        ('Sralt', 'Sralt_smooth', 'Radar altimeter  (Sralt)',
         'ft : height above ground (as recorded)', 'tab:blue',   window_sralt),
        ('Sbaro', 'Sbaro_smooth', 'Barometric pressure  (Sbaro)',
         'mBar', 'tab:cyan',    window_env),
        ('Stemp', 'Stemp_smooth', 'Air temperature  (Stemp)',
         '°C',   'tab:orange',  window_env),
    ]

    fig, axes = plt.subplots(
        3, 1, figsize=(14, 10), sharex=True,
    )
    fig.subplots_adjust(hspace=0.38, left=0.08, right=0.97, top=0.90, bottom=0.07)

    for ax, (raw_col, sm_col, title, ylabel, color, win) in zip(axes, VARS):
        raw = df[raw_col][mask].reset_index(drop=True)
        sm  = df[sm_col][mask].reset_index(drop=True)

        # Y limits: P2–P98 of the raw signal in the display window
        y_lo  = np.nanpercentile(raw.values, 2)
        y_hi  = np.nanpercentile(raw.values, 98)
        margin = max((y_hi - y_lo) * 0.20, 0.5)
        ax.set_ylim(y_lo - margin, y_hi + margin)

        ax.plot(t_win, raw, color='0.55', lw=1.0, alpha=1.0,
                label='raw', zorder=1)
        ax.plot(t_win, sm,  color=color,  lw=2.5, alpha=1.0,
                label=f'smoothed  (window {win} s)', zorder=2)

        _shade_on_line(ax, t_win, on_win)

        ax.set_ylabel(ylabel, fontsize=9)
        ax.set_title(title, fontsize=9, loc='left', weight='bold')
        ax.legend(fontsize=8, loc='upper right')
        ax.grid(alpha=0.3)
        ax.tick_params(labelsize=8)

    axes[-1].set_xlabel('Time from flight start  (min)', fontsize=9)
    axes[-1].set_xlim(x_lo, x_hi)

    fig.suptitle(
        f'Pre-GammAn smoothing QC: Flight {flight_id}  |  {date}\n'
        f'Windows: Sralt={window_sralt} s  ·  Sbaro/Stemp={window_env} s  ·  '
        f'Region: {x_lo:.0f}–{x_hi:.0f} min  ·  '
        f'Green = production-line segments',
        fontsize=10, weight='bold',
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'    → {out_path.relative_to(PROJECT_ROOT)}')


def save_spc_csvs(
    df_raw: pd.DataFrame,
    flight_id: str,
    date: str,
    inspect_root: Path,
    window_sralt: int,
    window_env: int,
) -> None:
    """
    Save raw and smoothed SPC scalar data as CSV files, in step_2_inspect_flights/<date>/tables/.
    These are for LOOKING at the smoothing only; they are NOT the input of GammAn
    (that is step_3_gamman_input/<date>/flight_X/SPC_gamman_ready.csv, written by make_gamman_input.py).

    Two files per flight:
      _spc_raw.csv    : scalar columns as they come out of read_spc
      _spc_smooth.csv : same, plus Sralt_smooth, Sbaro_smooth, Stemp_smooth

    Let you visually compare what goes into GammAn before and after
    smoothing, and check that the chosen window is appropriate.
    Note: these are not GammAn's input files (that also needs the
    Sbin spectrum: handled by export_gamman.py).
    """
    out_dir = inspect_root / date / 'tables'
    out_dir.mkdir(parents=True, exist_ok=True)

    raw_path = out_dir / f'flight_{flight_id}_spc_raw.csv'
    df_raw.drop(columns=[c for c in df_raw.columns if c.endswith('_smooth')]).to_csv(raw_path, index=False)

    df_smooth = smooth_env(df_raw, window_sralt, window_env)
    sm_path   = out_dir / f'flight_{flight_id}_spc_smooth.csv'
    df_smooth.to_csv(sm_path, index=False)

    print(f'    CSV raw    → {raw_path.relative_to(PROJECT_ROOT)}')
    print(f'    CSV smooth → {sm_path.relative_to(PROJECT_ROOT)}')


def main(
    target_date: str | None = None,
    target_flight: str | None = None,
    maps_only: bool = False,
    whole_flight: bool = False,
) -> None:
    cfg      = load_config()
    campaign = cfg['campaign']['name']
    run_name = cfg['campaign']['run_name']
    raw_root = paths.raw_dir(cfg)
    out_root = paths.step_dir(cfg, 'm03', paths.M3_INSPECT_FLIGHTS)

    rad_cfg      = cfg.get('radiometry', {})
    window_sralt = int(rad_cfg.get('smooth_window_sralt', 5))
    window_env   = int(rad_cfg.get('smooth_window_env', 5))
    max_alt_m    = float(rad_cfg.get('max_altitude_m', 160.0))   # same key as the M1 detail view

    print(f'Campaign : {campaign}')
    print(f'Run      : {run_name}')
    print(f'Smooth   : Sralt={window_sralt} s  Env={window_env} s  MaxAlt={max_alt_m} m')

    date_dirs = sorted(d for d in raw_root.iterdir() if d.is_dir())
    if target_date:
        date_dirs = [d for d in date_dirs if d.name == target_date]
    if not date_dirs:
        print('No date folders found.')
        return

    all_data = []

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
            print(f'  {spc_path.name}', end='  ')

            df = read_spc(spc_path)
            if df.empty:
                print('[empty: skipping]')
                continue

            if not whole_flight:
                # smooth the whole flight, then keep only the selected survey lines (no turns / transits)
                clocks = selected_clocks(cfg, date, flight_id)
                if clocks is None:
                    print('[skipped: no selected line in this flight]')
                    continue
                n_all = len(df)
                df = clip_to_lines(smooth_env(df, window_sralt, window_env), clocks)
                print(f'only the selected lines: {len(df):,} of {n_all:,} rows  ·  ', end='')
            t_min = (df['M2clk'].max() - df['M2clk'].min()) / 60_000
            print(
                f'{len(df):,} rows  ·  {t_min:.1f} min  ·  '
                f'Sralt: {df["Sralt"].min() * RALT_TO_M:.1f}–{df["Sralt"].max() * RALT_TO_M:.1f} m  ·  '
                f'Srate: {df["Srate"].mean():.0f} cps'
            )

            if not maps_only:
                # Figura 1: overview completo del vuelo (5 paneles)
                out_path = out_root / date / f'flight_{flight_id}_spc.png'
                plot_flight(break_gaps(df), flight_id, date, out_path,
                            window_sralt, window_env, max_alt_m)

                # Figure 2: smoothing QC (Sralt, Sbaro, Stemp)
                smooth_path = out_root / date / f'flight_{flight_id}_smooth_qc.png'
                plot_smoothing_qc(break_gaps(df), flight_id, date, smooth_path,
                                  window_sralt, window_env)

                # CSVs: raw and smoothed for comparison
                save_spc_csvs(df, flight_id, date, out_root,
                              window_sralt, window_env)

            all_data.append((flight_id, df))

    if not target_flight and len(all_data) > 1:
        print(f'\n  Campaign map...')
        for column, name, label, prefix in MAP_VARIABLES:
            plot_campaign_map(all_data, out_root / 'maps_points' / f'{prefix}.png',
                              column=column, name=name, label=label)
            plot_campaign_map(all_data, out_root / 'maps_filled' / f'{prefix}_filled.png',
                              filled=True, column=column, name=name, label=label)

    print(f'\nDone.  {out_root}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='M3 SPC inspection')
    parser.add_argument('date',   nargs='?', default=None,
                        help='One day only  (DD.MM.YYYY)')
    parser.add_argument('flight', nargs='?', default=None,
                        help='One flight only  (e.g. 00447)')
    parser.add_argument('--maps-only', action='store_true',
                        help='Only the campaign maps (points and filled): skip the per-flight figures and CSVs')
    parser.add_argument('--whole-flight', action='store_true',
                        help='Do not clip: use the complete flight (turns and transits included)')
    args = parser.parse_args()
    main(target_date=args.date, target_flight=args.flight, maps_only=args.maps_only,
         whole_flight=args.whole_flight)
