#!/usr/bin/env bash
# Build and deploy the Resilient Railway apps to the OpenShift cluster you are logged in to (`oc whoami`).
# Re-run it to ship a new version: it rebuilds the image and restarts the pod. The API key is read from maximo.env
# and stored only in the cluster secret `rr-maximo`; it never goes into the image or the repo.
set -euo pipefail
cd "$(dirname "$0")/.."
NS=${NS:-resilient-railway}

oc get project "$NS" >/dev/null 2>&1 || oc new-project "$NS" --display-name="Resilient Railway" >/dev/null
oc project "$NS" >/dev/null

# Secret: from maximo.env (local) without echoing it
get() { grep -E "^$1=" maximo.env | head -1 | cut -d= -f2- | sed "s/^['\"]//;s/['\"]$//"; }
oc create secret generic rr-maximo -n "$NS" \
  --from-literal=MAXIMO_BASE_URL="$(get MAXIMO_BASE_URL)" --from-literal=MAXIMO_APIKEY="$(get MAXIMO_APIKEY)" \
  --from-literal=MAXIMO_SITE="$(get MAXIMO_SITE)" --from-literal=MAXIMO_ORG="$(get MAXIMO_ORG)" \
  --dry-run=client -o yaml | oc apply -f - >/dev/null

# Build context: the apps and only the two geometry files the app reads
STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/demo-data/data/04-network"
cp -R apps "$STAGE/apps"; rm -rf "$STAGE/apps/__pycache__"
cp demo-data/data/04-network/track-centreline-wales.geojson demo-data/data/04-network/waymarks-wales.geojson "$STAGE/demo-data/data/04-network/"
cp deploy/Dockerfile "$STAGE/Dockerfile"

oc get bc/resilient-railway >/dev/null 2>&1 || oc new-build --name resilient-railway --binary --strategy=docker >/dev/null
oc start-build resilient-railway --from-dir="$STAGE" --follow

oc apply -f deploy/manifests.yaml
oc rollout restart deployment/resilient-railway >/dev/null
oc rollout status deployment/resilient-railway --timeout=180s
echo "URL: https://$(oc get route resilient-railway -o jsonpath='{.spec.host}')/"
