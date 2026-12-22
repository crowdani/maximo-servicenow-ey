#!/usr/bin/env python3
"""
check-writability.py — For a list of Maximo object structure names, check
whether each has a creationFactory in its apimeta (i.e. supports POST/create).

Uses a thread pool to check multiple objects concurrently (default 20 workers),
so the full ~700-object list completes in seconds rather than minutes.

Usage:
    # Check from a TSV file (name<TAB>description):
    python3 check-writability.py --input /tmp/maximo_intobjects_all.tsv

    # Check names piped from stdin:
    echo -e "MXAPIASSET\nMXAPIWODETAIL\nMXAPILOCSYS" | python3 check-writability.py

    # Check a single name:
    python3 check-writability.py --name MXAPILOCSYS

    # Control concurrency:
    python3 check-writability.py --input /tmp/maximo_intobjects_all.tsv --workers 10

Output (TSV): name <TAB> description <TAB> Y|N|ERR
    Y   = creationFactory present (writable)
    N   = queryCapability only (read-only)
    ERR = apimeta fetch failed (object may not be API-accessible)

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

# Each thread gets its own SSL context (thread-safe)
def make_ssl_ctx():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode    = ssl.CERT_NONE
    return ctx

def check_one(name, description=""):
    """Return (name, description, rw) where rw is Y, N, or ERR."""
    lower = name.strip().lower()
    url = f"{BASE_URL}/apimeta/{lower}?lean=1"
    req = urllib.request.Request(url, headers={
        "apikey":       API_KEY,
        "x-public-uri": PUBLIC_URI,
        "Accept":       "application/json",
    })
    try:
        with urllib.request.urlopen(req, context=make_ssl_ctx()) as resp:
            data = json.loads(resp.read())
        rw = "Y" if data.get("creationFactory") else "N"
    except Exception as e:
        print(f"# ERR {name}: {e}", file=sys.stderr)
        rw = "ERR"
    return (name.strip(), description.strip(), rw)

# ── Argument parsing ──────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument("--input",   help="TSV file with name<TAB>description rows")
parser.add_argument("--name",    help="Check a single object structure name")
parser.add_argument("--workers", type=int, default=20,
                    help="Number of concurrent requests (default 20)")
args = parser.parse_args()

# ── Build work list ───────────────────────────────────────────────────────────
work = []  # list of (name, description) tuples

if args.name:
    work.append((args.name, ""))
elif args.input:
    with open(args.input) as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            name = parts[0].strip() if len(parts) > 0 else ""
            desc = parts[1].strip() if len(parts) > 1 else ""
            if name:
                work.append((name, desc))
else:
    for line in sys.stdin:
        parts = line.rstrip("\n").split("\t")
        name = parts[0].strip() if len(parts) > 0 else ""
        desc = parts[1].strip() if len(parts) > 1 else ""
        if name:
            work.append((name, desc))

if not work:
    print("ERROR: no object names to check.", file=sys.stderr)
    sys.exit(1)

print(f"# Checking {len(work)} objects with {args.workers} workers...", file=sys.stderr)

# ── Run concurrently, preserve input order ────────────────────────────────────
results = {}  # index -> (name, desc, rw)
with ThreadPoolExecutor(max_workers=args.workers) as pool:
    futures = {pool.submit(check_one, name, desc): i for i, (name, desc) in enumerate(work)}
    done = 0
    for future in as_completed(futures):
        idx = futures[future]
        results[idx] = future.result()
        done += 1
        if done % 50 == 0 or done == len(work):
            print(f"# {done}/{len(work)} done", file=sys.stderr)

# Output in original input order
for i in range(len(work)):
    name, desc, rw = results[i]
    print(f"{name}\t{desc}\t{rw}")
