#!/usr/bin/env python3
"""
check-data.py — For a list of Maximo object structures, probe each one with a
minimal GET request to determine whether it is reachable and returns data.

Skips objects already marked ERR in the writability TSV (they have no apimeta
endpoint and will 404 anyway). Only probes objects with rw=Y or rw=N.

Handles both HTTP-level errors and Maximo application-level errors returned
as HTTP 200 with an Error body (common for misconfigured integrations).

Uses a thread pool (default 20 workers) for speed.

Usage:
    # From the writability TSV (name<TAB>description<TAB>Y|N|ERR):
    python3 check-data.py --input /tmp/maximo_intobjects_writability.tsv \
      > /tmp/maximo_intobjects_data.tsv

    # Check a single object:
    python3 check-data.py --name MXAPIASSET

Output (TSV): name <TAB> data_status <TAB> detail
    HAS_DATA    — HTTP 200, at least one record returned
    EMPTY       — HTTP 200, member array is empty
    NO_ACCESS   — HTTP 401/403, or BMXAA9301E in body
    MISCONFIGURED — Maximo app error in body (e.g. broken external integration)
    SERVER_ERR  — HTTP 500+
    SKIPPED     — rw=ERR, not probed
    ERR:<code>  — unexpected HTTP status

Reads connection from environment variables or maximo.env in current directory.
"""

import os, sys, json, ssl, urllib.request, urllib.parse, argparse
from concurrent.futures import ThreadPoolExecutor, as_completed

# ── Load .env ─────────────────────────────────────────────────────────────────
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

# Authorization error reason codes
AUTH_CODES = {"BMXAA9301E", "BMXAA4211E", "BMXAA9549E"}

def make_ssl_ctx():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode    = ssl.CERT_NONE
    return ctx

def probe_one(name, rw="Y"):
    """Return (name, data_status, detail)."""
    if rw == "ERR":
        return (name, "SKIPPED", "")

    lower = name.strip().lower()
    params = urllib.parse.urlencode({
        "lean":          "1",
        "oslc.pageSize": "1",
        "oslc.select":   "description,siteid",
    })
    url = f"{BASE_URL}/os/{lower}?{params}"
    req = urllib.request.Request(url, headers={
        "apikey":       API_KEY,
        "x-public-uri": PUBLIC_URI,
        "Accept":       "application/json",
    })
    try:
        with urllib.request.urlopen(req, context=make_ssl_ctx()) as resp:
            http_status = resp.status
            raw = resp.read()

        try:
            body = json.loads(raw)
        except Exception:
            return (name, f"ERR:{http_status}", "non-JSON response")

        # Maximo can return application errors as HTTP 200 with an Error key
        app_error = body.get("Error") or body.get("oslc:Error")
        if app_error:
            reason = (app_error.get("reasonCode")
                      or app_error.get("oslc:statusCode", ""))
            message = (app_error.get("message")
                       or app_error.get("oslc:message", ""))[:120]
            if reason in AUTH_CODES:
                return (name, "NO_ACCESS", f"{reason}")
            return (name, "MISCONFIGURED", f"{reason}: {message}")

        if http_status == 200:
            members = body.get("member", [])
            return (name, "HAS_DATA" if members else "EMPTY", "")

        return (name, f"ERR:{http_status}", "")

    except urllib.error.HTTPError as e:
        body_text = ""
        try:
            body_text = e.read().decode("utf-8", errors="replace")
            err_body  = json.loads(body_text)
            app_error = err_body.get("Error") or err_body.get("oslc:Error") or {}
            reason    = (app_error.get("reasonCode")
                         or app_error.get("oslc:statusCode", ""))
            if reason in AUTH_CODES or e.code in (401, 403):
                return (name, "NO_ACCESS", reason)
            message = (app_error.get("message")
                       or app_error.get("oslc:message", ""))[:120]
            return (name, "MISCONFIGURED", f"{reason}: {message}")
        except Exception:
            pass
        if e.code in (401, 403):
            return (name, "NO_ACCESS", str(e.code))
        if e.code >= 500:
            return (name, "SERVER_ERR", str(e.code))
        return (name, f"ERR:{e.code}", body_text[:80])

    except Exception as e:
        print(f"# ERR {name}: {e}", file=sys.stderr)
        return (name, "ERR:EXCEPTION", str(e)[:80])

# ── Argument parsing ──────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument("--input",   help="Writability TSV: name<TAB>description<TAB>Y|N|ERR")
parser.add_argument("--name",    help="Probe a single object structure name")
parser.add_argument("--workers", type=int, default=20,
                    help="Concurrent requests (default 20)")
args = parser.parse_args()

# ── Build work list ───────────────────────────────────────────────────────────
work = []  # list of (name, rw)

if args.name:
    work.append((args.name.strip(), "Y"))
elif args.input:
    with open(args.input) as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            name = parts[0].strip() if len(parts) > 0 else ""
            rw   = parts[2].strip() if len(parts) > 2 else "Y"
            if name:
                work.append((name, rw))
else:
    for line in sys.stdin:
        parts = line.rstrip("\n").split("\t")
        name = parts[0].strip() if len(parts) > 0 else ""
        rw   = parts[2].strip() if len(parts) > 2 else "Y"
        if name:
            work.append((name, rw))

if not work:
    print("ERROR: no object names to check.", file=sys.stderr)
    sys.exit(1)

to_probe = sum(1 for _, rw in work if rw != "ERR")
to_skip  = len(work) - to_probe
print(f"# Probing {to_probe} objects ({to_skip} SKIPPED) with {args.workers} workers...",
      file=sys.stderr)

# ── Run concurrently, preserve input order ────────────────────────────────────
results = {}
with ThreadPoolExecutor(max_workers=args.workers) as pool:
    futures = {pool.submit(probe_one, name, rw): i for i, (name, rw) in enumerate(work)}
    done = 0
    for future in as_completed(futures):
        idx = futures[future]
        results[idx] = future.result()
        done += 1
        if done % 100 == 0 or done == len(work):
            print(f"# {done}/{len(work)} done", file=sys.stderr)

for i in range(len(work)):
    name, status, detail = results[i]
    print(f"{name}\t{status}\t{detail}")
