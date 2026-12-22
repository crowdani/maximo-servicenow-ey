#!/usr/bin/env python3
"""Threshold alert -> weather-based prediction -> Maximo event.

  1. Read the stress-free limit from the asset in Maximo (asset spec RRMAXTEMP on TS-1142).
  2. Read the latest TRACK-01 temperature from Monitor (Db2).
  3. If the reading is above the limit: run predict/build_model.py with that limit
     (weather forecast vs rail heat), then call RR_HEATRISK to put the result on the open event.
  4. If it is at or below the limit: do nothing.

Dry run by default (RR_HEATRISK dryrun=1). Use --apply to write the worklog / event.
Use --force to run the prediction even when the reading is under the limit (demo rehearsal).
Requires: kubectl logged in, maximo.env.
"""
import argparse
import json
import subprocess
import os
import sys
from pathlib import Path

import requests

HERE = Path(__file__).parent
ASSET, SITE, ATTR = os.environ.get("RR_ASSET", "TS-1142"), "WALES", "RRMAXTEMP"   # RR_ASSET=9001040992 for the NWR track demo
sys.path.insert(0, str(HERE))
from push_meter import latest_temperature, load_env  # noqa: E402


def asset_limit(env, headers):
    base = env["MAXIMO_BASE_URL"] + "/api/os/mxapiasset"
    r = requests.get(base, headers=headers, verify=False, timeout=60, params={
        "lean": 1, "oslc.where": f'assetnum="{ASSET}" and siteid="{SITE}"', "oslc.select": "assetnum"})
    r.raise_for_status()
    href = r.json()["member"][0]["href"].replace("http://localhost/maximo", env["MAXIMO_BASE_URL"])
    r = requests.get(href + "/assetspecclass", headers=headers, verify=False, timeout=60, params={
        "lean": 1, "oslc.select": "assetattrid,numvalue", "oslc.where": f'assetattrid="{ATTR}"'})
    r.raise_for_status()
    rows = [m for m in r.json().get("member", []) if m.get("numvalue") is not None]
    if not rows:
        sys.exit(f"{ASSET} has no {ATTR} value in Maximo - set the threshold on the asset first.")
    return float(rows[0]["numvalue"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write the worklog / event (default: dry run)")
    ap.add_argument("--force", action="store_true", help="run the prediction even if the reading is under the limit")
    ap.add_argument("--as-of", default="2026-12-08T12:00:00Z")
    args = ap.parse_args()

    env = load_env(str(HERE / "maximo.env"))
    headers = {"apikey": env["MAXIMO_APIKEY"], "Accept": "application/json"}

    limit = asset_limit(env, headers)
    value, when = latest_temperature()
    print(f"Limit on asset {ASSET} ({ATTR}): {limit} C")
    print(f"Latest TRACK-01 reading: {value} C at {when}")
    if value <= limit and not args.force:
        print("At or below the limit - no alert, no prediction.")
        return
    print("ALERT: reading is above the limit" if value > limit else "FORCED run (reading is under the limit)")

    subprocess.run([sys.executable, str(HERE / "predict" / "build_model.py"), "--limit", str(limit),
                    "--as-of", args.as_of], check=True, stdout=subprocess.DEVNULL)
    s = json.loads((HERE / "predict" / "out" / "summary.json").read_text())
    print(f"Prediction: peak {s['peak_pred_c']} C on {s['peak_date']}, "
          f"P(exceed {limit}) = {s['peak_p_exceed']}, ~{s['hours_to_peak']} h away")

    q = {"assetnum": ASSET, "siteid": SITE, "peak": s["peak_pred_c"], "prob": s["peak_p_exceed"],
         "limit": limit, "trigger": value, "hours": s["hours_to_peak"], "peakdate": s["peak_date"],
         "model": "ridge-v1", "dryrun": 0 if args.apply else 1}
    r = requests.get(env["MAXIMO_BASE_URL"] + "/api/script/RR_HEATRISK", params=q, headers=headers,
                     verify=False, timeout=120)
    print("RR_HEATRISK:", r.status_code, r.text[:600])
    r.raise_for_status()


if __name__ == "__main__":
    requests.packages.urllib3.disable_warnings()
    main()
