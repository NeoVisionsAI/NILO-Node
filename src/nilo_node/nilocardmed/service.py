"""Gestión de sesión BLE NiloCardmed (scan / connect / auth / command)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from nilo_node.config.models import NiloCardmedDeviceConfig
from nilo_node.nilocardmed.client import (
    BaseNiloCardmedBleClient,
    ScannedDevice,
    bleak_available,
    create_client,
    scan_devices,
)

logger = logging.getLogger(__name__)


class LinkPhase(str, Enum):
    DISCONNECTED = "disconnected"
    SCANNING = "scanning"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    AUTHENTICATED = "authenticated"
    ERROR = "error"


class NiloCardmedDeviceService:
    def __init__(self, config: NiloCardmedDeviceConfig) -> None:
        self._config = config
        self._client: BaseNiloCardmedBleClient | None = None
        self._phase = LinkPhase.DISCONNECTED
        self._last_scan: list[ScannedDevice] = []
        self._commands_cache: dict[str, Any] | None = None
        self._last_error: str | None = None

    @property
    def client(self) -> BaseNiloCardmedBleClient | None:
        return self._client

    def _use_mock(self) -> bool:
        if not self._config.enabled:
            return True
        return self._config.mock_when_unavailable and not bleak_available()

    def _sync_link_phase(self) -> None:
        """Mantiene fase coherente con enlace GATT y token (p. ej. tras escanear)."""
        if not self._client or not self._client.state.connected:
            self._phase = LinkPhase.DISCONNECTED
        elif self._client.session.is_valid():
            self._phase = LinkPhase.AUTHENTICATED
        else:
            self._phase = LinkPhase.CONNECTED

    def get_status(self) -> dict[str, Any]:
        sess = self._client.session if self._client else None
        token_expires = None
        if sess and sess.expires_at:
            token_expires = sess.expires_at.astimezone(timezone.utc).isoformat()
        return {
            "enabled": self._config.enabled,
            "phase": self._phase.value,
            "bleak_available": bleak_available(),
            "mock": self._client.state.mock if self._client else self._use_mock(),
            "connected": bool(self._client and self._client.state.connected),
            "authenticated": bool(sess and sess.is_valid()),
            "address": self._client.state.address if self._client else None,
            "name": self._client.state.name if self._client else None,
            "device_name": sess.device_name if sess else None,
            "token_expires_at": token_expires,
            "last_error": self._last_error,
            "push_count": sess.push_count if sess else 0,
            "last_push_at": (
                sess.last_push_at.astimezone(timezone.utc).isoformat()
                if sess and sess.last_push_at
                else None
            ),
            "config": {
                "name_prefix": self._config.name_prefix,
                "scan_timeout_seconds": self._config.scan_timeout_seconds,
            },
        }

    async def scan(self, timeout_seconds: float | None = None) -> list[dict[str, Any]]:
        if not self._config.enabled:
            self._last_error = "nilocardmed_device deshabilitado en config"
            self._phase = LinkPhase.ERROR
            return []
        self._phase = LinkPhase.SCANNING
        self._last_error = None
        try:
            devices = await scan_devices(
                self._config,
                timeout_seconds=timeout_seconds,
                use_mock=self._use_mock(),
            )
            self._last_scan = devices
            self._sync_link_phase()
            return [
                {
                    "address": d.address,
                    "name": d.name,
                    "rssi": d.rssi,
                }
                for d in devices
            ]
        except Exception as exc:
            logger.exception("NiloCardmed BLE scan failed")
            self._last_error = str(exc)
            self._phase = LinkPhase.ERROR
            return []

    async def connect(self, address: str, name: str | None = None) -> dict[str, Any]:
        if not self._config.enabled:
            raise RuntimeError("nilocardmed_device deshabilitado")
        if self._client and self._client.state.connected:
            await self.disconnect()
        self._phase = LinkPhase.CONNECTING
        self._last_error = None
        try:
            self._client = create_client(self._config, force_mock=self._use_mock())
            await self._client.connect(address, name=name)
            self._phase = LinkPhase.CONNECTED
            self._commands_cache = None
            return self.get_status()
        except Exception as exc:
            logger.exception("NiloCardmed BLE connect failed")
            self._last_error = str(exc)
            self._phase = LinkPhase.ERROR
            self._client = None
            raise

    async def disconnect(self) -> dict[str, Any]:
        if self._client:
            try:
                await self._client.disconnect()
            except Exception as exc:
                logger.warning("disconnect: %s", exc)
        self._client = None
        self._phase = LinkPhase.DISCONNECTED
        self._commands_cache = None
        return self.get_status()

    async def auth(self, password: str | None = None) -> dict[str, Any]:
        if not self._client or not self._client.state.connected:
            raise RuntimeError("Sin enlace GATT — conecta primero")
        pwd = password if password is not None else self._config.default_password
        resp = await self._client.command("auth", password=pwd, timeout=30.0)
        if resp.get("ok"):
            self._phase = LinkPhase.AUTHENTICATED
        else:
            self._last_error = str(resp.get("error") or "auth failed")
        return resp

    async def send_command(
        self,
        cmd: str,
        *,
        req_id: str | None = None,
        payload: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        if not self._client or not self._client.state.connected:
            raise RuntimeError("Sin enlace GATT")
        flat = dict(payload or {})
        resp = await self._client.command(cmd, req_id=req_id, timeout=timeout, **flat)
        if cmd == "commands_list" and resp.get("ok"):
            self._commands_cache = resp
        return resp

    def get_commands_cache(self) -> dict[str, Any] | None:
        return self._commands_cache

    def get_push_events(self) -> list[dict[str, Any]]:
        if not self._client:
            return []
        return self._client.push_events()