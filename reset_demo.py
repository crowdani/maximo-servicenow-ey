#!/usr/bin/env python3
"""Put the heat-risk demo back to its starting state, so a live run shows something new.

  python3 reset_demo.py                          # show what would change (original TS-1142 demo)
  python3 reset_demo.py --apply                  # do it
  python3 reset_demo.py --asset 9001040992 9001000024 --apply   # reset one or more armed track assets
  python3 reset_demo.py --all --apply            # reset every asset in heat-devices.env

Resets (Maximo only, through the REST API; Monitor alerts through the Monitor API):
  1. deletes the worklogs on the heat event that start 'Predicted rail peak' (written by RR_HEATRISK)
  2. closes open SRs created from Monitor alerts ('Monitor alert' in the description) and clears the Monitor alerts
  3. cancels open 'Heat-risk response' work orders created by RR_HEATWO (so the next over-limit reading creates a new one)
  4. sets meter RAILTEMP on the sensor (<asset>-S3) to a low reading (default 30 C) - RR_HEATTRIG ignores readings under the limit
Leaves alone: RRMAXTEMP (the limit), RRPREDICTION (the stored prediction), the heat event itself, Monitor data, the other worklogs.
"""
import argparse
import os
import sys
import time
from pathlib import Path

import requests

import heat_devices

ROOT = Path(__file__).parent
TICKET, SENSOR, METER = os.environ.get("RR_EVENT", "EVT-2041"), os.environ.get("RR_SENSOR", "TS-1142-S3"), "RAILTEMP"   # RR_EVENT=1032 RR_SENSOR=9001040992-S3 for the NWR track demo
DEVICE_TYPE = "2464e7ef-05f7-4b50-bfdf-80e654878cd7"


def env(name="maximo.env"):
    e = {}
    for line in open(ROOT / name):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            e[k] = v.strip().strip("'\"")
    return e


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--low", type=float, default=30.0, help="meter reading to set (must be under the limit)")
    ap.add_argument("--asset", nargs="+", help="reset these track assets (default: the original TS-1142 demo)")
    ap.add_argument("--all", action="store_true", help="reset every asset in heat-devices.env")
    a = ap.parse_args()
    e = env()
    base = e["MAXIMO_BASE_URL"]
    h = {"apikey": e["MAXIMO_APIKEY"], "Accept": "application/json"}
    wh = {**h, "Content-Type": "application/json", "x-method-override": "PATCH", "patchtype": "MERGE"}
    devices = heat_devices.load()

    def fix(href):
        return href.replace("http://localhost/maximo", base)

    # what to reset: (asset or None, [event tickets], sensor, Monitor device)
    if a.all or a.asset:
        assets = sorted(devices) if a.all else a.asset
        targets = []
        for asset in assets:
            r = requests.get(base + "/api/os/mxapiincident", headers=h, verify=False, timeout=60, params={
                "lean": 1, "oslc.select": "ticketid", "oslc.where":
                f'assetnum="{asset}" and class="INCIDENT" and description="Heat%" and status!="CLOSED" and status!="CAN" and status!="RESOLVED"'})
            r.raise_for_status()
            targets.append((asset, [m["ticketid"] for m in r.json().get("member", [])], f"{asset}-S3", devices.get(asset, ("", ""))[0] or None))
    else:
        targets = [(None, [TICKET], SENSOR, "TRACK-01")]

    # SRs created by alert_to_sr.py
    r = requests.get(base + "/api/os/mxapisr", headers=h, verify=False, timeout=60, params={
        "lean": 1, "oslc.where": 'class="SR" and description="%Monitor alert%" and status!="CLOSED"',
        "oslc.select": "ticketid,description"})
    r.raise_for_status()
    srs = r.json().get("member", [])
    print(f"{len(srs)} open SR(s) from Monitor alerts")
    for m in srs:
        print("  ", m["ticketid"], m["description"][:70])
        if a.apply:
            c = requests.post(fix(m["href"]) + "?lean=1", headers=wh, verify=False, timeout=60, json={"status": "CLOSED"})
            print("   closed:", c.status_code)
            c.raise_for_status()

    mon = env("monitor.env")
    mh = {"X-api-key": mon["MONITOR_API_KEY"], "X-api-token": mon["MONITOR_API_TOKEN"], "tenantId": "masdemo",
          "mam_user_email": "crowdani@uk.ibm.com", "Content-Type": "application/json"}
    dl = f"https://{mon['MONITOR_API_HOST']}/api/v2/datalake"

    for asset, tickets, sensor, device in targets:
        print(f"\n=== {asset or sensor}")
        for ticket in tickets:
            r = requests.get(base + "/api/os/mxapiworklog", headers=h, verify=False, timeout=60, params={
                "lean": 1, "oslc.where": f'recordkey="{ticket}" and description="Predicted rail peak%"',
                "oslc.select": "worklogid,description"})
            r.raise_for_status()
            logs = r.json().get("member", [])
            print(f"{len(logs)} prediction worklog(s) on {ticket}")
            for m in logs:
                print("  ", m["worklogid"], m["description"][:70])
                if a.apply:
                    d = requests.delete(fix(m["href"]), headers=h, verify=False, timeout=60)
                    print("   deleted:", d.status_code)
                    d.raise_for_status()

        # work orders created by RR_HEATWO
        where = 'description="Heat-risk response%" and status in ["WAPPR","APPR","WSCH","WMATL","INPRG"]'
        if asset:
            where += f' and assetnum="{asset}"'
        r = requests.get(base + "/api/os/mxapiwodetail", headers=h, verify=False, timeout=60, params={
            "lean": 1, "oslc.where": where, "oslc.select": "wonum,status,description"})
        r.raise_for_status()
        wos = r.json().get("member", [])
        print(f"{len(wos)} open heat-risk response work order(s)")
        for m in wos:
            print("  ", m["wonum"], m["status"], m["description"][:60])
            if a.apply:
                c = requests.post(fix(m["href"]) + "?action=wsmethod:changeStatus",
                                  headers={**h, "Content-Type": "application/json", "x-method-override": "PATCH"},
                                  json={"status": "CAN", "memo": "demo reset"}, verify=False, timeout=60)
                print("   cancelled:", c.status_code)
                c.raise_for_status()

        # Monitor alerts on the device
        if device:
            q = requests.post(f"{dl}/deviceTypes/{DEVICE_TYPE}/devices/{device}/alerts/search", headers=mh,
                              json={}, verify=False, timeout=60)
            ids = [x["alertId"] for x in ([] if q.status_code == 204 or not q.text else q.json()) if x.get("name") == "rr_temp_over_limit"]
            print(f"{len(ids)} Monitor alert(s) rr_temp_over_limit on {device}")
            if a.apply and ids:
                d = requests.delete(f"{dl}/workspaces/bulk/alerts", headers=mh, json=[{"alertId": i} for i in ids], verify=False, timeout=60)
                print("   deleted:", d.status_code, d.text[:200])
        else:
            print(f"no Monitor device recorded for {asset}: Monitor alerts not cleared")

        r = requests.get(base + "/api/os/mxapiassetmeter", headers=h, verify=False, timeout=60, params={
            "lean": 1, "oslc.where": f'assetnum="{sensor}" and metername="{METER}"',
            "oslc.select": "lastreading,lastreadingdate"})
        r.raise_for_status()
        members = r.json().get("member", [])
        if not members:
            print(f"{METER} is not on {sensor}: meter not reset")
            continue
        m = members[0]
        print(f"{METER} on {sensor}: {m.get('lastreading')} at {m.get('lastreadingdate')} -> {a.low}")
        if a.apply:
            now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
            p = requests.post(fix(m["href"]) + "?lean=1", headers=wh, verify=False, timeout=60,
                              json={"newreading": str(a.low), "newreadingdate": now})
            print("meter reset:", p.status_code, p.text[:200])
            p.raise_for_status()
    if not a.apply:
        print("\ndry run - use --apply")


if __name__ == "__main__":
    requests.packages.urllib3.disable_warnings()
    sys.exit(main())
