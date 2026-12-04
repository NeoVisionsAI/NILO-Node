"""Lógica de fase de NiloCardmedDeviceService."""

from __future__ import annotations

import pytest

from nilo_node.config.models import NiloCardmedDeviceConfig
from nilo_node.nilocardmed.service import LinkPhase, NiloCardmedDeviceService


@pytest.mark.asyncio
async def test_scan_preserves_authenticated_phase() -> None:
    svc = NiloCardmedDeviceService(
        NiloCardmedDeviceConfig(enabled=True, mock_when_unavailable=True)
    )
    devices = await svc.scan()
    assert devices
    await svc.connect(devices[0]["address"], name=devices[0].get("name"))
    auth = await svc.auth("0000")
    assert auth["ok"] is True
    assert svc.get_status()["phase"] == LinkPhase.AUTHENTICATED.value
    await svc.scan()
    assert svc.get_status()["phase"] == LinkPhase.AUTHENTICATED.value