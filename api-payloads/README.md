# Maximo API payloads: Resilient Railway demo

One annotated JSON file per Maximo call the demo apps make (`apps/rr.py` through `apps/mx.py`).
Start with [`00-conventions.json`](00-conventions.json): headers, URL patterns, how to decode an `href`, and the full ID chain.

## File anatomy
```
call / purpose / used_by_app   what it is and which function in apps/rr.py makes it
request   { method, url, headers, query, body }     {{BASE}} and {{MAXIMO_APIKEY}} are placeholders
response  { status, source, body }     source = LIVE (real output, trimmed) or SHAPE (documented return)
_annotations.ids   each ID/key field: what it is, what it links to, and which earlier call gives it to you
_annotations.notes caveats
```
JSON has no comments, so annotations live under the `_annotations` key. Strip it before sending anything.
`LIVE` samples come from real records: asset 9001040992, incident 1032 and 1035, WO 19281 and 19288, permit 1006.

## The ID chain
```
asset.assetnum 9001040992 --(sensor = assetnum-S3)--> RAILTEMP / LATMOVE meters
   └─ incident.ticketid 1035 (assetnum)
        ├─ worklog   recordkey=1035, class=INCIDENT   (RR-DECISION, RR-REASSESS, RR-APPROVAL, RR-CLOSURE)
        ├─ SR        origrecordid=1035, origrecordclass=INCIDENT
        └─ WO wonum 19288   origrecordid=1035, origrecordclass=INCIDENT
             ├─ tasks      parent=19288 (own wonum 19289.., taskid 10..60)
             ├─ worklog    recordkey=19288, class=WORKORDER   (RR-PLAN, RR-SIGNOFF, RR-DEFECT)
             ├─ permit     plusgpermitworknum -> permitworknum 1006
             ├─ job plan   jpnum JP-CWR-04
             ├─ labtrans   refwo=19288, laborcode -> labor
             ├─ matusetrans itemnum + storeloc + binnum -> inventory
             └─ follow-up WO  origrecordid=19288, origrecordclass=WORKORDER
```

## Calls in lifecycle order
| Stage | Call | File |
|---|---|---|
| Detect | asset + limit/prediction | `asset/01`, `asset/02`, `asset/03`, `asset/08` |
| Detect | sensor read / create / push reading | `asset/04`, `asset/05`, `asset/06`, `asset/07` |
| Detect | raise event | `incident/03` |
| Judge | list/get event, history, evidence | `incident/01`, `incident/02`, `incident/05`, `workorder/15`, `workorder/16`, `asset/09` |
| Judge | record decision, escalate | `worklog/02`, `incident/04` |
| Plan | permit, inventory, job plan, labour | `supporting/permit-get`, `permit-create-and-walk`, `inventory`, `jobplan`, `labor` |
| Plan | create WO, add plan, approve | `workorder/07`, `workorder/08`, `workorder/09`, `worklog/02` (RR-PLAN) |
| Deliver | task list, start, steps, material, labour, photos | `workorder/04`, `02`, `03`, `09`, `10`, `11`, `12`, `17` |
| Deliver | defect / follow-up, stop | `workorder/13`, `workorder/14`, `worklog/02`, `workorder/09` (DEFERRED) |
| Deliver | complete (sign-off) | `workorder/09` (COMP), `worklog/02` (RR-SIGNOFF) |
| Reassess / Authorise | reassess SR, approval | `supporting/sr-list-for-event`, `worklog/01`, `worklog/02` |
| Close | close WO, resolve event | `workorder/09` (CLOSE), `incident/04` (RESOLVED, CLOSED), `worklog/02` (RR-CLOSURE) |
| Improve | proposal | `supporting/sr-create-proposal` |
| Invest | decision | `supporting/sr-create-investment-decision` |
| History | asset WO history | `workorder/05`, `workorder/06` |

## Notes for an integration (for example ServiceNow)
- Always send `apikey`, `x-public-uri: {{BASE}}/api` and `?lean=1`.
- Look up a record by its business key (`wonum`, `assetnum`, `ticketid`) with `oslc.select=href`, then use that `href`. Do not build the base64 id yourself unless you have to.
- Send updates as `POST <href>` with `x-method-override: PATCH` and `patchtype: MERGE`. Send status changes with `?action=wsmethod:changeStatus`; the memo is capped at 50 characters.
- Child rows give a usable `localref`. Their `href: http://childkey#...` does not work.
- Write payloads are shown with the exact bodies the app sends. Their responses are marked `SHAPE` because they were not run against the live Maximo for this documentation. All GET payloads were replayed live and returned data.
