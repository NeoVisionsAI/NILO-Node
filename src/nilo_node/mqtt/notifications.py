"""Catálogo de códigos de notificación MQTT (v1, alineado con backend NILO)."""

from __future__ import annotations

from typing import Any

# Códigos documentados en backend GET /api/v1/node-notifications/codes
NOTIFICATION_CODES: list[dict[str, str]] = [
    {
        "code": "nas.video_registered",
        "description": "Vídeo registrado en NAS",
    },
    {
        "code": "storage.backend_save_error",
        "description": "Fallo subida o guardado en backend",
    },
    {
        "code": "storage.nas_save_error",
        "description": "Fallo escritura en NAS",
    },
    {
        "code": "system.node_not_deployed",
        "description": "Stack nilo-node no desplegado",
    },
    {
        "code": "storage.nas_limit",
        "description": "NAS casi lleno o cuota alcanzada",
    },
]


def default_message_for_code(code: str) -> str:
    for row in NOTIFICATION_CODES:
        if row["code"] == code:
            return row["description"]
    return code


def build_notification_payload(
    code: str,
    *,
    mac_address: str,
    message: str | None = None,
    trace: str | None = None,
    meta: dict[str, Any] | None = None,
    occurred_at: str,
) -> dict[str, Any]:
    return {
        "code": code,
        "message": message or default_message_for_code(code),
        "trace": trace,
        "occurred_at": occurred_at,
        "meta": meta or {},
        "mac_address": mac_address,
    }