#!/usr/bin/env python3
"""Publish the rail heat-risk prediction as a notebook + job in the Watson Studio project bound to MAS Predict.

  python3 predict/deploy_notebook.py             # create/refresh the notebook and job (no run)
  python3 predict/deploy_notebook.py --run       # ... and start a run (dry run: nothing published)
  python3 predict/deploy_notebook.py --run --apply   # ... run and publish RRPREDICTION to Maximo

The notebook runs inside Cloud Pak for Data (project 'maximo', the PredictWorkspace's watsonstudio.projectid):
  1. limit  <- Maximo asset spec RRMAXTEMP on TS-1142
  2. reading <- Monitor KPI output temperature_Minute_Maximum for TRACK-01
  3. weather-vs-heat model (predict/build_model.py, embedded) -> result stored on the asset as RRPREDICTION.
     The Maximo script RR_HEATTRIG puts it on the event when a RAILTEMP reading goes above the limit.
Credentials are passed as job environment variables read from maximo.env / monitor.env - never written into the notebook.
Needs: kubectl logged in (to read the Watson Studio credential secret used by Predict).
"""
import argparse
import base64
import json
import subprocess
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).parent
ROOT = HERE.parent
CPD = "https://cpd-ibm-cpd.apps.itz-s7l1pw.infra01-lb.fra02.techzone.ibm.com"
PROJECT = "48ca1069-8d04-4b5c-9f74-28fe143b268e"          # Watson Studio project 'maximo'
ENV_ID = f"rt251py-{PROJECT}"                              # Runtime 25.1 on Python
NB_NAME = "RR - Rail heat risk prediction"
JOB_NAME = "RR - Rail heat risk prediction (job)"
DEVICE_TYPE = "2464e7ef-05f7-4b50-bfdf-80e654878cd7"


def envfile(name):
    e = {}
    for line in open(ROOT / name):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            e[k] = v.strip().strip("'\"")
    return e


def secret(key):
    out = subprocess.run(["kubectl", "get", "secret", "masdemo-usersupplied-watsonstudio-creds-system", "-n",
                          "mas-masdemo-core", "-o", f"jsonpath={{.data.{key}}}"], capture_output=True, text=True, check=True)
    return base64.b64decode(out.stdout).decode()


def code(src):
    lines = src.strip("\n").split("\n")
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": [l + "\n" for l in lines[:-1]] + [lines[-1]]}


def md(src):
    return {"cell_type": "markdown", "metadata": {}, "source": src}


def build_notebook():
    model_src = (HERE / "build_model.py").read_text()
    cells = [
        md("# Rail heat risk - TS-1142\nThreshold alert -> weather forecast vs rail heat model -> Maximo event.\n\n"
           "Limit comes from the asset (`RRMAXTEMP`), the reading from Monitor (`TRACK-01`). "
           "History and weather are generated demo data."),
        code('''import os, sys, json, subprocess, requests
requests.packages.urllib3.disable_warnings()
need = ["MAXIMO_BASE_URL", "MAXIMO_APIKEY", "MONITOR_API_HOST", "MONITOR_API_KEY", "MONITOR_API_TOKEN"]
missing = [k for k in need if not os.environ.get(k)]
assert not missing, "set these job environment variables: %s" % missing
APPLY = os.environ.get("APPLY", "0") == "1"
FORCE = os.environ.get("FORCE", "0") == "1"
ASSET, SITE, DEVICE = "TS-1142", "WALES", "TRACK-01"
MX = os.environ["MAXIMO_BASE_URL"]; MXH = {"apikey": os.environ["MAXIMO_APIKEY"], "Accept": "application/json"}
MON = "https://" + os.environ["MONITOR_API_HOST"] + "/api/v2/datalake/data/deviceTypes/" + os.environ["DEVICE_TYPE"]
MONH = {"X-api-key": os.environ["MONITOR_API_KEY"], "X-api-token": os.environ["MONITOR_API_TOKEN"], "tenantId": "masdemo"}
print("apply:", APPLY, "force:", FORCE)'''),
        md("## 1. Limit from the asset (Maximo)"),
        code('''r = requests.get(MX + "/api/os/mxapiasset", headers=MXH, verify=False, timeout=60, params={
    "lean": 1, "oslc.where": 'assetnum="%s" and siteid="%s"' % (ASSET, SITE), "oslc.select": "assetnum"})
r.raise_for_status()
href = r.json()["member"][0]["href"].replace("http://localhost/maximo", MX)
r = requests.get(href + "/assetspecclass", headers=MXH, verify=False, timeout=60, params={
    "lean": 1, "oslc.select": "assetattrid,numvalue", "oslc.where": 'assetattrid="RRMAXTEMP"'})
r.raise_for_status()
vals = [m["numvalue"] for m in r.json().get("member", []) if m.get("numvalue") is not None]
assert vals, "RRMAXTEMP not set on %s" % ASSET
LIMIT = float(vals[0])
print("limit on asset %s: %s C" % (ASSET, LIMIT))'''),
        md("## 2. Latest reading from Monitor"),
        code('''r = requests.get(MON + "/functionResults", headers=MONH, verify=False, timeout=60,
                 params={"dataItemName": "temperature_Minute_Maximum", "deviceId": DEVICE})
r.raise_for_status()
rows = sorted(r.json(), key=lambda x: x["timestamp"])
last = rows[-1]
READING = float(last["temperature_Minute_Maximum"])
import datetime
print("latest %s reading: %s C at %s" % (DEVICE, READING, datetime.datetime.utcfromtimestamp(last["timestamp"] / 1000)))
ALERT = READING > LIMIT
print("ALERT: above limit" if ALERT else "within limit")'''),
        md("## 3. Prediction (weather forecast vs rail heat)"),
        code("MODEL_SRC = " + json.dumps(model_src) + '''
os.makedirs("/tmp/rr", exist_ok=True)
open("/tmp/rr/build_model.py", "w").write(MODEL_SRC)
summary = None
if True:   # the forecast does not depend on the current reading: always refresh the prediction
    p = subprocess.run([sys.executable, "/tmp/rr/build_model.py", "--limit", str(LIMIT)], capture_output=True, text=True)
    print(p.stdout[-1500:] if p.returncode == 0 else p.stderr[-2000:])
    p.check_returncode()
    summary = json.load(open("/tmp/rr/out/summary.json"))
    print("peak %.1f C on %s, P(exceed %.1f) = %.3f, ~%s h away" % (
        summary["peak_pred_c"], summary["peak_date"], LIMIT, summary["peak_p_exceed"], summary["hours_to_peak"]))
'''),
        md("## 4. Publish to the asset (Maximo)\nStores the result in asset spec `RRPREDICTION`. The Maximo script RR_HEATTRIG "
           "reads it when a RAILTEMP reading goes above RRMAXTEMP and puts it on the open heat event."),
        code('''value = "|".join(str(x) for x in (summary["peak_pred_c"], summary["peak_p_exceed"], summary["peak_date"],
                                          summary["hours_to_peak"], "ridge-v1"))
print("RRPREDICTION =", value)
if APPLY:
    r = requests.get(MX + "/api/os/mxapiasset", headers=MXH, verify=False, timeout=60, params={
        "lean": 1, "oslc.where": 'assetnum="%s" and siteid="%s"' % (ASSET, SITE), "oslc.select": "assetnum"})
    r.raise_for_status()
    href = r.json()["member"][0]["href"].replace("http://localhost/maximo", MX)
    g = requests.get(href + "/assetspecclass", headers=MXH, verify=False, timeout=60, params={
        "lean": 1, "oslc.where": 'assetattrid="RRPREDICTION"', "oslc.select": "assetspecid"})
    g.raise_for_status()
    sid = g.json()["member"][0]["assetspecid"]
    h = dict(MXH); h.update({"Content-Type": "application/json", "x-method-override": "PATCH", "patchtype": "MERGE"})
    r = requests.post(href + "?lean=1", headers=h, verify=False, timeout=60, json={"assetspec": [{
        "assetattrid": "RRPREDICTION", "assetspecid": sid, "linearassetspecid": 0, "classstructureid": "2338", "alnvalue": value}]})
    print("published:", r.status_code, r.text[:300])
    r.raise_for_status()
else:
    print("dry run - not published (set APPLY=1)")'''),
    ]
    return {"cells": cells, "nbformat": 4, "nbformat_minor": 5,
            "metadata": {"kernelspec": {"display_name": "Python 3.12", "language": "python", "name": "python3"}}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--apply", action="store_true", help="the run writes to Maximo (default: dry run)")
    ap.add_argument("--force", action="store_true", help="run the prediction even if the reading is under the limit")
    args = ap.parse_args()
    requests.packages.urllib3.disable_warnings()

    r = requests.post(CPD + "/icp4d-api/v1/authorize", json={"username": secret("username"), "password": secret("password")},
                      verify=False, timeout=60)
    r.raise_for_status()
    h = {"Authorization": "Bearer " + r.json()["token"]}
    P = {"project_id": PROJECT}

    # --- notebook asset (create once, then replace the attachment) ---
    s = requests.post(CPD + "/v2/asset_types/notebook/search", params=P, headers=h, verify=False, timeout=60,
                      json={"query": f'asset.name:"{NB_NAME}"', "limit": 5})
    s.raise_for_status()
    found = [x["metadata"]["asset_id"] for x in s.json().get("results", []) if x["metadata"]["name"] == NB_NAME]
    if found:
        nb_id = found[0]
        print("notebook exists:", nb_id)
    else:
        c = requests.post(CPD + "/v2/assets", params=P, headers=h, verify=False, timeout=60, json={
            "metadata": {"name": NB_NAME, "asset_type": "notebook", "origin_country": "us", "asset_category": "USER",
                         "description": "Alert on asset threshold -> weather vs heat prediction -> Maximo event"},
            "entity": {"notebook": {"kernel": {"name": "python3", "language": "python", "display_name": "Python 3.12"},
                                    "originates_from": {"type": "blank"}}}})
        print("create notebook:", c.status_code, c.text[:300])
        c.raise_for_status()
        nb_id = c.json()["metadata"]["asset_id"]
    nb_json = json.dumps(build_notebook())
    old = requests.get(f"{CPD}/v2/assets/{nb_id}", params=P, headers=h, verify=False, timeout=60).json().get("attachments", [])
    for o in old:  # each upload would otherwise add an attachment and the notebook keeps reading the first
        requests.delete(f"{CPD}/v2/assets/{nb_id}/attachments/{o['id']}", params=P, headers=h, verify=False, timeout=60)
    a = requests.post(f"{CPD}/v2/assets/{nb_id}/attachments", params=P, headers=h, verify=False, timeout=60,
                      json={"asset_type": "notebook", "name": f"attachment for notebook {nb_id}", "mime": "application/json"})
    print("create attachment:", a.status_code, a.text[:300])
    a.raise_for_status()
    att = a.json()
    url = att["url1"]
    up = requests.put(CPD + url if url.startswith("/") else url, verify=False, timeout=120, headers=h,
                      files={"file": (NB_NAME + ".ipynb", nb_json.encode(), "application/json")})
    print("upload:", up.status_code, up.text[:200])
    up.raise_for_status()
    cm = requests.post(f"{CPD}/v2/assets/{nb_id}/attachments/{att['attachment_id']}/complete", params=P, headers=h,
                       verify=False, timeout=60)
    print("complete:", cm.status_code, cm.text[:200])
    cm.raise_for_status()

    vr = requests.post(f"{CPD}/v2/notebooks/{nb_id}/versions", params=P, headers=h, verify=False, timeout=60,
                       json={"name": time.strftime("v%Y%m%d-%H%M%S")})
    print("notebook version:", vr.status_code)
    vr.raise_for_status()

    # --- job ---
    mx, mon = envfile("maximo.env"), envfile("monitor.env")
    env_vars = [f"MAXIMO_BASE_URL={mx['MAXIMO_BASE_URL']}", f"MAXIMO_APIKEY={mx['MAXIMO_APIKEY']}",
                f"MONITOR_API_HOST={mon['MONITOR_API_HOST']}", f"MONITOR_API_KEY={mon['MONITOR_API_KEY']}",
                f"MONITOR_API_TOKEN={mon['MONITOR_API_TOKEN']}", f"DEVICE_TYPE={DEVICE_TYPE}"]
    jl = requests.get(CPD + "/v2/jobs", params=P, headers=h, verify=False, timeout=60).json().get("results", [])
    job = next((j for j in jl if j["metadata"]["name"] == JOB_NAME), None)
    if job is None:
        jc = requests.post(CPD + "/v2/jobs", params=P, headers=h, verify=False, timeout=60, json={"job": {
            "name": JOB_NAME, "description": "Rail heat risk prediction", "asset_ref": nb_id,
            "configuration": {"env_id": ENV_ID, "env_variables": env_vars}}})
        print("create job:", jc.status_code, jc.text[:400])
        jc.raise_for_status()
        job_id = jc.json()["metadata"]["asset_id"]
    else:
        job_id = job["metadata"]["asset_id"]
        print("job exists:", job_id)
    print("notebook", nb_id, "job", job_id)
    if not args.run:
        return

    rv = env_vars + [f"APPLY={'1' if args.apply else '0'}", f"FORCE={'1' if args.force else '0'}"]
    rr = requests.post(f"{CPD}/v2/jobs/{job_id}/runs", params=P, headers=h, verify=False, timeout=60,
                       json={"job_run": {"configuration": {"env_variables": rv}}})
    print("start run:", rr.status_code, rr.text[:300])
    rr.raise_for_status()
    run_id = rr.json()["metadata"]["asset_id"]
    for _ in range(60):
        time.sleep(10)
        st = requests.get(f"{CPD}/v2/jobs/{job_id}/runs/{run_id}", params=P, headers=h, verify=False, timeout=60).json()
        state = st["entity"]["job_run"]["state"]
        print("state:", state)
        if state in ("Completed", "Failed", "Canceled"):
            print(json.dumps(st["entity"]["job_run"].get("job_run_error", {}) or "", indent=1)[:800])
            break
    print("run", run_id)


if __name__ == "__main__":
    main()
