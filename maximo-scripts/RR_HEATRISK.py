# RR_HEATRISK - Resilient Railway: attach a rail-temperature prediction to the open heat event.
#
# Automation script with no launch point. Callable by REST, or from RR_HEATTRIG via service.invokeScript:
#   POST|GET /maximo/api/script/RR_HEATRISK?assetnum=TS-1142&siteid=WALES&peak=49.4&prob=0.85
#            &limit=48&trigger=49.4&hours=50&peakdate=2026-12-10&model=ridge-v1&dryrun=1
#
# Behaviour
#   - dryrun=1 (default) : report what would happen, change nothing
#   - dryrun=0           : add one WORKLOG to the open heat event (INCIDENT) on the asset.
#                          If no open event exists and prob >= 0.5, create one.
#   - Never touches an event that is already CLOSED/CAN, and never writes twice for the same peakdate.
# Language: Jython. Written to the ibm-maximo-suite skill (implicit vars: service, request, responseBody).
from psdi.server import MXServer

def q(name, default=None):
    # REST call: query parameter.  Called from another script via service.invokeScript(name, ctx): variable in ctx.
    v = None
    try:
        if request is not None:
            v = request.getQueryParam(name)
    except NameError:
        v = None
    if v is None:
        v = globals().get(name)
    return default if v is None or v == "" else v

assetnum = q("assetnum")
siteid = q("siteid", "WALES")
peak = float(q("peak", "0"))
prob = float(q("prob", "0"))
limit = float(q("limit", "48"))
hours = q("hours", "")
peakdate = q("peakdate", "")
model = q("model", "unknown")
trigger = q("trigger", "")
dryrun = q("dryrun", "1") != "0"

result = {"asset": assetnum, "dryrun": dryrun, "action": "none"}

if assetnum is None:
    result["error"] = "assetnum is required"
else:
    try:
        ui = request.getUserInfo()           # REST call
    except NameError:
        ui = userInfo                        # invoked from RR_HEATTRIG: caller passes its UserInfo in ctx
    mxs = MXServer.getMXServer()
    tickets = mxs.getMboSet("INCIDENT", ui)
    try:
        tickets.setWhere("assetnum = '" + assetnum.replace("'", "''") + "' and siteid = '" + siteid.replace("'", "''")
                         + "' and class = 'INCIDENT' and status not in ('CLOSED','CAN','RESOLVED')"
                         + " and description like 'Heat%'")
        tickets.reset()
        text = ("Predicted rail peak %.1f C on %s (limit %.1f C, P(exceed)=%.0f%%, ~%sh away). Model %s."
                % (peak, peakdate, limit, prob * 100.0, hours, model))
        if trigger != "":
            text = text + " Triggered by sensor reading " + trigger + " C."
        existing = tickets.moveFirst()
        if existing is not None:
            result["ticketid"] = existing.getString("TICKETID")
            logset = existing.getMboSet("WORKLOG")
            already = False
            m = logset.moveFirst()
            while m is not None:
                if ("on %s" % peakdate) in (m.getString("DESCRIPTION") or "") and "Predicted rail peak" in m.getString("DESCRIPTION"):
                    already = True
                    break
                m = logset.moveNext()
            if already:
                result["action"] = "skip-already-logged"
            elif dryrun:
                result["action"] = "would-add-worklog"
                result["text"] = text
            else:
                wl = logset.add()
                wl.setValue("LOGTYPE", "UPDATE")
                wl.setValue("DESCRIPTION", text[:97] + "..." if len(text) > 100 else text)   # DESCRIPTION max length is 100
                if len(text) > 100:
                    wl.setValue("DESCRIPTION_LONGDESCRIPTION", text)
                tickets.save()
                result["action"] = "worklog-added"
        elif prob >= 0.5:
            if dryrun:
                result["action"] = "would-create-event"
                result["text"] = text
            else:
                t = tickets.add()
                t.setValue("DESCRIPTION", "Heat buckling risk - %s (predicted %.1f C)" % (assetnum, peak))
                t.setValue("ASSETNUM", assetnum)
                t.setValue("SITEID", siteid)
                t.setValue("URGENCY", 1)
                t.setValue("IMPACT", 1)
                t.getMboSet("WORKLOG").add().setValue("DESCRIPTION", text)
                tickets.save()
                result["action"] = "event-created"
                result["ticketid"] = t.getString("TICKETID")
        else:
            result["action"] = "no-event-prob-below-0.5"
    finally:
        tickets.close()

def js(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    s = unicode(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return '"' + s + '"'

responseBody = "{" + ",".join(['"%s":%s' % (k, js(result[k])) for k in sorted(result.keys())]) + "}"
