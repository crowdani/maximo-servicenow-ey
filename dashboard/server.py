#!/usr/bin/env python3
"""Rail heat alerts dashboard: heat trend next to the alerts, the other tracks, and the worker's safety pack.

  python3 dashboard/server.py            # then open http://localhost:8765

Keeps the API keys on the server (reads maximo.env and monitor.env). Nothing is cached: every refresh reads live data.
  /api/trend            Monitor raw readings for device TRACK-01 (temperature, vibration)
  /api/alerts           Monitor alerts rr_temp_over_limit
  /api/tracks           Maximo open heat events on every track, with health, limit, open work orders
  /api/pack?asset=TS-1142   Maximo RR_SAFETYPACK (asset, location, hazards, permits, work orders)
"""
import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
DEVICE_TYPE, DEVICE, SITE, LIMIT_ATTR = "2464e7ef-05f7-4b50-bfdf-80e654878cd7", "TRACK-01", "WALES", "RRMAXTEMP"
requests.packages.urllib3.disable_warnings()


def env(name):
    e = {}
    for line in open(ROOT / name):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            e[k] = v.strip().strip("'\"")
    return e


MX, MON = env("maximo.env"), env("monitor.env")
MXH = {"apikey": MX["MAXIMO_APIKEY"], "Accept": "application/json"}
MONH = {"X-api-key": MON["MONITOR_API_KEY"], "X-api-token": MON["MONITOR_API_TOKEN"], "tenantId": "masdemo",
        "mam_user_email": "crowdani@uk.ibm.com", "Content-Type": "application/json"}
MONB = f"https://{MON['MONITOR_API_HOST']}/api/v2/datalake"


def mx_get(path, **params):
    r = requests.get(f"{MX['MAXIMO_BASE_URL']}{path}", headers=MXH, params={"lean": 1, **params}, verify=False, timeout=60)
    r.raise_for_status()
    return r.json()


def trend():
    r = requests.get(f"{MONB}/data/deviceTypes/{DEVICE_TYPE}/raw", headers=MONH, params={"limit": 120},
                     verify=False, timeout=60)
    r.raise_for_status()
    rows = [x for x in r.json() if x.get("temperature") is not None and x.get("entity_id") == DEVICE]
    rows.sort(key=lambda x: x["RCV_TIMESTAMP_UTC"])
    limit = None
    a = mx_get("/api/os/mxapiasset", **{"oslc.where": 'assetnum="TS-1142" and siteid="WALES"',
                                        "oslc.select": "assetspec.assetattrid,assetspec.numvalue"})["member"]
    if a:
        spec = a[0].get("assetspec")
        for s in (spec if isinstance(spec, list) else [spec] if spec else []):
            if s.get("assetattrid") == LIMIT_ATTR:
                limit = s.get("numvalue")
    return {"device": DEVICE, "limit": limit if limit is not None else 48.0,
            "points": [{"t": x["RCV_TIMESTAMP_UTC"], "temp": x["temperature"], "vib": x.get("vibration")} for x in rows]}


def alerts():
    r = requests.post(f"{MONB}/deviceTypes/{DEVICE_TYPE}/alerts/search", headers=MONH, json={}, verify=False, timeout=60)
    if r.status_code == 204 or not r.text:
        return []
    r.raise_for_status()
    return [{"id": a["alertId"], "name": a["name"], "severity": a["severity"], "status": a["domainStatus"],
             "device": a["deviceDto"]["deviceIdentifier"], "time": a["timestamp"]}
            for a in sorted(r.json(), key=lambda x: x["timestamp"], reverse=True)]


def tracks():
    inc = mx_get("/api/os/mxapiincident", **{
        "oslc.where": 'class="INCIDENT" and status!="CLOSED" and status!="CAN"',
        "oslc.select": "ticketid,description,status,assetnum,urgency,reportdate", "oslc.orderBy": "-reportdate",
        "oslc.pageSize": 20}).get("member", [])
    nums = sorted({i["assetnum"] for i in inc if i.get("assetnum")})
    q = ",".join(f'"{n}"' for n in nums)
    assets, wos = {}, {}
    if nums:
        for a in mx_get("/api/os/mxapiasset", **{"oslc.where": f'siteid="{SITE}" and assetnum in [{q}]',
                                                 "oslc.select": "assetnum,location,assethealth,description"}).get("member", []):
            assets[a["assetnum"]] = a
        for w in mx_get("/api/os/mxapiwodetail", **{
                "oslc.where": f'siteid="{SITE}" and istask=0 and assetnum in [{q}] and status in ["WAPPR","APPR","WSCH","WMATL","INPRG"]',
                "oslc.select": "wonum,assetnum,status,description"}).get("member", []):
            wos.setdefault(w["assetnum"], []).append({"wonum": w["wonum"], "status": w["status"], "description": w["description"]})
    out = []
    for i in inc:
        a = assets.get(i["assetnum"], {})
        out.append({"ticketid": i["ticketid"], "description": i["description"], "status": i["status"], "assetnum": i["assetnum"],
                    "urgency": i.get("urgency"), "reported": i.get("reportdate"), "location": a.get("location"),
                    "health": a.get("assethealth"), "workorders": wos.get(i["assetnum"], []),
                    "has_sensor": i["assetnum"] == "TS-1142"})
    return out


def pack(asset):
    r = requests.get(f"{MX['MAXIMO_BASE_URL']}/api/script/RR_SAFETYPACK", headers=MXH,
                     params={"assetnum": asset, "siteid": SITE}, verify=False, timeout=90)
    r.raise_for_status()
    return r.json()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                return self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/trend":
                return self.send(200, trend())
            if u.path == "/api/alerts":
                return self.send(200, alerts())
            if u.path == "/api/tracks":
                return self.send(200, tracks())
            if u.path == "/api/pack":
                return self.send(200, pack(qs.get("asset", ["TS-1142"])[0]))
            self.send(404, {"error": "not found"})
        except Exception as e:   # surface the failure in the page instead of a blank panel
            self.send(502, {"error": str(e)[:300]})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"Rail heat dashboard on http://localhost:{port}  (Ctrl-C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
