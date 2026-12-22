#!/usr/bin/env python3
"""Register / update the Resilient Railway scripts in Maximo (mxapiautoscript).

  python3 maximo-scripts/deploy.py            # RR_HEATRISK (library, REST) + RR_HEATTRIG (MEASUREMENT launch point)
Then dry-runs RR_HEATRISK. Reads maximo.env. Needs an API key that can write MXAPIAUTOSCRIPT.
"""
import sys
import urllib.parse
from pathlib import Path

import requests

HERE = Path(__file__).parent

SCRIPTS = [
    {"autoscript": "RR_HEATRISK", "file": "RR_HEATRISK.py",
     "description": "Resilient Railway: add rail-temperature prediction to the open heat event"},
    {"autoscript": "RR_HEATWO", "file": "RR_HEATWO.py",
     "description": "Resilient Railway: create the initial heat-risk work order with its safety plan"},
    {"autoscript": "RR_SAFETYLINK", "file": "RR_SAFETYLINK.py",
     "description": "Resilient Railway: link a hazard to an asset or location"},
    {"autoscript": "RR_SAFETYPACK", "file": "RR_SAFETYPACK.py",
     "description": "Resilient Railway: worker safety pack (asset, location, hazards, permits, work orders) as JSON"},
    {"autoscript": "RR_HEATFEED", "file": "RR_HEATFEED.py",
     "description": "Resilient Railway: heat trend, alerts and tracks as JSON for the in-Maximo dashboard"},
    {"autoscript": "RR_HEATTRIG", "file": "RR_HEATTRIG.py",
     "description": "Resilient Railway: RAILTEMP reading above asset limit RRMAXTEMP -> attach prediction to heat event",
     "scriptlaunchpoint": [{"launchpointname": "RR_MEAS_SAVE", "launchpointtype": "OBJECT", "objectname": "MEASUREMENT",
                            "add": True, "update": False, "delete": False, "objectevent": 6, "eventtype": "4",
                            "evcontext": "0", "active": True}]},
    {"autoscript": "RR_TRACKSETUP", "file": "RR_TRACKSETUP.py",
     "description": "Resilient Railway demo data: track hazards, work zone, features and relationships (called by demo-data/load.py)"},
]


def env():
    e = {}
    for line in open(HERE.parent / "maximo.env"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            e[k] = v.strip().strip("'\"")
    return e


def deploy(e, h, spec):
    name = spec["autoscript"]
    os_url = e["MAXIMO_BASE_URL"] + "/api/os/mxapiautoscript"
    r = requests.get(os_url, headers=h, verify=False, timeout=60, params={
        "lean": 1, "oslc.where": f'autoscript="{name}"', "oslc.select": "autoscript,active,status,scriptlaunchpoint"})
    r.raise_for_status()
    found = r.json().get("member", [])
    body = {"autoscript": name, "description": spec["description"], "scriptlanguage": "python",
            "source": (HERE / spec["file"]).read_text(), "loglevel": "INFO", "active": True, "version": "1.0"}
    if "scriptlaunchpoint" in spec and not (found and found[0].get("scriptlaunchpoint")):
        body["scriptlaunchpoint"] = spec["scriptlaunchpoint"]
    if found:
        href = found[0]["href"].replace("http://localhost/maximo", e["MAXIMO_BASE_URL"])
        r = requests.post(href + "?lean=1", headers={**h, "x-method-override": "PATCH", "patchtype": "MERGE"},
                          json=body, verify=False, timeout=60)
    else:
        r = requests.post(os_url + "?lean=1", headers=h, json=body, verify=False, timeout=60)
    print(name, "deploy:", r.status_code, r.text[:400])
    r.raise_for_status()


def main():
    e = env()
    h = {"apikey": e["MAXIMO_APIKEY"], "Accept": "application/json", "Content-Type": "application/json"}
    for spec in SCRIPTS:
        deploy(e, h, spec)
    q = {"assetnum": "TS-1142", "siteid": "WALES", "peak": "49.4", "prob": "0.85", "limit": "48",
         "hours": "50", "peakdate": "2026-12-10", "model": "ridge-v1", "dryrun": "1"}
    t = requests.get(f"{e['MAXIMO_BASE_URL']}/api/script/RR_HEATRISK?" + urllib.parse.urlencode(q),
                     headers={"apikey": e["MAXIMO_APIKEY"]}, verify=False, timeout=60)
    print("RR_HEATRISK dry-run:", t.status_code, t.text[:500])
    sys.exit(0 if t.ok else 1)


if __name__ == "__main__":
    requests.packages.urllib3.disable_warnings()
    main()
