"""Cliente GATT bleak (y mock) hacia NiloCardmed."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from nilo_node.config.models import NiloCardmedDeviceConfig
from nilo_node.nilocardmed.framing import BleRxFramer, split_tx_frames
from nilo_node.nilocardmed.session import BleAuthSession

logger = logging.getLogger(__name__)

try:
    from bleak import BleakClient, BleakScanner
    from bleak.backends.device import BLEDevice
    from bleak.backends.scanner import AdvertisementData

    _BLEAK_AVAILABLE = True
except ImportError:  # pragma: no cover
    BleakClient = None  # type: ignore[misc, assignment]
    BleakScanner = None  # type: ignore[misc, assignment]
    BLEDevice = Any  # type: ignore[misc, assignment]
    AdvertisementData = Any  # type: ignore[misc, assignment]
    _BLEAK_AVAILABLE = False


def bleak_available() -> bool:
    return _BLEAK_AVAILABLE


@dataclass
class ScannedDevice:
    address: str
    name: str | None
    rssi: int | None = None


@dataclass
class NiloCardmedClientState:
    mock: bool = False
    connected: bool = False
    address: str | None = None
    name: str | None = None
    bleak_available: bool = field(default_factory=bleak_available)
    last_error: str | None = None


class BaseNiloCardmedBleClient(ABC):
    def __init__(self, config: NiloCardmedDeviceConfig) -> None:
        self._config = config
        self.session = BleAuthSession()
        self._cmd_lock = asyncio.Lock()
        self._rx_framer = BleRxFramer()
        self._response_waiters = 0
        self._response_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._push_events: deque[dict[str, Any]] = deque(maxlen=50)
        self.state = NiloCardmedClientState(mock=False)

    def push_events(self) -> list[dict[str, Any]]:
        return list(self._push_events)

    def _deliver_notify_object(self, obj: dict[str, Any]) -> None:
        if self._response_waiters > 0:
            self._response_queue.put_nowait(obj)
        else:
            self._push_events.append(obj)
            self.session.note_push()

    @abstractmethod
    async def connect(self, address: str, name: str | None = None) -> None: ...

    @abstractmethod
    async def disconnect(self) -> None: ...

    @abstractmethod
    async def _write_json(self, body: dict[str, Any]) -> None: ...

    @abstractmethod
    async def _send_command_impl(self, cmd: str, req_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        ...

    async def command(
        self,
        cmd: str,
        *,
        req_id: str | None = None,
        timeout: float | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        req_id = req_id or f"{cmd}-{uuid.uuid4().hex[:8]}"
        timeout = timeout if timeout is not None else float(self._config.command_timeout_seconds)
        async with self._cmd_lock:
            return await asyncio.wait_for(
                self._send_command_impl(cmd, req_id, fields),
                timeout=timeout,
            )

    def _apply_auth_from_response(self, cmd: str, resp: dict[str, Any]) -> None:
        if cmd == "auth" and resp.get("ok") and isinstance(resp.get("data"), dict):
            self.session.apply_auth_data(resp["data"])


class MockNiloCardmedBleClient(BaseNiloCardmedBleClient):
    """Simula Pi NiloCardmed para desarrollo sin hardware."""

    def __init__(self, config: NiloCardmedDeviceConfig) -> None:
        super().__init__(config)
        self.state.mock = True

    async def connect(self, address: str, name: str | None = None) -> None:
        self.state.connected = True
        self.state.address = address
        self.state.name = name or "NiloCardmed-mock"
        self.session.clear()

    async def disconnect(self) -> None:
        self.state.connected = False
        self.state.address = None
        self.state.name = None
        self.session.clear()

    async def _write_json(self, body: dict[str, Any]) -> None:
        return None

    async def _send_command_impl(self, cmd: str, req_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        await asyncio.sleep(0.05)
        if cmd == "auth":
            pwd = fields.get("password", "")
            if pwd != self._config.default_password:
                return {
                    "ok": False,
                    "cmd": "auth",
                    "id": req_id,
                    "data": None,
                    "error": "invalid_password",
                }
            resp = {
                "ok": True,
                "cmd": "auth",
                "id": req_id,
                "data": {
                    "token": "mock-ble-token",
                    "expires_in": 3600,
                    "device_name": self.state.name or "NiloCardmed-mock",
                },
                "error": None,
            }
            self._apply_auth_from_response(cmd, resp)
            return resp
        if cmd == "ping":
            return {
                "ok": True,
                "cmd": "ping",
                "id": req_id,
                "data": {"pong": True, "version": "mock-0.1.0"},
                "error": None,
            }
        if cmd == "device_status":
            return {
                "ok": True,
                "cmd": "device_status",
                "id": req_id,
                "data": {
                    "device_name": self.state.name,
                    "bluetooth": {"enabled": True, "mock": True},
                    "wifi": {"mode": "disconnected"},
                },
                "error": None,
            }
        if cmd == "commands_list":
            return {
                "ok": True,
                "cmd": "commands_list",
                "id": req_id,
                "data": {"commands": ["auth", "ping", "device_status", "wifi_scan"]},
                "error": None,
            }
        return {
            "ok": True,
            "cmd": cmd,
            "id": req_id,
            "data": {"mock": True, "echo": fields},
            "error": None,
        }


class NiloCardmedBleClient(BaseNiloCardmedBleClient):
    def __init__(self, config: NiloCardmedDeviceConfig) -> None:
        super().__init__(config)
        self._client: Any = None

    def _on_notify(self, _handle: int, data: bytearray) -> None:
        for obj in self._rx_framer.feed_bytes(data):
            self._deliver_notify_object(obj)

    async def connect(self, address: str, name: str | None = None) -> None:
        if not _BLEAK_AVAILABLE:
            raise RuntimeError("bleak no instalado")
        self.session.clear()
        self._client = BleakClient(address, timeout=float(self._config.connect_timeout_seconds))
        await self._client.connect()
        await self._client.start_notify(self._config.tx_uuid, self._on_notify)
        self.state.connected = True
        self.state.address = address
        self.state.name = name

    async def disconnect(self) -> None:
        if self._client:
            try:
                if self._client.is_connected:
                    await self._client.disconnect()
            except Exception as exc:
                logger.warning("BLE disconnect: %s", exc)
        self._client = None
        self.state.connected = False
        self.state.address = None
        self.state.name = None
        self.session.clear()

    async def _write_json(self, body: dict[str, Any]) -> None:
        assert self._client and self._client.is_connected
        payload = json.dumps(body, separators=(",", ":"))
        frames = split_tx_frames(
            payload,
            max_single_bytes=self._config.max_single_write_bytes,
            frame_payload_bytes=self._config.frame_payload_bytes,
        )
        for frame in frames:
            await self._client.write_gatt_char(
                self._config.rx_uuid,
                frame.encode("utf-8"),
                response=False,
            )
            if len(frames) > 1:
                await asyncio.sleep(self._config.inter_frame_delay_ms / 1000.0)

    async def _send_command_impl(self, cmd: str, req_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        body: dict[str, Any] = {"cmd": cmd, "id": req_id, **fields}
        if cmd != "auth" and self.session.token:
            body["token"] = self.session.token
        self._response_waiters += 1
        try:
            await self._write_json(body)
            resp: dict[str, Any]
            while True:
                resp = await self._response_queue.get()
                if resp.get("id") in (None, req_id):
                    break
                logger.debug(
                    "BLE notify sin correlación id=%s (esperado %s) → push buffer",
                    resp.get("id"),
                    req_id,
                )
                self._push_events.append(resp)
                self.session.note_push()
            self._apply_auth_from_response(cmd, resp)
            return resp
        finally:
            self._response_waiters -= 1


async def scan_devices(
    config: NiloCardmedDeviceConfig,
    *,
    timeout_seconds: float | None = None,
    use_mock: bool = False,
) -> list[ScannedDevice]:
    if use_mock or not _BLEAK_AVAILABLE:
        return [
            ScannedDevice(
                address="AA:BB:CC:DD:EE:FF",
                name=f"{config.name_prefix}-mock",
                rssi=-42,
            )
        ]

    timeout = timeout_seconds if timeout_seconds is not None else float(config.scan_timeout_seconds)
    devices: list[ScannedDevice] = []
    seen: set[str] = set()

    def _match(device: BLEDevice, adv: AdvertisementData) -> bool:
        local = (adv.local_name or device.name or "") or ""
        if local.startswith(config.name_prefix):
            return True
        uuids = [u.lower() for u in (adv.service_uuids or [])]
        return config.service_uuid.lower() in uuids

    discovered = await BleakScanner.discover(timeout=timeout, return_adv=True)
    for device, adv in discovered.values():
        if not _match(device, adv):
            continue
        addr = device.address
        if addr in seen:
            continue
        seen.add(addr)
        local = adv.local_name or device.name
        rssi = adv.rssi
        devices.append(ScannedDevice(address=addr, name=local, rssi=rssi))
    return devices


def create_client(config: NiloCardmedDeviceConfig, *, force_mock: bool = False) -> BaseNiloCardmedBleClient:
    if force_mock or (config.mock_when_unavailable and not _BLEAK_AVAILABLE):
        return MockNiloCardmedBleClient(config)
    if not _BLEAK_AVAILABLE:
        raise RuntimeError("bleak no instalado y mock deshabilitado")
    return NiloCardmedBleClient(config)