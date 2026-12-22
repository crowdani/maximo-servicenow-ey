#!/usr/bin/env python3
"""Push the latest TRACK-01 temperature from Monitor (Db2) into Manage meter RAILTEMP.

Dry run by default. Use --apply to write the reading to Manage (MXAPIASSETMETER PATCH).
Requires: kubectl logged in to the cluster, maximo.env with MAXIMO_BASE_URL / MAXIMO_APIKEY.
"""
import argparse
import subprocess
import os
import sys

import requests

ASSET, SITE, ORG, METER = os.environ.get("RR_SENSOR", "TS-1142-S3"), "WALES", "NWRAIL", "RAILTEMP"   # RR_SENSOR=9001040992-S3 drives the NWR track demo
DEVICE, TABLE = "TRACK-01", "MASDEMO_MAM.IOT_TRACKTEMPSENSOR_1"


def load_env(path="maximo.env"):
    env = {}
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k] = v.strip().strip("'\"")
    return env


def latest_temperature():
    sql = (
        "select TEMPERATURE_2 || '|' || varchar_format(RCV_TIMESTAMP_UTC,'YYYY-MM-DD HH24:MI:SS') "
        f"from {TABLE} where DEVICEID='{DEVICE}' and TEMPERATURE_2 is not null "
        "order by RCV_TIMESTAMP_UTC desc fetch first 1 rows only"
    )
    cmd = [
        "kubectl", "exec", "-n", "db2u", "c-mas-masdemo-system-db2u-0", "-c", "db2u", "--",
        "su", "-", "db2inst1", "-c", f'db2 connect to BLUDB >/dev/null && db2 -x "{sql}"',
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=120).stdout.strip()
    if "|" not in out:
        sys.exit(f"No temperature row found for {DEVICE}. Output: {out!r}")
    value, ts = out.split("|", 1)
    return float(value), ts.strip().replace(" ", "T") + "+00:00"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write to Manage (default: dry run)")
    args = ap.parse_args()

    env = load_env()
    base = env["MAXIMO_BASE_URL"] + "/api/os"
    headers = {"apikey": env["MAXIMO_APIKEY"], "Accept": "application/json"}

    value, when = latest_temperature()
    print(f"Latest {DEVICE} temperature: {value} at {when}")

    r = requests.get(
        f"{base}/mxapiassetmeter",
        headers=headers,
        params={
            "lean": 1,
            "oslc.where": f'assetnum="{ASSET}" and siteid="{SITE}" and metername="{METER}"',
            "oslc.select": "lastreading,lastreadingdate",
        },
        verify=False,
        timeout=60,
    )
    r.raise_for_status()
    members = r.json().get("member", [])
    if not members:
        sys.exit(f"{METER} is not on asset {ASSET}")
    last = members[0].get("lastreadingdate", "")
    print(f"{ASSET}/{METER} current: {members[0].get('lastreading')} at {last}")
    if last and when <= last:
        sys.exit("Monitor reading is not newer than the meter's last reading; nothing to push.")

    payload = {
        "newreading": str(value),
        "newreadingdate": when,
        "lastreadinginspctr": "MONITOR",
    }
    href = members[0]["href"].replace("http://localhost/maximo", env["MAXIMO_BASE_URL"])
    if not args.apply:
        print("DRY RUN - would PATCH", href, payload)
        return
    r = requests.post(
        f"{href}?lean=1",
        headers={**headers, "x-method-override": "PATCH", "patchtype": "MERGE"},
        json=payload, verify=False, timeout=60,
    )
    print(r.status_code, r.text[:500])
    r.raise_for_status()


if __name__ == "__main__":
    requests.packages.urllib3.disable_warnings()
    main()
