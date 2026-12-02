"""
Single place that defines where everything of a processing run lives.

One run = one folder, so a run can be opened, copied, compared or deleted as a unit:

    data/raw/<campaign>/...                 raw flight data (shared, read-only, never moved)
    data/reference/...                      specialist / reference material (never moved)

    runs/<campaign>/<run_name>/             EVERYTHING of one run
    ├── config.yaml                         snapshot of config/project.yaml
    ├── line_selection.csv                  M0 -> M1/M2/M3 bridge
    ├── interim/                            intermediate data (parquets, GammAn files)
    │   ├── m00/<date>/flight_<N>_prepared.parquet
    │   └── m03_gamman/...
    ├── m00/                                M0 results: maps, GeoPackages, inspection figures
    ├── m01/                                M1 results: qc_report.csv, detail per line
    ├── m02/                                M2 results
    └── m03/                                M3 results

Campaign and run name come from config/project.yaml (campaign.name, campaign.run_name).
The functions only build paths: they never create folders, so importing or calling them
has no side effects. Create folders where files are written (mkdir(parents=True)).

Show the layout of the active run:
    python -m src.utils.paths
"""

from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RUNS_ROOT = PROJECT_ROOT / 'runs'


def load_config() -> dict:
    """Read config/project.yaml."""
    with open(PROJECT_ROOT / 'config' / 'project.yaml', encoding='utf-8') as f:
        return yaml.safe_load(f)


# --- Inputs that live outside the run (never moved) -------------------------------------

def raw_dir(cfg: dict) -> Path:
    """Raw flight data of the active campaign (campaign.raw_data_path)."""
    return PROJECT_ROOT / cfg['campaign']['raw_data_path']


def survey_nav_path(cfg: dict) -> Path:
    """TestSurveyNav.csv of the active campaign (campaign.survey_nav_path)."""
    return PROJECT_ROOT / cfg['campaign']['survey_nav_path']


def reference_dir() -> Path:
    """Specialist / reference material."""
    return PROJECT_ROOT / 'data' / 'reference'


# --- Everything that belongs to one run -------------------------------------------------

def run_dir(cfg: dict) -> Path:
    """runs/<campaign>/<run_name>/ : the folder with everything of this run."""
    return RUNS_ROOT / cfg['campaign']['name'] / cfg['campaign']['run_name']


def interim_dir(cfg: dict) -> Path:
    """Intermediate data of the run (parquets, GammAn input/output)."""
    return run_dir(cfg) / 'interim'


def module_dir(cfg: dict, module: str) -> Path:
    """Results of one module: module is 'm00', 'm01', 'm02' or 'm03'."""
    return run_dir(cfg) / module


def line_selection_path(cfg: dict) -> Path:
    """The line_selection.csv of the run."""
    return run_dir(cfg) / 'line_selection.csv'


def config_snapshot_path(cfg: dict) -> Path:
    """Where prepare saves the copy of project.yaml used by the run."""
    return run_dir(cfg) / 'config.yaml'


def prepared_parquet(cfg: dict, date: str, flight_id: str) -> Path:
    """interim/m00/<date>/flight_<flight_id>_prepared.parquet"""
    return interim_dir(cfg) / 'm00' / date / f'flight_{flight_id}_prepared.parquet'


if __name__ == '__main__':
    cfg = load_config()
    print(f"Campaign : {cfg['campaign']['name']}")
    print(f"Run      : {cfg['campaign']['run_name']}\n")
    rows = [
        ('raw data',         raw_dir(cfg)),
        ('survey nav',       survey_nav_path(cfg)),
        ('reference',        reference_dir()),
        ('RUN FOLDER',       run_dir(cfg)),
        ('  config snapshot', config_snapshot_path(cfg)),
        ('  line_selection', line_selection_path(cfg)),
        ('  interim',        interim_dir(cfg)),
        ('  m00 results',    module_dir(cfg, 'm00')),
        ('  m01 results',    module_dir(cfg, 'm01')),
        ('  m02 results',    module_dir(cfg, 'm02')),
        ('  m03 results',    module_dir(cfg, 'm03')),
        ('  parquet example', prepared_parquet(cfg, '<date>', '<flight>')),
    ]
    for label, path in rows:
        print(f"{label:<18} {path}")
