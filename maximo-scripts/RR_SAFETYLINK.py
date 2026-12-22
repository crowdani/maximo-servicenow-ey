# RR_SAFETYLINK - Resilient Railway: link an existing hazard to an asset or a location (Maximo "Hazards" app > Associate).
#
# The SAFETYLEXICON table that holds this link is not exposed by any REST object structure, so a script does it.
# Automation script with no launch point:
#   POST|GET /maximo/api/script/RR_SAFETYLINK?hazardid=RRHTBUCK&assetnum=TS-1142&siteid=WALES&dryrun=0
#   POST|GET /maximo/api/script/RR_SAFETYLINK?hazardid=RRTRAFFC&location=UP-MAIN-S5&siteid=WALES&dryrun=0
# dryrun=1 (default) reports only. Idempotent: an existing identical link is reported as "exists".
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


hazardid = q("hazardid")
assetnum = q("assetnum")
location = q("location")
siteid = q("siteid", "WALES")
orgid = q("orgid", "NWRAIL")
dryrun = q("dryrun", "1") != "0"

result = {"hazardid": hazardid, "assetnum": assetnum, "location": location, "dryrun": dryrun, "action": "none"}


def esc(s):
    return s.replace("'", "''")


if hazardid is None or (assetnum is None and location is None):
    result["error"] = "hazardid and one of assetnum / location are required"
else:
    ui = request.getUserInfo()
    mxs = MXServer.getMXServer()
    hz = mxs.getMboSet("HAZARD", ui)
    lex = mxs.getMboSet("SAFETYLEXICON", ui)
    try:
        hz.setWhere("hazardid = '" + esc(hazardid) + "'")
        hz.reset()
        if hz.moveFirst() is None:
            result["error"] = "hazard not found"
        else:
            w = "siteid = '" + esc(siteid) + "' and hazardid = '" + esc(hazardid) + "' and tagoutid is null"
            if assetnum is not None:
                w += " and assetnum = '" + esc(assetnum) + "'"
            else:
                w += " and assetnum is null and location = '" + esc(location) + "'"
            lex.setWhere(w)
            lex.reset()
            if lex.moveFirst() is not None:
                result["action"] = "exists"
            elif dryrun:
                result["action"] = "would-link"
            else:
                m = lex.add()
                m.setValue("HAZARDID", hazardid)
                m.setValue("ORGID", orgid)
                m.setValue("SITEID", siteid)
                if assetnum is not None:
                    m.setValue("ASSETNUM", assetnum)
                else:
                    m.setValue("LOCATION", location)
                lex.save()
                result["action"] = "linked"
    finally:
        hz.close()
        lex.close()

responseBody = to_json(result)
