"""Discover clients associated with the NILO-Node WiFi access point."""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class WifiApClient:
    mac_address: str
    ip_address: str | None = None
    hostname: str | None = None
    lease_expires_at: datetime | None = None
    source: str = "unknown"

    def display_name(self) -> str:
        return self.hostname or self.ip_address or self.mac_address

    def is_cardmed(self) -> bool:
        return "cardmed" in self.display_name().lower()

    def to_dict(self) -> dict:
        data = asdict(self)
        if self.lease_expires_at is not None:
            data["lease_expires_at"] = self.lease_expires_at.isoformat()
        data["is_cardmed"] = self.is_cardmed()
        return data


def parse_dnsmasq_leases(path: Path) -> list[WifiApClient]:
    if not path.is_file():
        return []
    clients: list[WifiApClient] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 4:
            continue
        try:
            expires = datetime.fromtimestamp(int(parts[0]), tz=timezone.utc)
        except ValueError:
            expires = None
        mac = parts[1].lower()
        ip = parts[2]
        hostname = parts[3] if parts[3] != "*" else None
        clients.append(
            WifiApClient(
                mac_address=mac,
                ip_address=ip,
                hostname=hostname,
                lease_expires_at=expires,
                source="dhcp",
            )
        )
    return clients


def _neigh_clients(interface: str) -> list[WifiApClient]:
    if not interface:
        return []
    try:
        proc = subprocess.run(
            ["ip", "-j", "neigh", "show", "dev", interface],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.debug("ip neigh failed on %s: %s", interface, exc)
        return []
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    try:
        rows = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return []

    clients: list[WifiApClient] = []
    for row in rows:
        states = row.get("state") or []
        if isinstance(states, str):
            states = [states]
        state = str(states[0] if states else "").lower()
        if state not in ("reachable", "stale", "delay", "probe"):
            continue
        mac = str(row.get("lladdr") or "").lower()
        ip = str(row.get("dst") or "")
        if not mac or mac == "00:00:00:00:00:00":
            continue
        clients.append(
            WifiApClient(
                mac_address=mac,
                ip_address=ip or None,
                hostname=None,
                source="neigh",
            )
        )
    return clients


def discover_ap_clients(config_dir: Path, interface: str | None) -> list[WifiApClient]:
    """Merge DHCP leases and ARP/neighbor table entries."""
    by_mac: dict[str, WifiApClient] = {}
    for client in parse_dnsmasq_leases(config_dir / "dnsmasq.leases"):
        by_mac[client.mac_address] = client

    if interface:
        for client in _neigh_clients(interface):
            existing = by_mac.get(client.mac_address)
            if existing is None:
                by_mac[client.mac_address] = client
            elif not existing.ip_address and client.ip_address:
                existing.ip_address = client.ip_address

    return sorted(by_mac.values(), key=lambda c: c.display_name().lower())
