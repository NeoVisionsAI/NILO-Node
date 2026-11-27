#!/usr/bin/env bash
# Portal /setup/ en el PC de desarrollo (sin Docker). Ver README «Quick start local».
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

export NILO_CONFIG_PATH="${NILO_CONFIG_PATH:-config/nilo-node.local.yaml}"
export NILO_LOCAL_API_TOKEN="${NILO_LOCAL_API_TOKEN:-dev-token}"
export NILO_SETUP_USERNAME="${NILO_SETUP_USERNAME:-admin}"
export NILO_SETUP_PASSWORD="${NILO_SETUP_PASSWORD:-admin}"

mkdir -p var/nilo-data

if ! python -c "import nilo_node" 2>/dev/null; then
  echo "[nilo-local] Instalando paquete editable…"
  pip install -e ".[dev]" -q
fi

echo "[nilo-local] Config: ${NILO_CONFIG_PATH}"
echo "[nilo-local] Portal:  http://127.0.0.1:8080/setup/"
echo "[nilo-local] Login:   usuario=${NILO_SETUP_USERNAME}  contraseña=${NILO_SETUP_PASSWORD}"
exec python -m nilo_node.main