"""Puertos y acceso: SSH del dispositivo y políticas de puertos entrantes."""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from nilo_node.api.deps import require_auth
from nilo_node.config.models import AppConfig
from nilo_node.config.runtime_store import RuntimeSettingsStore
from nilo_node.system.access_ports import (
    access_status_payload,
    apply_inbound_port_policy,
    set_ssh_service_enabled,
)
from nilo_node.system.ssh_inspect import list_interactive_users


class SshToggleRequest(BaseModel):
    enabled: bool


class PortPolicyPatch(BaseModel):
    port: int = Field(ge=1, le=65535)
    allowed: bool
    label: str | None = Field(default=None, max_length=80)


class SshAccountCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    note: str | None = Field(default=None, max_length=200)


def _ssh_section(settings_store: RuntimeSettingsStore | None) -> dict[str, Any]:
    if settings_store is None:
        return {"enabled": True, "port_rules": {}, "accounts": []}
    ssh = dict(settings_store.load().ssh or {})
    if "enabled" not in ssh:
        ssh["enabled"] = True
    if "port_rules" not in ssh or not isinstance(ssh.get("port_rules"), dict):
        ssh["port_rules"] = {}
    return ssh


def _access_payload(settings_store: RuntimeSettingsStore | None) -> dict[str, Any]:
    ssh_data = _ssh_section(settings_store)
    managed: list[dict[str, Any]] = []
    for a in ssh_data.get("accounts") or []:
        if not a.get("username"):
            continue
        managed.append(
            {
                "username": a.get("username"),
                "created_at": a.get("created_at"),
                "note": a.get("note"),
                "has_password": bool(a.get("password_hash")),
                "source": "portal",
            }
        )
    payload = access_status_payload(
        ssh_enabled=bool(ssh_data.get("enabled", True)),
        port_rules=dict(ssh_data.get("port_rules") or {}),
    )
    payload["system_users"] = list_interactive_users()
    payload["managed_accounts"] = managed
    payload["checked_at"] = datetime.now(timezone.utc).isoformat()
    return payload


def register_ssh_account(
    settings_store: RuntimeSettingsStore,
    body: SshAccountCreateRequest,
) -> dict[str, Any]:
    username = body.username.strip().lower()
    if not re.match(r"^[a-z][a-z0-9_-]{0,31}$", username):
        raise HTTPException(status_code=422, detail="Nombre de usuario inválido")
    salt = secrets.token_hex(8)
    digest = hashlib.sha256(f"{salt}:{body.password}".encode()).hexdigest()
    entry = {
        "username": username,
        "password_hash": f"sha256:{salt}:{digest}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "note": (body.note or "").strip() or None,
    }
    ssh_data = dict(_ssh_section(settings_store))
    accounts = [a for a in (ssh_data.get("accounts") or []) if a.get("username") != username]
    accounts.append(entry)
    ssh_data["accounts"] = accounts
    settings_store.merge_and_save({"ssh": ssh_data})
    return {
        "ok": True,
        "account": {
            "username": username,
            "created_at": entry["created_at"],
            "note": entry["note"],
            "has_password": True,
            "source": "portal",
        },
    }


def create_access_router(
    config: AppConfig,
    settings_store: RuntimeSettingsStore | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/access", tags=["access"])
    auth = Depends(require_auth(config))

    @router.get("/status", dependencies=[auth])
    async def access_status() -> dict[str, Any]:
        return _access_payload(settings_store)

    @router.post("/ports/refresh", dependencies=[auth])
    async def access_ports_refresh() -> dict[str, Any]:
        return _access_payload(settings_store)

    @router.patch("/ssh", dependencies=[auth])
    async def access_ssh_toggle(body: SshToggleRequest) -> dict[str, Any]:
        if settings_store is None:
            raise HTTPException(status_code=503, detail="Almacén de ajustes no disponible")
        apply = set_ssh_service_enabled(body.enabled)
        if not apply.get("applied") and apply.get("detail"):
            raise HTTPException(status_code=503, detail=apply["detail"])
        ssh_data = dict(_ssh_section(settings_store))
        ssh_data["enabled"] = body.enabled
        rules = dict(ssh_data.get("port_rules") or {})
        for port in (22, 2222):
            entry = dict(rules.get(str(port)) or {})
            entry["allowed"] = body.enabled
            entry.setdefault("label", "SSH")
            rules[str(port)] = entry
        ssh_data["port_rules"] = rules
        settings_store.merge_and_save({"ssh": ssh_data})
        return {**_access_payload(settings_store), "apply": apply}

    @router.patch("/ports", dependencies=[auth])
    async def access_port_policy(body: PortPolicyPatch) -> dict[str, Any]:
        if settings_store is None:
            raise HTTPException(status_code=503, detail="Almacén de ajustes no disponible")
        ssh_data = dict(_ssh_section(settings_store))
        rules = dict(ssh_data.get("port_rules") or {})
        entry = dict(rules.get(str(body.port)) or {})
        entry["allowed"] = body.allowed
        if body.label is not None:
            entry["label"] = body.label.strip() or None
        rules[str(body.port)] = entry
        ssh_data["port_rules"] = rules
        if body.port in (22, 2222):
            ssh_data["enabled"] = body.allowed
        settings_store.merge_and_save({"ssh": ssh_data})
        apply = apply_inbound_port_policy(body.port, allowed=body.allowed)
        return {**_access_payload(settings_store), "apply": apply}

    @router.post("/accounts", dependencies=[auth])
    async def access_register_account(body: SshAccountCreateRequest) -> dict[str, Any]:
        if settings_store is None:
            raise HTTPException(status_code=503, detail="Almacén de ajustes no disponible")
        return register_ssh_account(settings_store, body)

    return router