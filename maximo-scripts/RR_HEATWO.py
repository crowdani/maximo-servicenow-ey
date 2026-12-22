# RR_HEATWO - Resilient Railway: create the initial work order for an open heat event.
#
# Automation script with no launch point. Called by RR_HEATTRIG (service.invokeScript) when a rail-temperature reading
# goes over the asset limit, or by REST:
#   POST|GET /maximo/api/script/RR_HEATWO?assetnum=TS-1142&siteid=WALES&trigger=49.4&dryrun=0[&runas=CROW]
# Behaviour
#   - finds the open heat event (INCIDENT, description 'Heat%') on the asset
#   - dryrun=1 (default): report only.  dryrun=0: create a work order from job plan JP-CWR-04, originated from the event,
#     and attach the hazards linked to the asset and its location (the worker's safety plan).
#   - idempotent: if an open 'Heat-risk response' work order already exists for the event, it does nothing.
#   - the insert runs as an active user whose default site is the asset's site (runas=<userid> to choose one). The meter-sync
#     user that triggers this from RR_HEATTRIG has no default insert site, which makes work order creation fail
#     (BMXAA0012E / BMXAA4079E).
# Language: Jython. Same calling convention as RR_HEATRISK (REST query params, or variables in the invokeScript context).
from psdi.server import MXServer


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
    v = None
    try:
        if request is not None:
            v = request.getQueryParam(name)
    except NameError:
        v = None
    if v is None:
        v = globals().get(name)
    return default if v is None or v == "" else v


def esc(s):
    return s.replace("'", "''")


assetnum = q("assetnum")
siteid = q("siteid", "WALES")
jpnum = q("jpnum", "JP-CWR-04")
orgid = q("orgid", "NWRAIL")
trigger = q("trigger", "")
runas = q("runas")
dryrun = q("dryrun", "1") != "0"
result = {"asset": assetnum, "dryrun": dryrun, "action": "none"}


def find_runas(mxs):
    us = mxs.getMboSet("MAXUSER", mxs.getSystemUserInfo())
    try:
        us.setWhere("defsite = '" + esc(siteid) + "' and status = 'ACTIVE' and userid not in ('MXINTADM','MAXADMIN')")
        us.reset()
        u = us.moveFirst()
        return u.getString("USERID") if u is not None else None
    finally:
        us.close()


def create_workorder(wos, lex, tid):
    text = "Rail temperature over the stress-free limit on %s (event %s)." % (assetnum, tid)
    if trigger != "":
        text += " Triggered by sensor reading %s C." % trigger
    text += " Inspect for buckling, apply the job plan and check the safety plan before going on track."
    wo = wos.add()
    wo.setValue("DESCRIPTION", "Heat-risk response - %s (%s)" % (assetnum, tid))
    wo.setValue("DESCRIPTION_LONGDESCRIPTION", text)
    wo.setValue("ASSETNUM", assetnum)
    wo.setValue("WORKTYPE", "EM")
    wo.setValue("WOPRIORITY", 1)
    wo.setValue("JPNUM", jpnum)
    wo.setValue("ORIGRECORDCLASS", "INCIDENT")
    wo.setValue("ORIGRECORDID", tid)
    location = wo.getString("LOCATION")

    # safety plan: hazards linked to the asset and to its location
    w = "siteid = '" + esc(siteid) + "' and hazardid is not null and tagoutid is null and (assetnum = '" + esc(assetnum) + "'"
    if location:
        w += " or (assetnum is null and location = '" + esc(location) + "')"
    lex.setWhere(w + ")")
    lex.reset()
    added = []
    seen = {}
    m = lex.moveFirst()
    while m is not None:
        hid = m.getString("HAZARDID")
        if hid not in seen:
            seen[hid] = True
            try:
                link = wo.getMboSet("WOSAFETYLINK").add()
                link.setValue("HAZARDID", hid)
                added.append(hid)
            except Exception, e:
                result.setdefault("hazard_errors", []).append("%s: %s" % (hid, str(e)))
        m = lex.moveNext()
    wos.save()
    result["action"] = "workorder-created"
    result["wonum"] = wo.getString("WONUM")
    result["hazards"] = added


def main():
    if assetnum is None:
        result["error"] = "assetnum is required"
        return
    mxs = MXServer.getMXServer()
    user = runas or find_runas(mxs)
    if user is None:
        result["error"] = "no active user with default site " + siteid + "; pass runas=<userid>"
        return
    result["runas"] = user
    ui = mxs.getUserInfo(user)
    tickets = mxs.getMboSet("INCIDENT", ui)
    wos = mxs.getMboSet("WORKORDER", ui)
    lex = mxs.getMboSet("SAFETYLEXICON", ui)
    try:
        tickets.setWhere("assetnum = '" + esc(assetnum) + "' and siteid = '" + esc(siteid)
                         + "' and class = 'INCIDENT' and status not in ('CLOSED','CAN','RESOLVED') and description like 'Heat%'")
        tickets.reset()
        ev = tickets.moveFirst()
        if ev is None:
            result["action"] = "no-open-event"
            return
        tid = ev.getString("TICKETID")
        result["ticketid"] = tid
        wos.setWhere("origrecordid = '" + esc(tid) + "' and origrecordclass = 'INCIDENT' and woclass = 'WORKORDER' "
                     "and status not in ('CAN','CLOSE') and description like 'Heat-risk response%'")
        wos.reset()
        existing = wos.moveFirst()
        if existing is not None:
            result["action"] = "skip-already-created"
            result["wonum"] = existing.getString("WONUM")
        elif dryrun:
            result["action"] = "would-create-workorder"
        else:
            create_workorder(wos, lex, tid)
    finally:
        tickets.close()
        wos.close()
        lex.close()


main()
responseBody = to_json(result)
