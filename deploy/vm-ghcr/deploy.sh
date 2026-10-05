#!/usr/bin/env bash
# docker compose pull + up (imagen GHCR, sin build local).
set -euo pipefail

DEPLOY_DIR="${NILO_DEPLOY_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
CRED="${DEPLOY_DIR}/credentials.env"
COMPOSE_FILE="${DEPLOY_DIR}/compose.yaml"
PROJECT="${COMPOSE_PROJECT:-nilo-node}"

log() { printf '[nilo-deploy] %s\n' "$*"; }
warn() { printf '[nilo-deploy] WARN: %s\n' "$*" >&2; }
die() { printf '[nilo-deploy] ERROR: %s\n' "$*" >&2; exit 1; }

install_systemd=0
foreground=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --install-systemd) install_systemd=1; shift ;;
    --foreground) foreground=1; shift ;;
    *) die "Unknown option: $1" ;;
  esac
done

[[ -f "${CRED}" ]] || die "Missing ${CRED} — run ./configure.sh first"
[[ -f "${COMPOSE_FILE}" ]] || die "Missing ${COMPOSE_FILE} — run ./bootstrap.sh"

# shellcheck disable=SC1090
set -a
source "${CRED}"
set +a

[[ -n "${NILO_NODE_IMAGE:-}" ]] || die "NILO_NODE_IMAGE empty in credentials.env"

mkdir -p "${DEPLOY_DIR}/config"
if [[ ! -f "${DEPLOY_DIR}/config/nilo-node.yaml" ]]; then
  if [[ -f "${DEPLOY_DIR}/config/nilo-node.example.yaml" ]]; then
    cp "${DEPLOY_DIR}/config/nilo-node.example.yaml" "${DEPLOY_DIR}/config/nilo-node.yaml"
    log "Created config/nilo-node.yaml from example"
  else
    warn "config/nilo-node.yaml missing — container will use default baked in image if mount fails"
  fi
fi

cd "${DEPLOY_DIR}"
DC=(docker compose -p "${PROJECT}" --env-file "${CRED}" -f "${COMPOSE_FILE}")

log "Pulling ${NILO_NODE_IMAGE}..."
"${DC[@]}" pull

log "Starting nilo-node..."
"${DC[@]}" up -d --remove-orphans

if [[ -x "${DEPLOY_DIR}/post-deploy.sh" ]]; then
  NILO_DEPLOY_DIR="${DEPLOY_DIR}" bash "${DEPLOY_DIR}/post-deploy.sh" || warn "post-deploy hook failed"
fi

if curl -sf "http://127.0.0.1:8080/api/v1/health" >/dev/null 2>&1; then
  log "Health OK — http://127.0.0.1:8080/api/v1/health"
  log "Portal — http://127.0.0.1:8080/setup/ (AP: http://192.168.50.1:8080/setup/)"
else
  warn "Health not ready yet — check: docker logs nilo-node"
fi

if [[ "${install_systemd}" -eq 1 ]]; then
  need_root=0
  [[ "${EUID:-0}" -eq 0 ]] || need_root=1
  if [[ "${need_root}" -eq 1 ]]; then
    warn "Run with sudo for --install-systemd"
  else
    unit="/etc/systemd/system/nilo-node-vm.service"
    sed "s|@DEPLOY_DIR@|${DEPLOY_DIR}|g" "${DEPLOY_DIR}/nilo-node-vm.service" > "${unit}"
    systemctl daemon-reload
    systemctl enable nilo-node-vm.service
    systemctl start nilo-node-vm.service || true
    log "systemd: nilo-node-vm.service enabled"
  fi
fi

if [[ "${foreground}" -eq 1 ]]; then
  "${DC[@]}" logs -f
fi
