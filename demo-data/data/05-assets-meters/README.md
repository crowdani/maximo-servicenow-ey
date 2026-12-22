# 04-assets-meters - sensor asset, meters, readings

| File | Object structure | Content |
|---|---|---|
| `meters.json` | `mxapimeter` | `LATMOVE` (lateral movement, mm), `RAILTEMP` (rail temperature, degC), both CONTINUOUS. |
| `assets.json` | `mxapiasset` | Sensor `TS-1142-S3` (site `WALES`). The 5 track sections `TS-1142`, `TS-0987`, `TS-1201`, `TS-0766`, `TS-1330` were created earlier and already exist. |
| `assetmeters.json` | `mxapiasset` (child `assetmeter`) | Attaches both meters to the sensor. Sent with MERGE so other meters are never removed. |
| `readings.json` | `mxapiasset` (child `assetmeter`) | Latest readings: 2.1 mm, 42.4 degC. |

Limit: Maximo rejects a reading dated before the last one, and the sensor's creation counts as a
reading, so the 6-hour history in the prototype cannot be back-filled. Only the latest value is loaded.
