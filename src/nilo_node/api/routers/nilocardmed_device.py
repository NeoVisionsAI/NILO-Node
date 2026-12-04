"""API REST para aprovisionamiento BLE de dispositivos NiloCardmed (Pi)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from nilo_node.api.deps import require_auth
from nilo_node.config.models import AppConfig
from nilo_node.nilocardmed.service import NiloCardmedDeviceService


class ScanRequest(BaseModel):
    timeout_seconds: float | None = Field(default=None, ge=3, le=120)


class ConnectRequest(BaseModel):
    address: str
    name: str | None = None


class AuthRequest(BaseModel):
    password: str | None = None


class CommandRequest(BaseModel):
    cmd: str
    id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float | None = Field(default=None, ge=1, le=300)


def create_nilocardmed_device_router(
    config: AppConfig,
    service: NiloCardmedDeviceService,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/nilocardmed-device", tags=["nilocardmed-device"])
    auth = Depends(require_auth(config))

    @router.get("/status", dependencies=[auth])
    async def device_ble_status() -> dict[str, Any]:
        return service.get_status()

    @router.post("/scan", dependencies=[auth])
    async def device_ble_scan(body: ScanRequest | None = None) -> dict[str, Any]:
        timeout = body.timeout_seconds if body else None
        devices = await service.scan(timeout_seconds=timeout)
        return {"devices": devices, "status": service.get_status()}

    @router.post("/connect", dependencies=[auth])
    async def device_ble_connect(body: ConnectRequest) -> dict[str, Any]:
        try:
            st = await service.connect(body.address.strip(), name=body.name)
            return {"status": st}
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc

    @router.post("/disconnect", dependencies=[auth])
    async def device_ble_disconnect() -> dict[str, Any]:
        st = await service.disconnect()
        return {"status": st}

    @router.post("/auth", dependencies=[auth])
    async def device_ble_auth(body: AuthRequest | None = None) -> dict[str, Any]:
        try:
            resp = await service.auth(body.password if body else None)
            return {"response": resp, "status": service.get_status()}
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @router.post("/command", dependencies=[auth])
    async def device_ble_command(body: CommandRequest) -> dict[str, Any]:
        try:
            resp = await service.send_command(
                body.cmd,
                req_id=body.id,
                payload=body.payload,
                timeout=body.timeout_seconds,
            )
            return {"response": resp, "status": service.get_status()}
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except (TimeoutError, asyncio.TimeoutError) as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Timeout esperando respuesta BLE",
            ) from exc

    @router.get("/commands", dependencies=[auth])
    async def device_ble_commands() -> dict[str, Any]:
        cached = service.get_commands_cache()
        return {"cached": cached is not None, "response": cached}

    @router.get("/push-events", dependencies=[auth])
    async def device_ble_push_events() -> dict[str, Any]:
        return {"events": service.get_push_events(), "status": service.get_status()}

    return router