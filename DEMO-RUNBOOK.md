# Heat-risk demo: runbook (asset TS-1142, sensor TS-1142-S3, device TRACK-01)

> **Update:** the demo screens in `apps/` now run on real NWR track assets (demo asset `9001040992`, sensor `9001040992-S3`). The `TS-` assets used below are DECOMMISSIONED (`decommission_ts.py`). The Monitor device mapping for TRACK-01 still points at `TS-1142-S3` until `attach_track_to_monitor.py` is re-run for `9001040992-S3`, so treat the Monitor steps below as the original synthetic walkthrough. Geo map: `apps/static/geo.html`.

| Journey step | What runs | Where |
|---|---|---|
| 1 Detect: forecast + telemetry | `python3 predict/build_model.py` then `./submitdata.sh` | predict/out, Monitor |
| 1 Detect: dashboard | Monitor > device type TrackTempSensor > dashboard "Rail heat risk - TS-1142" | `monitor/dashboard.py install` |
| 1 Detect: event + prediction on it | `maximo-scripts/RR_HEATRISK` (REST script) adds the prediction to EVT-2041 | Maximo |
| 2-8 Judge .. Invest | existing `demo-data/` (EVT-2041, SR-UX-01/02, WO-88305, history) and `ux/` pages | Maximo |

Trigger the Maximo step live (dryrun=0 writes one worklog on EVT-2041; safe to repeat, it skips duplicates):

    curl -k -H "apikey: $MAXIMO_APIKEY" "$MAXIMO_BASE_URL/api/script/RR_HEATRISK?assetnum=TS-1142&siteid=WALES&peak=49.4&prob=0.85&limit=48&hours=50&peakdate=2026-12-10&model=ridge-v1&dryrun=0"

Undo: `python3 monitor/dashboard.py remove`; originals are in `monitor/dashboard_meta_backup.json`.

## Run so far (2026-12-08)
- `./submitdata.sh` published 12 readings for TRACK-01 (34.0 -> 49.4 C, vibration 0.31 -> 0.74). All landed in MASDEMO_MAM.IOT_TRACKTEMPSENSOR_1 with both metrics set.
- `RR_HEATRISK ... dryrun=0` added one UPDATE worklog to EVT-2041 (visible in the WORKLOG table, one row). A repeat call skips.
- MQTT is on port 443 (route is TLS passthrough), verified against `certs/mas-public-ca.pem` (the MAS public CA, taken from secret `masdemo-cert-public-ca`). `certs/` is gitignored.

## Aggregation timing
- The KPI pipeline runs every 5 minutes. After publishing with `./submitdata.sh`, wait about 5 minutes before the cards update.
- The four functions added after the first one did not back-fill older readings; they only had values for readings sent after they were created.

## Not real / not done
- History and the 30-day weather forecast are generated (seeded) scenarios, not a Met Office feed. The hold-out score proves the pipeline, not real-rail accuracy.
- The model is scikit-learn, run outside MAS Predict. Nothing has been created inside Predict.
- Dashboard cards read Monitor's pre-aggregated items, not raw metrics. Five KPI functions exist at the Minute grain: temperature Mean/Maximum/Last and vibration Mean/Maximum (outputs `temperature_Minute_Mean` etc.). The dashboard was saved through the Monitor API (PUT .../dashboards/3) with cards pointing at those items. Their values are confirmed through the datalake API (`/api/v2/datalake/data/deviceTypes/{id}/functionResults`), but I have not seen the cards render in the Monitor UI.
- temperature/vibration were changed from LITERAL (text) to NUMBER on 2026-12-08 (columns TEMPERATURE_2 / VIBRATION_2, DOUBLE). The 48 rows received before that kept their timestamps but lost their values; the originals are in `monitor/tracktempsensor_rows_backup.csv`, and the device type before the change is in `monitor/devicetype_backup.json`.
- Nothing links Monitor to Maximo automatically; the prediction is pushed by calling the script, and RAILTEMP on TS-1142-S3 is only updated by `push_meter.py`.

## Threshold on the asset + alert-triggered prediction

- The stress-free limit is held in Maximo on the asset: attribute `RRMAXTEMP` (48 DEGC) on `TS-1142`, via the Track class (classstructure 2338).
  Adding it to the class created a blank `RRMAXTEMP` row on every Track asset (42); only TS-1142 has a value.
- `python3 alert_to_prediction.py` reads that limit and the latest `TRACK-01` reading. Above the limit it runs the weather-vs-heat model with that limit and calls `RR_HEATRISK`. At or below, it does nothing.
  - dry run by default; `--apply` writes; `--force` runs the prediction when the reading is under the limit.
- Not automatic: nothing runs this on a schedule or from a Monitor alert yet. Weather and history remain synthetic.

## Running the prediction inside MAS Predict's Watson Studio

- `python3 predict/deploy_notebook.py [--run] [--apply] [--force]` publishes notebook **"RR - Rail heat risk prediction"** and job **"RR - Rail heat risk prediction (job)"** to the Watson Studio project `maximo` (the project the PredictWorkspace `masdemo-masdemo` is bound to, in Cloud Pak for Data).
- The job reads the limit from the asset (`RRMAXTEMP`), the latest `TRACK-01` reading from Monitor, runs the model and calls `RR_HEATRISK`. Dry run unless `--apply`.
- Verified run 2026-12-09: limit 48, reading 49.4 -> ALERT, peak 49.4 C on 2026-12-10, P=0.851, `RR_HEATRISK` dry run = skip-already-logged.
- The Maximo and Monitor API keys are stored as plain job environment variables in the project (visible to project admins). Move them to a Watson Studio connection/secret for anything beyond a demo.
- Not done: it is a notebook job, not a model deployed through Predict's own Failure Probability / Predicted Failure Date screens; nothing triggers the job automatically.

## Showing it on the Predict screens

- `python3 predict/register_in_predict.py` (trial, no registration) and `--register` run a notebook job inside Watson Studio (project `maximo`). It uses IBM's `pmlib` SDK to register the model with Predict.
- Maximo Health asset group `RR_RAIL_TRACKS` ("Rail track heat risk", expgroup, usedby PMI) holds `TS-1142` (WALES). Asset TS-1142 is mapped to device `TrackTempSensor:TRACK-01`.
- Model template `CustomTimeToFailureAssetGroupPipeline` ("Estimated Time to Failure"), instance **"Rail heat risk - weather vs rail temperature"** (id `B2994C93-2C83-4435-8B52-004C8733A11D`), enabled, 5-minute schedule. Outputs: `predicted_time_to_failure` (days) and `predicted_failure_date`.
- Verified: Predict's own API lists the instance on the asset group, status active. A trial scoring run returned ~0.5 days / 2026-12-10 for the TRACK-01 readings.
- Not verified: that it appears in the Predict UI, and that the 5-minute schedule has written scores. The score table `IOT_RR_RAIL_TRACKS_3` was still empty right after registration.
- The model is not trained: the weather-vs-heat result (limit from `RRMAXTEMP`, forecast from `build_model.py`) is baked into the pipeline config at registration. Re-run `--register` after changing the limit or forecast. It creates a new instance each time.
- `predict/ws_run.py` runs ad-hoc cells as a job in the same project (used for probing).

## Live demo, current version (2026-12-11)

Nothing is run by hand during the alert. Monitor syncs each reading to the Maximo meter, and a Maximo script does the rest.

Before the demo (once):
- `python3 reset_demo.py --apply` removes the prediction worklog from EVT-2041 and sets `RAILTEMP` on TS-1142-S3 back to 30 C.
- Optionally refresh the prediction from inside Predict's Watson Studio: `python3 predict/deploy_notebook.py --run --apply`. It runs the weather-vs-heat model with the limit read from the asset and stores the result as asset spec `RRPREDICTION` on TS-1142 (`python3 predict/publish_prediction.py` does the same from the laptop).
- `kubectl` must be logged in for the Watson Studio steps; the reset and the live run need only the Maximo/Monitor keys.

Live:
1. Maximo: asset TS-1142 shows `RRMAXTEMP` = 48 (limit) and `RRPREDICTION` (stored model result). EVT-2041 has no prediction worklog.
2. `./submitdata.sh` publishes the ramp 34 -> 49.4 C for TRACK-01.
3. Monitor syncs each reading to meter `RAILTEMP` on TS-1142-S3 (mapping id 1, device TRACK-01 <-> asset TS-1142-S3, orgName NWRAIL). Takes about a minute.
4. Maximo script `RR_HEATTRIG` (object launch point on MEASUREMENT) runs on each reading. It compares it with `RRMAXTEMP`. Readings up to 47.2 are logged as within the limit. The first reading above 48 (48.3) calls `RR_HEATRISK`, which adds the worklog to EVT-2041. Later readings skip as already logged.
5. Show EVT-2041's worklog; show the model on Predict's asset group `Rail track heat risk`; the Monitor dashboard (about 5 minutes behind).

Tested end to end on 2026-12-11: reset, ramp sent, worklog added at 48.3 C, 49.4 C skipped as a duplicate; a 34 C reading wrote nothing.

Still not real:
- `RR_HEATTRIG` uses the stored `RRPREDICTION`; it does not ask Predict for a live score (Predict's score table `IOT_RR_RAIL_TRACKS_3` was empty). Refresh it with the notebook or `publish_prediction.py`.
- Weather and history behind the model are generated.
- `alert_to_prediction.py` and `push_meter.py` are no longer part of the run; kept as fallbacks.
- The Monitor dashboard's TIMESERIES cards: fix not confirmed in the UI.

---
For the scripted curl-to-work-order demo with the alerts dashboard and worker safety pack, see `DEMO-SCRIPT.md`.

## NWR track variant: real Welsh track asset 9001040992 (added 2026-12-21)

Same journey, but on a real Network Rail asset (ELR SWM2, track 1100, Up main fast, near Cardiff) with a map of the asset and its ELR waymarks. TS-1142 and its defaults are unchanged.

| Step | Command |
|---|---|
| Sensor, limit, simulated forecast, event | `python3 attach_track_to_monitor.py --apply` (idempotent), or use "Make it happen" in the apps on 9001040992 (also builds the forecast pack and an issued permit) |
| Monitor mapping TRACK-01/temperature -> 9001040992-S3/RAILTEMP | the same script, step 4. It fails with `MAMCORERESOURCE0005E ... not found` until Monitor has synchronised the sensor's meters from Manage (check `POST /api/v2/core/meters/sites/5/asset/<uuid>` returns the meters rather than 204). If it never does, map it in the Monitor UI. The existing TS-1142-S3 mapping is kept; `--move` repoints it instead |
| Push a reading | `RR_SENSOR=9001040992-S3 python3 push_meter.py --apply` (or write the meter in Maximo) |
| Prediction / SR from the alert | `RR_ASSET=9001040992 python3 alert_to_prediction.py`, `RR_ASSET=9001040992 RR_EVENT=<ticket> python3 alert_to_sr.py` |
| Reset | `RR_EVENT=<ticket> RR_SENSOR=9001040992-S3 python3 reset_demo.py` |
| Maps | `python3 apps/server.py`, open Detect / Judge / Plan / Deliver on `?e=<ticket>`; `GET /api/map/9001040992` |

Real: the geometry, ELR, track ID, mileage, ownership, waymarks. Simulated: the sensor, readings, the forecast and probability (model "scenario"), the permit, the event, and all maintenance content (see `demo-data/data/10-track-demo/README.md`).
`RR_HEATTRIG` fires on any sensor asset named `<track>-S<n>`; a RAILTEMP reading above 48 C creates the heat work order through `RR_HEATWO`.

## Start the demo on any track asset (curl, resettable)

| Step | Command |
|---|---|
| Arm assets (once, ahead of time) | `python3 attach_track_to_monitor.py --asset 9001040992 9001000024 --apply` creates the sensor `<asset>-S3`, the limit and simulated prediction, the heat event, a Monitor device `TRK-<asset>` and its meter mapping. Tokens go to `heat-devices.env` (gitignored) |
| Start | `./trigger_heat.sh 9001040992` (51 C), or `./trigger_heat.sh 9001040992 53.5`; `--show` prints the curl |
| Reset | `python3 reset_demo.py --asset 9001040992 --apply` (or `--all`) cancels the work order, removes the prediction worklog and Monitor alerts, sets the meter back to 30 C |

Chain after the curl: Monitor alert and meter sync (about 1 min) -> `RR_HEATTRIG` -> prediction on the event (stored `RRPREDICTION`) -> `RR_HEATWO` work order.
Arm new assets well before a demo: the mapping step fails with `MAMCORERESOURCE0005E` until Monitor has synced the new sensor's meters from Manage (`POST /api/v2/core/meters/sites/5/asset/<monitor uuid>` must return meters, not 204). Re-running the arm command is safe.

