#!/usr/bin/env python3
"""Retire the original demo track sections (assets whose number starts TS-) from the demo.

Dry run by default. With --apply it
  1. closes open TS- incidents (heat events),
  2. cancels open TS- work orders (work in progress is completed, then closed: Maximo will not cancel it),
  3. closes open TS- service requests,
  4. sets every TS- asset (sections and their -S<n> sensors) to DECOMMISSIONED (plain PATCH of status: the changeStatus action
   on assets fails with BMXAA5426E).
Records are kept in Maximo (history cannot be deleted); the apps ignore decommissioned assets.
Issued permits on TS- assets are reported, not touched.

    python3 decommission_ts.py            # show what would change
    python3 decommission_ts.py --apply
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "apps"))
import mx  # noqa: E402
from mx import MxError, SITE  # noqa: E402

APPLY = "--apply" in sys.argv
MEMO = "Demo rebuilt on NWR track assets"
LADDER = ["NEW", "QUEUED", "INPROG", "RESOLVED", "CLOSED"]
log = []


def do(label, fn):
    log.append(label)
    if not APPLY:
        return
    try:
        fn()
    except MxError as e:
        print(f"  FAILED {label}: {e.message[:160]}")


def incidents():
    for i in mx.query("mxapiincident", f'class="INCIDENT" and assetnum="TS-%" and status!="CLOSED" and status!="CAN" and siteid="{SITE}"',
                      "ticketid,status,href", page=200):
        def walk(i=i):
            h = mx.fix(i["href"])
            cur = mx.get(h, **{"oslc.select": "status"})["status"]
            for s in LADDER[LADDER.index(cur) + 1:]:
                mx.change_status(h, s, MEMO)
        do(f"incident {i['ticketid']} {i['status']} -> CLOSED", walk)


def workorders():
    for w in mx.query("mxapiwodetail", f'assetnum="TS-%" and siteid="{SITE}" and istask=0 and status in ["WAPPR","APPR","WSCH","WMATL","WPCOND","INPRG","DEFERRED","COMP"]',
                      "wonum,status,href", page=300):
        h = mx.fix(w["href"])

        def go(w=w, h=h):
            if w["status"] in ("WAPPR", "APPR", "WSCH", "WMATL", "WPCOND"):
                mx.change_status(h, "CAN", MEMO)
            else:                                           # INPRG / DEFERRED / COMP
                if w["status"] == "DEFERRED":
                    mx.change_status(h, "INPRG", MEMO)
                if w["status"] != "COMP":
                    mx.change_status(h, "COMP", MEMO)
                mx.change_status(h, "CLOSE", MEMO)
        do(f"work order {w['wonum']} {w['status']} -> " + ("CAN" if w["status"] in ("WAPPR", "APPR", "WSCH", "WMATL", "WPCOND") else "COMP, CLOSE"), go)


def requests_():
    for s in mx.query("mxapisr", f'class="SR" and assetnum="TS-%" and siteid="{SITE}" and status in ["NEW","QUEUED","INPROG","PENDING","RESOLVED"]', "ticketid,status,href", page=100):
        def close(s=s):
            try:
                mx.change_status(mx.fix(s["href"]), "CLOSED", MEMO)
            except MxError:
                mx.change_status(mx.fix(s["href"]), "CAN", MEMO)
        do(f"service request {s['ticketid']} {s['status']} -> CLOSED", close)


def assets():
    rows = mx.query("mxapiasset", f'assetnum="TS-%" and siteid="{SITE}" and status!="DECOMMISSIONED"', "assetnum,status,href", page=200)
    for a in sorted(rows, key=lambda r: ("-S" not in r["assetnum"][3:], r["assetnum"])):     # sensors first
        do(f"asset {a['assetnum']} {a['status']} -> DECOMMISSIONED", lambda a=a: mx.patch(mx.fix(a["href"]), {"status": "DECOMMISSIONED"}, "status"))


def main():
    workorders(); requests_(); incidents()
    if APPLY:
        print(f"{len(log)} record steps applied; now assets")
        log.clear()
    assets()
    for p in mx.query("mxapiplusgpermitwork", f'assetnum="TS-%" and siteid="{SITE}"', "permitworknum,assetnum,status"):
        print(f"  note: permit {p['permitworknum']} on {p['assetnum']} is {p['status']} (left as is)")
    from collections import Counter
    print(("APPLIED" if APPLY else "DRY RUN") + f": {len(log)} steps")
    for k, v in Counter(l.split(" ")[0] + " -> " + l.split("-> ")[-1] for l in log).items():
        print(f"  {v:4d}  {k}")


if __name__ == "__main__":
    main()
