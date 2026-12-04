"""API /api/v1/nilocardmed-device con cliente mock."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nilo_node.api.app import create_app
from nilo_node.backend.client import BackendClient
from nilo_node.backend.upload_queue import UploadQueueService
from nilo_node.bluetooth.manager import BluetoothManager
from nilo_node.camera.manager import CameraManager
from nilo_node.cardmed.service import CardmedService
from nilo_node.chunks.coordinator import ChunkCoordinator
from nilo_node.config.models import AppConfig
from nilo_node.monitoring.controller import CampaignController
from nilo_node.nilocardmed.service import NiloCardmedDeviceService
from nilo_node.sources.physiology.store import PhysiologyStore
from nilo_node.state.database import Database
from nilo_node.state.repository import StateRepository
from nilo_node.storage.manager import StorageManager
from nilo_node.storage.paths import StoragePaths
from nilo_node.storage.replication.manager import ReplicationManager, enabled_replication_target_ids


@pytest.fixture()
def nilo_client(tmp_path: Path) -> Iterator[tuple[TestClient, dict[str, str]]]:
    config = AppConfig.model_validate(
        {
            "storage": {"base_path": str(tmp_path), "retention_check_interval_sec": 99999},
            "local_api": {"auth_token": "test-token", "setup_enabled": False},
            "backend": {"enabled": False},
            "bluetooth": {"enabled": True, "mock_when_unavailable": True, "adapter": "hci99"},
            "nilocardmed_device": {"enabled": True, "mock_when_unavailable": True},
            "sources": {
                "rgb": {"enabled": False, "plugin": "nilo_node.sources.stub.StubSource"},
                "tof": {"enabled": False, "plugin": "nilo_node.sources.stub.StubSource"},
                "pose": {"enabled": False, "plugin": "nilo_node.sources.stub.StubSource"},
                "audio": {"enabled": False, "plugin": "nilo_node.sources.stub.StubSource"},
                "physiology": {
                    "enabled": True,
                    "plugin": "nilo_node.sources.physiology.source.PhysiologySource",
                },
            },
        }
    )
    db = Database(tmp_path / "nilo-node.db")
    db.migrate()
    repo = StateRepository(db)
    paths = StoragePaths(tmp_path, config.storage.recordings_dir)
    camera = CameraManager(config)
    bluetooth = BluetoothManager(config, repo)
    backend = BackendClient(config, tmp_path, "node-test")
    upload_queue = UploadQueueService(config, repo)
    phys = PhysiologyStore(config.cardmed, repo)
    cardmed = CardmedService(config, repo, "node-test", phys, backend, storage_base=tmp_path)
    storage = StorageManager(config, repo, paths, enabled_target_ids=enabled_replication_target_ids(config))
    replication = ReplicationManager(config, repo, paths, backend, storage, upload_queue)
    coordinator = ChunkCoordinator(repo, paths, {})
    campaign = CampaignController(repo, coordinator, {}, paths, "node-test")
    nilo_ble = NiloCardmedDeviceService(config.nilocardmed_device)

    app = create_app(
        "node-test",
        config,
        campaign,
        storage,
        replication,
        camera,
        repo,
        cardmed,
        None,
        bluetooth,
        backend,
        upload_queue,
        nilocardmed_device=nilo_ble,
    )
    headers = {"Authorization": "Bearer test-token"}
    with TestClient(app) as client:
        yield client, headers
    db.close()


def test_nilocardmed_mock_flow(nilo_client: tuple[TestClient, dict[str, str]]) -> None:
    client, headers = nilo_client
    scan = client.post("/api/v1/nilocardmed-device/scan", headers=headers, json={})
    assert scan.status_code == 200
    devices = scan.json()["devices"]
    assert len(devices) >= 1
    addr = devices[0]["address"]
    conn = client.post(
        "/api/v1/nilocardmed-device/connect",
        headers=headers,
        json={"address": addr, "name": devices[0].get("name")},
    )
    assert conn.status_code == 200
    assert conn.json()["status"]["connected"] is True
    auth = client.post("/api/v1/nilocardmed-device/auth", headers=headers, json={"password": "0000"})
    assert auth.status_code == 200
    assert auth.json()["response"]["ok"] is True
    ping = client.post(
        "/api/v1/nilocardmed-device/command",
        headers=headers,
        json={"cmd": "ping", "id": "p1"},
    )
    assert ping.status_code == 200
    assert ping.json()["response"]["data"]["pong"] is True