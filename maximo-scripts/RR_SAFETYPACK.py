# RR_SAFETYPACK - Resilient Railway: everything a worker needs to assess the track, in one JSON document.
#
#   GET /maximo/api/script/RR_SAFETYPACK?assetnum=TS-1142&siteid=WALES
#
# Read-only. Returns
#   asset      : number, description, status, health, location, class, long description (access / site notes)
#   location   : number, description, long description
#   hazards    : hazards linked to the asset and to its location (SAFETYLEXICON), each with its precautions
#   permits    : permits-to-work (line blocks) on the asset, with status
#   workorders : open work orders on the asset with their job plan tasks
# The dashboard calls this; it is also a handy curl during the demo.
# Language: Jython.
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
    v = request.getQueryParam(name)
    return default if v is None or v == "" else v


def esc(s):
    return s.replace("'", "''")


def s(m, attr):
    v = m.getString(attr)
    return v if v is not None else ""


assetnum = q("assetnum")
siteid = q("siteid", "WALES")
out = {"assetnum": assetnum, "siteid": siteid}

if assetnum is None:
    out["error"] = "assetnum is required"
else:
    ui = request.getUserInfo()
    mxs = MXServer.getMXServer()
    sets = []

    def newset(name):
        st = mxs.getMboSet(name, ui)
        sets.append(st)
        return st

    try:
        a_set = newset("ASSET")
        a_set.setWhere("assetnum = '" + esc(assetnum) + "' and siteid = '" + esc(siteid) + "'")
        a_set.reset()
        a = a_set.moveFirst()
        location = None
        if a is not None:
            location = s(a, "LOCATION") or None
            out["asset"] = {"assetnum": assetnum, "description": s(a, "DESCRIPTION"), "status": s(a, "STATUS"),
                            "location": s(a, "LOCATION"), "classstructureid": s(a, "CLASSSTRUCTUREID"),
                            "details": s(a, "DESCRIPTION_LONGDESCRIPTION")}
            try:
                out["asset"]["health"] = a.getDouble("ASSETHEALTH")
            except Exception:
                pass
        if location is not None:
            l_set = newset("LOCATIONS")
            l_set.setWhere("location = '" + esc(location) + "' and siteid = '" + esc(siteid) + "'")
            l_set.reset()
            l = l_set.moveFirst()
            if l is not None:
                out["location"] = {"location": location, "description": s(l, "DESCRIPTION"),
                                   "details": s(l, "DESCRIPTION_LONGDESCRIPTION")}

        # hazards on the asset itself and on its location
        lex = newset("SAFETYLEXICON")
        w = "siteid = '" + esc(siteid) + "' and hazardid is not null and tagoutid is null and ((assetnum = '" + esc(assetnum) + "')"
        if location is not None:
            w += " or (assetnum is null and location = '" + esc(location) + "')"
        lex.setWhere(w + ")")
        lex.reset()
        hazards = []
        seen = {}
        m = lex.moveFirst()
        while m is not None:
            hid = s(m, "HAZARDID")
            if hid not in seen:
                seen[hid] = True
                hz_set = newset("HAZARD")
                hz_set.setWhere("hazardid = '" + esc(hid) + "'")
                hz_set.reset()
                hz = hz_set.moveFirst()
                precs = []
                if hz is not None:
                    ps = hz.getMboSet("PRECAUTION")
                    p = ps.moveFirst()
                    while p is not None:
                        precs.append({"precautionid": s(p, "PRECAUTIONID"), "description": s(p, "DESCRIPTION")})
                        p = ps.moveNext()
                hazards.append({"hazardid": hid, "description": s(hz, "DESCRIPTION") if hz is not None else "",
                                "source": "ASSET" if s(m, "ASSETNUM") else "LOCATION", "precautions": precs})
            m = lex.moveNext()
        out["hazards"] = hazards

        # permits to work (line blocks) on the asset
        pw = newset("PLUSGPERMITWORK")
        pw.setWhere("assetnum = '" + esc(assetnum) + "' and siteid = '" + esc(siteid) + "'")
        pw.reset()
        permits = []
        m = pw.moveFirst()
        while m is not None:
            permits.append({"permitworknum": s(m, "PERMITWORKNUM"), "description": s(m, "DESCRIPTION"), "status": s(m, "STATUS")})
            m = pw.moveNext()
        out["permits"] = permits

        # open work orders and their job plan tasks
        wo = newset("WORKORDER")
        wo.setWhere("assetnum = '" + esc(assetnum) + "' and siteid = '" + esc(siteid)
                    + "' and woclass = 'WORKORDER' and istask = 0 and status not in ('COMP','CLOSE','CAN')")
        wo.reset()
        wos = []
        m = wo.moveFirst()
        while m is not None:
            tasks = []
            ts = m.getMboSet("WOACTIVITY")
            t = ts.moveFirst()
            while t is not None:
                tasks.append({"task": s(t, "TASKID"), "description": s(t, "DESCRIPTION")})
                t = ts.moveNext()
            wos.append({"wonum": s(m, "WONUM"), "description": s(m, "DESCRIPTION"), "status": s(m, "STATUS"),
                        "jpnum": s(m, "JPNUM"), "origrecordid": s(m, "ORIGRECORDID"), "tasks": tasks})
            m = wo.moveNext()
        out["workorders"] = wos
    finally:
        for st in sets:
            st.close()

responseBody = to_json(out)
