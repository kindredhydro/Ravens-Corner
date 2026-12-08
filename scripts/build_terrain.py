"""Build lidar terrain layers for the Ravens Corner map.

Downloads USGS 3DEP bare-earth elevation (1 m lidar, King County 2021, where available)
for the Rock Creek basin plus a 1-mile buffer, resampled to about 20 ft cells, and writes:

  site/terrain/hillshade.png  multidirectional hillshade, transparent outside the buffer
  site/terrain/tint.png       elevation colours over the hillshade
  site/terrain/dem.png        elevation in tenths of a foot (R = high byte, G = low byte)
  site/terrain/contours.json  20 ft contours as [elevation, [[lon, lat], ...]] lines
  site/terrain/meta.json      bounds and statistics
  site/terrain/basin.json     drainage basin above the USGS gauge, delineated from the lidar:
                              pits filled (priority flood), steepest-descent (D8) flow directions,
                              then every cell that drains through the gauge

Run: python scripts/build_terrain.py   (needs numpy, pillow, tifffile, shapely, matplotlib, requests)
"""
import heapq, io, json, math, re, sys, time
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
GAUGE = (-122.0109484, 47.36232337)   # USGS 12118400, from the USGS monitoring-location record
BURN_FT = 15                          # depth the mapped Rock Creek channel is burned into the DEM for the 'burned' basin
DELIN_BUFFER_MI = 4                   # delineation grid reaches this far beyond the traced basin
TRANSDUCER = (-121.97047, 47.35608)    # Rock Creek stream transducer at the site (located from slide 17)
SNAP_M = 40                           # search radius for the highest-flow cell near the gauge
M2FT = 3.280839895

def mx(lon): return math.radians(lon) * R
def my(lat): return R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
def lon_of(x): return math.degrees(x / R)
def lat_of(y): return math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2)

def basin():
    html = (ROOT / "site" / "map.html").read_text(encoding="utf8")
    return json.loads(re.search(r"const BASIN=(\[\[.*?\]\]);", html).group(1))

def creek():
    html = (ROOT / "site" / "map.html").read_text(encoding="utf8")
    return json.loads(re.search(r"const ROCK=(\[\[.*?\]\]);", html).group(1))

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

def delineate(z, d, k, x0, y1, W, H, pt=GAUGE):
    """Priority-flood fill, D8 steepest descent, then the cells that drain through the gauge."""
    t0 = time.time()
    n = W * H
    zf = z.astype("float64").ravel().copy()
    done = np.zeros(n, bool)
    heap = []
    edge = np.zeros((H, W), bool); edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
    for c in np.flatnonzero(edge.ravel()):
        heapq.heappush(heap, (zf[c], int(c))); done[c] = True
    nb = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    eps = 1e-4
    while heap:
        zc, c = heapq.heappop(heap)
        r, q = divmod(c, W)
        for dr, dq in nb:
            rr, qq = r + dr, q + dq
            if 0 <= rr < H and 0 <= qq < W:
                m = rr * W + qq
                if not done[m]:
                    done[m] = True
                    if zf[m] <= zc: zf[m] = zc + eps
                    heapq.heappush(heap, (zf[m], m))
    print(f"  filled in {time.time()-t0:.0f} s", flush=True)
    Z = zf.reshape(H, W)
    # D8 steepest descent on the filled surface
    P = np.pad(Z, 1, constant_values=-1e9)
    best = np.zeros((H, W)); tgt = np.full((H, W), -1, np.int64)
    rows, cols = np.indices((H, W))
    for dr, dq in nb:
        dist = math.hypot(dr, dq)
        drop = (Z - P[1 + dr:1 + dr + H, 1 + dq:1 + dq + W]) / dist
        rr, qq = rows + dr, cols + dq
        ok = (rr >= 0) & (rr < H) & (qq >= 0) & (qq < W) & (drop > best)
        best = np.where(ok, drop, best)
        tgt = np.where(ok, rr * W + qq, tgt)
    tgt = tgt.ravel()
    # flow accumulation, highest cells first
    acc = np.ones(n)
    order = np.argsort(-zf, kind="stable")
    for c in order:
        t = tgt[c]
        if t >= 0: acc[t] += acc[c]
    print(f"  flow routed in {time.time()-t0:.0f} s", flush=True)
    # snap the gauge to the highest-flow cell nearby
    gi = (mx(pt[0]) - x0) / d; gj = (y1 - my(pt[1])) / d
    rad = int(math.ceil(SNAP_M / k / d))
    j0, j1 = max(0, int(gj) - rad), min(H, int(gj) + rad + 1)
    i0, i1 = max(0, int(gi) - rad), min(W, int(gi) + rad + 1)
    A = acc.reshape(H, W)[j0:j1, i0:i1]
    jj, ii = np.unravel_index(np.argmax(A), A.shape)
    outlet = (j0 + jj) * W + (i0 + ii)
    # everything upstream of the outlet
    up = [[] for _ in range(0)]
    src = np.flatnonzero(tgt >= 0)
    order_t = np.argsort(tgt[src], kind="stable")
    s_sorted = src[order_t]; t_sorted = tgt[src][order_t]
    start = np.searchsorted(t_sorted, np.arange(n)); end = np.searchsorted(t_sorted, np.arange(n), side="right")
    inb = np.zeros(n, bool); inb[outlet] = True; stack = [outlet]
    while stack:
        c = stack.pop()
        for u in s_sorted[start[c]:end[c]]:
            if not inb[u]:
                inb[u] = True; stack.append(int(u))
    mask = inb.reshape(H, W)
    touches = bool(mask[0, :].any() or mask[-1, :].any() or mask[:, 0].any() or mask[:, -1].any())
    ox = x0 + ((outlet % W) + 0.5) * d; oy = y1 - ((outlet // W) + 0.5) * d
    print(f"  basin {mask.sum()} cells, touches edge: {touches}, {time.time()-t0:.0f} s", flush=True)
    return mask, (lon_of(ox), lat_of(oy)), touches, acc.reshape(H, W)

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

    # ---- drainage basin above the gauge, on a wider 40 ft grid so the basin cannot run off the edge
    DC = 40.0
    bufd = poly_m.buffer(DELIN_BUFFER_MI * BUFFER_M / k)
    qx0, qy0, qx1, qy1 = bufd.bounds
    dd = DC / M2FT / k
    QW, QH = int(math.ceil((qx1 - qx0) / dd)), int(math.ceil((qy1 - qy0) / dd))
    print(f"delineation grid {QW} x {QH} cells of {DC} ft", flush=True)
    zq = np.full((QH, QW), np.nan, "float32")
    for r0 in range(0, QH, TILE):
        for c0 in range(0, QW, TILE):
            h, w = min(TILE, QH - r0), min(TILE, QW - c0)
            bb = (qx0 + c0 * dd, qy1 - (r0 + h) * dd, qx0 + (c0 + w) * dd, qy1 - r0 * dd)
            zq[r0:r0 + h, c0:c0 + w] = fetch(bb, w, h)
    zq[(zq < -100) | (zq > 9000)] = np.nan
    zq = np.where(np.isfinite(zq), zq * M2FT, np.nanmin(zq) * M2FT)
    qxs = qx0 + (np.arange(QW) + 0.5) * dd
    qys = qy1 - (np.arange(QH) + 0.5) * dd
    cell_ft2 = DC ** 2
    mask, outlet, touches, acc = delineate(zq, dd, k, qx0, qy1, QW, QH)
    # walk up the mapped creek from the gauge: where does surface flow stop reaching it?
    C = creek()
    gi_ = min(range(len(C)), key=lambda i: (C[i][0] - GAUGE[0]) ** 2 + (C[i][1] - GAUGE[1]) ** 2)
    C = C[gi_:]                          # the line runs from the Cedar River upstream; keep the part above the gauge
    pts = []
    for (a0, b0), (a1, b1) in zip(C[:-1], C[1:]):
        for t in np.linspace(0, 1, 12, endpoint=False):
            pts.append((mx(a0 + (a1 - a0) * t), my(b0 + (b1 - b0) * t)))
    cells = []
    for px, py in pts:
        i, j = int((px - qx0) / dd), int((qy1 - py) / dd)
        if 0 <= i < QW and 0 <= j < QH: cells.append((px, py, j, i))
    # the creek "reaches" the gauge at a point if any cell within one cell of the line is in the basin
    prof = [(lon_of(px), lat_of(py), bool(mask[max(0, j-1):j+2, max(0, i-1):i+2].any()), float(zq[j, i])) for px, py, j, i in cells]
    first_out = next((p for p in prof if not p[2]), None)
    print("first creek point upstream of the gauge that drains elsewhere:", first_out)
    # burned version: lower the DEM along the mapped creek above the gauge
    zb = zq.copy()
    for px, py, j, i in cells:
        sl = (slice(max(0, j - 1), j + 2), slice(max(0, i - 1), i + 2))
        zb[sl] = np.minimum(zb[sl], zq[j, i] - BURN_FT)
    maskb, outletb, touchesb, accb = delineate(zb, dd, k, qx0, qy1, QW, QH)
    maskt, outlett, toucht, _ = delineate(zb, dd, k, qx0, qy1, QW, QH, pt=TRANSDUCER)
    def poly(mk):
        cs_ = plt.contour(qxs, qys, mk.astype(float), levels=[0.5])
        rg = sorted(cs_.allsegs[0], key=len, reverse=True)
        return [[round(lon_of(px), 5), round(lat_of(py), 5)] for px, py in Polygon(rg[0]).simplify(dd * 0.6).exterior.coords]
    area_mi2 = float(mask.sum()) * cell_ft2 / 27878400
    areab = float(maskb.sum()) * cell_ft2 / 27878400
    print(f"lidar basin: {area_mi2:.2f} sq mi (edge {touches}); burned: {areab:.2f} sq mi (edge {touchesb})")
    common = dict(cellFt=DC, gridBufferMiles=DELIN_BUFFER_MI)
    (OUT / "basin.json").write_text(json.dumps(dict(common,
        areaSqMi=round(area_mi2, 2), outlet=[round(outlet[0], 6), round(outlet[1], 6)], touchesEdge=touches,
        breakPoint=[round(first_out[0], 6), round(first_out[1], 6), round(first_out[3], 1)] if first_out else None,
        method="Priority-flood pit filling, D8 steepest-descent flow directions, all cells draining through the gauge (snapped to the highest-flow cell within %d m), on 40 ft cells" % SNAP_M,
        polygon=poly(mask)), separators=(",", ":")))
    (OUT / "basin_burned.json").write_text(json.dumps(dict(common,
        areaSqMi=round(areab, 2), outlet=[round(outletb[0], 6), round(outletb[1], 6)], touchesEdge=touchesb, burnFt=BURN_FT,
        method="As for the lidar basin, after lowering the DEM %d ft along the King County Rock Creek line above the gauge (stream burning)" % BURN_FT,
        polygon=poly(maskb)), separators=(",", ":")))
    areat = float(maskt.sum()) * cell_ft2 / 27878400
    print(f"transducer basin (burned): {areat:.2f} sq mi (edge {toucht})")
    (OUT / "basin_transducer.json").write_text(json.dumps(dict(common,
        areaSqMi=round(areat, 2), outlet=[round(outlett[0], 6), round(outlett[1], 6)], touchesEdge=toucht, burnFt=BURN_FT,
        method="As for the burned basin, with the outlet at the Rock Creek stream transducer (snapped to the highest-flow cell within %d m)" % SNAP_M,
        polygon=poly(maskt)), separators=(",", ":")))
    meta = dict(bounds=[[lat_of(y0), lon_of(x0)], [lat_of(y1), lon_of(x1)]], grid=[W, H], cellFt=CELL_FT,
                elevMin=round(zmin, 1), elevMax=round(zmax, 1), bufferMiles=1,
                source="USGS 3DEP bare-earth DEM (1 m lidar, King County 2021, where available), resampled to 20 ft",
                built=time.strftime("%Y-%m-%d"))
    (OUT / "meta.json").write_text(json.dumps(meta))
    for p in sorted(OUT.iterdir()): print(f"{p.name}: {p.stat().st_size/1024:.0f} KB")
    print(meta)

if __name__ == "__main__":
    main()
