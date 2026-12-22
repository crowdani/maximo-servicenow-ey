#!/usr/bin/env python3
"""
explore-object.py — Introspect a single Maximo object structure: fetch its
JSON Schema (field names, types, descriptions) and its saved queries.

Usage:
    python3 explore-object.py MXAPIASSET
    python3 explore-object.py MXAPIWODETAIL --depth 1   # include child objects

Output sections (printed to stdout, separated by ### markers):
    ### SCHEMA        — flat list of fields: name | type | description | required
    ### CHILDREN      — child object/collection names (if depth > 0)
    ### SAVED_QUERIES — saved query names available on this OS
    ### ACTIONS       — wsmethod actions available (from apimeta)

Reads connection from environment variables or maximo.env in current directory.
"""

import os, sys, json, ssl, urllib.request, urllib.parse, argparse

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

def flatten_schema(schema, prefix="", required_set=None, rows=None, depth=0, max_depth=1):
    """Recursively walk a JSON Schema object and collect field rows."""
    if rows is None:
        rows = []
    if required_set is None:
        required_set = set(schema.get("required", []))

    props = schema.get("properties", {})
    for fname, fdef in props.items():
        ftype    = fdef.get("type", fdef.get("$ref", ""))
        fdesc    = fdef.get("description", fdef.get("title", ""))
        freq     = "Y" if fname in required_set else ""
        fullname = f"{prefix}{fname}" if not prefix else f"{prefix}.{fname}"

        if ftype == "array" and depth < max_depth:
            items = fdef.get("items", {})
            child_required = set(items.get("required", []))
            rows.append((fullname, "array[object]", fdesc, freq))
            flatten_schema(items, prefix=fullname, required_set=child_required,
                           rows=rows, depth=depth+1, max_depth=max_depth)
        elif ftype == "object" and depth < max_depth:
            rows.append((fullname, "object", fdesc, freq))
            flatten_schema(fdef, prefix=fullname, required_set=set(fdef.get("required",[])),
                           rows=rows, depth=depth+1, max_depth=max_depth)
        else:
            rows.append((fullname, ftype, fdesc, freq))
    return rows

# ── CLI ───────────────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument("osname", help="Object structure name, e.g. MXAPIASSET")
parser.add_argument("--depth", type=int, default=0,
                    help="How many levels of child objects to expand in schema (default 0 = top-level only)")
args = parser.parse_args()

osname = args.osname.strip().upper()
lower  = osname.lower()

# ── 1. apimeta ────────────────────────────────────────────────────────────────
print(f"# Fetching apimeta for {osname}...", file=sys.stderr)
try:
    meta = maximo_get(f"/apimeta/{lower}")
except Exception as e:
    print(f"ERROR fetching apimeta: {e}", file=sys.stderr)
    sys.exit(1)

print(f"\n### OBJECT: {osname}")
print(f"Title:       {meta.get('title','')}")
print(f"Auth app:    {meta.get('authApp','')}")
print(f"Default page: {meta.get('defaultPageSize','')}")
has_create = "Yes" if meta.get("creationFactory") else "No"
print(f"Writable:    {has_create}")

# ── 2. Saved queries ──────────────────────────────────────────────────────────
queries = meta.get("queryCapability", [])
if queries:
    print(f"\n### SAVED_QUERIES ({len(queries)})")
    print("name\thas_params\tdescription")
    for q in queries:
        name   = q.get("name", "")
        params = "Y" if q.get("hasParams") else "N"
        title  = q.get("title", "")
        print(f"{name}\t{params}\t{title}")

# ── 3. Actions (wsmethod) ─────────────────────────────────────────────────────
actions = meta.get("action", [])
if actions:
    print(f"\n### ACTIONS ({len(actions)})")
    print("name\tdescription")
    for a in actions:
        print(f"{a.get('name','')}\t{a.get('title','')}")

# ── 4. JSON Schema ────────────────────────────────────────────────────────────
print(f"\n# Fetching JSON schema...", file=sys.stderr)
try:
    schema = maximo_get(f"/jsonschemas/{lower}")
except Exception as e:
    print(f"ERROR fetching schema: {e}", file=sys.stderr)
    sys.exit(1)

rows = flatten_schema(schema, max_depth=args.depth)

# Separate top-level fields from children
top_fields  = [(n,t,d,r) for n,t,d,r in rows if "." not in n and "[" not in n and t not in ("array[object]","object")]
child_objs  = [(n,t,d,r) for n,t,d,r in rows if t in ("array[object]","object")]
nested      = [(n,t,d,r) for n,t,d,r in rows if ("." in n or "[" in n) and t not in ("array[object]","object")]

print(f"\n### SCHEMA — top-level fields ({len(top_fields)})")
print("field\ttype\trequired\tdescription")
for name, ftype, desc, req in top_fields:
    print(f"{name}\t{ftype}\t{req}\t{desc}")

if child_objs:
    print(f"\n### CHILDREN — child objects/collections ({len(child_objs)})")
    print("path\ttype\tdescription")
    for name, ftype, desc, _ in child_objs:
        print(f"{name}\t{ftype}\t{desc}")

if nested and args.depth > 0:
    print(f"\n### NESTED FIELDS ({len(nested)})")
    print("path\ttype\trequired\tdescription")
    for name, ftype, desc, req in nested:
        print(f"{name}\t{ftype}\t{req}\t{desc}")
