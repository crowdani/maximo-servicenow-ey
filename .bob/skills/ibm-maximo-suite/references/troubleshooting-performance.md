# Maximo — Troubleshooting & Performance (reference)

When a load or query "sends you into nirvana," this is where you diagnose it.

---

## Thread logging — see exactly what your call did

The REST framework uses the `maximo.oslc` and `maximo.integration` loggers, and
calls into MBO logic that has its own loggers (security, scripting, SQL). Scope
logging to **your user** so you don't drown in everyone else's traffic.

### Via REST
```
POST /oslc/log/enablelogs
{ "loggers": ["log4j.logger.maximo.sql",
              "log4j.logger.maximo.oslc",
              "log4j.logger.maximo.integration"] }

GET  /oslc/log               # streams THIS user's accumulated log to the browser
POST /oslc/log/disablealllogs
```
`/oslc/log/enablealllogs` exists but generates too much — start with sql + oslc +
integration. The log is per-user and per-session; after the session ends only
the server admin can retrieve it from the app-server working directory.

### Via the Logging app
*Configure Custom Logging → Thread Logging* → context **`OSLC`**, user = the
**personid** to trace → enable `sql`, `oslc`, `integration`. A file named
`OSLC_XXXXX.log` appears in the app-server working directory containing every SQL
the call generated.

Enable **SQL** logging specifically when a filter returns the wrong rows — you'll
see the generated SQL and can compare it to your `oslc.where`.

---

## Performance trap catalog

These are the mistakes that make a Maximo demo feel slow. Most are in the
`oslc.select` / `properties` clauses.

| Trap | Why it hurts | Fix |
|------|-------------|-----|
| `oslc.select=*` / `properties:*` | Loads & serializes every attribute | Request a named set |
| Dot-notation related attrs (`location.description`) | N+1: fires a SQL per row per hop — 100 assets w/ location+site = 1+100+100 = 201 SQLs | Select native attrs where possible; cache related via `apilinkedobject` (below) |
| Redundant `location.location` | `location` is already a native asset attr | Just select `location` |
| Domain description via relationship | Bypasses the ML domain cache → extra SQL | Select the domain-bound attr directly; the framework adds `_<attr>` from cache |
| Big `oslc.pageSize` for a small view | Loads rows you won't show | ~1:2 rule — show 10 ⇒ pageSize 20 |
| `collectioncount=1` / `oslc.select` when you only need a count | Initializes MBOs unnecessarily | Use `count=1` alone |
| Fetching all children up front (POLINES, terms) | Loads data the user hasn't drilled into | Just-in-time: fetch children when the user expands |
| `oslc.orderBy` on a non-indexed attr | Sort cost | Don't sort by default; let the user drive it |
| Fat list payloads from big OS (MXAPIWODETAIL) | Child collection refs bloat JSON | `ignorecollectionref=1` on list queries |
| Filtering on the client | Transfers all rows | Filter server-side in `oslc.where` |

### Count patterns
```
GET <collection>?count=1                                 # cheapest total count
GET <parent>?oslc.select=<attrs>,<relation>._dbcount     # child count alongside parent data
GET /oslc/os/<os>/{id}/<relation>?count=1                # count of a child set only
```

### apilinkedobject (related-data caching)
For a collection where many rows share the same related row (100 assets → 20
distinct locations), add an `apilinkedobject` entry for the relation (e.g.
Asset→Location via its `matchexpr`). The framework keeps a transient cache while
serializing the collection → 20+5 SQLs instead of 100+100.

---

## Common error → fix

| Symptom | Likely cause → fix |
|---------|--------------------|
| 401 / 403 on every call | Auth scheme/route mismatch. SAML/OIDC needs `/api` + `apikey` header, not `/oslc`. Verify with `GET /oslc/whoami`. |
| 403 only under SAML/OIDC on `/oslc` | The `/oslc` servlet is security-constrained — switch to the `/api` route. |
| `hrefs point to /oslc but I'm on /api` | Missing `x-public-uri: <base>/api` header. |
| `BMXAA4153E … is not a valid site` (in a BULK 200) | Per-record business validation failed — BULK returns 200 overall; **inspect each element**. |
| Children disappear after an update | PATCH without `patchtype: MERGE` → REPLACE deleted children not in the payload. Add `patchtype: MERGE`. |
| 409 Conflict on retry | Duplicate `transactionid` within the 5-min window (working as intended). |
| OOM / request hangs on a big query | No `oslc.pageSize`; raise auto-paging on the OS or set `oslc.pageSize`; consider `stablepaging=1`. |
| `oslc.orderBy` ignored / error | Missing `+`/`-` prefix, un-encoded `+`, or sorting a related (non-main-object) attr. |
| Wrong rows returned | Turn on SQL thread logging and compare generated SQL to your `oslc.where` (type sensitivity: quote strings/dates). |
| OS / attribute "not found" | Assumed name. Confirm with `GET /oslc/apimeta/{os}` or the OAS. |
| Action 400 "method not found" | Wrong `action=<type>:<name>`, overloaded method (unsupported), or missing `x-method-override: PATCH`. |

---

## Discover the contract (per instance)

```
GET <base>/oslc/oas?lean=1                  # full OpenAPI (large/slow)
GET <base>/oslc/oas?os=MXAPIASSET           # one object structure
GET <base>/oslc/oas?module=ASSET            # by module
GET <base>/oslc/oas?includeactions=1        # include common OS actions
<base>/oas3/api.html                        # Swagger UI (login first)
<base>/maximomodules.jsp                    # module index of major APIs
```
Use these as the source of truth for object structure names, attributes, actions,
and responses on the **specific** deployment you're loading into.
