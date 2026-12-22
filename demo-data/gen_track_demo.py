#!/usr/bin/env python3
"""Build the demo content for the 2,324 real Welsh track assets, driven by the asset's type.

  python3 demo-data/gen_track_demo.py
writes data/10-track-demo/*.json (loaded by `python3 demo-data/load.py --only trackdemo`).

Type of asset = TRACK_ID category (Track Model spec, Appendix A) x ownership (Track Model OWNER):
  MAIN (main fast / slow / single), FREIGHT (goods / loop), CROSS (crossover), SIDING (terminal / other / siding)
  Network Rail (NR), third party (3P) or mixed (MIX).
REAL data: geometry, ELR, TRACK_ID, mileage, ownership, waymarks, node connectivity (Track Model + GTCL).
ILLUSTRATIVE demo content (labelled as such in Maximo): line speed, rail/sleeper type, criticality, hazards and precautions,
job plans, PM intervals, spares and stock, meter readings, work orders, permits, work zones. Replace before showing as real.
"""
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

D = Path(__file__).resolve().parent / "data"
N, OUT = D / "04-network", D / "10-track-demo"
SITE, ORG, CLASS, STORE = "WALES", "NWRAIL", "2338", "STR-CWMBACH"
NOW = "2026-12-18"
ILL = " (illustrative)"


def h(*k):
    return int(hashlib.md5("|".join(map(str, k)).encode()).hexdigest()[:8], 16)


def pick(seq, *k):
    return seq[h(*k) % len(seq)]


def yd(s):
    mi, y = s.split(".")
    return int(mi) * 1760 + int(y)


def dump(name, obj):
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(json.dumps(obj, indent=1) + "\n")


# ------------------------------------------------------------------ type model (ILLUSTRATIVE)
USE = {"1": "MAIN", "2": "MAIN", "4": "MAIN", "3": "FREIGHT", "5": "FREIGHT", "7": "CROSS", "6": "SIDING", "8": "SIDING", "9": "SIDING"}
KIND = {"1": "Up", "2": "Down", "3": "Reversible"}
ROAD = {"1": "main fast", "2": "slow", "3": "goods", "4": "single", "5": "loop", "6": "terminal", "7": "crossover", "8": "other / engine", "9": "siding"}
SPEED = {"1": (75, 90, 100), "2": (50, 60, 75), "4": (40, 60, 75), "3": (40, 50, 60), "5": (25, 40), "7": (25, 40, 50),
         "6": (15, 20, 25), "8": (10, 15, 20), "9": (10, 15, 20)}
CORE = ["RRHTBUCK", "RRHOTRL", "RRMANHND"]
PROF = {
    "MAIN": dict(label="Main line", crit=5, prio=1, maxt=48, cwr=True, insp=(4, "WEEKS"), jp="JP-TRK-VIS", tonn=(8, 30),
                 rail=["56E1", "60E1"], slp=["Concrete mono-block"] * 6 + ["Steel Y-section"], ballast=300, meters=["TONNAGE", "TQI", "BALLASTDEP"],
                 haz=CORE + ["RRTRAFFC", "RRACCESS", "RRELEC"], ptw=("PERMIT", "3", "NIGHT"),
                 spares=dict(**{"BALLAST-T": 3, "CLAMP-RAIL": 2, "PAD-RAIL": 40, "CLIP-ECLIP": 80, "SLP-CONC": 6})),
    "FREIGHT": dict(label="Freight / loop", crit=3, prio=2, maxt=48, cwr=True, insp=(8, "WEEKS"), jp="JP-TRK-FRT", tonn=(3, 12),
                    rail=["56E1", "113A"], slp=["Concrete mono-block"] * 3 + ["Timber hardwood"] * 2, ballast=250, meters=["TONNAGE", "TQI", "BALLASTDEP"],
                    haz=CORE + ["RRTRAFFC", "RRFRGHT"], ptw=("PERMIT", "2", "DAYLIGHT"),
                    spares={"BALLAST-T": 3, "CLAMP-RAIL": 2, "FISHPLATE": 3, "SLP-CONC": 4, "SLP-TMBR": 3}),
    "CROSS": dict(label="Crossover (S&C)", crit=4, prio=2, maxt=45, cwr=True, insp=(4, "WEEKS"), jp="JP-TRK-SWX", tonn=(4, 15),
                  rail=["56E1", "60E1"], slp=["Timber hardwood"] * 3 + ["Concrete bearers"], ballast=300, meters=["TONNAGE", "TQI", "SWMOVES"],
                  haz=["RRHTBUCK", "RRMANHND", "RRTRAFFC", "RRSWPNT", "RRELEC"], ptw=("PERMIT", "3", "NIGHT"),
                  spares={"SW-BLADE": 1, "XING-NOSE": 1, "STRETCHER": 2, "FISHPLATE": 3, "CLAMP-RAIL": 2}),
    "SIDING": dict(label="Siding / yard", crit=2, prio=3, maxt=52, cwr=False, insp=(6, "MONTHS"), jp="JP-TRK-SID", tonn=(0.1, 1.5),
                   rail=["113A", "56E1"], slp=["Timber hardwood"] * 4 + ["Concrete mono-block"], ballast=180, meters=["TONNAGE"],
                   haz=["RRMANHND", "RRSHUNT", "RRACCESS", "RRHOTRL"], ptw=("PERMIT", "1", "DAY"),
                   spares={"SLP-TMBR": 4, "FISHPLATE": 4, "BALLAST-T": 2, "CLAMP-RAIL": 1}),
}
TP = dict(label="Third party", crit=1, prio=3, insp=(12, "MONTHS"), jp="JP-TRK-3P", ptw=("ACCESS", "2", "DAY"), haz=["RRTHDPTY", "RRMANHND", "RRSHUNT"])

ZONES = [("WZ-CDF", "Cardiff and South Wales Main Line (demo)", 51.48, -3.18), ("WZ-VAL", "South Wales Valleys (demo)", 51.66, -3.30),
         ("WZ-WEST", "Swansea and West Wales (demo)", 51.68, -4.05), ("WZ-MARCH", "Marches and Mid Wales (demo)", 52.20, -3.10),
         ("WZ-NORTH", "North Wales Coast (demo)", 53.20, -3.80)]
ZONE_LABOR = {"WZ-CDF": ["JREYES", "AMORENO"], "WZ-VAL": ["SPATEL", "RCHEN"], "WZ-WEST": ["TBROOKS"], "WZ-MARCH": ["MELLIS"], "WZ-NORTH": ["MELLIS", "TBROOKS"]}

# (itemnum, description, unit cost GBP, stock) - illustrative. BALLAST-T and CLAMP-RAIL already exist in 01-reference.
ITEMS = [("PAD-RAIL", "Rail pad, studded (each)", 4.2, 4000), ("CLIP-ECLIP", "Fastening clip, e-type (each)", 1.9, 8000),
         ("SLP-CONC", "Sleeper, concrete mono-block (each)", 68.0, 600), ("SLP-TMBR", "Sleeper, hardwood timber (each)", 74.0, 300),
         ("FISHPLATE", "Fishplate, rail joint (each)", 21.0, 200), ("SW-BLADE", "Switch blade set, S&C (each)", 2400.0, 6),
         ("XING-NOSE", "Common crossing nose, S&C (each)", 3100.0, 4), ("STRETCHER", "Stretcher bar, S&C (each)", 185.0, 20)]

HAZ = {  # hazardid (<=8) -> (description, [(precautionid (<=8), text <=100)])  - only the new ones; the five existing are in safety-pack
    "RRELEC": ("Electrified line: overhead equipment may be live nearby", [
        ("RRP601", "Confirm OLE isolation with the Route Controller; treat every wire as live until proved dead"),
        ("RRP602", "Keep tools, ladders and long items at least 2 m from any overhead line equipment")]),
    "RRSWPNT": ("Points and crossings: moving switches, trapping and crushing", [
        ("RRP701", "Never put hands or feet in the switch gap; points must be scotched and clipped before work"),
        ("RRP702", "Watch for uneven surfaces at crossings: trip hazard, wear safety boots with ankle support")]),
    "RRSHUNT": ("Yard and siding movements: unsignalled vehicles and shunting", [
        ("RRP801", "Agree the yard protection with the yard controller; no work until movements are stopped"),
        ("RRP802", "Assume any vehicle may move without warning; stay clear of the 6-foot and wagon ends")]),
    "RRFRGHT": ("Freight line: heavy wagons, fuel and ballast spillage", [
        ("RRP901", "Check for spillage and leaks before working; report and cordon any contamination"),
        ("RRP902", "Heavy trains stop slowly: use the lookout and warning system, not eyesight alone")]),
    "RRTHDPTY": ("Third-party land: no Network Rail authority, permission and induction needed", [
        ("RRP611", "Get the owner's written permission and site induction before entering"),
        ("RRP612", "Follow the owner's site rules; Network Rail PTS alone does not authorise access")]),
}

METERS = [("TONNAGE", "Cumulative tonnage (million gross tonnes)", "CONTINUOUS", "MGT"), ("TQI", "Track quality index (std deviation)", "GAUGE", "MM"),
          ("BALLASTDEP", "Measured ballast depth", "GAUGE", "MM"), ("SWMOVES", "Switch operations (count)", "CONTINUOUS", "EACH")]
UNITS = [{"measureunitid": "MGT", "description": "Million gross tonnes", "abbreviation": "MGT"},
         {"measureunitid": "MILES", "description": "Miles", "abbreviation": "mi"}, {"measureunitid": "YARDS", "description": "Yards", "abbreviation": "yd"}]

ATTRS = [  # (assetattrid <=25, description <=100, datatype, unit)
    ("RRTRKUSE", "Track use group (main / freight / crossover / siding)", "ALN", None), ("RRTRKCAT", "Track category from the Track ID", "ALN", None),
    ("RRTRKID", "Track ID (NWR Track Model)", "ALN", None), ("RRELR", "Engineering Line Reference", "ALN", None),
    ("RRMILES", "Mileage from-to (miles.yards, NWR Track Model)", "ALN", None), ("RROWNER", "Ownership (NWR Track Model)", "ALN", None),
    ("RRLINESPD", "Line speed, mph" + ILL, "NUMERIC", None), ("RRRAIL", "Rail section" + ILL, "ALN", None), ("RRSLEEPER", "Sleeper type" + ILL, "ALN", None),
    ("RRCWR", "Continuous welded rail Y/N" + ILL, "ALN", None), ("RRNEUTRAL", "Stress-free (neutral) rail temperature" + ILL, "NUMERIC", "DEGC"),
    ("RRBALLAST", "Design ballast depth" + ILL, "NUMERIC", "MM"), ("RRCRIT", "Criticality 1 (low) to 5 (high)" + ILL, "NUMERIC", None),
    ("RRINSPINT", "Routine inspection interval, days" + ILL, "NUMERIC", None), ("RRGAUGE", "Track gauge", "ALN", None)]


def main():
    tm = json.loads((N / "track-model-attrs.json").read_text())
    assets = json.loads((N / "track-assets.json").read_text())
    addr = {a["addresscode"]: a for a in json.loads((N / "track-addresses.json").read_text())}
    cl = json.loads((N / "track-centreline-wales.geojson").read_text())["features"]
    wm = json.loads((N / "waymarks-wales.geojson").read_text())["features"]
    nodes = {tuple(f["geometry"]["coordinates"]): f["properties"] for f in cl if f["properties"]["layer"] == "node"}
    ends = {f["properties"]["asset_id"]: (tuple(f["geometry"]["coordinates"][0]), tuple(f["geometry"]["coordinates"][-1]))
            for f in cl if f["properties"]["layer"] == "track"}
    marks = defaultdict(list)
    for f in wm:
        p = f["properties"]
        frac = round((p["value"] - int(p["value"])) * 10000)
        if frac < 1760:
            marks[p["elr"]].append((int(p["value"]) * 1760 + frac, p["value"]))

    rec, spares, per, rng, at_node, by_elr = [], [], {}, {}, defaultdict(list), defaultdict(list)
    for a in assets:
        n, t = a["assetnum"], tm[a["assetnum"]]
        tid = t["track_id"]
        own = "NR" if t["owner"].startswith("NETWORK RAIL:100") else ("3P" if "THIRD PARTY:100" in t["owner"] else "MIX")
        use = USE.get(tid[1], "SIDING")
        s, e = sorted((yd(t["start"]), yd(t["end"])))
        e = max(e, s + 1)
        rng[n] = (s, e)
        by_elr[t["elr"]].append(n)
        per[n] = dict(t=t, tid=tid, own=own, use=use, s=s, e=e, elr=t["elr"])
        for end, node in zip(("start", "end"), ends.get(n, (None, None))):
            if node in nodes:
                at_node[node].append((n, s if end == "start" else e))

    # ---- zones: nearest centroid (illustrative areas)
    def zone(n):
        ad = addr["NWR" + n]
        return min(ZONES, key=lambda z: math.hypot(ad["latitudey"] - z[2], (ad["longitudex"] - z[3]) * 0.62))[0]

    # ---- per-asset record (specs, meters, spares, hazards, zone, features, relations)
    FEAT = {1: ("TRKEND", "Track end (one line meets the node)"), 2: ("TRKJOINT", "Track continuation node (two lines meet)"),
            3: ("TURNOUT", "Junction node (three lines meet: turnout)"), 4: ("DIAMOND", "Crossing node (four lines meet: diamond)")}
    out_assets, links, spare_rows = [], [], {}
    for a in assets:
        n = a["assetnum"]
        p = per[n]
        pr = dict(PROF[p["use"]])
        if p["own"] == "3P":
            pr.update({k: TP[k] for k in ("label", "crit", "prio", "insp", "jp", "ptw", "haz")}, label="Third party " + pr["label"].lower())
        spd = pick(SPEED.get(p["tid"][1], (20,)), n, "spd")
        rail, slp = pick(pr["rail"], n, "rail"), pick(pr["slp"], n, "slp")
        cwr = pr.get("cwr", False) and p["own"] != "3P"
        length = p["e"] - p["s"]
        cat = f"{KIND.get(p['tid'][0], 'Other')} {ROAD.get(p['tid'][1], '')}".strip()
        specs = {"RRTRKUSE": pr["label"], "RRTRKCAT": cat, "RRTRKID": p["tid"], "RRELR": p["elr"], "RRMILES": f"{p['t']['start']} to {p['t']['end']}",
                 "RROWNER": p["t"]["owner"].replace(":", " ").replace(",", ", ")[:250], "RRLINESPD": spd, "RRRAIL": rail, "RRSLEEPER": slp,
                 "RRCWR": "Y" if cwr else "N", "RRBALLAST": PROF[p["use"]]["ballast"], "RRCRIT": pr["crit"], "RRINSPINT": pr["insp"][0] * (7 if pr["insp"][1] == "WEEKS" else 30),
                 "RRGAUGE": "Standard 1435 mm", "RRMAXTEMP": PROF[p["use"]]["maxt"]}
        if cwr:
            specs["RRNEUTRAL"] = 27
        meters = PROF[p["use"]]["meters"] if p["own"] != "3P" else ["TONNAGE"]
        lo, hi = PROF[p["use"]]["tonn"]
        read = {"TONNAGE": round(lo + (hi - lo) * (h(n, "t") % 100) / 100, 2), "SWMOVES": 800 + h(n, "sw") % 9000,
                "TQI": round(0.9 + (h(n, "q") % 260) / 100, 2),
                "BALLASTDEP": (125 + h(n, "b") % 25) if h(n, "low") % 28 == 0 else (PROF[p["use"]]["ballast"] - 40 + h(n, "bd") % 80)}
        sp = {k: max(1, math.ceil(v * max(length, 100) / 500)) for k, v in PROF[p["use"]]["spares"].items()}
        cap = {"SW-BLADE": 2, "XING-NOSE": 2, "STRETCHER": 4}
        sp = {k: min(v, cap.get(k, 40)) for k, v in sp.items()}
        sp = {k: v * (40 if k in ("PAD-RAIL", "CLIP-ECLIP") else 1) for k, v in sp.items()}
        sp = {k: min(v, 400) for k, v in sp.items()}
        install = f"{1990 + h(n, 'yr') % 33}-{1 + h(n, 'm') % 12:02d}-15T00:00:00+00:00"
        prof_txt = (f"\n\nMAINTENANCE PROFILE (ILLUSTRATIVE DEMO DATA)\nType: {pr['label']} ({cat}); ownership group {p['own']}.\n"
                    f"Line speed {spd} mph; {rail} rail on {slp.lower()} sleepers; {'continuous welded rail, stress-free 27 C, heat limit ' + str(specs['RRMAXTEMP']) + ' C' if cwr else 'jointed or non-CWR'}.\n"
                    f"Routine inspection every {pr['insp'][0]} {pr['insp'][1].lower()} (job plan {pr['jp']}); hazards: {', '.join(pr['haz'])}.\n"
                    f"Possession/permit regime: {pr['ptw'][0]} level {pr['ptw'][1]}, {pr['ptw'][2].lower()} working. Work zone {zone(n)}.")
        out_assets.append(dict(assetnum=n, prio=pr["prio"], install=install, linear=dict(startmeasure=p["s"], endmeasure=p["e"]), specs=specs,
                               meters=[m for m in meters], readings={m: read[m] for m in meters}, spares=sp, longdesc=prof_txt))
        # features: waymarks inside the asset range, plus the nodes at its two ends
        feats = [dict(feature="MILEPOST", start=v, end=v, label=f"{p['elr']} {mv:.4f}") for v, mv in marks[p["elr"]] if p["s"] <= v <= p["e"]]
        for node, where in zip(ends.get(n, (None, None)), (p["s"], p["e"])):
            if node in nodes and nodes[node]["valency"] in FEAT:
                feats.append(dict(feature=FEAT[nodes[node]["valency"]][0], start=where, end=where, label=f"Node {nodes[node]['asset_id']}"))
        links.append(dict(asset=n, hazards=pr["haz"], zone=zone(n), features=feats, relations=[]))
        spare_rows[n] = sp
    lk = {x["asset"]: x for x in links}

    # ---- relationships: CONNECTS (lines sharing a real centre-line node), PARALLEL (up/down pair, same road, same ELR)
    seen = set()
    for node, mem in at_node.items():
        mem = list(dict.fromkeys(mem))
        for i in range(len(mem)):
            for j in range(i + 1, len(mem)):
                (a, _), (b, _) = mem[i], mem[j]
                if a != b and (a, b) not in seen:
                    seen.add((a, b))
                    for x, y in ((a, b), (b, a)):
                        if x < y:
                            lk[x]["relations"].append(dict(rel="TRKCONNECT", target=y, s0=rng[x][0], s1=rng[x][1], t0=rng[y][0], t1=rng[y][1]))
    for elr, ids in by_elr.items():
        ups = [n for n in ids if per[n]["tid"][0] == "1"]
        downs = defaultdict(list)
        for n in ids:
            if per[n]["tid"][0] == "2":
                downs[per[n]["tid"][1]].append(n)
        for u in ups:
            cands = [(min(rng[u][1], rng[d][1]) - max(rng[u][0], rng[d][0]), d) for d in downs[per[u]["tid"][1]]]
            best = max(cands, default=(0, None))
            if best[0] >= 50:
                d = best[1]
                lk[u]["relations"].append(dict(rel="TRKPARALLEL", target=d, s0=rng[u][0], s1=rng[u][1], t0=rng[d][0], t1=rng[d][1]))
    dump("links.json", dict(
        features=[{"feature": "MILEPOST", "type": "LINEAR", "description": "Milepost / waymark (NWR Track Model)"}] +
                 [{"feature": f, "type": "LINEAR", "description": d} for f, d in FEAT.values()],
        relations=[{"relation": "TRKCONNECT", "description": "Track lines meet at a centre-line node (NWR GTCL)", "type": "BIDIRECTIONAL"},
                   {"relation": "TRKPARALLEL", "description": "Up and down line running side by side on the same ELR", "type": "BIDIRECTIONAL"}],
        assets=links))

    # ---- reference data
    dump("units.json", UNITS)
    dump("lrm.json", [{"lrm": "YARDAGE", "description": "Yards from the ELR zero (miles x 1760 + yards), NWR Track Model", "measureunitid": "YARDS", "basemeasureunitid": "YARDS", "offsetmeasureunitid": "YARDS"}])
    dump("items.json", [{"itemnum": i, "description": d, "itemsetid": "NRITEMS", "orderunit": "EACH", "issueunit": "EACH", "status": "ACTIVE",
                         "rotating": False, "lottype": "NOLOT"} for i, d, _c, _s in ITEMS])
    dump("inventory.json", [{"itemnum": i, "itemsetid": "NRITEMS", "location": STORE, "siteid": SITE, "orgid": ORG, "status": "ACTIVE",
                             "issueunit": "EACH", "orderunit": "EACH", "invcost": [{"avgcost": c, "stdcost": c, "lastcost": c, "orgid": ORG}],
                             "invbalances": [{"curbal": s, "physcnt": s, "binnum": "B1", "orgid": ORG}]} for i, _d, c, s in ITEMS])
    dump("meters.json", [{"metername": m, "description": d, "metertype": t, "measureunitid": u, "readingtype": "ACTUAL"} for m, d, t, u in METERS])
    dump("attributes.json", [dict(assetattrid=a, description=d, datatype=t, orgid=ORG, **({"measureunitid": u} if u else {})) for a, d, t, u in ATTRS])
    dump("hazards.json", [{"hazardid": k, "description": d, "orgid": ORG, "precautionenabled": True,
                           "precaution": [{"precautionid": pid, "description": txt, "siteid": SITE} for pid, txt in pc]} for k, (d, pc) in HAZ.items()])
    dump("workzones.json", [{"workzone": z, "description": d[:50], "type": "ZONE1", "orgid": ORG,
                             "laborworkzone": [{"laborcode": c, "defaultzone": i == 0} for i, c in enumerate(ZONE_LABOR[z])]} for z, d, _la, _lo in ZONES])

    def task(i, d):
        return {"jptask": i * 10, "description": d}
    LAB = {"jobtask": None}
    jps = {
        "JP-TRK-VIS": ("Track visual inspection: main and slow lines (illustrative)", 4.0, ["PTS card, COSS briefing and line block checked; lookout system tested",
                       "Walk the line: rail, fastenings, sleepers, ballast shoulder and drainage", "Measure ballast depth every 20 m; record anything under 150 mm",
                       "Check rail temperature against the asset limit; record neutral temperature on CWR", "Record defects with mileage; report any kink or alignment shift at once",
                       "Hand back to the Route Controller and file the inspection record"], {"CLAMP-RAIL": 1}),
        "JP-TRK-FRT": ("Track inspection: goods and loop lines (illustrative)", 3.0, ["Site briefing, protection arranged with the controller",
                       "Walk the line: rail, joints, fastenings, ballast and spillage", "Check wagon-end clearance and drainage", "Record defects with mileage and report"], {"FISHPLATE": 1}),
        "JP-TRK-SWX": ("Switch and crossing inspection: crossovers (illustrative)", 5.0, ["Site briefing; points scotched and clipped before work",
                       "Inspect switch blades, stretcher bars, crossing nose and check rails", "Check detection and lock operation with the signaller", "Lubricate and adjust; record gauge and wear",
                       "Remove scotches, confirm the points move freely, hand back to the signaller"], {"STRETCHER": 1}),
        "JP-TRK-SID": ("Siding and yard track inspection (illustrative)", 3.0, ["Agree yard protection with the yard controller",
                       "Walk the siding: rail, sleepers, joints and ballast", "Check buffer stops, access and vegetation", "Record defects with mileage and report"], {"SLP-TMBR": 1}),
        "JP-TRK-3P": ("Third-party track interface check (illustrative)", 2.0, ["Contact the owner, agree access and obtain induction",
                       "Visual check of the boundary and interface with the Network Rail line", "Record condition, report any defect to the owner in writing"], {}),
        "JP-TRK-HEAT": ("CWR heat patrol: hot-weather rail inspection (illustrative)", 3.0, ["Brief the crew on the heat-risk safety plan; confirm the rail temperature limit",
                        "Walk the line looking for sun kinks, track shift and loose clamps", "Read rail temperature with the hand-held probe and compare with the sensor",
                        "If lateral movement is over 10 mm or a kink is visible: stop, clear the line, call Control", "Record findings and hand back"], {"CLAMP-RAIL": 2}),
    }
    dump("jobplans.json", [{"jpnum": k, "description": d, "orgid": ORG, "siteid": SITE, "status": "ACTIVE", "jpduration": dur,
                            "jobtask": [task(i + 1, t) for i, t in enumerate(ts)],
                            "joblabor": [{"jptask": 10, "craft": "TRK", "quantity": 2 if "SWX" not in k else 3, "laborhrs": dur}],
                            **({"jobmaterial": [{"jptask": 20, "itemnum": it, "itemqty": q, "itemsetid": "NRITEMS", "location": STORE, "storelocsite": SITE}
                                                for it, q in mat.items()]} if mat else {})}
                           for k, (d, dur, ts, mat) in jps.items()])

    # ---- PMs and work orders
    pms, wos, hist = [], [], []
    for a in assets:
        n = a["assetnum"]
        p = per[n]
        pr = PROF[p["use"]] if p["own"] != "3P" else {**PROF[p["use"]], **TP}
        fr, un = pr["insp"]
        due = f"2027-{1 + h(n, 'd') % 3:02d}-{1 + h(n, 'dd') % 28:02d}T00:00:00+00:00"
        pms.append({"pmnum": f"PM-{n}-I", "description": f"{pr['label'][:30]} inspection {n}", "siteid": SITE, "orgid": ORG, "assetnum": n, "frequency": fr, "frequnit": un,
                    "status": "ACTIVE", "worktype": "PM", "jpnum": pr["jp"], "leadtime": 7, "nextdate": due})
        if p["use"] == "MAIN" and p["own"] != "3P":
            pms.append({"pmnum": f"PM-{n}-H", "description": f"CWR heat patrol {n}", "siteid": SITE, "orgid": ORG, "assetnum": n, "frequency": 12, "frequnit": "MONTHS",
                        "status": "ACTIVE", "worktype": "PM", "jpnum": "JP-TRK-HEAT", "leadtime": 14, "nextdate": f"2027-0{4 + h(n, 'hp') % 3}-01T00:00:00+00:00"})
        night = pr["ptw"][2] in ("NIGHT",)
        d0 = 5 + h(n, "ws") % 40
        import datetime as dt
        sd = dt.date.fromisoformat(NOW) + dt.timedelta(days=d0)
        st, fn = (f"{sd}T01:00:00+00:00", f"{sd}T05:00:00+00:00") if night else (f"{sd}T09:00:00+00:00", f"{sd}T13:00:00+00:00")
        wos.append({"wonum": f"WO-{n}-I", "description": f"{pr['label'][:28]} inspection {n} ELR {p['elr']}", "worktype": "PM", "wopriority": pr["prio"], "assetnum": n,
                    "siteid": SITE, "orgid": ORG, "jpnum": pr["jp"], "reportdate": "2026-12-01T08:00:00+00:00", "schedstart": st, "schedfinish": fn,
                    "wosafetylink": [{"hazardid": z} for z in pr["haz"]]})
        if p["use"] in ("MAIN", "FREIGHT", "CROSS") and p["own"] != "3P":
            hd = dt.date.fromisoformat(NOW) - dt.timedelta(days=30 + h(n, "hd") % 120)
            hist.append({"payload": {"wonum": f"WO-{n}-H", "description": f"Completed inspection {n} ELR {p['elr']}", "worktype": "PM", "wopriority": pr["prio"], "assetnum": n,
                                     "siteid": SITE, "orgid": ORG, "jpnum": pr["jp"], "reportdate": f"{hd - dt.timedelta(days=7)}T08:00:00+00:00",
                                     "schedstart": f"{hd}T01:00:00+00:00", "schedfinish": f"{hd}T05:00:00+00:00"},
                         "actual": {"actstart": f"{hd}T01:00:00+00:00", "actfinish": f"{hd}T05:00:00+00:00"}})
    dump("pm.json", pms)
    dump("workorders-open.json", wos)
    dump("workorders-hist.json", hist)

    # ---- permits: one line-block / access permit per ELR location, regime from the dominant type on that ELR
    permits = []
    for elr, ids in sorted(by_elr.items()):
        nr = [n for n in ids if per[n]["own"] != "3P"]
        dom = max(("MAIN", "CROSS", "FREIGHT", "SIDING"), key=lambda u: sum(1 for n in nr if per[n]["use"] == u)) if nr else None
        cls, lvl, hrs = PROF[dom]["ptw"] if dom else TP["ptw"]
        lead = max(nr or ids, key=lambda n: per[n]["e"] - per[n]["s"])
        title = (f"{'Line block' if cls == 'PERMIT' else 'Third-party access'} ELR {elr}: {PROF[dom]['label'] if dom else 'third-party track'} (demo)")[:100]
        permits.append({"permitworknum": f"PTW-{elr}"[:10], "description": title, "siteid": SITE, "orgid": ORG, "location": f"ELR-{elr}", "assetnum": lead,
                        "ptwclass": cls, "permitlevel": lvl, "workinghours": hrs, "riskassessreq": True,
                        "plusghazardsumm": ("Live railway, heat buckling, manual handling. Illustrative demo content." if cls == "PERMIT"
                                            else "Third-party land: owner's permission and induction required. Illustrative demo content.")[:200],
                        "_target": pick(["REQUEST", "DRAFT", "APPR", "ISSUED", "REQUEST", "ISSUED"], elr, "pt")})
    dump("permits.json", permits)
    print(f"{len(out_assets)} asset records, {sum(len(x['features']) for x in links)} features, {sum(len(x['relations']) for x in links)} relationships, "
          f"{len(pms)} PMs, {len(wos)} open + {len(hist)} historic WOs, {len(permits)} permits")
    dump("assets.json", out_assets)


if __name__ == "__main__":
    main()
