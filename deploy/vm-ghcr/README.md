# NILO-Node — despliegue VM sin código (GHCR)

Patrón estándar: [docs/09.ghcr_vm_deploy_standard.md](../../docs/09.ghcr_vm_deploy_standard.md)  
Guía específica: [docs/10.ghcr_nilo_node_deploy.md](../../docs/10.ghcr_nilo_node_deploy.md)

**Primera vez:** `bootstrap.sh` → `configure.sh` → `docker login ghcr.io` (si privado) → `./update.sh`  
**Tras cada push a main:** `./update.sh`
