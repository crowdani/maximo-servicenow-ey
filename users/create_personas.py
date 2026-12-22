#!/usr/bin/env python3
"""Create the persona users and their security groups in Maximo (Manage 9.x), from the persona stories deck.

  python3 users/create_personas.py            # dry run: print the plan, change nothing
  python3 users/create_personas.py --apply    # create or update groups, users, group membership
  python3 users/create_personas.py --verify   # check what each user can actually do (no changes)
  python3 users/create_personas.py --passwords # set PERSONA_PASSWORD (maximo.env) on all six users in MAS Core
  python3 users/create_personas.py --remove   # remove the users and the RR_ groups again

Persons AMORENO, SPATEL, JREYES, MELLIS, RCHEN and TBROOKS already exist (demo-data). This adds, per person:
  one login user (userid = personid, default site WALES) and one RR_ security group that holds the story's privileges.
Reads maximo.env (MAXIMO_BASE_URL, MAXIMO_APIKEY). Idempotent: privileges are only ever added on a re-run.
Maximo adds the navigation options a granted option needs (NEXT, PREVIOUS, BOOKMARK, ...), so the read-back differs a little.
"""
import argparse
import base64
import json
import secrets
import subprocess
import sys
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parent.parent
requests.packages.urllib3.disable_warnings()
# the demo cluster drops connections now and then: retry connection failures (never a request Maximo has answered)
S = requests.Session()
S.mount("https://", HTTPAdapter(max_retries=Retry(total=0, connect=6, backoff_factor=2, allowed_methods=None)))

# --- the personas: (person, group, extra existing groups, what the story lets them do) -----------------------------
# Option names are Maximo signature options. Each app below is a Maximo application (WOTRACK = Work Order Tracking).
COMMON = {
    "STARTCNTR": ["READ", "DEFAULT", "PERSONAL", "SHOWPORTLETDETAILS", "UPDATETEMP", "PASSWORD"],
    "ASSET": ["READ"], "LOCATION": ["READ"], "PLUSGHAZ": ["READ"], "OPDASHBOARD": ["READ"], "WOSUMMARY": ["READ"],
    # REST object structures, so the heat dashboard and the worker pack can read through the API
    "MXAPIASSET": ["READ"], "MXAPILOCATIONS": ["READ"], "MXAPIINCIDENT": ["READ"], "MXAPIWODETAIL": ["READ"],
    "MXAPIPLUSGPERMITWORK": ["READ"], "MXAPIHAZARD": ["READ"], "MXAPIASSETMETER": ["READ"], "MXAPIPERSON": ["READ"],
}

PERSONAS = [
    {"person": "AMORENO", "name": "Alex Moreno", "group": "RR_ENGINEER", "extra": [],
     "role": "Track Maintenance Engineer",
     "story": "Judges what the evidence means: escalate, hold, downgrade or monitor. Requests inspection, intervention and a "
              "temporary operating control. Reassesses residual risk after the work. Cannot approve work or the operating change.",
     "apps": {
         "INCIDENT": ["READ", "SAVE", "STATUS", "INPROG", "PENDING", "RESOLVED", "CREATEWO", "TKWORKLOG", "TKCOMMLOG",
                      "OWNER", "OWNERSHIP", "RELATERECORD", "VIEWHIST"],
         "WOTRACK": ["READ", "SAVE", "INSERT", "STATUS", "CREATEWO", "OWNER", "VIEWHIST", "SHOWPLAN"],
         "ASSET": ["CREATEWO", "CREATESR", "VIEWWOPM"],
         "RELENGINEER": ["READ", "ASSETINSIGHTS", "SHOWASSETTIMELINE", "SHOWCHARTS", "SHOWTHRESHOLD"],
         "PLUSGPTW": ["INSERT", "SAVE"],      # raise the request for a temporary operating control / line block
     }},
    {"person": "SPATEL", "name": "Sam Patel", "group": "RR_PLANNER", "extra": [],
     "role": "Section Planner",
     "story": "Turns urgency into a plan: compares access, qualified teams, materials and service impact, chooses the line "
              "block, builds and schedules the work order with labour and materials, and approves it for delivery.",
     "apps": {
         "WOTRACK": ["READ", "SAVE", "INSERT", "STATUS", "APPR", "WSCH", "WMATL", "ASSIGN", "CREATEWO", "MODIFYWO",
                     "OWNER", "SHOWPLAN", "VIEWCOSTS", "VIEWHIST"],
         "INCIDENT": ["READ", "VIEWHIST"],
         "JOBPLAN": ["READ"], "LABOR": ["READ"], "CALENDR": ["READ"], "PM": ["READ"],
         "PLUSGPTW": ["READ", "SAVE", "INSERT", "STATUS", "ROUTEWF", "VIEWWF"],   # book the existing line block
         "PLANNINGDASHBOARD": ["READ"], "SCHEDULINGDASHBOARD": ["READ"], "WQMANAGER": ["READ"],
     }},
    {"person": "JREYES", "name": "Jordan Reyes", "group": "RR_TEAMLEAD", "extra": [],
     "role": "Maintenance Team Leader",
     "story": "Receives one mobile pack (asset, steps, access, safety controls), starts and completes the work, records "
              "readings, defects and evidence, and stops and raises an exception if site conditions differ. Cannot plan, "
              "approve or close.",
     "apps": {
         "TECHMOBILE": ["READ", "MOBILE"], "ASSETMOBILE": ["READ", "MOBILE"], "LOCATIONMOBILE": ["READ", "MOBILE"],
         "INCMOBILE": ["READ"], "PTWREQMOBILE": ["READ"],
         "WOTRACK": ["READ", "SAVE", "STATUS", "COMP", "METERREAD", "METREADNEW", "VIEWHIST"],
         "ASSET": ["SAVE", "METREAD", "METREADNEW"],     # record a reading from the asset (SAVE is a prerequisite)
         "INCIDENT": ["READ"], "PLUSGPTW": ["READ"],
     }},
    {"person": "MELLIS", "name": "Morgan Ellis", "group": "RR_CONTROLLER", "extra": [],
     "role": "Route Operations Controller",
     "story": "Sees why the restriction was introduced, what was done, the latest measurements and Alex's recommendation, and "
              "approves, rejects or returns the operating change (line block / restriction). Read only on assets and work.",
     "apps": {
         "INCIDENT": ["READ", "SAVE", "STATUS", "INPROG", "PENDING", "RESOLVED", "TKWORKLOG", "TKCOMMLOG", "VIEWHIST"],
         "PLUSGPTW": ["READ", "SAVE", "STATUS", "ROUTEWF", "VIEWWF", "HISTORYWF", "HELPWF", "EXTEND", "PLUSGSUSPD"],
         "WOTRACK": ["READ", "VIEWHIST"],
         "RELENGINEER": ["READ", "SHOWASSETTIMELINE", "SHOWCHARTS"],
     }},
    {"person": "RCHEN", "name": "Riley Chen", "group": "RR_STRATEGY", "extra": [],
     "role": "Asset Strategy Manager",
     "story": "Looks for the pattern across heat exposure, defects and restrictions, then proposes governed changes to "
              "thresholds, inspections, preventive maintenance and job plans.",
     "apps": {
         "JOBPLAN": ["READ", "SAVE", "INSERT", "STATUS", "REVISE", "DUPLICATE"],
         "PM": ["READ", "SAVE", "INSERT", "STATUS", "DUPLICATE"],
         "FAILURE": ["READ"], "METER": ["READ"],
         "STRATEGIZE": ["READ", "STRATEGYDASHBOARD"],
         "WOTRACK": ["READ", "VIEWHIST", "VIEWCOSTS"], "INCIDENT": ["READ", "VIEWHIST"],
         "RELENGINEER": ["READ", "ASSETINSIGHTS", "SHOWASSETTIMELINE", "SHOWCHARTS", "SHOWMTBF", "SHOWTHRESHOLD",
                         "SHOWRULCARD", "SHOWTOTALCOSTCARD"],
         "PLANNINGDASHBOARD": ["READ"],
     }},
    {"person": "TBROOKS", "name": "Taylor Brooks", "group": "RR_DIRECTOR", "extra": [],
     "role": "Route Asset Director",
     "story": "Compares climate exposure, condition, criticality, recurring work, restrictions and cost across the portfolio and "
              "opens the evidence behind every ranking. Read only everywhere; no record can be changed.",
     "apps": {
         "WOTRACK": ["READ", "VIEWHIST", "VIEWCOSTS"], "INCIDENT": ["READ", "VIEWHIST"],
         "PM": ["READ"], "JOBPLAN": ["READ"],
         "STRATEGIZE": ["READ", "STRATEGYDASHBOARD"],
         "RELENGINEER": ["READ", "ASSETINSIGHTS", "SHOWASSETTIMELINE", "SHOWCHARTS", "SHOWMTBF", "SHOWTHRESHOLD",
                         "SHOWRULCARD", "SHOWEOLCARD", "SHOWTOTALCOSTCARD", "SHOWREPLACEMENTCOSTCARD"],
         "PLANNINGDASHBOARD": ["READ"],
     }},
]

SITE = "WALES"
KEYED = {"A": "-"}


def env():
    e = {}
    for line in open(ROOT / "maximo.env"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            e[k] = v.strip().strip("'\"")
    return e


E = env()
B = E["MAXIMO_BASE_URL"]
GET_H = {"apikey": E["MAXIMO_APIKEY"], "Accept": "application/json"}
POST_H = {**GET_H, "Content-Type": "application/json"}
PATCH_H = {**POST_H, "x-method-override": "PATCH", "patchtype": "MERGE"}
DEL_H = {**POST_H, "x-method-override": "DELETE"}


def local(href):
    return href.replace("http://localhost/maximo", B)


def as_list(v):
    return v if isinstance(v, list) else ([v] if v else [])


def err(r):
    try:
        return json.loads(r.text)["Error"]["message"]
    except Exception:
        return r.text[:200]


def get_group(name):
    r = S.get(f"{B}/api/os/mxapigroup", headers=GET_H, verify=False, timeout=(8, 250),
                     params={"lean": 1, "oslc.where": f'groupname="{name}"', "oslc.select": "*"})
    r.raise_for_status()
    m = r.json().get("member", [])
    return m[0] if m else None


def authorized(group):
    return {a["app"]: sorted(s["optionname"] for s in as_list(a.get("sigoption")) if s.get("authorized"))
            for a in as_list(group.get("maxapps")) if any(s.get("authorized") for s in as_list(a.get("sigoption")))}


def valid_options(group):
    return {a["app"]: {s["optionname"] for s in as_list(a.get("sigoption"))} for a in as_list(group.get("maxapps"))}


def wanted(p):
    apps = {k: list(v) for k, v in COMMON.items()}
    for app, opts in p["apps"].items():
        apps[app] = sorted(set(apps.get(app, [])) | set(opts))
    return apps


def ensure_group(p, apply):
    name = p["group"]
    g = get_group(name)
    if g is None:
        print(f"  group {name}: create")
        if not apply:
            return None
        r = S.post(f"{B}/api/os/mxapigroup?lean=1", headers=POST_H, verify=False, timeout=(8, 120), json={
            "groupname": name, "description": f"Resilient Railway - {p['role']} ({p['name']})", "authallsites": True,
            "dfltapp": "STARTCNTR"})
        if r.status_code != 201:
            sys.exit(f"cannot create group {name}: {r.status_code} {err(r)}")
        g = get_group(name)
    else:
        print(f"  group {name}: exists")
    ok = valid_options(g)
    body, skipped = [], []
    for app, opts in wanted(p).items():
        if app not in ok:
            skipped.append(f"{app} (no such app)")
            continue
        use = [o for o in opts if o in ok[app]]
        skipped += [f"{app}.{o}" for o in opts if o not in ok[app]]
        have = set(authorized(g).get(app, []))
        todo = [o for o in use if o not in have]
        if todo:
            body.append({"app": app, "sigoption": [{"optionname": o, "authorized": True} for o in todo]})
    n = sum(len(b["sigoption"]) for b in body)
    print(f"  group {name}: {n} option(s) to grant" + (f"; not available here: {', '.join(skipped)}" if skipped else ""))
    if apply and body:
        # Maximo enforces prerequisites (e.g. CREATEWO needs SAVE) and rejects the whole request on the first violation,
        # so grant one option at a time and retry the ones that failed until nothing more can be granted.
        pending = [(b["app"], s["optionname"]) for b in body for s in b["sigoption"]]
        while pending:
            failed, progress = [], False
            for app, opt in pending:
                r = S.post(local(g["href"]) + "?lean=1", headers=PATCH_H, verify=False, timeout=(8, 250), json={
                    "maxapps": [{"app": app, "sigoption": [{"optionname": opt, "authorized": True}]}]})
                if r.status_code < 300:
                    progress = True
                else:
                    failed.append((app, opt, err(r)))
            if not failed:
                break
            if not progress:
                for app, opt, why in failed:
                    print(f"    cannot grant {app}.{opt}: {why[:140]}")
                break
            pending = [(a, o) for a, o, _ in failed]
    return g


def user_of(person):
    r = S.get(f"{B}/api/os/mxapiperuser", headers=GET_H, verify=False, timeout=(8, 120),
                     params={"lean": 1, "oslc.where": f'personid="{person}"', "oslc.select": "*"})
    r.raise_for_status()
    m = r.json().get("member", [])
    if not m:
        return None, None
    users = as_list(m[0].get("maxuser"))
    return m[0], (users[0] if users else None)


def ensure_user(p, apply):
    person = p["person"]
    base = S.get(f"{B}/api/os/mxapiperson", headers=GET_H, verify=False, timeout=(8, 60),
                        params={"lean": 1, "oslc.where": f'personid="{person}"', "oslc.select": "personid"}).json().get("member", [])
    if not base:
        sys.exit(f"person {person} does not exist; run demo-data/load.py first")
    # mxapiperuser lists a person only once it has a user, but it addresses the same person row by the same key
    href = local(base[0]["href"]).replace("/mxapiperson/", "/mxapiperuser/")
    _, u = user_of(person)
    groups = [p["group"]] + p["extra"]
    if u is None:
        print(f"  user {person}: create (login {person.lower()}, default site {SITE})")
        if apply:
            r = S.post(href + "?lean=1", headers=PATCH_H, verify=False, timeout=(8, 120), json={"maxuser": [{
                "userid": person, "loginid": person.lower(), "defsite": SITE, "querywithsite": True, "type": "TYPE 1",
                "status": "ACTIVE"}]})
            if r.status_code >= 300:
                sys.exit(f"cannot create user {person}: {r.status_code} {err(r)}")
    else:
        print(f"  user {person}: exists")
    if not apply and u is None:
        print(f"  user {person}: would join {', '.join(groups)}")
        return
    _, u = user_of(person)
    have = {x["groupname"] for x in as_list(u.get("groupuser"))}
    for gname in groups:
        if gname in have:
            continue
        print(f"  user {person}: add to {gname}")
        if apply:
            r = S.post(href + "?lean=1", headers=PATCH_H, verify=False, timeout=(8, 120),
                              json={"maxuser": [{"userid": person, "groupuser": [{"groupname": gname}]}]})
            if r.status_code >= 300:
                print(f"    FAILED: {err(r)}")


SCRIPT = '''from psdi.server import MXServer
ui = request.getUserInfo(); mxs = MXServer.getMXServer()
who = request.getQueryParam("userid"); checks = request.getQueryParam("checks").split(",")
pu = mxs.getUserInfo(who); prof = mxs.lookup("SECURITY").getProfile(pu)
out = []
for c in checks:
    app, opt = c.split(".")
    try:
        ok = prof.hasAppOption(app, opt)
    except Exception, e:
        ok = False
    out.append('"%s":%s' % (c, "true" if ok else "false"))
responseBody = "{" + ",".join(out) + "}"
'''


def verify():
    name = "RR_TMPVERIFY"
    r = S.post(f"{B}/api/os/mxapiautoscript?lean=1", headers=POST_H, verify=False, timeout=(8, 60), json={
        "autoscript": name, "description": "temporary: check user privileges", "scriptlanguage": "python", "source": SCRIPT,
        "loglevel": "ERROR", "active": True, "version": "1.0"})
    if r.status_code not in (201, 204):
        sys.exit(f"cannot deploy the check script: {r.status_code} {err(r)}")
    probes = ["WOTRACK.READ", "WOTRACK.INSERT", "WOTRACK.SAVE", "WOTRACK.APPR", "WOTRACK.WSCH", "WOTRACK.COMP", "WOTRACK.CLOSE",
              "INCIDENT.SAVE", "INCIDENT.STATUS", "INCIDENT.CREATEWO", "PLUSGPTW.STATUS", "PLUSGPTW.INSERT",
              "TECHMOBILE.MOBILE", "JOBPLAN.SAVE", "PM.SAVE", "STRATEGIZE.READ", "ASSET.SAVE", "ASSET.READ", "PLUSGHAZ.READ"]
    try:
        print(f"{'':<28}" + "".join(f"{p['person']:<9}" for p in PERSONAS))
        res = {}
        for p in PERSONAS:
            rr = S.get(f"{B}/api/script/{name}", headers=GET_H, verify=False, timeout=(8, 60),
                              params={"userid": p["person"], "checks": ",".join(probes)})
            res[p["person"]] = rr.json() if rr.ok else {}
            if not rr.ok:
                print(p["person"], "check failed:", rr.status_code, rr.text[:1200])
        for c in probes:
            print(f"{c:<28}" + "".join(f"{'yes' if res[p['person']].get(c) else '-':<9}" for p in PERSONAS))
    finally:
        h = S.get(f"{B}/api/os/mxapiautoscript", headers=GET_H, verify=False, timeout=(8, 60),
                         params={"lean": 1, "oslc.where": f'autoscript="{name}"', "oslc.select": "autoscript"}).json().get("member", [])
        for x in h:
            S.post(local(x["href"]) + "?lean=1", headers=DEL_H, verify=False, timeout=(8, 60))


def remove():
    for p in PERSONAS:
        _, u = user_of(p["person"])
        if u is not None:
            r = S.post(local(u["localref"]) + "?lean=1", headers=DEL_H, verify=False, timeout=(8, 60))
            print(f"user {p['person']}: delete -> {r.status_code} {'' if r.ok else err(r)}")
    for p in PERSONAS:
        g = get_group(p["group"])
        if g is not None:
            r = S.post(local(g["href"]) + "?lean=1", headers=DEL_H, verify=False, timeout=(8, 60))
            print(f"group {p['group']}: delete -> {r.status_code} {'' if r.ok else err(r)}")


def mas_core():
    """(api url, bearer token) for MAS Core, using the MAS superuser from the cluster secret (never printed)."""
    host = E.get("MAS_API_URL") or "https://api." + B.split("//")[1].split("/")[0].split(".", 2)[2]
    ns = E.get("MAS_CORE_NAMESPACE", "mas-masdemo-core")

    def secret(key):
        out = subprocess.run(["kubectl", "get", "secret", "masdemo-credentials-superuser", "-n", ns, "-o",
                              "jsonpath={.data." + key + "}"], capture_output=True, text=True)
        if out.returncode or not out.stdout:
            sys.exit(f"cannot read the MAS superuser secret (kubectl login expired?): {out.stderr.strip()}")
        return base64.b64decode(out.stdout).decode()

    r = S.get(host + "/v1/authenticate", auth=(secret("username"), secret("password")), verify=False, timeout=(8, 30))
    if not r.ok:
        sys.exit(f"MAS Core authenticate failed: {r.status_code}")
    return host, r.json()["token"]


def passwords():
    """Set the same demo password on every persona, in MAS Core (that is where a local MAS user's password lives)."""
    pw = E.get("PERSONA_PASSWORD")
    if not pw:
        pw = "Rail" + secrets.token_urlsafe(9) + "#9a"
        with open(ROOT / "maximo.env", "a") as f:
            f.write(f"\n# demo password for the persona users (users/create_personas.py --passwords)\nPERSONA_PASSWORD={pw}\n")
        print("generated a password and stored it as PERSONA_PASSWORD in maximo.env (gitignored)")
    host, tok = mas_core()
    for p in PERSONAS:
        uid = p["person"].lower()
        h = {"Authorization": f"Bearer {tok}"}
        # a user created in Manage has no local login identity in MAS Core yet: link it (sets the password), else reset it
        u = S.get(f"{host}/v3/users/{uid}", headers=h, verify=False, timeout=(8, 60)).json()
        if "_local" in u.get("identities", {}):
            r = S.post(f"{host}/v3/users/{uid}/password", headers=h, json={"token": pw},
                       params={"emailPassword": "false"}, verify=False, timeout=(8, 60))
            what = "reset password"
        else:
            r = S.put(f"{host}/v3/users/{uid}/idps/local", headers=h, json={"token": pw, "forceTokenChange": False},
                      params={"emailPassword": "false"}, verify=False, timeout=(8, 60))
            what = "link local login + set password"
        print(f"{p['person']}: {what} -> {r.status_code} {'' if r.ok else r.text[:300]}")
    print("Password is in maximo.env as PERSONA_PASSWORD. Sign in at the Manage URL with the lowercase userid.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--passwords", action="store_true")
    a = ap.parse_args()
    if a.passwords:
        return passwords()
    if a.remove:
        return remove()
    if a.verify:
        return verify()
    print("APPLY" if a.apply else "DRY RUN (add --apply to make the changes)")
    for p in PERSONAS:
        print(f"\n{p['name']} ({p['person']}) - {p['role']}\n  {p['story']}")
        ensure_group(p, a.apply)
        ensure_user(p, a.apply)
    if a.apply:
        print("\nDone. Run with --verify to see what each user can do.")


if __name__ == "__main__":
    main()
