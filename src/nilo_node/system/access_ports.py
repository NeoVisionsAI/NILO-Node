"""Device listening ports and SSH service control for the setup portal."""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from typing import Any

from nilo_node.system.ssh_inspect import (
    _port_open,
    _sshd_active,
    _systemctl_run,
    inspect_ssh,
    resolve_ssh_unit,
)

logger = logging.getLogger(__name__)

_SSH_PORTS = frozenset({22, 2222})
_LOCAL_ADDR_RE = re.compile(r"^(?:\[[\da-f:]+]|[\d.]+):(\d+)$", re.IGNORECASE)


def _parse_ss_listen_line(line: str) -> int | None:
    parts = line.split()
    if len(parts) < 4:
        return None
    local = parts[3]
    if local == "*:*":
        return None
    m = _LOCAL_ADDR_RE.match(local)
    if m:
        return int(m.group(1))
    if ":" in local:
        try:
            return int(local.rsplit(":", 1)[-1])
        except ValueError:
            return None
    return None


def list_tcp_listening_ports() -> list[dict[str, Any]]:
    """All TCP ports in LISTEN state on the host (ss -ltn)."""
    if not shutil.which("ss"):
        return []
    try:
        proc = subprocess.run(
            ["ss", "-ltnH"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    by_port: dict[int, dict[str, Any]] = {}
    for line in proc.stdout.splitlines():
        port = _parse_ss_listen_line(line.strip())
        if port is None:
            continue
        entry = by_port.get(port)
        if entry is None:
            entry = {
                "port": port,
                "protocol": "tcp",
                "listening": True,
                "addresses": [],
            }
            by_port[port] = entry
        parts = line.split()
        if len(parts) >= 4:
            entry["addresses"].append(parts[3])
    return sorted(by_port.values(), key=lambda x: x["port"])


def set_ssh_service_enabled(enabled: bool) -> dict[str, Any]:
    """Start/stop SSH via systemd when available."""
    unit = resolve_ssh_unit()
    if not unit:
        if not shutil.which("systemctl"):
            return {
                "ok": False,
                "applied": False,
                "enabled": enabled,
                "detail": "systemctl no disponible — no se puede arrancar SSH desde aquí",
            }
        return {
            "ok": False,
            "applied": False,
            "enabled": enabled,
            "detail": "No se encontró ssh.service ni sshd.service en systemd",
        }
    action = "start" if enabled else "stop"
    try:
        proc = _systemctl_run(action, unit)
        applied = proc.returncode == 0
        detail = None
        if not applied:
            detail = (proc.stderr or proc.stdout or "systemctl falló").strip()[:500]
        if enabled and applied:
            _systemctl_run("enable", unit, timeout=10)
        elif not enabled and applied:
            _systemctl_run("disable", unit, timeout=10)
        active = _sshd_active()
        return {
            "ok": applied,
            "applied": applied,
            "enabled": enabled,
            "unit": unit,
            "action": action,
            "detail": detail,
            "sshd_active": active,
            "ssh_port_listening": _port_open(22).get("listening"),
        }
    except OSError as exc:
        return {
            "ok": False,
            "applied": False,
            "enabled": enabled,
            "unit": unit,
            "detail": str(exc),
            "sshd_active": _sshd_active(),
        }


def _run_maybe_sudo(cmd: list[str], *, timeout: float = 20) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if proc.returncode == 0 or not shutil.which("sudo"):
        return proc
    return subprocess.run(
        ["sudo", "-n", *cmd],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def get_ufw_info() -> dict[str, Any]:
    if not shutil.which("ufw"):
        return {"installed": False, "active": False, "status_text": "ufw no instalado"}
    try:
        proc = _run_maybe_sudo(["ufw", "status"], timeout=10)
        text = (proc.stdout or proc.stderr or "").strip()
        active = "Status: active" in text or "Estado: activo" in text
        if proc.returncode != 0 and not text:
            text = "ufw instalado pero no se pudo leer el estado (¿falta sudo?)"
        return {
            "installed": True,
            "active": active,
            "status_text": text.split("\n")[0][:200] if text else "",
        }
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"installed": True, "active": None, "status_text": str(exc)}


def _apply_ufw_port(port: int, *, allow: bool) -> dict[str, Any]:
    verb = "allow" if allow else "deny"
    command = f"ufw {verb} {port}/tcp"
    if not shutil.which("ufw"):
        return {
            "applied": False,
            "backend": None,
            "detail": "ufw no instalado",
            "command": command,
        }
    cmd = ["ufw", verb, f"{port}/tcp"]
    try:
        proc = _run_maybe_sudo(cmd)
        if proc.returncode != 0:
            return {
                "applied": False,
                "backend": "ufw",
                "detail": (proc.stderr or proc.stdout or "ufw error").strip()[:500],
                "command": command,
                "sudo_needed": proc.returncode != 0 and "Permission denied" in (proc.stderr or ""),
            }
        reload = _run_maybe_sudo(["ufw", "reload"])
        return {
            "applied": reload.returncode == 0,
            "backend": "ufw",
            "detail": None if reload.returncode == 0 else (reload.stderr or "")[:300],
            "command": command,
        }
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"applied": False, "backend": "ufw", "detail": str(exc), "command": command}


def apply_inbound_port_policy(port: int, *, allowed: bool) -> dict[str, Any]:
    """Best-effort apply inbound policy (SSH units or ufw)."""
    if port in _SSH_PORTS:
        ssh = set_ssh_service_enabled(allowed)
        if allowed:
            ufw = _apply_ufw_port(port, allow=True)
            ssh["ufw"] = ufw
        elif not allowed:
            ufw = _apply_ufw_port(port, allow=False)
            ssh["ufw"] = ufw
        return ssh
    protected = {8080}
    if port in protected and not allowed:
        return {
            "ok": False,
            "applied": False,
            "detail": f"No se puede cerrar el puerto {port} (API del nodo)",
        }
    ufw = _apply_ufw_port(port, allow=allowed)
    if ufw.get("applied"):
        return {"ok": True, "applied": True, **ufw}
    return {
        "ok": True,
        "applied": False,
        "detail": ufw.get("detail") or "Preferencia guardada; sin permisos o sin ufw en el dispositivo",
    }


def merge_port_views(
    listening: list[dict[str, Any]],
    port_rules: dict[str, Any],
) -> list[dict[str, Any]]:
    rules = port_rules or {}
    merged: list[dict[str, Any]] = []
    seen: set[int] = set()
    for item in listening:
        port = int(item["port"])
        seen.add(port)
        rule = rules.get(str(port)) if isinstance(rules, dict) else None
        allowed = True
        label = None
        if isinstance(rule, dict):
            allowed = rule.get("allowed", True)
            label = rule.get("label")
        elif item.get("port") in _SSH_PORTS:
            label = "SSH"
        localhost = _port_open(port)
        merged.append(
            {
                **item,
                "label": label,
                "allowed_inbound": allowed,
                "reachable_localhost": localhost.get("reachable_localhost"),
                "open": item.get("listening") or localhost.get("listening"),
            }
        )
    for key, rule in (rules.items() if isinstance(rules, dict) else []):
        try:
            port = int(key)
        except (TypeError, ValueError):
            continue
        if port in seen:
            continue
        if not isinstance(rule, dict):
            continue
        localhost = _port_open(port)
        merged.append(
            {
                "port": port,
                "protocol": "tcp",
                "listening": localhost.get("listening", False),
                "addresses": [],
                "label": rule.get("label"),
                "allowed_inbound": rule.get("allowed", True),
                "reachable_localhost": localhost.get("reachable_localhost"),
                "open": localhost.get("listening") or localhost.get("reachable_localhost"),
                "configured_only": True,
            }
        )
    return sorted(merged, key=lambda x: x["port"])


def access_status_payload(
    *,
    ssh_enabled: bool,
    port_rules: dict[str, Any],
) -> dict[str, Any]:
    ssh = inspect_ssh()
    listening = list_tcp_listening_ports()
    ports = merge_port_views(listening, port_rules)
    ufw = get_ufw_info()
    return {
        **ssh,
        "ufw": ufw,
        "ssh_enabled": ssh_enabled,
        "ssh_desired": ssh_enabled,
        "listening_ports": listening,
        "ports": ports,
        "port_rules": port_rules or {},
        "port_rules_json": json.dumps(port_rules or {}, ensure_ascii=False),
    }