# RR_HEATTRIG - Resilient Railway: rail-temperature reading above the asset limit -> heat-risk prediction on the event.
#
# Object launch point on MEASUREMENT (Save, Add). Fires when Monitor's meter sync (or a person) writes a RAILTEMP reading.
#   1. ignore anything that is not meter RAILTEMP on a sensor asset named <track>-S<n> (TS-1142-S3, 9001040992-S3)
#   2. limit  <- asset spec RRMAXTEMP on the parent track asset (sensor TS-1142-S3 -> TS-1142)
#   3. reading <= limit  -> do nothing
#   4. reading >  limit  -> take the latest prediction stored on the track asset (spec RRPREDICTION) and attach it to the
#                           open heat event by calling RR_HEATRISK (idempotent: one worklog per peak date)
# Never blocks the save: every failure is logged and swallowed.
# Language: Jython. Implicit vars: mbo, service. RR_HEATRISK is the existing library script (REST + invokeScript).
from psdi.server import MXServer
from java.util import HashMap

try:
    if mbo.getString("METERNAME") == "RAILTEMP" and mbo.getString("ASSETNUM").find("-S") > 0:
        sensor = mbo.getString("ASSETNUM")
        siteid = mbo.getString("SITEID")
        reading = mbo.getDouble("MEASUREMENTVALUE")
        track = sensor.split("-S")[0]          # TS-1142-S3 -> TS-1142, 9001040992-S3 -> 9001040992

        ui = mbo.getUserInfo()
        assets = MXServer.getMXServer().getMboSet("ASSET", ui)
        try:
            assets.setWhere("assetnum = '" + track.replace("'", "''") + "' and siteid = '" + siteid.replace("'", "''") + "'")
            assets.reset()
            a = assets.moveFirst()
            limit = None
            pred = ""
            if a is not None:
                specs = a.getMboSet("ASSETSPEC")
                s = specs.moveFirst()
                while s is not None:
                    attr = s.getString("ASSETATTRID")
                    if attr == "RRMAXTEMP" and not s.isNull("NUMVALUE"):
                        limit = s.getDouble("NUMVALUE")
                    elif attr == "RRPREDICTION":
                        pred = s.getString("ALNVALUE")
                    s = specs.moveNext()
            if limit is None:
                service.log_info("RR_HEATTRIG: no RRMAXTEMP on " + track)
            elif reading <= limit:
                service.log_info("RR_HEATTRIG: %s %.1f within limit %.1f" % (sensor, reading, limit))
            else:
                if pred == "":
                    service.log_info("RR_HEATTRIG: %s %.1f above limit %.1f but no RRPREDICTION on %s" % (sensor, reading, limit, track))
                else:
                    # RRPREDICTION is "peak|prob|peakdate|hours|model"
                    p = pred.split("|")
                    ctx = HashMap()
                    for k, v in (("assetnum", track), ("siteid", siteid), ("peak", p[0]), ("prob", p[1]), ("peakdate", p[2]),
                                 ("hours", p[3]), ("model", p[4]), ("limit", str(limit)), ("trigger", str(reading)), ("dryrun", "0")):
                        ctx.put(k, v)
                    ctx.put("userInfo", ui)
                    service.invokeScript("RR_HEATRISK", ctx)
                    service.log_info("RR_HEATTRIG: %s %.1f above limit %.1f -> RR_HEATRISK: %s" % (sensor, reading, limit, str(ctx.get("responseBody"))))
                # initial work order for the open heat event (idempotent: one per event)
                wctx = HashMap()
                for k, v in (("assetnum", track), ("siteid", siteid), ("trigger", str(reading)), ("dryrun", "0")):
                    wctx.put(k, v)
                wctx.put("userInfo", ui)
                service.invokeScript("RR_HEATWO", wctx)
                service.log_info("RR_HEATTRIG: %s %.1f above limit %.1f -> RR_HEATWO: %s" % (sensor, reading, limit, str(wctx.get("responseBody"))))
        finally:
            assets.close()
except:   # also catches Java exceptions; a prediction problem must never block the meter reading save
    import sys
    service.log_error("RR_HEATTRIG failed: " + str(sys.exc_info()[1]))
