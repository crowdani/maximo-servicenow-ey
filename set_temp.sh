#!/usr/bin/env bash
# Send one rail-temperature reading for device TRACK-01 to MAS Monitor over HTTPS (the demo's "curl").
#   ./set_temp.sh 49.4            # temperature only (vibration defaults to 0.74 when over the limit, else 0.31)
#   ./set_temp.sh 49.4 0.80       # temperature and vibration
#   ./set_temp.sh 49.4 --show     # print the curl command instead of running it
# Needs monitor.env: MQTT_HOST, DEVICE_TOKEN. Same device and token as submitdata.sh (MQTT); this is the HTTP route.
set -euo pipefail
cd "$(dirname "$0")"
set -a; . ./monitor.env; set +a

TEMP="${1:?usage: ./set_temp.sh <temperature C> [vibration] [--show]}"
VIB="${2:-}"
SHOW=0
[ "$VIB" = "--show" ] && { SHOW=1; VIB=""; }
[ "${3:-}" = "--show" ] && SHOW=1
if [ -z "$VIB" ]; then
  VIB=$(python3 -c "print(0.74 if float('$TEMP') > 48 else 0.31)")
fi

URL="https://$MQTT_HOST/api/v0002/device/types/TrackTempSensor/devices/TRACK-01/events/readings"
BODY="{\"temperature\":$TEMP,\"vibration\":$VIB}"
CA="${MQTT_CAFILE:-certs/mas-public-ca.pem}"

if [ "$SHOW" = 1 ]; then
  echo "curl --cacert $CA -u 'use-token-auth:<DEVICE_TOKEN>' -H 'Content-Type: application/json' -d '$BODY' $URL"
  exit 0
fi
code=$(curl -s -o /tmp/set_temp.out -w "%{http_code}" --cacert "$CA" -u "use-token-auth:$DEVICE_TOKEN" \
  -H "Content-Type: application/json" -d "$BODY" "$URL")
echo "sent $BODY -> HTTP $code"
[ "$code" = 200 ] || { cat /tmp/set_temp.out; exit 1; }
