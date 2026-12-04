"""Sesión de autenticación BLE (token del Pi)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


@dataclass
class BleAuthSession:
    token: str | None = None
    expires_at: datetime | None = None
    device_name: str | None = None
    last_push_at: datetime | None = None
    push_count: int = 0

    def clear(self) -> None:
        self.token = None
        self.expires_at = None
        self.device_name = None

    def is_valid(self) -> bool:
        if not self.token:
            return False
        if self.expires_at is None:
            return True
        return datetime.now(timezone.utc) < self.expires_at

    def apply_auth_data(self, data: dict) -> None:
        token = data.get("token")
        if not token:
            return
        self.token = str(token)
        ttl = int(data.get("expires_in") or 3600)
        self.expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl)
        if data.get("device_name"):
            self.device_name = str(data["device_name"])

    def note_push(self) -> None:
        self.last_push_at = datetime.now(timezone.utc)
        self.push_count += 1