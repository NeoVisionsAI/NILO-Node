"""Tests for WiFi AP client discovery."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from nilo_node.network.wifi_clients import discover_ap_clients, parse_dnsmasq_leases


def test_parse_dnsmasq_leases(tmp_path: Path) -> None:
    leases = tmp_path / "dnsmasq.leases"
    epoch = int(datetime(2026, 9, 17, 12, 0, tzinfo=timezone.utc).timestamp())
    leases.write_text(f"{epoch} aa:bb:cc:dd:ee:01 192.168.50.21 CardMed-Tablet *\n", encoding="utf-8")
    clients = parse_dnsmasq_leases(leases)
    assert len(clients) == 1
    assert clients[0].hostname == "CardMed-Tablet"
    assert clients[0].is_cardmed()


def test_discover_ap_clients_merges_dhcp(tmp_path: Path) -> None:
    leases = tmp_path / "dnsmasq.leases"
    epoch = int(datetime(2026, 9, 17, 12, 0, tzinfo=timezone.utc).timestamp())
    leases.write_text(f"{epoch} aa:bb:cc:dd:ee:02 192.168.50.22 phone *\n", encoding="utf-8")
    clients = discover_ap_clients(tmp_path, None)
    assert len(clients) == 1
    assert clients[0].ip_address == "192.168.50.22"
