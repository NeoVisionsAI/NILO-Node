# NiloCardmed — aprovisionamiento BLE desde NILO-Node

**Lee primero el documento maestro (autocontenido):**

[`../NiloCardmed-dev/docs/MENSAJE_AGENTE_NILONODE_BLE_PROVISIONING.md`](../../NiloCardmed-dev/docs/MENSAJE_AGENTE_NILONODE_BLE_PROVISIONING.md)

Ahí está todo: arquitectura hospital sin WiFi AP, GATT/UUIDs, auth, framing, catálogo de comandos, ejemplos JSON, API REST propuesta, frontend, checklist y troubleshooting.

## No confundir

| Documento / código | Para qué sirve |
|--------------------|----------------|
| [nilo-cardmed-integration.md](./nilo-cardmed-integration.md) | HTTP → **CardMed cloud** (JWT, QR, `/cardmed/process`) |
| `BluetoothManager` | Micrófonos BT clásicos / audio |
| Este flujo | **Pi NiloCardmed** por BLE GATT + JSON |

## Tarea en este repo

Implementación en NILO-Node:

- Módulo `src/nilo_node/nilocardmed/` (framing, cliente bleak/mock, servicio).
- API `GET/POST /api/v1/nilocardmed-device/*` (scan, connect, disconnect, auth, command, push-events).
- Config YAML `nilocardmed_device` en `config/models.py`.
- Pestaña portal **NiloCardmed BLE** (`nilocardmedble`).

Spec completa: [`MENSAJE_AGENTE_NILONODE_BLE_PROVISIONING.md`](MENSAJE_AGENTE_NILONODE_BLE_PROVISIONING.md).

**Prueba en campo:** instalar `bleak` (`pip install bleak` o extra `hardware`), usuario del proceso en grupo `bluetooth`, BlueZ activo. Flujo UI: escanear → conectar MAC → auth `0000` → `ping` / `device_status`.