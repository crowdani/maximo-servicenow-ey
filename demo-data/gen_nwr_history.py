#!/usr/bin/env python3
"""Heat-event history on real NWR track assets (replaces the retired TS-* sections for Riley's and Taylor's screens).

  python3 demo-data/gen_nwr_history.py

Writes data/06-events/nwr-heat-events.json (closed incidents HE-N0001...), loaded by `load.py --only events`.
Deterministic. Sections are real Welsh main-line CWR track assets (class Track), spread over the busiest ELRs.
The events are illustrative: they are generated, not NWR records. Same modelling as gen_data.py:
  urgency 1 = threshold-breach event with a temporary speed restriction (TSR), urgency 3 = alert that stayed under watch.
"""
import datetime as dt
import json
import random
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
ORG, SITE = "NWRAIL", "WALES"
DEMO = "9001040992"                                                    # drives the Monitor device TRACK-01
rnd = random.Random(2042)

assets = json.loads((DATA / "10-track-demo/assets.json").read_text())
main = {}
for a in assets:
    s = a["specs"]
    if s["RRTRKUSE"] == "Main line" and s["RRCWR"] == "Y" and a["assetnum"] != DEMO:
        main.setdefault(s["RRELR"], []).append(a["assetnum"])

SPREAD = {"SWM2": 9, "CNH3": 4, "CAM": 3, "HNL1": 2, "BRY": 2, "CAR": 2, "SBA2": 1, "DJP": 1}      # + the demo asset = 25 sections
sections = [DEMO]
for elr, n in SPREAD.items():
    sections += sorted(rnd.sample(sorted(main[elr]), n))
assert len(sections) == 24 + 1

# breach (TSR) events per section: 8 repeat locations (3+ breaches), 8 singles, the rest alert-only; the demo asset has 2
breach = {DEMO: 2}
for i, s in enumerate(sections[1:]):
    breach[s] = [4, 3, 3, 3, 4, 3, 3, 3][i] if i < 8 else (1 if i < 16 else 0)
alerts = {s: 3 if breach[s] >= 3 else 2 for s in sections}

month_w = {1: 1, 2: 1, 3: 1, 4: 2, 5: 4, 6: 7, 7: 9, 8: 9, 9: 5, 10: 2, 11: 1, 12: 1}
start, end = dt.date(2025, 1, 1), dt.date(2026, 11, 20)
days = [start + dt.timedelta(d) for d in range((end - start).days)]
weights = [month_w[d.month] for d in days]


def when():
    d = rnd.choices(days, weights)[0]
    return dt.datetime(d.year, d.month, d.day, rnd.randint(6, 16), 0, tzinfo=dt.timezone.utc)


rows = [{"asset": s, "high": k < breach[s], "date": when()} for s in sections for k in range(breach[s] + alerts[s])]
rows.sort(key=lambda r: r["date"])
out = []
for i, r in enumerate(rows, 1):
    a, d0 = r["asset"], r["date"]
    if r["high"]:
        n = rnd.randint(2, 12)
        fin, desc = d0 + dt.timedelta(days=n), f"Heat buckling risk {a}: TSR 20 mph {n} d (forecast breach, illustrative)"
    else:
        fin, desc = d0 + dt.timedelta(hours=rnd.randint(4, 20)), f"Heat alert {a}: rail temp forecast near threshold, monitored (illustrative)"
    out.append({"ticketid": f"HE-N{i:04d}", "class": "INCIDENT", "description": desc[:100], "assetnum": a, "siteid": SITE, "orgid": ORG,
                "reportedby": "AMORENO", "status": "CLOSED", "urgency": 1 if r["high"] else 3, "impact": 1 if r["high"] else 3,
                "reportdate": d0.isoformat(), "actualstart": d0.isoformat(), "actualfinish": fin.isoformat()})
(DATA / "06-events/nwr-heat-events.json").write_text(json.dumps(out, indent=2) + "\n")
b = [o for o in out if o["urgency"] == 1]
print(f"{len(out)} events on {len(sections)} sections; {len(b)} breach events; "
      f"{sum(1 for v in breach.values() if v >= 3)} repeat sections; "
      f"{sum((dt.datetime.fromisoformat(o['actualfinish']) - dt.datetime.fromisoformat(o['actualstart'])).days for o in b)} TSR days")
