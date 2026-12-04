# Guía de integración NILO-Node ↔ NiloCardmed por BLE

**Documento autocontenido** para el agente o desarrollador que implementa en **NILO-Node** el control de un **NiloCardmed** (Raspberry Pi en hospital) **sin usar la WiFi de aprovisionamiento** del dispositivo.

| Campo | Valor |
|-------|--------|
| **Audiencia** | Backend FastAPI + frontend local de NILO-Node |
| **Rol NILO-Node** | Cliente BLE **central** (conecta, escribe, escucha notify) |
| **Rol NiloCardmed** | Periférico GATT **servidor** (expone servicio UART + protocolo JSON) |
| **Contrato** | Idéntico al de `POST /api/command` del Pi (misma semántica que la GUI web) |

---

## Índice

1. [Resumen ejecutivo](#1-resumen-ejecutivo)
2. [Por qué BLE y no WiFi AP](#2-por-qué-ble-y-no-wifi-ap)
3. [Arquitectura](#3-arquitectura)
4. [Qué existe hoy en cada repo](#4-qué-existe-hoy-en-cada-repo)
5. [Requisitos en NiloCardmed (lado servidor)](#5-requisitos-en-nilocardmed-lado-servidor)
6. [Capa GATT (transporte)](#6-capa-gatt-transporte)
7. [Protocolo JSON](#7-protocolo-json)
8. [Autenticación y privilegios](#8-autenticación-y-privilegios)
9. [Framing BLE (respuestas grandes)](#9-framing-ble-respuestas-grandes)
10. [Cliente BLE en Python (bleak)](#10-cliente-ble-en-python-bleak)
11. [Paridad HTTP vs BLE (formato del cuerpo)](#11-paridad-http-vs-ble-formato-del-cuerpo)
12. [Mapa GUI web → comandos](#12-mapa-gui-web--comandos)
13. [Catálogo completo de comandos](#13-catálogo-completo-de-comandos)
14. [Ejemplos por área funcional](#14-ejemplos-por-área-funcional)
15. [Qué se puede configurar (persistencia en el Pi)](#15-qué-se-puede-configurar-persistencia-en-el-pi)
16. [Límites, tiempos y configuración BLE](#16-límites-tiempos-y-configuración-ble)
17. [Errores y recuperación](#17-errores-y-recuperación)
18. [Propuesta backend NILO-Node (API REST)](#18-propuesta-backend-nilo-node-api-rest)
19. [Propuesta frontend NILO-Node](#19-propuesta-frontend-nilo-node)
20. [Pruebas y criterios de aceptación](#20-pruebas-y-criterios-de-aceptación)
21. [Checklist de implementación](#21-checklist-de-implementación)
22. [Problemas frecuentes](#22-problemas-frecuentes)

---

## 1. Resumen ejecutivo

- El operador **no** necesita unirse al AP `Nilocardmed-Config-xxxx` ni abrir `http://192.168.4.1:8080` en el móvil.
- **NILO-Node** escanea, conecta por GATT, autentica y envía comandos JSON; las respuestas se muestran en su frontend.
- **Toda** la configuración accesible en la GUI del Pi (estado, WiFi, cámara, muestreo, CardMed, Bluetooth del Pi) está disponible por BLE con los **mismos comandos**.
- **No** reutilizar el `BluetoothManager` actual de NILO-Node (micrófonos Bluetooth clásico / audio).
- **No** confundir con la integración **CardMed cloud** (`/api/v1/cardmed/platform/*`, QR, JWT ICASS).
- Implementación recomendada: módulo nuevo `src/nilo_node/nilocardmed/` + dependencia **`bleak`**.

---

## 2. Por qué BLE y no WiFi AP

| Restricción hospital | Implicación |
|----------------------|-------------|
| No crear AP WiFi del Pi en UCI | Descartar flujo `Integracion_Frontend_WiFi.md` para el operador final |
| Intercambio punto a punto | BLE GATT entre Nilo-Node y NiloCardmed |
| Nilo-Node con pantalla propia | Backend Python hace GATT; el frontend solo llama REST local |

El Pi **puede** seguir usando WiFi **STA** (red del hospital) para subir muestras o hablar con servicios; eso se configura con `wifi_connect` **por BLE**, sin que el operador toque la red del Pi manualmente en ajustes del sistema.

---

## 3. Arquitectura

```mermaid
sequenceDiagram
  participant Op as Operador
  participant UI as Frontend NILO-Node
  participant API as FastAPI NILO-Node
  participant BLE as Cliente bleak
  participant CM as NiloCardmed GATT

  Op->>UI: Escanear / conectar / contraseña
  UI->>API: POST .../connect, .../auth
  API->>BLE: BleakClient + start_notify TX
  BLE->>CM: Write RX JSON auth
  CM-->>BLE: Notify TX respuesta
  Op->>UI: Configurar WiFi / CardMed / etc.
  UI->>API: POST .../command
  API->>BLE: Write RX JSON cmd
  CM-->>BLE: Notify(s) TX (con framing si hace falta)
  BLE-->>API: JSON reensamblado
  API-->>UI: data para pintar paneles
```

**Una sesión GATT activa:** serializar comandos en cola (no lanzar `wifi_connect` y `cardmed_test` en paralelo sobre el mismo enlace).

---

## 4. Qué existe hoy en cada repo

### NiloCardmed-dev (servidor — ya implementado)

| Pieza | Ubicación |
|-------|-----------|
| Router de comandos (HTTP + BLE comparten contexto) | `nilocardmed/main.py`, `nilocardmed/bluetooth/protocol.py` |
| Handlers / lista canónica de comandos | `nilocardmed/bluetooth/handlers.py` |
| Config Bluetooth, GATT bluezero | `nilocardmed/bluetooth/backends.py` |
| Framing TX | `nilocardmed/bluetooth/framing.py` |
| GUI de referencia (qué llama cada botón) | `nilocardmed/http/static/assets/app.js` |
| Protocolo detallado (complementario) | `docs/BLUETOOTH_PROTOCOL.md` |

### NILO-Node (cliente — **por implementar**)

| Pieza existente | Uso real |
|-----------------|----------|
| `BluetoothManager` + `discovery.py` | Micrófonos BT, grabación audio campañas |
| Pestaña CardMed + `cardmed-bt-*` en `web/static/app.js` | CardMed API cloud + heurística nombre "cardmed" en mics |
| `docs/nilo-cardmed-integration.md` | HTTP hacia **plataforma CardMed**, no hacia el Pi |

### Relación opcional WiFi Nilo-Node ↔ Pi

El Pi incluye `nilo_node_health`: si el Pi está en WiFi STA hacia una red cuyo SSID contiene `nilo` y `node`, puede hacer `GET` al `/health` del Node. Eso es **complementario** al BLE; no sustituye el cliente GATT para configurar.

---

## 5. Requisitos en NiloCardmed (lado servidor)

Para que la integración funcione en campo o en pruebas:

| Requisito | Comprobación |
|-----------|--------------|
| `bluetooth.enabled: true` en `data/config.json` | `bluetooth_status` → `runtime.service_running` |
| Backend **bluez**, no **mock** | Log: `Iniciando servicio Bluetooth (backend=bluez)` |
| BlueZ + D-Bus + `bluezero` en el proceso Python del Pi | Sin `No module named 'dbus'` en logs |
| Usuario del servicio en grupo `bluetooth` | Alias y GATT aplicables |
| Anuncio LE activo | `bluetooth_status` → `adapter_diag`, `visible_for_ble_scan` |

**Emparejamiento Bluetooth del sistema (PIN)** ≠ sesión de aprovisionamiento: hace falta **conectar GATT**, **suscribir TX notify** y hablar JSON.

---

## 6. Capa GATT (transporte)

### 6.1 UUID por defecto (Nordic UART Service)

| Elemento | UUID |
|----------|------|
| Servicio | `6e400010-b5a3-f393-e0a9-e50e24dcca9e` |
| RX (cliente → Pi) | `6e400011-b5a3-f393-e0a9-e50e24dcca9e` — Write / Write Without Response |
| TX (Pi → cliente) | `6e400012-b5a3-f393-e0a9-e50e24dcca9e` — Read + **Notify** |

Override: `config.json` → `bluetooth.service_uuid`, `rx_characteristic_uuid`, `tx_characteristic_uuid`, o variables `NILOCARDMED_BLUETOOTH__*`.

### 6.2 Descubrimiento

- Nombre anunciado: `bluetooth.device_name` (ej. `NiloCardmedBT`, `NiloCardmed-a1b2c3d4`).
- Filtro recomendado: prefijo de nombre `NiloCardmed` y/o UUID de servicio.
- En Linux: `BleakScanner.discover(timeout=…)` y filtrar `AdvertisementData.local_name`.

### 6.3 Orden de operaciones (obligatorio)

1. Conectar GATT (`BleakClient`).
2. `start_notify` en **TX** antes del primer comando.
3. Comando `auth` (sin token).
4. Resto de comandos con `"token"` en el JSON.
5. Usar `"id"` único por petición y empatar con la respuesta (`response.id`).
6. Un comando en vuelo a la vez (cola asyncio).

---

## 7. Protocolo JSON

### 7.1 Petición

Campos comunes:

| Campo | Obligatorio | Descripción |
|-------|-------------|-------------|
| `cmd` | Sí | Nombre del comando (o alias) |
| `id` | Recomendado | Correlación petición/respuesta |
| `token` | Casi siempre | Omitir solo en `auth` (si `require_auth=true`) |
| Resto | Según comando | Parámetros del comando (ver §11 BLE) |

### 7.2 Respuesta (envelope)

```json
{
  "ok": true,
  "cmd": "ping",
  "id": "42",
  "data": { "pong": true, "version": "0.1.0" },
  "error": null
}
```

Si `ok` es `false`, `error` es un código estable (`unauthorized`, `invalid_password`, `wifi_connection_failed`, `camera_error`, `cardmed_config_error`, `privileged_auth_required`, …). Puede incluir detalle `codigo: mensaje`.

### 7.3 Regla de parseo en el Pi (BLE)

En BLE, el Pi construye `CommandRequest` con `CommandRequest.from_dict(json)`:

- Reservados en la raíz: `cmd`, `id`, `token`, `password`.
- **Todo lo demás en la raíz** pasa al `payload` interno del handler.

Ejemplo válido por BLE:

```json
{"cmd":"wifi_connect","token":"abc","ssid":"Hospital-WiFi","password":"secreto","persist":true,"id":"9"}
```

---

## 8. Autenticación y privilegios

### 8.1 Comando `auth`

**Petición (BLE — campos en raíz):**

```json
{"cmd":"auth","password":"0000","id":"1"}
```

**Contraseñas aceptadas** (cualquiera vale):

1. `bluetooth.password` en `config.json` (por defecto **`0000`**).
2. `NILOCARDMED_CONNECTION_PASSWORD` / contraseña de conexión HTTP, si está definida en el entorno.

**Respuesta OK:**

```json
{
  "ok": true,
  "cmd": "auth",
  "id": "1",
  "data": {
    "token": "<string-opaco>",
    "expires_in": 3600,
    "device_name": "NiloCardmedBT"
  }
}
```

- TTL del token: `bluetooth.token_ttl_seconds` (default **3600**).
- Tras `auth` correcto, el Pi marca el token como **privilegiado** durante `privileged_ttl_seconds` (default **3600**).

**Errores:** `invalid_password` (negocio), `unauthorized` (comandos sin token válido).

### 8.2 Dos niveles de protección

| Nivel | Qué exige |
|-------|-----------|
| **Auth normal** | `token` válido en comandos (si `require_auth=true`, default) |
| **Privilegiado** | Token + sesión elevada (automática tras `auth` OK mientras no expire) |

Si un comando privilegiado devuelve `privileged_auth_required`:

- Volver a ejecutar `auth`, **o**
- Reenviar el comando con `"password"` en el JSON (raíz o payload según transporte).

### 8.3 Comandos privilegiados (lista cerrada)

| Comando | Alias |
|---------|--------|
| `wifi_connect` | `wifi_configure` |
| `sampling_set_interval` | `set_interval` |
| `sampling_set_window` | `set_monitor_window` |
| `camera_set_device` | `set_camera_device` |
| `cardmed_configure` | `configure_cardmed`, `configurar` |
| `cardmed_scan_qr` | `scan_cardmed_qr` |
| `bluetooth_configure` | `configure_bluetooth` |
| `bluetooth_restart` | — |
| `time_sync` | — |

---

## 9. Framing BLE (respuestas grandes)

Las notificaciones ATT suelen limitarse a **~512 bytes**. Con `ble_framing_enabled=true` (default), el Pi envía varios notifies:

```json
{"t":"f","i":0,"n":3,"d":"primer fragmento del JSON de respuesta completo"}
```

| Campo | Significado |
|-------|-------------|
| `t` | Siempre `"f"` |
| `i` | Índice 0 … n−1 |
| `n` | Total de fragmentos |
| `d` | Trozo UTF-8 del JSON final |

**Algoritmo cliente:**

1. Si el notify **no** tiene `"t":"f"`, es la respuesta final → parsear como `CommandResponse`.
2. Si tiene `"t":"f"`, acumular `parts[i]=d` hasta tener `n` fragmentos → `full = "".join(parts[0:n])` → `json.loads(full)`.
3. Reiniciar acumulador al empezar una **nueva** secuencia (o por timeout si faltan frames).

**Correlación:** en la práctica las respuestas llegan en orden para un comando serializado; si hay dudas, correlacionar por ventana temporal (un write RX → una respuesta reensamblada).

**Peticiones RX grandes:** mismo formato de frames **hacia** el Pi si el JSON supera `max_message_bytes` (default 512). El Pi reensambla con `BleFramer.feed_rx`.

---

## 10. Cliente BLE en Python (bleak)

### 10.1 Esqueleto lógico

```python
# Pseudocódigo — asyncio + bleak

class NiloCardmedBleClient:
    def __init__(self, address: str, service_uuid: str, rx_uuid: str, tx_uuid: str):
        self.address = address
        self.service_uuid = service_uuid
        self.rx_uuid = rx_uuid
        self.tx_uuid = tx_uuid
        self.client: BleakClient | None = None
        self.token: str | None = None
        self._rx_queue: asyncio.Queue[dict] = asyncio.Queue()
        self._frame_parts: dict[int, str] = {}
        self._frame_total: int | None = None

    def _on_notify(self, _handle: int, data: bytearray) -> None:
        text = data.decode("utf-8")
        obj = json.loads(text)
        if obj.get("t") != "f":
            self._frame_parts.clear()
            self._frame_total = None
            self._rx_queue.put_nowait(obj)
            return
        i, n, d = int(obj["i"]), int(obj["n"]), str(obj["d"])
        if self._frame_total is None:
            self._frame_total = n
            self._frame_parts = {}
        self._frame_parts[i] = d
        if len(self._frame_parts) >= n:
            full = "".join(self._frame_parts[j] for j in range(n))
            self._frame_parts.clear()
            self._frame_total = None
            self._rx_queue.put_nowait(json.loads(full))

    async def connect(self) -> None:
        self.client = BleakClient(self.address)
        await self.client.connect()
        await self.client.start_notify(self.tx_uuid, self._on_notify)

    async def command(self, cmd: str, *, id: str, **fields) -> dict:
        assert self.client and self.client.is_connected
        body = {"cmd": cmd, "id": id, **fields}
        if cmd != "auth" and self.token:
            body["token"] = self.token
        await self.client.write_gatt_char(self.rx_uuid, json.dumps(body).encode("utf-8"), response=False)
        resp = await asyncio.wait_for(self._rx_queue.get(), timeout=120.0)
        if cmd == "auth" and resp.get("ok") and resp.get("data", {}).get("token"):
            self.token = resp["data"]["token"]
        return resp

    async def auth(self, password: str) -> dict:
        return await self.command("auth", id="auth-1", password=password)
```

### 10.2 Dependencias y host

- Paquete: `bleak` (añadir a dependencias de NILO-Node).
- Host Linux: adaptador BLE, servicio **bluetooth** activo, usuario del proceso en grupo **`bluetooth`**.
- Timeouts sugeridos (ver §16): escaneo 15 s, `wifi_connect` / `cardmed_test` hasta **90 s**.

---

## 11. Paridad HTTP vs BLE (formato del cuerpo)

La GUI web envía:

```json
{"cmd":"wifi_connect","id":"173…","payload":{"ssid":"…","password":"…","persist":true}}
```

y el token en cabecera `Authorization: Bearer …` **o** en el cuerpo.

| Transporte | Dónde van `ssid`, `password`, etc. |
|------------|--------------------------------------|
| **HTTP** (`/api/command`) | Dentro de `"payload": { … }` |
| **BLE** (write RX) | En la **raíz** del JSON (junto a `cmd`, `token`, `id`) |

El cliente NILO-Node por BLE debe **aplanar** parámetros a la raíz. El proxy REST interno puede aceptar `payload` anidado y aplanar antes de escribir GATT.

---

## 12. Mapa GUI web → comandos

Referencia: `nilocardmed/http/static/assets/app.js`.

| Pestaña / acción | Comando(s) | Payload típico (raíz BLE) |
|------------------|------------|---------------------------|
| Login | `auth` | `password` |
| Estado — refrescar | `device_status` | — |
| Estado — health Nilo-Node | `nilo_node_health` | — |
| Bluetooth — panel | `bluetooth_status` | — |
| Bluetooth — guardar | `bluetooth_configure` | `enabled`, `advertise`, `device_name`, `password`, `apply_now` |
| Bluetooth — republicar | `bluetooth_refresh` | — |
| Bluetooth — reiniciar GATT | `bluetooth_restart` | — |
| WiFi — escanear | `wifi_scan` | `rescan: true` |
| WiFi — conectar | `wifi_connect` | `ssid`, `password`, `persist: true` |
| Cámara — listar | `camera_list`, `camera_get_device` | — |
| Cámara — guardar dispositivo | `camera_set_device` | `device` (ruta `/dev/videoX`) |
| Cámara — captura prueba | `camera_capture_test` | `device`, `mode`: `chunked` (BLE) o `base64` |
| Cámara — trozos | `camera_capture_chunk` | `capture_id`, `index` |
| Muestreo — intervalo | `sampling_set_interval` | `interval_seconds` |
| CardMed — leer | `cardmed_get` | — |
| CardMed — código | `cardmed_configure` | `config_code` |
| CardMed — JSON | `cardmed_configure` | `config_json` (string u objeto según handler) |
| CardMed — QR | `cardmed_scan_qr` | `apply: true` |
| CardMed — prueba | `cardmed_test` | `skip_upload: true` (dev) |

**Pantalla principal recomendada en NILO-Node:** `device_status` (alias `dashboard`, `status_panel`) — mismo agregado que el panel Estado del Pi.

---

## 13. Catálogo completo de comandos

Lista alineada con `register_operation_handlers` en `nilocardmed/bluetooth/handlers.py`. Usar `commands_list` tras autenticar para ver aliases en runtime.

### Sesión y sistema

| Comando | Alias | Auth | Priv. |
|---------|-------|------|-------|
| `auth` | — | No | — |
| `ping` | — | Sí | — |
| `commands_list` | `list_commands` | Sí | — |
| `device_status` | `dashboard`, `status_panel` | Sí | — |
| `health_status` | `health`, `system_health` | Sí | — |
| `system_info` | — | Sí | — |
| `battery_status` | `power_status`, `battery` | Sí | — |
| `storage_status` | — | Sí | — |
| `events_list` | — | Sí | — |
| `sampler_history` | — | Sí | — |
| `time_get` | — | Sí | — |
| `time_sync` | — | Sí | **Sí** |
| `nilo_node_health` | `check_nilo_node`, `nilo_node_check` | Sí | — |

### WiFi

| Comando | Alias | Priv. |
|---------|-------|-------|
| `wifi_scan` | — | — |
| `wifi_connect` | `wifi_configure` | **Sí** |
| `wifi_disconnect` | — | — |
| `wifi_status` | — | — |
| `wifi_test` | — | — |

### Cámara

| Comando | Alias | Priv. |
|---------|-------|-------|
| `camera_list` | `list_cameras` | — |
| `camera_get_device` | — | — |
| `camera_set_device` | `set_camera_device` | **Sí** |
| `camera_capture_test` | `capture_test` | — |
| `camera_capture_chunk` | — | — |
| `camera_test` | `test_camera` | — |

### Muestreo

| Comando | Alias | Priv. |
|---------|-------|-------|
| `sampling_get` | — | — |
| `sampling_set_interval` | `set_interval` | **Sí** |
| `sampling_set_window` | `set_monitor_window` | **Sí** |

### CardMed (dispositivo local)

| Comando | Alias | Priv. |
|---------|-------|-------|
| `cardmed_get` | `get_cardmed_config` | — |
| `cardmed_configure` | `configure_cardmed`, `configurar` | **Sí** |
| `cardmed_scan_qr` | `scan_cardmed_qr` | **Sí** |
| `cardmed_test` | `probar_cardmed`, `test_cardmed`, `probar` | — |

### Bluetooth del Pi

| Comando | Alias | Priv. |
|---------|-------|-------|
| `bluetooth_get` | `get_bluetooth_config` | — |
| `bluetooth_status` | — | — |
| `bluetooth_configure` | `configure_bluetooth` | **Sí** |
| `bluetooth_refresh` | `bluetooth_republish` | — |
| `bluetooth_restart` | — | **Sí** |

---

## 14. Ejemplos por área funcional

### 14.1 Sesión

```json
{"cmd":"ping","token":"…","id":"ping-1"}
```

```json
{"ok":true,"cmd":"ping","id":"ping-1","data":{"pong":true,"version":"0.1.0"}}
```

### 14.2 WiFi

```json
{"cmd":"wifi_scan","token":"…","rescan":true,"id":"scan-1"}
```

```json
{"cmd":"wifi_connect","token":"…","ssid":"Hospital-Guest","password":"***","persist":true,"id":"wifi-1"}
```

Respuesta OK típica en `data`: `connected`, `ssid`, `ip_address`, `connectivity_ok`, `success`.

### 14.3 CardMed

```json
{"cmd":"cardmed_configure","token":"…","site_id":"UCI-3","device_label":"Monitor-A","operator_id":"op-1","id":"cm-1"}
```

También:

```json
{"cmd":"cardmed_configure","token":"…","config_code":"<código>","id":"cm-2"}
```

```json
{"cmd":"cardmed_test","token":"…","skip_upload":false,"dry_run":false,"id":"cm-test-1"}
```

La respuesta incluye `data.steps[]` con pasos WiFi, captura, SER, etc.

### 14.4 Cámara (recomendado BLE)

```json
{"cmd":"camera_capture_test","token":"…","device":"/dev/video0","mode":"chunked","id":"cap-1"}
```

Luego bucle:

```json
{"cmd":"camera_capture_chunk","token":"…","capture_id":"<id>","index":0,"id":"chunk-0"}
```

### 14.5 Bluetooth del Pi

```json
{"cmd":"bluetooth_configure","token":"…","device_name":"NiloCardmed-UCI3","enabled":true,"advertise":true,"apply_now":true,"id":"bt-1"}
```

---

## 15. Qué se puede configurar (persistencia en el Pi)

Los comandos de escritura actualizan `data/config.json` (y secretos en fichero aparte según el campo).

### 15.1 `cardmed_configure` — campos aceptados

Extraídos por `extract_cardmed_patch` (`nilocardmed/cardmed/validation.py`):

| Campo | Descripción |
|-------|-------------|
| `enabled` | Activa módulo CardMed en el Pi |
| `site_id` | Identificador de sitio |
| `device_label` | Etiqueta dispositivo |
| `location` | Ubicación física |
| `operator_id` | Operador |
| `sync_device_id_to_ser` | Sincroniza `ser.device_id` |
| `metadata`, `extra` | Objetos JSON libres |
| `test_upload_enabled`, `test_require_wifi`, `test_require_connectivity` | Flags de prueba |
| `test_min_image_bytes`, `test_min_width`, `test_min_height` | Validación imagen |
| `test_delete_capture_after_success`, `test_dry_run_default` | Comportamiento prueba |

Alternativas de entrada: `config_code`, `config_json`, objeto anidado `cardmed`, o campos sueltos de la tabla.

### 15.2 `bluetooth_configure`

| Campo | Efecto |
|-------|--------|
| `enabled` | BLE on/off (puede requerir reinicio proceso) |
| `advertise` | Anuncio LE |
| `device_name` | Nombre visible (1–32 caracteres) |
| `password` | Contraseña `auth` BLE (mín. 4 caracteres) |
| `apply_now` | default `true` — aplica runtime sin reiniciar si es posible |

### 15.3 `wifi_connect`

Persiste `ssid` / contraseña en config si `persist: true`.

### 15.4 `sampling_set_interval` / `sampling_set_window`

Persisten intervalo y ventana temporal de muestreo.

### 15.5 `camera_set_device`

Persiste `camera.device_path`.

---

## 16. Límites, tiempos y configuración BLE

### 16.1 Límites por defecto (`BluetoothSettings`)

| Parámetro | Default | Uso |
|-----------|---------|-----|
| `max_message_bytes` | 512 | Tamaño petición RX reensamblada |
| `max_response_bytes` | 4096 | Respuestas genéricas |
| `max_image_response_bytes` | 32768 | `camera_capture_test` mode=base64 |
| `max_chunk_response_bytes` | 4096 | `camera_capture_chunk` |
| `ble_framing_enabled` | true | Fragmentación TX |
| `ble_max_notification_bytes` | 512 | Tope por notify |
| `ble_frame_payload_bytes` | 200 | Bytes JSON por frame |
| `ble_inter_frame_delay_ms` | 15 | Pausa entre notifies en Pi |

### 16.2 Timeouts UI de referencia (segundos)

Tomados de la GUI del Pi (`app.js`):

| Operación | ms |
|-----------|-----|
| Auth / comando genérico | 30000 |
| Dashboard | 10000 |
| WiFi scan / connect | 90000 |
| CardMed test | 90000 |

En NILO-Node, propagar timeouts similares en el frontend y en `asyncio.wait_for` del cliente.

---

## 17. Errores y recuperación

| Síntoma | Causa probable | Acción cliente |
|---------|----------------|----------------|
| `unauthorized` | Token ausente o caducado | `auth` de nuevo |
| `invalid_password` | Contraseña auth incorrecta | Mostrar formulario |
| `privileged_auth_required` | Sesión elevada expirada | `auth` o `password` en comando |
| `response_too_large` | Respuesta excede límite del comando | Usar `chunked` / `camera_capture_chunk` |
| Desconexión GATT | Distancia, interferencia, restart BT Pi | Reconectar + `auth` |
| Backend `mock` en Pi | Sin dbus/bluezero en proceso | Arreglar despliegue Pi (no es bug del Node) |
| Emparejado en móvil pero sin datos | Sin GATT/notify | Implementar cliente bleak, no solo pairing |

---

## 18. Propuesta backend NILO-Node (API REST)

**Prefijo:** `/api/v1/nilocardmed-device/` (no colisionar con `/api/v1/cardmed/platform/`).

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/status` | Adaptador local, sesión BLE (MAC, connected, token_expires_at) |
| POST | `/scan` | Body opcional `timeout_seconds`; lista dispositivos `NiloCardmed*` |
| POST | `/connect` | `{"address":"AA:BB:CC:DD:EE:FF"}` |
| POST | `/disconnect` | Cierra GATT |
| POST | `/auth` | `{"password":"…"}` → token en servidor |
| POST | `/command` | `{"cmd":"…","payload":{…},"id":"…"}` → aplanar y enviar por BLE |
| GET | `/commands` | Resultado cacheado de `commands_list` |

### Estructura de paquetes sugerida

```
src/nilo_node/nilocardmed/
  __init__.py
  config.py          # NiloCardmedDeviceSettings (YAML)
  framing.py         # Reensamblado TX (copiar lógica de §9)
  client.py          # BleakClient wrapper, cola comandos
  session.py         # token, expires_at
  service.py         # scan/connect/auth/command
  router.py          # FastAPI routes
```

Registrar router en `api/app.py` junto a los demás; **no** mezclar con `create_bluetooth_router` de audio.

### Config YAML ejemplo

```yaml
nilocardmed_device:
  enabled: true
  scan_timeout_seconds: 15
  connect_timeout_seconds: 30
  command_timeout_seconds: 120
  default_password: "0000"
  service_uuid: "6e400010-b5a3-f393-e0a9-e50e24dcca9e"
  rx_uuid: "6e400011-b5a3-f393-e0a9-e50e24dcca9e"
  tx_uuid: "6e400012-b5a3-f393-e0a9-e50e24dcca9e"
  name_prefix: "NiloCardmed"
```

---

## 19. Propuesta frontend NILO-Node

### Nueva sección: **NiloCardmed (BLE)**

Flujo:

1. **Escanear** → tabla nombre, MAC, RSSI.
2. **Conectar** → indicador enlace GATT.
3. **Contraseña** → `auth` (hint: default `0000`).
4. **Pestañas** espejo de la GUI Pi: Estado, WiFi, Cámara, CardMed, Muestreo, Bluetooth.

Estados UX:

- `disconnected` | `scanning` | `connecting` | `connected` | `authenticated` | `error`
- Cola global: un comando largo bloquea botones duplicados (como `commandBusy` en `app.js`).
- No mostrar tokens ni contraseñas en logs.

**No** reutilizar UI `cardmed-bt-discover-list` / micrófonos de la pestaña CardMed cloud.

---

## 20. Pruebas y criterios de aceptación

### En NiloCardmed (antes del Node)

```bash
cd NiloCardmed-dev
NILOCARDMED_DATA_DIR=./data python -m nilocardmed.main bluetooth test-session
```

### Script mínimo desde Node (manual)

1. Scan → conectar MAC del Pi.
2. Notify TX.
3. `auth` password `0000`.
4. `device_status`, `wifi_scan`, `cardmed_get`.

### Criterios de aceptación

- [ ] Configurar CardMed y WiFi del Pi **sin** AP WiFi del Pi.
- [ ] `device_status` en frontend Node con datos coherentes.
- [ ] Framing multi-notify en respuestas grandes.
- [ ] Reconexión tras pérdida de enlace.
- [ ] Tokens no en logs; contraseñas enmascaradas en UI.

---

## 21. Checklist de implementación

1. [ ] `bleak` + permisos BlueZ en el host del Node.
2. [ ] Módulo `nilocardmed/` (client, framing, session, service, router).
3. [ ] API `/api/v1/nilocardmed-device/*`.
4. [ ] Config YAML `nilocardmed_device`.
5. [ ] Frontend pestaña dedicada.
6. [ ] Tests unitarios de framing JSON.
7. [ ] Test integración contra Pi real o `bluetooth test-session`.
8. [ ] Documentación en NILO-Node: `docs/nilocardmed-ble-provisioning.md` (puntero a este archivo).

---

## 22. Problemas frecuentes

| Observación | Explicación |
|-------------|-------------|
| Veo el nombre en el escáner del SO pero “no hay servicio” | Pi en backend **mock** → no hay GATT real |
| PIN / emparejamiento OK, sin JSON | Falta cliente GATT (solo pairing clásico) |
| `bluezero=False` en logs pero nombre OK | Solo `bluetoothctl` aplicó alias; GATT sigue necesitando bluez |
| HTTP del Pi funciona, BLE no | Distinto transporte; misma lógica de comandos, distinto formato cuerpo (§11) |
| Hospital prohíbe WiFi **AP** | Este diseño evita AP; **STA** del Pi a red hospitalaria sigue siendo configurable por BLE |

---

## Anexo — mensaje de una línea para el agente

Integrar en NILO-Node un **cliente BLE GATT** (`bleak`) hacia NiloCardmed (UUID `6e400010-…`, RX write, TX notify), protocolo **JSON** con `auth` → `token`, parámetros en **raíz** del JSON (no solo `payload`), **framing** `{"t":"f","i","n","d"}`, API REST `/api/v1/nilocardmed-device/`, UI nueva «NiloCardmed (BLE)» con paridad `app.js` del Pi. No usar `BluetoothManager` de mics. Spec completa: **`NiloCardmed-dev/docs/MENSAJE_AGENTE_NILONODE_BLE_PROVISIONING.md`** (este documento).

---

*Última revisión: alineado con `nilocardmed/bluetooth/handlers.py` y `nilocardmed/http/static/assets/app.js` en NiloCardmed-dev.*