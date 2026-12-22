#!/usr/bin/env python3
"""Store the latest model result on the track asset (spec RRPREDICTION = "peak|prob|peakdate|hours|model").
RR_HEATTRIG reads it when a RAILTEMP reading goes above RRMAXTEMP.

  python3 predict/publish_prediction.py [summary.json]
The Watson Studio notebook (predict/deploy_notebook.py) does the same from inside Predict's project.
"""
import json
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).parent.parent
ASSET_HREF = "/api/os/mxapiasset/_VFMtMTE0Mi9XQUxFUw--"   # TS-1142 / WALES


def env():
    e = {}
    for line in open(ROOT / "maximo.env"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            e[k] = v.strip().strip("'\"")
    return e


def main():
    e = env()
    s = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "predict/out/summary.json").read_text())
    value = "|".join(str(x) for x in (s["peak_pred_c"], s["peak_p_exceed"], s["peak_date"], s["hours_to_peak"], "ridge-v1"))
    h = {"apikey": e["MAXIMO_APIKEY"], "Content-Type": "application/json", "x-method-override": "PATCH", "patchtype": "MERGE"}
    base = e["MAXIMO_BASE_URL"] + ASSET_HREF
    g = requests.get(base + "/assetspecclass", headers={"apikey": e["MAXIMO_APIKEY"]}, verify=False, timeout=60,
                     params={"lean": 1, "oslc.where": 'assetattrid="RRPREDICTION"', "oslc.select": "assetspecid"})
    g.raise_for_status()
    sid = g.json()["member"][0]["assetspecid"]
    r = requests.post(base + "?lean=1", headers=h, verify=False, timeout=60, json={"assetspec": [{
        "assetattrid": "RRPREDICTION", "assetspecid": sid, "linearassetspecid": 0, "classstructureid": "2338", "alnvalue": value}]})
    print("RRPREDICTION =", value, "->", r.status_code, r.text[:200])
    r.raise_for_status()


if __name__ == "__main__":
    requests.packages.urllib3.disable_warnings()
    main()
