"""Export / ingestion readiness API for setup portal."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from nilo_node.api.deps import require_auth
from nilo_node.config.models import AppConfig
from nilo_node.ingestion.export_orchestrator import ExportOrchestrator
from nilo_node.ingestion.export_queue import ExportQueueService


class ExportProbeRequest(BaseModel):
    duration_sec: int = Field(default=20, ge=5, le=120)


class DatalakeCheckRequest(BaseModel):
    url: str | None = None
    api_key: str | None = None
    site_id: str | None = None
    create_test_batch: bool = True


class DatalakeScanRequest(BaseModel):
    subnet: str | None = Field(default=None, max_length=64)


def create_export_router(
    config: AppConfig,
    orchestrator: ExportOrchestrator,
    export_queue: ExportQueueService | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/export", tags=["export"])
    auth = Depends(require_auth(config))

    @router.get("/capabilities", dependencies=[auth])
    async def capabilities() -> dict[str, Any]:
        caps = orchestrator.capabilities()
        if export_queue is not None:
            caps["export_queue"] = export_queue.stats()
        return caps

    @router.post("/verify", dependencies=[auth])
    async def verify() -> dict[str, Any]:
        return await orchestrator.verify_destinations()

    @router.post("/probe", dependencies=[auth])
    async def probe(body: ExportProbeRequest) -> dict[str, Any]:
        return await orchestrator.run_export_probe(duration_sec=body.duration_sec)

    @router.post("/nas/datalake/check", dependencies=[auth])
    async def datalake_check(body: DatalakeCheckRequest) -> dict[str, Any]:
        return await orchestrator.datalake_connectivity_check(
            create_test_batch=body.create_test_batch,
            url=body.url,
            api_key=body.api_key,
            site_id=body.site_id,
        )

    @router.post("/nas/datalake/scan", dependencies=[auth])
    async def datalake_scan(body: DatalakeScanRequest) -> dict[str, Any]:
        return await orchestrator.datalake_scan(subnet=body.subnet)

    @router.post("/nas/datalake/upload-test", dependencies=[auth])
    async def datalake_upload_test() -> dict[str, Any]:
        return await orchestrator.datalake_upload_probe()

    return router
