"""Resilient Railway: domain logic on top of the Maximo REST API.

State is never held here. Every page reads Maximo; every action writes Maximo.
  * persona decisions are worklogs on the heat event, tagged  RR-DECISION / RR-REASSESS / RR-APPROVAL / RR-CLOSURE ...
  * work is a work order from job plan JP-CWR-04 originated from the event
  * evidence is the event's / work order's attachments and 'Measurement' worklogs
"""
import csv
import io
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import geo
import mx
from mx import MxError, SITE, ORG, ident

# The apps work on real NWR track assets (class Track). The original TS-* demo sections are decommissioned and ignored.
# The NWR track asset that drives the Monitor device (and its sensor) is always in scope.
MONITOR_TRACK = "9001040992"


def scope():
    """The track assets the apps work on: every asset that has (or had) a heat event, the Monitor track, and the sensors <asset>-S<n>.
    Derived from Maximo (5 s cache): an asset enters scope when it gets an event or a sensor. TS-* demo sections are excluded."""
    def build():
        inc = mx.query("mxapiincident", 'class="INCIDENT"', "assetnum", page=1000)
        sens = mx.query("mxapiasset", f'siteid="{SITE}" and assetnum="9%-S%" and status="OPERATING"', "assetnum", page=200)
        found = {i["assetnum"] for i in inc if i.get("assetnum")} | {s["assetnum"] for s in sens} | {MONITOR_TRACK}
        return sorted(a for a in found if not a.startswith("TS-"))
    return cached("scope", 5, build)


def scoped(os_name, where, select, page=100):
    """mx.query restricted to the assets in scope(). `where` has no assetnum clause."""
    ids = ",".join(f'"{ident(a)}"' for a in scope())
    return mx.query(os_name, f'{where} and assetnum in [{ids}]', select, page=page)

POOL = ThreadPoolExecutor(8)
PERSONS = {"AMORENO": "Alex Moreno", "SPATEL": "Sam Patel", "JREYES": "Jordan Reyes", "MELLIS": "Morgan Ellis",
           "RCHEN": "Riley Chen", "TBROOKS": "Taylor Brooks", "CROW": "Daniel Crow"}
JOBPLAN = "JP-CWR-04"
ALL_APPS = ["detect", "judge", "plan", "deliver", "reassess", "authorise", "closure", "improve", "invest"]
# What each signed-in user sees. Names and job titles are read from the Maximo person records (people());
# the apps, quote and description are the only role configuration held here (CROW has no title in Maximo).
ROLES = {
    "AMORENO": {"apps": ["detect", "judge", "reassess"], "quote": "I decide what the evidence means",
                "does": "Decide whether a heat alert is real and what to do (Judge), then whether the work has reduced the risk (Reassess)."},
    "SPATEL": {"apps": ["plan"], "quote": "I turn urgency into a plan",
               "does": "Turn an escalated event into an approved work order with crew, materials, permit and hazards."},
    "JREYES": {"apps": ["deliver"], "quote": "I need one trusted task",
               "does": "Do the work safely in the field and record the evidence in Maximo."},
    "MELLIS": {"apps": ["authorise", "closure"], "quote": "I protect the operating railway",
               "does": "Approve, reject or return the engineer's recommendation, then run the closure gate."},
    "RCHEN": {"apps": ["improve"], "quote": "I look for the pattern",
              "does": "Find the repeat-breach pattern across sections and propose a regime change."},
    "TBROOKS": {"apps": ["invest"], "quote": "I invest where evidence is strongest",
                "does": "Decide where to invest in resilience, using the evidence ranking."},
    "CROW": {"title": "Administrator", "apps": ALL_APPS, "quote": "I see the whole journey",
             "does": "Everything: make and reset heat events, and act for any role."},
}
TAGS = ("RR-DECISION", "RR-PLAN", "RR-REASSESS", "RR-APPROVAL", "RR-CLOSURE", "RR-NOTE", "RR-EXCEPTION",
        "RR-DEFECT", "RR-SIGNOFF")
OPEN_WO = ["WAPPR", "APPR", "WSCH", "WMATL", "INPRG", "DEFERRED", "WPCOND"]


def now():
    return datetime.now(timezone.utc)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def par(*fns):
    futs = [POOL.submit(f) for f in fns]
    return [f.result() for f in futs]


_cache, _lock = {}, threading.Lock()


def cached(key, ttl, fn):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    val = fn()
    with _lock:
        _cache[key] = (time.time(), val)
    return val


def bust():
    with _lock:
        _cache.clear()


def person(by):
    by = (by or "CROW").upper()
    if by not in PERSONS:
        raise MxError(400, f"unknown persona {by}")
    return by


def people():
    """The seven personas: display name and job title are read from the Maximo person records."""
    def build():
        ids = ",".join(f'"{k}"' for k in PERSONS)
        rows = {r["personid"]: r for r in mx.query("mxapiperson", f"personid in [{ids}]", "personid,displayname,title", page=20)}
        return {k: {"id": k, "name": rows.get(k, {}).get("displayname") or PERSONS[k],
                    "title": rows.get(k, {}).get("title") or ROLES[k].get("title", ""), **ROLES[k]} for k in PERSONS}
    return cached("people", 300, build)


def persons():
    return {k: v["name"] for k, v in people().items()}


def me(user):
    ppl = people()
    uid = user if user in ppl else "CROW"
    return {"user": uid, "me": ppl[uid], "people": list(ppl.values()), "persons": persons()}


def strip_html(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def clean(m):
    return {k: v for k, v in m.items() if not k.endswith("_collectionref") and k not in ("_rowstamp", "localref")}


# ----------------------------------------------------------------------------------------------------- reads
def parse_pred(v):
    """RRPREDICTION = peak|probability|date|hours|model (written by publish_prediction.py)."""
    try:
        p = (v or "").split("|")
        return {"peak": float(p[0]), "prob": float(p[1]), "date": p[2], "hours": float(p[3]), "model": p[4]}
    except (ValueError, IndexError):
        return None


def asset_info(assetnum):
    a = mx.one("mxapiasset", f'assetnum="{ident(assetnum)}" and siteid="{SITE}"',
               "assetnum,description,location,assethealth,status,priority,classstructureid,"
               "description_longdescription,assetspec{assetattrid,numvalue,alnvalue}")
    if not a:
        return None
    spec = a.get("assetspec") or []
    spec = spec if isinstance(spec, list) else [spec]
    limit = next((s.get("numvalue") for s in spec if s.get("assetattrid") == "RRMAXTEMP"), None)
    pred = next((parse_pred(s.get("alnvalue")) for s in spec if s.get("assetattrid") == "RRPREDICTION"), None)
    d = a.get("description") or ""
    return {"assetnum": a["assetnum"], "location": a.get("location"), "health": a.get("assethealth"),
            "status": a.get("status"), "priority": a.get("priority"), "limit": limit, "prediction": pred,
            "description": "" if "|" in d else d, "details": a.get("description_longdescription") or ""}


def sensor(assetnum, n=60):
    s = mx.one("mxapiasset", f'assetnum="{ident(assetnum)}-S%" and siteid="{SITE}"',
               "assetnum,assetmeter{metername,lastreading,lastreadingdate,measurement{measuredate,measurementvalue}}")
    if not s:
        return None
    meters = {}
    for m in s.get("assetmeter") or []:
        pts = sorted(({"t": x["measuredate"], "v": x["measurementvalue"]} for x in m.get("measurement") or []),
                     key=lambda x: x["t"])
        meters[m["metername"]] = {"last": m.get("lastreading"), "lastdate": m.get("lastreadingdate"), "points": pts[-n:]}
    return {"assetnum": s["assetnum"], "meters": meters}


def docs(owner_href, fetch_text=True):
    """Attachments of a record. Text/CSV bodies (small) are fetched so pages can chart or quote them."""
    r = mx.call("GET", owner_href + "/doclinks").json().get("member", [])
    out = []
    for d in r:
        m = d.get("describedBy") or {}
        name, mime = m.get("fileName") or "", (m.get("format") or {}).get("label", "")
        item = {"id": d["href"].rsplit("/", 1)[-1], "name": name, "description": m.get("description"), "mime": mime,
                "created": m.get("created"), "size": m.get("attachmentSize"), "by": m.get("createby")}
        out.append(item)
    if fetch_text:
        def body(it):
            if it["mime"] in ("text/csv", "text/plain") and (it["size"] or 0) < 40000:
                try:
                    it["text"] = mx.download(f"{owner_href}/doclinks/{it['id']}")[0].decode("utf-8", "replace")
                except MxError:
                    pass
        list(POOL.map(body, out))
        for it in out:
            if it["mime"] == "text/csv" and it.get("text"):
                it["rows"] = list(csv.DictReader(io.StringIO(it["text"])))
                del it["text"]
    return out


def worklogs(cls, key, limit=200):
    rows = mx.query("mxapiworklog", f'recordkey="{ident(key)}" and class="{cls}"',
                    "worklogid,logtype,description,description_longdescription,createby,createdate",
                    page=limit, order="-worklogid")
    out = []
    for w in rows:
        d = w.get("description") or ""
        tag = next((t for t in TAGS if d.startswith(t)), None)
        out.append({"id": w["worklogid"], "logtype": w.get("logtype"), "by": w.get("createby"), "at": w.get("createdate"),
                    "text": d, "tag": tag, "value": d[len(tag):].lstrip(": ").strip() if tag else None,
                    "body": strip_html(w.get("description_longdescription"))})
    return out


def first(logs, tag):
    return next((w for w in logs if w["tag"] == tag), None)


def events():
    inc = mx.query("mxapiincident", 'class="INCIDENT" and status!="CLOSED" and status!="CAN"',
                   "ticketid,description,status,assetnum,urgency,reportdate,location", page=50, order="-reportdate")
    keys = [i["ticketid"] for i in inc]
    q = ",".join(f'"{ident(k)}"' for k in keys) or '""'
    wos = mx.query("mxapiwodetail", f'origrecordclass="INCIDENT" and origrecordid in [{q}] and istask=0 and status!="CAN"',
                   "wonum,status,origrecordid,workorderid", page=200) if keys else []
    logs = mx.query("mxapiworklog", f'class="INCIDENT" and recordkey in [{q}] and description="RR-%"',
                    "worklogid,recordkey,description", page=500) if keys else []
    by_wo = {}
    for w in wos:
        by_wo[w["origrecordid"]] = max(by_wo.get(w["origrecordid"], w), w, key=lambda x: x.get("workorderid", 0))
    marks = {}
    for w in logs:
        tag = next((t for t in TAGS if w["description"].startswith(t)), None)
        if tag:
            marks.setdefault(w["recordkey"], []).append((w["worklogid"], tag, w["description"][len(tag):].lstrip(": ").strip()))
    out = []
    for i in inc:
        k = i["ticketid"]
        m = latest_marks(marks.get(k, []))
        wo = by_wo.get(k)
        out.append({**clean(i), "wonum": wo and wo["wonum"], "wostatus": wo and wo["status"], "tags": sorted(m),
                    "returned": is_returned(m), "decision": (m.get("RR-DECISION") or (0, ""))[1].split(" ")[0],
                    "stage": stage_of(i["status"], wo and wo["status"], m)})
    return out


def latest_marks(rows):
    """rows of (worklogid, tag, value) -> {tag: (worklogid, value)} keeping the newest of each tag."""
    m = {}
    for wid, tag, val in rows:
        if tag not in m or wid > m[tag][0]:
            m[tag] = (wid, val)
    return m


def is_returned(m):
    """The approver rejected or returned the latest reassessment, so it goes back to the engineer."""
    rq, ap = m.get("RR-REASSESS"), m.get("RR-APPROVAL")
    return bool(rq and ap and ap[0] > rq[0] and not ap[1].startswith("Approve"))


def stage_of(status, wostatus, m):
    rq, ap = m.get("RR-REASSESS"), m.get("RR-APPROVAL")
    approved = bool(rq and ap and ap[0] > rq[0] and ap[1].startswith("Approve"))
    s = [("Judge", "RR-DECISION" in m), ("Plan", wostatus is not None),
         ("Deliver", wostatus in ("COMP", "CLOSE")), ("Reassess", bool(rq) and not is_returned(m)),
         ("Authorise", approved), ("Close", status in ("RESOLVED", "CLOSED"))]
    return next((n for n, done in s if not done), "Done")


def event_wo(key):
    r = mx.query("mxapiwodetail", f'origrecordclass="INCIDENT" and origrecordid="{ident(key)}" and istask=0 and status!="CAN"',
                 "wonum,workorderid,status", page=20)
    return max(r, key=lambda x: x.get("workorderid", 0)) if r else None


def event_bundle(key):
    key = ident(key)
    ev = mx.one("mxapiincident", f'ticketid="{key}" and class="INCIDENT"',
                "ticketid,description,description_longdescription,status,urgency,assetnum,location,reportdate,reportedby,href")
    if not ev:
        raise MxError(404, f"event {key} not found")
    a = ev.get("assetnum")
    ev_href = mx.fix(ev.pop("href"))
    (asset, sens, evdocs, logs, srs, wo, permits, openwo, hist_wo, hist_inc, pack) = par(
        lambda: asset_info(a), lambda: sensor(a), lambda: docs(ev_href), lambda: worklogs("INCIDENT", key),
        lambda: mx.query("mxapisr", f'origrecordid="{key}" and origrecordclass="INCIDENT" and class="SR"',
                         "ticketid,description,status,reportdate,reportedby", order="-reportdate"),
        lambda: event_wo(key),
        lambda: mx.query("mxapiplusgpermitwork", f'assetnum="{ident(a)}" and siteid="{SITE}"',
                         "permitworknum,status,description,workorderid"),
        lambda: mx.query("mxapiwodetail", f'assetnum="{ident(a)}" and siteid="{SITE}" and istask=0 and status!="CLOSE" and status!="CAN"',
                         "wonum,status,description,worktype,schedstart,schedfinish,owner,origrecordid", page=30),
        lambda: mx.query("mxapiwodetail", f'assetnum="{ident(a)}" and siteid="{SITE}" and istask=0 and status="CLOSE"',
                         "wonum,description,worktype,actfinish,status", page=15, order="-workorderid"),
        lambda: mx.query("mxapiincident", f'assetnum="{ident(a)}" and class="INCIDENT" and ticketid!="{key}"',
                         "ticketid,description,status,urgency,reportdate,actualstart,actualfinish", page=15, order="-reportdate"),
        lambda: mx.script("RR_SAFETYPACK", assetnum=a, siteid=SITE))
    marks = latest_marks([(w["id"], w["tag"], w["value"]) for w in logs if w["tag"]])
    return {"event": clean(ev), "asset": asset, "sensor": sens, "files": evdocs, "logs": logs, "requests": srs,
            "wo": wo and wo["wonum"], "wostatus": wo and wo["status"], "permits": permits, "open_work": openwo,
            "history_wo": hist_wo, "history_inc": hist_inc, "hazards": pack.get("hazards", []),
            "returned": is_returned(marks), "stage": stage_of(ev["status"], wo and wo["status"], marks), "persons": persons()}


def inventory_check(items):
    out = {}
    for it in items:
        r = mx.query("mxapiinventory", f'itemnum="{ident(it)}" and siteid="{SITE}"',
                     "itemnum,location,avblbalance,issueunit,item{description}", page=5)
        out[it] = [{"location": x["location"], "avail": x.get("avblbalance"), "unit": x.get("issueunit"),
                    "description": (x.get("item") or {}).get("description") if isinstance(x.get("item"), dict) else None}
                   for x in r]
    return out


def jobplan():
    jp = mx.one("mxapijobplan", f'jpnum="{JOBPLAN}"', "jpnum,description,jobtask{jptask,description},joblabor{craft,laborhrs,quantity},jobmaterial{itemnum,itemqty}")
    if not jp:
        return None
    tasks = sorted(({"task": t["jptask"], "description": t["description"]} for t in jp.get("jobtask") or []), key=lambda x: x["task"])
    return {"jpnum": jp["jpnum"], "description": jp.get("description"), "tasks": tasks,
            "labor": jp.get("joblabor") or [], "material": jp.get("jobmaterial") or []}


def plan_view(key):
    b = event_bundle(key)
    items = ["BALLAST-T", "CLAMP-RAIL"]
    inv, jp, crews = par(lambda: inventory_check(items), jobplan,
                         lambda: mx.query("mxapilabor", f'orgid="{ORG}" and status="ACTIVE"', "laborcode,laborcraftrate{craft}", page=100))
    trk = [c["laborcode"] for c in crews if any(x.get("craft") == "TRK" for x in c.get("laborcraftrate") or [])]
    return {**b, "inventory": inv, "jobplan": jp, "crew_trk": trk}


# ---------------------------------------------------------------------------------------------------- writes
def add_log(cls, key, tag, text, by, summary="", logtype="UPDATE"):
    desc = f"{tag}: {summary}".strip().rstrip(":")[:100] if tag else summary[:100]
    body = {"recordkey": key, "class": cls, "siteid": SITE, "orgid": ORG, "logtype": logtype, "description": desc,
            "createby": person(by)}
    if text:
        body["description_longdescription"] = text[:30000]
    mx.create("mxapiworklog", body, "worklogid")
    return desc


def raise_event(assetnum, urgency, text, by):
    if not asset_info(assetnum):
        raise MxError(404, f"asset {assetnum} not found")
    if int(urgency) not in (1, 2, 3):
        raise MxError(400, "urgency must be 1, 2 or 3")
    desc = (text or f"Heat alert {assetnum}: rail temperature forecast near threshold").strip()[:100]
    loc, _ = mx.create("mxapiincident", {"class": "INCIDENT", "description": desc, "assetnum": assetnum, "siteid": SITE,
                                         "orgid": ORG, "urgency": int(urgency), "reportedby": person(by)}, "ticketid,status")
    tid = mx.get(loc, **{"oslc.select": "ticketid"})["ticketid"]
    bust()
    return {"ticketid": tid}


# ---- scenario: make a heat event happen on an asset ------------------------------------------------------
# Writes a complete, believable starting position into Maximo so one event can be followed through all nine apps.
# Everything written is SIMULATED and says so: forecast grid and sensor readings are generated here, the model
# string is "scenario" (not a trained model) and every evidence file carries a "Simulated" line.
SCEN_TAG = "(scenario)"


def scenario_forecast(peak, lo=34.0):
    """48 h rail-temperature grid: starts at the overnight low, peaks at hour 12 (=peak); day two peaks 1.5 C lower."""
    import math
    out = []
    for h in range(48):
        k = 0.5 * (1 - math.cos(2 * math.pi * h / 24))
        out.append((h, round(lo + (peak - lo - (1.5 if h >= 24 else 0)) * k, 1)))
    return out


def ensure_specs(assetnum, limit, pred):
    """Set RRMAXTEMP / RRPREDICTION on the asset's existing spec rows (classstructure 2338 gives every track asset both rows)."""
    h = mx.href("mxapiasset", f'assetnum="{ident(assetnum)}" and siteid="{SITE}"')
    rows = mx.get(h + "/assetspecclass", **{"oslc.where": 'assetattrid in ["RRMAXTEMP","RRPREDICTION"]',
                                           "oslc.select": "assetattrid,assetspecid,classstructureid"}).get("member", [])
    ids = {r["assetattrid"]: r for r in rows}
    if len(ids) < 2:
        raise MxError(409, f"{assetnum} has no RRMAXTEMP/RRPREDICTION spec rows; pick an asset of class Track (2338)")
    spec = []
    for attr, val in (("RRMAXTEMP", {"numvalue": limit}), ("RRPREDICTION", {"alnvalue": pred})):
        r = ids[attr]
        spec.append({"assetattrid": attr, "assetspecid": r["assetspecid"], "linearassetspecid": 0,
                     "classstructureid": r["classstructureid"], **val})
    mx.patch(h, {"assetspec": spec})


def ensure_sensor(assetnum, lat, rail):
    """Sensor asset <asset>-S3 with the RAILTEMP and LATMOVE meters, plus 7 hourly GAUGE readings (simulated)."""
    sn = f"{assetnum}-S3"
    where = f'assetnum="{sn}" and siteid="{SITE}"'
    fresh = not mx.one("mxapiasset", where)
    if fresh:
        mx.create("mxapiasset", {"assetnum": sn, "description": f"Track sensor S3 - lateral movement and rail temperature, {assetnum} (scenario)",
                                 "status": "OPERATING", "siteid": SITE, "orgid": ORG,
                                 "assetmeter": [{"metername": m, "active": True, "avgcalcmethod": "ALL", "linearassetmeterid": 0}
                                                for m in ("LATMOVE", "RAILTEMP")]}, "assetnum")
    h = mx.href("mxapiasset", where)
    t0 = now()
    have = mx.one("mxapiasset", where, "assetmeter{metername,lastreading}")
    seeded = any(m.get("lastreading") is not None for m in (have or {}).get("assetmeter") or [])
    for hrs_ago in ([0] if seeded and not fresh else range(6, -1, -1)):
        ts = iso(t0 - timedelta(hours=hrs_ago, minutes=1))
        f = (6 - hrs_ago) / 6
        for meter, val in (("LATMOVE", round(lat * f ** 1.4, 1)), ("RAILTEMP", round(rail[0] + (rail[1] - rail[0]) * f, 1))):
            mx.patch(h, {"assetmeter": [{"metername": meter, "linearassetmeterid": 0, "newreading": str(val), "newreadingdate": ts}]})
    return sn


def ensure_permit(assetnum):
    """An ISSUED line-block permit on the asset (created and walked through the permit workflow if none exists)."""
    have = mx.query("mxapiplusgpermitwork", f'assetnum="{ident(assetnum)}" and siteid="{SITE}" and status="ISSUED"', "permitworknum")
    if have:
        return have[0]["permitworknum"]
    loc, _ = mx.create("mxapiplusgpermitwork", {"description": f"Line block for {assetnum} (scenario)", "siteid": SITE, "orgid": ORG,
                                                "assetnum": assetnum}, "permitworknum")
    num = mx.get(loc, **{"oslc.select": "permitworknum"})["permitworknum"]
    t = now()
    mx.change_status(loc, "DRAFT", "Scenario permit")
    mx.patch(loc, {"permitvalidity": 4, "permitunits": "HOURS", "plusgperworkappr": [
        {"personid": "CROW", "approved": True, "signoffdate": iso(t), "comments": "Approved - scenario"}]}, "permitworknum")
    mx.change_status(loc, "PREPCOMP", "Scenario permit")
    mx.change_status(loc, "APPR", "Scenario permit")
    mx.patch(loc, {"plusgperworkiss": [{"personid": "CROW", "issued": True, "signoffdate": iso(t), "startdate": iso(t),
                                        "finishdate": iso(t + timedelta(hours=4)), "comments": "Issued - scenario"}]}, "permitworknum")
    mx.change_status(loc, "ISSUED", "Scenario permit")
    return num


def make_event(assetnum, peak, limit, urgency, by):
    """Create the whole starting position for a heat event on `assetnum` and return the new event key."""
    assetnum = ident(assetnum)
    peak, limit = float(peak), float(limit)
    if not 30 <= limit <= 60 or not 30 <= peak <= 70:
        raise MxError(400, "limit and forecast peak must be sensible rail temperatures in °C (30-60 limit, 30-70 peak)")
    info = asset_info(assetnum)
    if not info:
        raise MxError(404, f"asset {assetnum} not found")
    if info["limit"] is not None:                    # every track asset carries its own limit: the scenario never changes it
        limit = float(info["limit"])
    if peak <= limit:
        raise MxError(400, f"a heat event needs a forecast peak above the stress-free limit ({limit:g} °C on {assetnum})")
    if info["prediction"] and info["prediction"].get("model") != "scenario":
        raise MxError(409, f"{assetnum} already holds a real prediction in Maximo; the scenario would overwrite it. Pick another section")
    if mx.count("mxapiincident", f'assetnum="{assetnum}" and class="INCIDENT" and status!="CLOSED" and status!="CAN" and status!="RESOLVED"'):
        raise MxError(409, f"{assetnum} already has an open event: follow that one, or reset it first")
    grid = scenario_forecast(peak)
    over = next(h for h, v in grid if v > limit)
    pk_h = max(grid, key=lambda r: r[1])[0]
    import math
    prob = round(1 / (1 + math.exp(-(peak - limit) / 1.5)), 3)
    pdate = (now() + timedelta(hours=pk_h)).date().isoformat()
    ensure_specs(assetnum, limit, f"{peak}|{prob}|{pdate}|{pk_h}|scenario")
    sn = ensure_sensor(assetnum, lat=round(1.2 + (peak - limit) * 0.3, 1), rail=(34.0, round(limit - 6 + (peak - limit) * 0.3, 1)))
    permit = ensure_permit(assetnum)
    r = raise_event(assetnum, urgency, f"Heat buckling risk - {assetnum} {SCEN_TAG}", by)
    key = r["ticketid"]
    href = mx.href("mxapiincident", f'ticketid="{key}" and class="INCIDENT"')
    sim = f"Simulated for the {assetnum} scenario; not a real forecast or sensor."
    files = {
        "forecast-pack-01-grid.csv": ("text/csv", "hour,rail_temp_forecast_c\n" + "\n".join(f"{h},{v}" for h, v in grid) + "\n"),
        "forecast-pack-02-peak.txt": ("text/plain", f"Peak rail temperature forecast {peak} C at +{pk_h} h; exceeds the {limit} C limit from +{over} h. {sim}\n"),
        "telemetry-03-sensor-health.txt": ("text/plain", f"Sensor {sn}: battery 93%, last heartbeat 6 min ago. {sim}\n"),
        "geometry-02-defects.csv": ("text/csv", "chainage,defect\n00+120,ballast shortfall\n00+155,cracked sleeper\n"),
        "inspection-01-last-visit.txt": ("text/plain", f"Ballast profile on {assetnum} not inspected since March. {sim}\n"),
        "possession-01-permit.txt": ("text/plain", f"Line block permit {permit} issued on {assetnum}, 4 h validity. Permit created by the scenario.\n"),
    }
    for name, (mime, text) in files.items():
        mx.upload(href, name, text.encode(), mime, f"Evidence pack: {name.rsplit('.', 1)[0]}")
    add_log("INCIDENT", key, None, f"Scenario created by the apps. {sim} Limit {limit} C, forecast peak {peak} C, model probability {prob} "
            f"(logistic on the margin, not a trained model). Sensor {sn} and permit {permit} were created for this scenario.", by,
            f"Scenario created on {assetnum}")
    bust()
    return {"ticketid": key, "assetnum": assetnum, "sensor": sn, "permit": permit, "probability": prob, "first_over_h": over, "peak_h": pk_h}


def clear_specs(assetnum):
    """Clear the scenario prediction. The limit (RRMAXTEMP) belongs to the asset and is kept."""
    h = mx.href("mxapiasset", f'assetnum="{ident(assetnum)}" and siteid="{SITE}"')
    rows = mx.get(h + "/assetspecclass", **{"oslc.where": 'assetattrid="RRPREDICTION"',
                                           "oslc.select": "assetattrid,assetspecid,classstructureid"}).get("member", [])
    mx.patch(h, {"assetspec": [{"assetattrid": r["assetattrid"], "assetspecid": r["assetspecid"], "linearassetspecid": 0,
                                "classstructureid": r["classstructureid"], "alnvalue": ""} for r in rows]})


def scenario_cleanup(assetnum, done):
    """Remove what the scenario wrote on a section (prediction, sensor asset, permit) once it has no open event.
    Seeded records are never touched: they are recognised by what the scenario wrote ('scenario' model / description)."""
    assetnum = ident(assetnum)
    if mx.count("mxapiincident", f'assetnum="{assetnum}" and class="INCIDENT" and status!="CLOSED" and status!="CAN"'):
        return
    info = asset_info(assetnum)
    if info and (info["prediction"] or {}).get("model") == "scenario":
        clear_specs(assetnum); done.append(f"{assetnum}: prediction cleared (limit kept)")
    sn = f"{assetnum}-S3"
    s = mx.one("mxapiasset", f'assetnum="{sn}" and siteid="{SITE}"', "assetnum,description")
    if s and "scenario" in (s.get("description") or "").lower():
        mx.call("DELETE", mx.href("mxapiasset", f'assetnum="{sn}" and siteid="{SITE}"')); done.append(f"sensor {sn} deleted")
    for p in mx.query("mxapiplusgpermitwork", f'assetnum="{assetnum}" and siteid="{SITE}" and description="%scenario%"', "permitworknum,href"):
        try:
            mx.call("DELETE", mx.fix(p["href"])); done.append(f"permit {p['permitworknum']} deleted")
        except MxError as e:
            done.append(f"permit {p['permitworknum']} kept: {e.message[:80]}")


def reset_event(key, by):
    """Undo a scenario event completely: finish and close its work order, close its requests and the event, then remove what
    the scenario wrote (limit, prediction, sensor, permit). Only events made by 'Make it happen' can be reset."""
    key = ident(key)
    href = mx.href("mxapiincident", f'ticketid="{key}" and class="INCIDENT"')
    ev = mx.get(href, **{"oslc.select": "description,assetnum,status"})
    if SCEN_TAG not in (ev.get("description") or ""):
        raise MxError(403, "only events created by 'Make it happen' can be reset from the apps")
    done = []
    wo = event_wo(key)
    if wo:
        h = wo_href(wo["wonum"])
        if wo["status"] in ("WAPPR", "APPR", "WSCH"):
            mx.change_status(h, "CAN", "Scenario reset"); done.append(f"{wo['wonum']} cancelled")
        elif wo["status"] in ("INPRG", "DEFERRED", "COMP"):    # Maximo will not cancel work in progress: complete, then close
            if wo["status"] == "DEFERRED":
                mx.change_status(h, "INPRG", "Scenario reset")
            if wo["status"] != "COMP":
                mx.change_status(h, "COMP", "Scenario reset")
            mx.change_status(h, "CLOSE", "Scenario reset"); done.append(f"{wo['wonum']} closed")
        for f in mx.query("mxapiwodetail", f'origrecordid="{ident(wo["wonum"])}" and origrecordclass="WORKORDER" and istask=0 and status in ["WAPPR","APPR"]',
                          "wonum,href"):   # follow-up work raised from defects found on this work order
            mx.change_status(mx.fix(f["href"]), "CAN", "Scenario reset"); done.append(f"follow-up {f['wonum']} cancelled")
    for s in mx.query("mxapisr", f'origrecordid="{key}" and origrecordclass="INCIDENT" and class="SR" and status!="CLOSED" and status!="CAN"',
                      "ticketid,status,href"):
        try:
            mx.change_status(mx.fix(s["href"]), "CLOSED", "Scenario reset"); done.append(f"SR {s['ticketid']} closed")
        except MxError:
            mx.change_status(mx.fix(s["href"]), "CAN", "Scenario reset"); done.append(f"SR {s['ticketid']} cancelled")
    if ev["status"] not in ("CLOSED", "CAN"):
        add_log("INCIDENT", key, None, "Scenario reset: the event was abandoned and the simulated records removed.", by, "Scenario reset")
        walk_incident(href, "CLOSED"); done.append(f"{key} closed")
    scenario_cleanup(ev["assetnum"], done)
    bust()
    return {"done": done}


def reset_all(by):
    """Reset every open scenario event, then sweep any scenario leftovers (sensor, permit, limit/prediction) on sections with no open event."""
    done, errors = [], []
    for e in mx.query("mxapiincident", 'class="INCIDENT" and description="%scenario%" and status!="CLOSED" and status!="CAN"', "ticketid,description"):
        if SCEN_TAG in (e.get("description") or ""):
            try:
                done += reset_event(e["ticketid"], by)["done"]
            except MxError as x:
                errors.append(f"{e['ticketid']}: {x.message}")
    bust()
    sections = {s["assetnum"].rsplit("-S", 1)[0] for s in mx.query("mxapiasset", f'siteid="{SITE}" and description="%scenario%" and status="OPERATING"', "assetnum", page=200)}
    sections |= {p["assetnum"] for p in mx.query("mxapiplusgpermitwork", f'siteid="{SITE}" and description="%scenario%"', "assetnum") if p.get("assetnum")}
    sections |= {r["assetnum"] for r in alerts()["rows"] if (r["prediction"] or {}).get("model") == "scenario"}
    for a in sorted(sections):
        try:
            scenario_cleanup(a, done)
        except MxError as x:
            errors.append(f"{a}: {x.message}")
    bust()
    return {"done": done, "errors": errors}


def walk_incident(href, target):
    ladder = ["NEW", "QUEUED", "INPROG", "RESOLVED", "CLOSED"]
    cur = mx.get(href, **{"oslc.select": "status"})["status"]
    if cur not in ladder:
        raise MxError(409, f"event is {cur}")
    for s in ladder[ladder.index(cur) + 1: ladder.index(target) + 1]:
        mx.change_status(href, s, "Resilient Railway app")


SR_KINDS = {"inspection": ("Inspect {a} for heat-induced buckling risk ({e})", "Inspect"),
            "intervention": ("Intervene on {a}: ballast top-up and de-stress ({e})", "Intervene"),
            "tsr": ("Temporary Speed Restriction 20 mph on {a} ({e})", "Temporary Speed")}


def decide(key, decision, rationale, requests_, by):
    if decision not in ("Escalate", "Hold", "Downgrade", "Monitor"):
        raise MxError(400, "decision must be Escalate, Hold, Downgrade or Monitor")
    if not (rationale or "").strip():
        raise MxError(400, "A rationale is required: it is recorded in the audit trail")
    href = mx.href("mxapiincident", f'ticketid="{ident(key)}" and class="INCIDENT"')
    ev = mx.get(href, **{"oslc.select": "ticketid,assetnum,status,urgency"})
    if ev["status"] in ("RESOLVED", "CLOSED", "CAN"):
        raise MxError(409, f"event is {ev['status']}")
    a = ev["assetnum"]
    existing = mx.query("mxapisr", f'origrecordid="{key}" and origrecordclass="INCIDENT" and class="SR"', "ticketid,description,status")
    made = []
    if decision == "Escalate":
        for k in requests_ or []:
            if k not in SR_KINDS:
                raise MxError(400, f"unknown request {k}")
            tmpl, probe = SR_KINDS[k]
            if any(s["description"].startswith(probe) and s["status"] != "CLOSED" for s in existing):
                continue
            loc, _ = mx.create("mxapisr", {"class": "SR", "description": tmpl.format(a=a, e=key)[:100],
                                           "description_longdescription": f"Raised from the Judge app. Rationale: {rationale}",
                                           "assetnum": a, "siteid": SITE, "orgid": ORG, "reportedby": person(by),
                                           "origrecordid": key, "origrecordclass": "INCIDENT"}, "ticketid")
            made.append(mx.get(loc, **{"oslc.select": "ticketid"})["ticketid"])
        if ev.get("urgency") != 1:
            mx.patch(href, {"urgency": 1}, "ticketid")
        if ev["status"] == "NEW":
            mx.change_status(href, "QUEUED", f"Escalated by {person(by)}")
    elif decision == "Downgrade" and ev.get("urgency") != 3:
        mx.patch(href, {"urgency": 3}, "ticketid")
    add_log("INCIDENT", key, "RR-DECISION", rationale, by, decision + (f" ({', '.join(made)})" if made else ""))
    bust()
    return {"decision": decision, "requests": made}


def note(key, text, by):
    if not (text or "").strip():
        raise MxError(400, "note is empty")
    add_log("INCIDENT", ident(key), "RR-NOTE", text, by, "Local knowledge")
    return {"ok": True}


def permit_hazards(pack_hazards):
    return [h["hazardid"] for h in pack_hazards]


def create_plan(key, p, by):
    key = ident(key)
    b = event_bundle(key)
    if b["event"]["status"] in ("RESOLVED", "CLOSED", "CAN"):
        raise MxError(409, "event is closed")
    if b["wo"] and b["wostatus"] not in ("CAN", "CLOSE"):
        raise MxError(409, f"{b['wo']} is already {b['wostatus']} for this event")
    a = b["event"]["assetnum"]
    start, fin = p.get("schedstart"), p.get("schedfinish")
    if not start or not fin or fin <= start:
        raise MxError(400, "A schedule start and a later finish are required")
    body = {"description": f"Heat-risk response - {a} ({key})"[:100], "assetnum": a, "siteid": SITE, "orgid": ORG,
            "worktype": "EM", "wopriority": 1 if b["event"].get("urgency") == 1 else 2, "jpnum": JOBPLAN,
            "origrecordid": key, "origrecordclass": "INCIDENT", "schedstart": start, "schedfinish": fin,
            "reportedby": person(by),
            "description_longdescription": p.get("note") or f"Planned from {key}. Option: {p.get('option', '')}"}
    for f in ("owner", "supervisor"):
        if p.get(f):
            body[f] = person(p[f])
    if p.get("permit"):
        body["plusgpermitworknum"] = ident(p["permit"])
    hz = permit_hazards(b["hazards"])
    if hz:
        body["wosafetylink"] = [{"hazardid": h} for h in hz]
    loc, _ = mx.create("mxapiwodetail", body, "wonum,status")
    plan = {}
    if p.get("labor"):
        plan["wplabor"] = [{"craft": ident(x["craft"]), "laborhrs": float(x["hours"]), "quantity": int(x["qty"])} for x in p["labor"]]
    if p.get("materials"):
        plan["wpmaterial"] = [{"itemnum": ident(x["itemnum"]), "itemqty": float(x["qty"]), "location": ident(x["location"]),
                               "storelocsite": SITE} for x in p["materials"]]
    if plan:
        mx.patch(loc, plan, "wonum")
    wo = mx.get(loc, **{"oslc.select": "wonum"})["wonum"]
    if p.get("approve", True):
        mx.change_status(loc, "APPR", f"Approved by planner {person(by)}")
    add_log("INCIDENT", key, "RR-PLAN", p.get("note") or "", by, f"{wo} {p.get('option', '')}".strip())
    bust()
    return {"wonum": wo}


# ---- deliver --------------------------------------------------------------------------------------------
def wo_href(wonum):
    return mx.href("mxapiwodetail", f'wonum="{ident(wonum)}" and siteid="{SITE}" and istask=0')


def parse_meas(w):
    m = re.match(r"Measurement(?: \d+)?: (.+?)(?: (before|after))? ([+\-]?\d+(?:\.\d+)?) ?([A-Za-z%]+)?(?: \(limit (.+)\))?$",
                 w["text"])
    if not m:
        return None
    return {"name": m.group(1).strip(), "phase": m.group(2), "value": float(m.group(3)), "unit": m.group(4), "limit": m.group(5),
            "at": w["at"], "by": w["by"], "text": w["text"], "id": w["id"]}


def wo_view(wonum):
    href = wo_href(wonum)
    w = mx.get(href, **{"oslc.select": "wonum,description,status,assetnum,location,jpnum,wopriority,worktype,schedstart,schedfinish,"
                                      "actstart,actfinish,owner,supervisor,origrecordid,origrecordclass,plusgpermitworknum,"
                                      "wpmaterial{itemnum,itemqty,location},wplabor{craft,laborhrs,quantity},"
                                      "matusetrans{itemnum,quantity,linecost,description},"
                                      "labtrans{laborcode,craft,regularhrs,transdate}"})
    (tasks, logs, files, asset, sens, pack, follow) = par(
        lambda: mx.query("mxapiwodetail", f'parent="{ident(wonum)}" and siteid="{SITE}"', "wonum,taskid,status,description", page=60, order="+taskid"),
        lambda: worklogs("WORKORDER", wonum), lambda: docs(href, fetch_text=False), lambda: asset_info(w["assetnum"]),
        lambda: sensor(w["assetnum"], 12), lambda: mx.script("RR_SAFETYPACK", assetnum=w["assetnum"], siteid=SITE),
        lambda: mx.query("mxapiwodetail", f'origrecordid="{ident(wonum)}" and origrecordclass="WORKORDER" and istask=0',
                         "wonum,status,description"))
    permit = None
    if w.get("plusgpermitworknum"):
        permit = mx.one("mxapiplusgpermitwork", f'permitworknum="{ident(w["plusgpermitworknum"])}" and siteid="{SITE}"', "permitworknum,status,description")
    meas = [m for m in (parse_meas(x) for x in logs) if m]
    return {"wo": clean({k: v for k, v in w.items() if k not in ("href",)}), "tasks": tasks,
            "logs": [x for x in logs if not x["text"].startswith("Measurement")], "measurements": meas,
            "files": files, "asset": asset, "sensor": sens, "hazards": pack.get("hazards", []), "permit": permit,
            "followups": follow, "permits_on_asset": pack.get("permits", [])}


def my_tasks():
    """Work orders from the heat-risk job plan that a crew can act on (or has just finished)."""
    rows = mx.query("mxapiwodetail", f'siteid="{SITE}" and istask=0 and jpnum="{JOBPLAN}" and status in ["APPR","INPRG","DEFERRED","COMP"]',
                    "wonum,description,status,assetnum,schedstart,schedfinish,origrecordid,owner,supervisor", page=30, order="-workorderid")
    return rows


def deliver_view(wonum):
    v = wo_view(wonum)
    inv, crews = par(lambda: inventory_check(["BALLAST-T", "CLAMP-RAIL"]),
                     lambda: mx.query("mxapilabor", f'orgid="{ORG}" and status="ACTIVE"', "laborcode,laborcraftrate{craft}", page=100))
    v["inventory"] = inv
    v["crew"] = [c["laborcode"] for c in crews if any(x.get("craft") == "TRK" for x in c.get("laborcraftrate") or [])]
    return v


def wo_start(wonum, by):
    href = wo_href(wonum)
    st = mx.get(href, **{"oslc.select": "status"})["status"]
    if st == "DEFERRED":
        mx.change_status(href, "INPRG", f"Resumed by {person(by)}")
    elif st == "APPR":
        mx.change_status(href, "INPRG", f"Started by {person(by)}")
    else:
        raise MxError(409, f"work order is {st}; it must be approved (APPR) before work starts")
    add_log("WORKORDER", wonum, None, "", by, "Work started", "WORK")
    bust()
    return {"status": "INPRG"}


def wo_task(wonum, taskid, by):
    wo = mx.get(wo_href(wonum), **{"oslc.select": "status"})["status"]
    if wo != "INPRG":
        raise MxError(409, f"work order is {wo}; start work first")
    t = mx.one("mxapiwodetail", f'parent="{ident(wonum)}" and siteid="{SITE}" and taskid={int(taskid)}', "href,status,description")
    if not t:
        raise MxError(404, "task not found")
    if t["status"] != "COMP":
        mx.change_status(mx.fix(t["href"]), "COMP", f"Step completed by {person(by)}")
    return {"taskid": int(taskid), "status": "COMP"}


def wo_measure(wonum, name, phase, value, unit, limit, by):
    if phase not in ("before", "after"):
        raise MxError(400, "phase must be before or after")
    float(value)
    txt = f"Measurement: {name} {phase} {value} {unit or ''}".strip() + (f" (limit {limit})" if limit else "")
    add_log("WORKORDER", ident(wonum), None, "", by, txt, "WORK")
    return {"text": txt}


def wo_photo(wonum, kind, filename, mime, content):
    if kind not in ("before", "after", "defect"):
        raise MxError(400, "kind must be before, after or defect")
    if not mime.startswith("image/"):
        raise MxError(400, "only image uploads are accepted")
    safe = re.sub(r"[^A-Za-z0-9._+\-]", "_", filename)[:80] or "photo.jpg"
    mx.upload(wo_href(wonum), f"{wonum}-{kind}-{safe}", content, mime, f"{kind.upper()} photo {safe}")
    return {"name": f"{wonum}-{kind}-{safe}"}


def wo_material(wonum, itemnum, qty, by):
    qty = float(qty)
    if qty <= 0:
        raise MxError(400, "quantity must be positive")
    href = wo_href(wonum)
    if mx.get(href, **{"oslc.select": "status"})["status"] != "INPRG":
        raise MxError(409, "materials can only be issued while the work order is in progress")
    inv = mx.one("mxapiinventory", f'itemnum="{ident(itemnum)}" and siteid="{SITE}"', "itemnum,location,invbalances{binnum,curbal}")
    if not inv:
        raise MxError(404, f"{itemnum} is not stocked in {SITE}")
    bal = next((b for b in inv.get("invbalances") or [] if (b.get("curbal") or 0) >= qty), None)
    if not bal:
        raise MxError(409, f"not enough {itemnum} in {inv['location']}")
    mx.patch(href, {"matusetrans": [{"itemnum": itemnum, "quantity": -qty, "positivequantity": qty, "storeloc": inv["location"],
                                     "binnum": bal["binnum"], "issuetype": "ISSUE", "siteid": SITE, "orgid": ORG}]}, "wonum")
    return {"issued": qty}


def wo_labour(wonum, laborcode, hours, craft, by):
    hours = float(hours)
    if not 0 < hours <= 24:
        raise MxError(400, "hours must be between 0 and 24")
    n = now() - timedelta(minutes=1)
    mx.create("mxapilabtrans", {"refwo": ident(wonum), "laborcode": ident(laborcode), "craft": ident(craft or "TRK"), "regularhrs": hours,
                                "siteid": SITE, "orgid": ORG, "startdate": iso(n - timedelta(hours=hours)), "finishdate": iso(n),
                                "transdate": iso(n)}, "laborcode,refwo")
    return {"hours": hours}


def wo_defect(wonum, chainage, text, followup, by):
    if not (text or "").strip():
        raise MxError(400, "describe the defect")
    v = wo_view(wonum)
    add_log("WORKORDER", wonum, "RR-DEFECT", text, by, f"{chainage or ''} {text}".strip())
    out = {"followup": None}
    if followup:
        a = v["wo"]["assetnum"]
        loc, _ = mx.create("mxapiwodetail", {"description": f"Follow-up: {text} at {chainage or '?'} ({wonum})"[:100], "assetnum": a,
                                             "siteid": SITE, "orgid": ORG, "worktype": "CM", "wopriority": 2, "origrecordid": wonum,
                                             "origrecordclass": "WORKORDER", "reportedby": person(by)}, "wonum")
        out["followup"] = mx.get(loc, **{"oslc.select": "wonum"})["wonum"]
    return out


def wo_exception(wonum, text, by):
    if not (text or "").strip():
        raise MxError(400, "state what is different on site")
    href = wo_href(wonum)
    if mx.get(href, **{"oslc.select": "status"})["status"] == "INPRG":
        mx.change_status(href, "DEFERRED", f"Stopped by {person(by)}: exception raised (see worklog)")
    add_log("WORKORDER", wonum, "RR-EXCEPTION", text, by, text)
    ev = mx.get(href, **{"oslc.select": "origrecordid,origrecordclass"})
    if ev.get("origrecordclass") == "INCIDENT":
        add_log("INCIDENT", ev["origrecordid"], "RR-EXCEPTION", text, by, f"{wonum} stopped: {text}")
    bust()
    return {"status": "DEFERRED"}


def wo_complete(wonum, signoff, by):
    if not (signoff or "").strip():
        raise MxError(400, "sign-off name is required")
    v = wo_view(wonum)
    problems = []
    if v["wo"]["status"] != "INPRG":
        problems.append(f"work order is {v['wo']['status']}, not INPRG")
    open_tasks = [t["taskid"] for t in v["tasks"] if t["status"] != "COMP"]
    if open_tasks:
        problems.append(f"steps not complete: {open_tasks}")
    names = [f["name"] for f in v["files"]]
    if not any("-before-" in n for n in names) or not any("-after-" in n for n in names):
        problems.append("before and after photos are required")
    if not v["wo"].get("labtrans"):
        problems.append("record labour")
    if problems:
        raise MxError(409, "; ".join(problems))
    add_log("WORKORDER", wonum, "RR-SIGNOFF", "", by, signoff)
    mx.change_status(wo_href(wonum), "COMP", f"Completed; signed off by {signoff}")
    ev = v["wo"].get("origrecordid")
    if v["wo"].get("origrecordclass") == "INCIDENT" and ev:
        add_log("INCIDENT", ev, None, "", by, f"{wonum} work complete; signed off by {signoff}")
    bust()
    return {"status": "COMP"}


# ---- reassess / authorise / close -----------------------------------------------------------------------
def reassess_view(key):
    b = event_bundle(key)
    wo = wo_view(b["wo"]) if b["wo"] else None
    return {**b, "work": wo}


def reassess(key, decision, rec, by):
    if decision not in ("Confirm controlled", "Extend TSR", "Change control"):
        raise MxError(400, "decision must be Confirm controlled, Extend TSR or Change control")
    if not (rec or "").strip():
        raise MxError(400, "A recommendation for the Route Controller is required")
    wo = event_wo(ident(key))
    if not wo or wo["status"] not in ("COMP", "CLOSE"):
        raise MxError(409, "work must be complete before the residual risk is reassessed")
    add_log("INCIDENT", key, "RR-REASSESS", rec, by, decision)
    bust()
    return {"decision": decision}


def reinspect(key, by):
    a = mx.get(mx.href("mxapiincident", f'ticketid="{ident(key)}" and class="INCIDENT"'), **{"oslc.select": "assetnum"})["assetnum"]
    loc, _ = mx.create("mxapisr", {"class": "SR", "description": f"Re-inspect {a} after work ({key})"[:100], "assetnum": a, "siteid": SITE,
                                   "orgid": ORG, "reportedby": person(by), "origrecordid": key, "origrecordclass": "INCIDENT"}, "ticketid")
    tid = mx.get(loc, **{"oslc.select": "ticketid"})["ticketid"]
    add_log("INCIDENT", key, None, "", by, f"Re-inspection requested: {tid}")
    return {"ticketid": tid}


def authorise(key, decision, note_, by):
    if decision not in ("Approve", "Reject", "Return"):
        raise MxError(400, "decision must be Approve, Reject or Return")
    if not (note_ or "").strip():
        raise MxError(400, "A decision note is required: it is recorded with your authority and a timestamp")
    logs = worklogs("INCIDENT", ident(key))
    rq = first(logs, "RR-REASSESS")
    if not rq:
        raise MxError(409, "There is no reassessment to approve yet")
    ap = first(logs, "RR-APPROVAL")
    if ap and ap["id"] > rq["id"] and ap["value"].startswith("Approve"):
        raise MxError(409, "This request has already been approved")
    add_log("INCIDENT", key, "RR-APPROVAL", note_, by, f"{decision} AR-{rq['id']}")
    bust()
    return {"decision": decision}


def closure_view(key):
    b = reassess_view(key)
    logs = b["logs"]
    wo = b["work"]
    rq, ap = first(logs, "RR-REASSESS"), first(logs, "RR-APPROVAL")
    wo_ok = bool(wo) and wo["wo"]["status"] in ("COMP", "CLOSE")
    tasks_ok = bool(wo) and all(t["status"] in ("COMP", "CLOSE") for t in wo["tasks"])
    act = bool(wo) and bool(wo["wo"].get("labtrans")) and bool(wo["wo"].get("matusetrans"))
    names = [f["name"] for f in (wo["files"] if wo else [])]
    photos = sum(1 for n in names if n.lower().endswith((".png", ".jpg", ".jpeg")))
    meas = len(wo["measurements"]) if wo else 0
    approved = bool(ap) and ap["value"].startswith("Approve") and bool(rq) and ap["id"] > rq["id"]
    gates = [
        {"key": "work", "label": "Work verified", "ok": wo_ok and tasks_ok,
         "detail": (f"{wo['wo']['wonum']} {wo['wo']['status']}; {sum(1 for t in wo['tasks'] if t['status'] in ('COMP', 'CLOSE'))}/{len(wo['tasks'])} steps complete"
                    if wo else "no work order for this event")},
        {"key": "actuals", "label": "Labour and materials recorded", "ok": act,
         "detail": (f"{len(wo['wo'].get('labtrans') or [])} labour transaction(s), {len(wo['wo'].get('matusetrans') or [])} material issue(s)" if wo else "-")},
        {"key": "evidence", "label": "Evidence present", "ok": photos >= 2 and meas >= 1,
         "detail": f"{photos} photo(s), {meas} measurement(s)"},
        {"key": "review", "label": "Engineering review", "ok": bool(rq),
         "detail": f"{rq['value']} by {rq['by']} {rq['at'][:16]}" if rq else "no reassessment recorded"},
        {"key": "approval", "label": "Operational approval", "ok": approved,
         "detail": (f"{ap['value']} by {ap['by']} {ap['at'][:16]}" if ap else "no approval recorded") + ("" if approved or not ap else " (not an approval of the latest request)")},
    ]
    cl = first(logs, "RR-CLOSURE")
    b["gates"] = gates
    b["ready"] = all(g["ok"] for g in gates)
    b["closed"] = b["event"]["status"] in ("RESOLVED", "CLOSED") and b["wostatus"] == "CLOSE"
    b["closure_log"] = cl
    return b


def close_event(key, by):
    v = closure_view(key)
    if v["closed"]:
        return {"already": True}
    if not v["ready"]:
        raise MxError(409, "Closure blocked: " + "; ".join(g["label"] for g in v["gates"] if not g["ok"]))
    wonum = v["wo"]
    add_log("INCIDENT", key, "RR-CLOSURE", f"Closed {wonum}; event resolved", by, f"{wonum} closed, event resolved")
    add_log("WORKORDER", wonum, "RR-CLOSURE", "Closed by closure gate", by, "Closed by closure gate")
    if v["wostatus"] == "COMP":
        mx.change_status(wo_href(wonum), "CLOSE", "Closure gate passed")
    walk_incident(mx.href("mxapiincident", f'ticketid="{ident(key)}" and class="INCIDENT"'), "RESOLVED")
    bust()
    return {"wonum": wonum, "event": "RESOLVED"}


# ---- improve / invest -----------------------------------------------------------------------------------
def p(s):
    return datetime.fromisoformat(s) if s else None


def stats():
    def build():
        inc, wos, assets = par(
            lambda: mx.query("mxapiincident", 'class="INCIDENT"', "ticketid,assetnum,urgency,status,reportdate,actualstart,actualfinish", page=1000),
            lambda: scoped("mxapiwodetail", f'siteid="{SITE}" and istask=0',
                             "wonum,assetnum,worktype,status,origrecordid,origrecordclass,actfinish,reportdate", page=500),
            lambda: scoped("mxapiasset", f'siteid="{SITE}"', "assetnum,location,assethealth", page=200))
        per = {a["assetnum"]: {"assetnum": a["assetnum"], "location": a.get("location"), "health": a.get("assethealth"),
                               "events": 0, "breaches": 0, "tsr_days": 0, "wos": 0, "em": 0, "cm": 0, "pm": 0} for a in assets
               if "-S" not in a["assetnum"][3:]}
        tsr = 0
        for i in inc:
            r = per.get(i.get("assetnum"))
            if not r:
                continue
            r["events"] += 1
            if i.get("urgency") == 1:
                r["breaches"] += 1
                if i.get("actualstart") and i.get("actualfinish"):
                    d = round((p(i["actualfinish"]) - p(i["actualstart"])).total_seconds() / 86400)
                    r["tsr_days"] += d
                    tsr += d
        for w in wos:
            r = per.get(w.get("assetnum"))
            if r:
                r["wos"] += 1
                k = {"EM": "em", "CM": "cm", "PM": "pm"}.get(w.get("worktype"))
                if k:
                    r[k] += 1
        lag = []
        evmap = {i["ticketid"]: i for i in inc}
        for w in wos:
            e = evmap.get(w.get("origrecordid")) if w.get("origrecordclass") == "INCIDENT" else None
            if e and w.get("actfinish") and w["status"] in ("COMP", "CLOSE"):
                lag.append((p(w["actfinish"]) - p(e["reportdate"])).total_seconds() / 3600)
        lag.sort()
        rows = sorted(per.values(), key=lambda r: (-r["breaches"], -r["events"], -r["wos"]))
        return {"sections": rows, "events": sum(r["events"] for r in rows), "breaches": sum(r["breaches"] for r in rows), "tsr_days": tsr,
                "repeat": sum(1 for r in rows if r["breaches"] >= 3),
                "median_response_h": lag[len(lag) // 2] if lag else None, "response_n": len(lag)}
    return cached("stats", 60, build)


def proposals():
    return mx.query("mxapisr", 'class="SR" and description="RR-PROPOSAL%"',
                    "ticketid,description,description_longdescription,status,reportdate,reportedby,assetnum,origrecordid", page=50, order="-reportdate")


def propose(levers, note_, by, event=None):
    """A regime change proposal. When it is raised from a resolved event (Riley's in-basket) it is linked to that event and its
    section, which is what moves the item from Riley's in-basket to Taylor's."""
    if not levers:
        raise MxError(400, "select at least one lever to include")
    body = "Levers:\n" + "\n".join(f"- {x}" for x in levers) + (f"\n\nNote: {note_}" if note_ else "")
    rec = {"class": "SR", "description": f"RR-PROPOSAL: heat resilience regime change ({len(levers)} levers)"[:100],
           "description_longdescription": body, "siteid": SITE, "orgid": ORG, "reportedby": person(by)}
    if event:
        ev = mx.one("mxapiincident", f'ticketid="{ident(event)}" and class="INCIDENT"', "ticketid,assetnum")
        if not ev:
            raise MxError(404, f"event {event} not found")
        rec.update({"assetnum": ev["assetnum"], "origrecordid": ev["ticketid"], "origrecordclass": "INCIDENT"})
    loc, _ = mx.create("mxapisr", rec, "ticketid")
    bust()
    return {"ticketid": mx.get(loc, **{"oslc.select": "ticketid"})["ticketid"]}


def invest_decisions():
    rows = mx.query("mxapisr", 'class="SR" and description="RR-INVEST%" and status!="CLOSED"',
                    "ticketid,assetnum,description,description_longdescription,status,reportdate,reportedby", page=100, order="-ticketid")
    out = {}
    for r in rows:
        m = re.match(r"RR-INVEST: (Monitor|Renew|Adapt) (\S+) cost=(\d+(?:\.\d+)?)M", r["description"])
        if m and r["assetnum"] not in out:
            out[r["assetnum"]] = {"ticketid": r["ticketid"], "decision": m.group(1), "cost": float(m.group(3)), "by": r.get("reportedby"),
                                  "at": r.get("reportdate"), "rationale": strip_html(r.get("description_longdescription"))}
    return out


def invest(assetnum, decision, cost, rationale, by):
    if decision not in ("Monitor", "Renew", "Adapt"):
        raise MxError(400, "decision must be Monitor, Renew or Adapt")
    cost = float(cost or 0)
    if cost < 0:
        raise MxError(400, "cost cannot be negative")
    if not (rationale or "").strip():
        raise MxError(400, "A rationale is required: it is the audit record")
    if not asset_info(assetnum):
        raise MxError(404, "asset not found")
    old = mx.query("mxapisr", f'class="SR" and assetnum="{ident(assetnum)}" and description="RR-INVEST%" and status!="CLOSED"', "href")
    loc, _ = mx.create("mxapisr", {"class": "SR", "description": f"RR-INVEST: {decision} {assetnum} cost={cost:g}M"[:100],
                                   "description_longdescription": rationale, "assetnum": assetnum, "siteid": SITE, "orgid": ORG,
                                   "reportedby": person(by)}, "ticketid")
    for o in old:                                  # the newest decision replaces the earlier ones
        try:
            mx.change_status(mx.fix(o["href"]), "CLOSED", "Superseded by a newer investment decision")
        except MxError:
            pass
    bust()
    return {"ticketid": mx.get(loc, **{"oslc.select": "ticketid"})["ticketid"]}


# ---- live alerts and role in-baskets --------------------------------------------------------------------
LEVEL_RANK = {"BREACH": 0, "FORECAST": 1, "WATCH": 2, "EVENT": 3, "OK": 4}


def sensor_latest():
    """Latest RAILTEMP / LATMOVE reading per track section, from the sensor assets' meters (<section>-S<n>)."""
    out = {}
    for r in scoped("mxapiassetmeter", f'siteid="{SITE}" and metername in ["RAILTEMP","LATMOVE"]',
                      "assetnum,metername,lastreading,lastreadingdate", page=200):
        a = r["assetnum"]
        parent = a.rsplit("-S", 1)[0] if "-S" in a[3:] else a
        try:
            v = float(r.get("lastreading"))
        except (TypeError, ValueError):
            v = None
        out.setdefault(parent, {})[r["metername"]] = {"v": v, "at": r.get("lastreadingdate"), "sensor": a}
    return out


def alerts():
    """Live alert board: every section that holds a heat limit, or has an open event, ranked by how urgent it is.
    Levels are derived from what Maximo holds (sensor meter, RRMAXTEMP, RRPREDICTION, open incidents); nothing is stored here."""
    def build():
        assets, meters, evs = par(
            lambda: scoped("mxapiasset", f'siteid="{SITE}"',
                           "assetnum,location,assethealth,assetspec{assetattrid,numvalue,alnvalue}", page=200),
            sensor_latest, events)
        by_asset = {}
        for e in evs:
            by_asset.setdefault(e["assetnum"], []).append(e)
        t, today = now(), now().date()
        rows = []
        for a in assets:
            num = a["assetnum"]
            if "-S" in num[3:]:
                continue
            spec = a.get("assetspec") or []
            spec = spec if isinstance(spec, list) else [spec]
            limit = next((s.get("numvalue") for s in spec if s.get("assetattrid") == "RRMAXTEMP"), None)
            pred = next((parse_pred(s.get("alnvalue")) for s in spec if s.get("assetattrid") == "RRPREDICTION"), None)
            mine = sorted(by_asset.get(num, []), key=lambda e: (e.get("urgency") or 9, e.get("reportdate") or ""))
            if limit is None and not mine:
                continue
            rt, lat = meters.get(num, {}).get("RAILTEMP"), meters.get(num, {}).get("LATMOVE")
            fresh = bool(rt and rt["v"] is not None and rt["at"] and (t - p(rt["at"])).total_seconds() < 86400)
            level, why = "OK", []
            if limit is None:
                level = "EVENT"
                why.append("open event, but no limit or prediction is held on the asset")
            else:
                if fresh and rt["v"] > limit:
                    level = "BREACH"
                    why.append(f"sensor {rt['v']:g} °C is above the {limit:g} °C limit")
                elif rt and not fresh:
                    why.append(f"sensor reading is old ({rt['at'][:16].replace('T', ' ')}): not used")
                if pred:
                    try:
                        past = datetime.fromisoformat(pred["date"]).date() < today
                    except ValueError:
                        past = False
                    if past:
                        why.append(f"prediction is for {pred['date']} (past): not used")
                    elif pred["peak"] > limit:
                        txt = f"model {pred['prob'] * 100:.0f}%: peak {pred['peak']:g} °C above the {limit:g} °C limit in {pred['hours']:g} h"
                        if pred["prob"] >= 0.7:
                            level = level if level == "BREACH" else "FORECAST"
                        elif level == "OK":
                            level = "WATCH"
                        why.append(txt)
                if level == "OK" and fresh and rt["v"] >= limit - 3:
                    level = "WATCH"
                    why.append(f"sensor {rt['v']:g} °C is within 3 °C of the limit")
                if level == "OK" and mine:
                    level = "EVENT"
                    why.append("open event")
            rows.append({"assetnum": num, "location": a.get("location"), "health": a.get("assethealth"), "limit": limit,
                         "temp": rt and {"v": rt["v"], "at": rt["at"], "sensor": rt["sensor"], "fresh": fresh},
                         "lat": lat and {"v": lat["v"], "at": lat["at"]}, "prediction": pred, "level": level, "why": why,
                         "events": [{k: e.get(k) for k in ("ticketid", "stage", "urgency", "status", "wonum", "wostatus", "returned", "reportdate")} for e in mine]})
        rows.sort(key=lambda r: (LEVEL_RANK[r["level"]], -(r["prediction"] or {}).get("prob", 0), r["assetnum"]))
        n = lambda lv: sum(1 for r in rows if r["level"] == lv)
        return {"rows": rows, "asof": iso(t), "kpis": {"monitored": sum(1 for r in rows if r["limit"] is not None), "breach": n("BREACH"),
                "forecast": n("FORECAST"), "watch": n("WATCH"), "open_events": len(evs)}}
    return cached("alerts", 5, build)


ROLE_RULES = {
    "AMORENO": "Detect: alerts over or near the limit with no event yet. Judge: new events. Reassess: work complete, or a recommendation returned by the approver. Review: held or monitored events",
    "SPATEL": "Plan: escalated events that have no work order yet",
    "JREYES": "Deliver: approved, in-progress and deferred heat-risk work orders (job plan JP-CWR-04)",
    "MELLIS": "Authorise: reassessment recommendations waiting for approval. Close: approved events waiting for the closure gate",
    "RCHEN": "Improve: resolved events not yet reviewed for a pattern. It leaves when you raise a regime change proposal for the event",
    "TBROOKS": "Invest: sections with a regime change proposal and no investment decision since",
    "CROW": "Administrator: every role's items together (choose a role in “Acting as” to see just that role's in-basket)",
}


def first_name(pid):
    return PERSONS.get((pid or "").upper(), pid or "someone").split(" ")[0]


def baskets():
    def build():
        evs, wos, st, dec, props, al = par(
            events,
            lambda: mx.query("mxapiwodetail", f'siteid="{SITE}" and istask=0 and jpnum="{JOBPLAN}" and status in ["APPR","INPRG","DEFERRED"]',
                             "wonum,description,status,assetnum,schedstart,origrecordid,origrecordclass,owner,wopriority", page=50, order="-workorderid"),
            stats, invest_decisions, proposals, alerts)
        items = []

        def add(who, kind, key, asset, title, status, urg, since, action, page, params, why):
            items.append({"who": who, "kind": kind, "key": key, "asset": asset, "title": title, "status": status, "urgency": urg,
                          "since": since, "action": action, "page": page, "params": params, "why": why})
        for e in evs:
            k, s, d = e["ticketid"], e["stage"], e.get("decision")
            a = lambda who, action, page, why: add(who, "Event", k, e["assetnum"], e["description"], e["status"], e.get("urgency"),
                                                   e.get("reportdate"), action, page, f"e={k}", why)
            if s == "Judge":
                a("AMORENO", "Decide", "judge", "Raised; no engineering decision recorded yet")
            elif s == "Plan":
                if d in ("Hold", "Monitor", "Downgrade"):
                    a("AMORENO", "Review", "judge", f"Decision is {d}: revisit if the forecast changes")
                else:
                    a("SPATEL", "Plan", "plan", "Escalated; no work order yet")
            elif s == "Reassess":
                a("AMORENO", "Reassess", "reassess", "Approver returned the recommendation: revise and resubmit" if e.get("returned")
                  else f"{e['wonum']} {e['wostatus']}: work done, residual risk not yet assessed")
            elif s == "Authorise":
                a("MELLIS", "Authorise", "authorise", "Reassessment recommendation is waiting for operational approval")
            elif s == "Close":
                a("MELLIS", "Close", "closure", "Approved: run the closure gate")
        for w in wos:
            ev = w.get("origrecordid") if w.get("origrecordclass") == "INCIDENT" else None
            add("JREYES", "Work order", w["wonum"], w["assetnum"], w["description"], w["status"],
                {1: 1, 2: 2}.get(w.get("wopriority"), 3), w.get("schedstart"),
                {"APPR": "Start", "INPRG": "Continue", "DEFERRED": "Resume"}[w["status"]], "deliver", f"wo={w['wonum']}" + (f"&e={ev}" if ev else ""),
                {"APPR": "Approved; waiting for the crew to start", "INPRG": "Work in progress", "DEFERRED": "Stopped by an exception: resume or re-plan"}[w["status"]])
        per = {r["assetnum"]: r for r in st["sections"]}
        # Detect (Maximo, then Alex): an alert is on a section but nobody has raised an event for it yet
        for r in al["rows"]:
            if not r["events"] and r["level"] in ("BREACH", "FORECAST", "WATCH"):
                add("AMORENO", "Alert", r["assetnum"], r["assetnum"], f"{r['level'].title()} alert on {r['assetnum']} {r.get('location') or ''}".strip(), r["level"],
                    1 if r["level"] == "BREACH" else 2, (r["temp"] or {}).get("at"), "Raise event", "alerts", "", "; ".join(r["why"]) or "over or near the limit")
        # Improve (Riley): the event is resolved and no regime change proposal has been raised for it yet
        proposed = {x.get("origrecordid") for x in props if x.get("origrecordid") and x.get("status") != "CAN"}
        for e in evs:
            if e["stage"] == "Done" and e["ticketid"] not in proposed:
                r = per.get(e["assetnum"], {})
                add("RCHEN", "Event", e["ticketid"], e["assetnum"], e["description"], e["status"], e.get("urgency"), e.get("reportdate"),
                    "Review pattern", "improve", f"e={e['ticketid']}",
                    f"Resolved. {r.get('breaches', 0)} breach events, {r.get('tsr_days', 0)} TSR days and {r.get('wos', 0)} work orders on this section: look for the pattern")
        # Invest (Taylor): a proposal exists for the section and there is no investment decision recorded after it
        seen = set()
        for x in props:                       # newest first
            a_ = x.get("assetnum")
            if not a_ or a_ in seen or x.get("status") in ("CAN", "CLOSED", "RESOLVED"):
                continue
            seen.add(a_)
            if a_ in dec and (dec[a_].get("at") or "") >= (x.get("reportdate") or ""):
                continue
            r = per.get(a_, {})
            add("TBROOKS", "Proposal", x["ticketid"], a_, x["description"], x.get("status"), None, x.get("reportdate"), "Decide", "invest", f"a={a_}",
                f"Proposed by {first_name(x.get('reportedby'))} for event {x.get('origrecordid')}: {r.get('breaches', 0)} breach events, {r.get('tsr_days', 0)} TSR days. No investment decision since")
        items.sort(key=lambda i: (i["urgency"] or 9, i["since"] or "9"))
        return items
    return cached("baskets", 5, build)


def inbasket(user):
    user = person(user)
    items = baskets()
    counts = {k: sum(1 for i in items if i["who"] == k) for k in PERSONS}
    counts["CROW"] = len(items)
    mine = items if user == "CROW" else [i for i in items if i["who"] == user]
    return {"user": user, "items": mine, "counts": counts, "rule": ROLE_RULES.get(user, ""), "rules": ROLE_RULES}


# ---- geo: where a track asset is and the shape of it ----------------------------------------------------
def miles_yards(v):
    """NWR waymark value 171.044 is miles.yards (171 mi 0440 yd)."""
    mi = int(v)
    return f"{mi}m {round((v - mi) * 10000):04d}yd"


def geo_view(assetnum):
    """One asset's location and geometry. Geometry is computed from the NWR centre line (geo.py); location, mileage, ownership,
    address, limit, sensor and events are read from Maximo. Nothing is stored."""
    assetnum = ident(assetnum)
    g = geo.track_geometry(assetnum)
    if not g:
        raise MxError(404, f"no NWR track geometry for {assetnum}: it is not a Welsh track line")
    a = mx.one("mxapiasset", f'assetnum="{assetnum}" and siteid="{SITE}"',
               "assetnum,description,location,status,assethealth,priority,islinear,lrm,startmeasure,endmeasure,saddresscode,"
               "assetspec{assetattrid,numvalue,alnvalue},serviceaddress{latitudey,longitudex,streetaddress,city,postalcode,county,regiondistrict}")
    if not a:
        raise MxError(404, f"asset {assetnum} not found in Maximo")
    spec = a.get("assetspec") or []
    spec = {s["assetattrid"]: (s.get("alnvalue") if s.get("alnvalue") not in (None, "") else s.get("numvalue")) for s in (spec if isinstance(spec, list) else [spec])}
    addr = (a.get("serviceaddress") or [{}])[0] if isinstance(a.get("serviceaddress"), list) else (a.get("serviceaddress") or {})
    span = None
    if a.get("startmeasure") is not None and a.get("endmeasure") is not None:
        span = round((a["endmeasure"] - a["startmeasure"]) * 0.9144)          # YARDAGE LRM is in yards
    row = next((r for r in alerts()["rows"] if r["assetnum"] == assetnum), None)
    evs = [e for e in events() if e["assetnum"] == assetnum]
    for w in g["waymarks"]:
        w["label"] = miles_yards(w["miles"])
    return {"geometry": g,
            "asset": {"assetnum": assetnum, "location": a.get("location"), "status": a.get("status"), "health": a.get("assethealth"),
                      "priority": a.get("priority"), "linear": a.get("islinear"), "lrm": a.get("lrm"), "span_m": span,
                      "use": spec.get("RRTRKUSE"), "category": spec.get("RRTRKCAT"), "trackid": spec.get("RRTRKID"), "elr": spec.get("RRELR"),
                      "miles": spec.get("RRMILES"), "owner": spec.get("RROWNER"), "speed": spec.get("RRLINESPD"), "gauge": spec.get("RRGAUGE"),
                      "limit": spec.get("RRMAXTEMP")},
            "address": {k: addr.get(k) for k in ("streetaddress", "city", "postalcode", "county", "regiondistrict", "latitudey", "longitudex")},
            "alert": row and {k: row[k] for k in ("level", "why", "temp", "prediction")},
            "events": [{k: e.get(k) for k in ("ticketid", "stage", "urgency", "status", "reportdate")} for e in evs],
            "sensor": g["mid"] if row and row.get("temp") else None}


def geo_overview():
    """Every section the apps work on, placed on the map, with its alert level and heat-event history."""
    al = {r["assetnum"]: r for r in alerts()["rows"]}
    st = {r["assetnum"]: r for r in stats()["sections"]}
    out = []
    for num in scope():
        if "-S" in num[3:]:
            continue
        c = geo.centroid(num)
        if not c:
            continue
        r, s = al.get(num, {}), st.get(num, {})
        out.append({"assetnum": num, "location": r.get("location") or s.get("location"), "centre": c, "level": r.get("level", "OK"),
                    "limit": r.get("limit"), "events": s.get("events", 0), "breaches": s.get("breaches", 0), "tsr_days": s.get("tsr_days", 0),
                    "open": len(r.get("events") or []), "health": s.get("health"), "prediction": r.get("prediction")})
    out.sort(key=lambda x: (LEVEL_RANK.get(x["level"], 9), -x["breaches"], x["assetnum"]))
    return {"sections": out, "copyright": geo.COPYRIGHT}
