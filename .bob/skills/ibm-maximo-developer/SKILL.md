---
name: maximo-developer
description: >-
  Use this skill for development around IBM Maximo v9 / Maximo Application Suite
  (MAS) work: REST API integration, MCP server creation, standalone UI
  application development for Maximo business objects (assets, work orders,
  persons, locations, inventory, PM, etc.), Object Structures (MXAPI*
  convention), Automation Scripts, MBO/MboSet logic, Java-to-Jython conversion
  of Maximo customization code. Also use when the user wants to discover all
  integration objects on a Maximo instance, list available object structures,
  check which are writable, probe for live data, generate an HTML reference
  file, or explore the schema and fields of a specific object structure before
  designing MCP tools or oslc.select clauses. Activate whenever the user
  mentions Maximo, MAS, Maximo Manage, MXAPI, /oslc, /api, maxauth, apikey, work
  orders, assets, locations, meters, persons, MCP server for Maximo, automation
  script, Jython, Java to Python, MboConstants, MboSet, SqlFormat, discover
  objects, explore schema, or wants to build or query Maximo data
  programmatically, convert java, java to jython, .java file, automation script
  converter.
metadata:
  enabled: true
  disable-model-invocation: false
---

# IBM Maximo Developer

Guide and tools to develop assets in Maximo Suite ecosystem, including 
custom MCP server, REST API clients, standalone apps or automation scripts.

# 1. Authentication & Connectivity

Everything starts here. User has to provide Bob with running Maximo instance and connection details below.

**User provides connectivity variables in sepparate file 'maximo.env'**

```
# hostname or IP address
MAXIMO_HOSTNAME=localhost
# http(s)
MAXIMO_PROTOCOL=https
# context path for entrance point, no trailing slash
MAXIMO_BASE_PATH=/maximo
# /api for SAML/OIDC (MAS v9); /oslc for native
MAXIMO_API_PATH=/api
# apikey | maxauth | basic | form
MAXIMO_AUTH=apikey
# used when MAXIMO_AUTH=apikey
MAXIMO_API_KEY=xyz
# used when MAXIMO_AUTH=maxauth/basic/form
MAXIMO_USER=wilson
MAXIMO_PASSWORD=wilson
# DO NOT EDIT
MAXIMO_BASE_URL=<MAXIMO_PROTOCOL> + <MAXIMO_HOSTNAME> + <MAXIMO_BASE_PATH>
# DO NOT EDIT for x-public-uri header
MAXIMO_PUBLIC_URI=<MAXIMO_BASE_URL> + <MAXIMO_API_PATH>
```

- Use those variables to substitute real values to test connectivity or work with MCP server. 

---

## 1.1 Base URL and URI

- **Base URL:** `http(s)://<host>/maximo` — no trailing slash.
- **Two paths to the same servlet:**
  - `/oslc/...` — standard path; works for native (maxauth) and basic/form auth.
  - `/api/...` — for **SAML / OIDC deployments** (common in MAS v9); add header
    `x-public-uri: http(s)://<host>/maximo/api` so returned `href` values resolve correctly.
- On MAS v9, expect SAML/OIDC — **use `/api` + API key** as the default headless path

## 1.2 Auth schemes — match with the deployment

| Deployment | Scheme | Mechanism |
|---|---|---|
| Native Maximo auth | **maxauth** | `POST /oslc/login` with header `maxauth: <base64(user:pass)>` |
| LDAP via app server | **BASIC** | `Authorization: Basic <base64(user:pass)>` |
| LDAP via app server | **FORM** | Form-encoded POST to `j_security_check`; reuse cookies |
| SAML / OIDC (MAS v9) | **API key** via `/api` | Create key → header `apikey: <value>` on `/api/...` calls |

- Prefere API key as auth method
- **Send API key as a header, not a query parameter** — keeps it out of HTTP logs.
- One key per user; expiry in minutes (`-1` = never).

### 1.3 Connectivity Check

- Connecting to Maximo instance is done via MCP server.
- **Always check you are connecting to the right instance, based on maximo.env file**
- Check simple network connectivity via curl GET on /api/whoami?lean=1&apikey=xyz substituing xyz with API Key provided by user and using correct BASE URL.

### 1.5 Instance discovery — list all object structures

When the user wants to discover what objects are available on a Maximo instance,
generate the reference file, or know which object structures are writable and
have live data, run these four commands in sequence. All scripts read credentials
from `maximo.env` automatically.

**Step 1 — Fetch all objects** (paginates MXINTOBJECT):
```bash
python3 .bob/skills/maximo-developer-skill/scripts/fetch-intobjects.py \
  > /tmp/maximo_intobjects_all.tsv
```

**Step 2 — Check write capability** (concurrent apimeta probe, ~40 s for 700 objects):
```bash
python3 .bob/skills/maximo-developer-skill/scripts/check-writability.py \
  --input /tmp/maximo_intobjects_all.tsv \
  > /tmp/maximo_intobjects_writability.tsv
```

**Step 3 — Probe for live data** (skips ERR objects automatically, ~40 s):
```bash
python3 .bob/skills/maximo-developer-skill/scripts/check-data.py \
  --input /tmp/maximo_intobjects_writability.tsv \
  > /tmp/maximo_intobjects_data.tsv
```

**Step 4 — Generate HTML reference file:**
Read both TSV files, merge by name, and write `maximo_intobjects.html` to the
workspace root using `write_file`. Build a grouped HTML table with columns:
**Object Structure · Description · Data status · Example · Ops badge**.
See §3.2 for the full HTML generation spec.

### 1.6 Schema exploration — inspect a single object structure

When the user wants to understand one specific object before building an MCP
tool or writing an `oslc.select` clause:

```bash
python3 .bob/skills/maximo-developer-skill/scripts/explore-object.py <OSNAME>
# Add --depth 1 to also expand child collection fields
```

After running, report: writability, primary key fields, status field, required
fields, recommended `oslc.select` for list and single-record queries, available
wsmethod actions, and useful parameterised saved queries. If the user is
designing an MCP tool, propose a tool definition (name, description, OS,
HTTP method, parameters, returns, actions).

# 2. REST API rules (always apply these)

### 2.1 `lean=1` — mandatory on every request

`lean=1` strips OSLC namespace wrappers, producing clean JSON. **Always include it.**
- Add to every URL example, every curl command, every test.
- Never omit it "because it works without it".

```
GET /maximo/oslc/os/mxapiasset?lean=1
```

### 2.2 `oslc.select` — select only what you need

```
GET /oslc/os/mxapiasset?oslc.select=assetnum,siteid,status,description&lean=1
```
- **Never use `oslc.select=*` in production** — it fetches all attributes and child collections.
- Child attributes: `oslc.select=assetnum,assetmeter{*}`.
- Related (1:1): `oslc.select=assetnum,location.description`.
- Related (1:n): `oslc.select=assetnum,rel.openwo{wonum,description}`.

### 2.3 Filtering with `oslc.where`

```
GET /oslc/os/mxapiasset?oslc.where=status="OPERATING" and siteid="BEDFORD"&lean=1
```
- Strings and ISO dates: double-quoted.
- Numbers/booleans: bare (`priority in [1,2,3]`, `linear=false`).
- Not-null: `attr=*`; is-null: `attr!="*"`.
- **Never concatenate untrusted values into where clauses.** Use `SqlFormat` or parameterized Maximo APIs.

### 2.4 Sorting and paging

```
GET /oslc/os/mxapiasset?oslc.select=assetnum,status
  &oslc.orderBy=+assetnum&oslc.pageSize=100&lean=1
```
- **Always implement paging** — never assume a large collection fits in one response.
- Use `collectioncount=1` to get the total alongside a page.
- Use `count=1` (no `oslc.select`) for cheap counts.

### 2.5 Write operations

| Operation | Verb + URI | Key headers |
|---|---|---|
| **Create** | `POST /oslc/os/mxapiasset?lean=1` | `Content-Type: application/json`, optionally `properties: <fields>` to return the new record |
| **Update** | `POST /oslc/os/mxapiasset/{rest-id}?lean=1` | `x-method-override: PATCH` |
| **Merge children** | Same as update | Add `patchtype: MERGE` — without it, omitted children are **deleted** |
| **SYNC (upsert by PK)** | `POST /oslc/os/mxapiasset?lean=1` | `x-method-override: SYNC`, `patchtype: MERGE` |
| **BULK (batch)** | `POST /oslc/os/mxapiasset?lean=1` | `x-method-override: BULK` — body is JSON array with `_action` per element |
| **Delete** | `DELETE /oslc/os/mxapiasset/{rest-id}` | Or `POST` + `x-method-override: DELETE` |
| **Action** | `POST <member-uri>?action=wsmethod:changeStatus` | `x-method-override: PATCH` |

> **BULK caveat:** HTTP 200 is returned even when individual records fail.
> **Always inspect every element** in the response array. Add `allornothing: 1` for all-or-nothing transactional semantics.

### 2.6 Idempotency for unreliable networks

Send a client-generated `transactionid` header on create/update/delete.
A replay with the same id is rejected with **409 Conflict** (default 5-minute window).

### 2.7 Discovery endpoints

```
GET /api/whoami?lean=1        # proves auth works; returns user profile
GET /api/systeminfo?lean=1    # confirms instance is reachable; returns server info
GET /api/apimeta?lean=1       # lists every API-eligible OS + schema + saved queries
GET /oslc/apimeta?lean=1                         # all OS + schema + saved queries
GET /oslc/oas?os=MXAPIASSET&lean=1              # OpenAPI/Swagger for one OS
GET /oslc/jsonschemas/mxapiasset?lean=1          # JSON Schema for one OS
# Swagger UI: http(s)://<host>/maximo/oas3/api.html
# Module index: http(s)://<host>/maximo/maximomodules.jsp
```

**Always prefer the instance's own live metadata over documentation examples.**

---

## 3. MCP server for IBM Maximo

When the user wants to create an **MCP (Model Context Protocol) server** that
exposes Maximo data and operations to an AI assistant (IBM Bob or another LLM):

### 3.1 Architecture pattern

```
AI assistant (Bob/LLM)
    ↕ MCP protocol (stdio or HTTP/SSE)
MCP server (Node.js / Python)
    ↕ REST API (lean=1, apikey auth)
IBM Maximo v9 / MAS
```

### 3.2 Key MCP tools to expose

**Always discover before designing.** Before deciding which tools to implement,
run the instance discovery (§1.5) to get the live object list for this specific
instance. Different instances have different objects installed and accessible.

The HTML file (`maximo_intobjects.html`) shows every object with:
- **Ops badge** — Read/Write vs Read-only (from `/api/apimeta`)
- **Data badge** — whether the calling API key can actually reach it
- **Example link** — opens one real record in the browser for objects with data

Use this to select which objects to expose as MCP tools, then run `explore-object.py`
(§1.6) on each chosen object to get the exact field names before writing code.

Default starting set if no discovery has been run yet:

| MCP Tool | Maximo Operation |
|---|---|
| `search_assets` | `GET /api/os/mxapiasset?oslc.where=...&lean=1` |
| `get_asset` | `GET /api/os/mxapiasset/{rest-id}?lean=1` |
| `get_work_orders` | `GET /api/os/mxapiwodetail?oslc.where=...&lean=1` |
| `create_work_order` | `POST /api/os/mxapiwodetail?lean=1` |
| `update_work_order_status` | `POST <member>?action=wsmethod:changeStatus` |
| `get_persons` | `GET /api/os/mxapiperson?oslc.where=...&lean=1` |
| `get_locations` | `GET /api/os/mxapilocations?oslc.where=...&lean=1` |

### 3.2.1 HTML reference file — generation spec

When generating `maximo_intobjects.html` (step 4 of §1.5), merge
`/tmp/maximo_intobjects_writability.tsv` (name, description, rw) and
`/tmp/maximo_intobjects_data.tsv` (name, data_status, detail) by name.
Write the file using `write_file` — do **not** use `create_html_artifact`
(file is too large for the artifact panel).

**Domain categorisation** — assign each object to a domain using the
first matching keyword (case-insensitive substring in the object name):

| Keyword(s) | Domain |
|---|---|
| `ASSET`, `METER`, `FAILURE`, `SPARE`, `LINEARREF` | Assets & Equipment |
| `WODETAIL`, `WOHIER`, `WORKLOG`, `JOBPLAN`, `ASSIGNMENT`, `LABTRANS`, `MASTERPM`, `ROUTE`, `WORKVIEW`, `WORKTYPE`, `WORKZONE`, `WOSRVAD`, `WPEDITSETTING`, `WMASSIGNMENT`, `WFASSIGNMENT`, `WFPROCESS`, `WOTASKRELATION`, `MXAPIWO`, `MXWO`, `MXAPIPM`, `PMIPM` | Work Orders & Maintenance |
| `LOCATION`, `LOCSYS`, `LOCSYSTEM`, `LOCHIERARCHY`, `OPERLOC`, `SRVAD`, `STORELOC`, `LOCANCESTOR`, `ADDRESS`, `BILLTOSHIPTO`, `GEOFENCE` | Locations |
| `INCIDENT`, `PROBLEM`, `TICKET`, `WORKQUEUE`, `SOLUTION`, `MXAPISR`, `MXSR`, `SRGUEST`, `SRWATCHLIST`, `TKSRVAD`, `TKTEMPLATE`, `TKCLASS`, `HSEPROBLEM`, `HAZARD` | Service Requests & Tickets |
| `PERSON`, `PERUSER`, `LABOR`, `CRAFT`, `CREW`, `EMPACT`, `GROUP`, `MASPERUSER`, `MASAPIGROUP` | People, Labor & Crafts |
| `INVBAL`, `INVENT`, `INVISSUE`, `INVUSE`, `INVRES`, `INVVENDOR`, `RECEIPT`, `RCVROT`, `TOOLITEM`, `SERVITEM`, `STKTOOL`, `CNTBOOK`, `TOOLINV`, `RETURN`, `MXAPIITEM`, `MXITEM`, `MXINV`, `COMMODITY` | Inventory & Items |
| `MXAPIPO`, `MXAPIPR`, `MXAPICONTRACT`, `MXAPIPC`, `MXAPIINVOICE`, `MXAPIVENDOR`, `MXAPIMR`, `MXAPISHIPMENT`, `MXPO`, `MXPR`, `MXPC`, `MXINVOICE`, `MXVENDOR`, `MXVENDORMSTR` | Purchasing & Contracts |
| `INSP` | Inspections |
| `KPI`, `ANALYTIC`, `NOTIFICATION`, `ALERT`, `BULLETIN`, `WEATHER` | KPI, Analytics & Notifications |
| `MXAPIAHBLTH`, `MXAPIAHDRIVER`, `MXAPIAHFACTOR`, `MXAPIAHHISTORY`, `MXAPIAHMATRIX`, `MXAPIAHMETHOD`, `MXAPIAHRRPLAN`, `MXAPIAHTHRESHOLD`, `MXAPIAHWOD`, `MXAPIAHASSET`, `MXAPIINSIGHT`, `MXAPIPOFANALYSIS`, `MXAPISCORINGRANGE` | Asset Health & Analytics |
| `MXAPIRS` | Reliability Strategies |
| `MXAPISKD` | Scheduler |
| `MXAPIAIO`, `MXAPIMAXAI`, `MXAPIAIDOMAINRULE` | AI & Predictive Maintenance |
| `PLUSGPERMIT`, `PLUSGWASTE`, `PLUSGDEFECT`, `PLUSGINCIDENT`, `PLUSGASSET`, `PLUSGOPERLOC`, `PLUSGORG`, `PLUSGSITE`, `PLUSGWO` | Industry: Oil & Gas |
| `PLUSAMX`, `PLUSACM`, `PLUSAIP` | Industry: Aviation & Asset Mgmt |
| `PLUSD` | Industry: Utilities |
| `ARCGIS`, `ARCMAXRELAT`, `OSLCPLUS`, `PLUSSMAPMANAGER`, `MXMAPMAN`, `MXAPIMAPMAN`, `MXAPILBSLOC` | Spatial & GIS |
| `APPTIO`, `AHEAMSR`, `AHEAMWODETAIL`, `TAMITINT`, `MXASSETPARTIUM`, `MXBIM`, `MASAPI`, `MCI`, `MHAH` | External Integrations |
| `DM` (prefix) | Migration Manager |
| `REP_` (prefix) | Reports |
| `WOS` | Work Order Summary Views |
| *(anything else)* | Configuration & System |

**HTML structure** — one `<h2>` section per domain, objects sorted alphabetically within.
Every object must appear — do not drop any. Five columns per row:

| Column | Content |
|---|---|
| Object Structure | Name linked to `<instance>/maximo/oas3/api.html#/<lowercase>` |
| Description | From MXINTOBJECT |
| Data | Colour-coded badge: `✔ has data` (green) · `○ empty` (yellow) · `✕ no access` (orange) · `⚠ misconfigured` / `⚠ server error` (red) · blank for SKIPPED |
| Example | `► example` link only when `data_status=HAS_DATA`: `<base_url>/os/<name>?lean=1&oslc.pageSize=1&oslc.select=*&apikey=<key>` — embed literal values from `maximo.env`. `—` for all other statuses. |
| Ops | `Read / Write` (green) · `Read-only` (blue) · `Not accessible` (grey) |

Hover on data badges should show the Maximo reason code from the detail column.
Include a header with total/R/W/read-only/not-accessible counts and a data
probe summary line (HAS_DATA · EMPTY · NO_ACCESS · MISCONFIGURED counts).
Footer: "Made with IBM Bob · Data from live instance via /api/apimeta + data probe".

### 3.3 MCP server implementation rules

1. Store all credentials in environment variables — never hardcode.
2. Add `lean=1` to every Maximo API call inside the server.
3. Implement a `preflight_check` tool / startup check: `GET /oslc/whoami?lean=1`.
4. Surface Maximo error details in MCP error responses — do not swallow them.
5. Respect `oslc.select` — return only the fields the tool declares, not `*`.
6. For write tools: document idempotency expectations; use `transactionid` headers.
7. Use `SYNC` + `patchtype: MERGE` for upsert tools that must be idempotent.
8. For MAS v9: use `/api` path + `apikey` header; set `x-public-uri`.

### 3.4 MCP server project structure (Node.js example)

```
maximo-mcp/
  src/
    index.ts          ← MCP server entry point
    maximo-client.ts  ← Maximo REST client (axios / fetch wrapper)
    tools/
      assets.ts       ← Asset-related MCP tools
      workorders.ts   ← Work-order MCP tools
      persons.ts      ← Person MCP tools
      locations.ts    ← Location MCP tools
  .env                ← gitignored — all secrets here
  .env.example        ← committed — placeholder values only
  package.json
  tsconfig.json
  README.md
```

### 3.5 Maximo client wrapper pattern

```typescript
// maximo-client.ts
const BASE = process.env.MAXIMO_BASE_URL!;      // http(s)://<host>/maximo
const APIPATH = process.env.MAXIMO_API_PATH ?? '/api'; // /api for MAS v9
const APIKEY = process.env.MAXIMO_APIKEY!;

async function maximoGet(path: string, params: Record<string, string> = {}) {
  const url = new URL(`${BASE}${APIPATH}${path}`);
  url.searchParams.set('lean', '1');
  for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v);
  const res = await fetch(url.toString(), {
    headers: {
      'apikey': APIKEY,
      'x-public-uri': `${BASE}${APIPATH}`,
    },
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`Maximo ${res.status}: ${body}`);
  }
  return res.json();
}
```

---

## 4. Standalone UI application for Maximo business objects

When the user wants to build a **standalone web UI** to manage Maximo objects
(assets, work orders, persons, etc.) outside the Maximo application itself:

### 4.1 Technology choices

- Framework: React / Vue / Angular — any modern SPA framework |
- HTTP client: `fetch` or `axios`
- Auth: API key stored in environment / runtime config — never in client bundle 
- API proxy: provide a thin backend proxy to avoid CORS issues and to keep the API key server-side
- Design: by default keep it similar to real Maximo GUI design, using IBM Carbon Design System

### 4.2 CORS and API key security

- **Never expose the Maximo API key in browser-side JavaScript bundles.**
- Use a backend proxy (Node.js, Python Flask, etc.) that:
  - Accepts requests from the frontend,
  - Adds the `apikey` header and `x-public-uri` header toward Maximo,
  - Returns only the data the UI needs.

### 4.3 UI data-loading patterns

```
// Paginated asset list
GET /api/os/mxapiasset
  ?oslc.select=assetnum,description,status,siteid
  &oslc.where=siteid="BEDFORD"
  &oslc.orderBy=+assetnum
  &oslc.pageSize=50
  &lean=1
  &collectioncount=1

// Work orders for an asset
GET /api/os/mxapiwodetail
  ?oslc.select=wonum,description,status,reportdate,priority
  &oslc.where=assetnum="P7-L2-M03" and siteid="BEDFORD"
  &oslc.orderBy=-reportdate
  &oslc.pageSize=25
  &lean=1
```

### 4.4 Write operations from the UI

- Use `PATCH` (via `x-method-override`) for updates — the `rest id` comes from
  the collection response (`href` field in each member).
- For status changes: invoke the `wsmethod:changeStatus` action on the member URI.
- For new records: `POST` to the collection URI; read the `Location` response header
  for the new member URI.

### 4.5 Error handling in the UI

- Preserve Maximo HTTP status code and error body — do not flatten to "request failed".
- Distinguish: auth failures (401/403) → redirect to login;
  validation failures (422) → show Maximo's business-rule message;
  server errors (500) → show generic error + log details.
- Never silently retry non-idempotent POSTs.

---

## 5. Automation Scripts

Use Automation Scripts when configuration and standard REST cannot satisfy the
requirement. Scripts run inside Maximo, compile to JVM bytecode, deploy with
**no EAR rebuild and no downtime**.

> **Configuration first, script second.** A bad script runs in the triggering
> thread and slows the app. Always author and **Test** in the Automation Scripts
> app (`GoTo → System Configuration → Platform Configuration → Autoscript`).

**Languages:** Jython 2.7.2 and Nashorn JavaScript — both shipped and supported.

### 5.1 Choose the launch point

| Goal | Launch point |
|---|---|
| Validate/default/calculate on a record's lifecycle | **Object launch point** |
| React to a single field | **Attribute launch point** |
| Reusable action (escalation, workflow, button) | **Action launch point** |
| Boolean for workflow / conditional UI | **Condition launch point** |
| Custom REST endpoint | **Script handler** (`/api/script/<name>`) |
| Scheduled job | **Cron-task script** |
| Transform integration messages | **OS inbound/outbound processing** |

### 5.2 Implicit variables

| Variable | Available in | Purpose |
|---|---|---|
| `service` | All scripts | Errors, logging, HTTP, library calls |
| `mbo` | Object/attribute launch points | The current MBO instance |
| `mboset` | Object/attribute launch points | The current MboSet |
| `request` / `requestBody` | Script handlers | Incoming HTTP request |
| `httpMethod` | Script handlers | GET / POST / PUT / DELETE |
| `ctx` | OS processing scripts | Integration context |

### 5.3 `service` essentials

```python
service.error('grp', 'key', ['param'])  # real-time translated error (not errorkey/errorgroup flags)
service.setWarning('grp', 'key')
service.log('message')                  # per-request log (prefer over print)
service.invokeScript('LIBNAME', 'fn', args)  # call a library script
```

### 5.4 Automation Script rules

- Keep scripts small and focused — one script, one responsibility.
- Use clear names matching the convention `<OBJECT>.<EVENT>` or `<FEATURE>_<PURPOSE>`.
- Document every implicit variable used.
- Do not add unnecessary `save()` / commit calls — the REST framework manages transactions.
- Use `SqlFormat` or parameterized APIs — never concatenate untrusted input into SQL.
- Close/cleanup MboSets when lifecycle management is required by the context.
- Avoid expensive loops over large MboSets.
- Guard field access with `MboConstants.NOACCESSCHECK | MboConstants.NOVALIDATION`
  deliberately — never as a blanket bypass.
- Keep scripts compatible with the scripting engine on the **deployed** Maximo version.

---

### 5.5 Java → Jython conversion guide

When converting existing Maximo Java customization code (processing classes,
field validation classes, action classes) to Jython automation scripts, apply
the patterns below consistently.

#### 5.5.1 Core principle: no imports needed for Maximo APIs

Java code requires explicit class imports. In Jython automation scripts the
Maximo runtime **injects all necessary objects** — `mbo`, `mboset`, `service`,
etc. — as implicit script variables. Do **not** copy Java `import` statements
into Jython scripts; they are unnecessary and clutter the code.

```java
// Java — explicit imports required
import psdi.mbo.MboRemote;
import psdi.mbo.MboSetRemote;
import psdi.mbo.MboConstants;
import psdi.util.MXException;
```

```python
# Jython — no imports needed; mbo, mboset, service are already available
# MboConstants is accessed via the service object or direct attribute reference
```

#### 5.5.2 `MboConstants` — access in Jython

`MboConstants` integer flags are accessed through the `MboConstants` class,
which Jython resolves automatically at runtime inside the Maximo JVM.

```java
// Java
mbo.setValue("STATUS", "WAPPR", MboConstants.NOACCESSCHECK);
mbo.setValueNull("ACTUALFINISH", MboConstants.NOACCESSCHECK);
```

```python
# Jython
from psdi.mbo import MboConstants
mbo.setValue("STATUS", "WAPPR", MboConstants.NOACCESSCHECK)
mbo.setValueNull("ACTUALFINISH", MboConstants.NOACCESSCHECK)

# Common flag combinations:
NOCHECK = MboConstants.NOACCESSCHECK | MboConstants.NOVALIDATION
mbo.setValue("DESCRIPTION", "Updated by script", NOCHECK)
```

> **Rule:** Only import `MboConstants` when you need the integer flags.
> Every other Maximo object (`mbo`, `mboset`, `service`) is already injected.

#### 5.5.3 Field read patterns

```java
// Java
String assetNum   = mbo.getString("ASSETNUM");
int    priority   = mbo.getInt("PRIORITY");
double cost       = mbo.getDouble("TOTALCOST");
boolean isNew     = mbo.isNew();
boolean isNull    = mbo.isNull("ACTUALFINISH");
```

```python
# Jython — same method names, no type declarations
assetNum  = mbo.getString("ASSETNUM")
priority  = mbo.getInt("PRIORITY")
cost      = mbo.getDouble("TOTALCOST")
is_new    = mbo.isNew()
is_null   = mbo.isNull("ACTUALFINISH")
```

#### 5.5.4 Field write patterns

```java
// Java
mbo.setValue("DESCRIPTION", "New value", MboConstants.NOACCESSCHECK);
mbo.setValueNull("ACTUALFINISH", MboConstants.NOACCESSCHECK);
mbo.setValue("PRIORITY", 1, MboConstants.NOACCESSCHECK);
```

```python
# Jython
from psdi.mbo import MboConstants
NOCHECK = MboConstants.NOACCESSCHECK

mbo.setValue("DESCRIPTION", "New value", NOCHECK)
mbo.setValueNull("ACTUALFINISH", NOCHECK)
mbo.setValue("PRIORITY", 1, NOCHECK)
```

#### 5.5.5 Related MboSet traversal

```java
// Java
MboSetRemote relSet = mbo.getMboSet("WOACTIVITY");
relSet.reset();
MboRemote child = relSet.moveFirst();
while (child != null) {
    String taskId = child.getString("TASKID");
    child.setValue("STATUS", "COMP", MboConstants.NOACCESSCHECK);
    child = relSet.moveNext();
}
relSet.close();
```

```python
# Jython — same API, no type declarations, no close() needed for related sets
relSet = mbo.getMboSet("WOACTIVITY")
relSet.reset()
child = relSet.moveFirst()
while child is not None:
    taskId = child.getString("TASKID")
    child.setValue("STATUS", "COMP", MboConstants.NOACCESSCHECK)
    child = relSet.moveNext()
# close() only if you opened the set yourself (not a relationship set)
```

> **Rule:** For relationship sets obtained via `mbo.getMboSet(relName)`, Maximo
> manages lifecycle. Call `close()` only on sets you create explicitly via
> `service.getMboSet(osName, where)`.

#### 5.5.6 Querying for records (`service.getMboSet`)

```java
// Java — SqlFormat for safe parameterized queries
SqlFormat sqf = new SqlFormat(mbo, "assetnum = :1 and siteid = :2");
sqf.setObject(1, "ASSET", "ASSETNUM", assetNum);
sqf.setObject(2, "ASSET", "SITEID", siteId);
MboSetRemote assetSet = service.getMboSet("ASSET", sqf.format());
```

```python
# Jython
from psdi.mbo import SqlFormat

sqf = SqlFormat(mbo, "assetnum = :1 and siteid = :2")
sqf.setObject(1, "ASSET", "ASSETNUM", assetNum)
sqf.setObject(2, "ASSET", "SITEID", siteId)

assetSet = service.getMboSet("ASSET", sqf.format())
assetSet.reset()
asset = assetSet.moveFirst()
if asset is not None:
    desc = asset.getString("DESCRIPTION")
assetSet.close()  # always close sets you opened yourself
```

> **Security rule:** Never concatenate untrusted values into SQL strings.
> Always use `SqlFormat` with positional parameters (`:1`, `:2`, …).

#### 5.5.7 Error and warning handling

```java
// Java
throw new MXException("BMXAA0001E", "WORKORDER", new Object[]{"WO001"});
```

```python
# Jython — use service.error(); never raise raw Python exceptions in scripts
# service.error raises the MXException internally and stops execution
service.error("WORKORDER", "BMXAA0001E", ["WO001"])

# Warning (non-stopping):
service.setWarning("WORKORDER", "BMXAA9999W")

# Logging (not surfaced to user):
service.log("Processing work order: " + mbo.getString("WONUM"))
```

> **Rule:** Always use `service.error()` for business-rule violations.
> Raw Python `raise` or Java `throw` bypass Maximo's message framework and
> produce untranslated stack traces visible to end users.

#### 5.5.8 Conditional logic and null checks

```java
// Java — explicit null checks and type casts
if (mbo.getString("STATUS") != null && mbo.getString("STATUS").equals("WAPPR")) { ... }
if (!mbo.isNull("ACTUALFINISH")) { ... }
```

```python
# Jython — Python truthiness; getString never returns None (returns "" for null)
status = mbo.getString("STATUS")
if status == "WAPPR":
    pass

# isNull is the correct way to check DB null:
if not mbo.isNull("ACTUALFINISH"):
    finish_date = mbo.getDate("ACTUALFINISH")
```

#### 5.5.9 Script handler (custom REST endpoint) pattern

```python
# Script type: Script handler — available at /api/script/MYSCRIPT?lean=1
# Implicit variables: request, requestBody, httpMethod, service

import json

if httpMethod == "GET":
    wonum = request.getQueryParam("wonum")
    if not wonum:
        service.error("SCRIPT", "MISSINGPARAM", ["wonum"])

    woSet = service.getMboSet("WORKORDER", "wonum='" + wonum + "' and siteid='BEDFORD'")
    # WRONG ↑ — never concatenate. Use SqlFormat:
    from psdi.mbo import SqlFormat
    sqf = SqlFormat(None, "wonum = :1 and siteid = :2")
    sqf.setObject(1, "WORKORDER", "WONUM", wonum)
    sqf.setObject(2, "WORKORDER", "SITEID", "BEDFORD")
    woSet = service.getMboSet("WORKORDER", sqf.format())

    woSet.reset()
    wo = woSet.moveFirst()
    if wo is None:
        woSet.close()
        service.error("WORKORDER", "RECORDNOTFOUND", [wonum])

    result = {
        "wonum": wo.getString("WONUM"),
        "description": wo.getString("DESCRIPTION"),
        "status": wo.getString("STATUS"),
    }
    woSet.close()
    # Return JSON via implicit 'responseBody' variable
    responseBody = json.dumps(result)

elif httpMethod == "POST":
    body = json.loads(str(requestBody))
    # … process POST body
```

#### 5.5.10 Object launch point — full pattern

```python
# Script type: Object launch point — SAVE event, WORKORDER object
# Implicit variables: mbo, mboset, service
# Triggered: before save on new/changed work orders

from psdi.mbo import MboConstants

NOCHECK = MboConstants.NOACCESSCHECK | MboConstants.NOVALIDATION

# Only run on new records
if mbo.isNew():
    site = mbo.getString("SITEID")
    if not site:
        service.error("WORKORDER", "BMXAA4711E", [])

    # Default priority to 3 if not set
    if mbo.isNull("PRIORITY"):
        mbo.setValue("PRIORITY", 3, NOCHECK)

    # Stamp the originator
    mbo.setValue("ORIGRECORDCLASS", "WORKORDER", NOCHECK)

# Guard: only run status-change logic when STATUS has changed
if mbo.isModified("STATUS"):
    new_status = mbo.getString("STATUS")
    service.log("WO " + mbo.getString("WONUM") + " status → " + new_status)

    if new_status == "COMP":
        if mbo.isNull("ACTFINISH"):
            from java.util import Date
            mbo.setValue("ACTFINISH", Date(), NOCHECK)
```

#### 5.5.11 Java-to-Jython conversion checklist

When converting a Java class to a Jython automation script:

- [ ] Remove all Java `import` statements; add only `from psdi.mbo import MboConstants` if flags are needed.
- [ ] Replace Java type declarations (`String x = ...`, `int n = ...`) with bare Python assignments.
- [ ] Replace `null` → `None`; replace `true`/`false` → `True`/`False`.
- [ ] Replace `!=` null checks with `mbo.isNull()` for DB-null semantics.
- [ ] Replace `throw new MXException(...)` with `service.error(group, key, params)`.
- [ ] Replace `System.out.println` / log4j calls with `service.log(...)`.
- [ ] Replace Java `while` with Python `while ... is not None:`.
- [ ] Keep all Maximo API method names unchanged — they are Java methods called via Jython's JVM bridge.
- [ ] Add `close()` for every `getMboSet` you open yourself; omit it for relationship sets.
- [ ] Replace every SQL string concatenation with `SqlFormat` parameterized queries.
- [ ] Test in the **Autoscript Test** dialog before wiring to a live event.
- [ ] Confirm the script is compatible with Jython 2.7.2 (no f-strings, no walrus operator, no `match`).

#### 5.5.12 Jython 2.7.2 compatibility constraints

Jython in Maximo runs Python 2.7 semantics **even in MAS 9.x**. These Python 3
constructs **do not work**:

| Python 3 construct | Jython 2.7 alternative |
|---|---|
| `f"hello {name}"` | `"hello " + name` or `"hello %s" % name` |
| `print("x")` | `print "x"` or `service.log("x")` |
| `dict.items()` returns view | Wrap with `list()` if you need a list |
| `str` vs `bytes` distinction | Single `str` type; use `.encode()` sparingly |
| `super()` (no args) | `super(ClassName, self).__init__()` |
| Walrus operator `:=` | Separate assignment statement |
| `match`/`case` | `if`/`elif`/`else` chain |
| Type hints (`x: int`) | Not supported |
| `async`/`await` | Not supported |

> Always test on Jython 2.7.2. Do not assume Python 3 syntax works even if it
> looks valid — silent misbehavior is possible.

#### 5.5.13 Attribute launch point — field-change reaction pattern

```python
# Script type: Attribute launch point — VALIDATE event, WORKORDER.PRIORITY
# Implicit variables: mbo, service, launchPoint (attribute name as string)

from psdi.mbo import MboConstants

priority = mbo.getInt("PRIORITY")

if priority < 1 or priority > 5:
    service.error("WORKORDER", "INVALIDPRIORITY", [str(priority)])

# Cascade: if priority goes to 1, auto-set WOPRIORITY on child tasks
if priority == 1:
    tasks = mbo.getMboSet("WOACTIVITY")
    tasks.reset()
    task = tasks.moveFirst()
    while task is not None:
        task.setValue("WOPRIORITY", 1, MboConstants.NOACCESSCHECK)
        task = tasks.moveNext()
```

#### 5.5.14 Common Maximo Java classes used in scripts

| Java class / method | Purpose | Jython import needed? |
|---|---|---|
| `MboConstants.NOACCESSCHECK` | Skip access check on setValue | `from psdi.mbo import MboConstants` |
| `MboConstants.NOVALIDATION` | Skip validation on setValue | same |
| `MboConstants.READONLY` | Mark field read-only | same |
| `MboConstants.REQUIRED` | Mark field required | same |
| `SqlFormat` | Safe parameterized SQL | `from psdi.mbo import SqlFormat` |
| `MXException` | Raise structured Maximo error | Use `service.error()` instead |
| `java.util.Date` | Current timestamp | `from java.util import Date` |
| `java.util.Calendar` | Date arithmetic | `from java.util import Calendar` |
| `MXServer.getMXServer()` | Get server singleton | `from psdi.server import MXServer` |
| `MXServer.getMXServer().lookup("MXAPIASSET")` | Get a service by name | same |

---

### 5.6 Java → Jython converter — Bob's enrichment step

Converting custom Maximo Java classes into Jython automation scripts uses a two-stage pipeline: Stage 1 is an offline, AST/regex-based Python pre-processor (`scripts/convert_java.py`) that performs deterministic syntax transforms and outputs `<stem>_analysis.json` and `<stem>_draft.py`; Stage 2 is Bob's semantic enrichment step, where Bob interprets class semantics, infers launch point metadata, generates the §9.1 documentation header, polishes edge cases, and writes the final `<ClassName>.py` script.

#### Invocation pattern

When a user requests Java-to-Jython conversion (e.g. *"convert MyClass.java"* or *"create automation script from MyClass.java"*):
1. **Run Stage 1 pre-processor:**
   `python .bob/skills/ibm-maximo-developer/scripts/convert_java.py <path/to/file.java>`
2. **Read Stage 1 outputs:**
   Read `<stem>_analysis.json` and `<stem>_draft.py`.
3. **Follow Stage 2 instructions:**
   Apply the complete enrichment workflow documented in [`.bob/skills/ibm-maximo-developer/CONVERTER_PROMPT.md`](.bob/skills/ibm-maximo-developer/CONVERTER_PROMPT.md).
4. **Write final script:**
   Assemble and write `<ClassName>.py` with the complete §9.1 header block and polished Jython code.

#### Class-type → launch point mapping

Use the `superclass` and `detected_patterns` from `<stem>_analysis.json` to classify the script:

| Superclass matches | Class type | Suggested launch point | Suggested event |
|---|---|---|---|
| `Fld*` / `FldPartial*` / `MboValueAdapter` with single field action | Field validator | Attribute LP | VALIDATE or RUN ACTION |
| `MboValueAdapter` with multi-field dispatch (MULTI_METHOD + equalsIgnoreCase on attribute name) | Multi-attribute field validator | Attribute LP | RUN ACTION — one LP per attribute in the dispatch list |
| Direct `Mbo` subclass | MBO subclass | Object LP | INITIALIZE / SAVE / ADD / DELETE as appropriate |
| `Action` / `ActionImpl` | Action class | Action LP | EXECUTE |
| `CronTask` / `CronTaskInstance` | Cron task | Cron-task script | — |
| `ScriptBean` or REST marker | Script handler | Script handler | — |
| Processing class (no Mbo/Fld parent) | Integration | OS inbound/outbound | — |

> **Note on extracted metadata:** When `maximo_metadata` is populated in the analysis JSON (`HAS_INLINE_METADATA` pattern tag present), always prefer it over inferred values.

---

## 6. Object Structures

When creating or modifying an Object Structure:

- Prefer an existing `MXAPI...` structure when it already satisfies the requirement.
- If a standard structure does not satisfy, **extend/configure** before creating custom code.
- If a custom OS is genuinely required, use Maximo REST automation-script extension points.
- Do **not** casually rename or replace IBM-shipped Object Structures.

**Document every OS you create or change:**
- Primary MBO and every child object + relationship.
- Inbound / outbound direction for each object and attribute.
- Processing classes and automation scripts.
- Queries, actions, security requirements.
- What the OS intentionally exposes — not just what it technically includes.

---

## 7. Performance checklist

Maximo REST calls invoke business-object processing. Apply these on **every** integration:

| Rule | Detail |
|---|---|
| `lean=1` | Always |
| `oslc.select` | Only request needed attributes |
| `oslc.where` | Server-side filter — never fetch-all-then-filter |
| `oslc.pageSize` | Size to what you show; implement pagination |
| Avoid `select=*` | Fetches all attributes + child collections → slow |
| Avoid dot-notation N+1 | `location.description` fires a SQL per row (100 assets = 201 SQLs) |
| `ignorecollectionref=1` | Shrinks list payloads on large OS like `MXAPIWODETAIL` |
| `count=1` | Cheap count; no select needed |
| Limit child collections | Declare explicit child select or omit |
| Bulk loading | Use `SYNC` + `BULK` + `allornothing`; avoid one-record-at-a-time loops |

**Troubleshooting slow calls — check in this order:**
1. Payload size and selected attributes
2. Child object inclusion
3. `oslc.where` filter (is it pushing to the DB?)
4. Page size
5. DB query behavior (enable thread logging)
6. Automation scripts on the OS
7. OS processing classes
8. Maximo server resources
9. Network latency

**Enable thread logging (scoped to your user):**
```
POST /oslc/log/enablelogs        # enables maximo.sql, maximo.oslc, maximo.integration
GET  /oslc/log                   # stream this user's log
POST /oslc/log/disablealllogs
```

---

## 8. Security rules

- **Never hardcode passwords, API keys, or secrets** — use environment variables.
- Send API keys as headers (`apikey: <value>`), not query parameters.
- Never commit credentials to source control.
- Do not log authentication headers or sensitive payload data.
- Respect Maximo security groups and object/attribute-level permissions.
- Test integrations with a **least-privileged account** appropriate for the use case.
- Do not bypass Maximo security to make an integration work — fix the security groups instead.

---

## 9. Documentation requirements

Keep separate markdown file describing every functional block (e.g. MCP server, UI app, automation script etc.)

### 9.1 Automation Script documentation block

For every script, document:
```
Script Name:        <name>
Language:           Jython | Nashorn
Script Type:        Object LP | Attribute LP | Action LP | Condition LP | Script Handler | Cron
Launch Point:       <name and event>
Implicit Variables: <list all used>
Input Parameters:   <name, type, required/optional>
Output/Side Effects: <what changes>
Error Behavior:     <what errors are raised and when>
Version Tested:     MAS 9.x / Manage 8.x
```

### 9.2 MCP tool documentation block

For every MCP tool:
```
Tool Name:          <name>
Description:        <what it does for the LLM>
Maximo OS:          <MXAPIASSET, MXAPIWODETAIL, ...>
HTTP Method + URI:  <GET/POST /oslc/os/...>
Parameters:         <name, type, required/optional, mapping to oslc.where/select>
Returns:            <fields returned>
Error cases:        <Maximo errors surfaced>
Idempotency:        <yes/no, mechanism>
```

---

## 10. Testing rules

Every change must have a test strategy. At minimum:

1. **Happy-path test** — correct input, expected successful response.
2. **Validation / error-path test** — invalid input triggers correct Maximo business-rule error.
3. **Authorization test** — least-privileged account; test that over-privileged access is not required.
4. **Boundary / null / empty-input tests** — especially for Automation Scripts and MCP tools.
5. **Regression test** — existing behavior unaffected by the change.

** After each major function being implemented, test your code appropriately.

### 10.1 REST integration test format

For every REST call under test, record:

```
Test ID:      <T-001>
Preconditions: <Maximo state required>
HTTP Method:  GET | POST | PATCH | DELETE
URL:          /oslc/os/mxapiasset?lean=1&...
Headers:      (show names; replace values with placeholders)
Request Body: <JSON or none>
Expected Status: 200 | 201 | 400 | 401 | ...
Expected Fields: assetnum="P7-L2-M03", status="OPERATING"
Actual Result: PASS / FAIL
Environment:  MAS 9.x, Maximo Manage 8.x
Notes:        <known limitations>
```

Keep all representative requests in a **secret-free form** — replace real API keys,
passwords, hostnames, and customer data with placeholders.

### 10.2 Automation Script testing

- Test in the Automation Scripts app → **Test** dialog before wiring to a live event.
- Exercise both valid and invalid inputs.
- Verify resulting MBO state, related records, status changes, and transaction behavior.
- If logic can be separated from Maximo runtime dependencies, unit-test the pure logic independently.

### 10.3 MCP server testing

- Write unit tests for the Maximo client wrapper (mock HTTP responses).
- Write integration tests against a real or mocked Maximo instance for each MCP tool.
- Test the `preflight_check` tool against a real instance before release.
- Test error propagation: bad API key → correct MCP error; invalid `oslc.where` → surfaced Maximo message.

### 10.4 UI application testing

- Unit-test data transformation functions (mapping Maximo JSON to UI model).
- Integration-test API proxy calls with a mocked Maximo backend.
- Test pagination, empty-result handling, and error states in the UI.

---

## 11. Code quality rules

Before finalizing any Maximo change:

- Remove debug `print` / `console.log` output.
- Remove unused variables and imports.
- Avoid magic strings — define Maximo status codes and attribute names as named constants.
- Use descriptive names consistent with Maximo conventions (`wonum`, `assetnum`, `siteid`).
- Keep functions and scripts focused — one responsibility each.
- Add comments for Maximo-specific behavior that is not obvious from the code.
- Do **not** add comments that merely restate the code.
- Do **not** change unrelated files; do **not** perform broad refactoring unless requested.
- Preserve existing project conventions.

---

## 12. Version awareness

Maximo behavior differs materially across releases. Always distinguish:

- **IBM Maximo Asset Management 7.6.x** (classic on-premise)
- **Maximo Manage within MAS 8.x** (containerized, OpenShift)
- **Maximo Manage within MAS 9.x** (containerized, OpenShift — current)

When an answer depends on version-specific behavior:
- Ask for the target version if unknown and if it materially affects the solution.
- State the version assumption explicitly in code and documentation.
- Never present a version-specific feature as universally available.
- For MAS v9 specifically: expect OIDC/SAML auth, `/api` path, and API-key headless path.

---

## 13. Change management and deployment

Before implementing any change:

1. Identify all Maximo artifacts affected (OS, scripts, security groups, properties).
2. Determine the project's packaging and promotion mechanism (migration manager, scripts, MAS operator config).
3. Document prerequisites and ordering.
4. Provide rollback considerations.
5. Verify the change in a **non-production** environment first.

> For MAS v9 containerized deployments: do not manually edit files inside a running
> container — that is not persistent or supported. Use operator configuration,
> configmaps, or the Maximo admin UI.

---

## 14. Definition of done

A Maximo development task is **not complete** until:

- [ ] The solution uses the appropriate Maximo extension / API mechanism.
- [ ] Every REST example includes `lean=1`.
- [ ] The correct Object Structure has been identified and verified against live metadata.
- [ ] `MXAPI...` conventions have been considered and preferred where applicable.
- [ ] Queries select only required data; large result sets use paging.
- [ ] Security and credentials are handled safely (env vars, no hardcoding, no logs).
- [ ] Error behavior is defined and surfaced correctly.
- [ ] Tests have been executed or documented as pending with a clear strategy.
- [ ] Documentation has been updated per §10.
- [ ] Deployment and rollback considerations are documented.
- [ ] Version assumptions are explicit.
