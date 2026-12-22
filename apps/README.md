# Resilient Railway: live apps on Maximo

Nine working apps built from the persona prototypes in `ux/`, using IBM Carbon (`static/carbon.css`, v10) and the Maximo REST API.
Every screen reads Maximo and every button writes Maximo. The server keeps no database of its own (one 60 s statistics cache).

## Run

```bash
python3 apps/server.py          # http://127.0.0.1:8780   (RR_PORT=9000 to change)
```

It reads `maximo.env` (`MAXIMO_BASE_URL`, `MAXIMO_APIKEY`, `MAXIMO_SITE`, `MAXIMO_ORG`). The API key stays on the server; the browser only talks to `/api/*` here.
Use the **Acting as** menu in the header to choose the persona. It is sent as `X-RR-User` and recorded as `createby` / `reportedby` on what you write.

## Apps

| Page | Persona | Reads | Writes (Maximo object) |
|---|---|---|---|
| `detect.html` | Maximo | incident, asset + `RRPREDICTION`/`RRMAXTEMP`, sensor meters, attachments (forecast CSV), permits, WOs | raise heat event (`mxapiincident`) |
| `judge.html` | Alex | evidence, history, worklogs | decision worklog, local-knowledge worklog, service requests (`mxapisr`), incident urgency + `QUEUED` |
| `plan.html` | Sam | job plan JP-CWR-04, inventory, permits, hazards, crews | work order from the job plan with owner, supervisor, schedule, planned labour/materials, permit, hazards, `APPR` (`mxapiwodetail`) |
| `deliver.html?wo=` | Jordan (mobile) | WO, tasks, photos, measurements | start (`INPRG`), task completion, photos (doclinks), measurement worklogs, material issue (`matusetrans`), labour (`mxapilabtrans`), defect + follow-up WO, exception (`DEFERRED`), sign-off (`COMP`) |
| `reassess.html` | Alex | before/after, telemetry | reassessment worklog, re-inspection SR |
| `authorise.html` | Morgan | recommendation, evidence | approval worklog (Approve / Reject / Return) |
| `closure.html` | Maximo | five closure gates computed live | WO `CLOSE`, incident `RESOLVED` (only if all gates pass) |
| `improve.html` | Riley | all incidents/WOs by section | regime-change proposal SR (`RR-PROPOSAL:`) |
| `invest.html` | Taylor | ranked sections, decisions | investment decision SR (`RR-INVEST:`), replaces the earlier one |

`?e=EVT-2041` selects the event on any page; the event picker does the same.

## Geo map

* `geo.html` (`GET /api/geo`, `/api/geo/<asset>`, `/api/network`; `?a=<asset>` or `?e=<event>`): where a track section is and its shape, for every persona. Wales network backdrop with the demo sections coloured by alert level (click to select); a detail map of the selected section (OpenStreetMap tiles when online, plain SVG offline) with the centre line coloured by curve radius, ELR waymarks, ends A/B, the sensor and neighbouring lines; mileage, ownership, address, limit, prediction and open events read from Maximo; length, bearing, sinuosity, tightest radius, curvature profile and waymark distances computed from the NWR centre line by `apps/geo.py`. Information only, not for safety-critical decisions. OS licence line is shown on the page.

## Live alerts and in-baskets (start here)

* `alerts.html` (`GET /api/alerts`): every track section that holds a heat limit (`RRMAXTEMP`) or has an open event, ranked. Level is derived from Maximo on each load: **BREACH** = sensor meter reading under 24 h old above the limit; **FORECAST** = `RRPREDICTION` dated today or later, peak above the limit, probability ≥ 70%; **WATCH** = lower probability or sensor within 3 °C; **OPEN EVENT** otherwise. Stale readings and past predictions are shown but not used. The page refreshes every 15 s. A "Raise event" button appears on alerting sections with no open event.
* `inbasket.html` (`GET /api/inbasket`): shows only the in-basket of the role you are signed in as, or the role the administrator picks in "Acting as". It re-reads Maximo every 10 s, and the strip at the top of every persona page shows the same role's items. Nothing is stored in the app: each basket is computed from Maximo, and an item moves to the next role as soon as the step before it is recorded:

  | Step recorded in Maximo | Item leaves | Item arrives in |
  |---|---|---|
  | Sensor over the limit or a model forecast over it, no event yet | | Alex (Detect: raise event) |
  | Event raised (incident NEW) | | Alex (Judge: decide) |
  | Alex escalates (`RR-DECISION`) | Alex | Sam (Plan: create work order) |
  | Sam creates and approves the work order (APPR) | Sam | Jordan (Deliver: start, continue) |
  | Jordan completes the work order (COMP) | Jordan | Alex (Reassess) |
  | Alex sends the recommendation (`RR-REASSESS`) | Alex | Morgan (Authorise) |
  | Morgan approves (`RR-APPROVAL`) | | Morgan (Close: closure gate) |
  | Morgan closes: WO CLOSE, event RESOLVED | Morgan | Riley (Improve: review pattern) |
  | Riley raises a regime change proposal for the event (SR linked to the event and section) | Riley | Taylor (Invest: decide) |
  | Taylor records the investment decision | Taylor | nobody: the journey is complete |

  If Morgan returns the recommendation it goes back to Alex. Hold / Monitor / Downgrade decisions stay with Alex for review.

| Role | What lands in the basket |
|---|---|
| Alex (Engineer) | Events with no engineering decision; Hold / Monitor / Downgrade decisions to revisit; work complete awaiting reassessment; reassessments the approver returned |
| Sam (Planner) | Escalated events with no work order |
| Jordan (Crew) | JP-CWR-04 work orders in APPR, INPRG or DEFERRED |
| Morgan (Controller) | Reassessments awaiting approval; approved events awaiting the closure gate |
| Riley (Strategy) | Sections with 3+ breach events |
| Taylor (Director) | Sections with 3+ breach events and no investment decision |
| Daniel (all) | Everything above |

A Return or Reject from Morgan sends the event back to Alex's basket until he reassesses again.

## How state is stored in Maximo

* Persona decisions are tagged worklogs on the event: `RR-DECISION`, `RR-PLAN`, `RR-REASSESS`, `RR-APPROVAL`, `RR-CLOSURE`, `RR-NOTE`, `RR-EXCEPTION`. Sign-off, defects and measurements are worklogs on the work order.
* Closure gates (work, actuals, evidence, engineering review, operational approval) are computed from those records on every request; the server refuses to close if any fails (HTTP 409).
* Maximo error text (for example `BMXAA…`) is passed back to the browser and shown as a toast.

## Make a heat event happen (follow one event end to end)

Detect → **Make a heat event happen** (`POST /api/scenario`) picks a track section (default: the demo section 9001040992, ELR SWM2 track 1100, Cardiff), a limit and a forecast peak, and writes to Maximo:

* `RRMAXTEMP` and `RRPREDICTION` on the section's existing spec rows (model label `scenario`, probability is a logistic on the margin, not a trained model);
* sensor asset `<asset>-S3` with the `RAILTEMP` and `LATMOVE` meters and 7 hourly readings (created once, re-used after);
* an ISSUED line-block permit on the asset, if it has none (walked REQUEST→DRAFT→PREPCOMP→APPR→ISSUED as CROW);
* the incident, described `... (scenario)`, with a six-file evidence pack attached (forecast grid, peak note, sensor health, defects, last inspection, permit note).

All of this is simulated and each file says so. Every page then shows a banner with the event's position in the journey and a button to the next persona's app. **Reset** has two forms, both administrator-only. `POST /api/event/<key>/reset` undoes one scenario event: it cancels the work order (or completes then closes it if it is already in progress), closes follow-up work and requests, closes the event, then deletes what the scenario wrote on the section (limit and prediction cleared, sensor asset and permit deleted) and restores the section description. `POST /api/scenario/reset-all` does that for every open scenario event and sweeps any leftovers. Only events whose description contains `(scenario)` can be reset, and sections that hold a real limit or prediction cannot be used for a scenario. Closed incident records stay in Maximo (progressed incidents cannot be deleted). One open event per asset.

### Signing in: the apps are personal
The first visit asks **Who are you?** (or use `?u=SPATEL` on any page). Names and job titles are read from the Maximo `person` records; the apps, quote and description for each role are configured in `rr.ROLES`. Each person gets their own **Home** (their in-basket plus only their apps), a navigation limited to their steps, and a *Not your step* page if they open another role's app. **Daniel Crow (administrator)** sees everything, can act as any persona (second selector) and is the only user who sees the Make / Reset controls; the server enforces this with the `X-RR-Signed` header, not just the UI. Alex: Detect, Judge, Reassess · Sam: Plan · Jordan: Deliver · Morgan: Authorise, Close · Riley: Improve · Taylor: Invest. Everyone also has Live alerts and their in-basket. This is a demo sign-in (a browser choice, not a password): Maximo still records the persona who acted.

## Not invented

Figures that Maximo does not hold are not shown as fact: composite risk score, evidence confidence, service impact, criticality, benefit/cost, modelled impact. The Invest evidence score is derived from Maximo counts and the formula is printed on the page. Investment costs are typed in by the decision-maker.

## Known behaviours

* The apps no longer use the synthetic `TS-` sections. They were decommissioned in Maximo (`decommission_ts.py`; their history is retained) and everything runs on real NWR track assets (`9001…`). The demo section is **9001040992**; the 25 sections in scope come from the heat-event history loaded by `demo-data/gen_nwr_history.py`. To run the whole journey from scratch, use **Make a heat event happen** in Detect (described above).
* The job plan JP-CWR-04 tasks in Maximo still mention chainage `41+300 to 41+700` and `TS-1142-S3`: a job plan revision is needed to change them (BMXAA0019I on PATCH), so the wording is corrected in `jobplan.json` only.
* Records that have progressed in Maximo cannot be deleted (BMXAA4308E); clean up by closing or cancelling.
* Deferred work orders cannot be cancelled; resume, complete and close them.
* Carbon CSS is vendored locally. IBM Plex web fonts are fetched from the IBM CDN when online; otherwise the browser falls back to system fonts.
