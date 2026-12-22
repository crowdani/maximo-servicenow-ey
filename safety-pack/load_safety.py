#!/usr/bin/env python3
"""Safety pack for the heat-risk demo: everything a worker needs to assess TS-1142 before going on track.

  python3 safety-pack/load_safety.py --dry-run     # print what would be written
  python3 safety-pack/load_safety.py               # load (idempotent, safe to re-run)
  python3 safety-pack/load_safety.py --verify      # read the pack back through RR_SAFETYPACK

Loads, through the Maximo REST API only:
  1. hazards + precautions                      (mxapihazard, precaution-enabled)
  2. hazard -> asset / location links           (script RR_SAFETYLINK; SAFETYLEXICON has no REST object structure)
  3. asset + location long descriptions         (access, track data, emergency, nearest refuge)
  4. briefing documents on the asset            (doclinks)
  5. watch events on the other tracks           (open INCIDENTs EVT-2042..2044, for the alerts dashboard)

All hazard wording, coordinates, phone numbers and distances are ILLUSTRATIVE demo content. Replace them with the
route's real standards before showing this as anything other than a demo.
Needs RR_SAFETYLINK / RR_SAFETYPACK deployed first:  python3 maximo-scripts/deploy.py
"""
import argparse
import json
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "demo-data"))
from maximo_client import Maximo, explain  # noqa: E402

SITE, ORG = "WALES", "NWRAIL"
ASSET, LOC = "TS-1142", "UP-MAIN-S5"

# hazardid (max 8 chars) -> (description, level, [(precautionid max 8, description max 100)])
HAZARDS = {
    "RRHTBUCK": ("Heat buckling: sudden rail movement", "asset", [
        ("RRP101", "Approach the kink from the cess side only; never stand in line with a visibly kinked rail"),
        ("RRP102", "Stop work and tell the Route Controller at once if the rail moves, cracks or makes noise"),
        ("RRP103", "Measure rail temperature before starting; no work above the limit without the TSR in force"),
    ]),
    "RRHOTRL": ("Hot rail: contact burns and heat stress", "asset", [
        ("RRP301", "Heat-resistant gloves; no bare-skin contact with rail above 45 C"),
        ("RRP302", "Carry drinking water; rest break at least every 45 minutes when working in the sun"),
    ]),
    "RRMANHND": ("Manual handling: ballast, clamps, sleepers", "asset", [
        ("RRP401", "Two-person lift for rail clamps; use the tamper and ballast wagon for ballast, not shovels"),
    ]),
    "RRTRAFFC": ("Live railway: trains at line speed", "location", [
        ("RRP201", "Work only inside the issued line block LB-0412 and under COSS protection"),
        ("RRP202", "Hold a valid PTS card; test the lookout and warning system before starting"),
        ("RRP203", "Brief the whole crew on the nearest position of safety and the refuge points"),
    ]),
    "RRACCESS": ("Access: steep embankment and uneven ballast", "location", [
        ("RRP501", "Use the designated access point only; ankle-support safety boots; torch after dark"),
    ]),
}

ASSET_DETAILS = """TS-1142 TRACK SECTION - UP MAIN, 41+200 TO 41+950 (ILLUSTRATIVE DEMO DATA)

Construction: continuous welded rail (CWR), concrete sleepers, ballast shoulder 450 mm.
Stress-free (neutral) rail temperature: 27 C. Alert limit held on this asset (RRMAXTEMP): 48 C.
Open the Specifications tab for RRMAXTEMP and RRPREDICTION (latest model peak, probability, date).
Sensor: TS-1142-S3 at 41+640 (rail temperature, lateral movement). Monitor device TRACK-01.

Known condition
- Ballast depth at 41+620 / 41+640 measured 85 / 90 mm before WO-88305, 158 / 161 mm after the top-up.
- Ballast at 41+620 not inspected since March. Check the shoulder first.
- 5 heat events on this section in 24 months, 38 TSR days.

What to check on the ground (heat-risk visit)
1. Walk 41+300 to 41+700 with the Route Controller on the line. Look for sun kinks, alignment shift, loose or missing clamps.
2. Measure ballast depth and shoulder width at each 20 m. Record anything under 150 mm.
3. Read rail temperature at the sensor and with the hand-held probe. Record both.
4. If lateral movement is more than 10 mm or any kink is visible: STOP, clear the track and tell the Route Controller.
5. Photograph every defect with chainage.
"""

LOC_DETAILS = """UP-MAIN-S5 - UP MAIN KM 40-50 (ILLUSTRATIVE DEMO DATA)

Access: designated access point AP-41 at 41+150, car park off the B-road, 150 m walk along the cess. Do not use the farm crossing.
Line speed: 75 mph. Trains pass roughly every 8 minutes in the peak. Lookout and warning system is required.
Positions of safety: refuge bays at 41+260, 41+520 and 41+810 (marked with a blue sign). Embankment on the down side is steep: stay on the cess.
Possession: line block LB-0412, Wed 01:00-05:00, Up Main 41+200-41+950, status ISSUED. Hand back to the Route Controller when clear.
Route Controller (Morgan Ellis): 24-hour control desk, 0800 000 0412. Emergency services: give grid ref and AP-41.
Nearest A&E: 14 miles. Mobile signal is poor in the cutting at 41+500: use the track radio.
Environment: heat-season working; shade and water at AP-41 only.
"""

BRIEFING = """HEAT-RISK SITE BRIEFING - TS-1142 (ILLUSTRATIVE DEMO DATA)
Trigger: rail temperature over 48 C limit (asset spec RRMAXTEMP) on sensor TS-1142-S3 / device TRACK-01.

BEFORE LEAVING THE DEPOT
[ ] Work order and safety plan read and signed by every member of the crew
[ ] Line block LB-0412 issued and handed to the COSS (Jordan Reyes, Team Leader, Crew 4)
[ ] PTS cards, hi-vis, heat-resistant gloves, water, track radio, hand-held rail thermometer
[ ] Job plan JP-CWR-04 tasks 10-60 reviewed; 14.2 t ballast and rail clamps loaded

ON ARRIVAL (AP-41, 41+150)
[ ] Report to the Route Controller; confirm the block is in force
[ ] Position of safety briefing: refuges at 41+260, 41+520, 41+810
[ ] Read the rail temperature, note the time. Compare to the dashboard trend.

ASSESS THE TRACK
[ ] Walk 41+300 to 41+700. Look for kinks, alignment shift, missing clamps, ballast depth under 150 mm
[ ] Check S3 sensor reading against the hand-held probe (difference above 2 C: raise a sensor fault)
[ ] Decide: SAFE TO WORK / REDUCE SPEED (TSR) / CLOSE LINE. Tell the Route Controller your decision.

IF ANYTHING MOVES, CRACKS OR MAKES NOISE: clear the track, call the Route Controller, record chainage and time.
"""


def api(m, path, params):
    st, js, _ = m.call("GET", f"{m.root}/script/{path}?{urllib.parse.urlencode(params)}")
    return st, js


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    m = Maximo(dry_run=a.dry_run)
    ok = True

    if a.verify:
        st, js = api(m, "RR_SAFETYPACK", {"assetnum": ASSET, "siteid": SITE})
        print(st, json.dumps(js, indent=1)[:3500])
        want = set(HAZARDS)
        got = {h["hazardid"] for h in js.get("hazards", [])}
        print("hazards linked:", sorted(got), "missing:", sorted(want - got))
        sys.exit(0 if st == 200 and not (want - got) else 1)

    print("== 1. hazards and precautions")
    for hid, (desc, _lvl, precs) in HAZARDS.items():
        rec = {"hazardid": hid, "description": desc, "orgid": ORG, "precautionenabled": True,
               "precaution": [{"precautionid": p, "description": d, "siteid": SITE} for p, d in precs]}
        ok &= m.sync("mxapihazard", rec, ["hazardid"], "hazardid", create_only=True)
        print(f"  {hid} {desc} ({len(precs)} precautions)")

    print("== 2. hazard links to asset / location")
    for hid, (_d, lvl, _p) in HAZARDS.items():
        params = {"hazardid": hid, "siteid": SITE, "orgid": ORG, "dryrun": "1" if a.dry_run else "0"}
        params["assetnum" if lvl == "asset" else "location"] = ASSET if lvl == "asset" else LOC
        st, js = api(m, "RR_SAFETYLINK", params)
        print(f"  {hid} -> {lvl}: HTTP {st} {js.get('action') or explain(js)}")
        ok &= st == 200 and "error" not in js

    print("== 2b. generic hazards on the other tracks in alert (so their safety pack is not empty)")
    for asset, loc in (("TS-0987", "UP-MAIN-S1"), ("TS-1201", "UP-MAIN-S2"), ("TS-0766", "UP-MAIN-S3")):
        for hid, kind, tgt in (("RRHTBUCK", "assetnum", asset), ("RRHOTRL", "assetnum", asset), ("RRTRAFFC", "location", loc)):
            st, js = api(m, "RR_SAFETYLINK", {"hazardid": hid, "siteid": SITE, "orgid": ORG, kind: tgt,
                                              "dryrun": "1" if a.dry_run else "0"})
            print(f"  {hid} -> {tgt}: HTTP {st} {js.get('action') or explain(js)}")
            ok &= st == 200 and "error" not in js

    print("== 3. asset and location detail")
    ok &= m.patch("mxapiasset", f'assetnum="{ASSET}" and siteid="{SITE}"',
                  {"description_longdescription": ASSET_DETAILS}, "assetnum")
    ok &= m.patch("mxapioperloc", f'location="{LOC}" and siteid="{SITE}"',
                  {"description_longdescription": LOC_DETAILS}, "location")

    print("== 4. briefing documents (doclinks on the asset)")
    docs = [
        ("RR-site-briefing-TS-1142.txt", BRIEFING, "Heat-risk site briefing and checklist for the crew"),
        ("RR-access-and-refuge-UP-MAIN-S5.txt", LOC_DETAILS, "Access point, refuges, possession and emergency details"),
    ]
    for fname, text, desc in docs:
        ok &= m.attach("mxapiasset", f'assetnum="{ASSET}" and siteid="{SITE}"', fname, text.encode(), "text/plain", desc)
        print("  ", fname)

    print("== 5. watch events on the other tracks")
    others = [("EVT-2042", "TS-0987", "Heat alert TS-0987: forecast over limit, TSR 20 mph likely", 2),
              ("EVT-2043", "TS-1201", "Heat alert TS-1201: rail temp forecast near threshold, monitored", 3),
              ("EVT-2044", "TS-0766", "Heat alert TS-0766: rail temp forecast near threshold, monitored", 3)]
    for tid, asset, desc, urg in others:
        rec = {"ticketid": tid, "class": "INCIDENT", "description": desc, "assetnum": asset, "siteid": SITE,
               "orgid": ORG, "reportedby": "AMORENO", "urgency": urg, "impact": urg}
        ok &= m.sync("mxapiincident", rec, ["ticketid", "class"], "ticketid,status", create_only=True)
        print("  ", tid, asset, desc)

    print("== done" if ok else "== done with FAILURES (see stderr)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
