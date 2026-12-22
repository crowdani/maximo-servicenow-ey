#!/usr/bin/env python3
"""
generate-html.py — Merge writability.tsv + data.tsv and produce maximo_intobjects.html
"""
import sys, html

WRITABILITY_TSV = "/tmp/maximo_intobjects_writability.tsv"
DATA_TSV        = "/tmp/maximo_intobjects_data.tsv"
OUTPUT_HTML     = "maximo_intobjects.html"

# Connection info for example links (read from maximo.env)
import os
def load_env():
    for f in ["maximo.env", ".env"]:
        if os.path.exists(f):
            with open(f) as fh:
                for line in fh:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, _, v = line.partition("=")
                        if k.strip() not in os.environ:
                            os.environ[k.strip()] = v.strip()
load_env()

PROTOCOL  = os.environ.get("MAXIMO_PROTOCOL", "https")
HOSTNAME  = os.environ.get("MAXIMO_HOSTNAME", "")
BASE_PATH = os.environ.get("MAXIMO_BASE_PATH", "/maximo")
API_PATH  = os.environ.get("MAXIMO_API_PATH", "/api")
API_KEY   = os.environ.get("MAXIMO_API_KEY", "")
BASE_URL  = f"{PROTOCOL}://{HOSTNAME}{BASE_PATH}{API_PATH}"

# ── Domain classification ──────────────────────────────────────────────────────
DOMAIN_RULES = [
    ("Assets & Equipment",
     ["ASSET", "METER", "FAILURE", "SPARE", "LINEARREF"]),
    ("Work Orders & Maintenance",
     ["WODETAIL", "WOHIER", "WORKLOG", "JOBPLAN", "ASSIGNMENT", "LABTRANS",
      "MASTERPM", "ROUTE", "WORKVIEW", "WORKTYPE", "WORKZONE", "WOSRVAD",
      "WPEDITSETTING", "WMASSIGNMENT", "WFASSIGNMENT", "WFPROCESS",
      "WOTASKRELATION", "MXAPIWO", "MXWO", "MXAPIPM", "PMIPM"]),
    ("Locations",
     ["LOCATION", "LOCSYS", "LOCSYSTEM", "LOCHIERARCHY", "OPERLOC", "SRVAD",
      "STORELOC", "LOCANCESTOR", "ADDRESS", "BILLTOSHIPTO", "GEOFENCE"]),
    ("Service Requests & Tickets",
     ["INCIDENT", "PROBLEM", "TICKET", "WORKQUEUE", "SOLUTION", "MXAPISR",
      "MXSR", "SRGUEST", "SRWATCHLIST", "TKSRVAD", "TKTEMPLATE", "TKCLASS",
      "HSEPROBLEM", "HAZARD"]),
    ("People, Labor & Crafts",
     ["PERSON", "PERUSER", "LABOR", "CRAFT", "CREW", "EMPACT", "GROUP",
      "MASPERUSER", "MASAPIGROUP"]),
    ("Inventory & Items",
     ["INVBAL", "INVENT", "INVISSUE", "INVUSE", "INVRES", "INVVENDOR",
      "RECEIPT", "RCVROT", "TOOLITEM", "SERVITEM", "STKTOOL", "CNTBOOK",
      "TOOLINV", "RETURN", "MXAPIITEM", "MXITEM", "MXINV", "COMMODITY"]),
    ("Purchasing & Contracts",
     ["MXAPIPO", "MXAPIPR", "MXAPICONTRACT", "MXAPIPC", "MXAPIINVOICE",
      "MXAPIVENDOR", "MXAPIMR", "MXAPISHIPMENT", "MXPO", "MXPR", "MXPC",
      "MXINVOICE", "MXVENDOR", "MXVENDORMSTR"]),
    ("Inspections",
     ["INSP"]),
    ("KPI, Analytics & Notifications",
     ["KPI", "ANALYTIC", "NOTIFICATION", "ALERT", "BULLETIN", "WEATHER"]),
    ("Asset Health & Analytics",
     ["MXAPIAHBLTH", "MXAPIAHDRIVER", "MXAPIAHFACTOR", "MXAPIAHHISTORY",
      "MXAPIAHMATRIX", "MXAPIAHMETHOD", "MXAPIAHRRPLAN", "MXAPIAHTHRESHOLD",
      "MXAPIAHWOD", "MXAPIAHASSET", "MXAPIINSIGHT", "MXAPIPOFANALYSIS",
      "MXAPISCORINGRANGE"]),
    ("Reliability Strategies",
     ["MXAPIRS"]),
    ("Scheduler",
     ["MXAPISKD"]),
    ("AI & Predictive Maintenance",
     ["MXAPIAIO", "MXAPIMAXAI", "MXAPIAIDOMAINRULE"]),
    ("Industry: Oil & Gas",
     ["PLUSGPERMIT", "PLUSGWASTE", "PLUSGDEFECT", "PLUSGINCIDENT",
      "PLUSGASSET", "PLUSGOPERLOC", "PLUSGORG", "PLUSGSITE", "PLUSGWO"]),
    ("Industry: Aviation & Asset Mgmt",
     ["PLUSAMX", "PLUSACM", "PLUSAIP"]),
    ("Industry: Utilities",
     ["PLUSD"]),
    ("Spatial & GIS",
     ["ARCGIS", "ARCMAXRELAT", "OSLCPLUS", "PLUSSMAPMANAGER", "MXMAPMAN",
      "MXAPIMAPMAN", "MXAPILBSLOC"]),
    ("External Integrations",
     ["APPTIO", "AHEAMSR", "AHEAMWODETAIL", "TAMITINT", "MXASSETPARTIUM",
      "MXBIM", "MASAPI", "MCI", "MHAH"]),
    ("Migration Manager",
     ["DM"]),   # prefix
    ("Reports",
     ["REP_"]),  # prefix
    ("Work Order Summary Views",
     ["WOS"]),
]

def classify(name: str) -> str:
    upper = name.upper()
    for domain, keywords in DOMAIN_RULES:
        for kw in keywords:
            if kw in upper:
                return domain
    return "Configuration & System"

# ── Load TSV files ─────────────────────────────────────────────────────────────
write_map = {}  # name -> (description, rw)
with open(WRITABILITY_TSV) as f:
    for line in f:
        line = line.rstrip("\n")
        if line.startswith("#") or not line:
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        name, desc, rw = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if name:
            write_map[name] = (desc, rw)

data_map = {}  # name -> (data_status, detail)
with open(DATA_TSV) as f:
    for line in f:
        line = line.rstrip("\n")
        if line.startswith("#") or not line:
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        name = parts[0].strip()
        status = parts[1].strip() if len(parts) > 1 else ""
        detail = parts[2].strip() if len(parts) > 2 else ""
        if name:
            data_map[name] = (status, detail)

# ── Merge ──────────────────────────────────────────────────────────────────────
rows = []
for name, (desc, rw) in write_map.items():
    data_status, detail = data_map.get(name, ("", ""))
    domain = classify(name)
    rows.append({
        "name": name,
        "desc": desc,
        "rw": rw,
        "data_status": data_status,
        "detail": detail,
        "domain": domain,
    })

# Sort by domain then name
rows.sort(key=lambda r: (r["domain"], r["name"]))

# ── Count stats ────────────────────────────────────────────────────────────────
total   = len(rows)
n_rw    = sum(1 for r in rows if r["rw"] == "Y")
n_ro    = sum(1 for r in rows if r["rw"] == "N")
n_err   = sum(1 for r in rows if r["rw"] == "ERR")
n_has   = sum(1 for r in rows if r["data_status"] == "HAS_DATA")
n_empty = sum(1 for r in rows if r["data_status"] == "EMPTY")
n_noacc = sum(1 for r in rows if r["data_status"] == "NO_ACCESS")
n_misc  = sum(1 for r in rows if r["data_status"] == "MISCONFIGURED")
n_skip  = sum(1 for r in rows if r["data_status"] == "SKIPPED")

# ── Group by domain ────────────────────────────────────────────────────────────
from collections import defaultdict
domains = defaultdict(list)
for r in rows:
    domains[r["domain"]].append(r)

# Ordered domain list preserving classification order
domain_order = [d for d, _ in DOMAIN_RULES] + ["Configuration & System"]
seen_domains = []
for d in domain_order:
    if d in domains:
        seen_domains.append(d)

# ── HTML generation ────────────────────────────────────────────────────────────
def ops_badge(rw):
    if rw == "Y":
        return '<span style="background:#166534;color:#fff;padding:2px 7px;border-radius:3px;font-size:11px;font-weight:600">Read / Write</span>'
    if rw == "N":
        return '<span style="background:#1e3a5f;color:#fff;padding:2px 7px;border-radius:3px;font-size:11px;font-weight:600">Read-only</span>'
    return '<span style="background:#6b7280;color:#fff;padding:2px 7px;border-radius:3px;font-size:11px;font-weight:600">Not accessible</span>'

def data_badge(status, detail):
    escaped = html.escape(detail or "")
    if status == "HAS_DATA":
        return f'<span style="background:#14532d;color:#fff;padding:2px 7px;border-radius:3px;font-size:11px" title="{escaped}">✔ has data</span>'
    if status == "EMPTY":
        return f'<span style="background:#713f12;color:#fff;padding:2px 7px;border-radius:3px;font-size:11px" title="{escaped}">○ empty</span>'
    if status == "NO_ACCESS":
        return f'<span style="background:#7c2d12;color:#fff;padding:2px 7px;border-radius:3px;font-size:11px" title="{escaped}">✕ no access</span>'
    if status in ("MISCONFIGURED", "SERVER_ERR") or status.startswith("ERR"):
        return f'<span style="background:#7f1d1d;color:#fff;padding:2px 7px;border-radius:3px;font-size:11px" title="{escaped}">⚠ {html.escape(status.lower())}</span>'
    if status == "SKIPPED":
        return '<span style="color:#9ca3af;font-size:11px">—</span>'
    return ""

def example_link(name, status):
    if status != "HAS_DATA":
        return "—"
    url = f"{BASE_URL}/os/{name.lower()}?lean=1&oslc.pageSize=1&oslc.select=*&apikey={API_KEY}"
    return f'<a href="{html.escape(url)}" target="_blank" style="color:#3b82d4;font-size:12px">► example</a>'

def name_link(name):
    slug = name.lower()
    url = f"{PROTOCOL}://{HOSTNAME}{BASE_PATH}/oas3/api.html#{slug}"
    return f'<a href="{html.escape(url)}" target="_blank" style="color:#1f2328;font-weight:600;font-family:monospace;font-size:12px">{html.escape(name)}</a>'

lines = []
lines.append("""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Maximo Object Structures</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,"Segoe UI",system-ui,sans-serif;font-size:14px;line-height:1.6;
  background:#fff;color:#1f2328;padding:24px}
.wrap{max-width:1100px;margin:0 auto}
h1{font-size:22px;font-weight:700;margin-bottom:4px}
.subtitle{color:#57606a;font-size:13px;margin-bottom:8px}
.stats{background:#f7f8fa;border:1px solid #e5e7eb;border-radius:6px;padding:12px 16px;
  margin-bottom:16px;font-size:13px;display:flex;flex-wrap:wrap;gap:16px}
.stat-group{display:flex;flex-direction:column;gap:2px}
.stat-label{font-size:11px;color:#57606a;text-transform:uppercase;letter-spacing:.5px}
.stat-val{font-size:18px;font-weight:700}
h2{font-size:15px;font-weight:700;margin:24px 0 6px;padding-bottom:4px;
  border-bottom:2px solid #e5e7eb;color:#1f2328}
.domain-count{font-size:12px;font-weight:400;color:#57606a;margin-left:6px}
table{width:100%;border-collapse:collapse;font-size:13px;margin-bottom:8px}
th{background:#f7f8fa;text-align:left;padding:7px 10px;font-size:11px;
  text-transform:uppercase;letter-spacing:.5px;border-bottom:2px solid #e5e7eb;
  color:#57606a;white-space:nowrap}
td{padding:6px 10px;border-bottom:1px solid #f0f0f0;vertical-align:middle}
tr:last-child td{border-bottom:none}
tr:hover td{background:#fafafa}
.toc{background:#f7f8fa;border:1px solid #e5e7eb;border-radius:6px;padding:12px 16px;
  margin-bottom:20px;font-size:12px;column-count:3;column-gap:16px}
.toc a{color:#3b82d4;text-decoration:none;display:block;padding:1px 0}
.toc a:hover{text-decoration:underline}
footer{margin-top:32px;padding-top:12px;border-top:1px solid #e5e7eb;
  text-align:center;font-size:12px;color:#57606a}
</style>
</head>
<body>
<div class="wrap">
""")

lines.append(f"""<h1>Maximo Object Structures</h1>
<p class="subtitle">Live data from <strong>{html.escape(HOSTNAME)}</strong> via /api/apimeta + data probe</p>

<div class="stats">
  <div class="stat-group"><span class="stat-label">Total objects</span><span class="stat-val">{total}</span></div>
  <div class="stat-group"><span class="stat-label">Read / Write</span><span class="stat-val" style="color:#166534">{n_rw}</span></div>
  <div class="stat-group"><span class="stat-label">Read-only</span><span class="stat-val" style="color:#1e3a5f">{n_ro}</span></div>
  <div class="stat-group"><span class="stat-label">Not accessible</span><span class="stat-val" style="color:#6b7280">{n_err}</span></div>
  <div class="stat-group"><span class="stat-label">Has data</span><span class="stat-val" style="color:#14532d">{n_has}</span></div>
  <div class="stat-group"><span class="stat-label">Empty</span><span class="stat-val" style="color:#713f12">{n_empty}</span></div>
  <div class="stat-group"><span class="stat-label">No access</span><span class="stat-val" style="color:#7c2d12">{n_noacc}</span></div>
  <div class="stat-group"><span class="stat-label">Misconfigured</span><span class="stat-val" style="color:#7f1d1d">{n_misc}</span></div>
  <div class="stat-group"><span class="stat-label">Skipped</span><span class="stat-val" style="color:#9ca3af">{n_skip}</span></div>
</div>
""")

# Table of contents
lines.append('<div class="toc">\n')
for d in seen_domains:
    anchor = d.lower().replace(" ", "-").replace("&", "").replace(",", "").replace("/", "-")
    cnt = len(domains[d])
    lines.append(f'<a href="#{anchor}">{html.escape(d)} ({cnt})</a>\n')
lines.append('</div>\n')

# Domain sections
for d in seen_domains:
    anchor = d.lower().replace(" ", "-").replace("&", "").replace(",", "").replace("/", "-")
    objs = domains[d]
    lines.append(f'<h2 id="{anchor}">{html.escape(d)}<span class="domain-count">{len(objs)} objects</span></h2>\n')
    lines.append('<table>\n')
    lines.append('<tr><th>Object Structure</th><th>Description</th><th>Data</th><th>Example</th><th>Ops</th></tr>\n')
    for r in objs:
        n = html.escape(r["name"])
        desc = html.escape(r["desc"] or "")
        lines.append(f'<tr><td>{name_link(r["name"])}</td>'
                     f'<td style="color:#57606a">{desc}</td>'
                     f'<td>{data_badge(r["data_status"], r["detail"])}</td>'
                     f'<td>{example_link(r["name"], r["data_status"])}</td>'
                     f'<td>{ops_badge(r["rw"])}</td></tr>\n')
    lines.append('</table>\n')

lines.append("""<footer>Made with IBM Bob &middot; Data from live instance via /api/apimeta + data probe</footer>
</div>
</body>
</html>
""")

with open(OUTPUT_HTML, "w", encoding="utf-8") as f:
    f.writelines(lines)

print(f"Written: {OUTPUT_HTML} ({len(rows)} objects, {len(seen_domains)} domains)")
