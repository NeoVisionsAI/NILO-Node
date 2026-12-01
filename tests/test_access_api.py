"""Access / ports API (/api/v1/access)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from test_runtime_settings import _client


def test_access_status(tmp_path: Path) -> None:
    client = _client(tmp_path)
    r = client.get("/api/v1/access/status", headers={"Authorization": "Bearer api-token"})
    assert r.status_code == 200
    body = r.json()
    assert "ports" in body
    assert body.get("ssh_enabled") is True
    assert "listening_ports" in body


def test_access_ssh_toggle_persisted(tmp_path: Path, monkeypatch) -> None:
    from nilo_node.system import access_ports as ap

    monkeypatch.setattr(ap, "set_ssh_service_enabled", lambda enabled: {"ok": True, "applied": True, "enabled": enabled})
    client = _client(tmp_path)
    r = client.patch(
        "/api/v1/access/ssh",
        headers={"Authorization": "Bearer api-token"},
        json={"enabled": False},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ssh_enabled"] is False
    r2 = client.get("/api/v1/access/status", headers={"Authorization": "Bearer api-token"})
    assert r2.json()["ssh_enabled"] is False


def test_access_port_policy(tmp_path: Path) -> None:
    client = _client(tmp_path)
    r = client.patch(
        "/api/v1/access/ports",
        headers={"Authorization": "Bearer api-token"},
        json={"port": 9001, "allowed": False, "label": "prueba"},
    )
    assert r.status_code == 200
    rules = r.json().get("port_rules") or {}
    assert rules.get("9001", {}).get("allowed") is False