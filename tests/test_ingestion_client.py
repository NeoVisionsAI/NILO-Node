"""Tests for NILO ingestion client (mock HTTP)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from nilo_node.config.models import AppConfig, BackendConfig, BackendIngestionConfig
from nilo_node.ingestion.client import NiloIngestionClient, normalize_api_base
from nilo_node.ingestion.export_orchestrator import ExportOrchestrator


def test_normalize_api_base():
    assert normalize_api_base("http://host:8001") == "http://host:8001/api/v1"
    assert normalize_api_base("http://host:8001/api/v1") == "http://host:8001/api/v1"


@pytest.mark.asyncio
async def test_ingestion_login_and_patients():
    config = AppConfig(
        backend=BackendConfig(
            base_url="http://127.0.0.1:8001",
            ingestion=BackendIngestionConfig(enabled=True, staff_email="a@b.c", staff_password="x"),
        )
    )

    client = NiloIngestionClient(config, "node123")
    client._client = AsyncMock()

    login_resp = MagicMock()
    login_resp.raise_for_status = MagicMock()
    login_resp.json.return_value = {"access_token": "tok", "refresh_token": "ref"}
    client._client.post = AsyncMock(return_value=login_resp)

    patients_resp = MagicMock()
    patients_resp.raise_for_status = MagicMock()
    patients_resp.json.return_value = [{"id": "pat1"}]
    client._client.get = AsyncMock(return_value=patients_resp)

    token = await client.login()
    assert token == "tok"
    pid = await client.resolve_patient_id()
    assert pid == "pat1"


def test_export_destinations_from_runtime_settings(tmp_path, monkeypatch):
    from nilo_node.config.runtime_store import RuntimeSettingsStore
    from nilo_node.state.database import Database
    from nilo_node.storage.paths import StoragePaths

    config = AppConfig()
    db = Database(tmp_path / "t.db")
    db.migrate()
    store = RuntimeSettingsStore(db, tmp_path)
    store.merge_and_save(
        {
            "monitoring": {
                "data_export": {
                    "rgb_video": {"destination": "server"},
                    "pose_data": {"destination": "nas"},
                }
            }
        }
    )
    paths = StoragePaths(tmp_path, "recordings")
    ingestion = NiloIngestionClient(config, "n1")
    orch = ExportOrchestrator(config, "n1", store, paths, ingestion)
    dests = orch.destinations_from_settings()
    assert dests == {"backend", "nas"}


@pytest.mark.asyncio
async def test_export_probe_local_only(tmp_path):
    from nilo_node.config.runtime_store import RuntimeSettingsStore
    from nilo_node.ingestion.export_orchestrator import ExportOrchestrator
    from nilo_node.state.database import Database
    from nilo_node.storage.paths import StoragePaths

    config = AppConfig()
    db = Database(tmp_path / "probe.db")
    db.migrate()
    store = RuntimeSettingsStore(db, tmp_path)
    paths = StoragePaths(tmp_path, "recordings")
    ingestion = NiloIngestionClient(config, "n1")
    orch = ExportOrchestrator(config, "n1", store, paths, ingestion)
    report = await orch.run_export_probe(duration_sec=10)
    assert report["ok"] is True
    assert report["steps"]["local"]["ok"] is True
    assert report["steps"]["cleanup"]["ok"] is True
    assert not (tmp_path / "export-probes").exists() or list((tmp_path / "export-probes").iterdir()) == []
