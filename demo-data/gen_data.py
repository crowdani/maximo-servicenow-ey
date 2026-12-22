#!/usr/bin/env python3
"""Generate the bulk JSON payloads and attachment files under demo-data/data/ (deterministic).

  python3 demo-data/gen_data.py

Numbers come from the prototype (ux/):
  page 8: 312 heat events, 41 sections, 9 repeat locations, 186 days under TSR (24 months)
  page 9: TS-1142 has 5 heat events and 38 TSR days; TS-1142 7 WOs, TS-0987 5, TS-1201 4, TS-0766 2, TS-1330 1
  page 1: evidence pack of 14 attachments; page 7: 4 photos, 5 measurements, 1 defect

Modelling choices (the prototype's own figures cannot all hold per section otherwise):
  * every heat alert is an INCIDENT (class INCIDENT); urgency 1 = threshold-breach event, 3 = alert only
  * "heat events" on page 9 = urgency-1 incidents; a repeat location = section with >= 3 of them
  * days under TSR = whole days between actualstart and actualfinish of urgency-1 incidents
"""
import datetime as dt
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent / "data"
ORG, SITE = "NWRAIL", "WALES"
rnd = random.Random(2041)


def dump(rel, obj):
    p = HERE / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2) + "\n")


SENSOR = {r["meter"]: r["hourly"] for r in json.loads((HERE / "05-assets-meters/readings.json").read_text())}

# ------------------------------------------------------------------ sections
NAMED = {"TS-1142": 24, "TS-0987": 20, "TS-1201": 16, "TS-0766": 14, "TS-1330": 3}
GEN = [f"TS-{n}" for n in range(2000, 2036)]                  # 36 generated -> 41 sections
extra = 312 - sum(NAMED.values()) - 3 * 0                       # events left for generated sections
gen_total = 312 - sum(NAMED.values())                          # 235
counts = dict(NAMED)
for i, ts in enumerate(GEN):
    counts[ts] = gen_total // 36 + (1 if i < gen_total % 36 else 0)
assert sum(counts.values()) == 312 and len(counts) == 41

dump("04-network/sections.json", [
    {"assetnum": ts, "description": f"Track Section {ts} - Continuous welded rail", "siteid": SITE, "orgid": ORG,
     "classstructureid": "2338", "status": "OPERATING", "assethealth": float(rnd.randint(55, 95)),
     "location": f"UP-MAIN-S{i % 5 + 1}"}          # 5 chainage segments under UP-MAIN (04-network/locations.json)
    for i, ts in enumerate(GEN)])

# ------------------------------------------------------------------ events
HIGH = {"TS-1142": 5, "TS-0987": 4, "TS-1201": 3, "TS-0766": 3, "TS-1330": 0}
for i, ts in enumerate(GEN):
    HIGH[ts] = [3, 4, 3, 3, 4][i] if i < 5 else (1 if i < 15 else 0)   # 5 hidden repeat locations + 10 singles
repeat = [t for t, h in HIGH.items() if h >= 3]
assert len(repeat) == 9, repeat

# TSR days: 186 total; TS-1142 historic = 38 (EVT-2041 is the live one, no closed TSR yet)
tsr = {"TS-1142": [12, 10, 9, 7]}
others = [t for t in HIGH if t != "TS-1142" for _ in range(HIGH[t])]
days = [1] * len(others)
for _ in range(186 - 38 - len(others)):
    days[rnd.randrange(len(others))] += 1
for t, d in zip(others, days):
    tsr.setdefault(t, []).append(d)
assert sum(sum(v) for v in tsr.values()) == 186

month_w = {1: 1, 2: 1, 3: 1, 4: 2, 5: 4, 6: 7, 7: 9, 8: 9, 9: 5, 10: 2, 11: 1, 12: 1}
start, end = dt.date(2024, 12, 1), dt.date(2026, 11, 20)
alldays = [start + dt.timedelta(d) for d in range((end - start).days)]
weights = [month_w[d.month] for d in alldays]


def pick_date():
    d = rnd.choices(alldays, weights)[0]
    return dt.datetime(d.year, d.month, d.day, rnd.randint(6, 16), 0, tzinfo=dt.timezone.utc)


# the two probe incidents HE-TEST1/2 cannot be deleted (BMXAA4308E); they stay as TS-0987 events
FIXED = {"HE-TEST1": ("TS-0987", dt.datetime(2025, 2, 10, 12, tzinfo=dt.timezone.utc)),
         "HE-TEST2": ("TS-0987", dt.datetime(2025, 7, 15, 12, tzinfo=dt.timezone.utc))}
need = {t: counts[t] for t in counts}
need["TS-1142"] -= 1                                           # EVT-2041 (loaded separately, stays open)
for t, _ in FIXED.values():
    need[t] -= 1
slots = [t for t, n in need.items() for _ in range(n)]
rnd.shuffle(slots)
assert len(slots) == 309

# urgency-1 slots first (so TSR days attach), per section
queue = {t: list(tsr.get(t, [])) for t in HIGH}
events = []
for t in sorted(need):
    h = HIGH[t] - (1 if t == "TS-1142" else 0)
    for k in range(need[t]):
        events.append({"asset": t, "high": k < h})
rnd.shuffle(events)
for e in events:
    e["date"] = pick_date()
events.sort(key=lambda e: e["date"])
out = []
for i, e in enumerate(events, 1):
    t, d0 = e["asset"], e["date"]
    if e["high"]:
        n = queue[t].pop(0)
        fin = d0 + dt.timedelta(days=n)
        desc = f"Heat buckling risk {t}: TSR 20 mph {n} d (forecast breach)"
    else:
        fin = d0 + dt.timedelta(hours=rnd.randint(4, 20))
        desc = f"Heat alert {t}: rail temp forecast near threshold, monitored"
    out.append({"ticketid": f"HE-{i:04d}", "class": "INCIDENT", "description": desc[:100], "assetnum": t,
                "siteid": SITE, "orgid": ORG, "reportedby": "AMORENO", "status": "CLOSED",
                "urgency": 1 if e["high"] else 3, "impact": 1 if e["high"] else 3,
                "reportdate": d0.isoformat(), "actualstart": d0.isoformat(), "actualfinish": fin.isoformat()})
assert all(not q for q in queue.values())
dump("06-events/heat-events.json", out)
dump("06-events/live-event.json", [{
    "ticketid": "EVT-2041", "class": "INCIDENT", "description": "Heat buckling risk - TS-1142 (Up Main 41+200-41+950)",
    "assetnum": "TS-1142", "siteid": SITE, "orgid": ORG, "reportedby": "AMORENO", "urgency": 1, "impact": 1,
    "reportdate": "2026-11-24T11:30:00+00:00"}])
dump("06-events/fixed-events.json", [
    {"ticketid": k, "description": f"Heat alert {a}: rail temp forecast near threshold, monitored",
     "urgency": 3, "impact": 3, "reportdate": d.isoformat(), "actualstart": d.isoformat(),
     "actualfinish": (d + dt.timedelta(hours=8)).isoformat()}
    for k, (a, d) in FIXED.items()])
print("events", len(out) + 3, "repeat sections", repeat, "high events", sum(HIGH.values()))

# ------------------------------------------------------------------ attachments
A = HERE / "09-attachments" / "files"
A.mkdir(parents=True, exist_ok=True)


def photo(name, title, depth_mm, sub):
    im = Image.new("RGB", (640, 400), (196, 214, 232))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 220, 640, 400], fill=(112, 104, 94))
    for x in range(0, 640, 48):
        d.rectangle([x, 232, x + 30, 262], fill=(86, 70, 54))
    d.rectangle([0, 238, 640, 246], fill=(170, 170, 176))
    d.rectangle([0, 258, 640, 266], fill=(170, 170, 176))
    top = 400 - int(depth_mm * 1.1)
    d.polygon([(0, 400), (0, top), (640, top - 18), (640, 400)], fill=(142, 134, 120))
    d.text((12, 10), title, fill=(20, 20, 20))
    d.text((12, 28), sub, fill=(20, 20, 20))
    d.text((12, 46), f"ballast depth {depth_mm} mm (limit >= 150)", fill=(150, 0, 0) if depth_mm < 150 else (0, 90, 0))
    im.save(A / name)


photo("WO-88305-before-41+620.png", "BEFORE 41+620 01:46", 85, "TS-1142 Up Main - geo/time stamped")
photo("WO-88305-before-41+640.png", "BEFORE 41+640 01:52", 90, "TS-1142 Up Main - geo/time stamped")
photo("WO-88305-after-41+620.png", "AFTER 41+620 04:31", 158, "TS-1142 Up Main - geo/time stamped")
photo("WO-88305-after-41+640.png", "AFTER 41+640 04:38", 161, "TS-1142 Up Main - geo/time stamped")

pack = {
    "forecast-pack-01-grid.csv": "hour,rail_temp_forecast_c\n" + "\n".join(f"{h},{40 + (h % 24) * 0.5:.1f}" for h in range(48)),
    "forecast-pack-02-peak.txt": "Peak rail temperature forecast 53 C Thu 14:00. Confidence 82%.\n",
    "forecast-pack-03-cutting-effect.txt": "Cutting faces south: sustains higher rail temps than forecast grid.\n",
    # same hourly series that load.py back-fills into the GAUGE meters (05-assets-meters/readings.json)
    "telemetry-01-s3-lateral.csv": "hours_ago,lateral_mm\n" + "\n".join(f"{p['hours_ago']},{p['value']}" for p in SENSOR["LATMOVE"]),
    "telemetry-02-s3-rail-temp.csv": "hours_ago,rail_temp_c\n" + "\n".join(f"{p['hours_ago']},{p['value']}" for p in SENSOR["RAILTEMP"]),
    "telemetry-03-sensor-health.txt": "Sensor TS-1142-S3: battery 91%, last heartbeat 14 min ago.\n",
    "geometry-01-last-run.txt": "Last geometry run: ballast shortfall at 41+620.\n",
    "geometry-02-defects.csv": "chainage,defect\n41+620,ballast shortfall\n41+655,cracked sleeper\n",
    "geometry-03-history.txt": "Buckling history: prior buckle 2019 at 41+640.\n",
    "inspection-01-last-visit.txt": "Ballast profile at 41+620 not inspected since March.\n",
    "inspection-02-interval.txt": "Inspection interval 12 months; proposed 6 months pre-summer.\n",
    "inspection-03-notes.txt": "Patrol notes: formation dry, no drainage defect observed.\n",
    "possession-01-LB-0412.txt": "Line block LB-0412 Wed 01:00-05:00, Up Main 41+200-41+950, Crew 4 PTS J. Reyes.\n",
    "possession-02-impact.txt": "Service impact: none beyond booked block.\n",
}
assert len(pack) == 14
for n, body in pack.items():
    (A / n).write_text(body)
dump("09-attachments/manifest.json", {
    "WO-88305": {"os": "mxapiwodetail", "where": 'wonum="WO-88305" and siteid="WALES"',
                 "files": [{"file": f, "mime": "image/png", "description": f"{f.split('-')[2].upper()} photo {f.split('-')[3][:-4]}"}
                           for f in sorted(p.name for p in A.glob("WO-88305-*.png"))]},
    "EVT-2041": {"os": "mxapiincident", "where": 'ticketid="EVT-2041"',
                 "files": [{"file": n, "mime": "text/csv" if n.endswith(".csv") else "text/plain",
                            "description": "Evidence pack: " + n.rsplit(".", 1)[0]} for n in sorted(pack)]}})

# ------------------------------------------------------------------ measurements (persona page 5/7: 5 measurements)
dump("08-workorders/measurements.json", [
    {"recordkey": "WO-88305", "class": "WORKORDER", "siteid": SITE, "orgid": ORG, "logtype": "WORK", "createby": "JREYES",
     "description": d} for d in (
        "Measurement 1: lateral alignment before +2.4 mm (limit +/-1.0)",
        "Measurement 2: lateral alignment after +0.4 mm (limit +/-1.0)",
        "Measurement 3: ballast depth at 41+620 before 85 mm (limit >= 150)",
        "Measurement 4: ballast depth at 41+620 after 158 mm (limit >= 150)",
        "Measurement 5: rail temp margin -5 C (53 forecast, stress-free 48)")])
print("attachments", len(list(A.iterdir())))
