"""Discover datalake ingest API on USB–Ethernet / LAN."""

from __future__ import annotations

import asyncio
import ipaddress
from typing import Any
from urllib.parse import urlparse

import httpx

_DEFAULT_CANDIDATES = (
    "http://192.168.7.2:8088",
    "http://192.168.50.50:8088",
    "http://169.254.1.1:8088",
)


async def _probe_url(url: str, *, timeout: float = 2.5) -> dict[str, Any]:
    health_url = f"{url.rstrip('/')}/v1/health"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout), follow_redirects=True) as client:
            response = await client.get(health_url)
            ok = 200 <= response.status_code < 300
            body: Any
            try:
                body = response.json()
            except ValueError:
                body = response.text[:200]
            return {
                "url": url.rstrip("/"),
                "health_url": health_url,
                "ok": ok,
                "status_code": response.status_code,
                "body": body,
            }
    except httpx.HTTPError as exc:
        return {"url": url.rstrip("/"), "health_url": health_url, "ok": False, "error": str(exc)}


def _expand_candidates(seed_url: str | None, extra_hosts: list[str] | None) -> list[str]:
    bases: list[str] = []
    if seed_url:
        parsed = urlparse(seed_url if "://" in seed_url else f"http://{seed_url}")
        if parsed.netloc:
            port = parsed.port or 8088
            scheme = parsed.scheme or "http"
            bases.append(f"{scheme}://{parsed.hostname}:{port}")
    for item in extra_hosts or []:
        item = item.strip()
        if not item:
            continue
        if "://" in item:
            bases.append(item.rstrip("/"))
        else:
            bases.append(f"http://{item}:8088")
    for item in _DEFAULT_CANDIDATES:
        if item not in bases:
            bases.append(item)
    return bases


async def scan_datalake_hosts(
    *,
    seed_url: str | None = None,
    extra_hosts: list[str] | None = None,
    subnet: str | None = None,
) -> dict[str, Any]:
    """Parallel /v1/health on candidate URLs (and optional /24 subnet sweep, capped)."""
    candidates = _expand_candidates(seed_url, extra_hosts)
    if subnet:
        try:
            net = ipaddress.ip_network(subnet, strict=False)
            hosts = list(net.hosts())[:32]
            for host in hosts:
                candidates.append(f"http://{host}:8088")
        except ValueError:
            pass
    seen: set[str] = set()
    unique: list[str] = []
    for c in candidates:
        if c not in seen:
            seen.add(c)
            unique.append(c)
    results = await asyncio.gather(*(_probe_url(u) for u in unique))
    found = [r for r in results if r.get("ok")]
    return {
        "ok": len(found) > 0,
        "found": found,
        "probed": results,
        "count_probed": len(results),
    }