"""Compatibilidad /api/v1/ssh (portal antiguo)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from nilo_node.api.deps import require_auth
from nilo_node.api.routers.access import (
    SshAccountCreateRequest,
    _access_payload,
    register_ssh_account,
)
from nilo_node.config.models import AppConfig
from nilo_node.config.runtime_store import RuntimeSettingsStore


def create_ssh_router(
    config: AppConfig,
    settings_store: RuntimeSettingsStore | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/ssh", tags=["ssh"])
    auth = Depends(require_auth(config))

    @router.get("/status", dependencies=[auth])
    async def ssh_status() -> dict[str, Any]:
        return _access_payload(settings_store)

    @router.post("/ports/check", dependencies=[auth])
    async def ssh_ports_check() -> dict[str, Any]:
        return _access_payload(settings_store)

    @router.get("/accounts", dependencies=[auth])
    async def ssh_list_accounts() -> dict[str, Any]:
        payload = _access_payload(settings_store)
        return {
            "system_users": payload["system_users"],
            "managed_accounts": payload["managed_accounts"],
        }

    @router.post("/accounts", dependencies=[auth])
    async def ssh_register_account(body: SshAccountCreateRequest) -> dict[str, Any]:
        if settings_store is None:
            raise HTTPException(status_code=503, detail="Almacén de ajustes no disponible")
        return register_ssh_account(settings_store, body)

    return router