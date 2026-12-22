"""Track geometry for the end-user maps: the asset's centre line, neighbouring lines and ELR waymarks, as compact JSON.

Reads the NWR extracts in demo-data/data/04-network/ once (about 9 MB), then answers from memory.
Data: Network Rail NWR Geospatial Track Centre Line 20261123 (information only, not for safety-critical decisions).
"""
import json
import math
from pathlib import Path

NET = Path(__file__).resolve().parent.parent / "demo-data" / "data" / "04-network"
COPYRIGHT = "© Crown copyright and database rights 2026 Ordnance Survey AC0000849662"
_cache = {}
_net = {}
R_EARTH = 6371008.8
M_PER_DEG = 111195.0
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def _load():
    if not _cache:
        lines, marks = {}, []
        for f in json.loads((NET / "track-centreline-wales.geojson").read_text())["features"]:
            p = f["properties"]
            if f["geometry"]["type"] == "LineString":
                lines.setdefault(str(p.get("asset_id")), []).append((p.get("elr"), p.get("track_id"), f["geometry"]["coordinates"]))
        for f in json.loads((NET / "waymarks-wales.geojson").read_text())["features"]:
            p = f["properties"]
            marks.append((p["elr"], p["value"], p.get("unit", "M"), f["geometry"]["coordinates"]))
        _cache.update(lines=lines, marks=marks)
    return _cache["lines"], _cache["marks"]


def _bbox(parts):
    xs = [c[0] for _, _, cs in parts for c in cs]
    ys = [c[1] for _, _, cs in parts for c in cs]
    return min(xs), min(ys), max(xs), max(ys)


def track_map(assetnum, pad_m=600):
    """The asset's lines (focus), other lines inside a window around it, and waymarks inside that window."""
    lines, marks = _load()
    focus = lines.get(str(assetnum))
    if not focus:
        return None
    x0, y0, x1, y1 = _bbox(focus)
    lat0 = (y0 + y1) / 2
    dy = pad_m / 111_320
    dx = pad_m / (111_320 * math.cos(math.radians(lat0)))
    x0, x1, y0, y1 = x0 - dx, x1 + dx, y0 - dy, y1 + dy
    near = []
    for aid, parts in lines.items():
        if aid == str(assetnum):
            continue
        for elr, tid, cs in parts:
            if any(x0 <= c[0] <= x1 and y0 <= c[1] <= y1 for c in cs):
                near.append({"asset": aid, "elr": elr, "track": tid, "xy": cs})
    elrs = {e for e, _, _ in focus}
    way = [{"elr": e, "miles": v, "xy": c} for e, v, _, c in marks if x0 <= c[0] <= x1 and y0 <= c[1] <= y1 and e in elrs]
    return {"asset": str(assetnum), "elr": focus[0][0], "track": focus[0][1], "bbox": [x0, y0, x1, y1],
            "focus": [c for _, _, c in focus], "near": near[:250], "waymarks": way, "copyright": COPYRIGHT}


# ---------------------------------------------------------------------------------------------- geometry of one asset
def _xy(cs):
    """Lon/lat -> local metres (equirectangular about the first vertex): exact enough over a few km."""
    c = math.cos(math.radians(cs[0][1]))
    return [((x - cs[0][0]) * c * M_PER_DEG, (y - cs[0][1]) * M_PER_DEG) for x, y in cs]


def _cum(xy):
    out = [0.0]
    for i in range(1, len(xy)):
        out.append(out[-1] + math.hypot(xy[i][0] - xy[i - 1][0], xy[i][1] - xy[i - 1][1]))
    return out


def _bearing(a, b):
    d = (math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) + 360) % 360
    return round(d), COMPASS[int((d + 11.25) // 22.5) % 16]


def _resample(xy, cum, step):
    out, i, t = [], 0, 0.0
    while t <= cum[-1]:
        while i < len(cum) - 2 and cum[i + 1] < t:
            i += 1
        f = (t - cum[i]) / max(1e-9, cum[i + 1] - cum[i])
        out.append((xy[i][0] + f * (xy[i + 1][0] - xy[i][0]), xy[i][1] + f * (xy[i + 1][1] - xy[i][1])))
        t += step
    return out


def _radius(a, b, c):
    area = abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2
    return math.dist(a, b) * math.dist(b, c) * math.dist(c, a) / (4 * area) if area > 1e-6 else 1e9


def _along(xy, cum, px, py):
    """Distance from the first vertex, and offset from the line, of the closest point on the line to (px, py)."""
    best = (1e18, 0.0)
    for i in range(len(xy) - 1):
        ax, ay = xy[i]
        dx, dy = xy[i + 1][0] - ax, xy[i + 1][1] - ay
        l2 = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2)) if l2 else 0.0
        d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
        if d < best[0]:
            best = (d, cum[i] + t * math.sqrt(l2))
    return best[1], best[0]


def track_geometry(assetnum, step=10, window=3):
    """Geometry facts for one asset, all computed from the NWR centre line (no Maximo values):
    length, chord, sinuosity, bearings, curvature profile (radius of the circle through points `window` samples apart),
    the points of the line, and the waymarks that fall on it (mileposts with their distance along the track)."""
    lines, marks = _load()
    parts = lines.get(str(assetnum))
    if not parts:
        return None
    elr, tid, cs = parts[0]
    xy = _xy(cs)
    cum = _cum(xy)
    length = cum[-1]
    chord = math.hypot(*xy[-1])
    rs = _resample(xy, cum, step)
    prof = []
    for i, p in enumerate(rs):
        if window <= i < len(rs) - window:
            r = _radius(rs[i - window], p, rs[i + window])
            prof.append([round(i * step), round(min(r, 20000))])
    radii = [r for _, r in prof]
    straight = sum(1 for r in radii if r >= 5000) / len(radii) if radii else 1
    way = []
    for e, v, unit, c in marks:
        if e != elr:
            continue
        px, py = (c[0] - cs[0][0]) * math.cos(math.radians(cs[0][1])) * M_PER_DEG, (c[1] - cs[0][1]) * M_PER_DEG
        if abs(px) > length + 400 or abs(py) > length + 400:
            continue
        s, off = _along(xy, cum, px, py)
        if off < 60:
            way.append({"miles": v, "at_m": round(s), "off_m": round(off), "xy": c})
    way.sort(key=lambda w: w["at_m"])
    b0, c0 = _bearing(xy[0], xy[-1])
    mx_, my_ = rs[len(rs) // 2]                                  # halfway along the line: where the sensor is drawn (indicative)
    cl = math.cos(math.radians(cs[0][1]))
    mid = [round(cs[0][0] + mx_ / (cl * M_PER_DEG), 6), round(cs[0][1] + my_ / M_PER_DEG, 6)]
    return {"asset": str(assetnum), "mid": mid, "elr": elr, "track": tid, "vertices": len(cs), "length_m": round(length), "chord_m": round(chord),
            "sinuosity": round(length / chord, 3) if chord else 1, "bearing": b0, "compass": c0,
            "start": cs[0], "end": cs[-1], "centre": cs[len(cs) // 2],
            "min_radius_m": round(min(radii)) if radii else None, "straight_pct": round(straight * 100),
            "tight_m": sum(step for r in radii if r < 1000), "profile": prof, "step": step, "waymarks": way,
            "xy": cs}


# -------------------------------------------------------------------------------------------- the network, simplified
def _rdp(pts, tol_m):
    """Ramer-Douglas-Peucker on lon/lat points (tol in metres)."""
    c = math.cos(math.radians(pts[0][1]))
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        ax, ay = pts[i]
        dx, dy = (pts[j][0] - ax) * c * M_PER_DEG, (pts[j][1] - ay) * M_PER_DEG
        ln = math.hypot(dx, dy)
        best, bi = -1.0, -1
        for k in range(i + 1, j):
            px, py = (pts[k][0] - ax) * c * M_PER_DEG, (pts[k][1] - ay) * M_PER_DEG
            d = abs(dx * py - dy * px) / ln if ln else math.hypot(px, py)
            if d > best:
                best, bi = d, k
        if best > tol_m:
            keep[bi] = True
            stack += [(i, bi), (bi, j)]
    return [p for p, k in zip(pts, keep) if k]


def network(tol_m=25):
    """All Welsh track lines, simplified (about 190 kB): the backdrop of the overview map. Cached."""
    if "lines" not in _net:
        lines, _ = _load()
        _net["lines"] = [{"a": a, "elr": elr, "xy": [[round(x, 4), round(y, 4)] for x, y in _rdp(cs, tol_m)]}
                         for a, parts in lines.items() for elr, _, cs in parts]
    return _net["lines"]


def centroid(assetnum):
    lines, _ = _load()
    parts = lines.get(str(assetnum))
    if not parts:
        return None
    cs = parts[0][2]
    m = cs[len(cs) // 2]
    return [m[0], m[1]]
