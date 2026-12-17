"""
Single place that defines where everything of a processing run lives.

One run = one folder. Inside it, one folder per module (long name, same as the code folder)
and one subfolder per step (numbered like the README of the module):

    data/raw/<campaign>/...                 raw flight data (shared, read-only, never moved)
    data/reference/<area>/...                   specialist / reference material (never moved)

    runs/<campaign>/<run_name>/
    ├── config.yaml                         snapshot of config/project.yaml
    ├── m00_preparation/
    │   ├── step_1_prepare/<date>/flight_<N>_prepared.parquet     the prepared data
    │   ├── step_2_qgis/                    GeoPackages to verify in QGIS
    │   ├── step_3_inspect/<date>/          one figure per line
    │   ├── step_4_line_selection/          line_selection.csv: the file you edit by hand
    │   └── step_5_export/<all|production|tielines>/    selected lines: .gpkg / .csv / .xyz
    ├── m01_qc/
    │   ├── step_1_scan/                    qc_report.csv
    │   └── step_2_detail/<date>/flight_<N>_line_<L>/    detail.png + README.md
    ├── m02_magnetics/
    │   ├── data/<date>/flight_<N>_m02.parquet           grows column by column, step by step
    │   └── step_<NN>_<name>/               results of each correction step
    ├── m03_radiometry/
    │   ├── step_1_inspect_lines/           per-line figures, summary, K/U/Th maps
    │   ├── step_2_inspect_flights/         per-flight SPC figures
    │   ├── step_3_gamman_input/<date>/     files to import in GammAn
    │   ├── step_4_gamman_output/           GammAn results (manual)
    │   └── step_5_levelling/               despike + levelling (pending)
    └── m04_gridding/
        ├── step_1_grid/                    Mag_Final.tif (the gridded anomaly) + grid_info.json
        └── step_2_products/                RTP, analytic signal, gradients, tilt (.tif) + quick-look map

Every folder name is a constant below: renaming a step is a change in this file only.
Campaign and run name come from config/project.yaml (campaign.name, campaign.run_name).
The functions only build paths; they never create folders. Create them where files are written.

Show the layout of the active run:
    python -m src.utils.paths
"""

import os
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RUNS_ROOT = PROJECT_ROOT / 'runs'

# Module folders (same names as the folders in src/)
MODULE_DIRS = {
    'm00': 'm00_preparation',
    'm01': 'm01_qc',
    'm02': 'm02_magnetics',
    'm03': 'm03_radiometry',
    'm04': 'm04_gridding',
}

# Step folders. The number is the step number of the module README.
M0_PREPARE = 'step_1_prepare'          # parquets (the prepared data)
M0_QGIS = 'step_2_qgis'
M0_INSPECT = 'step_3_inspect'
M0_LINE_SELECTION = 'step_4_line_selection'   # line_selection.csv (the file you edit by hand)
M0_EXPORT = 'step_5_export'
M1_SCAN = 'step_1_scan'
M1_DETAIL = 'step_2_detail'
M2_DATA = 'data'                       # parquets of M2 (one per flight, updated by every step)
M3_INSPECT_LINES = 'step_1_inspect_lines'
M3_INSPECT_FLIGHTS = 'step_2_inspect_flights'
M3_GAMMAN_INPUT = 'step_3_gamman_input'
M3_GAMMAN_OUTPUT = 'step_4_gamman_output'
M4_GRID = 'step_1_grid'                # Mag_Final.tif + grid_info.json
M4_PRODUCTS = 'step_2_products'        # derived products (.tif) + quick-look map


def load_config() -> dict:
    """Read config/project.yaml, or the file named in the PROJECT_CONFIG environment variable (e.g. config/project_mandalgobi.yaml)."""
    with open(PROJECT_ROOT / os.environ.get('PROJECT_CONFIG', 'config/project.yaml'), encoding='utf-8') as f:
        return yaml.safe_load(f)


# --- Inputs that live outside the run (never moved) -------------------------------------

def raw_dir(cfg: dict) -> Path:
    """Raw flight data of the active campaign (campaign.raw_data_path)."""
    return PROJECT_ROOT / cfg['campaign']['raw_data_path']


def survey_nav_path(cfg: dict) -> Path:
    """TestSurveyNav.csv of the active campaign (campaign.survey_nav_path)."""
    return PROJECT_ROOT / cfg['campaign']['survey_nav_path']


def projection(cfg: dict) -> str:
    """
    UTM CRS of the campaign (e.g. 'EPSG:32648').

    The source of truth is the UTMZone record of the campaign's TestSurveyNav.csv, because the
    plan coordinates are written in that zone. campaign.projection in project.yaml is only a
    fallback (used if the file has no readable zone); if both exist and differ, a warning is
    printed and the one from the file is used.
    """
    from src.m00_preparation.read_survey_nav import read_survey_crs
    from_file = read_survey_crs(survey_nav_path(cfg))
    from_yaml = cfg['campaign'].get('projection')
    if from_file is None:
        if from_yaml is None:
            raise ValueError("No UTM zone: TestSurveyNav.csv has no UTMZone record and "
                             "campaign.projection is not set in project.yaml.")
        return from_yaml
    if from_yaml and from_yaml != from_file:
        print(f"Warning: project.yaml says {from_yaml} but TestSurveyNav.csv says {from_file}; "
              f"using {from_file} (from the navfile).")
    return from_file


def reference_dir() -> Path:
    """Specialist / reference material."""
    return PROJECT_ROOT / 'data' / 'reference'


# --- Everything that belongs to one run -------------------------------------------------

def run_dir(cfg: dict) -> Path:
    """runs/<campaign>/<run_name>/ : the folder with everything of this run."""
    return RUNS_ROOT / cfg['campaign']['name'] / cfg['campaign']['run_name']


def module_dir(cfg: dict, module: str) -> Path:
    """Folder of one module: module is 'm00', 'm01', 'm02', 'm03' or 'm04' (long name on disk)."""
    return run_dir(cfg) / MODULE_DIRS[module]


def step_dir(cfg: dict, module: str, step: str) -> Path:
    """Folder of one step, e.g. step_dir(cfg, 'm00', M0_QGIS)."""
    return module_dir(cfg, module) / step


def line_selection_path(cfg: dict) -> Path:
    """The line_selection.csv of the run (M0, step 4)."""
    return step_dir(cfg, 'm00', M0_LINE_SELECTION) / 'line_selection.csv'


def config_snapshot_path(cfg: dict) -> Path:
    """Where prepare saves the copy of project.yaml used by the run."""
    return run_dir(cfg) / 'config.yaml'


# --- Parquets. These take the run folder (Path) so any function can use them ------------

def m00_parquets(run_root: Path) -> Path:
    """Folder with the prepared parquets of M0: <date>/flight_<N>_prepared.parquet"""
    return run_root / MODULE_DIRS['m00'] / M0_PREPARE


def m02_parquets(run_root: Path) -> Path:
    """Folder with the parquets of M2: <date>/flight_<N>_m02.parquet"""
    return run_root / MODULE_DIRS['m02'] / M2_DATA


def prepared_parquet(cfg: dict, date: str, flight_id: str) -> Path:
    """Prepared parquet of one flight (M0, step 1)."""
    return m00_parquets(run_dir(cfg)) / date / f'flight_{flight_id}_prepared.parquet'


if __name__ == '__main__':
    cfg = load_config()
    print(f"Campaign : {cfg['campaign']['name']}")
    print(f"Run      : {cfg['campaign']['run_name']}\n")
    rows = [
        ('raw data',          raw_dir(cfg)),
        ('survey nav',        survey_nav_path(cfg)),
        ('reference',         reference_dir()),
        ('RUN FOLDER',        run_dir(cfg)),
        ('  config snapshot', config_snapshot_path(cfg)),
        ('  M0 parquets',     m00_parquets(run_dir(cfg))),
        ('  M0 line_selection', line_selection_path(cfg)),
        ('  M0 qgis',         step_dir(cfg, 'm00', M0_QGIS)),
        ('  M0 inspect',      step_dir(cfg, 'm00', M0_INSPECT)),
        ('  M0 export',       step_dir(cfg, 'm00', M0_EXPORT)),
        ('  M1 scan',         step_dir(cfg, 'm01', M1_SCAN)),
        ('  M1 detail',       step_dir(cfg, 'm01', M1_DETAIL)),
        ('  M2 parquets',     m02_parquets(run_dir(cfg))),
        ('  M2 steps',        module_dir(cfg, 'm02')),
        ('  M3 inspect lines', step_dir(cfg, 'm03', M3_INSPECT_LINES)),
        ('  M3 inspect flights', step_dir(cfg, 'm03', M3_INSPECT_FLIGHTS)),
        ('  M3 GammAn input',  step_dir(cfg, 'm03', M3_GAMMAN_INPUT)),
        ('  M3 GammAn output', step_dir(cfg, 'm03', M3_GAMMAN_OUTPUT)),
        ('  M4 grid',         step_dir(cfg, 'm04', M4_GRID)),
        ('  M4 products',     step_dir(cfg, 'm04', M4_PRODUCTS)),
    ]
    for label, path in rows:
        print(f"{label:<20} {path}")
