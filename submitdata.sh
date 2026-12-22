#   DELAY=0.2 ./submitdata.sh  faster
# Needs monitor.env: MQTT_HOST, MQTT_PORT, DEVICE_TOKEN (device auth token). mosquitto_pub must be installed.
set -euo pipefail
cd "$(dirname "$0")"
set -a; . ./monitor.env; set +a

ORG=masdemo; TYPE=TrackTempSensor; DEV=TRACK-01
DELAY="${DELAY:-2}"
# temp,vibration  (34.0-42.4 is the 6 h trend on TS-1142-S3; the rest follows the Thursday forecast to 49.4 C)
READINGS=(34.0,0.31 35.4,0.32 36.8,0.34 38.2,0.35 39.6,0.38 41.0,0.41 42.4,0.44 44.1,0.49 45.8,0.55 47.2,0.61 48.3,0.68 49.4,0.74)

# TLS: verify the broker certificate. Set MQTT_CAFILE=/path/ca.pem, or MQTT_INSECURE=1 for a self-signed demo broker.
TLS=(--cafile "${MQTT_CAFILE:-certs/mas-public-ca.pem}")
[ "${MQTT_INSECURE:-0}" = 1 ] && TLS=(--cafile "${MQTT_CAFILE:-certs/mas-public-ca.pem}" --insecure)
DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
if [ "$DRY" = 0 ]; then
  [ "${DEVICE_TOKEN:-changeme}" = "changeme" ] && { echo "Set DEVICE_TOKEN in monitor.env first." >&2; exit 1; }
  command -v mosquitto_pub >/dev/null || { echo "mosquitto_pub not found" >&2; exit 1; }
fi

for r in "${READINGS[@]}"; do
  t="${r%,*}"; v="${r#*,}"
  payload="{\"temperature\":$t,\"vibration\":$v}"
  if [ "$DRY" = 1 ]; then echo "would publish $payload"; continue; fi
  mosquitto_pub -h "$MQTT_HOST" -p "$MQTT_PORT" "${TLS[@]}" \
    -i "d:$ORG:$TYPE:$DEV" -u use-token-auth -P "$DEVICE_TOKEN" \
    -t "iot-2/evt/readings/fmt/json" -m "$payload" -q 1
  echo "published $payload"
  sleep "$DELAY"
done