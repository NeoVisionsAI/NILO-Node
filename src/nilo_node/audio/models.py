"""USB and consolidated audio input models."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime

from pydantic import BaseModel, Field, computed_field

from nilo_node.bluetooth.models import BluetoothMicRecord, BluetoothStatus, RecordingMode
from nilo_node.bluetooth.names import polish_usb_description


def usb_input_id(pulse_source: str) -> str:
    digest = hashlib.sha256(pulse_source.encode()).hexdigest()[:16]
    safe = re.sub(r"[^a-zA-Z0-9_-]", "-", pulse_source)[:48]
    return f"usb:{safe}:{digest}"


class UsbAudioInputRecord(BaseModel):
    input_id: str
    pulse_source: str
    device_name: str | None = None
    display_name: str | None = None
    registered: bool = True
    available: bool = False
    record_enabled: bool = False
    recording_mode: RecordingMode = RecordingMode.ON_DEMAND
    recording_interval_sec: int = 60
    recording_active: bool = False
    registered_at: datetime
    last_seen_at: datetime
    transport: str = "usb"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def label(self) -> str:
        if self.display_name and self.display_name.strip():
            return self.display_name.strip()
        polished = polish_usb_description(self.device_name, pulse_source=self.pulse_source)
        return polished if polished != "Desconocido" else polish_usb_description(
            None, pulse_source=self.pulse_source
        )


class AudioStatus(BaseModel):
    bluetooth: BluetoothStatus
    usb_inputs: list[UsbAudioInputRecord] = Field(default_factory=list)
    pulse_available: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def connected_audio_count(self) -> int:
        bt = self.bluetooth.connected_count
        usb = sum(1 for u in self.usb_inputs if u.registered and u.available)
        return bt + usb