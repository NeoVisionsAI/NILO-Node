"""Bluetooth device discovery via BlueZ (bluetoothctl) with mock fallback."""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
from pathlib import Path
from typing import Iterable

from nilo_node.bluetooth.models import BluetoothDeviceInfo, normalize_mac
from nilo_node.bluetooth.names import is_unusable_bt_name, polish_bt_name

logger = logging.getLogger(__name__)

_DEVICE_LINE = re.compile(
    r"^Device\s+(?P<mac>[0-9A-Fa-f:]{17})\s+(?P<name>.+)$"
)
_CONTROLLER_MAC = re.compile(
    r"Controller\s+(?P<mac>[0-9A-Fa-f:]{17})",
    re.IGNORECASE,
)
_RSSI_LINE = re.compile(r"RSSI:\s*(?P<rssi>-?\d+)")


def bluetoothctl_available() -> bool:
    return shutil.which("bluetoothctl") is not None


def mock_devices() -> list[BluetoothDeviceInfo]:
    return [
        BluetoothDeviceInfo(
            mac_address="AA:BB:CC:DD:EE:01",
            name="Mock BT Mic 1",
            rssi=-55,
            paired=False,
            connected=False,
        ),
        BluetoothDeviceInfo(
            mac_address="AA:BB:CC:DD:EE:02",
            name="Mock BT Mic 2",
            rssi=-62,
            paired=True,
            connected=False,
        ),
    ]


async def _run_bluetoothctl(*args: str, timeout: float = 30.0) -> str:
    proc = await asyncio.create_subprocess_exec(
        "bluetoothctl",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError(f"bluetoothctl timed out: {' '.join(args)}")
    output = stdout.decode("utf-8", errors="replace")
    if proc.returncode not in (0, None):
        logger.debug("bluetoothctl %s → rc=%s\n%s", args, proc.returncode, output)
    return output


def _parse_info_alias(output: str) -> str | None:
    alias: str | None = None
    bt_name: str | None = None
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("Alias:"):
            alias = line.split(":", 1)[1].strip()
        elif line.startswith("Name:"):
            bt_name = line.split(":", 1)[1].strip()
    for candidate in (alias, bt_name):
        if candidate and not is_unusable_bt_name(candidate):
            return candidate
    return None


async def fetch_device_alias(mac_address: str) -> str | None:
    mac = normalize_mac(mac_address)
    try:
        output = await _run_bluetoothctl("info", mac, timeout=8.0)
    except RuntimeError:
        return None
    return _parse_info_alias(output)


def _parse_devices_output(output: str) -> list[BluetoothDeviceInfo]:
    devices: dict[str, BluetoothDeviceInfo] = {}
    current_mac: str | None = None
    for line in output.splitlines():
        line = line.strip()
        match = _DEVICE_LINE.match(line)
        if match:
            mac = normalize_mac(match.group("mac"))
            raw_name = match.group("name").strip()
            name = polish_bt_name(raw_name) if is_unusable_bt_name(raw_name) else raw_name
            devices[mac] = BluetoothDeviceInfo(
                mac_address=mac,
                name=name,
                paired=False,
                connected=False,
            )
            current_mac = mac
            continue
        if current_mac and (rssi_match := _RSSI_LINE.search(line)):
            devices[current_mac].rssi = int(rssi_match.group("rssi"))
    return list(devices.values())


async def list_known_devices() -> list[BluetoothDeviceInfo]:
    output = await _run_bluetoothctl("devices")
    return _parse_devices_output(output)


async def scan_devices(timeout_sec: int) -> list[BluetoothDeviceInfo]:
    await power_on_adapter()
    await _run_bluetoothctl("scan", "on", timeout=2.0)
    try:
        await asyncio.sleep(timeout_sec)
    finally:
        await _run_bluetoothctl("scan", "off", timeout=5.0)
    scanned = await list_known_devices()
    paired = await list_devices_by_filter("Paired")
    connected = await list_devices_by_filter("Connected")
    devices = merge_device_lists(scanned, paired, connected)
    paired_macs = {d.mac_address for d in paired}
    connected_macs = {d.mac_address for d in connected}
    for device in devices:
        device.paired = device.paired or device.mac_address in paired_macs
        device.connected = device.connected or device.mac_address in connected_macs
    return await enrich_device_names(devices)


async def enrich_device_names(devices: list[BluetoothDeviceInfo]) -> list[BluetoothDeviceInfo]:
    out: list[BluetoothDeviceInfo] = []
    for device in devices:
        name = device.name
        alias = device.alias
        if is_unusable_bt_name(name):
            alias = alias or await fetch_device_alias(device.mac_address)
            if alias:
                name = alias
        name = polish_bt_name(name)
        out.append(device.model_copy(update={"name": name, "alias": alias or device.alias}))
    return out


async def list_devices_by_filter(filter_name: str) -> list[BluetoothDeviceInfo]:
    output = await _run_bluetoothctl("devices", filter_name)
    return _parse_devices_output(output)


async def connect_device(mac_address: str) -> None:
    mac = normalize_mac(mac_address)
    output = await _run_bluetoothctl("connect", mac, timeout=20.0)
    if "Failed to connect" in output or "not available" in output.lower():
        await _run_bluetoothctl("pair", mac, timeout=30.0)
        await _run_bluetoothctl("trust", mac, timeout=10.0)
        output = await _run_bluetoothctl("connect", mac, timeout=20.0)
    if "Failed to connect" in output or "not available" in output.lower():
        raise RuntimeError(output.strip() or f"Failed to connect to {mac}")


async def remove_device(mac_address: str) -> None:
    mac = normalize_mac(mac_address)
    try:
        await _run_bluetoothctl("disconnect", mac, timeout=10.0)
    except RuntimeError:
        pass
    output = await _run_bluetoothctl("remove", mac, timeout=15.0)
    if "Failed to remove" in output and "not available" not in output.lower():
        raise RuntimeError(output.strip() or f"Failed to remove {mac}")


async def sync_connected_macs() -> set[str]:
    connected = await list_devices_by_filter("Connected")
    return {device.mac_address for device in connected}


async def disconnect_device(mac_address: str) -> None:
    mac = normalize_mac(mac_address)
    output = await _run_bluetoothctl("disconnect", mac, timeout=10.0)
    if "Failed to disconnect" in output:
        raise RuntimeError(output.strip() or f"Failed to disconnect {mac}")


async def power_on_adapter() -> None:
    await _run_bluetoothctl("power", "on", timeout=5.0)


async def adapter_powered() -> bool:
    output = await _run_bluetoothctl("show", timeout=5.0)
    return "Powered: yes" in output


async def adapter_discoverable() -> bool:
    output = await _run_bluetoothctl("show", timeout=5.0)
    return "Discoverable: yes" in output


async def adapter_mac_address(fallback_adapter: str = "hci0") -> str | None:
    try:
        output = await _run_bluetoothctl("show", timeout=5.0)
        match = _CONTROLLER_MAC.search(output)
        if match:
            return normalize_mac(match.group("mac"))
    except RuntimeError:
        pass
    addr_path = Path(f"/sys/class/bluetooth/{fallback_adapter}/address")
    if addr_path.is_file():
        try:
            return normalize_mac(addr_path.read_text(encoding="utf-8").strip())
        except ValueError:
            pass
    return None


async def set_discoverable(enabled: bool) -> None:
    await power_on_adapter()
    state = "on" if enabled else "off"
    await _run_bluetoothctl("discoverable", state, timeout=5.0)
    await _run_bluetoothctl("pairable", state, timeout=5.0)


async def set_adapter_power(enabled: bool) -> None:
    state = "on" if enabled else "off"
    await _run_bluetoothctl("power", state, timeout=5.0)


def merge_device_lists(*lists: Iterable[BluetoothDeviceInfo]) -> list[BluetoothDeviceInfo]:
    merged: dict[str, BluetoothDeviceInfo] = {}
    for devices in lists:
        for device in devices:
            existing = merged.get(device.mac_address)
            if existing is None:
                merged[device.mac_address] = device
            else:
                merged[device.mac_address] = existing.model_copy(
                    update={
                        "name": device.name or existing.name,
                        "rssi": device.rssi if device.rssi is not None else existing.rssi,
                        "paired": existing.paired or device.paired,
                        "connected": existing.connected or device.connected,
                    }
                )
    return sorted(merged.values(), key=lambda d: d.name or d.mac_address)
