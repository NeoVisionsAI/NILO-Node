#!/usr/bin/env bash
# Tras arrancar el contenedor: reiniciar WiFi AP vía API (sin scripts del repo en la VM).
set -euo pipefail

DEPLOY_DIR="${NILO_DEPLOY_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
CRED="${DEPLOY_DIR}/credentials.env"
API_PORT="${API_PORT:-8080}"

[[ -f "${CRED}" ]] || exit 0
# shellcheck disable=SC1090
set -a
source "${CRED}"
set +a

token="${NILO_LOCAL_API_TOKEN:-}"
[[ -n "${token}" ]] || exit 0

for i in $(seq 1 30); do
  if curl -sf "http://127.0.0.1:${API_PORT}/api/v1/health" >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

curl -sf -X POST \
  -H "Authorization: Bearer ${token}" \
  "http://127.0.0.1:${API_PORT}/api/v1/wifi/restart" >/dev/null 2>&1 || true
