"""Unified audio API: Bluetooth mics + USB receivers."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from nilo_node.api.deps import require_auth
from nilo_node.audio.models import AudioStatus
from nilo_node.audio.usb_manager import UsbAudioManager
from nilo_node.bluetooth.audio_capture import pulse_available
from nilo_node.bluetooth.manager import BluetoothManager
from nilo_node.bluetooth.models import RecordingMode
from nilo_node.config.models import AppConfig


class UsbRegisterRequest(BaseModel):
    pulse_source: str
    device_name: str | None = None
    display_name: str | None = None


class UsbInputSettingsRequest(BaseModel):
    display_name: str | None = None
    recording_mode: RecordingMode | None = None
    recording_interval_sec: int | None = Field(default=None, ge=5, le=3600)
    record_enabled: bool | None = None
    recording_active: bool | None = None


class UsbTestRecordingRequest(BaseModel):
    duration_sec: float = Field(default=10.0, ge=1.0, le=30.0)


class UsbPreviewRecordingRequest(BaseModel):
    pulse_source: str
    duration_sec: float = Field(default=5.0, ge=2.0, le=15.0)


def create_audio_router(
    config: AppConfig,
    bluetooth: BluetoothManager,
    usb_audio: UsbAudioManager,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/audio", tags=["audio"])
    auth = Depends(require_auth(config))

    @router.get("/status", dependencies=[auth])
    async def audio_status() -> dict[str, Any]:
        if not bluetooth.get_status().mock:
            await bluetooth.sync_connection_state()
        payload = AudioStatus(
            bluetooth=bluetooth.get_status(),
            usb_inputs=usb_audio.list_registered(),
            pulse_available=pulse_available(),
        )
        return payload.model_dump(mode="json")

    @router.get("/usb/discover", dependencies=[auth])
    async def usb_discover() -> dict[str, Any]:
        devices = usb_audio.discover_usb_sources()
        registered = {r.pulse_source for r in usb_audio.list_registered()}
        for d in devices:
            d["registered"] = d["pulse_source"] in registered
        return {"pulse_available": pulse_available(), "devices": devices}

    @router.post("/usb/preview-recording", dependencies=[auth])
    async def usb_preview_recording(body: UsbPreviewRecordingRequest) -> dict[str, Any]:
        try:
            result = await usb_audio.preview_recording(
                body.pulse_source,
                duration_sec=body.duration_sec,
                allow_mock=config.bluetooth.mock_when_unavailable,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        result["playback_url"] = f"/api/v1/audio/test-recordings/{result['recording_id']}"
        return result

    @router.post("/usb/register", dependencies=[auth])
    async def usb_register(body: UsbRegisterRequest) -> dict[str, Any]:
        try:
            record = usb_audio.register(
                body.pulse_source,
                device_name=body.device_name,
                display_name=body.display_name,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return record.model_dump(mode="json")

    @router.delete("/usb/inputs/{input_id}", dependencies=[auth])
    async def usb_unregister(input_id: str) -> dict[str, Any]:
        if not usb_audio.unregister(input_id):
            raise HTTPException(status_code=404, detail="Entrada USB no encontrada")
        return {"ok": True, "input_id": input_id}

    @router.patch("/usb/inputs/{input_id}", dependencies=[auth])
    async def usb_update(input_id: str, body: UsbInputSettingsRequest) -> dict[str, Any]:
        try:
            record = usb_audio.update_settings(
                input_id,
                display_name=body.display_name,
                recording_mode=body.recording_mode,
                recording_interval_sec=body.recording_interval_sec,
                record_enabled=body.record_enabled,
                recording_active=body.recording_active,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return record.model_dump(mode="json")

    @router.post("/usb/inputs/{input_id}/test-recording", dependencies=[auth])
    async def usb_test(input_id: str, body: UsbTestRecordingRequest | None = None) -> dict[str, Any]:
        duration = body.duration_sec if body else 10.0
        try:
            result = await usb_audio.record_test(
                input_id,
                duration_sec=duration,
                allow_mock=config.bluetooth.mock_when_unavailable,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        result["playback_url"] = f"/api/v1/audio/test-recordings/{result['recording_id']}"
        return result

    @router.get("/test-recordings/{recording_id}", dependencies=[auth])
    async def get_test_recording(recording_id: str) -> FileResponse:
        try:
            path = usb_audio.resolve_test_recording(recording_id)
        except FileNotFoundError as exc:
            try:
                path = bluetooth.resolve_test_recording(recording_id)
            except FileNotFoundError:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FileResponse(path, media_type="audio/wav", filename=path.name)

    return router