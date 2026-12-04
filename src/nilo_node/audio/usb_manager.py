"""Manage USB audio receivers (PulseAudio sources)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from nilo_node.audio.models import UsbAudioInputRecord, usb_input_id
from nilo_node.bluetooth.audio_capture import (
    list_pulse_capture_sources,
    pulse_source_available,
    record_wav_from_pulse_source,
)
from nilo_node.bluetooth.models import RecordingMode
from nilo_node.bluetooth.test_recording import (
    cleanup_old_test_recordings,
    test_recordings_dir,
    wav_waveform_peaks,
)
from nilo_node.state.repository import StateRepository

logger = logging.getLogger(__name__)


class UsbAudioManager:
    def __init__(self, repo: StateRepository, storage_base: Path) -> None:
        self._repo = repo
        self._test_dir = test_recordings_dir(storage_base)

    def discover_usb_sources(self) -> list[dict[str, Any]]:
        sources = list_pulse_capture_sources(include_bluez=False)
        return [s for s in sources if s.get("transport") in ("usb", "other")]

    def _enrich(self, row: UsbAudioInputRecord) -> UsbAudioInputRecord:
        avail = pulse_source_available(row.pulse_source)
        return row.model_copy(update={"available": avail})

    def list_registered(self) -> list[UsbAudioInputRecord]:
        return [self._enrich(r) for r in self._repo.list_audio_usb_inputs()]

    def register(
        self,
        pulse_source: str,
        *,
        device_name: str | None = None,
        display_name: str | None = None,
    ) -> UsbAudioInputRecord:
        pulse_source = pulse_source.strip()
        if not pulse_source:
            raise ValueError("pulse_source vacío")
        iid = usb_input_id(pulse_source)
        now = datetime.now(timezone.utc)
        meta = None
        if display_name and display_name.strip():
            meta = {"display_name": display_name.strip()}
        return self._repo.upsert_audio_usb_input(
            input_id=iid,
            pulse_source=pulse_source,
            device_name=device_name or pulse_source,
            registered=True,
            registered_at=now,
            last_seen_at=now,
            metadata_patch=meta,
        )

    def unregister(self, input_id: str) -> bool:
        return self._repo.delete_audio_usb_input(input_id)

    def update_settings(
        self,
        input_id: str,
        *,
        display_name: str | None = None,
        recording_mode: RecordingMode | None = None,
        recording_interval_sec: int | None = None,
        record_enabled: bool | None = None,
        recording_active: bool | None = None,
    ) -> UsbAudioInputRecord:
        record = self._repo.update_audio_usb_input_settings(
            input_id,
            display_name=display_name,
            recording_mode=recording_mode,
            recording_interval_sec=recording_interval_sec,
            record_enabled=record_enabled,
            recording_active=recording_active,
        )
        if record is None:
            raise LookupError(f"USB audio input not found: {input_id}")
        return self._enrich(record)

    async def preview_recording(
        self,
        pulse_source: str,
        *,
        duration_sec: float = 5.0,
        sample_rate: int = 16000,
        channels: int = 1,
        allow_mock: bool = True,
    ) -> dict[str, Any]:
        pulse_source = pulse_source.strip()
        if not pulse_source:
            raise ValueError("pulse_source vacío")
        self._test_dir.mkdir(parents=True, exist_ok=True)
        cleanup_old_test_recordings(self._test_dir)
        import time

        safe = pulse_source.replace("/", "_").replace(".", "_")[:48]
        recording_id = f"usb_preview_{safe}_{int(time.time())}"
        path = self._test_dir / f"{recording_id}.wav"
        mock_audio = False
        captured = await record_wav_from_pulse_source(
            path,
            pulse_source,
            duration_sec=duration_sec,
            sample_rate=sample_rate,
            channels=channels,
        )
        if not captured:
            if not allow_mock:
                raise RuntimeError("No se pudo grabar desde la fuente USB — comprueba PulseAudio")
            import asyncio

            from nilo_node.bluetooth.test_recording import _write_tone_wav

            await asyncio.to_thread(
                _write_tone_wav,
                path,
                duration_sec=duration_sec,
                sample_rate=sample_rate,
                channels=channels,
            )
            mock_audio = True
        waveform = wav_waveform_peaks(path)
        return {
            "recording_id": recording_id,
            "pulse_source": pulse_source,
            "duration_sec": duration_sec,
            "mock_audio": mock_audio,
            "waveform": waveform,
            "preview": True,
        }

    async def record_test(
        self,
        input_id: str,
        *,
        duration_sec: float = 10.0,
        sample_rate: int = 16000,
        channels: int = 1,
        allow_mock: bool = True,
    ) -> dict[str, Any]:
        record = self._repo.get_audio_usb_input(input_id)
        if record is None:
            raise LookupError(input_id)
        self._test_dir.mkdir(parents=True, exist_ok=True)
        cleanup_old_test_recordings(self._test_dir)
        import time

        recording_id = f"usb_{input_id.split(':')[-1]}_{int(time.time())}"
        path = self._test_dir / f"{recording_id}.wav"
        mock_audio = False
        captured = await record_wav_from_pulse_source(
            path,
            record.pulse_source,
            duration_sec=duration_sec,
            sample_rate=sample_rate,
            channels=channels,
        )
        if not captured:
            if not allow_mock:
                raise RuntimeError("No se pudo grabar desde la fuente USB — comprueba PulseAudio")
            from nilo_node.bluetooth.test_recording import _write_tone_wav
            import asyncio

            await asyncio.to_thread(
                _write_tone_wav,
                path,
                duration_sec=duration_sec,
                sample_rate=sample_rate,
                channels=channels,
            )
            mock_audio = True
        waveform = wav_waveform_peaks(path)
        return {
            "recording_id": recording_id,
            "input_id": input_id,
            "pulse_source": record.pulse_source,
            "duration_sec": duration_sec,
            "mock_audio": mock_audio,
            "waveform": waveform,
        }

    def resolve_test_recording(self, recording_id: str) -> Path:
        safe_id = Path(recording_id).name
        if not safe_id.endswith(".wav"):
            safe_id = f"{safe_id}.wav"
        path = self._test_dir / safe_id
        if not path.is_file():
            raise FileNotFoundError(recording_id)
        return path