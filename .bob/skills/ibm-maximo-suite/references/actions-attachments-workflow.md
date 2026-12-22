# Maximo — Actions, Attachments & Workflow (reference)

How to drive state changes, attach documents, and kick off workflow over REST —
the moves that make a demo's "asset → action" loop visible in the Maximo UI.

---

## Actions

Maximo application services expose annotated methods (`@WSMethod`) as actions.
They act on the MBO referenced by the request URI.

### Discover allowed actions on a record
```
GET /oslc/os/mxapiwodetail?oslc.where=wonum="1001"&oslc.select=allowedactions
```
Returns the web methods available for the root object's service plus actions
registered on the OS (via *Action Definition*), each with its JSON schema, HTTP
method, and invocation name.

### Invoke a service-method action (`wsmethod:`)
Operates on an existing MBO → needs `x-method-override: PATCH`:
```
POST <uri of work order 1001>?action=wsmethod:changeStatus
x-method-override: PATCH
Content-Type: application/json

{ "status": "APPR", "memo": "Auto-approved by demo loader" }
```
Action param names/types come from the Java method signature. Format of the
`action` value is `<actiontype>:<name>` — for `wsmethod` the name is the Java
method name. (Overloaded methods are **not** supported.)

### Scripted actions
Create an automation script (Automation Scripts app → *Create → Script for
Integration*, type **Action Processing**), register it on the OS via *Action
Definition*, then:
```
POST <uri of asset 1001>?action=<SCRIPTNAME>
x-method-override: PATCH
```
The framework commits the transaction after the script runs — the script itself
doesn't commit. Add a `properties` header to get the changed record back.

### Workflow
Initiate a workflow process on a record:
```
POST <uri of asset 1001>?action=workflow:<PROCESSNAME>
x-method-override: PATCH
```
Non-interactive workflows need nothing more. Interactive workflows (assignments,
input, interaction nodes) require **interactive requests** — see below.

### BULK actions
Apply an action across a collection:
```
POST /oslc/os/mxapiwodetail?action=wsmethod:changeStatus
x-method-override: BULK
[ ... per-record payloads ... ]
```
Same response semantics as BULK loads (200 overall; inspect per-record).

---

## Attachments (doclinks)

Documents/files/images attached to a resource. Requires the attachments feature
enabled and the `DOCLINKS` MBO configured as a child on the OS.

### Fetch
```
GET /oslc/os/mxapiasset/{rest id}?lean=1            # record JSON contains a doclinks URL
GET /oslc/os/mxapiasset/{rest id}/doclinks?lean=1   # list attachments (refs + metadata)
GET /oslc/os/mxapiasset/{rest id}/doclinks/{id}     # the actual file content
GET /oslc/os/mxapiasset/{rest id}/doclinks/meta/{id}# the metadata JSON
```

### Create (file)
```
POST /oslc/os/mxapiasset/{rest id}/doclinks
x-document-meta: FILE/Attachments
slug: test.txt
x-document-description: test file

<binary or base64 body — no multipart support>
```
Response `Location` = new attachment URL; response `Link` = its metadata URL.

### Create (URL / WWW)
```
POST /oslc/os/mxapiasset/{rest id}/doclinks
x-document-meta: URL/Attachments
slug: CNN
content-location: www.example.com
x-document-description: example site
```
`x-document-meta` = `<urltype>/<doctype>`. `urltype` (FILE/WWW) is a synonym
domain — safest to **omit it**: with `content-location` present the framework
defaults to WWW, otherwise FILE.

### Inline as part of the resource JSON
Add `<docattr>` with base64 content on create, or read inline with:
```
GET /oslc/os/mxapiasset/{rest id}?inlinedoc=1
```

### Update / delete
No update — **delete + recreate**. Delete:
```
POST /oslc/os/mxapiasset/{rest id}/doclinks/{id}
x-method-override: DELETE
```

---

## Interactive requests

Maximo business logic has `Yes/No/Cancel/OK` interactions. By default REST
requests are **non-interactive** — the server picks the default option. To
supply the choice, make the request interactive (set the interactive request
header/parameter per the docs) so your client can answer the prompt instead of
taking the default path.

---

## Images on resources

```
POST /oslc/os/mxapiasset/{id}?action=system:addimage
x-method-override: PATCH
custom-encoding: base64
slug: <image name in imglib>
content-type: <mime type>

<base64 image bytes>

POST /oslc/os/mxapiasset/{id}?action=system:deleteimage
x-method-override: PATCH
```
