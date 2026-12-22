#!/usr/bin/env python3
"""Run a list of code cells as a one-off notebook job in the Watson Studio project bound to Predict
and print its log. Used for probing and for the Predict registration step.

  python3 predict/ws_run.py <cells.py> [--name NAME] [--env K=V ...]

<cells.py> holds cells separated by lines containing only '# %%'.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from deploy_notebook import CPD, ENV_ID, PROJECT, code, secret  # noqa: E402


def token():
    r = requests.post(CPD + "/icp4d-api/v1/authorize", json={"username": secret("username"), "password": secret("password")},
                      verify=False, timeout=60)
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["token"]}


def upsert_notebook(h, name, cells):
    P = {"project_id": PROJECT}
    s = requests.post(CPD + "/v2/asset_types/notebook/search", params=P, headers=h, verify=False, timeout=60,
                      json={"query": f'asset.name:"{name}"', "limit": 5}).json()
    found = [x["metadata"]["asset_id"] for x in s.get("results", []) if x["metadata"]["name"] == name]
    if found:
        nb_id = found[0]
    else:
        c = requests.post(CPD + "/v2/assets", params=P, headers=h, verify=False, timeout=60, json={
            "metadata": {"name": name, "asset_type": "notebook", "origin_country": "us", "asset_category": "USER"},
            "entity": {"notebook": {"kernel": {"name": "python3", "language": "python", "display_name": "Python 3.12"},
                                    "originates_from": {"type": "blank"}}}})
        c.raise_for_status()
        nb_id = c.json()["metadata"]["asset_id"]
    nb = {"cells": [code(c) for c in cells], "nbformat": 4, "nbformat_minor": 5,
          "metadata": {"kernelspec": {"display_name": "Python 3.12", "language": "python", "name": "python3"}}}
    old = requests.get(f"{CPD}/v2/assets/{nb_id}", params=P, headers=h, verify=False, timeout=60).json().get("attachments", [])
    for o in old:  # each upload would otherwise add an attachment and the notebook keeps reading the first
        requests.delete(f"{CPD}/v2/assets/{nb_id}/attachments/{o['id']}", params=P, headers=h, verify=False, timeout=60)
    a = requests.post(f"{CPD}/v2/assets/{nb_id}/attachments", params=P, headers=h, verify=False, timeout=60,
                      json={"asset_type": "notebook", "name": f"attachment for notebook {nb_id}", "mime": "application/json"})
    a.raise_for_status()
    att = a.json()
    up = requests.put(CPD + att["url1"], verify=False, timeout=120, headers=h,
                      files={"file": (name + ".ipynb", json.dumps(nb).encode(), "application/json")})
    up.raise_for_status()
    requests.post(f"{CPD}/v2/assets/{nb_id}/attachments/{att['attachment_id']}/complete", params=P, headers=h,
                  verify=False, timeout=60).raise_for_status()
    requests.post(f"{CPD}/v2/notebooks/{nb_id}/versions", params=P, headers=h, verify=False, timeout=60,
                  json={"name": time.strftime("v%Y%m%d-%H%M%S")}).raise_for_status()
    return nb_id


def run(h, name, cells, env_vars, wait=1500):
    P = {"project_id": PROJECT}
    nb_id = upsert_notebook(h, name, cells)
    jl = requests.get(CPD + "/v2/jobs", params=P, headers=h, verify=False, timeout=60).json().get("results", [])
    job = next((j for j in jl if j["metadata"]["name"] == name + " (job)"), None)
    if job is not None:  # a job pins the notebook version it was created with, so recreate it
        requests.delete(f"{CPD}/v2/jobs/{job['metadata']['asset_id']}", params=P, headers=h, verify=False, timeout=60)
        job = None
    if job is None:
        jc = requests.post(CPD + "/v2/jobs", params=P, headers=h, verify=False, timeout=60, json={"job": {
            "name": name + " (job)", "asset_ref": nb_id, "configuration": {"env_id": ENV_ID, "env_variables": env_vars}}})
        jc.raise_for_status()
        job_id = jc.json()["metadata"]["asset_id"]
    else:
        job_id = job["metadata"]["asset_id"]
    rr = requests.post(f"{CPD}/v2/jobs/{job_id}/runs", params=P, headers=h, verify=False, timeout=60,
                       json={"job_run": {"configuration": {"env_variables": env_vars}}})
    rr.raise_for_status()
    run_id = rr.json()["metadata"]["asset_id"]
    t0 = time.time()
    state = ""
    while time.time() - t0 < wait:
        time.sleep(10)
        st = requests.get(f"{CPD}/v2/jobs/{job_id}/runs/{run_id}", params=P, headers=h, verify=False, timeout=60).json()
        state = st["entity"]["job_run"]["state"]
        if state in ("Completed", "Failed", "Canceled"):
            break
    lg = requests.get(f"{CPD}/v2/jobs/{job_id}/runs/{run_id}/logs", params={**P, "limit": 2000}, headers=h,
                      verify=False, timeout=60).json()
    lines = lg.get("results", []) if isinstance(lg, dict) else lg
    return state, "\n".join(lines) if isinstance(lines, list) else str(lines), job_id, run_id


if __name__ == "__main__":
    requests.packages.urllib3.disable_warnings()
    ap = argparse.ArgumentParser()
    ap.add_argument("cells")
    ap.add_argument("--name", default="RR - scratch")
    ap.add_argument("--env", nargs="*", default=[])
    a = ap.parse_args()
    cells = [c.strip("\n") for c in Path(a.cells).read_text().split("\n# %%\n") if c.strip()]
    state, log, _, _ = run(token(), a.name, cells, a.env)
    print("state:", state)
    print(log)
