"""Clip the Washington Geological Survey 1:24,000 surface geology to the lidar extent.

Usage:
  curl -LO https://fortress.wa.gov/dnr/geologydata/publications/data_download/ger_portal_surface_geology_24k.zip
  unzip ger_portal_surface_geology_24k.zip -d g24
  python scripts/build_geology.py g24/WGS_Surface_Geology_24k.gdb g24/24k_surface_geology_all.lyrx

Writes site/geology/geology_24k.json (units, faults, unit descriptions, colours, sources).
The extent is the traced basin in site/index.html buffered by 1 mile, as on the home map.
"""
import json, re, sys
from pathlib import Path
import pyogrio
from shapely.geometry import Polygon, mapping
from shapely.ops import transform  # noqa (pyproj callable)
import warnings; warnings.filterwarnings('ignore', category=DeprecationWarning)
from pyproj import Transformer

gdb, lyrx = sys.argv[1], sys.argv[2]
root = Path(__file__).resolve().parent.parent
html = (root / 'site/index.html').read_text()
basin = json.loads(re.search(r'const BASIN=(\[\[.*?\]\]);', html).group(1))
to_sp = Transformer.from_crs(4326, 2927, always_xy=True).transform   # WA State Plane South, ft
to_ll = Transformer.from_crs(2927, 4326, always_xy=True).transform
ext = transform(to_sp, Polygon(basin)).buffer(5280 * 1.01, 32)          # 1 mile (+1% so the page's own clip trims it)
bb = ext.bounds

def clean(v):
    return None if v is None or (isinstance(v, float) and v != v) else v

def rnd(g):
    return json.loads(json.dumps(mapping(transform(to_ll, g)), default=float),
                      parse_float=lambda s: round(float(s), 6))

# colours from WGS's layer file (CIM colours are RGB or HSV)
import colorsys
def rgb(c):
    v = c['values']
    if c['type'] == 'CIMHSVColor':
        return [round(x * 255) for x in colorsys.hsv_to_rgb(v[0] / 360, v[1] / 100, v[2] / 100)]
    if c['type'] == 'CIMRGBColor':
        return [round(x) for x in v[:3]]
    raise ValueError(c['type'])

col = {}
for l in json.load(open(lyrx))['layerDefinitions']:
    if l.get('name') == '24k Map Unit':
        for grp in l['renderer']['groups']:
            for c in grp['classes']:
                fill = [s for s in c['symbol']['symbol']['symbolLayers'] if s['type'] == 'CIMSolidFill']
                if fill:
                    for v in c['values']:
                        col[v['fieldValues'][0]] = rgb(fill[0]['color'])

u = pyogrio.read_dataframe(gdb, layer='SURFACE_24K_MAP_UNIT', bbox=bb)
units = []
for _, r in u.iterrows():
    g = r.geometry.intersection(ext).simplify(3)
    if g.is_empty or g.area < 50:
        continue
    units.append({'type': 'Feature', 'geometry': rnd(g), 'properties': {
        'unit': r.MAP_UNIT_24K, 'label': r.MAP_UNIT_24K_LABEL, 'sym': r.MAP_UNIT_24K_SYMBOL,
        'quad': r.MAP_UNIT_24K_QUAD_NAME, 'pub': r.MAP_UNIT_24K_PUB_NUMBER,
        'qunit': r.MAP_UNIT_24K_QUAD_UNIT, 'conf': r.MAP_UNIT_24K_ID_CONFIDENCE}})

f = pyogrio.read_dataframe(gdb, layer='SURFACE_24K_FAULTS', bbox=bb)
faults = []
for _, r in f.iterrows():
    g = r.geometry.intersection(ext)
    if not g.is_empty:
        faults.append({'type': 'Feature', 'geometry': rnd(g), 'properties': {
            'desc': r.FAULTS_24K_DESC, 'quad': r.FAULTS_24K_QUAD_NAME, 'pub': r.FAULTS_24K_PUB_NUMBER}})

quads = {p['properties']['quad'] for p in units}
d = pyogrio.read_dataframe(gdb, layer='SURFACE_24K_DMU', read_geometry=False)
d = d[d.DMU_24K_QUAD_NAME.isin(quads)]
dmu = {}
for _, r in d.iterrows():
    dmu[f'{r.DMU_24K_QUAD_NAME}|{r.DMU_24K_QUAD_UNIT}'] = {
        'name': clean(r.DMU_24K_NAME) or clean(r.DMU_24K_FULL_NAME), 'age': r.DMU_24K_AGE,
        'desc': r.DMU_24K_DESCRIPTION, 'unit': r.DMU_24K_MAP_UNIT}

s = pyogrio.read_dataframe(gdb, layer='SURFACE_24K_DATA_SOURCES', bbox=bb, read_geometry=False)
sources = [{'quad': r.DATA_SOURCE_24K_QUAD, 'pub': r.DATA_SOURCES_24K_PUB_NUMBER,
            'citation': r.DATA_SOURCES_24K_CITATION, 'link': r.DATA_SOURCE_24K_LINK}
           for _, r in s.iterrows() if r.DATA_SOURCE_24K_QUAD in quads]

out = {'source': 'Washington Geological Survey, Surface geology, 1:24,000 (ger_portal_surface_geology_24k)',
       'colors': {k: v for k, v in col.items() if any(x['properties']['sym'] == k for x in units)},
       'dmu': dmu, 'sources': sources,
       'units': {'type': 'FeatureCollection', 'features': units},
       'faults': {'type': 'FeatureCollection', 'features': faults}}
dst = root / 'site/geology/geology_24k.json'
def nonan(o):
    if isinstance(o, dict): return {k: nonan(v) for k, v in o.items()}
    if isinstance(o, list): return [nonan(v) for v in o]
    return clean(o)
dst.write_text(json.dumps(nonan(out), separators=(',', ':'), allow_nan=False, default=str))
print(len(units), 'units', len(faults), 'faults', len(dmu), 'dmu', dst.stat().st_size // 1024, 'KB')
missing = {x['properties']['sym'] for x in units} - set(col)
print('no colour:', missing or 'none')
