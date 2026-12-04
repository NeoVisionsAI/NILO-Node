"""Notificaciones MQTT v1 (topic + payload)."""

from __future__ import annotations

import pytest

from nilo_node.config.models import AppConfig, MqttConfig
from nilo_node.mqtt.notifications import build_notification_payload
from nilo_node.mqtt.service import MqttService


@pytest.mark.asyncio
async def test_publish_notification_mock() -> None:
    config = AppConfig.model_validate({"mqtt": {"enabled": True, "mock_when_unavailable": True}})
    svc = MqttService(config, "1f94bda0-0000-0000-0000-000000000000", adapter_mac="AA:BB:CC:DD:EE:FF")
    await svc.start()
    assert svc.get_status().mock is True
    result = await svc.publish_notification(
        "storage.nas_limit",
        message="Prueba",
        meta={"level": "warn"},
    )
    assert result["ok"] is True
    assert result["mock"] is True
    assert result["topic"] == "nilo/nodes/aabbccddeeff/events"
    body = result["body"]
    assert body["code"] == "storage.nas_limit"
    assert body["mac_address"] == "AA:BB:CC:DD:EE:FF"
    assert body["meta"]["level"] == "warn"
    assert "occurred_at" in body


def test_build_notification_payload_shape() -> None:
    p = build_notification_payload(
        "nas.video_registered",
        mac_address="11:22:33:44:55:66",
        message="ok",
        trace=None,
        meta={},
        occurred_at="2026-01-01T00:00:00+00:00",
    )
    assert p["code"] == "nas.video_registered"
    assert p["message"] == "ok"
    assert p["trace"] is None