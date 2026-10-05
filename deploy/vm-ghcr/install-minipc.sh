#!/usr/bin/env bash
# Primera instalación en mini PC (sin git clone). Ejecutar desde ~/nilo-node.
set -euo pipefail

DEPLOY_DIR="${NILO_DEPLOY_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
export NILO_DEPLOY_DIR="${DEPLOY_DIR}"

log() { printf '[nilo-install] %s\n' "$*"; }

cd "${DEPLOY_DIR}"

if [[ ! -f "${DEPLOY_DIR}/bootstrap.sh" ]]; then
  log "Ejecuta primero desde este directorio:"
  log "  curl -fsSL .../bootstrap.sh -o bootstrap.sh && chmod +x bootstrap.sh && ./bootstrap.sh"
  exit 1
fi

bash "${DEPLOY_DIR}/bootstrap.sh"

if [[ ! -f "${DEPLOY_DIR}/credentials.env" ]]; then
  log "Configuración inicial — credentials.env"
  bash "${DEPLOY_DIR}/configure.sh"
else
  log "credentials.env ya existe — omitiendo configure (usa ./configure.sh para cambiar)"
fi

if ! docker info >/dev/null 2>&1; then
  log "Docker no responde — instala docker.io y añade tu usuario al grupo docker"
  exit 1
fi

bash "${DEPLOY_DIR}/deploy.sh" "$@"

log "Listo. Actualizaciones futuras: cd ${DEPLOY_DIR} && ./update.sh"
