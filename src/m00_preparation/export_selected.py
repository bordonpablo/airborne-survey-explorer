"""
Module 0 — Export selected lines.

Reads line_selection.csv (rows where selected=True), pulls the corresponding
valid (line_valid=True) rows from the prepared parquets, and writes them out
in three formats for use outside this pipeline:

  1. GeoPackage — for visual QC in QGIS. 'selected_points' (every valid
     sample, all columns kept as attributes) and 'selected_lines' (one
     LineString per line), both carrying a `line_id` field so they can be
     styled/filtered per line.
  2. CSV        — every column present in the prepared parquet, one row per
     valid sample, for all selected segments combined.
  3. XYZ        — the same data as a native Geosoft XYZ text file ('/' channel
     header, 'LINE <id>' tags, space-separated, '*' for missing), which Oasis
     Montaj imports with Data > Import > XYZ, no wizard. Text columns are
     converted to numbers (date -> flight_date YYYYMMDD) or dropped. Geosoft's
     binary .gdb needs the proprietary GX API (geosoft.gxpy) and an Oasis
     Montaj license, so it is not written here; this is the portable equivalent.
  4. QGIS project (.qgs) next to the GeoPackage, so QGIS opens it with the
     layers loaded (selected_points ticked, selected_lines unticked).

Usage:
    python -m src.m00_preparation.export_selected              # everything
    python -m src.m00_preparation.export_selected production   # line_id 1xxxx only
    python -m src.m00_preparation.export_selected tielines      # line_id 3xxxx only

Output: runs/<campaign>/<run_name>/m00_preparation/step_5_export/<all|production|tielines>/
"""

import sys
import uuid
from pathlib import Path

import pandas as pd
import geopandas as gpd
import yaml
from shapely.geometry import LineString

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils import paths
from src.utils.dates import parse_flight_date
from src.m00_preparation.export_qgis import build_survey_plan

CRS_WGS84 = 'EPSG:4326'


def load_config() -> dict:
    with open(PROJECT_ROOT / 'config' / 'project.yaml') as f:
        return yaml.safe_load(f)


def load_selected_data(
    parquet_root: Path,
    sel_path: Path,
    line_type: str | None = None,
) -> pd.DataFrame:
    """
    Load valid rows for every (flight_id, line_id) marked selected=True in
    line_selection.csv (sel_path), from the prepared parquets under parquet_root.

    line_type : None (everything), 'production' (line_id 1xxxx) or
                'tielines' (line_id 3xxxx) — matches TestSurveyNav.csv's own
                numbering convention (production lines E-W spaced 250 m,
                tie lines N-S spaced 1500 m).
    """
    if not sel_path.exists():
        raise FileNotFoundError(
            f"line_selection.csv not found at {sel_path}\n"
            "Run build_line_selection.py first."
        )
    selection = pd.read_csv(sel_path, dtype={'flight_id': str, 'line_id': int})
    selection = selection[selection['selected'] == True]
    if line_type == 'production':
        selection = selection[selection['line_id'] // 10000 == 1]
    elif line_type == 'tielines':
        selection = selection[selection['line_id'] // 10000 == 3]
    if selection.empty:
        raise ValueError("No rows are marked selected=True in line_selection.csv"
                          + (f" for line_type={line_type!r}" if line_type else ""))

    parts = []
    for _, row in selection.iterrows():
        pq_path = parquet_root / row['date'] / f"flight_{row['flight_id']}_prepared.parquet"
        if not pq_path.exists():
            print(f"  Skipping {row['date']}/{row['flight_id']} line {row['line_id']}: parquet not found")
            continue
        df = pd.read_parquet(pq_path)
        seg = df[(df['line_id'] == row['line_id']) & df['line_valid']].copy()
        if seg.empty:
            print(f"  Skipping {row['date']}/{row['flight_id']} line {row['line_id']}: no valid rows")
            continue
        seg['date'] = row['date']
        parts.append(seg)
        print(f"  Loaded {row['date']}/{row['flight_id']} line {row['line_id']}  ({len(seg):,} rows)")

    if not parts:
        raise ValueError("No data loaded for any selected line — nothing to export.")
    return pd.concat(parts, ignore_index=True)


def _sanitise_for_gpkg(df: pd.DataFrame) -> pd.DataFrame:
    """Cast pandas nullable dtypes to plain types fiona can write to GeoPackage."""
    df = df.copy()
    if 'date' in df.columns:
        # 'date' holds the DD.MM.YYYY folder name as plain text; OGR tries to
        # interpret a field literally named 'date' as a Date type and fails
        # on that format, so it's renamed for the GIS output only.
        df = df.rename(columns={'date': 'flight_date'})
    if 'line_id' in df.columns:
        df['line_id'] = df['line_id'].astype(str).replace({'<NA>': '', 'nan': ''})
    for col in df.columns:
        if col == 'line_id':
            continue
        dtype = df[col].dtype
        if not pd.api.types.is_extension_array_dtype(dtype):
            continue
        if pd.api.types.is_numeric_dtype(dtype) or pd.api.types.is_bool_dtype(dtype):
            # nullable numeric/boolean (Int64, boolean, ...) -> plain float64
            df[col] = df[col].astype('float64')
        else:
            # text extension dtypes (e.g. string[pyarrow]) -> plain object/str
            df[col] = df[col].astype(object)
    return df


def build_points(df: pd.DataFrame) -> gpd.GeoDataFrame:
    """Every valid sample as a Point, all columns kept as attributes."""
    valid = _sanitise_for_gpkg(df.dropna(subset=['Xgps', 'Ygps']))
    geometry = gpd.points_from_xy(valid['Xgps'], valid['Ygps'])
    return gpd.GeoDataFrame(valid.reset_index(drop=True), geometry=geometry, crs=CRS_WGS84)


def build_lines(df: pd.DataFrame) -> gpd.GeoDataFrame:
    """One LineString per (flight_id, line_id, date) segment."""
    rows = []
    for (fid, lid, date), seg in df.groupby(['flight_id', 'line_id', 'date'], sort=False):
        seg_sorted = seg.dropna(subset=['Xgps', 'Ygps']).sort_values('M3clk')
        if len(seg_sorted) < 2:
            continue
        coords = list(zip(seg_sorted['Xgps'], seg_sorted['Ygps']))
        rows.append({
            'flight_id': fid,
            'line_id': int(lid),
            'flight_date': date,
            'n_points': len(seg_sorted),
            'ralt_mean': seg_sorted['Ralt'].mean() if 'Ralt' in seg_sorted.columns else None,
            'geometry': LineString(coords),
        })
    if not rows:
        return gpd.GeoDataFrame(
            columns=['flight_id', 'line_id', 'flight_date', 'n_points', 'ralt_mean', 'geometry'],
            geometry='geometry', crs=CRS_WGS84,
        )
    return gpd.GeoDataFrame(rows, crs=CRS_WGS84)


def _numeric_for_xyz(df: pd.DataFrame) -> pd.DataFrame:
    """
    Keep only what a Geosoft XYZ file can hold: numbers.

    Montaj reads every channel of an XYZ file as numeric, so text columns would break the
    import. 'date' (DD.MM.YYYY folder name) becomes the number flight_date = YYYYMMDD,
    booleans become 0/1, and any other non-numeric column is dropped.
    """
    out = df.drop(columns=['geometry'], errors='ignore').copy()
    if 'date' in out.columns:
        out['flight_date'] = out['date'].map(lambda d: int(parse_flight_date(d).strftime('%Y%m%d')))
        out = out.drop(columns='date')
    for col in out.columns:
        if pd.api.types.is_bool_dtype(out[col]):
            out[col] = out[col].astype(int)
        elif not pd.api.types.is_numeric_dtype(out[col]):
            converted = pd.to_numeric(out[col], errors='coerce')
            if converted.notna().any():
                out[col] = converted
            else:
                print(f"  XYZ: dropping non-numeric column '{col}'")
                out = out.drop(columns=col)
    return out


def write_xyz(df: pd.DataFrame, out_path: Path) -> None:
    """
    Write a native Geosoft XYZ file: Oasis Montaj imports it with Data > Import > XYZ,
    no wizard to configure.

    Format (Geosoft ASCII XYZ):
        / channel_1 channel_2 ...        one line starting with '/', the channel names
        LINE 10010                       tag that starts a new line of the database
         v1 v2 ...                       one row per sample, separated by spaces
    Missing values are written as '*' (Geosoft dummy). Rows are sorted by M3clk
    (acquisition time) inside each (flight_id, line_id, date) segment.
    """
    cols_df = _numeric_for_xyz(df)
    cols = list(cols_df.columns)
    if any(' ' in c for c in cols):
        raise ValueError("A channel name has a space; Geosoft XYZ needs one word per channel.")
    with open(out_path, 'w') as f:
        f.write('/ ' + ' '.join(cols) + '\n')
        for _, seg in df.groupby(['flight_id', 'line_id', 'date'], sort=True):
            seg = seg.sort_values('M3clk')
            f.write(f"LINE {int(seg['line_id'].iloc[0])}\n")
            cols_df.loc[seg.index, cols].to_csv(
                f, header=False, index=False, sep=' ', na_rep='*',
                float_format='%.10g', lineterminator='\n')
    print(f"Saved: {out_path}  (Geosoft XYZ, {len(cols)} channels)")


def write_qgis_project(gpkg_path: Path, points: gpd.GeoDataFrame, utm_crs: str) -> Path:
    """
    Write a .qgs next to the GeoPackage so QGIS opens it with the layers already loaded
    (same idea as M0 step 2), grouped BY DAY:

        survey_plan                 the planned lines, once, ticked, as the base to compare with
        <date>                      one group per flight day (tick/untick the whole day)
            selected_lines          unticked (tick it to see the line geometry)
            selected_points         ticked, one colour per flight, transparent stroke

    The layers of a day are not copies: each points to the same GeoPackage layer with a
    subset filter on flight_date, so the file does not grow. Paths are relative to the .qgs.
    """
    from xml.etree.ElementTree import SubElement
    from src.m00_preparation.export_qgis import (
        _crs_element, new_project_root, write_project, add_point_renderer, POINT_STYLED_LAYERS,
        add_basemap, flight_color,
    )

    root = new_project_root(utm_crs, tuple(points.total_bounds))
    tree_root = SubElement(root, 'layer-tree-group')
    SubElement(tree_root, 'custom-order', enabled='0')
    projectlayers = SubElement(root, 'projectlayers')

    plan_id = f'survey_plan_{uuid.uuid4().hex}'
    plan_source = f'./{gpkg_path.name}|layername=survey_plan'
    SubElement(tree_root, 'layer-tree-layer', id=plan_id, name='survey_plan',
               checked='Qt::Checked', expanded='0', providerKey='ogr', source=plan_source)
    pl = SubElement(projectlayers, 'maplayer', type='vector', geometry='Line')
    SubElement(pl, 'id').text = plan_id
    SubElement(pl, 'datasource').text = plan_source
    SubElement(pl, 'layername').text = 'survey_plan'
    SubElement(pl, 'provider', encoding='UTF-8').text = 'ogr'
    SubElement(pl, 'srs').append(_crs_element(utm_crs))
    SubElement(pl, 'layerGeometryType').text = '1'

    days = sorted(points['flight_date'].unique(), key=lambda d: (parse_flight_date(d), d))
    # One colour per flight, by order over the whole campaign (consecutive flights differ)
    flights_sorted = sorted({(d, f) for d, f in zip(points['flight_date'], points['flight_id'])},
                            key=lambda df: (parse_flight_date(df[0]), df[0], df[1]))
    flight_rank = {fl: k for k, fl in enumerate(flights_sorted)}
    for day in days:
        day_group = SubElement(tree_root, 'layer-tree-group',
                               name=day, checked='Qt::Checked', expanded='0')
        SubElement(day_group, 'custom-order', enabled='0')
        subset = f"\"flight_date\" = '{day}'"
        for name, geom_str, geom_int, checked in (
            ('selected_lines',  'Line',  1, 'Qt::Unchecked'),
            ('selected_points', 'Point', 0, 'Qt::Checked'),
        ):
            layer_id = f'{name}_{uuid.uuid4().hex}'
            source = f'./{gpkg_path.name}|layername={name}|subset={subset}'
            SubElement(day_group, 'layer-tree-layer', id=layer_id, name=name, checked=checked,
                       expanded='0', providerKey='ogr', source=source)
            ml = SubElement(projectlayers, 'maplayer', type='vector', geometry=geom_str)
            SubElement(ml, 'id').text = layer_id
            SubElement(ml, 'datasource').text = source
            SubElement(ml, 'layername').text = name
            SubElement(ml, 'provider', encoding='UTF-8').text = 'ogr'
            SubElement(ml, 'srs').append(_crs_element(CRS_WGS84))
            SubElement(ml, 'layerGeometryType').text = str(geom_int)
            if name in POINT_STYLED_LAYERS:
                cats = [(str(f), flight_color(flight_rank[(d, f)]))
                        for d, f in flights_sorted if d == day]
                add_point_renderer(ml, categories=cats, attr='flight_id')

    add_basemap(tree_root, projectlayers)      # last = drawn at the bottom
    return write_project(root, gpkg_path.with_suffix('.qgs'))


def export_selected(line_type: str | None = None) -> None:
    """
    line_type : None (default, everything), 'production' or 'tielines' — see
                load_selected_data(). Filtered runs get a filename suffix so
                they never overwrite the full export.
    """
    cfg = load_config()
    campaign = cfg['campaign']['name']
    run_name = cfg['campaign']['run_name']
    parquet_root = paths.m00_parquets(paths.run_dir(cfg))
    # One subfolder per export type, so the three never mix: all / production / tielines
    out_dir = paths.step_dir(cfg, 'm00', paths.M0_EXPORT) / (line_type or 'all')
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = f'_{line_type}' if line_type else ''

    print(f"Campaign  : {campaign}")
    print(f"Run       : {run_name}")
    print(f"Line type : {line_type or 'all (production + tielines)'}")
    print("Loading selected lines...")
    df = load_selected_data(parquet_root, paths.line_selection_path(cfg), line_type)
    print(f"  {len(df):,} total valid rows across {df['line_id'].nunique()} lines")

    # ---- 1. GeoPackage -----------------------------------------------------
    gpkg_path = out_dir / f'{campaign}_selected{suffix}.gpkg'
    print("Building GeoPackage layers...")
    points = build_points(df)
    lines  = build_lines(df)
    points.to_file(gpkg_path, layer='selected_points', driver='GPKG')
    lines.to_file(gpkg_path, layer='selected_lines', driver='GPKG')
    # The planned survey (TestSurveyNav.csv) as a base layer to compare against what was flown
    utm_crs = paths.projection(cfg)
    survey_plan = build_survey_plan(paths.survey_nav_path(cfg), utm_crs)
    survey_plan.to_file(gpkg_path, layer='survey_plan', driver='GPKG')
    print(f"Saved: {gpkg_path}  (layers: selected_points, selected_lines, survey_plan)")
    qgs_path = write_qgis_project(gpkg_path, points, utm_crs)
    print(f"Saved: {qgs_path}  (QGIS project: open this file)")

    # ---- 2. CSV --------------------------------------------------------------
    csv_path = out_dir / f'{campaign}_selected{suffix}.csv'
    df.to_csv(csv_path, index=False)
    print(f"Saved: {csv_path}  ({len(df):,} rows)")

    # ---- 3. Oasis Montaj-compatible XYZ ---------------------------------------
    xyz_path = out_dir / f'{campaign}_selected{suffix}.xyz'
    write_xyz(df, xyz_path)


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    if arg not in (None, 'production', 'tielines'):
        print("Usage: python -m src.m00_preparation.export_selected [production|tielines]")
        sys.exit(1)
    export_selected(arg)
