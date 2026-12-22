# Maximo — Data Model & Loading (reference)

How to create, update, and bulk-load records through object structures. All
examples send `lean=1`. Member URIs use a **generated rest id**, never the
primary key.

---

## Create

Create against the **collection** URI (same URI you query):
```
POST /oslc/os/mxapiasset?lean=1
Content-Type: application/json

{ "assetnum": "P7-L2-M03", "description": "High-speed filler", "siteid": "BEDFORD" }
```
The response includes a **`Location`** response header with the new member URI.
To return the created record in the response body (skip the extra GET), add a
**`properties`** request header — it follows the same syntax as `oslc.select`:
```
properties: assetnum,status              # named set (preferred)
properties: *                            # everything (avoid unless you need it — perf)
```

## Update (PATCH)

POST to the **member** URI with `x-method-override: PATCH`:
```
POST /oslc/os/mxapiasset/{rest id}?lean=1
x-method-override: PATCH
properties: assetnum,status

{ "description": "test asset desc" }
```
Get the rest id either from a collection query (`href` of each member) or from
the `Location` header of the create.

## Children — MERGE vs REPLACE

Child objects are nested arrays named after the child MBO (e.g. `assetmeter`).

- **`patchtype: MERGE`** — match each child row by primary key; update matches,
  add the rest. Existing children **not** in the payload are **kept**.
- **Default (REPLACE)** — children not in the payload are **deleted**. A parent
  with 3 children + a payload of 2 children → ends with just those 2.

```
POST /oslc/os/mxapiasset/{rest id}?lean=1
x-method-override: PATCH
patchtype: MERGE
properties:*

{ "assetmeter": [ { "metername": "VIB-01", "lastreading": 4.2 } ] }
```
Updating a specific child: include its **primary keys** in the child object, or
reference it by its child `href`/local URI. Delete a single child with a child
`_action: Delete` (or `DELETE <child localuri>` — the local URI, not the
anchored href).

## SYNC — load by primary key without the rest id

Identify the record by its primary keys; PATCH if it exists, create if not.
The idempotent loader's friend.
```
POST /oslc/os/mxapiasset?lean=1
x-method-override: SYNC
patchtype: MERGE

{ "assetnum": "P7-L2-M03", "siteid": "BEDFORD", "description": "..." }
```
Equivalent to PATCHing the member URI, but you don't need to know the rest id.

## BULK — many records / mixed operations in one call

POST a **JSON array** to the collection URI. Each element is like a create
object plus an `_action` (`Add` / `Update` / `Delete`).
```
POST /oslc/os/mxapiasset?lean=1
x-method-override: BULK

[
  { "_data": { "assetnum": "A1", "siteid": "BEDFORD", "description": "New Description" }, "_action": "Update" },
  { "_data": { "assetnum": "A2", "siteid": "BEDFORD", "description": "New Asset 100" },   "_action": "Add" },
  { "_data": { "assetnum": "A3", "siteid": "BEDFORD" },                                   "_action": "Delete" }
]
```
**Behavior you must handle:**
- The processing **commits per resource**.
- The overall HTTP status is **200 even when individual records fail** — the
  only non-200 cases are a structurally invalid request (bad JSON) or a
  request-level error (auth failed). **Parse the response array** and check each
  element's status/error (e.g. a per-record `400` with `BMXAA…E` message vs a
  `201` with a `Location`).
- **`allornothing: 1`** — if any record fails, **nothing** commits (whole batch
  rolls back).
- BULK also supports actions, e.g. `POST /oslc/os/mxapiwodetail?action=wsmethod:changeStatus`
  + `x-method-override: BULK`.

Example success element / error element shapes:
```
# success                              # error
{ "_responsedata": {                   { "_responsedata": {
    "rdf:resource": ".../mxapiasset/_VE…" } }   "Error": { "message": "BMXAA4153E - … not a valid site", "statusCode": "400" } } }
```

## Delete

```
DELETE /oslc/os/mxapiasset/{rest id}                 # → 200 OK
POST   /oslc/os/mxapiasset/{rest id}                 # alt when DELETE is blocked (proxies/browsers)
x-method-override: DELETE
GET    /oslc/os/mxapiasset/{rest id}?action=system:candelete   # 200 ⇒ deletable (app MBO must implement canDelete)
```
Deleting an MBO cascades to dependent children inside Maximo (the API just calls
the MBO's delete routine).

## Idempotency — `transactionid`

For disconnected/retrying loaders: send a unique, client-generated
`transactionid` header on create/update/delete. If the server already committed
a request with that id, the replay is rejected with **409 Conflict** (default
5-minute window, controlled by an escalation). Prevents duplicate inserts when a
response is lost mid-commit.

---

## Loader design rules (for demo data into Maximo)

1. **Preflight first** (connect-auth.md §preflight). Never write a loader before
   `whoami` + `apimeta` succeed.
2. **Confirm OS + attribute names** against `GET /oslc/apimeta/{os}` or the OAS —
   do not hardcode assumed `MXAPI*` names.
3. **Order by dependency**: locations → items/storerooms → labor/persons → assets
   (reference locations) → meters/readings → work orders (reference assets/items)
   → status changes via actions.
4. **Use SYNC + `patchtype: MERGE`** so re-running is idempotent without tracking
   rest ids; or BULK with `transactionid` for throughput.
5. **Always inspect BULK responses** element-by-element; never assume 200 = success.
6. **Send `lean=1`** everywhere; request a **named `properties`** set, not `*`.
7. **`--mock` / `--dry-run`**: validate payloads locally and print them; flip to
   live by changing only the base URL + credentials (the JSON shapes don't change).
8. **`--verify`**: after load, query the data back (query-cookbook.md) and assert
   counts/values — e.g. `GET /oslc/os/mxapiasset?count=1&oslc.where=siteid="BEDFORD"`.
9. **Backoff on 4xx/5xx**; surface `BMXAA…` messages as readable remediation, not
   stack traces.
