#!/usr/bin/env python3
"""
fetch-intobjects.py — Paginate MXINTOBJECT and print all integration objects as TSV.

Usage:
    python3 fetch-intobjects.py [--filter mxapi]

Output (TSV, one line per object):
    intobjectname <TAB> description

Reads connection from environment variables:
    MAXIMO_PROTOCOL, MAXIMO_HOSTNAME, MAXIMO_BASE_PATH, MAXIMO_API_PATH, MAXIMO_API_KEY
    (falls back to maximo.env in the current directory if env vars are not set)
"""

import os, sys, json, ssl, urllib.request, urllib.parse, argparse

# ── Load .env if env vars not present ────────────────────────────────────────
def load_env_file():
    for candidate in ["maximo.env", ".env"]:
        if os.path.exists(candidate):
            with open(candidate) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, _, v = line.partition("=")
                        if k.strip() not in os.environ:
                            os.environ[k.strip()] = v.strip()
            break

load_env_file()

PROTOCOL  = os.environ.get("MAXIMO_PROTOCOL", "https")
HOSTNAME  = os.environ.get("MAXIMO_HOSTNAME", "")
BASE_PATH = os.environ.get("MAXIMO_BASE_PATH", "/maximo")
API_PATH  = os.environ.get("MAXIMO_API_PATH", "/api")
API_KEY   = os.environ.get("MAXIMO_API_KEY", "")

if not HOSTNAME or not API_KEY:
    print("ERROR: MAXIMO_HOSTNAME and MAXIMO_API_KEY must be set.", file=sys.stderr)
    sys.exit(1)

BASE_URL   = f"{PROTOCOL}://{HOSTNAME}{BASE_PATH}{API_PATH}"
PUBLIC_URI = BASE_URL

# ── SSL context (ignore self-signed certs common in demo environments) ────────
ssl_ctx = ssl.create_default_context()
ssl_ctx.check_hostname = False
ssl_ctx.verify_mode    = ssl.CERT_NONE

def maximo_get(path, params=None):
    params = params or {}
    params["lean"] = "1"
    url = f"{BASE_URL}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={
        "apikey":       API_KEY,
        "x-public-uri": PUBLIC_URI,
        "Accept":       "application/json",
    })
    with urllib.request.urlopen(req, context=ssl_ctx) as resp:
        return json.loads(resp.read())

# ── Argument parsing ──────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument("--filter", default="", help="Substring filter on intobjectname (case-insensitive)")
args = parser.parse_args()
name_filter = args.filter.upper()

# ── Paginate MXINTOBJECT ──────────────────────────────────────────────────────
all_members = []
page = 1
PAGE_SIZE = 100

while True:
    data = maximo_get("/os/MXINTOBJECT", {
        "oslc.select":  "intobjectname,description",
        "oslc.orderBy": "+intobjectname",
        "oslc.pageSize": str(PAGE_SIZE),
        "pageno":        str(page),
    })
    members = data.get("member", [])
    all_members.extend(members)
    print(f"# page {page}: {len(members)} records", file=sys.stderr)
    if len(members) < PAGE_SIZE:
        break
    page += 1

print(f"# total retrieved: {len(all_members)}", file=sys.stderr)

# ── Output ────────────────────────────────────────────────────────────────────
for m in all_members:
    name = m.get("intobjectname", "")
    desc = m.get("description", "")
    if name_filter and name_filter not in name.upper():
        continue
    print(f"{name}\t{desc}")
