#!/usr/bin/env bash
# Comando único tras cada push: scripts + imagen (o solo una parte).
set -euo pipefail

DEPLOY_DIR="${NILO_DEPLOY_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
MODE="${1:-all}"

run_bootstrap() {
  NILO_DEPLOY_DIR="${DEPLOY_DIR}" bash "${DEPLOY_DIR}/bootstrap.sh"
}

run_deploy() {
  NILO_DEPLOY_DIR="${DEPLOY_DIR}" bash "${DEPLOY_DIR}/deploy.sh"
}

case "${MODE}" in
  all)
    run_bootstrap
    run_deploy
    ;;
  image)
    run_deploy
    ;;
  scripts)
    run_bootstrap
    ;;
  *)
    echo "Usage: $0 [all|image|scripts]" >&2
    exit 1
    ;;
esac
