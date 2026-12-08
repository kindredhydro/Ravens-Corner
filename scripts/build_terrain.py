"""Build lidar terrain layers for the Ravens Corner map.

Downloads USGS 3DEP bare-earth elevation (1 m lidar, King County 2021, where available)
for the Rock Creek basin plus a 1-mile buffer, resampled to about 20 ft cells, and writes:

  site/terrain/hillshade.png  multidirectional hillshade, transparent outside the buffer
  site/terrain/tint.png       elevation colours over the hillshade
  site/terrain/dem.png        elevation in tenths of a foot (R = high byte, G = low byte)
  site/terrain/contours.json  20 ft contours as [elevation, [[lon, lat], ...]] lines
  site/terrain/meta.json      bounds and statistics

Run: python scripts/build_terrain.py   (needs numpy, pillow, tifffile, shapely, matplotlib, requests)
"""
import io, json, math, re, sys, time
from pathlib import Path
import numpy as np, requests, tifffile
from PIL import Image
from shapely.geometry import Polygon, LineString
from matplotlib.path import Path as MPath
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site" / "terrain"
SVC = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"
R = 6378137.0
BUFFER_M = 1609.344
CELL_FT = 20.0
TILE = 1000
M2FT = 3.280839895

def mx(lon): return math.radians(lon) * R
def my(lat): return R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
def lon_of(x): return math.degrees(x / R)
def lat_of(y): return math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2)

def basin():
    html = (ROOT / "site" / "map.html").read_text(encoding="utf8")
    return json.loads(re.search(r"const BASIN=(\[\[.*?\]\]);", html).group(1))

def fetch(bbox, w, h):
    params = dict(bbox=",".join(f"{v:.3f}" for v in bbox), bboxSR=3857, imageSR=3857, size=f"{w},{h}",
                  format="tiff", pixelType="F32", noData=-9999, interpolation="RSP_BilinearInterpolation", f="image")
    for attempt in range(6):
        try:
            r = requests.get(SVC, params=params, timeout=180)
            if r.ok and r.headers.get("content-type", "").startswith("image/tiff"):
                a = tifffile.imread(io.BytesIO(r.content)).astype("float32")
                return a.reshape(h, w) if a.size == w * h else a[..., 0]
            print(f"  attempt {attempt+1}: HTTP {r.status_code} {r.headers.get('content-type')}", flush=True)
        except Exception as e:
            print(f"  attempt {attempt+1}: {e}", flush=True)
        time.sleep(10 * (attempt + 1))
    sys.exit("3DEP export failed")

def main():
    B = basin()
    lat0 = sum(p[1] for p in B) / len(B)
    k = math.cos(math.radians(lat0))                       # ground metres per mercator metre
    poly_m = Polygon([(mx(x), my(y)) for x, y in B])
    buf = poly_m.buffer(BUFFER_M / k)                       # 1 mile on the ground
    x0, y0, x1, y1 = buf.bounds
    d = CELL_FT / M2FT / k                                  # mercator metres per cell
    W, H = int(math.ceil((x1 - x0) / d)), int(math.ceil((y1 - y0) / d))
    x1, y0 = x0 + W * d, y1 - H * d
    print(f"grid {W} x {H} cells of {CELL_FT} ft", flush=True)

    dem = np.full((H, W), np.nan, "float32")
    for r0 in range(0, H, TILE):
        for c0 in range(0, W, TILE):
            h, w = min(TILE, H - r0), min(TILE, W - c0)
            bb = (x0 + c0 * d, y1 - (r0 + h) * d, x0 + (c0 + w) * d, y1 - r0 * d)
            print(f"tile r{r0} c{c0} ({w}x{h})", flush=True)
            dem[r0:r0 + h, c0:c0 + w] = fetch(bb, w, h)
    dem[(dem < -100) | (dem > 9000)] = np.nan
    dem *= M2FT

    # mask: inside basin + 1 mile
    xs = x0 + (np.arange(W) + 0.5) * d
    ys = y1 - (np.arange(H) + 0.5) * d
    XX, YY = np.meshgrid(xs, ys)
    inside = MPath(np.array(buf.exterior.coords)).contains_points(np.c_[XX.ravel(), YY.ravel()]).reshape(H, W)
    valid = inside & np.isfinite(dem)
    z = np.where(np.isfinite(dem), dem, np.nanmean(dem))

    # multidirectional hillshade (ground cell size in feet)
    gy, gx = np.gradient(z, CELL_FT)
    slope = np.arctan(np.hypot(gx, gy) * 1.0)
    aspect = np.arctan2(-gx, gy)
    alt = math.radians(45)
    hs = np.zeros_like(z)
    for az, wt in [(225, .25), (270, .25), (315, .4), (360, .1)]:
        a = math.radians(360 - az + 90)
        hs += wt * np.clip(math.sin(alt) * np.cos(slope) + math.cos(alt) * np.sin(slope) * np.cos(a - aspect), 0, 1)
    hs8 = (np.clip(hs, 0, 1) * 255).astype("uint8")
    alpha = (valid * 255).astype("uint8")
    OUT.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.dstack([hs8, hs8, hs8, alpha]), "RGBA").save(OUT / "hillshade.png", optimize=True)

    zmin, zmax = float(np.nanmin(dem[valid])), float(np.nanmax(dem[valid]))
    ramp = np.array([[95,143,78],[164,191,120],[210,212,146],[224,202,146],[200,159,109],[162,124,89],[143,120,105],[188,180,175]], float)
    t = np.clip((z - zmin) / max(zmax - zmin, 1), 0, 1) * (len(ramp) - 1)
    i = np.minimum(t.astype(int), len(ramp) - 2); f = (t - i)[..., None]
    col = ramp[i] * (1 - f) + ramp[i + 1] * f
    shade = (0.35 + 0.75 * hs)[..., None]
    tint = np.clip(col * shade, 0, 255).astype("uint8")
    Image.fromarray(np.dstack([tint, alpha]), "RGBA").save(OUT / "tint.png", optimize=True)

    dz = np.clip(np.round(z * 10), 0, 65535).astype("uint16")
    enc = np.dstack([(dz >> 8).astype("uint8"), (dz & 255).astype("uint8"), np.zeros_like(alpha), alpha])
    Image.fromarray(enc, "RGBA").save(OUT / "dem.png", optimize=True)

    # 20 ft contours on a lightly smoothed surface
    from numpy.lib.stride_tricks import sliding_window_view
    zp = np.pad(z, 1, mode="edge"); zs = sliding_window_view(zp, (3, 3)).mean(axis=(-1, -2))
    zs = np.where(valid, zs, np.nan)
    levels = np.arange(math.ceil(zmin / 20) * 20, zmax, 20)
    cs = plt.contour(xs, ys, zs, levels=levels)
    lines = []
    for lev, segs in zip(cs.levels, cs.allsegs):
        for s in segs:
            if len(s) < 8: continue
            ln = LineString(s).simplify(d * 0.6)
            if ln.length < d * 15: continue
            lines.append([int(lev), [[round(lon_of(px), 5), round(lat_of(py), 5)] for px, py in ln.coords]])
    (OUT / "contours.json").write_text(json.dumps(lines, separators=(",", ":")))

    meta = dict(bounds=[[lat_of(y0), lon_of(x0)], [lat_of(y1), lon_of(x1)]], grid=[W, H], cellFt=CELL_FT,
                elevMin=round(zmin, 1), elevMax=round(zmax, 1), bufferMiles=1,
                source="USGS 3DEP bare-earth DEM (1 m lidar, King County 2021, where available), resampled to 20 ft",
                built=time.strftime("%Y-%m-%d"))
    (OUT / "meta.json").write_text(json.dumps(meta))
    for p in sorted(OUT.iterdir()): print(f"{p.name}: {p.stat().st_size/1024:.0f} KB")
    print(meta)

if __name__ == "__main__":
    main()
