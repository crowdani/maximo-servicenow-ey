---
name: maximo-suite
description: >-
  Connect to, authenticate against, load/query data into, and extend IBM Maximo
  (Maximo Application Suite — Manage / Maximo Asset Management 7.6+) over the
  REST/JSON (OSLC) API, plus author server-side automation scripts. Use this
  whenever the user mentions Maximo, MAS, Maximo Manage, Maximo Application
  Suite, EAM, assets / work orders / locations / meters / PM / inventory, object
  structures (MXAPI*), the /oslc or /api routes, maxauth, Maximo API keys, Mxapi
  loaders, or wants to push synthetic demo data into a Maximo UI or query Maximo
  data programmatically; and whenever the user mentions automation scripts /
  autoscript, launch points (object / attribute / action / condition), the
  scripting framework, Jython or Nashorn scripts in Maximo, the implicit
  `service` / `mbo` variables, MBO / MboSet APIs, library scripts, escalations
  or cron scripting, or wants to customize / extend Maximo behavior with
  scripts; and whenever the user mentions the MAS CLI / mas-cli (`mas install`,
  `mas provision-roks`, `mas update`, `mas upgrade`, `mas backup` / `restore`,
  `mas mirror-images`, `mas must-gather`, `quay.io/ibmmas/cli`, `uvx mas-cli`),
  OpenShift, provisioning / installing / upgrading / backing up a MAS
  environment, operator catalogs, airgap / image mirroring, or wants to stand up
  or operate a Maximo Application Suite platform.
metadata:
  enabled: true
  disable-model-invocation: false
---

# IBM Maximo Suite — Connect · Authenticate · Load · Query

Authoritative, end-to-end guide for getting synthetic context **into** a real
IBM Maximo environment (and reading it back) through the **REST/JSON API**, so
the actual Maximo UI tells the client's story. Grounded in the IBM Maximo REST
API documentation, not guesswork.

> **Golden rule — verify against the live instance.** Object structure names,
> available saved queries, attribute sets, and which auth scheme is enabled
> **differ per deployment**. Before generating loaders against assumed names,
> confirm against the running instance: `GET /oslc/apimeta` (every API-eligible
> object structure + its schema + saved queries) and `GET /oslc/oas?os=MXAPIASSET`
> (OpenAPI/Swagger for a specific OS). The Swagger UI is at `maximo/oas3/api.html`
> and a module index at `maximo/maximomodules.jsp`. Trust those over memory.

> **The #1 cause of "Bob sent me into nirvana" on a Maximo demo is skipping the
> connectivity preflight.** Do §2 *before* writing a single loader. If the user
> has no environment, build **mock-only** (§9) — never block the demo on access.

---

## 1. Mental model — what you are loading into

Maximo is an Enterprise Asset Management system. Its REST API is **resource-based**,
and the resources are **Object Structures** (OS) — server-side views that group a
root business object (MBO) with its children.

| Concept | What it is | Example |
|---------|-----------|---------|
| **MBO** | A Maximo business object (a row of business logic + data) | an `ASSET`, a `WORKORDER`, a `LOCATIONS` |
| **Object Structure (OS)** | An API-enabled view over a root MBO + child MBOs | `MXAPIASSET` (root ASSET + ASSETMETER child), `MXAPIWODETAIL` |
| **Collection URI** | The endpoint for an OS — used to query *and* create | `/oslc/os/mxapiasset` |
| **Member / rest id** | One record in a collection, addressed by a **generated** id (base64-ish, **not** the primary key) | `/oslc/os/mxapiasset/_QkVERk9SRC8xMDAx` |
| **Action** | A service method or script exposed on a resource (status change, workflow) | `?action=wsmethod:changeStatus` |

Commonly-used object structures (the names below are typical out-of-the-box
Manage names — **always confirm with `GET /oslc/apimeta`**, especially on MAS):

| OS | Root | Use in a demo |
|----|------|---------------|
| `MXAPIASSET` | ASSET (+ ASSETMETER, ASSETSPEC) | asset hierarchy, meter readings, predictive scores |
| `MXAPIOPERLOC` / `MXAPILOCATIONS` | LOCATIONS | location hierarchy (plant→zone→line) |
| `MXAPILOCSYSTEM` | LOCSYSTEM | the systems that scope a location hierarchy |
| `MXAPIWODETAIL` | WORKORDER (+ WPLABOR, WPMATERIAL) | work-order history, status changes, dispatch |
| `MXAPIITEM` / `MXAPIINVENTORY` | ITEM / INVENTORY | spare parts, storerooms, balances |
| `MXAPIPM` | PM | preventive-maintenance schedules |
| `MXAPILABOR` / `MXAPIPERSON` | LABOR / PERSON | technician roster, skills, shifts |
| `MXAPIMETER` | METER | meter definitions |
| `MXAPIQUERYTEMPLATE` | QUERYTEMPLATE | reusable query/select definitions |
| `MXAPIAPIKEY` | MAXAPIKEY | admin create/list/revoke API keys (7611+) |

> The "new" REST/JSON APIs ship from Maximo **7.6.0.2** onward and are the same
> code base as the OSLC APIs but **lean** (no namespaced JSON). Always send
> **`lean=1`** (see §4).

---

## 2. Connect & preflight (DO THIS FIRST)

Every later step assumes you can reach the instance and authenticate. Confirm
all three before generating loaders. Keep all secrets in a gitignored `.env`;
pass via `"$VAR"` so they stay out of shell history and code.

### 2.1 Find the base URL and route
- **Base URL** is typically `https://<host>/maximo`. The OSLC root is
  `https://<host>/maximo/oslc`. The canonical public base is the Maximo property
  **`mxe.oslc.webappurl`** — fetch it (once authenticated, §6 of the reference)
  with `GET /oslc/service/system?action=wsmethod:getProperty&propName=mxe.oslc.webappurl`.
- **Two routes to the same servlet:**
  - **`/oslc/...`** — the standard route. Works for **native (maxauth)** and
    basic/form auth.
  - **`/api/...`** — an unprotected mapping to the same servlet, added for
    **app-server-secured deployments (SAML / OIDC)** so headless API-key calls
    are not blocked by the security-constraint. **On MAS, SAML/OIDC is common —
    expect to use `/api` + an API key.** Add header
    `x-public-uri: https://<host>/maximo/api` so returned `href`s point at `/api`.

### 2.2 Pick the auth scheme (match the deployment)
See **[references/connect-auth.md](references/connect-auth.md)** for full request
shapes. Summary:

| Deployment | Scheme | How |
|-----------|--------|-----|
| Native Maximo auth | **maxauth** | `POST /oslc/login` with header `maxauth: <base64(user:pass)>` |
| LDAP via app server | **BASIC** | `Authorization: BASIC <base64(user:pass)>` |
| LDAP via app server | **FORM** | form-encoded POST to `j_security_check`; reuse `JSESSIONID` + LTPA cookies |
| SAML / OIDC (incl. **MAS**) | **API key** via `/api` | create a key, then send header `apikey: <value>` on `/api/...` calls |

**API keys** are the most reliable path for headless loaders, and the *only*
practical path under SAML/OIDC:
```
POST /oslc/apitoken/create     # as the logged-in user → returns { apikey: ... }
POST /oslc/apitoken/revoke     # revoke it
```
One key per user; expiry is in minutes (`-1` = never). Admin can manage keys for
others via the `MXAPIAPIKEY` OS. **Send the key as the `apikey` *header*, not a
query param** (keeps it out of logs).

### 2.3 Verify connectivity — the three preflight calls
Run these (with `lean=1`) and confirm 200s **before** building anything:
```
GET /oslc/whoami        # who am I? proves auth works → returns the user profile
GET /oslc/systeminfo    # server date/time, language, calendar → proves the instance is reachable
GET /oslc/apimeta       # every API-eligible object structure + schema + saved queries
```
`GET /oslc` itself returns the API root with links to `systeminfo`, `whoami`,
`products`, `members`, `license`, `apimeta`. If `whoami` returns your user, you
are connected; if `apimeta` lists `MXAPIASSET`, your target OS exists. **Now**
you can generate loaders with confidence.

### 2.4 .env scaffold for a Maximo loader
```bash
MAXIMO_BASE_URL=https://<host>/maximo      # no trailing slash
MAXIMO_ROUTE=/oslc                         # or /api for SAML/OIDC (MAS)
MAXIMO_AUTH=apikey                          # apikey | maxauth | basic | form
MAXIMO_APIKEY=                              # if apikey
MAXIMO_USER=                                # if maxauth/basic/form
MAXIMO_PASSWORD=
MAXIMO_PUBLIC_URI=                          # = MAXIMO_BASE_URL + MAXIMO_ROUTE, for x-public-uri
DEMO_MODE=mock                              # mock | live
```

---

## 3. The loading lifecycle

Follow this order. Reference data (locations, items, persons) must exist before
the records that point at it (assets reference locations; work orders reference
assets).

```
preflight (§2) → confirm OS names via apimeta → generate data (industry-shaped)
   → load reference data (locations, items, labor) → load assets + hierarchy
   → load meters / readings → load work-order history → apply status via actions
   → verify (query it back) → reset (if re-running)
```

### 3.1 Create a resource — POST to the **collection** URI
```
POST /oslc/os/mxapiasset?lean=1
Content-Type: application/json

{ "assetnum": "P7-L2-M03", "description": "High-speed filler", "siteid": "BEDFORD" }
```
The response carries a **`Location`** header with the new member URI. To get the
created record back in the response (avoid an extra GET), add a **`properties`**
header (same syntax as `oslc.select` — prefer a named set over `*` for performance):
```
properties: assetnum,status,description
```

### 3.2 Update — POST to the **member** URI with method override
```
POST /oslc/os/mxapiasset/{rest id}?lean=1
x-method-override: PATCH
properties: assetnum,status

{ "description": "test asset desc" }
```
The `{rest id}` is the **generated** id from the create `Location` header or a
collection query — not the primary key.

### 3.3 Children — MERGE vs REPLACE
Add `patchtype: MERGE` to match child rows by primary key and **update-or-add**
them. **Without `MERGE` (the default REPLACE), children not in the payload are
deleted.** This bites loaders that re-send a parent with a partial child list.
```
POST /oslc/os/mxapiasset/{rest id}?lean=1
x-method-override: PATCH
patchtype: MERGE
```

### 3.4 SYNC — load by primary key without knowing the rest id
Ideal for **idempotent loaders**: identify by primary keys; PATCH if the record
exists, create if it doesn't.
```
POST /oslc/os/mxapiasset?lean=1
x-method-override: SYNC
patchtype: MERGE
```

### 3.5 BULK — many records / operations in one transaction
The fastest way to seed a demo. POST a **JSON array** to the collection URI;
each element carries an `_action` (`Add` / `Update` / `Delete`).
```
POST /oslc/os/mxapiasset?lean=1
x-method-override: BULK

[ { "_data": {...}, "_action": "Add" }, { "_data": {...}, "_action": "Update" } ]
```
**Critical:** BULK returns HTTP **200 even when individual records fail** — you
**must inspect each element** of the response array for per-record status/errors.
Add `allornothing: 1` to make the whole batch roll back if any record fails.

### 3.6 Delete
```
DELETE /oslc/os/mxapiasset/{rest id}        # → 200 OK
POST   /oslc/os/mxapiasset/{rest id}        # alt for browsers that block DELETE
x-method-override: DELETE
GET    /oslc/os/mxapiasset/{rest id}?action=system:candelete   # check first
```
Deleting an MBO cascades to its dependent children inside Maximo.

### 3.7 Idempotency for disconnected loaders
On flaky networks a request can commit but the response is lost. Send a
client-generated **`transactionid`** header on create/update/delete; a replay
with the same id is rejected with **409 Conflict** (default 5-minute window).
Use this to make loader retries safe.

Full create/update/child/bulk/sync mechanics and payload examples:
**[references/data-model-loading.md](references/data-model-loading.md)**.

---

## 4. Querying it back (verify the load / drive the demo)

Always send **`lean=1`**. Query parameters operate on a collection URI:

| Need | Parameter | Example |
|------|-----------|---------|
| Pick attributes | `oslc.select` | `oslc.select=assetnum,location,description,status` |
| Child attributes | `child{...}` | `oslc.select=assetnum,assetmeter{*}` |
| Related (1:1) dot | `rel.attr` | `oslc.select=assetnum,location.description` |
| Related (1:n) rel | `rel.<name>{...}` | `oslc.select=assetnum,rel.openwo{wonum,description}` |
| Filter | `oslc.where` | `oslc.where=status="OPERATING" and location.status="OPERATING"` |
| Sort | `oslc.orderBy` | `oslc.orderBy=-changedate,+assetnum` (URL-encode `+`) |
| Page | `oslc.pageSize` | `oslc.pageSize=10` |
| Total count | `collectioncount=1` | with the page request |
| Count only | `count=1` | no `oslc.select` — cheapest |
| Saved query | `savedQuery=` | `savedQuery=ITSTOCK` (discover via `GET /oslc/apimeta/mxapiasset`) |
| Aggregation | `gbcols=` | `gbcols=siteid,count.*,avg.totalcost` |
| Distinct | `distinct=` | `distinct=siteid` |
| Class spec search | `attributesearch=` | `attributesearch=[SPEED:>=50]` |
| Timeline | `tlrange`/`tlattribute` | `tlrange=-3M&tlattribute=reportdate` |
| Traverse to set | `/{id}/<relation>` | `GET /oslc/os/mxapiasset/{id}/openwo` |

`oslc.where` is **data-type sensitive**: double-quote strings and ISO dates,
bare numerics/booleans (`priority in [1,2,3]`, `linear=false`), `attr=*` for
not-null, `attr!="*"`... for is-null. Full query cookbook (child filtering,
query templates, group-by ranges, location/GL hierarchies):
**[references/query-cookbook.md](references/query-cookbook.md)**.

---

## 5. Actions, attachments, workflow

- **Actions** — discover allowed ones with `GET .../mxapiwodetail?...&oslc.select=allowedactions`,
  then invoke on a member: `POST <member uri>?action=wsmethod:changeStatus`
  with `x-method-override: PATCH`. Scripted actions: `?action=<SCRIPTNAME>`.
  Workflow: `?action=workflow:<PROCESS>`. BULK status changes are supported via
  `?action=wsmethod:changeStatus` + `x-method-override: BULK`.
- **Attachments (doclinks)** — `GET .../{id}/doclinks` lists; create with
  `POST .../{id}/doclinks` + headers `x-document-meta`, `slug`,
  `x-document-description` (binary or base64 body); inline with `inlinedoc=1`.
  No update — delete + recreate.

Details: **[references/actions-attachments-workflow.md](references/actions-attachments-workflow.md)**.

---

## 6. Automation scripting (extend Maximo server-side)

When the client's story needs **logic** the REST API can't express by
configuration — a validation, a calculated field, a custom action, a dynamic
filter, an integration transform — write an **automation script** instead of
Java. Scripts run *inside* Maximo when an event fires, compile to JVM bytecode,
and deploy with **no EAR rebuild and no downtime** — ideal for shaping demo
behavior on a live instance.

> **Configuration first, script second.** Prefer a saved query / `oslc.where`,
> a DB-Config default, `?action=wsmethod:changeStatus`, or a Maximo formula
> before scripting. A script is custom code: it runs in the triggering thread, so
> a bad one slows the app. Always author + **Test** in the Automation Scripts app
> (`GoTo → System Configuration → Autoscript`) before wiring it to a live event.

**Languages:** Jython 2.7.2 (a.k.a. Python) and Nashorn JavaScript, both shipped
and supported. The implicit **`service`** object (in every script) wraps
errors/warnings, logging, HTTP, MIF, and library calls; the implicit **`mbo`** /
**`mboset`** give you the record(s) in context.

```python
# Object launch point — On Add: real-time, translated validation
if atype_internal == 'FLEET' and not anum.startswith('FL'):
  service.error('asset', 'invalidassetprefix', ['FL'])
```

**Pick the point by what you're customizing:**

| Want to… | Use |
|----------|-----|
| Validate / default / calc on a record's lifecycle | **Object launch point** (init / app-validate / save / can-add / can-delete) |
| React to one field (validate / action / init / lookup) | **Attribute launch point** |
| Reusable action for escalation / workflow / button | **Action launch point** |
| Boolean for a workflow / conditional-UI condition | **Condition launch point** |
| Default on create / on duplicate / smart relation / role / error | **special named scripts** (`OBJECT.NEW`, `OBJECT.DUPLICATE`, `script:<name>` relation, `MAXROLE.<role>`, `MXERR.<grp>.<key>`) |
| Custom REST endpoint, dynamic `oslc.where`, computed select attr, OS action | **REST/integration scripts** — invoked over the same `/oslc` or `/api` route (§2) |
| Transform/skip inbound or outbound integration messages | **OS inbound/outbound, publish-channel & endpoint exit scripts** |
| Scheduled job not tied to an object | **cron-task script** (escalation for object-based) |

`service` essentials: `service.error(grp,key[,params])` (real-time, translated —
**not** the deprecated `errorkey`/`errorgroup` flags), `service.setWarning(...)`,
`service.log(...)` (real-time; beats `print`), `service.invokeScript(name,fn,args)`
(library scripts), `service.httpget/httppost...`, `service.invokeChannel(...)`.
Guard read-only/validation with `MboConstants` (`mbo.NOACCESSCHECK|mbo.NOVALIDATION`)
or the variable binding-metadata flags — deliberately, not as a blanket bypass.

Details (load on demand): **[references/scripting-launchpoints.md](references/scripting-launchpoints.md)**
(launch points, events, implicit variables, special named scripts) ·
**[references/scripting-service-mbo-api.md](references/scripting-service-mbo-api.md)**
(`service` catalog, MBO/MboSet API, MboConstants, library scripts, transaction
hygiene) · **[references/scripting-rest-integration.md](references/scripting-rest-integration.md)**
(REST script handler, OS query/action/select, inbound/outbound OS processing,
publish-channel & endpoint exits, cron, formula, MMI) ·
**[references/scripting-test-debug.md](references/scripting-test-debug.md)**
(Test dialog + object path, logging, performance best-practice checklist).

---

## 7. Provision & operate the MAS platform (the `mas` CLI)

Everything above works *inside* a running Maximo. The **MAS CLI** is a different
layer — it **stands up and operates the platform itself** on OpenShift: provision
the cluster → install MAS + apps → configure → update / upgrade → back up /
restore → mirror images for airgap → debug → uninstall. It's the **real** answer
to "I have no environment" (the other being mock-only, §9).

Two ways to run it; it acts on the **currently-connected OpenShift cluster**
(`oc login` first), and mounts your home dir for license/config files:
```bash
docker run -ti --rm -v ~:/mnt/home --pull always quay.io/ibmmas/cli mas install   # container (full)
uvx mas-cli install                                                                # standalone (subset)
```

| Need | Command |
|------|---------|
| Get a cluster | `mas provision-roks` / `provision-aws` / `provision-fyre` |
| Install MAS + apps | `mas install` (RBAC first via `mas pre-install` on 9.2+ without cluster-admin) |
| Standalone AI Service | `mas aiservice-install` |
| Patch level (whole cluster, within channel) | `mas update -c <catalog>` |
| Feature release (one instance, new channel, n-1) | `mas upgrade --mas-instance-id <id>` |
| Back up / restore (Tekton; MAS 9.1.x, CLI ≥ v19) | `mas backup` / `mas restore` |
| Airgap | `mas mirror-images` + `mirror-redhat-images` → `mas configure-airgap` |
| Diagnose / tear down | `mas must-gather` · `mas debug` · `mas uninstall` |

Key facts: install needs an **IBM entitlement key** + **`entitlement.lic`** +
**RWO/RWX** storage; you choose a curated **operator catalog** version (e.g.
`v9-260527-amd64`) and a **channel**. The interactive `install` prints the exact
**non-interactive command** to repeat it — capture it for the runbook. Provision
≈1h, install ≈2–3h (runs as a Tekton pipeline *in* the cluster). For pre-sales,
this is how you give a demo a real MAS instance; or BYO an existing EAM 7 DB and
let `mas install` migrate the schema (`--manage-jdbc workspace-application` +
`--additional-configs`).

Full command catalog, install flags & gotchas (app dependency ordering, admin
modes, routing, BYO vs `--db2-manage`), update-vs-upgrade, backup/restore
scenarios, airgap/mirroring sizing, EAM→MAS migration, and static versioning:
**[references/mas-cli-platform-ops.md](references/mas-cli-platform-ops.md)**.

---

## 8. Debug & performance

When a load or query misbehaves, turn on **thread logging** scoped to your user
(no server noise from others):
```
POST /oslc/log/enablelogs        # body sets maximo.sql, maximo.oslc, maximo.integration loggers
GET  /oslc/log                   # stream this user's log to the browser
POST /oslc/log/disablealllogs
```
Or via the **Logging** app → *Configure Custom Logging → Thread Logging*,
context **`OSLC`**, user = the personid. A file `OSLC_XXXXX.log` appears in the
app-server working directory with every SQL the call generated.

**Performance traps that make demos crawl** (full list in the reference):
avoid `oslc.select=*` and `properties:*`; watch dot-notation N+1 (`location.description`
fires a SQL per row — 100 assets = 201 SQLs); size `oslc.pageSize` to what you
show; use `count=1` for counts; `ignorecollectionref=1` to shrink list payloads
on big OS like `MXAPIWODETAIL`.

Common failures → fixes: **[references/troubleshooting-performance.md](references/troubleshooting-performance.md)**.

---

## 9. No environment? Build mock-only (don't block the demo)

If the user can't yet reach a Maximo instance (no MAS reservation, creds pending,
SAML wall), **do not stall**. Produce the full demo as **mock-only**:
- Generate all industry-shaped data files (assets, locations, WOs, meters) in the
  **exact JSON shapes the loaders will POST** — so the same files load live later
  with zero changes.
- Write the loaders with a `--mock` flag that validates payloads against the OS
  schema locally and prints what *would* be sent, plus a `--dry-run`.
- Document the **exact preflight + connect steps** (§2) in the README so the SE
  can flip `DEMO_MODE=live` the moment access lands.
- State the maturity posture honestly: **mock-only until connectivity verified.**

This is the right default for the infrastructure-builder mode and unblocks the
tester immediately while the platform access is sorted out.

If the user instead wants to **stand up a real environment**, that's the `mas`
CLI (§7) — `provision-roks` → `install` (≈1h + ≈2–3h). Mock-only unblocks *today*;
the CLI gives a live instance to flip to once it's ready.

---

## 10. References (load on demand)

| File | Contents |
|------|----------|
| [references/connect-auth.md](references/connect-auth.md) | All auth schemes (maxauth/basic/form/apikey), `/oslc` vs `/api`, SAML/OIDC headless path, API-key lifecycle, system properties, `whoami`/`systeminfo`/`apimeta` preflight |
| [references/data-model-loading.md](references/data-model-loading.md) | Object structures, create/update/PATCH, MERGE vs REPLACE children, SYNC, BULK (+ response inspection), delete, `transactionid` idempotency, loader design rules |
| [references/query-cookbook.md](references/query-cookbook.md) | select/where/orderBy/paging, child & rel notation, saved queries, query templates, group-by aggregation, distinct, attribute search, timeline, location & GL hierarchies |
| [references/actions-attachments-workflow.md](references/actions-attachments-workflow.md) | `allowedactions`, wsmethod/scripted/workflow actions, BULK actions, doclinks attachments, interactive requests |
| [references/troubleshooting-performance.md](references/troubleshooting-performance.md) | Thread logging, OSLC log streaming, the performance trap catalog, common error → fix table, OAS/Swagger discovery |
| [references/scripting-launchpoints.md](references/scripting-launchpoints.md) | Automation-script engine/artifacts, variables & bindings, full implicit-variable tables, every launch point (object/attribute/action/condition) with events & examples, special named scripts (.NEW/.DUPLICATE/relation/MAXROLE/MXERR), UI/YNC, formula functions |
| [references/scripting-service-mbo-api.md](references/scripting-service-mbo-api.md) | The `service` function catalog (error/warn/log/HTTP/MIF/JSON/library), MBO & MboSet API patterns, MboConstants & synonym-domain internal values, library scripts, transaction/cleanup/`count()` hygiene |
| [references/scripting-rest-integration.md](references/scripting-rest-integration.md) | REST Script Handler (`/api/script/<name>`) + security, OS query/action/`script.<name>` select scripts, OS inbound/outbound (`ctx`) processing, publish-channel & endpoint/HTTP/WS/JMS exit scripts, cron-task scripts, MMI apilets |
| [references/scripting-test-debug.md](references/scripting-test-debug.md) | The Test dialog + Object Path syntax, autoscript/per-script logging & dedicated appender, `service.log` vs `print`, deactivate-to-isolate, the scripting performance best-practice checklist |
| [references/mas-cli-platform-ops.md](references/mas-cli-platform-ops.md) | The `mas`/`mas-cli` platform tool: container vs uvx, prerequisites (entitlement key, license, catalog), full command catalog, provision-roks/aws/fyre, `install` flags & gotchas (app ordering, admin modes, routing, BYO/`--db2-manage`), update-vs-upgrade, backup/restore, airgap mirroring + `configure-airgap`, must-gather/debug, EAM→MAS migration, static versioning |

### Canonical external resources
- **Maximo REST API docs:** https://ibm-maximo-dev.github.io/maximo-restapi-documentation/
- **Automation scripting docs:** https://ibm-maximo-dev.github.io/maximo-autoscript-documentation/
- **Automation script REST handlers:** https://ibm-maximo-dev.github.io/maximo-autoscript-documentation/rest/scripthandler
- **Implicit variables (Manage docs):** https://www.ibm.com/docs/en/maximo-manage/8.2.0?topic=scripts-implicit-variables
- **Per-instance OpenAPI:** `GET <base>/oslc/oas?os=<OSNAME>` · Swagger UI `<base>/oas3/api.html` · module index `<base>/maximomodules.jsp`

**Always prefer `GET /oslc/apimeta` and the instance's own OAS over memory** for
object structure names, attributes, and saved queries — they vary per deployment
and per MAS version.
