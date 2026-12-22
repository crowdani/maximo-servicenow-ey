#!/usr/bin/env python3
"""Build / install / remove the Monitor dashboard 'Rail heat risk - TS-1142' for device type TrackTempSensor.

Monitor has no dashboard REST API on this instance, so this writes ONE row to IOTANALYTICS.DASHBOARD_META.
  python3 monitor/dashboard.py build      # write monitor/dashboard.json only
  python3 monitor/dashboard.py install    # backup table rows, insert the row (idempotent: replaces its own row)
  python3 monitor/dashboard.py remove     # delete only the row this script created
Cards use the formats seen in the shipped template (VALUE, TIMESERIES). temperature/vibration are VARCHAR columns,
so aggregations may not render until the data items are changed to numeric; check in the Monitor UI.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
NAME = "Rail heat risk - TS-1142"
LIMIT = 48
POD = ["kubectl", "exec", "-i", "-n", "db2u", "c-mas-masdemo-system-db2u-0", "-c", "db2u", "--"]


def rng(interval="day", count=-1):
    return {"count": count, "interval": interval, "type": "rolling"}


def val(card_id, title, item, thresholds=None):
    """VALUE card reading a pre-aggregated item (Monitor KPI function output, e.g. temperature_Minute_Maximum)."""
    a = {"dataSourceId": item, "label": title, "precision": 1}
    if thresholds:
        a["thresholds"] = thresholds
    return {"id": card_id, "title": title, "type": "VALUE", "size": "SMALL",
            "content": {"attributes": [a]},
            "dataSource": {"attributes": [{"aggregator": "last", "attribute": item, "id": item}],
                           "range": rng(), "timeGrain": "minute"}}


def ts(card_id, title, series, unit, size="LARGE"):
    return {"id": card_id, "title": title, "type": "TIMESERIES", "size": size,
            "content": {"series": [{"dataSourceId": i, "label": l} for i, l in series],
                        "xLabel": "Time", "yLabel": unit},
            "dataSource": {"attributes": [{"aggregator": "mean", "attribute": i, "id": i} for i, _ in series],
                           "range": rng("day", -1), "timeGrain": "5min"}}


def build():
    over = [{"color": "#da1e28", "comparison": ">", "icon": "icon--warning", "value": LIMIT},
            {"color": "#24a148", "comparison": "<=", "icon": "icon--checkmark--outline", "value": LIMIT}]
    cards = [
        val("temp_latest", "Rail temp now (C)", "temperature_Minute_Last", over),
        val("temp_max", "Rail temp max (C)", "temperature_Minute_Maximum", over),
        val("temp_mean", "Rail temp mean (C)", "temperature_Minute_Mean"),
        val("vib_max", "Vibration max", "vibration_Minute_Maximum"),
        ts("temp_trend", "Rail temperature - mean vs max (limit 48 C)",
           [("temperature_Minute_Mean", "Mean"), ("temperature_Minute_Maximum", "Max")], "C"),
        ts("vib_trend", "Vibration - mean vs max",
           [("vibration_Minute_Mean", "Mean"), ("vibration_Minute_Maximum", "Max")], "um"),
    ]
    return {"title": NAME, "cards": cards}


def run(cmd, stdin=None):
    r = subprocess.run(POD + ["su", "-", "db2inst1", "-c", cmd], input=stdin, capture_output=True, text=True, timeout=180)
    return r.returncode, (r.stdout + r.stderr)


def backup():
    """Save the original rows (id <= 1) as JSON, in 4000-char chunks because the db2 CLP truncates long CLOBs."""
    rows = {}
    for rid in (-1, 1):
        parts, off = [], 1
        while True:
            rc, out = run("db2 connect to BLUDB >/dev/null && db2 -x \"select substr(METADATA_JSON,%d,4000) from IOTANALYTICS.DASHBOARD_META where DASHBOARD_META_ID=%d\"" % (off, rid))
            chunk = out.replace("\n", "").rstrip()
            if rc != 0 or not chunk:
                break
            parts.append(chunk)
            off += 4000
        rows[str(rid)] = "".join(parts)
    for rid, text in rows.items():
        json.loads(text)  # raises if the backup is not valid JSON, which aborts the install
    (HERE / "dashboard_meta_backup.json").write_text(json.dumps(rows))
    print("backup ok:", {k: len(v) for k, v in rows.items()}, "-> monitor/dashboard_meta_backup.json")


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "build"
    dash = build()
    (HERE / "dashboard.json").write_text(json.dumps(dash, indent=2) + "\n")
    if action == "build":
        print("wrote monitor/dashboard.json,", len(json.dumps(dash)), "chars")
        return
    if action == "remove":
        rc, out = run("db2 connect to BLUDB >/dev/null && db2 \"delete from IOTANALYTICS.DASHBOARD_META where NAME='%s' and LAST_UPDATED_BY='bob'\"" % NAME)
        print(out.strip()); sys.exit(rc)
    # install
    rc, out = run("db2 connect to BLUDB >/dev/null && db2 -x \"select 'DASHBOARD_META rows: '||count(*) from IOTANALYTICS.DASHBOARD_META\"")
    print(out.strip())
    backup()
    body = json.dumps(dash).replace("'", "''")
    sql = ("connect to BLUDB;\n"
           "delete from IOTANALYTICS.DASHBOARD_META where NAME='%s' and LAST_UPDATED_BY='bob';\n"
           "insert into IOTANALYTICS.DASHBOARD_META (DASHBOARD_META_ID, ENTITY_TYPE_ID, TENANT_ID, METADATA_JSON, CREATE_TIMESTAMP, "
           "TYPE, IS_ENABLED, SEQUENCE_NUMBER, NAME, LAST_UPDATED_BY) values "
           "(next value for IOTANALYTICS.DASHBOARD_META_SEQ, 1, 'masdemo', '%s', current timestamp, 'DEVICE_TYPE', TRUE, 2, '%s', 'bob');\n"
           "commit;\n" % (NAME, body, NAME))
    rc, out = run("cat > /tmp/dash_install.sql && db2 -stf /tmp/dash_install.sql", stdin=sql)
    print(out.strip()[-600:])
    sys.exit(1 if ("SQL0" in out and "SQL0100W" not in out) or "SQL1" in out else 0)


if __name__ == "__main__":
    main()
