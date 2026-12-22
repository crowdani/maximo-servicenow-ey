#!/usr/bin/env python3
"""Build the Maximo payloads for the real Welsh track from track-centreline-wales.geojson.

  python3 demo-data/gen_wales_track.py
writes data/04-network/track-addresses.json (mxapiseraddress: standalone lat/long address per line; a nested
                                              serviceaddress on the asset is created unlinked, so it is not used)
       data/04-network/elr-locations.json   (mxapioperloc: one ELR-<code> location per ELR, under UP-MAIN in NRTRACK)
       data/04-network/waymark-locations.json (mxapioperloc: one WM-<ASSET_ID> milepost per waymark, under its ELR location)
       data/04-network/track-assets.json    (mxapiasset: one Track asset per centre line, assetnum = NWR ASSET_ID)
Run extract_track_model.py first for track IDs, mileage and owner (long description); without it the GTCL values are used.
Lat/long: ELR location = mean of its line midpoints; asset = midpoint (by vertex) of its line, as a service address, linked through asset.saddresscode.
"""
import json
from collections import defaultdict
from pathlib import Path

D = Path(__file__).resolve().parent / "data/04-network"
SITE, ORG, SYSTEM, CLASS = "WALES", "NWRAIL", "NRTRACK", "2338"

# Track Model (extract_track_model.py) is the master for ELR / TRACK_ID / mileage / owner; the GTCL only has geometry
TM = json.loads((D / "track-model-attrs.json").read_text()) if (D / "track-model-attrs.json").exists() else {}
# NWR Track Model spec, Appendix A: category of a TRACK_ID by its first two digits (1100 = UP MAIN FAST ...)
KIND = {"1": "UP", "2": "DOWN", "3": "REVERSIBLE/BI-DIRECTIONAL"}
USE = {"1": "MAIN FAST", "2": "SLOW", "3": "GOODS", "4": "SINGLE", "5": "LOOP", "6": "TERMINAL", "7": "CROSSOVER", "8": "OTHER/ENGINE", "9": "SIDING"}


def long_desc(a):
    """Plain-text long description from the Track Model attributes (miles.yards, ownership > 0 %)."""
    t = a["track_id"]
    kind = f" ({KIND[t[0]]} {USE[t[1]]})" if len(t) == 4 and t[0] in KIND and t[1] in USE else ""
    own = ", ".join(f"{k.title()} {v}" for k, v in (x.split(":") for x in a["owner"].split(",")) if v != "0%")
    return (f"ELR {a['elr']}, track ID {t}{kind}.\nMileage {a['start']} to {a['end']} (miles.yards).\nOwnership: {own}.\n"
            f"Source: NWR Track Model {a['extracted']}, ASSET_ID {a['asset_id']} version {a['version']}.\n"
            "Contains Ordnance Survey data (c) Crown copyright and database rights 2026 OS AC0000849662. Information only, not for safety-critical decisions.")


lines = [f["properties"] | {"mid": f["geometry"]["coordinates"][len(f["geometry"]["coordinates"]) // 2]}
         for f in json.loads((D / "track-centreline-wales.geojson").read_text())["features"]
         if f["properties"]["layer"] == "track"]
by_elr = defaultdict(list)
for p in lines:
    by_elr[p["elr"]].append(p)

locs, assets, addrs = [], [], []
for elr, ps in sorted(by_elr.items()):
    lon = sum(p["mid"][0] for p in ps) / len(ps)
    lat = sum(p["mid"][1] for p in ps) / len(ps)
    locs.append({"location": f"ELR-{elr}", "description": f"Engineering Line Reference {elr} - {len(ps)} track lines",
                 "type": "OPERATING", "siteid": SITE, "orgid": ORG, "status": "OPERATING",
                 "plusglatitude": f"{lat:.6f}", "plusglongitude": f"{lon:.6f}",
                 "lochierarchy": [{"systemid": SYSTEM, "parent": "UP-MAIN"}]})
    for p in sorted(ps, key=lambda p: p["asset_id"]):
        tm = TM.get(p["asset_id"])
        if tm:
            p["track_id"] = tm["track_id"]
        assets.append({"assetnum": p["asset_id"], "description": f"Track {elr}" + (f" track ID {p['track_id']}" if p["track_id"] else "") + f" (NWR {p['asset_id']})",
                       "siteid": SITE, "orgid": ORG, "classstructureid": CLASS, "status": "OPERATING", "location": f"ELR-{elr}", "saddresscode": f"NWR{p['asset_id']}",
                       **({"description_longdescription": long_desc({**tm, "asset_id": p["asset_id"]})} if tm else {})})
        addrs.append({"addresscode": f"NWR{p['asset_id']}", "orgid": ORG, "siteid": SITE,
                      "description": f"{elr} track {p['track_id']}" if p["track_id"] else elr,
                      "latitudey": round(p["mid"][1], 6), "longitudex": round(p["mid"][0], 6)})

# Waymarks (extract_track_model.py): one operating location per milepost, under its ELR location, with lat/long
WM = D / "waymarks-wales.geojson"
wms = []
if WM.exists():
    for f in sorted(json.loads(WM.read_text())["features"], key=lambda f: f["properties"]["asset_id"]):
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
        if p["elr"] in by_elr:
            wms.append({"location": f"WM-{p['asset_id']}", "description": f"{p['elr']} waymark {p['value']:.4f} ({'miles' if p['unit'] == 'M' else 'km'})",
                        "type": "OPERATING", "siteid": SITE, "orgid": ORG, "status": "OPERATING",
                        "plusglatitude": f"{lat:.6f}", "plusglongitude": f"{lon:.6f}",
                        "lochierarchy": [{"systemid": SYSTEM, "parent": f"ELR-{p['elr']}"}]})
(D / "waymark-locations.json").write_text(json.dumps(wms, indent=1) + "\n")
(D / "elr-locations.json").write_text(json.dumps(locs, indent=2) + "\n")
(D / "track-addresses.json").write_text(json.dumps(addrs, indent=1) + "\n")
(D / "track-assets.json").write_text(json.dumps(assets, indent=1) + "\n")
print(f"{len(locs)} ELR locations, {len(wms)} waymarks, {len(assets)} track assets")
