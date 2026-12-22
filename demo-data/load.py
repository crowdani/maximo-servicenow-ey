#!/usr/bin/env python3
"""Idempotent demo-data loader for the Resilient Railway UX prototype.

Follows the ibm-maximo-suite skill (section 3 lifecycle, data-model-loading.md rules):

  preflight -> reference (units, storeroom, items, inventory) -> people ->
  job plan -> assets + meters -> readings -> service requests -> work orders
  -> status changes via wsmethod:changeStatus -> verify

  python3 demo-data/load.py --dry-run     # print payloads + validate against the OS jsonschema
  python3 demo-data/load.py --mock        # same, never touches Maximo writes (DEMO_MODE=mock does this too)
  python3 demo-data/load.py               # preflight + live load
  python3 demo-data/load.py --only people # one functional block
  python3 demo-data/load.py --verify      # query back and assert counts/values
"""
import argparse
import json
import sys
import time
import urllib.parse
from pathlib import Path

from maximo_client import Maximo

DATA = Path(__file__).resolve().parent / "data"

# block -> object structures it needs (checked against apimeta in preflight)
BLOCKS = {
    "reference": ["mxapimeasureunit", "mxapistoreloc", "mxapiitem", "mxapiinventory"],
    "people": ["mxapiperson", "mxapilabor"],
    "jobplan": ["mxapijobplan"],
    "network": ["mxapilocsystem", "mxapioperloc", "mxapiasset"],
    "track": ["mxapioperloc", "mxapiseraddress", "mxapiasset"],
    "assets": ["mxapimeter", "mxapiasset"],
    "readings": ["mxapiasset"],
    "events": ["mxapiincident"],
    "requests": ["mxapisr"],
    "workorders": ["mxapiwodetail", "mxapilabtrans", "mxapiworklog", "mxapiplusgpermitwork", "mxapiperson"],
    "attachments": ["mxapiwodetail", "mxapiincident"],
    "trackdemo": ["mxapiasset", "mxapiassetspare", "mxapiassetattribute", "mxapiclassstructure", "mxapihazard", "mxapijobplan", "mxapipm",
                  "mxapiworkzone", "mxapilinearrefmethod", "mxapiwodetail", "mxapiplusgpermitwork"],
}
ORDER = list(BLOCKS)
SKIP_ASSETS = False        # --skip-assets: trackdemo goes straight to PMs, work orders and permits
LIMIT = 0                  # --limit N: trackdemo loads only the first N track assets (pilot run)

# Named property sets (never "*"): what the response should echo back.
P = dict(
    unit="measureunitid,description", loc="location,siteid,type,status", item="itemnum,status",
    inv="itemnum,location,siteid,curbaltotal", person="personid,displayname", labor="laborcode,personid",
    jp="jpnum,status", meter="metername", asset="assetnum,siteid,status", sr="ticketid,status",
    wo="wonum,siteid,status", lab="laborcode,refwo", wl="recordkey",
    inc="ticketid,status", permit="permitworknum,status", locsys="systemid", oploc="location,status",
)


def jload(rel):
    return json.loads((DATA / rel).read_text())


def validate(m, os_name, payloads, label):
    """Local payload check against the instance jsonschema (skill rule 7)."""
    bad = 0
    for p in payloads:
        for prob in m.validate(os_name, p):
            bad += 1
            print(f"  SCHEMA {label}: {prob}", file=sys.stderr)
    return bad == 0


# --------------------------------------------------------------------- blocks
def b_reference(m):
    ok = True
    units, rooms = jload("01-reference/units.json"), jload("01-reference/storeroom.json")
    items, inv = jload("01-reference/items.json"), jload("01-reference/inventory.json")
    if m.dry_run:
        ok &= validate(m, "mxapimeasureunit", units, "units") & validate(m, "mxapistoreloc", rooms, "storeroom")
        ok &= validate(m, "mxapiitem", items, "items") & validate(m, "mxapiinventory", inv, "inventory")
    ok &= m.bulk_add("mxapimeasureunit", units, ["measureunitid"], P["unit"])
    for r in rooms:
        ok &= m.sync("mxapistoreloc", r, ["location", "siteid"], P["loc"])
    for r in items:
        ok &= m.sync("mxapiitem", r, ["itemnum"], P["item"])
    for r in inv:   # create_only: re-running must not reset balances that work orders have consumed
        ok &= m.sync("mxapiinventory", r, ["itemnum", "location", "siteid"], P["inv"], create_only=True)
    return ok


def b_people(m):
    ok = True
    persons, labor = jload("02-people/persons.json"), jload("02-people/labor.json")
    if m.dry_run:
        ok &= validate(m, "mxapiperson", persons, "persons") & validate(m, "mxapilabor", labor, "labor")
    ok &= m.bulk_add("mxapiperson", persons, ["personid"], P["person"])
    for r in labor:
        ok &= m.sync("mxapilabor", r, ["laborcode", "orgid"], P["labor"])
    return ok


def b_jobplan(m):
    jps = jload("03-jobplan/jobplan.json")
    ok = validate(m, "mxapijobplan", jps, "jobplan") if m.dry_run else True
    for r in jps:   # create_only: SYNC on an existing job plan needs PLUSCJPREVNUM
        ok &= m.sync("mxapijobplan", r, ["jpnum"], P["jp"], create_only=True)
    return ok


def b_network(m):
    """Track network: location system, UP-MAIN, 36 generated track sections (41 with the named five)."""
    ok = True
    systems, locs = jload("04-network/locsystem.json"), jload("04-network/locations.json")
    sections = jload("04-network/sections.json")
    if m.dry_run:
        ok &= validate(m, "mxapilocsystem", systems, "locsystem") & validate(m, "mxapioperloc", locs, "locations")
        ok &= validate(m, "mxapiasset", sections, "sections")
    for r in systems:
        ok &= m.sync("mxapilocsystem", r, ["systemid", "siteid"], P["locsys"], create_only=True)
    for r in locs:
        ok &= m.sync("mxapioperloc", r, ["location", "siteid"], P["oploc"], create_only=True)
    ok &= m.bulk_add("mxapiasset", sections, ["assetnum", "siteid"], P["asset"])
    for r in sections:   # bulk_add skips existing rows, so place them in the chainage hierarchy with a PATCH
        ok &= m.patch("mxapiasset", f'assetnum="{r["assetnum"]}" and siteid="{r["siteid"]}"',
                      {"location": r["location"]}, P["asset"], only_changed=True)
    return ok


def b_track(m):
    """Real Welsh track (NWR GTCL): one ELR-<code> location per ELR, one Track asset per centre line (service address = lat/long).
    Generated by gen_wales_track.py from track-centreline-wales.geojson. Needs the NRTRACK location system (network block)."""
    ok = True
    locs, assets = jload("04-network/elr-locations.json"), jload("04-network/track-assets.json")
    addrs = jload("04-network/track-addresses.json")
    if m.dry_run:
        ok &= validate(m, "mxapioperloc", locs[:3], "elr-locations") & validate(m, "mxapiasset", assets[:3], "track-assets")
        ok &= validate(m, "mxapiseraddress", addrs[:3], "track-addresses")
    for r in locs:
        ok &= m.sync("mxapioperloc", r, ["location", "siteid"], P["oploc"], create_only=True)
    wms = jload("04-network/waymark-locations.json")   # mileposts from the Track Model, under their ELR location
    if m.dry_run:
        ok &= validate(m, "mxapioperloc", wms[:3], "waymark-locations")
    ok &= m.bulk_add("mxapioperloc", wms, ["location", "siteid"], P["oploc"])
    # standalone addresses first: the asset's saddresscode must point at an existing, unattached address
    ok &= m.bulk_add("mxapiseraddress", addrs, ["addresscode"], "addresscode")
    ok &= m.bulk_add("mxapiasset", assets, ["assetnum", "siteid"], P["asset"])
    for r in assets:   # bulk_add skips existing rows, so the link, track ID and Track Model long description go on with a PATCH
        ok &= m.patch("mxapiasset", f'assetnum="{r["assetnum"]}" and siteid="{r["siteid"]}"',
                      {k: r[k] for k in ("saddresscode", "description", "description_longdescription") if k in r},
                      P["asset"], only_changed=True)
    return ok


def b_assets(m):
    ok = True
    meters, assets = jload("05-assets-meters/meters.json"), jload("05-assets-meters/assets.json")
    assetmeters = jload("05-assets-meters/assetmeters.json")
    if m.dry_run:
        ok &= validate(m, "mxapimeter", meters, "meters") & validate(m, "mxapiasset", assets, "assets")
        ok &= validate(m, "mxapiasset", assetmeters, "assetmeters")
    for r in meters:
        ok &= m.sync("mxapimeter", r, ["metername"], P["meter"])
    for r in assets:
        ok &= m.sync("mxapiasset", r, ["assetnum", "siteid"], P["asset"])
    for r in assetmeters:   # child rows MERGE by key, so re-sending never deletes other meters
        ok &= m.sync("mxapiasset", r, ["assetnum", "siteid"], P["asset"])
    # class, hierarchy location and health score of the track sections (62 / 58 / 44 / 76 / 81)
    for r in jload("04-network/asset-updates.json"):
        ok &= m.patch("mxapiasset", f'assetnum="{r["assetnum"]}" and siteid="{r["siteid"]}"',
                      {k: v for k, v in r.items() if k not in ("assetnum", "siteid")}, P["asset"], only_changed=True)
    return ok


def b_readings(m):
    """6 h hourly sensor trend. Meters are GAUGE type: CONTINUOUS meters reject back-dated readings
    (BMXAA2903E), GAUGE meters accept them. Idempotent: a meter that already has a reading is not back-filled."""
    import datetime as dt
    ok = True
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    for r in jload("05-assets-meters/readings.json"):
        where = f'assetnum="{r["assetnum"]}" and siteid="{r["siteid"]}"'
        series = r["hourly"]
        if m.dry_run:
            print(f"  [dry-run] {r['assetnum']} {r['meter']}: {len(series)} hourly readings, latest {series[-1]['value']}")
            continue
        rec = m.one("mxapiasset", where, select="href,assetmeter{metername,lastreading}")
        cur = {x["metername"]: x.get("lastreading") for x in (rec or {}).get("assetmeter", [])}
        have = cur.get(r["meter"])
        if have is None:
            todo = series                    # first load: back-fill the whole trend, oldest first
        elif float(have) != float(series[-1]["value"]):
            todo = [dict(series[-1], hours_ago=0)]   # value changed: append the latest only
        else:
            continue
        for pt in todo:
            ts = (now - dt.timedelta(hours=pt["hours_ago"], minutes=1)).isoformat()
            ok &= m.patch("mxapiasset", where, {"assetmeter": [{"metername": r["meter"], "linearassetmeterid": 0,
                          "newreading": pt["value"], "newreadingdate": ts}]}, P["asset"])
    return ok


def b_events(m):
    """312 heat events over 24 months: EVT-2041 (live), 3 fixed, 309 generated (gen_data.py),
    plus the illustrative history on real NWR track assets (gen_nwr_history.py), which replaced the retired TS-* sections."""
    ok = True
    live, fixed, hist = (jload("06-events/live-event.json"), jload("06-events/fixed-events.json"),
                         jload("06-events/heat-events.json") + jload("06-events/nwr-heat-events.json"))
    if m.dry_run:
        ok &= validate(m, "mxapiincident", live + hist, "events")
    for r in live:
        ok &= m.sync("mxapiincident", r, ["ticketid", "class"], P["inc"], create_only=True)
    for r in fixed:   # HE-TEST1/2 pre-date the loader and cannot be deleted (BMXAA4308E); normalise them
        ok &= m.patch("mxapiincident", f'ticketid="{r["ticketid"]}"',
                      {k: v for k, v in r.items() if k != "ticketid"}, P["inc"], only_changed=True)
    ok &= m.bulk_add("mxapiincident", hist, ["ticketid"], P["inc"])
    return ok


def b_requests(m):
    srs = jload("07-requests/srs.json")
    ok = validate(m, "mxapisr", srs, "srs") if m.dry_run else True
    for r in srs:
        ok &= m.sync("mxapisr", r, ["ticketid", "class"], P["sr"])
    for l in jload("07-requests/links.json"):   # SR originates from the heat event
        ok &= m.patch(l["os"], l["where"], l["body"], P["sr"], only_changed=True)
    return ok


WO_LADDER = ["WAPPR", "APPR", "INPRG", "COMP", "CLOSE"]


def wo_status(m, wonum):
    r = m.one("mxapiwodetail", f'wonum="{wonum}"', select="status")
    return r["status"] if r else None


def advance(m, wonum, target, between=None):
    """Move a work order up the ladder with wsmethod:changeStatus. between[status] runs
    just before the WO enters that status (planned data before INPRG, actuals before COMP)."""
    ok, between = True, between or {}
    where = f'wonum="{wonum}"'
    cur = wo_status(m, wonum)
    if cur is None:                 # dry-run/mock: WO not created yet (or no instance to ask)
        if m.dry_run:
            print(f"  [dry-run] ACTION changeStatus {wonum} -> ... -> {target}")
        return m.dry_run
    while cur in WO_LADDER and WO_LADDER.index(cur) < WO_LADDER.index(target):
        nxt = WO_LADDER[WO_LADDER.index(cur) + 1]
        if nxt in between:
            ok &= between[nxt]()
        ok &= m.change_status("mxapiwodetail", where, nxt)
        cur = wo_status(m, wonum)
    return ok


PERMIT_LADDER = ["REQUEST", "DRAFT", "PREPCOMP", "APPR", "ISSUED"]


def permit_workflow(m):
    """Walk LB-0412 REQUEST -> DRAFT -> PREPCOMP -> APPR -> ISSUED (data/04-network/permit-workflow.json)."""
    w = jload("04-network/permit-workflow.json")
    where = f'permitworknum="{w["permitworknum"]}" and siteid="{w["siteid"]}"'
    if m.dry_run:
        print(f"  [dry-run] permit {w['permitworknum']}: authorise {w['signer']}, then {' -> '.join(w['path'])}")
        return True
    return permit_walk(m, w, where, "ISSUED")


def permit_walk(m, w, where, last="ISSUED"):
    """Move a permit up the ladder as far as `last` (REQUEST, DRAFT, APPR or ISSUED).

    The permit workflow gates every step: validity+unit before PREPCOMP, an approver row signed off by the
    *logged-in* user before APPR (BMXAO0450E), an issuing-authority row marked issued before ISSUED. The signer
    is therefore the API user (CROW), who is given the permit authorisations on his person record.
    Idempotent: a permit already at ISSUED or later is left alone, and a re-run resumes where it stopped."""
    import datetime as dt
    rec = m.one("mxapiplusgpermitwork", where, select="status")
    if not rec:
        return False
    cur, end, ok = rec["status"], PERMIT_LADDER.index(last), True
    if cur not in PERMIT_LADDER[:-1]:
        return True
    if end >= 2:
        ok &= m.patch("mxapiperson", f'personid="{w["signer"]}"', w["signer_authorisations"], "personid", only_changed=True)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    # a state ladder: each rung runs only if the permit is still at or below it, so a re-run resumes where it stopped
    if cur == "REQUEST" and end >= 1:
        ok &= m.change_status("mxapiplusgpermitwork", where, "DRAFT")
        cur = "DRAFT"
    if cur == "DRAFT" and end >= 2:     # children are editable in DRAFT; the approver must be signed off by the logged-in user
        ok &= m.patch("mxapiplusgpermitwork", where, {**w["validity"], "plusgperworkappr": [{
            "personid": w["signer"], "approved": True, "signoffdate": now.isoformat(),
            "comments": w["approval_comment"]}]}, P["permit"])
        ok &= m.change_status("mxapiplusgpermitwork", where, "PREPCOMP")
        cur = "PREPCOMP"
    if cur == "PREPCOMP" and end >= 3:
        ok &= m.change_status("mxapiplusgpermitwork", where, "APPR")
        cur = "APPR"
    if cur == "APPR" and end >= 4:      # the issue row is added at APPR and must be marked issued before ISSUED
        hrs = w["validity"]["permitvalidity"]
        ok &= m.patch("mxapiplusgpermitwork", where, {"plusgperworkiss": [{
            "personid": w["signer"], "issued": True, "signoffdate": now.isoformat(), "startdate": now.isoformat(),
            "finishdate": (now + dt.timedelta(hours=hrs)).isoformat(), "comments": w["issue_comment"]}]}, P["permit"])
        ok &= m.change_status("mxapiplusgpermitwork", where, "ISSUED")
    return ok


def b_workorders(m):
    ok = True
    # 1. schedule / ownership on the seeded work orders
    for u in jload("08-workorders/updates.json"):
        where = f'wonum="{u["wonum"]}" and siteid="{u["siteid"]}"'
        body = {k: v for k, v in u.items() if k not in ("wonum", "siteid")}
        ok &= m.patch("mxapiwodetail", where, body, P["wo"], only_changed=True)
    # 2. WO-88305 lifecycle: WAPPR -> APPR -> (plan) -> INPRG -> (actuals) -> COMP
    s = jload("08-workorders/wo-88305.json")
    pw = f'wonum="{s["planned"]["wonum"]}" and siteid="{s["planned"]["siteid"]}"'

    def plan():
        body = {k: v for k, v in s["planned"].items() if k not in ("wonum", "siteid")}
        return m.patch("mxapiwodetail", pw, body, P["wo"])

    def actuals():
        r = True
        mat = {k: v for k, v in s["actuals_materials"].items() if k not in ("wonum", "siteid")}
        r &= m.patch("mxapiwodetail", pw, mat, P["wo"])
        if m.dry_run or not m.count("mxapilabtrans", f'refwo="{s["labtrans"]["refwo"]}"'):
            r &= m.sync("mxapilabtrans", s["labtrans"], ["refwo", "laborcode", "transdate"], P["lab"])
        if m.dry_run or not m.count("mxapiworklog", f'recordkey="{s["worklog"]["recordkey"]}"'):
            r &= m.sync("mxapiworklog", s["worklog"], ["recordkey", "description"], P["wl"])
        d = {k: v for k, v in s["actuals_dates"].items() if k not in ("wonum", "siteid")}
        return r & m.patch("mxapiwodetail", pw, d, P["wo"])

    ok &= advance(m, "WO-88305", s["target"], {"INPRG": plan, "COMP": actuals})
    for l in jload("08-workorders/links.json"):   # WO-88305 <- EVT-2041, WO-88311 follow-up of WO-88305
        ok &= m.patch("mxapiwodetail", l["where"], l["body"], P["wo"], only_changed=True)
    # 5 measurements as work logs (persona page 7: "5 measurements")
    for r in jload("08-workorders/measurements.json"):
        ok &= m.sync("mxapiworklog", r, ["recordkey", "description"], P["wl"], create_only=True)
    # line block LB-0412 permit, linked to WO-88305 via workorderid
    wid = None if m.dry_run else (m.one("mxapiwodetail", pw, select="workorderid") or {}).get("workorderid")
    for r in jload("04-network/permit.json"):
        ok &= m.sync("mxapiplusgpermitwork", r, ["permitworknum", "siteid"], P["permit"], create_only=True)
        if wid:
            ok &= m.patch("mxapiplusgpermitwork", f'permitworknum="{r["permitworknum"]}" and siteid="{r["siteid"]}"',
                          {"workorderid": wid}, P["permit"], only_changed=True)
    ok &= permit_workflow(m)
    # 3. historic closed work orders (created in one BULK, then walked up the ladder)
    hist = jload("08-workorders/historic.json")
    if m.dry_run:
        ok &= validate(m, "mxapiwodetail", [h["payload"] for h in hist], "historic")
    ok &= m.bulk_add("mxapiwodetail", [h["payload"] for h in hist], ["wonum", "siteid"], P["wo"])
    for h in hist:
        w = h["payload"]["wonum"]
        where = f'wonum="{w}" and siteid="{h["payload"]["siteid"]}"'
        ok &= advance(m, w, "CLOSE", {"COMP": lambda where=where, a=h["actual"]: m.patch("mxapiwodetail", where, a, P["wo"])})
    return ok


def job_plan(m, r):
    """Job plan with tasks, labour and materials. An ACTIVE plan rejects new children and children cannot be sent with the tasks,
    so: create DRAFT with tasks, PATCH the children, then PATCH status to ACTIVE (changeStatus is not authorised for job plans).
    A plan that already has materials/labour or is ACTIVE with none is completed without recreating it."""
    where = f'jpnum="{r["jpnum"]}"'
    if m.dry_run:
        print(f"  [dry-run] JOBPLAN {r['jpnum']}: DRAFT + {len(r['jobtask'])} tasks, then labour/materials, then ACTIVE")
        return True
    rec = m.one("mxapijobplan", where, select="href,status,joblabor{craft},jobmaterial{itemnum}")
    ok = True
    if not rec:
        ok &= m.sync("mxapijobplan", {k: v for k, v in r.items() if k not in ("joblabor", "jobmaterial", "status")} | {"status": "DRAFT"},
                     ["jpnum"], P["jp"], create_only=True)
        rec = m.one("mxapijobplan", where, select="href,status,joblabor{craft},jobmaterial{itemnum}")
    if rec and rec["status"] == "ACTIVE" and any(k in r and not rec.get(k) for k in ("joblabor", "jobmaterial")):
        ok &= m.patch("mxapijobplan", where, {"status": "DRAFT"}, P["jp"])      # re-open a plan that was activated without its children
        rec = m.one("mxapijobplan", where, select="href,status,joblabor{craft},jobmaterial{itemnum}")
    if rec and rec["status"] == "DRAFT":
        kids = {k: r[k] for k in ("joblabor", "jobmaterial") if k in r and not rec.get(k)}
        if kids:
            st, js, _ = m.call("POST", rec["href"] + "?lean=1", kids, {"x-method-override": "PATCH", "patchtype": "MERGE",
                                                                      "properties": "jpnum", "transactionid": m._txn()})
            ok &= m._result("mxapijobplan", f"{r['jpnum']} children", st, js)
        ok &= m.patch("mxapijobplan", where, {"status": "ACTIVE"}, P["jp"])
    return ok


def pmap(fn, items, workers=8):
    """Run fn over items on a small thread pool (Maximo handles ~20 asset updates/s); True only if every call returned True."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(workers) as ex:
        return all(list(ex.map(lambda x: bool(fn(x)), items)))      # list(): every item runs even after a failure


def hrefs(m, os_name, select, where):
    """{assetnum: record} for every record matching where, paged (href is needed for direct child updates)."""
    out, page = {}, 1
    while True:
        rows = m.get(os_name, where, select="assetnum,href," + select, page=100, pageno=page)
        out.update({r["assetnum"]: r for r in rows})
        if len(rows) < 100:
            return out
        page += 1


def b_trackdemo(m):
    """Type-driven demo content for the real Welsh track (gen_track_demo.py): specs, meters, spares, hazards + links, work zones,
    features, relationships, job plans, PMs, open + historic work orders, permits. Hazard wording, specs, readings and permits are illustrative."""
    import datetime as dt
    ok = True
    T = "10-track-demo/"
    attrs = jload(T + "attributes.json")
    ok &= bool(m.bulk_add("mxapimeasureunit", jload(T + "units.json"), ["measureunitid"], P["unit"]))
    for r in jload(T + "lrm.json"):
        ok &= m.sync("mxapilinearrefmethod", r, ["lrm"], "lrm", create_only=True)
    for r in jload(T + "items.json"):
        ok &= m.sync("mxapiitem", r, ["itemnum"], P["item"], create_only=True)
    for r in jload(T + "inventory.json"):
        ok &= m.sync("mxapiinventory", r, ["itemnum", "location", "siteid"], P["inv"], create_only=True)
    ok &= bool(m.bulk_add("mxapimeter", jload(T + "meters.json"), ["metername"], P["meter"]))
    ok &= bool(m.bulk_add("mxapiassetattribute", attrs, ["assetattrid"], "assetattrid"))
    for r in jload(T + "hazards.json"):
        ok &= m.sync("mxapihazard", r, ["hazardid"], "hazardid", create_only=True)
    for r in jload(T + "workzones.json"):
        ok &= m.sync("mxapiworkzone", r, ["workzone", "orgid"], "workzone", create_only=True)
    for r in jload(T + "jobplans.json"):
        ok &= job_plan(m, r)
    if m.dry_run:
        for f, osn in (("pm.json", "mxapipm"), ("workorders-open.json", "mxapiwodetail"), ("permits.json", "mxapiplusgpermitwork")):
            ok &= validate(m, osn, [{k: v for k, v in x.items() if not k.startswith("_")} for x in jload(T + f)[:3]], f)
        print(f"  [dry-run] class 2338 gets {len(attrs)} attributes; {len(jload(T + 'assets.json'))} assets: specs, meters, spares, hazard/zone/feature/relation script")
        return ok

    # class specifications on Track (2338): Maximo adds a blank spec row to every Track asset (about 2,400), so do it once
    cs = m.one("mxapiclassstructure", 'classstructureid="2338"', select="href,classspec{assetattrid}")
    have = {c["assetattrid"] for c in cs.get("classspec", [])}
    new = [{"assetattrid": a["assetattrid"], "classspecusewith": [{"objectname": "ASSET", "objectvalue": "ASSET", "sequence": i + 10}]}
           for i, a in enumerate(attrs) if a["assetattrid"] not in have]
    for n_, spec in enumerate(new, 1):        # one attribute per call: each adds a spec row to every Track asset (~20 s server-side)
        st, js, _ = m.call("POST", cs["href"] + "?lean=1", {"classspec": [spec]},
                           {"x-method-override": "PATCH", "patchtype": "MERGE", "properties": "classstructureid", "transactionid": m._txn()},
                           retries=0, timeout=1500)
        ok &= m._result("mxapiclassstructure", f"classspec {spec['assetattrid']}", st, js)
        print(f"  class 2338: added specification attribute {spec['assetattrid']} ({n_}/{len(new)})", flush=True)

    # FEATURES / RELATION master rows (no REST object structure: script RR_TRACKSETUP)
    links = jload(T + "links.json")
    ok &= script(m, "RR_TRACKSETUP", {"features": links["features"], "relations": links["relations"]}, {"op": "catalog"})

    # per asset
    recs = jload(T + "assets.json")
    lk = {x["asset"]: x for x in links["assets"]}
    if LIMIT:
        recs = recs[:LIMIT]
    numeric = {a["assetattrid"] for a in attrs if a["datatype"] == "NUMERIC"} | {"RRMAXTEMP"}
    wheres = 'assetnum="9001%"' if not LIMIT else f'assetnum in [{",".join(chr(34) + r["assetnum"] + chr(34) for r in recs[:100])}]'
    have_m = hrefs(m, "mxapiasset", "islinear,assetmeter{metername,lastreading,linearassetmeterid}", 'siteid="WALES" and assetnum="9%"') if not LIMIT else \
        {r["assetnum"]: r for r in m.get("mxapiasset", wheres, select="assetnum,href,islinear,assetmeter{metername,lastreading,linearassetmeterid}", page=100)}
    have_s = hrefs(m, "mxapiassetspare", "sparepart{itemnum}", 'siteid="WALES" and assetnum="9%"') if not LIMIT else \
        {r["assetnum"]: r for r in m.get("mxapiassetspare", wheres, select="assetnum,href,sparepart{itemnum}", page=100)}
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)

    def one(r):
        n = r["assetnum"]
        a = have_m.get(n)
        if not a:
            print(f"  FAIL asset {n}: not found", file=sys.stderr)
            return False
        good = True
        hdr = {"x-method-override": "PATCH", "patchtype": "MERGE", "properties": "assetnum", "transactionid": m._txn()}
        span = {"startmeasure": r["linear"]["startmeasure"], "endmeasure": r["linear"]["endmeasure"]}     # linear-asset meters need the span
        # 1. asset: priority, install date, long description (profile appended once), specifications
        rec = m.one("mxapiasset", f'assetnum="{n}" and siteid="WALES"', select="description_longdescription")
        old = (rec or {}).get("description_longdescription", "") or ""
        body = {"priority": r["prio"], "installdate": r["install"],
                "assetspec": [{"assetattrid": k, "classstructureid": "2338", "linearassetspecid": 0,
                               ("numvalue" if k in numeric else "alnvalue"): v} for k, v in r["specs"].items()]}
        if "MAINTENANCE PROFILE" not in old:
            body["description_longdescription"] = old + r["longdesc"]
        if not a.get("islinear"):           # linear (yards from the ELR zero) before any meter exists: the LRM is read-only afterwards
            body |= {"islinear": True, "lrm": "YARDAGE", "startmeasure": r["linear"]["startmeasure"], "endmeasure": r["linear"]["endmeasure"]}
        st, js, _ = m.call("POST", a["href"] + "?lean=1", body, hdr)
        good &= m._result("mxapiasset", f"{n} specs", st, js)
        # 2. meters, then a first reading on any meter still without one (a continuous meter starts at 0, so the reading is dated just ahead)
        if not a.get("assetmeter"):
            st, js, _ = m.call("POST", a["href"] + "?lean=1", {"assetmeter": [
                {"metername": x, "active": True, "avgcalcmethod": "ALL", "linearassetmeterid": 0, **span} for x in r["meters"]]}, {**hdr, "transactionid": m._txn()})
            good &= m._result("mxapiasset", f"{n} meters", st, js)
            fresh = m.one("mxapiasset", f'assetnum="{n}" and siteid="WALES"', select="assetmeter{metername,linearassetmeterid}")
            lid = {x["metername"]: x.get("linearassetmeterid", 0) for x in (fresh or {}).get("assetmeter", [])}
            cur = {}
        else:
            cur = {x["metername"]: x.get("lastreading") for x in a["assetmeter"]}
            lid = {x["metername"]: x.get("linearassetmeterid", 0) for x in a["assetmeter"]}
        if not cur:
            time.sleep(1.5)      # the attach writes a 0 reading; the real one must be dated later
        todo = [x for x in r["meters"] if cur.get(x) in (None, "", "0", 0) and r["readings"][x]]
        if todo:
            ts = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=0)).replace(microsecond=0).isoformat()
            st, js, _ = m.call("POST", a["href"] + "?lean=1", {"assetmeter": [
                {"metername": x, "linearassetmeterid": lid.get(x, 0), "newreading": r["readings"][x], "newreadingdate": ts, **({} if lid.get(x) else span)} for x in todo]},
                {**hdr, "transactionid": m._txn()})
            good &= m._result("mxapiasset", f"{n} readings", st, js)
        # 3. spare parts (own object structure)
        sp = have_s.get(n)
        if sp and not sp.get("sparepart"):
            st, js, _ = m.call("POST", sp["href"] + "?lean=1", {"sparepart": [{"itemnum": k, "quantity": v, "itemsetid": "NRITEMS"} for k, v in r["spares"].items()]},
                               {**hdr, "transactionid": m._txn()})
            good &= m._result("mxapiassetspare", f"{n} spares", st, js)
        return good

    def link(r):
        z = lk[r["assetnum"]]
        return script(m, "RR_TRACKSETUP", {"asset": r["assetnum"], "siteid": "WALES", "orgid": "NWRAIL", "hazards": z["hazards"], "zone": z["zone"],
                                           "features": z["features"], "relations": z["relations"]})

    t0 = dt.datetime.now()
    if SKIP_ASSETS:
        print("  --skip-assets: asset, meter, spare and link passes skipped")
    else:
        ok &= pmap(one, recs)
        ok &= pmap(link, recs)      # second pass: relationships need both ends linear
    print(f"  {len(recs)} assets in {(dt.datetime.now() - t0).seconds}s")

    ids = {r["assetnum"] for r in recs}
    pms = [x for x in jload(T + "pm.json") if x["assetnum"] in ids]
    ok &= bool(m.bulk_add("mxapipm", pms, ["pmnum", "siteid"], "pmnum"))      # already complete after the first full run (3,137)
    def pbulk(osn, recs, key, props, chunk=20):
        """BULK Add in parallel chunks: a work order with a job plan and safety links takes ~1.5 s server-side, so a serial run takes an hour."""
        parts = [recs[i:i + chunk] for i in range(0, len(recs), chunk)]
        return pmap(lambda part: m.bulk_add(osn, part, key, props, chunk=chunk), parts)
    opn = [x for x in jload(T + "workorders-open.json") if x["assetnum"] in ids]
    ok &= pbulk("mxapiwodetail", opn, ["wonum", "siteid"], P["wo"])
    hist = [h for h in jload(T + "workorders-hist.json") if h["payload"]["assetnum"] in ids]
    ok &= pbulk("mxapiwodetail", [h["payload"] for h in hist], ["wonum", "siteid"], P["wo"])

    def close(h):
        w = h["payload"]["wonum"]
        return advance(m, w, "CLOSE", {"COMP": lambda: m.patch("mxapiwodetail", f'wonum="{w}" and siteid="WALES"', h["actual"], P["wo"])})
    ok &= pmap(close, hist)

    wf = jload("04-network/permit-workflow.json")
    perms = [x for x in jload(T + "permits.json") if not LIMIT or x["assetnum"] in ids]

    def permit(p):
        body = {k: v for k, v in p.items() if not k.startswith("_")}
        w = f'permitworknum="{p["permitworknum"]}" and siteid="WALES"'
        good = m.sync("mxapiplusgpermitwork", body, ["permitworknum", "siteid"], P["permit"], create_only=True)
        wo = m.one("mxapiwodetail", f'wonum="WO-{p["assetnum"]}-I" and siteid="WALES"', select="workorderid")   # the permit covers the lead asset's inspection
        if wo and wo.get("workorderid"):
            good &= m.patch("mxapiplusgpermitwork", w, {"workorderid": wo["workorderid"]}, P["permit"], only_changed=True)
        return good & permit_walk(m, wf, w, p["_target"])
    ok &= pmap(permit, perms, workers=4)
    return ok


def script(m, name, body, params=None):
    """POST a JSON body to an automation script (maximo-scripts/RR_*.py); the script reports errors in the body, not the HTTP status."""
    if m.dry_run:
        return True
    q = urllib.parse.urlencode({"dryrun": 0, **(params or {})})
    st, js, _ = m.call("POST", f"{m.root}/script/{name}?{q}", body, {"x-public-uri": None})
    if st != 200 or (isinstance(js, dict) and js.get("error")):
        print(f"  FAIL script {name} {body.get('asset', '')}: HTTP {st} {str(js)[:240]}", file=sys.stderr)
        return False
    return True


def b_attachments(m):
    """Evidence photos on WO-88305 and the 14-file evidence pack on EVT-2041 (doclinks)."""
    ok = True
    files = DATA / "09-attachments" / "files"
    for key, spec in jload("09-attachments/manifest.json").items():
        for f in spec["files"]:
            ok &= m.attach(spec["os"], spec["where"], f["file"], (files / f["file"]).read_bytes(),
                           f["mime"], f["description"])
    return ok


LOADERS = dict(reference=b_reference, people=b_people, jobplan=b_jobplan, network=b_network, track=b_track, trackdemo=b_trackdemo, assets=b_assets,
               readings=b_readings, events=b_events, requests=b_requests, workorders=b_workorders,
               attachments=b_attachments)


# --------------------------------------------------------------------- verify
def verify(m):
    pids = ",".join('"%s"' % p["personid"] for p in jload("02-people/persons.json"))
    items = ",".join('"%s"' % i["itemnum"] for i in jload("01-reference/items.json"))
    srs = ",".join('"%s"' % s["ticketid"] for s in jload("07-requests/srs.json"))
    meters = ",".join('"%s"' % x["metername"] for x in jload("05-assets-meters/meters.json"))
    room = jload("01-reference/storeroom.json")[0]["location"]
    hist = ",".join('"%s"' % h["payload"]["wonum"] for h in jload("08-workorders/historic.json"))
    checks = [
        ("units", "mxapimeasureunit", 'measureunitid in ["TONNE","EACH","MM","DEGC"]', 4),
        ("storeroom", "mxapistoreloc", f'location="{room}"', 1),
        ("items", "mxapiitem", f"itemnum in [{items}]", 2),
        ("inventory", "mxapiinventory", f'location="{room}"', 2),
        ("persons", "mxapiperson", f"personid in [{pids}]", 6),
        ("labor", "mxapilabor", f"laborcode in [{pids}]", 6),
        ("job plan JP-CWR-04", "mxapijobplan", 'jpnum="JP-CWR-04"', 1),
        ("meters (GAUGE)", "mxapimeter", f'metername in [{meters}] and metertype="GAUGE"', 2),
        ("sensor asset TS-1142-S3", "mxapiasset", 'assetnum="TS-1142-S3"', 1),
        ("service requests", "mxapisr", f"ticketid in [{srs}]", 2),
        ("WO-88305 COMP/CLOSE", "mxapiwodetail", 'wonum="WO-88305" and status in ["COMP","CLOSE"]', 1),
        ("WO-88305 labour transactions", "mxapilabtrans", 'refwo="WO-88305"', 1),
        ("WO-88305 work log", "mxapiworklog", 'recordkey="WO-88305"', 1),
        ("WO-88231 scheduled", "mxapiwodetail", 'wonum="WO-88231" and schedstart="*"', 1),
        ("closed historic WOs", "mxapiwodetail", f'wonum in [{hist}] and status="CLOSE"', 10),
    ]
    for ts, n in {"TS-1142": 7, "TS-0987": 5, "TS-1201": 4, "TS-0766": 2, "TS-1330": 1}.items():
        checks.append((f"WOs on {ts} (persona page 9)", "mxapiwodetail", f'assetnum="{ts}" and istask=0', n))
    checks += [
        ("heat events (24 months, page 8)", "mxapiincident", 'class="INCIDENT"', 312),
        ("breach events (urgency 1)", "mxapiincident", 'class="INCIDENT" and urgency=1', 41),
        ("TS-1142 breach events (page 9: 5)", "mxapiincident", 'assetnum="TS-1142" and urgency=1', 5),
        ("UP-MAIN in location system", "mxapioperloc", 'location="UP-MAIN"', 1),
        ("5 chainage segments under UP-MAIN", "mxapioperloc", 'location="UP-MAIN-S%"', 5),
        ("sections placed in the hierarchy", "mxapiasset", 'siteid="WALES" and assetnum="TS-%" and location="UP-MAIN-S%"', 42),
        ("LB-0412 permit ISSUED", "mxapiplusgpermitwork", 'permitworknum="LB-0412" and status="ISSUED"', 1),
        ("LB-0412 permit linked to WO-88305", "mxapiplusgpermitwork", 'permitworknum="LB-0412" and workorderid>0', 1),
        ("WO-88305 originates from EVT-2041", "mxapiwodetail", 'wonum="WO-88305" and origrecordid="EVT-2041"', 1),
        ("WO-88311 follow-up of WO-88305", "mxapiwodetail", 'wonum="WO-88311" and origrecordid="WO-88305"', 1),
        ("SRs originate from EVT-2041", "mxapisr", 'ticketid in ["SR-UX-01","SR-UX-02"] and origrecordid="EVT-2041"', 2),
        ("WO-88305 measurements", "mxapiworklog", 'recordkey="WO-88305" and description="Measurement%"', 5),
        # the demo now runs on real NWR track assets; the TS- records above are history (assets DECOMMISSIONED by decommission_ts.py)
        ("NWR generated heat events HE-N%", "mxapiincident", 'class="INCIDENT" and ticketid="HE-N%"', 94),
        ("NWR track assets with a heat limit", "mxapiasset", 'siteid="WALES" and assetnum="9%" and assetspec.assetattrid="RRMAXTEMP"', 2000),
        ("TS- assets all DECOMMISSIONED", "mxapiasset", 'siteid="WALES" and assetnum="TS-%" and status="DECOMMISSIONED"', 42),
    ]
    bad = 0
    for label, osn, where, want in checks:
        got = m.count(osn, where)
        bad += got < want
        print(f"  {'OK ' if got >= want else 'GAP'} {label}: {got} (expected >= {want})")
    # attachments: 4 photos on WO-88305, 14 evidence files on EVT-2041
    for key, spec in jload("09-attachments/manifest.json").items():
        rec = m.one(spec["os"], spec["where"])
        n = len(m.call("GET", rec["href"] + "/doclinks?lean=1")[1].get("member", [])) if rec else 0
        want = len(spec["files"])
        bad += n < want
        print(f"  {'OK ' if n >= want else 'GAP'} attachments on {key}: {n} (expected >= {want})")
    # health scores (persona page 9)
    for ts, h in {"TS-1142": 62, "TS-0987": 58, "TS-1201": 44, "TS-0766": 76, "TS-1330": 81}.items():
        r = m.one("mxapiasset", f'assetnum="{ts}" and siteid="WALES"', select="assethealth")
        good = r is not None and abs(float(r["assethealth"]) - h) < 0.01
        bad += not good
        print(f"  {'OK ' if good else 'GAP'} health {ts}: {r and r['assethealth']} (expected {h})")
    # nightly health scoring must not own these five (a method would overwrite the seeded scores)
    n = m.count("mxapiasset", 'siteid="WALES" and assetnum in ["TS-1142","TS-0987","TS-1201","TS-0766","TS-1330"] and methodname="%"')
    bad += n != 0
    print(f"  {'OK ' if n == 0 else 'GAP'} named sections with a scoring method: {n} (expected 0)")
    # 6 h sensor trend (page 1 / 5 / 6): 7 hourly readings per meter, latest 2.1 mm / 42.4 degC
    rec = m.one("mxapiasset", 'assetnum="TS-1142-S3" and siteid="WALES"', select="islinear,assetmeter{metername,lastreading}")
    last = {x["metername"]: x.get("lastreading") for x in (rec or {}).get("assetmeter", [])}
    for mt, want in (("LATMOVE", 2.1), ("RAILTEMP", 42.4)):
        good = last.get(mt) is not None and abs(float(last[mt]) - want) < 0.01
        bad += not good
        print(f"  {'OK ' if good else 'GAP'} sensor {mt} latest: {last.get(mt)} (expected {want})")
    # days under TSR (page 8: 186) = whole days of closed urgency-1 incidents
    import datetime as dt
    tot = sum((dt.datetime.fromisoformat(x["actualfinish"]) - dt.datetime.fromisoformat(x["actualstart"])).days
              for x in m.get("mxapiincident", 'class="INCIDENT" and urgency=1 and status="CLOSED"',
                             select="actualstart,actualfinish", page=200))
    bad += tot != 186
    print(f"  {'OK ' if tot == 186 else 'GAP'} days under TSR: {tot} (expected 186)")
    sections = m.count("mxapiasset", 'siteid="WALES" and classstructureid="2338" and assetnum="TS-%"')
    bad += sections < 41
    print(f"  {'OK ' if sections >= 41 else 'GAP'} track sections (class Track): {sections} (expected >= 41)")
    # value assertion, not just counts: 60 t received, 14.2 t issued to WO-88305
    r = m.one("mxapiinventory", f'itemnum="BALLAST-T" and location="{room}"', select="curbaltotal")
    exp = 60 - 14.2
    good = r is not None and abs(r["curbaltotal"] - exp) < 0.01
    bad += not good
    print(f"  {'OK ' if good else 'GAP'} BALLAST-T balance: {r and r['curbaltotal']} (expected {exp:.1f})")
    return bad == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="print payloads and validate them; no writes")
    ap.add_argument("--mock", action="store_true", help="same as --dry-run, never writes to Maximo")
    ap.add_argument("--verify", action="store_true", help="query back and assert counts/values")
    ap.add_argument("--only", choices=ORDER, help="load a single functional block")
    ap.add_argument("--limit", type=int, default=0, help="trackdemo only: load the first N track assets (pilot run)")
    ap.add_argument("--skip-assets", action="store_true", help="trackdemo only: skip the per-asset passes (already loaded) and do PMs, work orders, permits")
    a = ap.parse_args()
    global LIMIT, SKIP_ASSETS
    LIMIT = a.limit
    SKIP_ASSETS = a.skip_assets
    m = Maximo(dry_run=a.dry_run, mock=a.mock)
    blocks = [a.only] if a.only else ORDER
    needed = sorted({o for b in blocks for o in BLOCKS[b]})
    print("== preflight")
    try:
        if not m.preflight(needed):
            if m.mock:
                m.offline = True
                print("  mock mode: continuing without a live instance (no schema validation)")
            else:
                sys.exit("Preflight failed: fix connectivity/auth (see README, 'Preflight') before loading.")
    except Exception as e:  # network down, bad URL
        if not m.mock:
            sys.exit(f"Preflight failed: {e}")
        m.offline = True
        print(f"  mock mode, instance unreachable ({e}): payloads printed, no schema validation")
    if a.verify:
        sys.exit(0 if verify(m) else 1)
    ok = True
    for b in blocks:
        print(f"== {b}")
        ok &= bool(LOADERS[b](m))
    print("== done" if ok else "== done with FAILURES (see stderr)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
