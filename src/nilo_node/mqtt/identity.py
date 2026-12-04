"""MAC del nodo para topics MQTT (misma que heartbeat cuando está disponible)."""

from __future__ import annotations

from nilo_node.bluetooth.models import normalize_mac
from nilo_node.config.models import MqttConfig
from nilo_node.util.node_id import node_short_id


def resolve_node_mac(
    *,
    node_id: str,
    adapter_mac: str | None = None,
    mqtt: MqttConfig | None = None,
) -> tuple[str, str]:
    """
    Devuelve (mac con ':', mac compacta minúscula sin separadores).

    Prioridad: mqtt.mac_address → MAC adaptador BT → derivado del node_id (fallback).
    """
    override = (mqtt.mac_address.strip() if mqtt and mqtt.mac_address else "") or ""
    if override:
        colon = normalize_mac(override)
    elif adapter_mac:
        colon = normalize_mac(adapter_mac)
    else:
        short = node_short_id(node_id).lower()
        padded = (short + "00000000")[:12]
        colon = ":".join(padded[i : i + 2] for i in range(0, 12, 2))
    compact = colon.replace(":", "").lower()
    return colon, compact


def topic_format_kwargs(
    *,
    node_id: str,
    adapter_mac: str | None,
    mqtt: MqttConfig,
) -> dict[str, str]:
    colon, compact = resolve_node_mac(node_id=node_id, adapter_mac=adapter_mac, mqtt=mqtt)
    return {
        "node_id": node_id,
        "node_short_id": node_short_id(node_id),
        "mac_address": colon,
        "mac_compact": compact,
    }