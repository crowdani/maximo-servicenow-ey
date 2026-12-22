#!/usr/bin/env python3
"""Monitor alert -> Maximo service request.

Monitor raises alert 'rr_temp_over_limit' (AlertHighValue, temperature > 48) on TRACK-01. Monitor's API has no rule that
turns an alert into an SR on its own, so this does the same thing the Monitor UI's 'Create service request' button does:
POST /api/v2/datalake/workspaces/alerts/{id}/actions (Maximo action). The new SR is then linked to the open event.

  python3 alert_to_sr.py                # dry run: list alerts that would get an SR
  python3 alert_to_sr.py --apply        # create the SRs
  python3 alert_to_sr.py --apply --watch   # keep polling every 20 s (run it during the demo)

One SR per open event: if an open SR for the asset was already created from an alert, later alerts are skipped.
"""
import argparse
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).parent
DEVICE_TYPE = "2464e7ef-05f7-4b50-bfdf-80e654878cd7"
DEVICE, SITE = "TRACK-01", "WALES"
ASSET, EVENT = os.environ.get("RR_ASSET", "TS-1142"), os.environ.get("RR_EVENT", "EVT-2041")   # RR_ASSET=9001040992 RR_EVENT=1032 for the NWR track demo
MARK = "Monitor alert"


def env(name):
    e = {}
    for line in open(ROOT / name):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            e[k] = v.strip().strip("'\"")
    return e


def run_once(apply, mon, mx, limit):
    mh = {"X-api-key": mon["MONITOR_API_KEY"], "X-api-token": mon["MONITOR_API_TOKEN"], "tenantId": "masdemo",
          "mam_user_email": "crowdani@uk.ibm.com", "Content-Type": "application/json"}
    xh = {"apikey": mx["MAXIMO_APIKEY"], "Accept": "application/json"}
    base = mx["MAXIMO_BASE_URL"]
    dl = f"https://{mon['MONITOR_API_HOST']}/api/v2/datalake"

    r = requests.post(f"{dl}/deviceTypes/{DEVICE_TYPE}/devices/{DEVICE}/alerts/search", headers=mh, json={}, verify=False, timeout=60)
    alerts = [] if r.status_code == 204 or not r.text else r.json()
    alerts = [a for a in alerts if a.get("name") == "rr_temp_over_limit"]
    if not alerts:
        print("no Monitor alerts")
        return 0

    sr = requests.get(base + "/api/os/mxapisr", headers=xh, verify=False, timeout=60, params={
        "lean": 1, "oslc.where": f'assetnum="{ASSET}" and class="SR" and description="%{MARK}%" and status!="CLOSED"',
        "oslc.select": "ticketid,description,status"})
    sr.raise_for_status()
    open_srs = sr.json().get("member", [])
    made = 0
    for a in sorted(alerts, key=lambda x: x["alertId"]):
        aid = a["alertId"]
        if open_srs:
            print(f"alert {aid}: open SR {open_srs[0]['ticketid']} already exists - skipped")
            continue
        text = f"Rail temp above {limit:g} C limit on {ASSET} ({MARK} #{aid})"
        print(f"alert {aid} ({a.get('severity')}, {a.get('timestamp')}) -> SR: {text}")
        if not apply:
            made += 1
            open_srs = [{"ticketid": "(dry run)"}]
            continue
        body = {"serviceConfigId": 1, "siteName": SITE, "assetName": ASSET, "description": text[:100],
                "details": f"Monitor alert {aid}: temperature on {DEVICE} above the stress-free limit {limit:g} C held on asset "
                           f"{ASSET} (RRMAXTEMP). Related event {EVENT}.",
                "reportedBy": "CROW", "status": "NEW", "reportdate": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        p = requests.post(f"{dl}/workspaces/alerts/{aid}/actions", headers=mh, json=body, verify=False, timeout=120)
        print("   action:", p.status_code)
        p.raise_for_status()
        ticket = p.json()["launchUrl"].split("ticketid=")[-1]
        # link the new SR to the open event, like SR-UX-01/02 in the storyboard
        g = requests.get(base + "/api/os/mxapisr", headers=xh, verify=False, timeout=60, params={
            "lean": 1, "oslc.where": f'ticketid="{ticket}" and class="SR"', "oslc.select": "ticketid"})
        g.raise_for_status()
        href = g.json()["member"][0]["href"].replace("http://localhost/maximo", base)
        u = requests.post(href + "?lean=1", headers={**xh, "Content-Type": "application/json", "x-method-override": "PATCH",
                          "patchtype": "MERGE"}, json={"origrecordid": EVENT, "origrecordclass": "INCIDENT"}, verify=False, timeout=60)
        print(f"   SR {ticket} created; linked to {EVENT}: {u.status_code}")
        open_srs = [{"ticketid": ticket}]
        made += 1
    return made


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--watch", action="store_true")
    a = ap.parse_args()
    mon, mx = env("monitor.env"), env("maximo.env")
    limit = 48.0
    while True:
        run_once(a.apply, mon, mx, limit)
        if not a.watch:
            break
        time.sleep(20)


if __name__ == "__main__":
    requests.packages.urllib3.disable_warnings()
    sys.exit(main())
