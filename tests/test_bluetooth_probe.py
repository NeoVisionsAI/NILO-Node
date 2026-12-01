"""Bluetooth probe clears stale connected flags."""

from __future__ import annotations

from pathlib import Path

import pytest

from nilo_node.bluetooth.manager import BluetoothManager
from nilo_node.config.models import AppConfig
from nilo_node.state.database import Database
from nilo_node.state.repository import StateRepository


@pytest.mark.asyncio
async def test_probe_clears_connected_without_pair(tmp_path: Path) -> None:
    config = AppConfig.model_validate(
        {
            "storage": {"base_path": str(tmp_path)},
            "bluetooth": {"enabled": True, "mock_when_unavailable": True},
        }
    )
    db = Database(tmp_path / "nilo-node.db")
    db.migrate()
    repo = StateRepository(db)
    bt = BluetoothManager(config, repo)
    await bt.start()
    repo.upsert_bluetooth_mic(
        "AA:BB:CC:DD:EE:01",
        device_name="Stale",
        connected=True,
        record_enabled=False,
        paired=False,
    )
    assert bt.get_status().connected_count == 0
    result = await bt.probe_connections(reconcile=True)
    assert bt.get_status().connected_count == 0