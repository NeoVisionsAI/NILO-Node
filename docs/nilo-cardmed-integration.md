# nilo-node ↔ CardMed — guía del cliente en el nodo

Documento para **nilo-node** (proceso en el edge que captura imagen, escanea QR y llama a CardMed). **No** describe la API interna del backend NILO; el nodo es quien ejecuta HTTP hacia CardMed.

Audiencia: agente o desarrollador de **nilo-node**.

**Implementación en NILO-Node (código):**

| Componente | Ruta |
|------------|------|
| Parseo QR | `src/nilo_node/cardmed/qr_parser.py` |
| Binding local (`0600`) | `src/nilo_node/cardmed/binding_store.py` |
| Cliente HTTP CardMed | `src/nilo_node/cardmed/platform_client.py` |
| Orquestación | `src/nilo_node/cardmed/platform_service.py` |
| API portal | `GET/POST/DELETE /api/v1/cardmed/platform/*` |
| UI setup | pestaña **CardMed** → sección «API CardMed (monitor / QR)» |
| Config YAML | `cardmed.api_base`, `login_username`, `login_password` + env `CARDMED_*` |

---

## 1. Rol del nodo

| Responsabilidad del nodo | Fuera de alcance en este doc |
|--------------------------|------------------------------|
| Leer QR (foto / cámara) | Alta de configs en el Config Builder |
| Parsear payload CardMed | Gestión `GET /devices/authorized/` (web) |
| Guardar config + credenciales **en el nodo** | Admin de usuarios CardMed |
| Login JWT y llamadas `POST /cardmed/process` | |

El backend NILO, si existe, puede recibir **resultados** de lectura (JSON de parámetros) por su propio canal; eso no sustituye las llamadas del nodo a CardMed.

---

## 2. Conectividad

### 2.1 URLs base

Configurar en el nodo (env o fichero de config):

| Variable sugerida | Ejemplo ICASS |
|-------------------|---------------|
| `CARDMED_API_BASE` | `https://icass.ugr.es/cardmed/api` |
| `CARDMED_LOGIN_USER` | usuario técnico del nodo |
| `CARDMED_LOGIN_PASSWORD` | secreto del nodo (permisos 600) |

- Sin barra final en `CARDMED_API_BASE`.
- Paths del documento = relativos a esa base (`/health` → `{CARDMED_API_BASE}/health`).

### 2.2 Comprobar servicio

```http
GET /health
```

Sin autenticación. Útil al arranque del nodo.

```json
{
  "status": "ok",
  "mongodb": true,
  "ocr_engine": "paddle"
}
```

### 2.3 Autenticación

En producción CardMed usa **`AUTH_ENABLED=true`**. El nodo debe:

1. `POST /auth/login` con credenciales de servicio.
2. Guardar `access_token` en memoria (y opcionalmente caché cifrada local con TTL).
3. Enviar `Authorization: Bearer <token>` en las rutas que lo exigen.
4. Ante **401**, repetir login una vez y reintentar la petición fallida.

```http
POST /auth/login
Content-Type: application/json

{"username": "...", "password": "..."}
```

```json
{
  "access_token": "<JWT>",
  "username": "...",
  "role": "admin"
}
```

El JWT es de **CardMed**, no del ecosistema NILO.

---

## 3. QR CardMed

### 3.1 Formatos

| Tipo | Payload | Uso en el nodo |
|------|---------|----------------|
| Solo config | `cardmed:<public_id>:<timestamp_ms>` | `public_id`; sin dispositivo en QR |
| Enlace dispositivo | `cardmed:dev:<public_id>:<device_number>:<device_token>:<timestamp_ms>` | Config + `device_number` + `device_token` |

`timestamp_ms` es informativo (fecha de generación del QR); no hace falta validarlo para procesar.

### 3.2 Parseo (referencia)

```
function parseCardMedQr(raw):
  s = trim(raw)
  if s starts with "cardmed:dev:":
    parts = split(s[len("cardmed:dev:"):], ":")
    if len(parts) != 4: error
    return {
      kind: "device",
      public_id: parts[0],
      device_number: int(parts[1]),
      device_token: parts[2],
      timestamp_ms: int(parts[3])
    }
  if s starts with "cardmed:":
    body = s[len("cardmed:"):]
    i = index(body, ":")
    if i <= 0: error
    return {
      kind: "config",
      public_id: body[0:i],
      timestamp_ms: int(body[i+1:]),
      device_number: null,
      device_token: null
    }
  error "not cardmed"
```

Implementación equivalente en CardMed: `cardmed_backend/utils/qr_payload.py`.

### 3.3 Tras escanear (flujo obligatorio en el nodo)

1. Parsear QR.
2. `GET /configurations/public/{public_id}` (**sin JWT**) → JSON de configuración.
3. Persistir en el nodo (ver §4).
4. Mostrar confirmación al operador (marca/modelo, n.º dispositivo si aplica).
5. En cada captura posterior: `POST /cardmed/process` con datos guardados.

---

## 4. Estado local en nilo-node

Fichero recomendado, p. ej. `/var/lib/nilo-node/cardmed-binding.json` (permisos restrictivos):

```json
{
  "version": 1,
  "api_base": "https://icass.ugr.es/cardmed/api",
  "public_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "config_id": "674a1b2c3d4e5f6789012345",
  "config_snapshot": {
    "brand": "Philips",
    "model": "MX",
    "customname": "UCI monitor A"
  },
  "device_number": 42,
  "device_token": "…",
  "qr_kind": "device",
  "bound_at": "2026-11-27T16:00:00Z"
}
```

| Campo | Origen |
|-------|--------|
| `public_id` | QR |
| `config_id` | Campo `_id` de `GET …/public/{public_id}` |
| `device_number`, `device_token` | QR `cardmed:dev:`; si no, `null` |
| `config_snapshot` | Opcional; UX sin reconsultar API |

**Seguridad en el nodo**

- `device_token`: no loguear, no exponer en UI salvo “configurado”.
- Fichero de binding: modo `0600`, usuario del servicio nilo-node.
- Si el token se filtra: rotación en CardMed (Config Builder) y nuevo escaneo.

### 4.1 ¿Hace falta llamar a `/devices/authorized/` desde el nodo?

**No.** El creador registra dispositivos en la web. El nodo solo **usa** `device_number` + `device_token` que vienen en el QR de enlace (o solo UUID si no hay dispositivos obligatorios).

---

## 5. Obtener la configuración (público)

```http
GET /configurations/public/{public_id}
```

Sin `Authorization`.

Respuesta: documento de configuración completo (`brand`, `model`, `parameters`, `public_id`, `_id`, etc.).

El nodo debe guardar al menos:

- `public_id`
- `_id` como `config_id` para `/process` (también vale enviar el UUID en `config_id`; CardMed acepta ambos si el string contiene guiones).

---

## 6. Procesar captura (flujo principal del nodo)

### 6.1 Subir imagen y extraer valores

```http
POST /cardmed/process
Authorization: Bearer <access_token>
Content-Type: multipart/form-data
```

| Campo | Obligatorio | Notas |
|-------|-------------|--------|
| `file` | sí | Imagen JPEG/PNG del monitor |
| `config_id` | sí* | `config_id` o `public_id` del binding |
| `config_json` | sí* | Alternativa al id (poco habitual en nodo) |
| `device_number` | condicional | Desde binding si QR dev o si el creador exige dispositivo |
| `device_token` | condicional | Alias API: `device_secret`, `token` |
| `device_name` / `device_id` | legacy | Solo si el creador **no** tiene dispositivos autorizados |

\* Uno de `config_id` o `config_json`.

**Ejemplo curl (nodo):**

```bash
curl -sS -X POST "${CARDMED_API_BASE}/cardmed/process" \
  -H "Authorization: Bearer ${ACCESS_TOKEN}" \
  -F "file=@/tmp/capture.jpg" \
  -F "config_id=${PUBLIC_ID}" \
  -F "device_number=${DEVICE_NUMBER}" \
  -F "device_token=${DEVICE_TOKEN}"
```

**Respuesta 200:**

```json
{
  "image": "monitor-xxxxx.jpg",
  "config_id": "...",
  "data": [
    { "param": "ECG", "value": 76, "confident": 0.95 },
    { "param": "SP02", "value": 98, "confident": 0.91 }
  ]
}
```

El nodo consume `data[]` según la lógica NILO (alertas, envío a backend propio, etc.).

### 6.2 Reglas de dispositivo autorizado

- Si el **creador** de la config tiene ≥1 dispositivo en CardMed → cada `/process` debe llevar **`device_number` + `device_token` correctos** o responde **403**.
- Si el creador no tiene dispositivos → pueden omitirse; opcional `device_name` para métricas.

Por eso el QR **`cardmed:dev:`** es el flujo recomendado en nodos con dispositivos obligatorios.

### 6.3 Errores que debe manejar el nodo

| HTTP | Acción sugerida en nilo-node |
|------|------------------------------|
| 401 | Renovar JWT (login) y reintentar |
| 403 | Credencial/dispositivo inválido; pedir nuevo QR o revisar binding |
| 404 | `public_id` / config borrada; vaciar binding y pedir nuevo QR |
| 400 | Revisar multipart (imagen, campos) |
| 5xx | Reintento con backoff; comprobar `/health` |

### 6.4 Flujo alternativo: imagen ya en servidor CardMed

Si el nodo sube la imagen antes:

```http
POST /cardmed/uploadimage
Authorization: Bearer <token>
multipart: file
```

Luego:

```http
POST /cardmed/alg
Authorization: Bearer <token>
Content-Type: application/json

{
  "image": "<filename devuelto>",
  "configid": "<public_id o config_id>",
  "device_number": 42,
  "device_token": "..."
}
```

La mayoría de despliegues en edge usarán **`/cardmed/process` en un solo paso**.

### 6.5 (Opcional) Métrica de adopción en CardMed

Sin JWT:

```http
POST /configurations/public/{public_id}/devices
Content-Type: application/json

{"device_id": "nilo-node-sala-3", "device_label": "Nodo sala 3"}
```

`device_id` aquí es **etiqueta de tracking**, no sustituye `device_number`/`device_token` autorizados.

---

## 7. API CardMed que usa nilo-node (resumen)

Endpoints que el **nodo** necesita de forma habitual:

| Método | Path | Auth | Uso en nodo |
|--------|------|------|-------------|
| GET | `/health` | no | Arranque / watchdog |
| POST | `/auth/login` | no | Sesión |
| GET | `/configurations/public/{public_id}` | no | Tras escanear QR |
| POST | `/cardmed/process` | sí | Cada captura |
| POST | `/cardmed/uploadimage` | sí | Solo si flujo en dos pasos |
| POST | `/cardmed/alg` | sí | Tras uploadimage |
| POST | `/configurations/public/{public_id}/devices` | no | Opcional métricas |

Endpoints **no** típicos en el nodo (Config Builder / administración):

- `GET/POST/PUT/DELETE /configurations/…` (CRUD)
- `GET/POST /devices/authorized/…`
- `GET /stats/dashboard`, `GET /catalog/monitors`

Referencia completa del servidor: `cardmed_backend/app.py` y rutas en `cardmed_backend/routes/`.

---

## 8. Checklist de implementación nilo-node

1. [x] Config env: `CARDMED_API_BASE`, credenciales login.
2. [x] Módulo QR: soportar `cardmed:` y `cardmed:dev:`.
3. [x] Tras QR: `GET /configurations/public/{public_id}` → escribir binding local.
4. [x] Login + caché JWT + renovación ante 401.
5. [x] Captura → `POST /cardmed/process` con `config_id` + `device_*` del binding.
6. [x] Mapear `data[]` al pipeline NILO del nodo (physiology + opcional `forward_to_backend`).
7. [x] Logs sin `device_token` ni JWT completos.
8. [x] UI: “sin binding” vs “listo para capturar” en pestaña CardMed.

---

## 9. Secuencia (solo nodo ↔ CardMed)

```mermaid
sequenceDiagram
  participant Cam as Cámara / lector QR
  participant Node as nilo-node
  participant CM as CardMed API

  Cam->>Node: Imagen QR
  Node->>Node: Parsear cardmed:dev o cardmed:uuid
  Node->>CM: GET /configurations/public/{public_id}
  CM-->>Node: Config + _id
  Node->>Node: Guardar cardmed-binding.json
  Note over Node: Credenciales en disco (0600)

  loop Cada captura de monitor
    Node->>CM: POST /auth/login (si hace falta token)
    CM-->>Node: access_token
    Node->>CM: POST /cardmed/process (file, config_id, device_*)
    CM-->>Node: data[] parámetros
    Node->>Node: Procesar resultado (lógica NILO local)
  end
```

---

## 10. Documentación CardMed relacionada

| Tema | Enlace |
|------|--------|
| QR en el builder | [config-builder.md](config-builder.md) |
| API bajo `/cardmed/` | [deploy-subpath.md](deploy-subpath.md) |
| Deploy VM | [09.ghcr_vm_deploy_standard.md](09.ghcr_vm_deploy_standard.md) |
| Payload QR (Python) | `cardmed_backend/utils/qr_payload.py` |
| Process + auth dispositivo | `cardmed_backend/routes/cardmed_routes.py` |