# Response payloads: work order to asset and related records

Response bodies only, as returned by the demo Maximo (`lean=1`). No request details. Each file is a full `{"member":[...]}`
response, except `08` (GeoJSON) and `11` (script output). Child tables come back complete (`{*}`).
Cleaned only of transport noise (`*_collectionref`, `_rowstamp`, unusable `http://childkey#` hrefs). Host is masked as `{{BASE}}`.

Subject: **work order 19281** (closed), raised from **incident 1032**, on **asset 9001040992** (ELR SWM2, track 1100).

See [`RELATIONSHIPS.md`](RELATIONSHIPS.md) for diagrams of how these files link to each other.

| File | Object structure | Starts from | Links to |
|---|---|---|---|
| `01-work-order.json` | mxapiwodetail | `wonum` 19281 | `origrecordid` 1032 -> 05; `assetnum` -> 07; `jpnum` -> 13; `plusgpermitworknum` -> 10; `wosafetylink[].hazardid` -> 11; `wpmaterial` / `matusetrans` -> 12; `labtrans[].laborcode` -> 17 |
| `02-work-order-tasks.json` | mxapiwodetail | `parent` = 19281 | `taskid` 10..60 = job plan `jptask` (13) |
| `03-work-order-worklogs.json` | mxapiworklog | `recordkey` 19281 + `class` WORKORDER | RR-SIGNOFF, RR-CLOSURE, work notes |
| `04-work-order-attachments.json` | doclinks + metadata | WO href | photos and files; `ownerid` is the owner's database id |
| `05-originating-incident.json` | mxapiincident | `ticketid` 1032 | `assetnum` -> 07 |
| `06-incident-worklogs.json` | mxapiworklog | `recordkey` 1032 + `class` INCIDENT | RR-DECISION, RR-PLAN, RR-REASSESS, RR-APPROVAL |
| `07-asset.json` | mxapiasset | `assetnum` 9001040992 | `assetspec` (heat limit, prediction, ELR, speed, rail), `serviceaddress` (centre point) |
| `08-asset-geometry.json` | GeoJSON | `assetnum` | track centre line (272 vertices), centre, start and end points |
| `09-sensor-readings.json` | mxapiasset | `assetnum` + `-S3` | RAILTEMP and LATMOVE meters with history |
| `10-permit.json` | mxapiplusgpermitwork | `permitworknum` | the asset's current line-block permit |
| `11-safety-pack.json` | RR_SAFETYPACK script | `assetnum` | hazards with precautions, permits, work orders |
| `12-inventory.json` | mxapiinventory | `itemnum` BALLAST-T | storeroom, bins, balance |
| `13-job-plan.json` | mxapijobplan | `jpnum` JP-CWR-04 | tasks, planned labour and material |
| `14-asset-work-order-history.json` | mxapiwodetail | `assetnum` | all work on the asset |
| `15-asset-incident-history.json` | mxapiincident | `assetnum` | all events on the asset |
| `16-asset-service-requests.json` | mxapisr | `assetnum` | proposals and investment decisions |
| `17-labour.json` | mxapilabor | `laborcode` NR0001 | the person who booked time |

## Things to know about this data
- **Geometry is not stored in Maximo.** Maximo holds only the asset's centre point (`serviceaddress`). The track line in `08` is
  the Network Rail centre-line extract (`demo-data/data/04-network`), so a real integration needs that as a separate source.
  Geometry is information only, not for safety-critical decisions. Contains OS data © Crown copyright and database rights 2026.
- **Permit mismatch.** WO 19281 holds `plusgpermitworknum` 1005, which was deleted by a demo reset. `10-permit.json` therefore
  shows the asset's current permit, 1006, which belongs to the live event 1035 and WO 19288.
- **Old wording.** The job plan task text in `13` (and the task text in `02`) still says `TS-1142-S3`. That is in Maximo and still needs correcting there.
- `RRPREDICTION` is `peak|probability|date|hours|model`. `RRMAXTEMP` is the heat limit in C.
- Illustrative demo data, not live forecasts.
