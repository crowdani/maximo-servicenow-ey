# RR_TRACKSETUP - Resilient Railway: per-asset track setup that has no REST object structure.
#
#   POST /maximo/api/script/RR_TRACKSETUP?dryrun=0       body = JSON {"asset": "...", "siteid": "WALES", "orgid": "NWRAIL", "hazards": [...],
#                                                                      "zone": "WZ-CDF", "linear": [start, end],
#                                                                      "features": [{"feature","start","end","label"}],
#                                                                      "relations": [{"rel","target","s0","s1","t0","t1"}]}
#   POST ...?op=catalog                                  body = {"features": [...], "relations": [...]}   (FEATURES / RELATION master rows)
# Does, per asset, in one transaction and idempotently:
#   1. makes the asset linear (LRM YARDAGE, start/end in whole yards from the ELR zero)
#   2. links hazards (SAFETYLEXICON, same as RR_SAFETYLINK)
#   3. links the asset to its work zone (ASSETWORKZONE)
#   4. adds linear point features (ASSETFEATURE) and asset relationships (ASSETLOCRELATION)
# Existing rows are reported as "exists", never duplicated. Language: Jython. Implicit vars: request.
from psdi.server import MXServer
from com.ibm.json.java import JSONObject
from java.util import Map, List


def jstr(v):
    return '"' + unicode(v).replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", "\\n").replace("\t", " ") + '"'


def to_json(v):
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


def esc(s):
    return unicode(s).replace("'", "''")


def py(v):
    # java Map/List/Number/String from JSON4J -> python dict/list/float/unicode
    if isinstance(v, Map):
        return dict([(unicode(k), py(v.get(k))) for k in v.keySet()])
    if isinstance(v, List):
        return [py(x) for x in v]
    if v is None:
        return None
    if isinstance(v, (int, long, float)):
        return v
    return unicode(v)


def num(v):
    return float(v)


def set_end(m, attr, v):
    # point features/relations make the end measure read-only (it follows the start): set it only when editable
    try:
        m.setValue(attr, v)
    except:
        result.setdefault("end_note", unicode(attr) + " read-only; value now " + unicode(m.getString(attr)))


result = {"action": "none"}
dry = request.getQueryParam("dryrun") == "1"
op = request.getQueryParam("op")
body = py(JSONObject.parse(requestBody))
mxs = MXServer.getMXServer()
ui = request.getUserInfo()


def exists(setname, where):
    s = mxs.getMboSet(setname, ui)
    try:
        s.setWhere(where)
        s.reset()
        return s.moveFirst() is not None
    finally:
        s.close()


def catalog():
    made = []
    s = mxs.getMboSet("FEATURES", ui)
    try:
        for f in body["features"]:
            name = f["feature"]
            if exists("FEATURES", "feature = '" + esc(name) + "'"):
                fx = mxs.getMboSet("FEATURES", ui)
                try:
                    fx.setWhere("feature = '" + esc(name) + "' and featuretype <> 'LINEAR'")
                    fx.reset()
                    row = fx.moveFirst()
                    if row is not None:
                        row.setValue("FEATURETYPE", "LINEAR")
                        fx.save()
                        made.append(name + " (now LINEAR)")
                finally:
                    fx.close()
                continue
            m = s.add()
            m.setValue("FEATURE", name)
            m.setValue("DESCRIPTION", f["description"])
            m.setValue("FEATURETYPE", "LINEAR")
            made.append(name)
        s.save()
    finally:
        s.close()
    r = mxs.getMboSet("RELATION", ui)
    try:
        for f in body["relations"]:
            name = f["relation"]
            if exists("RELATION", "relationnum = '" + esc(name) + "'"):
                continue
            m = r.add()
            m.setValue("RELATIONNUM", name)
            m.setValue("DESCRIPTION", f["description"])
            m.setValue("TYPE", f["type"])
            m.setValue("USEWITH", "ASSET")
            made.append(name)
        r.save()
    finally:
        r.close()
    result["action"] = "catalog"
    result["created"] = made


def setup():
    a = body["asset"]
    siteid = body.get("siteid", "WALES")
    orgid = body.get("orgid", "NWRAIL")
    sets = mxs.getMboSet("ASSET", ui)
    done = {"asset": a}
    try:
        sets.setWhere("assetnum = '" + esc(a) + "' and siteid = '" + esc(siteid) + "'")
        sets.reset()
        asset = sets.moveFirst()
        if asset is None:
            result["error"] = "asset not found"
            return
        # 1 linear
        if "linear" in body and not asset.getBoolean("ISLINEAR"):
            lin = body["linear"]
            if not dry:
                asset.setValue("LRM", "YARDAGE")
                asset.setValue("STARTMEASURE", num(lin[0]))
                asset.setValue("ENDMEASURE", num(lin[1]))
            done["linear"] = "set"
        # 2 hazards
        haz = []
        for hid in body.get("hazards", []):
            if exists("SAFETYLEXICON", "siteid = '" + esc(siteid) + "' and hazardid = '" + esc(hid) + "' and assetnum = '" + esc(a) + "' and tagoutid is null"):
                continue
            if not dry:
                lex = mxs.getMboSet("SAFETYLEXICON", ui)
                try:
                    m = lex.add()
                    m.setValue("HAZARDID", hid)
                    m.setValue("ORGID", orgid)
                    m.setValue("SITEID", siteid)
                    m.setValue("ASSETNUM", a)
                    lex.save()
                finally:
                    lex.close()
            haz.append(hid)
        done["hazards"] = haz
        # 3 work zone
        if "zone" in body and not exists("ASSETWORKZONE", "assetnum = '" + esc(a) + "' and siteid = '" + esc(siteid) + "'"):
            if not dry:
                awz = asset.getMboSet("ASSETWORKZONE")
                m = awz.add()
                m.setValue("WORKZONE", body["zone"])
                m.setValue("TYPE", "ZONE1")
            done["zone"] = body["zone"]
        if not dry:
            sets.save()
        # 4 features and relations (need the linear asset saved first)
        nf = 0
        if body.get("features") and not dry:
            feats = asset.getMboSet("ASSETFEATURE")
            have = {}
            f = feats.moveFirst()
            while f is not None:
                have[f.getString("FEATURE") + "|" + str(int(f.getDouble("STARTMEASURE")))] = 1
                f = feats.moveNext()
            for fj in body["features"]:
                key = fj["feature"] + "|" + str(int(fj["start"]))
                if key in have:
                    continue
                m = feats.add()
                m.setValue("FEATURE", fj["feature"])
                m.setValue("STARTMEASURE", num(fj["start"]))
                set_end(m, "ENDMEASURE", num(fj["end"]))
                if fj.get("label"):
                    m.setValue("LABEL", fj["label"])
                have[key] = 1
                nf += 1
            sets.save()
        done["features"] = nf
        nr = 0
        skipped = 0
        if body.get("relations") and not dry:
            rels = asset.getMboSet("ASSETLOCRELATION")
            have = {}
            r = rels.moveFirst()
            while r is not None:
                have[r.getString("ASSETRELATIONNUM") + "|" + r.getString("TARGETASSETNUM")] = 1
                r = rels.moveNext()
            for rj in body["relations"]:
                key = rj["rel"] + "|" + rj["target"]
                if key in have:
                    continue
                if not exists("ASSET", "assetnum = '" + esc(rj["target"]) + "' and siteid = '" + esc(siteid) + "' and islinear = 1"):
                    skipped += 1        # the target is not linear yet (loaded in the same run, later)
                    continue
                m = rels.add()
                m.setValue("ASSETRELATIONNUM", rj["rel"])
                m.setValue("TARGETASSETNUM", rj["target"])
                m.setValue("SOURCESTARTMEASURE", num(rj["s0"]))
                set_end(m, "SOURCEENDMEASURE", num(rj["s0"]))
                m.setValue("TARGETSTARTMEASURE", num(rj["t0"]))
                set_end(m, "TARGETENDMEASURE", num(rj["t0"]))
                have[key] = 1
                nr += 1
            sets.save()
        done["relations"] = nr
        done["skipped"] = skipped
        result["action"] = "dryrun" if dry else "done"
        result.update(done)
    finally:
        sets.close()


try:
    if op == "catalog":
        catalog()
    else:
        setup()
except:
    import sys
    result["error"] = unicode(sys.exc_info()[1])[:400]

responseBody = to_json(result)
