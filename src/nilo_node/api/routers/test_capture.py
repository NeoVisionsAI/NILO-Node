"""Setup portal test capture session API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from nilo_node.api.deps import require_auth
from nilo_node.config.models import AppConfig
from nilo_node.test_capture.manager import TestCaptureManager


class TestCaptureStartRequest(BaseModel):
    session_id: str = ""
    duration_sec: int = Field(default=60, ge=5, le=3600)


class BackendIngestionCheckRequest(BaseModel):
    base_url: str | None = None
    email: str | None = None
    password: str | None = None


def create_test_capture_router(
    config: AppConfig,
    node_id: str,
    manager: TestCaptureManager,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/test", tags=["test"])
    auth = Depends(require_auth(config))

    @router.get("/devices", dependencies=[auth])
    async def test_devices() -> dict[str, Any]:
        devices = await manager.build_device_list()
        return {"devices": devices}

    @router.get("/status", dependencies=[auth])
    async def test_status() -> dict[str, Any]:
        return await manager.get_status()

    @router.post("/start", dependencies=[auth])
    async def test_start(body: TestCaptureStartRequest) -> dict[str, Any]:
        try:
            return await manager.start(body.session_id, body.duration_sec)
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @router.post("/stop", dependencies=[auth])
    async def test_stop() -> dict[str, Any]:
        return await manager.stop()

    @router.post("/backend-check", dependencies=[auth])
    async def backend_check(body: BackendIngestionCheckRequest) -> dict[str, Any]:
        base_url = (body.base_url or config.backend.base_url or "").strip()
        if not base_url:
            raise HTTPException(status_code=422, detail="base_url no configurado")
        return await TestCaptureManager.check_backend_ingestion(
            base_url=base_url,
            node_id=node_id,
            email=body.email,
            password=body.password,
        )

    return router
