"""Cardmed-Dev registration, uploads, and status API."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from nilo_node.api.deps import require_auth
from nilo_node.config.runtime_store import RuntimeSettingsStore
from nilo_node.cardmed.models import CardmedRegisterRequest
from nilo_node.cardmed.platform_client import CardmedApiError
from nilo_node.cardmed.qr_image_decode import QrImageDecodeError, decode_qr_from_image
from nilo_node.cardmed.qr_parser import CardmedQrError, parse_cardmed_qr
from nilo_node.cardmed.service import CardmedService
from nilo_node.config.models import AppConfig


class RegisterResponse(BaseModel):
    device_id: str
    node_id: str
    registered_at: datetime


class BindQrRequest(BaseModel):
    qr_text: str


class BindManualRequest(BaseModel):
    public_id: str
    device_number: int
    device_token: str


class CardmedApiSettingsPatch(BaseModel):
    api_base: str | None = None


class CardmedApiTestRequest(BaseModel):
    api_base: str | None = None


def create_cardmed_router(
    config: AppConfig,
    cardmed: CardmedService,
    settings_store: RuntimeSettingsStore | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/cardmed", tags=["cardmed"])
    auth = Depends(require_auth(config))

    @router.post("/register", dependencies=[auth])
    async def register_device(body: CardmedRegisterRequest) -> RegisterResponse:
        assignment = cardmed.register(body)
        return RegisterResponse(
            device_id=assignment.device_id,
            node_id=assignment.node_id,
            registered_at=assignment.registered_at,
        )

    @router.delete("/register", dependencies=[auth])
    async def unregister_device(device_id: str) -> dict[str, Any]:
        if not cardmed.unregister(device_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Device not registered: {device_id}",
            )
        return {"device_id": device_id, "unregistered": True}

    @router.get("/status", dependencies=[auth])
    async def cardmed_status() -> dict[str, Any]:
        return cardmed.get_status().model_dump(mode="json")

    @router.post("/photos", dependencies=[auth])
    async def upload_photo(
        device_id: str = Form(...),
        capture_ts: str = Form(...),
        file: UploadFile = File(...),
        reading_id: str | None = Form(None),
        metadata: str | None = Form(None),
    ) -> dict[str, Any]:
        try:
            parsed_ts = datetime.fromisoformat(capture_ts.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid capture_ts: {capture_ts}",
            ) from exc

        mime = file.content_type or "application/octet-stream"
        if mime not in config.cardmed.allowed_mime_types:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"Unsupported content type: {mime}",
            )

        data = await file.read()
        meta: dict[str, Any] | None = None
        if metadata:
            try:
                meta = json.loads(metadata)
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="metadata must be valid JSON",
                ) from exc

        try:
            result = await cardmed.ingest_photo(
                device_id=device_id,
                data=data,
                mime_type=mime,
                capture_ts=parsed_ts,
                reading_id=reading_id,
                metadata=meta,
            )
        except LookupError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=str(exc),
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=str(exc),
            ) from exc
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

        return result.model_dump(mode="json")

    @router.get("/platform/status", dependencies=[auth])
    async def platform_status() -> dict[str, Any]:
        plat = cardmed.platform
        if plat is None:
            return {"platform_enabled": False, "error": "Integración CardMed API desactivada"}
        return plat.platform_status()

    @router.patch("/platform/settings", dependencies=[auth])
    async def platform_settings_patch(body: CardmedApiSettingsPatch) -> dict[str, Any]:
        if body.api_base is not None:
            base = body.api_base.strip().rstrip("/")
            if not base:
                raise HTTPException(status_code=422, detail="URL del backend vacía")
            config.cardmed = config.cardmed.model_copy(update={"api_base": base})
            if settings_store is not None:
                settings_store.merge_and_save({"cardmed": {"api_base": base}})
        plat = cardmed.platform
        if plat is None:
            return {"platform_enabled": False, "api_base": config.cardmed.api_base}
        return plat.platform_status()

    @router.post("/platform/api-test", dependencies=[auth])
    async def platform_api_test(body: CardmedApiTestRequest) -> dict[str, Any]:
        base = (body.api_base or config.cardmed.api_base or "").strip().rstrip("/")
        if not base:
            raise HTTPException(status_code=422, detail="Indica CARDMED_API_BASE")
        url = f"{base}/health"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), follow_redirects=True) as client:
                response = await client.get(url)
                payload: Any
                try:
                    payload = response.json()
                except ValueError:
                    payload = response.text[:2000]
                return {
                    "ok": response.status_code == 200,
                    "url": url,
                    "status_code": response.status_code,
                    "body": payload,
                }
        except httpx.HTTPError as exc:
            return {"ok": False, "url": url, "error": str(exc)}

    @router.get("/platform/health", dependencies=[auth])
    async def platform_health() -> dict[str, Any]:
        plat = cardmed.platform
        if plat is None:
            raise HTTPException(status_code=503, detail="CardMed platform no disponible")
        return await plat.check_health()

    @router.post("/platform/qr-decode", dependencies=[auth])
    async def platform_qr_decode(file: UploadFile = File(...)) -> dict[str, Any]:
        mime = file.content_type or "application/octet-stream"
        if not mime.startswith("image/"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"Se esperaba una imagen, recibido: {mime}",
            )
        data = await file.read()
        max_mb = max(config.cardmed.max_upload_size_mb, 8)
        if len(data) > max_mb * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Imagen demasiado grande")
        try:
            qr_text = decode_qr_from_image(data)
            payload = parse_cardmed_qr(qr_text)
        except QrImageDecodeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except CardmedQrError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"QR leído pero no es CardMed: {exc}",
            ) from exc
        return {
            "ok": True,
            "qr_text": qr_text,
            "parsed": {
                "kind": payload.kind,
                "public_id": payload.public_id,
                "device_number": payload.device_number,
                "device_token": payload.device_token,
                "timestamp_ms": payload.timestamp_ms,
            },
        }

    @router.post("/platform/bind", dependencies=[auth])
    async def platform_bind(body: BindQrRequest) -> dict[str, Any]:
        plat = cardmed.platform
        if plat is None:
            raise HTTPException(status_code=503, detail="CardMed platform no disponible")
        try:
            return await plat.bind_from_qr(body.qr_text.strip())
        except CardmedQrError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except CardmedApiError as exc:
            code = exc.status_code or status.HTTP_502_BAD_GATEWAY
            raise HTTPException(status_code=code, detail=str(exc)) from exc

    @router.post("/platform/bind-manual", dependencies=[auth])
    async def platform_bind_manual(body: BindManualRequest) -> dict[str, Any]:
        plat = cardmed.platform
        if plat is None:
            raise HTTPException(status_code=503, detail="CardMed platform no disponible")
        try:
            return await plat.bind_manual(
                public_id=body.public_id,
                device_number=body.device_number,
                device_token=body.device_token,
            )
        except CardmedApiError as exc:
            code = exc.status_code or status.HTTP_502_BAD_GATEWAY
            raise HTTPException(status_code=code, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.delete("/platform/binding", dependencies=[auth])
    async def platform_clear_binding() -> dict[str, Any]:
        plat = cardmed.platform
        if plat is None:
            raise HTTPException(status_code=503, detail="CardMed platform no disponible")
        return plat.clear_binding()

    @router.post("/platform/process", dependencies=[auth])
    async def platform_process(
        file: UploadFile = File(...),
        device_id: str = Form(default="cardmed-monitor"),
    ) -> dict[str, Any]:
        plat = cardmed.platform
        if plat is None:
            raise HTTPException(status_code=503, detail="CardMed platform no disponible")
        mime = file.content_type or "application/octet-stream"
        if mime not in config.cardmed.allowed_mime_types:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"Unsupported content type: {mime}",
            )
        data = await file.read()
        if len(data) > config.cardmed.max_upload_size_mb * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Imagen demasiado grande")
        try:
            return await plat.process_capture(
                image_bytes=data,
                mime_type=mime,
                filename=file.filename or "capture.jpg",
                device_id=device_id,
            )
        except CardmedApiError as exc:
            if exc.status_code == 404:
                plat.clear_binding()
            code = exc.status_code or status.HTTP_502_BAD_GATEWAY
            raise HTTPException(status_code=code, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return router
