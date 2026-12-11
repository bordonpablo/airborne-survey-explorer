"""
Module 0: QGIS export.

Builds a GeoPackage with four layers for visual verification in QGIS. (An optional .qgs
project grouped by day/flight exists in the code but is switched off, see WRITE_QGS.)

  survey_plan  : planned survey lines from TestSurveyNav.csv (campaign UTM zone, from project.yaml)
  flight_tracks: all GPS positions point by point, complete flight (WGS84)
  line_points  : valid on-line points only (line_valid=True), point by point (WGS84)
  flight_lines : valid on-line segments as LineStrings (WGS84)

Output: runs/<campaign>/<run_name>/m00_preparation/step_2_qgis/<campaign>.gpkg (or <date>/<date>.gpkg, <date>/<flight>.gpkg)
The .qgs is written next to each .gpkg (full and _light).
Re-running with the same scope overwrites the previous files.

Usage:
    python -m src.m00_preparation.export_qgis
    python -m src.m00_preparation.export_qgis 22.04.2022
    python -m src.m00_preparation.export_qgis 22.04.2022 00447
"""

import io
import sys
import uuid
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree, indent

import pandas as pd
import geopandas as gpd
from shapely.geometry import LineString

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

import yaml
from src.utils import paths
from src.m00_preparation.read_survey_nav import read_survey_nav

CRS_WGS84 = 'EPSG:4326'
# The UTM CRS of the campaign is read from project.yaml (campaign.projection),
# e.g. EPSG:32648 (zone 48N) or EPSG:32647 (zone 47N).

TRACK_COLS = ['flight_id', 'line_id', 'line_valid', 'M3clk', 'time_s',
              'Xgps', 'Ygps', 'Ralt', 'Mag1', 'Mag2',
              'Roll', 'Pitch', 'Yaw', 'Sk', 'Su', 'Sth']

# Columns kept in the lightweight GeoPackage (fast to load in QGIS)
SLIM_COLS = ['date', 'flight_id', 'line_id']

# (layer_name, geometry_type_str, geometry_type_int, crs; None = campaign UTM CRS)
_LAYERS = [
    ('survey_plan',   'Line',  1, None),
    ('flight_lines',  'Line',  1, CRS_WGS84),
    ('line_points',   'Point', 0, CRS_WGS84),
    ('flight_tracks', 'Point', 0, CRS_WGS84),
]

# Layers of each flight in the QGIS project (survey_plan is shared, outside the day groups),
# and which of them are ticked (drawn) when the project opens. flight_tracks (all GPS
# points) is heavy, so it opens unticked; tick it next to line_points (valid points only)
# to see the effect of the turn filter.
FLIGHT_LAYERS  = ['flight_lines', 'line_points', 'flight_tracks']

# Write the .qgs project (layers grouped by day and flight, ready to open in QGIS).
WRITE_QGS = True
CHECKED_LAYERS = {'survey_plan', 'line_points'}   # the valid points are drawn on opening; flight_lines
                                                    # and flight_tracks start unticked: tick them to compare


def load_config() -> dict:
    with open(PROJECT_ROOT / 'config' / 'project.yaml') as f:
        return yaml.safe_load(f)


def build_survey_plan(nav_path: Path, crs: str) -> gpd.GeoDataFrame:
    """Planned survey lines as LineStrings in the campaign UTM CRS."""
    nav = read_survey_nav(nav_path)
    geometries = [
        LineString([(row.E_start, row.N_start), (row.E_end, row.N_end)])
        for _, row in nav.iterrows()
    ]
    return gpd.GeoDataFrame(nav, geometry=geometries, crs=crs)


def load_parquets(
    parquet_root: Path,
    target_date: str | None = None,
    target_flight: str | None = None,
) -> pd.DataFrame:
    """Load prepared parquet files, optionally filtered by date and flight."""
    if target_date and target_flight:
        candidates = [parquet_root / target_date / f'flight_{target_flight}_prepared.parquet']
    elif target_date:
        candidates = sorted((parquet_root / target_date).glob('flight_*_prepared.parquet'))
    else:
        candidates = sorted(parquet_root.rglob('flight_*_prepared.parquet'))

    parts = []
    for pq in candidates:
        if not pq.exists():
            print(f"  Not found: {pq}")
            continue
        available = pd.read_parquet(pq).columns.tolist()
        cols = [c for c in TRACK_COLS if c in available]
        df = pd.read_parquet(pq, columns=cols)
        df['date'] = pq.parent.name
        parts.append(df)
        print(f"  Loaded {pq.parent.name}/{pq.name}  ({len(df):,} rows)")

    if not parts:
        raise FileNotFoundError(f"No parquet files found under {parquet_root}")
    return pd.concat(parts, ignore_index=True)


def _slim(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Keep only identifier columns + geometry for the lightweight export."""
    keep = [c for c in SLIM_COLS if c in gdf.columns] + ['geometry']
    return gdf[keep]


def _sanitise_for_gpkg(df: pd.DataFrame) -> pd.DataFrame:
    """
    Cast columns to types that fiona can serialise into GeoPackage.

    pandas nullable integers (Int64) and booleans are not always supported
    by older fiona/GDAL builds; converting them before GeoDataFrame creation
    avoids silent column drops or write errors.
    """
    df = df.copy()
    if 'line_id' in df.columns:
        df['line_id'] = df['line_id'].astype(str).replace({'<NA>': '', 'nan': ''})
    if 'line_valid' in df.columns:
        df['line_valid'] = df['line_valid'].astype('int8')
    return df


def build_flight_tracks(df: pd.DataFrame) -> gpd.GeoDataFrame:
    """All GPS points as a Point GeoDataFrame in WGS84, complete flight."""
    valid = _sanitise_for_gpkg(df.dropna(subset=['Xgps', 'Ygps']))
    geometry = gpd.points_from_xy(valid['Xgps'], valid['Ygps'])
    return gpd.GeoDataFrame(valid.reset_index(drop=True), geometry=geometry, crs=CRS_WGS84)


def build_line_points(df: pd.DataFrame) -> gpd.GeoDataFrame:
    """Valid on-line GPS points (line_valid=True) as a Point GeoDataFrame in WGS84."""
    mask = df['line_id'].notna()
    if 'line_valid' in df.columns:
        mask &= df['line_valid']
    valid = _sanitise_for_gpkg(df[mask].dropna(subset=['Xgps', 'Ygps']))
    geometry = gpd.points_from_xy(valid['Xgps'], valid['Ygps'])
    return gpd.GeoDataFrame(valid.reset_index(drop=True), geometry=geometry, crs=CRS_WGS84)


def build_flight_lines(df: pd.DataFrame) -> gpd.GeoDataFrame:
    """Each (flight_id, line_id) segment as a LineString in WGS84, valid rows only."""
    valid = df['line_valid'] if 'line_valid' in df.columns else True
    on_line = df[df['line_id'].notna() & valid].copy()
    rows = []
    for (fid, lid, date), seg in on_line.groupby(['flight_id', 'line_id', 'date'], sort=False):
        seg_sorted = seg.dropna(subset=['Xgps', 'Ygps']).sort_values('M3clk')
        if len(seg_sorted) < 2:
            continue
        coords = list(zip(seg_sorted['Xgps'], seg_sorted['Ygps']))
        rows.append({
            'flight_id': fid,
            'line_id': int(lid),
            'date': date,
            'n_points': len(seg_sorted),
            'mag1_mean': seg_sorted['Mag1'].mean() if 'Mag1' in seg_sorted.columns else None,
            'ralt_mean': seg_sorted['Ralt'].mean() if 'Ralt' in seg_sorted.columns else None,
            'geometry': LineString(coords),
        })
    if not rows:
        return gpd.GeoDataFrame(
            columns=['flight_id', 'line_id', 'date', 'n_points',
                     'mag1_mean', 'ralt_mean', 'geometry'],
            geometry='geometry', crs=CRS_WGS84,
        )
    return gpd.GeoDataFrame(rows, crs=CRS_WGS84)


def _layer_spec(name: str, utm_crs: str) -> tuple[str, int, str]:
    """(geometry string, geometry int, crs) of a layer; the plan uses the campaign UTM CRS."""
    for n, geom_str, geom_int, crs in _LAYERS:
        if n == name:
            return geom_str, geom_int, crs or utm_crs
    raise KeyError(name)


def generate_qgis_project(
    gpkg_path: Path,
    flights: list[tuple[str, str]],
    utm_crs: str,
    bounds_wgs84: tuple[float, float, float, float] | None = None,
) -> Path:
    """
    Write a QGIS project (.qgs) that opens with every layer already loaded:

        survey_plan                      <- once, shared by all days
        <date>                           <- one group per flight day
            <flight_id>                  <- one subgroup per flight
                flight_lines / line_points / flight_tracks

    The per-day / per-flight layers are NOT copies of the data: each one points to the same
    GeoPackage layer with a subset filter ("date" = ... AND "flight_id" = ...), so the file
    does not grow. The datasource path is relative to the .qgs, so the pair
    (.gpkg + .qgs) can be moved together without breaking links.

    flights      : sorted list of (date, flight_id) present in the export.
    bounds_wgs84 : (lon_min, lat_min, lon_max, lat_max) of the data; the map opens zoomed there.
    """
    gpkg_rel = f'./{gpkg_path.name}'
    root = new_project_root(utm_crs, bounds_wgs84)

    tree_root = SubElement(root, 'layer-tree-group')
    SubElement(tree_root, 'custom-order', enabled='0')
    projectlayers = SubElement(root, 'projectlayers')

    def add_layer(parent, name, label, subset=None, rgb=None):
        geom_str, geom_int, crs = _layer_spec(name, utm_crs)
        layer_id = f'{name}_{uuid.uuid4().hex}'
        source = f'{gpkg_rel}|layername={name}' + (f'|subset={subset}' if subset else '')
        checked = 'Qt::Checked' if name in CHECKED_LAYERS else 'Qt::Unchecked'
        SubElement(parent, 'layer-tree-layer', id=layer_id, name=label, checked=checked,
                   expanded='0', providerKey='ogr', source=source)
        ml = SubElement(projectlayers, 'maplayer', type='vector', geometry=geom_str)
        SubElement(ml, 'id').text = layer_id
        SubElement(ml, 'datasource').text = source
        SubElement(ml, 'layername').text = label
        SubElement(ml, 'provider', encoding='UTF-8').text = 'ogr'
        srs = SubElement(ml, 'srs')
        srs.append(_crs_element(crs))
        SubElement(ml, 'layerGeometryType').text = str(geom_int)
        if name in POINT_STYLED_LAYERS:
            add_point_renderer(ml, rgb) if rgb else add_point_renderer(ml)

    add_layer(tree_root, 'survey_plan', 'survey_plan')
    color_of = {fl: flight_color(k) for k, fl in enumerate(flights)}

    for date in sorted({d for d, _ in flights}):
        day_group = SubElement(tree_root, 'layer-tree-group',
                               name=date, checked='Qt::Checked', expanded='0')
        SubElement(day_group, 'custom-order', enabled='0')
        for d, fid in flights:
            if d != date:
                continue
            fl_group = SubElement(day_group, 'layer-tree-group',
                                  name=f'flight {fid}', checked='Qt::Checked', expanded='0')
            SubElement(fl_group, 'custom-order', enabled='0')
            subset = f"\"date\" = '{date}' AND \"flight_id\" = '{fid}'"
            for name in FLIGHT_LAYERS:
                add_layer(fl_group, name, name, subset, rgb=color_of[(d, fid)])

    add_basemap(tree_root, projectlayers)      # last = drawn at the bottom
    return write_project(root, gpkg_path.with_suffix('.qgs'))


def new_project_root(
    utm_crs: str,
    bounds_wgs84: tuple[float, float, float, float] | None = None,
) -> Element:
    """
    Start a QGIS project: project CRS, relative paths, and the map canvas zoomed on bounds_wgs84
    (lon_min, lat_min, lon_max, lat_max). The caller adds layer-tree-group and projectlayers.
    """
    root = Element('qgis', version='3.0.0')
    SubElement(root, 'projectCrs').append(_crs_element(utm_crs))
    # Without ProjectionsEnabled=1 QGIS ignores projectCrs and opens with "no CRS"
    # (wrong place). Paths/Absolute=false keeps the datasources relative to the .qgs.
    props = SubElement(root, 'properties')
    SubElement(SubElement(props, 'SpatialRefSys'), 'ProjectionsEnabled', type='int').text = '1'
    SubElement(SubElement(props, 'Paths'), 'Absolute', type='bool').text = 'false'
    if bounds_wgs84 is not None:
        from pyproj import Transformer
        lon0, lat0, lon1, lat1 = bounds_wgs84
        tr = Transformer.from_crs(CRS_WGS84, utm_crs, always_xy=True)
        x0, y0 = tr.transform(lon0, lat0)
        x1, y1 = tr.transform(lon1, lat1)
        mx, my = 0.05 * (x1 - x0), 0.05 * (y1 - y0)
        canvas = SubElement(root, 'mapcanvas', name='theMapCanvas')
        SubElement(canvas, 'units').text = 'meters'
        ext = SubElement(canvas, 'extent')
        for tag, val in (('xmin', x0 - mx), ('ymin', y0 - my), ('xmax', x1 + mx), ('ymax', y1 + my)):
            SubElement(ext, tag).text = f'{val:.1f}'
        SubElement(canvas, 'rotation').text = '0'
        dest = SubElement(canvas, 'destinationsrs')
        dest.append(_crs_element(utm_crs))
    return root


POINT_STYLED_LAYERS = {'line_points', 'selected_points'}   # point layers drawn with the marker below
POINT_SIZE_MM = '1.6'

# One colour per flight, assigned by the position of the flight in the sorted list of flights:
# two consecutive flights never share a colour, so you can see where one ends and the next starts.
# Bright colours, chosen to read over satellite imagery.
FLIGHT_COLORS = ['255,0,0', '255,255,0', '0,255,255', '255,0,255', '0,255,0',
                 '255,127,0', '60,120,255', '255,255,255', '255,105,180', '170,90,255']


def flight_color(index: int) -> str:
    """RGB string of the index-th flight (cycles through FLIGHT_COLORS)."""
    return FLIGHT_COLORS[index % len(FLIGHT_COLORS)]


# Base map shown under the data in every project. Change URL/name to use another XYZ service,
# e.g. Esri World Imagery: https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}
BASEMAP_NAME = 'Google Hybrid'
BASEMAP_URL = 'https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}'


def add_basemap(tree_root: Element, projectlayers: Element) -> None:
    """
    Add an XYZ-tiles raster layer (BASEMAP_URL) as the LAST child of the layer tree, so it is
    drawn under everything else, ticked. QGIS reprojects it on the fly to the project CRS.
    """
    from urllib.parse import quote
    layer_id = f'basemap_{uuid.uuid4().hex}'
    source = f'type=xyz&url={quote(BASEMAP_URL, safe=":/")}&zmax=19&zmin=0'
    SubElement(tree_root, 'layer-tree-layer', id=layer_id, name=BASEMAP_NAME, checked='Qt::Checked',
               expanded='0', providerKey='wms', source=source)
    ml = SubElement(projectlayers, 'maplayer', type='raster')
    SubElement(ml, 'id').text = layer_id
    SubElement(ml, 'datasource').text = source
    SubElement(ml, 'layername').text = BASEMAP_NAME
    SubElement(ml, 'srs').append(_crs_element('EPSG:3857'))
    SubElement(ml, 'provider').text = 'wms'


def _marker_symbol(parent: Element, name: str, rgb: str) -> None:
    """<symbol> with a simple circle marker: fill rgb, TRANSPARENT stroke (stroke color alpha 0)."""
    sym = SubElement(parent, 'symbol', type='marker', name=name, alpha='1',
                     clip_to_extent='1', force_rhr='0')
    layer = SubElement(sym, 'layer', {'class': 'SimpleMarker', 'enabled': '1', 'locked': '0',
                                      'pass': '0', 'id': '{' + uuid.uuid4().hex + '}'})
    opts = SubElement(layer, 'Option', type='Map')
    for k, v in (('angle', '0'), ('cap_style', 'square'), ('color', f'{rgb},255'),
                 ('horizontal_anchor_point', '1'), ('joinstyle', 'bevel'), ('name', 'circle'),
                 ('offset', '0,0'), ('offset_unit', 'MM'),
                 ('outline_color', '0,0,0,0'),            # transparent stroke
                 ('outline_style', 'solid'), ('outline_width', '0'), ('outline_width_unit', 'MM'),
                 ('scale_method', 'diameter'), ('size', POINT_SIZE_MM), ('size_unit', 'MM'),
                 ('vertical_anchor_point', '1')):
        SubElement(opts, 'Option', name=k, type='QString', value=v)


def add_point_renderer(maplayer: Element, rgb: str = '31,120,180',
                       categories: list[tuple[str, str]] | None = None,
                       attr: str = 'flight_id') -> None:
    """
    Give a point layer a renderer made of simple circle markers with a TRANSPARENT stroke
    (Symbology > Simple marker > Stroke color = Transparent). Without it QGIS draws the layer
    with a random colour and a dark outline that hides the points when there are many.

    categories None   -> one symbol of colour rgb.
    categories given  -> categorized by the field attr: list of (value, 'r,g,b'), one symbol each.
    """
    if categories is None:
        rend = SubElement(maplayer, 'renderer-v2', type='singleSymbol', symbollevels='0',
                          enableorderby='0', forceraster='0')
        _marker_symbol(SubElement(rend, 'symbols'), '0', rgb)
        return
    rend = SubElement(maplayer, 'renderer-v2', type='categorizedSymbol', attr=attr,
                      symbollevels='0', enableorderby='0', forceraster='0')
    cats = SubElement(rend, 'categories')
    symbols = SubElement(rend, 'symbols')
    for k, (value, color) in enumerate(categories):
        SubElement(cats, 'category', value=value, label=value, symbol=str(k), render='true',
                   uuid='{' + uuid.uuid4().hex + '}')
        _marker_symbol(symbols, str(k), color)


def add_graduated_point_renderer(maplayer: Element, attr: str, vmin: float, vmax: float,
                                 colors: list[str]) -> None:
    """
    Graduated renderer on the numeric field attr: len(colors) equal classes between vmin and vmax
    (colors are 'r,g,b' strings, low to high). The first and last class are open-ended, so values
    beyond vmin / vmax keep the end colours.
    """
    n = len(colors)
    edges = [vmin + (vmax - vmin) * k / n for k in range(n + 1)]
    rend = SubElement(maplayer, 'renderer-v2', type='graduatedSymbol', attr=attr,
                      graduatedMethod='GraduatedColor', symbollevels='0', enableorderby='0', forceraster='0')
    ranges = SubElement(rend, 'ranges')
    symbols = SubElement(rend, 'symbols')
    for k in range(n):
        lower = -1e12 if k == 0 else edges[k]
        upper = 1e12 if k == n - 1 else edges[k + 1]
        SubElement(ranges, 'range', lower=f'{lower:.6f}', upper=f'{upper:.6f}', symbol=str(k),
                   label=f'{edges[k]:.2f} - {edges[k + 1]:.2f}', render='true',
                   uuid='{' + uuid.uuid4().hex + '}')
        _marker_symbol(symbols, str(k), colors[k])


def add_raster_layer(tree_group: Element, projectlayers: Element, name: str, source: str, crs: str,
                     vmin: float, vmax: float, colors_hex: list[str], checked: bool = False) -> None:
    """
    A single-band GeoTIFF as a layer of tree_group, drawn with a continuous colour ramp from vmin to vmax
    (colors_hex: '#rrggbb', low to high; values outside the range keep the end colours).
    source is relative to the .qgs, e.g. './filled/Mag1C.tif'. Empty cells must be the file's nodata.
    """
    layer_id = f'raster_{uuid.uuid4().hex}'
    SubElement(tree_group, 'layer-tree-layer', id=layer_id, name=name, expanded='0', providerKey='gdal',
               source=source, checked='Qt::Checked' if checked else 'Qt::Unchecked')
    ml = SubElement(projectlayers, 'maplayer', type='raster')
    SubElement(ml, 'id').text = layer_id
    SubElement(ml, 'datasource').text = source
    SubElement(ml, 'layername').text = name
    SubElement(ml, 'srs').append(_crs_element(crs))
    SubElement(ml, 'provider').text = 'gdal'
    pipe = SubElement(ml, 'pipe')
    rr = SubElement(pipe, 'rasterrenderer', type='singlebandpseudocolor', band='1', opacity='1',
                    alphaBand='-1', classificationMin=f'{vmin:.6f}', classificationMax=f'{vmax:.6f}')
    SubElement(rr, 'rasterTransparency')
    shader = SubElement(rr, 'rastershader')
    ramp = SubElement(shader, 'colorrampshader', colorRampType='INTERPOLATED', classificationMode='1',
                      clip='0', minimumValue=f'{vmin:.6f}', maximumValue=f'{vmax:.6f}')
    n = len(colors_hex)
    for k, color in enumerate(colors_hex):
        value = vmin + (vmax - vmin) * k / (n - 1)
        SubElement(ramp, 'item', alpha='255', value=f'{value:.6f}', label=f'{value:.2f}', color=color)


def write_project(root: Element, project_path: Path) -> Path:
    """Write the project tree to a .qgs file and return its path."""
    et = ElementTree(root)
    indent(et, space='  ')
    buf = io.StringIO()
    et.write(buf, encoding='unicode', xml_declaration=False)
    content = "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n" + buf.getvalue()
    project_path.write_text(content, encoding='utf-8')
    return project_path


def _crs_element(authid: str) -> Element:
    """
    <spatialrefsys> element with the FULL definition of an EPSG CRS (proj4 + WKT + codes).
    QGIS needs more than the authid to read the project CRS reliably; with only the authid
    it can open the project in the wrong place.
    """
    from pyproj import CRS
    crs = CRS.from_user_input(authid)
    code = authid.split(':')[1]
    sr = Element('spatialrefsys', nativeFormat='Wkt')
    SubElement(sr, 'wkt').text = crs.to_wkt()
    SubElement(sr, 'proj4').text = crs.to_proj4()
    SubElement(sr, 'srsid').text = '0'
    SubElement(sr, 'srid').text = code
    SubElement(sr, 'authid').text = authid
    SubElement(sr, 'description').text = crs.name
    SubElement(sr, 'projectionacronym').text = 'longlat' if crs.is_geographic else 'utm'
    SubElement(sr, 'ellipsoidacronym').text = 'EPSG:7030'
    SubElement(sr, 'geographicflag').text = 'true' if crs.is_geographic else 'false'
    return sr


def export_gpkg(
    output_path: Path,
    target_date: str | None = None,
    target_flight: str | None = None,
) -> None:
    cfg = load_config()
    nav_path = paths.survey_nav_path(cfg)
    parquet_root = paths.m00_parquets(paths.run_dir(cfg))
    utm_crs = paths.projection(cfg)                  # from the navfile UTMZone record

    output_path.parent.mkdir(parents=True, exist_ok=True)

    print("Building survey plan...")
    survey_plan = build_survey_plan(nav_path, utm_crs)
    print(f"  {len(survey_plan)} planned lines")

    print("Loading parquet files...")
    df = load_parquets(parquet_root, target_date, target_flight)
    print(f"  {len(df):,} total rows")

    print("Building flight tracks...")
    tracks = build_flight_tracks(df)

    print("Building line points...")
    points = build_line_points(df)
    print(f"  {len(points):,} valid on-line points")

    print("Building flight lines...")
    lines = build_flight_lines(df)
    print(f"  {len(lines)} segments (flight × line_id)")

    print(f"Writing {output_path}...")
    survey_plan.to_file(output_path, layer='survey_plan', driver='GPKG')
    lines.to_file(output_path, layer='flight_lines', driver='GPKG')
    points.to_file(output_path, layer='line_points', driver='GPKG')
    tracks.to_file(output_path, layer='flight_tracks', driver='GPKG')

    light_path = output_path.with_stem(output_path.stem + '_light')
    print(f"Writing {light_path}...")
    survey_plan.to_file(light_path, layer='survey_plan', driver='GPKG')
    _slim(lines).to_file(light_path, layer='flight_lines', driver='GPKG')
    _slim(points).to_file(light_path, layer='line_points', driver='GPKG')
    _slim(tracks).to_file(light_path, layer='flight_tracks', driver='GPKG')

    flights = sorted(df[['date', 'flight_id']].drop_duplicates().itertuples(index=False, name=None))
    print(f"\nDone.")
    print(f"  Full  : {output_path}")
    print(f"  Light : {light_path}")
    if WRITE_QGS:
        bounds = tuple(tracks.total_bounds)
        qgs_full  = generate_qgis_project(output_path, flights, utm_crs, bounds)
        qgs_light = generate_qgis_project(light_path, flights, utm_crs, bounds)
        print(f"  QGIS project: {qgs_full.name}, {qgs_light.name}")
    print(f"  survey_plan  : {len(survey_plan)} planned lines  ({utm_crs})")
    print(f"  flight_tracks: {len(tracks):,} GPS points (complete flight)")
    print(f"  line_points  : {len(points):,} valid on-line points")
    print(f"  flight_lines : {len(lines)} flown segments")


if __name__ == '__main__':
    date_arg = sys.argv[1] if len(sys.argv) > 1 else None
    flight_arg = sys.argv[2].zfill(5) if len(sys.argv) > 2 else None

    cfg      = load_config()
    out_root = paths.step_dir(cfg, 'm00', paths.M0_QGIS)
    if date_arg and flight_arg:
        out = out_root / date_arg / f'{flight_arg}.gpkg'
    elif date_arg:
        out = out_root / date_arg / f'{date_arg}.gpkg'
    else:
        out = out_root / f'{cfg["campaign"]["name"]}.gpkg'

    export_gpkg(out, date_arg, flight_arg)
