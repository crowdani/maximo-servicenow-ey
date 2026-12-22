# Demo script: rail heat risk, from one curl to a safe-to-work pack

Length: about 10 minutes. Asset TS-1142 (Up Main, location UP-MAIN-S5), sensor TRACK-01, limit 48 C.
This extends `DEMO-RUNBOOK.md`. The runbook covers the Monitor and Maximo UI journey. This script adds the curl trigger, the automatic work order, the alerts dashboard and the worker safety pack.

## What happens when you send the reading

```
curl (HTTPS)  ->  MAS Monitor device TRACK-01  ->  rule rr_temp_over_limit (High alert)
                                  |
                                  v  meter sync, about 1 min
                 Maximo meter RAILTEMP on TS-1142-S3
                                  |
                                  v  automation script RR_HEATTRIG (limit read from asset spec RRMAXTEMP = 48)
                 RR_HEATRISK : prediction worklog on incident EVT-2041
                 RR_HEATWO   : work order from job plan JP-CWR-04, linked to EVT-2041,
                               with the 5 asset and location hazards attached as the safety plan
```

## Before the audience arrives (one-time, about 3 minutes)

All commands run from the repository root. `maximo.env` and `monitor.env` must be filled in.

```bash
python3 maximo-scripts/deploy.py          # deploys RR_HEATTRIG, RR_HEATRISK, RR_HEATWO, RR_SAFETYLINK, RR_SAFETYPACK
python3 safety-pack/load_safety.py        # hazards, precautions, briefings, other-track watch events (safe to re-run)
python3 reset_demo.py --apply             # clean state: meter 30 C, no alerts, no response work order
nohup python3 dashboard/server.py 8765 > /tmp/dash.log 2>&1 &
open http://localhost:8765
```

Check the dashboard shows 30 C, "No alerts" and four rows in the tracks table. Keep a terminal open next to the browser. Optionally open Maximo in a second tab (Work Order Tracking, Incidents).

## Run of show

### 1. The starting picture (1 min)

On the dashboard point out:
- **Heat trend** for TRACK-01 with the red dashed limit at 48 C. Current temperature is inside the limit.
- **Alerts panel**: empty.
- **All tracks table**: EVT-2041 on TS-1142 is Critical and has the only live sensor. EVT-2042 to 2044 are other tracks on the Up Main line (TS-0987, TS-1201, TS-0766) that sit on forecast only.

Say: "One track is instrumented. The model also forecasts the rest of the line, so they show up as watch items, not alerts."

### 2. Send a normal reading (30 s)

```bash
./set_temp.sh 36
```

Expected: `sent {"temperature":36,"vibration":0.31} -> HTTP 200`. Within 10 seconds (the page refreshes every 10 s) a new point appears on the trend, still blue.

### 3. Show the command, then push it over the limit (2 min)

Show what the sensor really sends:

```bash
./set_temp.sh 49.6 --show
```

It prints the raw command:

```bash
curl --cacert certs/mas-public-ca.pem -u 'use-token-auth:<DEVICE_TOKEN>' \
  -H 'Content-Type: application/json' \
  -d '{"temperature":49.6,"vibration":0.74}' \
  https://<MQTT_HOST>/api/v0002/device/types/TrackTempSensor/devices/TRACK-01/events/readings
```

Say: "That is the whole integration. One HTTPS call as the device. 49.6 C is 1.6 over the 48 C maximum." Then run it:

```bash
./set_temp.sh 49.6
```

Expected: `HTTP 200`. Within 10 seconds a **red point above the limit line** appears, the rail temperature tile turns red and the margin shows -1.6 C.

### 4. Alert and work order appear (2 to 3 min of waiting, use it to talk)

Timings seen in testing, measured from the curl:

| Time after curl | What you see |
|---|---|
| under 10 s | red point on the heat trend |
| about 1 min | Maximo meter sync runs `RR_HEATTRIG`, which adds the prediction worklog on EVT-2041 and creates the work order |
| about 1 to 4 min | the Monitor alert `rr_temp_over_limit` (High) shows in the Alerts panel (it was missing at 80 s and present by about 3 min in testing) |

On the dashboard: the **alert** appears beside the trend, and in the tracks table the TS-1142 row gains a new work order (a number such as 1036, status WAPPR). Nobody raised it by hand.

In Maximo (optional, 1 min): open Work Order Tracking and find the new "Heat-risk response - TS-1142 (EVT-2041)". Show:
- originating record EVT-2041 (the heat incident)
- job plan JP-CWR-04 with 6 tasks
- **Safety Plan** tab: the five hazards, with precautions

Say: "The incident came from the sensor and the prediction. The work order, the plan and the safety plan came from the same event. The planner's job is to approve it."

### 5. What a worker needs on the track (3 min)

Scroll to **Worker pack - TS-1142** (click the TS-1142 row if it is not selected). Walk through it in order:

1. **Hazards and precautions**, "read before going on track":
   - RRHTBUCK heat buckling (measure rail temperature first, approach from the cess side)
   - RRHOTRL hot rail burns and heat stress
   - RRMANHND manual handling
   - RRTRAFFC live railway (PTS, lookout and warning, work only inside the line block)
   - RRACCESS steep embankment and access
2. **Location UP-MAIN-S5**: access point AP-41, refuge bays at 41+260, 41+520 and 41+810, line speed and train frequency, route controller contact and phone, nearest A&E, poor signal at 41+500.
3. **Track details and what to check**: continuous welded rail, stress-free temperature 27 C, the 48 C limit, the sensor position.
4. **Permit**: line block LB-0412, ISSUED, 01:00 to 05:00.
5. **Work order**: the job plan tasks, in order.

In Maximo the same material is on the asset (Long Description, Attachments tab: two site briefings) and on the location.

### 6. The other tracks (1 min)

Click TS-0987, TS-1201 and TS-0766 in the tracks table. The pack switches to each track. Each has its own location, hazards and open work order. They show "forecast only", so no live trend.

Say: "The same safety pack and alert logic applies line-wide. Only TS-1142 has a live sensor today. Rolling out sensors adds a trend and an alert to the other rows."

### 7. Close (30 s)

"One reading over the limit gave us an alert, an incident with a prediction, a planned work order and a safety plan. The worker's briefing is one click away."

## Reset between runs

```bash
python3 reset_demo.py --apply
./set_temp.sh 30
```

`reset_demo.py` cancels open "Heat-risk response" work orders, removes the prediction worklog on EVT-2041, closes alert-created SRs, deletes Monitor alerts and sets the meter back to 30 C. It must run before every repeat, otherwise `RR_HEATRISK` and `RR_HEATWO` skip the run as already done (they are idempotent on purpose).

## If something does not happen

| Symptom | Check |
|---|---|
| `HTTP 401` from set_temp.sh | `DEVICE_TOKEN` in `monitor.env` |
| Red point, but no work order after 3 min | Maximo meter sync is slow. Run `python3 push_meter.py --apply` to push the latest Monitor reading to the meter now. Check the log: `kubectl exec -n mas-masdemo-manage <masdemo-all pod> -c all -- sh -c 'grep RR_HEAT /logs/messages*.log \| tail'` |
| No work order, log says already logged | An earlier work order or worklog exists. Run `reset_demo.py --apply` |
| No alert in the panel | The Monitor alert can lag the reading by a couple of minutes. Wait, then refresh |
| Dashboard shows an error banner | Restart `python3 dashboard/server.py 8765` and check `/tmp/dash.log` |

## Say these things out loud (honest caveats)

- Hazards, precautions, access and refuge locations, the route controller phone number and the A&E distance are **illustrative demo content**, labelled as such in Maximo.
- Only TS-1142 has a live sensor. Other tracks are forecast only.
- Weather and history in the trend are synthetic.
- The work order is created in status WAPPR (waiting for approval). A planner approves it. It is not auto-approved.
- The work order is created under user CROW, because the meter-sync service user has no default insert site.
- The Monitor alert and the Maximo work order are two separate paths from the same reading. Maximo does not wait for the alert.

## Files added for this demo

| File | Purpose |
|---|---|
| `set_temp.sh` | the curl trigger (`--show` prints it) |
| `maximo-scripts/RR_HEATWO.py` | creates the work order and attaches the safety plan |
| `maximo-scripts/RR_HEATTRIG.py` | extended to call `RR_HEATWO` |
| `maximo-scripts/RR_SAFETYLINK.py`, `RR_SAFETYPACK.py` | link hazards to assets and locations, and read the worker pack |
| `safety-pack/load_safety.py` | loads hazards, precautions, briefings and watch events |
| `dashboard/server.py`, `dashboard/index.html` | alerts and heat trend dashboard with the worker pack |
| `reset_demo.py` | extended to cancel the work order |
