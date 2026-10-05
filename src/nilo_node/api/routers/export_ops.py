"""Export / ingestion readiness API for setup portal."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from nilo_node.api.deps import require_auth
from nilo_node.config.models import AppConfig
from nilo_node.ingestion.export_orchestrator import ExportOrchestrator


class ExportProbeRequest(BaseModel):
    duration_sec: int = Field(default=20, ge=5, le=120)


def create_export_router(
    config: AppConfig,
    orchestrator: ExportOrchestrator,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/export", tags=["export"])
    auth = Depends(require_auth(config))

    @router.get("/capabilities", dependencies=[auth])
    async def capabilities() -> dict[str, Any]:
        return orchestrator.capabilities()

    @router.post("/verify", dependencies=[auth])
    async def verify() -> dict[str, Any]:
        return await orchestrator.verify_destinations()

    @router.post("/probe", dependencies=[auth])
    async def probe(body: ExportProbeRequest) -> dict[str, Any]:
        return await orchestrator.run_export_probe(duration_sec=body.duration_sec)

    return router
