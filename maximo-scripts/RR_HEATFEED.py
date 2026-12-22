# RR_HEATFEED - Resilient Railway: the data behind the in-Maximo heat dashboard (MAF app RRHEATDASH), as JSON.
#
#   GET /maximo/api/script/RR_HEATFEED?siteid=WALES&assetnum=TS-1142&points=60
#
# Read-only. Returns
#   limit   : rail temperature limit (asset spec RRMAXTEMP) for the track
#   trend   : the last N RAILTEMP readings for the track's sensors, oldest first, each flagged over the limit
#   alerts  : (1) sensor alerts, derived in Maximo: each run of readings above the limit is one alert
#                 (ACTIVE while the latest reading is still over the limit, CLEARED once it drops back)
#             (2) forecast alerts for the other tracks, from their open heat incidents
#   tracks  : every open heat incident with its track, location, health and open work orders
# Nothing is stored: the feed is computed from MEASUREMENT, ASSETSPEC, INCIDENT and WORKORDER on each call.
# Language: Jython.
from psdi.server import MXServer
from java.text import SimpleDateFormat
from java.util import TimeZone


def jstr(v):
    return '"' + unicode(v).replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", "\\n").replace("\t", " ") + '"'


def to_json(v):
    # Jython in Maximo has no json module
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, long, float)):
        return str(v)
    if isinstance(v, dict):
        return "{" + ",".join(['%s:%s' % (jstr(k), to_json(v[k])) for k in sorted(v.keys())]) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ",".join([to_json(x) for x in v]) + "]"
    return jstr(v)


def q(name, default=None):
    v = request.getQueryParam(name)
    return default if v is None or v == "" else v


def esc(s):
    return s.replace("'", "''")


def s(m, attr):
    v = m.getString(attr)
    return v if v is not None else ""


ISO = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'")
ISO.setTimeZone(TimeZone.getTimeZone("UTC"))


def iso(m, attr):
    d = m.getDate(attr)
    return ISO.format(d) if d is not None else None


siteid = q("siteid", "WALES")
focus = q("assetnum", "TS-1142")
npoints = int(q("points", "60"))
out = {"siteid": siteid, "assetnum": focus}

ui = request.getUserInfo()
mxs = MXServer.getMXServer()
sets = []


def newset(name):
    st = mxs.getMboSet(name, ui)
    sets.append(st)
    return st


limits = {}


def limit_for(track):
    if track not in limits:
        limits[track] = None
        st = newset("ASSETSPEC")
        st.setWhere("assetnum = '" + esc(track) + "' and siteid = '" + esc(siteid) + "' and assetattrid = 'RRMAXTEMP'")
        st.reset()
        m = st.moveFirst()
        if m is not None and not m.isNull("NUMVALUE"):
            limits[track] = m.getDouble("NUMVALUE")
    return limits[track]


try:
    # --- readings: newest first from the database, then flipped to oldest first
    ms = newset("MEASUREMENT")
    ms.setWhere("metername = 'RAILTEMP' and siteid = '" + esc(siteid) + "' and (assetnum like 'TS-%' or assetnum like '9001040992-S%')")
    ms.setOrderBy("measuredate desc")
    ms.reset()
    rows = []
    m = ms.moveFirst()
    while m is not None and len(rows) < 400:
        sensor = s(m, "ASSETNUM")
        rows.append({"sensor": sensor, "track": sensor.split("-S")[0], "t": iso(m, "MEASUREDATE"),
                     "temp": m.getDouble("MEASUREMENTVALUE")})
        m = ms.moveNext()
    rows.reverse()

    out["limit"] = limit_for(focus)
    trend = []
    for r in rows:
        if r["track"] == focus:
            lim = limits.get(focus)
            trend.append({"t": r["t"], "temp": r["temp"], "over": lim is not None and r["temp"] > lim})
    out["trend"] = trend[-npoints:]

    # --- sensor alerts: every run of readings above the limit is one alert
    alerts = []
    cur = {}
    for r in rows:
        lim = limit_for(r["track"])
        if lim is None:
            continue
        c = cur.get(r["sensor"])
        if r["temp"] > lim:
            if c is None:
                c = {"kind": "SENSOR", "name": "Rail temperature above limit", "severity": "Critical", "status": "ACTIVE",
                     "assetnum": r["track"], "sensor": r["sensor"], "limit": lim, "start": r["t"], "peak": r["temp"],
                     "readings": 0}
                cur[r["sensor"]] = c
                alerts.append(c)
            c["readings"] += 1
            c["last"] = r["t"]
            if r["temp"] > c["peak"]:
                c["peak"] = r["temp"]
        elif c is not None:
            c["status"] = "CLEARED"
            cur[r["sensor"]] = None
    alerts.reverse()
    alerts = alerts[:15]

    # --- open heat incidents -> tracks table, and forecast alerts for tracks with no live sensor
    inc = newset("INCIDENT")
    inc.setWhere("class = 'INCIDENT' and siteid = '" + esc(siteid) + "' and status not in ('CLOSED','CAN')")
    inc.setOrderBy("reportdate desc")
    inc.reset()
    tracks = []
    sensors = {}
    for r in rows:
        sensors[r["track"]] = True
    m = inc.moveFirst()
    n = 0
    while m is not None and n < 20:
        n += 1
        num = s(m, "ASSETNUM")
        urg = m.getInt("URGENCY")
        t = {"ticketid": s(m, "TICKETID"), "description": s(m, "DESCRIPTION"), "status": s(m, "STATUS"), "assetnum": num,
             "location": s(m, "LOCATION"), "urgency": urg, "reported": iso(m, "REPORTDATE"),
             "level": "Critical" if urg == 1 else ("Watch" if urg == 2 else "Monitor"),
             "has_sensor": num in sensors, "workorders": [], "health": None}
        if num:
            a_set = newset("ASSET")
            a_set.setWhere("assetnum = '" + esc(num) + "' and siteid = '" + esc(siteid) + "'")
            a_set.reset()
            a = a_set.moveFirst()
            if a is not None:
                t["health"] = a.getDouble("ASSETHEALTH")
            w_set = newset("WORKORDER")
            w_set.setWhere("assetnum = '" + esc(num) + "' and siteid = '" + esc(siteid)
                           + "' and woclass = 'WORKORDER' and istask = 0 and status in ('WAPPR','APPR','WSCH','WMATL','INPRG')")
            w_set.reset()
            w = w_set.moveFirst()
            while w is not None:
                t["workorders"].append({"wonum": s(w, "WONUM"), "status": s(w, "STATUS"), "description": s(w, "DESCRIPTION"),
                                        "response": s(w, "DESCRIPTION").startswith("Heat-risk response")})
                w = w_set.moveNext()
        tracks.append(t)
        if not t["has_sensor"] and num:
            alerts.append({"kind": "FORECAST", "name": "Heat forecast", "severity": t["level"], "status": "WATCH",
                           "assetnum": num, "sensor": None, "limit": limit_for(num), "start": t["reported"],
                           "peak": None, "readings": 0, "ticketid": t["ticketid"], "description": t["description"]})
        m = inc.moveNext()
    out["tracks"] = tracks
    out["alerts"] = alerts
finally:
    for st in sets:
        st.close()

responseBody = to_json(out)
