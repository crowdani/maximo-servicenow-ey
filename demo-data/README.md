# demo-data: Resilient Railway demo data for Maximo (MAS `masdemo`)

Fills the gaps between the `ux/` prototype and the Maximo instance. Stdlib-only Python 3,
written to the **ibm-maximo-suite** skill (`.bob/skills/ibm-maximo-suite`).

```
demo-data/
  load.py            loader (preflight, blocks, --dry-run, --mock, --verify)
  maximo_client.py   REST client (apikey, lean=1, SYNC/BULK/changeStatus, retries, schema check)
  data/NN-block/     exact JSON payloads + one README per functional block
```

## Setup

```
cp maximo.env.example maximo.env     # then edit; maximo.env is gitignored
```

Variables follow skill section 2.4: `MAXIMO_BASE_URL`, `MAXIMO_ROUTE` (`/api` on MAS),
`MAXIMO_AUTH=apikey`, `MAXIMO_APIKEY`, `MAXIMO_PUBLIC_URI`, `DEMO_MODE` (`mock` | `live`), plus
`MAXIMO_ORG` / `MAXIMO_SITE`. `MAXIMO_HOSTNAME` / `MAXIMO_API_KEY` are for the `ibm-maximo-developer` scripts.
The API key must belong to a user that can reach the `MXAPI*` structures
(legacy `MXWO` / `MXASSET` return `BMXAA9301E`).

## Preflight

`load.py` runs the skill's three preflight calls before any write and aborts if they fail:
`GET /api/whoami`, `GET /api/systeminfo`, `GET /api/apimeta` (it also asserts that every object
structure the selected blocks need is listed). Do these first by hand when something is wrong:

```
curl -k -H "apikey: $MAXIMO_APIKEY" "$MAXIMO_BASE_URL/api/whoami?lean=1"
```

## Usage

```
python3 demo-data/load.py --dry-run      # print payloads, validate them against the instance jsonschemas
python3 demo-data/load.py --mock         # same; DEMO_MODE=mock does this by default
python3 demo-data/load.py                # live load of all blocks
python3 demo-data/load.py --only people  # one block
python3 demo-data/load.py --verify       # query back, assert counts and values (exit 1 on a gap)
```

Blocks run in the skill's dependency order:

| # | Block | Object structures | Content |
|---|---|---|---|
| 1 | `reference` | `mxapimeasureunit`, `mxapistoreloc`, `mxapiitem`, `mxapiinventory` | units, storeroom, ballast + clamps |
| 2 | `people` | `mxapiperson`, `mxapilabor` | 6 personas |
| 3 | `jobplan` | `mxapijobplan` | `JP-CWR-04` |
| 4 | `network` | `mxapilocsystem`, `mxapioperloc`, `mxapiasset` | `NRTRACK`, `UP-MAIN`, 41 track sections with class and health scores |
| 5 | `assets` | `mxapimeter`, `mxapiasset` | meters, sensor `TS-1142-S3` |
| 6 | `readings` | `mxapiasset` | latest sensor values |
| 7 | `events` | `mxapiincident` | `EVT-2041` plus 311 historic heat events (312 over 24 months) |
| 8 | `requests` | `mxapisr` | `SR-UX-01`, `SR-UX-02`, linked to `EVT-2041` |
| 9 | `workorders` | `mxapiwodetail`, `mxapilabtrans`, `mxapiworklog`, `mxapiplusgpermitwork` | `WO-88305` lifecycle, links, measurements, `LB-0412`, 10 historic WOs |
| 10 | `attachments` | doclinks on `mxapiwodetail`, `mxapiincident` | 4 photos, 14-file evidence pack |

`gen_data.py` regenerates the bulk payloads (`06-events`, `04-network/sections.json`, attachments) deterministically; it needs Pillow only for the photos.

Each folder under `data/` has its own README with the payload files, load rules and prototype link.

## How it follows the skill

| Skill rule | Implementation |
|---|---|
| Preflight before loaders | whoami + systeminfo + apimeta, abort on failure |
| Confirm OS names against the instance | apimeta check per block; payloads validated against `/api/jsonschemas/<os>` in `--dry-run` |
| `lean=1` everywhere | every URL built by `Maximo._q()` |
| Named `properties`, not `*` | `P` dict in `load.py` |
| Order by dependency | `ORDER` in `load.py` |
| SYNC + `patchtype: MERGE` | `Maximo.sync()` |
| BULK, inspect every element | `Maximo.bulk_add()` checks each `_responsemeta.status` (`allornothing` switch available) |
| Status via actions | `Maximo.change_status()` = `?action=wsmethod:changeStatus` + `x-method-override: PATCH` |
| `transactionid` + retries | fresh id per logical write, kept across 5xx/network retries; 409 treated as already committed |
| Backoff, readable errors | exponential backoff on 5xx; `BMXAA` code -> remediation (`HINTS`) |
| `/api` + `x-public-uri` | sent on every call |
| `--dry-run` / `--mock` / `--verify` | all three implemented |
| Secrets in gitignored env | `maximo.env` ignored, `maximo.env.example` committed |
| README per functional block | `data/*/README.md` |

## Where the instance deviates from the skill

- **SYNC for a new record returns `BMXAA1496E`** on this instance (verified with a throwaway unit).
  `sync()` falls back to a plain POST create for that one error only; existing records still go through SYNC + MERGE.
- Inventory and job plans are `create_only` (SYNC would reset consumed balances / needs `PLUSCJPREVNUM`).
- `mxapiwo` does not expose planned/actual child collections; `mxapiwodetail` does.
- Planned labour/materials are read-only after `INPRG`; actual dates must be in the past.
- Meter readings cannot be back-dated, so only the latest reading is loaded.
- OSLC has no `like`; wildcards are `field="abc%"`. Incidents created directly as `CLOSED` accept back-dated dates, but cannot be deleted afterwards (`BMXAA4308E`).
- `origrecordid`/`origrecordclass` create the originator relationship; posting `relatedrecord` rows directly fails with `BMXAA4289E`.

## Not covered

- Track demo content for the 2,324 NWR assets (`data/10-track-demo/`): see its README for what is real, what is illustrative and what REST cannot do (features, relationships, work zones and hazard links go through `RR_TRACKSETUP`).
- A parent/child location hierarchy under `UP-MAIN` (sections are classed and attached to the location system only).
- `LB-0412` is left in status `REQUEST`: the instance's permit workflow rejects `APPR` and `ISSUED` from the API.
- The 6-hour sensor trend is not back-filled (Maximo rejects back-dated meter readings).
- Photos are generated placeholders, not real site images.
- `assethealth` is written directly; if the instance's health scoring job runs again it may overwrite the values (re-run `--only network`).
- `WO-88305` stays at `COMP` so the closure page can close it and move `TS-1142` health 62 -> 78.

## Update: real track assets

The demo screens now run on real NWR track assets (`9001...`, demo asset `9001040992`). The synthetic `TS-` assets are DECOMMISSIONED (`decommission_ts.py`, repo root) and kept only as history. `gen_nwr_history.py` creates the 94 illustrative heat events on 25 real sections; `load.py --only events` loads them. The older TS-1142 walkthrough in `DEMO-RUNBOOK.md` and `DEMO-SCRIPT.md` describes the original synthetic story.
