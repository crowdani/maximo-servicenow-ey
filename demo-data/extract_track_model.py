#!/usr/bin/env python3
"""Pull the Track Model attributes and Welsh waymarks out of NWR_TrackModel<date>.zip (RDM, Open Government Licence).

  python3 demo-data/extract_track_model.py NWR_TrackModel20261123.zip [wales-boundary.geojson]

writes data/04-network/track-model-attrs.json     ASSET_ID -> {track_id, start, end, owner} for the lines in track-assets
       data/04-network/waymarks-wales.geojson      WGS84 mileposts on the Welsh ELRs, inside the (500 m buffered) boundary
The Track Model is the master for ELR / TRACK_ID / mileage (spec 1.3); the GTCL only improves the geometry.
START/END are mile.yards (16.0647 = 16 miles 647 yards), kept as the source strings.
Needs pyproj, shapely (the boundary file is the one extract_track_geojson.py uses).
"""
import json
import struct
import sys
import tempfile
import zipfile
from pathlib import Path

from pyproj import Transformer
from shapely import transform as shp_transform
from shapely.geometry import Point, shape
from shapely.ops import unary_union
from shapely.prepared import prep
import numpy as np

D = Path(__file__).resolve().parent / "data/04-network"
zf = zipfile.ZipFile(sys.argv[1])
boundary = sys.argv[2] if len(sys.argv) > 2 else "/tmp/g/wales.json"
tmp = Path(tempfile.mkdtemp())
zf.extractall(tmp, [n for n in zf.namelist() if n.startswith(("NWR_TrackCentreLines", "NWR_Waymarks"))])


def dbf(name):
    f = open(tmp / f"{name}.dbf", "rb")
    nrec, hlen, rlen = struct.unpack("<IHH", f.read(32)[4:12])
    fields = []
    while True:
        d = f.read(32)
        if d[0] == 0x0D:
            break
        fields.append((d[:11].split(b"\0")[0].decode(), d[16]))
    f.seek(hlen)
    for _ in range(nrec):
        r, o, v = f.read(rlen), 1, {}
        for nm, ln in fields:
            v[nm] = r[o:o + ln].decode("latin1").strip()
            o += ln
        yield v


def points(name):
    """x, y of every record of a point shapefile, in .dbf order."""
    b = (tmp / f"{name}.shp").read_bytes()
    pos = 100
    while pos < len(b):
        ln = struct.unpack(">i", b[pos + 4:pos + 8])[0] * 2
        yield struct.unpack("<2d", b[pos + 12:pos + 28])
        pos += 8 + ln


def num(s):          # "16.064700000000000" -> "16.0647"
    return f"{float(s):.4f}"


# ---- link attributes for the lines already loaded
assets = {a["assetnum"] for a in json.loads((D / "track-assets.json").read_text())}
attrs = {}
for r in dbf("NWR_TrackCentreLines"):
    if r["ASSET_ID"] in assets:
        attrs[r["ASSET_ID"]] = {"elr": r["ELR"], "track_id": r["TRACK_ID"], "start": num(r["START"]), "end": num(r["END"]),
                                "owner": r["OWNER"], "version": r["VERSION"].split(".")[0], "extracted": r["EXTRACTED"]}
(D / "track-model-attrs.json").write_text(json.dumps(dict(sorted(attrs.items())), indent=0) + "\n")
print(f"track-model-attrs.json: {len(attrs)}/{len(assets)} assets")

# ---- Welsh waymarks
elrs = {a["location"][4:] for a in json.loads((D / "track-assets.json").read_text())}
to_bng = Transformer.from_crs(4326, 27700, always_xy=True)
to_ll = Transformer.from_crs(27700, 4326, always_xy=True)
poly = unary_union([shape(f["geometry"]) for f in json.load(open(boundary))["features"]])
area = prep(shp_transform(poly, lambda a: np.column_stack(to_bng.transform(a[:, 0], a[:, 1]))).buffer(500))
feats = []
for r, (x, y) in zip(dbf("NWR_Waymarks"), points("NWR_Waymarks")):
    if r["ELR"] in elrs and area.contains(Point(x, y)):
        lon, lat = to_ll.transform(x, y)
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
                      "properties": {"asset_id": r["ASSET_ID"], "elr": r["ELR"], "unit": r["UNIT"], "value": float(r["VALUE"])}})
(D / "waymarks-wales.geojson").write_text(json.dumps({"type": "FeatureCollection", "name": "NWR_Waymarks_wales", "features": feats}, separators=(",", ":")))
print(f"waymarks-wales.geojson: {len(feats)} waymarks on {len({f['properties']['elr'] for f in feats})} ELRs")
