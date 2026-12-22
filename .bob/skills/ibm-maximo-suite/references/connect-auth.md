# Maximo — Connect & Authenticate (reference)

Full request shapes for reaching a Maximo / MAS instance and proving the
connection before you load anything. All examples assume base URL
`https://<host>/maximo` and the OSLC root `https://<host>/maximo/oslc`.

---

## The two routes

| Route | When | Notes |
|-------|------|-------|
| `/oslc/...` | Native (maxauth), BASIC, FORM auth | The standard route. Security-constrained at the servlet for app-server auth. |
| `/api/...` | App-server auth (SAML / OIDC), incl. **MAS** | Maps to the **same** servlet but is **not** protected by security-constraints, so headless API-key calls get through. Added in `maximouiweb/web.xml` (not present in 7609/7610 — may need to be added there). |

When using `/api`, send `x-public-uri: https://<host>/maximo/api` so the `href`
values in the response JSON point back at `/api` instead of `/oslc`.

---

## Authentication schemes

### Native authentication (maxauth)
Maximo manages the user repository and authenticates the call itself.
```
POST /oslc/login
maxauth: <base64 encoded user:pass>
<no body required>
```
The `maxauth` header value is `base64(userid:password)`.

### LDAP — BASIC
App server validates credentials.
```
POST /oslc/login
Authorization: BASIC <base64 encoded user:pass>
<no body required>
```

### LDAP — FORM
Form-encoded POST to the container's `j_security_check`. Because it's a
form-encoded POST, **URL-encode** the userid and password values. The response
sets a `JSESSIONID` cookie plus LTPA token cookies (on WebSphere/Liberty) — you
**must reuse those cookies** on every subsequent call.

### Session reuse (all schemes)
For every scheme it's recommended to **reuse the authenticated session** by
replaying the session + auth cookies from a successful login response. This
avoids re-authenticating each call and is materially faster — the API was
designed for it.

---

## API keys (the headless / SAML-OIDC path)

API keys are tokens that make REST calls **without** user credentials, in the
context of the user they were created for (all that user's permissions apply).
Key facts:
- API-key calls use a **silent login** — no `MAXSESSION` row, no server-side web
  session, so you do **not** need to call `/oslc/login` first.
- **One API key per user.** Re-running create regenerates it.
- Expiry is in **minutes**; `-1` = never expires. Revoke is the only way to
  invalidate a never-expiring key.
- From **7612** keys are encrypted at storage.

### Create / revoke (as the logged-in user)
```
POST /oslc/apitoken/create      # → { "apikey": "<value>" }   (no username needed — implicit)
POST /oslc/apitoken/revoke      # revoke the caller's key
```

### Admin management via the MXAPIAPIKEY object structure (7611+)
```
POST   /oslc/os/mxapiapikey         # create for a user (userid maps to MAXUSER.USERID)
GET    /oslc/os/mxapiapikey         # list keys
DELETE /oslc/os/mxapiapikey/{id}    # delete a key
```

### Using the key on calls
Prefer the **header** over the query parameter (keeps the secret out of logs):
```
GET /oslc/os/mxapiasset?lean=1
apikey: <the apikey value>
```
Under SAML/OIDC, do this against the `/api` route:
```
GET /api/os/mxapiasset?apikey=<value>&lean=1
x-public-uri: https://<host>/maximo/api
```

### Relevant properties
- `mxe.apikeyforloggedinuser=1` — only the logged-in user may create their own
  key (admin can't create for others).
- `mxe.apikeysysusers` — comma-separated userids blocked from key creation via
  MXAPIAPIKEY (they can still self-create via `/apitoken/create`).
- `mxe.allowexternalapikey=0` — disallow externally-generated key tokens
  (default allows Maximo-generated unique ids only when 0... verify per instance).

---

## Preflight — prove the connection (run before building loaders)

`GET /oslc` returns the API root with links to each of these:

| Call | Returns |
|------|---------|
| `GET /oslc/whoami` | Profile JSON for the logged-in user — **proves auth works.** |
| `GET /oslc/systeminfo` | System info JSON for the instance (date/time, language, calendar) — **proves reachability.** |
| `GET /oslc/products` | Installed add-ons. |
| `GET /oslc/members` | Live Maximo servers (serversession table) → drill into memory, MBO count, threads, DB connections. |
| `GET /oslc/license` | Available license keys per component. |
| `GET /oslc/apimeta` | **Every API-eligible object structure** (usewith = reporting/integration/oslc) + schema + creation URL + authorization app + saved queries. |
| `GET /oslc/apimeta/{osname}` | Same, scoped to one OS (e.g. discover its saved queries). |

If `whoami` returns your user and `apimeta` lists your target OS (e.g.
`MXAPIASSET`), you're clear to generate loaders.

---

## System properties over REST

The `SYSTEM` application service exposes property get/set:
```
GET  /oslc/service/system?action=wsmethod:getProperty&propName=mxe.oslc.webappurl
GET  /oslc/service/system?action=wsmethod:getProperties&propNames=mxe.oslc.webappurl,mxe.apikeyforloggedinuser
POST /oslc/service/system?action=wsmethod:setProperty       # triggers live refresh if allowed
```
Key properties for API work:
- `mxe.oslc.webappurl` — the canonical public base URL (use for `x-public-uri`).
- `mxe.oslc.maxpagesize` / `mxe.oslc.<os>.maxpagesize` — hard cap on page size.
- `mxe.oslc.collectioncount` — if `1`, total counts come back by default (costs
  an extra SQL — leave off and request `collectioncount=1` per call instead).
- `mxe.oslc.idleexpiry` — stable-paging idle expiry (seconds).

---

## MAS (Maximo Application Suite) notes

- MAS **Manage** is the EAM component; the REST API is the same REST/JSON API.
- MAS deployments are typically behind **OIDC/SAML** → use the **`/api` route +
  API key** path above. Native maxauth is usually not available.
- The base URL is the Manage component route (often `https://<manage-host>/maximo`);
  confirm with `mxe.oslc.webappurl`.
- **Object structure names and versions can differ** — always run `GET /oslc/apimeta`
  on the actual MAS instance before assuming `MXAPI*` names.
