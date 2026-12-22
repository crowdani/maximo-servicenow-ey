#!/usr/bin/env python3
"""Extract track from the NWR Geospatial Track Centre Line GeoPackage to WGS84 GeoJSON.

usage:
  python3 demo-data/extract_track_geojson.py GPKG [ELR]                    (default ELR: MLN1)
  python3 demo-data/extract_track_geojson.py GPKG --boundary B.geojson NAME [BUFFER_M]

--boundary keeps every line that intersects the polygon(s) in B.geojson (WGS84), buffered by BUFFER_M
metres (default 500, so the coastline-clipped ONS boundary does not drop estuary/bridge track).
Lines are kept whole, so those crossing the border run on a little way. Output: track-centreline-NAME.geojson.
Wales boundary (ONS Countries Dec 2023 BGC, OGL):
  https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/Countries_December_2023_Boundaries_UK_BGC/FeatureServer/0/query?where=CTRY23NM%3D%27Wales%27&outSR=4326&f=geojson
Superseded features are dropped; nodes kept are those at a kept line's end points.
Needs: pyproj (and shapely for --boundary).
"""
import json, sqlite3, struct, sys
from pathlib import Path
from pyproj import Transformer

gpkg, args = sys.argv[1], sys.argv[2:]
tf = Transformer.from_crs(27700, 4326, always_xy=True)


def wkb(blob):
    """GeoPackage geometry blob -> list of (x, y) points (LINESTRING) or one (x, y) (POINT)."""
    env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(blob[3] >> 1) & 7]
    b = blob[8 + env:]
    e = "<" if b[0] == 1 else ">"
    t = struct.unpack(e + "I", b[1:5])[0] % 1000
    if t == 1:
        return struct.unpack(e + "2d", b[5:21])
    n = struct.unpack(e + "I", b[5:9])[0]
    return [struct.unpack(e + "2d", b[9 + 16 * i:25 + 16 * i]) for i in range(n)]


def ll(x, y):
    lon, lat = tf.transform(x, y)
    return [round(lon, 6), round(lat, 6)]


if args and args[0] == "--boundary":
    from shapely.geometry import LineString, shape
    from shapely.ops import unary_union
    from shapely.prepared import prep
    from shapely import transform as shp_transform
    import numpy as np
    to_bng = Transformer.from_crs(4326, 27700, always_xy=True)
    polys = unary_union([shape(f["geometry"]) for f in json.load(open(args[1]))["features"]])
    area = prep(shp_transform(polys, lambda a: np.column_stack(to_bng.transform(a[:, 0], a[:, 1]))).buffer(float(args[3]) if len(args) > 3 else 500))
    name, elr = args[2].lower(), None
    # bbox prefilter keeps the exact intersects test off most of GB
    minx, miny, maxx, maxy = area.context.bounds
    where, params = "where 1=1", ()
else:
    elr = args[0] if args else "MLN1"
    name, area = elr.lower(), None
    where, params = "where ELR=?", (elr,)

out = Path(__file__).parent / "data/04-network" / f"track-centreline-{name}.geojson"
db = sqlite3.connect(gpkg)
feats, ends = [], set()
for aid, lelr, trk, src, geom in db.execute(
        f"select ASSET_ID,ELR,TRACK_ID,SOURCE,geom from NWR_GTCL {where} and coalesce(SUPERCEDED,'')<>'YES'", params):
    pts = wkb(geom)
    if area is not None:
        if not (minx <= max(p[0] for p in pts) and min(p[0] for p in pts) <= maxx
                and miny <= max(p[1] for p in pts) and min(p[1] for p in pts) <= maxy):
            continue
        if not area.intersects(LineString(pts)):
            continue
    ends.add((round(pts[0][0], 3), round(pts[0][1], 3))); ends.add((round(pts[-1][0], 3), round(pts[-1][1], 3)))
    feats.append({"type": "Feature",
                  "properties": {"layer": "track", "asset_id": aid, "elr": lelr, "track_id": trk, "source": src},
                  "geometry": {"type": "LineString", "coordinates": [ll(*p) for p in pts]}})
for aid, val, src, geom in db.execute("select ASSET_ID,VALANCY,SOURCE,geom from NWR_GTCLNodes where coalesce(SUPERCEDED,'')<>'YES'"):
    x, y = wkb(geom)
    if (round(x, 3), round(y, 3)) in ends:
        feats.append({"type": "Feature",
                      "properties": {"layer": "node", "asset_id": aid, "valency": val, "source": src},
                      "geometry": {"type": "Point", "coordinates": ll(x, y)}})
out.write_text(json.dumps({"type": "FeatureCollection", "name": f"NWR_GTCL_{name}", "features": feats}, separators=(",", ":")))
n = sum(f["properties"]["layer"] == "track" for f in feats)
print(f"{out}: {n} track lines, {len(feats) - n} nodes, {out.stat().st_size // 1024} KB")
