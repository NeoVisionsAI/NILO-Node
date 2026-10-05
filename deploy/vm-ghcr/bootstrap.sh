#!/usr/bin/env bash
# Descarga/actualiza scripts de deploy/vm-ghcr (sin clonar el repo completo).
set -euo pipefail

REPO="${NILO_GHCR_REPO:-NeoVisions/NILO-Node}"
BRANCH="${NILO_GHCR_BRANCH:-main}"
DEPLOY_DIR="${NILO_DEPLOY_DIR:-${PWD}}"

RAW="https://raw.githubusercontent.com/${REPO}/${BRANCH}"

log() { printf '[nilo-bootstrap] %s\n' "$*"; }
die() { printf '[nilo-bootstrap] ERROR: %s\n' "$*" >&2; exit 1; }

command -v curl >/dev/null 2>&1 || die "curl required"

mkdir -p "${DEPLOY_DIR}/config"

VM_FILES=(
  compose.yaml
  credentials.env.example
  configure.sh
  deploy.sh
  update.sh
  sync.sh
  run.sh
  README.md
  nilo-node-vm.service
  post-deploy.sh
  install-minipc.sh
)

for name in "${VM_FILES[@]}"; do
  dest="${DEPLOY_DIR}/${name}"
  log "Fetching ${name}..."
  curl -fsSL "${RAW}/deploy/vm-ghcr/${name}" -o "${dest}"
  if [[ "${name}" == *.sh ]]; then
    chmod +x "${dest}"
  fi
done

if [[ ! -f "${DEPLOY_DIR}/credentials.env" ]]; then
  log "credentials.env not found — copy credentials.env.example or run ./configure.sh"
else
  log "Keeping existing credentials.env"
fi

if [[ ! -f "${DEPLOY_DIR}/config/nilo-node.yaml" ]]; then
  log "Fetching config/nilo-node.example.yaml..."
  curl -fsSL "${RAW}/config/nilo-node.example.yaml" -o "${DEPLOY_DIR}/config/nilo-node.example.yaml" || true
  if [[ -f "${DEPLOY_DIR}/config/nilo-node.example.yaml" ]]; then
    cp "${DEPLOY_DIR}/config/nilo-node.example.yaml" "${DEPLOY_DIR}/config/nilo-node.yaml"
    log "Created config/nilo-node.yaml from example"
  fi
fi

log "Fetching bootstrap.sh (self-update)..."
curl -fsSL "${RAW}/deploy/vm-ghcr/bootstrap.sh" -o "${DEPLOY_DIR}/bootstrap.sh"
chmod +x "${DEPLOY_DIR}/bootstrap.sh"
bash -n "${DEPLOY_DIR}/bootstrap.sh"

log "Bootstrap complete in ${DEPLOY_DIR}"
