"""SSH setup API (/api/v1/ssh)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from test_runtime_settings import _client


def test_ssh_status(tmp_path: Path) -> None:
    client = _client(tmp_path)
    r = client.get("/api/v1/ssh/status", headers={"Authorization": "Bearer api-token"})
    assert r.status_code == 200
    body = r.json()
    assert "ports" in body
    assert "system_users" in body
    assert "managed_accounts" in body


def test_ssh_ports_check(tmp_path: Path) -> None:
    client = _client(tmp_path)
    r = client.post("/api/v1/ssh/ports/check", headers={"Authorization": "Bearer api-token"})
    assert r.status_code == 200
    assert "checked_at" in r.json()


def test_ssh_register_account(tmp_path: Path) -> None:
    client = _client(tmp_path)
    r = client.post(
        "/api/v1/ssh/accounts",
        headers={"Authorization": "Bearer api-token"},
        json={"username": "tecnico", "password": "secret12", "note": "prueba"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["account"]["username"] == "tecnico"
    assert data["account"]["has_password"] is True