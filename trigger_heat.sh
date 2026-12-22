#!/usr/bin/env bash
# Start the heat demo on any armed track asset: one HTTPS call that sends a rail-temperature reading, as that asset's Monitor device.
#   ./trigger_heat.sh 9001040992            # 51 C, over the 48 C limit
#   ./trigger_heat.sh 9001000024 53.5       # choose the temperature
#   ./trigger_heat.sh 9001040992 49.6 --show   # print the curl command instead of running it
# Chain: Monitor device -> alert rule + meter sync (about 1 min) -> RAILTEMP on <asset>-S3 -> RR_HEATTRIG -> prediction + work order.
# Arm an asset first (once): python3 attach_track_to_monitor.py --asset <asset> --apply. Put it back with: python3 reset_demo.py --asset <asset> --apply
# Needs monitor.env (MQTT_HOST) and heat-devices.env (device + token per asset).
set -euo pipefail
cd "$(dirname "$0")"
MQTT_HOST=$(grep -m1 '^MQTT_HOST=' monitor.env | cut -d= -f2- | tr -d "\"'")

ASSET="${1:?usage: ./trigger_heat.sh <asset> [temperature C] [--show]}"
TEMP="${2:-51}"
SHOW=0
[ "$TEMP" = "--show" ] && { SHOW=1; TEMP=51; }
[ "${3:-}" = "--show" ] && SHOW=1

LINE=$(grep -m1 "^$ASSET=" heat-devices.env 2>/dev/null) || { echo "$ASSET is not armed. Run: python3 attach_track_to_monitor.py --asset $ASSET --apply" >&2; exit 1; }
REST="${LINE#*=}"; DEVICE="${REST%%:*}"; TOKEN="${REST#*:}"
VIB=$(python3 -c "print(0.74 if float('$TEMP') > 48 else 0.31)")

URL="https://$MQTT_HOST/api/v0002/device/types/TrackTempSensor/devices/$DEVICE/events/readings"
BODY="{\"temperature\":$TEMP,\"vibration\":$VIB}"
CA="certs/mas-public-ca.pem"

if [ "$SHOW" = 1 ]; then
  echo "curl --cacert $CA -u 'use-token-auth:<DEVICE_TOKEN>' -H 'Content-Type: application/json' -d '$BODY' $URL"
  exit 0
fi
code=$(curl -s -o /tmp/trigger_heat.out -w "%{http_code}" --cacert "$CA" -u "use-token-auth:$TOKEN" \
  -H "Content-Type: application/json" -d "$BODY" "$URL")
echo "$ASSET via $DEVICE: sent $BODY -> HTTP $code"
[ "$code" = 200 ] || { cat /tmp/trigger_heat.out; echo; exit 1; }
