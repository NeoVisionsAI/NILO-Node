"""SSH service and login-user inspection for the setup portal."""

from __future__ import annotations

import re
import shutil
import socket
import subprocess
from typing import Any

_SSHD_PORTS = (22, 2222)


def _port_open(port: int) -> dict[str, Any]:
    entry: dict[str, Any] = {"port": port, "listening": False, "reachable_localhost": False}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.35)
            entry["reachable_localhost"] = sock.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        pass
    try:
        out = subprocess.run(
            ["ss", "-ltn", f"sport = :{port}"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        entry["listening"] = f":{port}" in out.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        entry["listening"] = entry["reachable_localhost"]
    return entry


def resolve_ssh_unit() -> str | None:
    if not shutil.which("systemctl"):
        return None
    for unit in ("ssh.service", "sshd.service"):
        try:
            proc = subprocess.run(
                ["systemctl", "cat", unit],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0:
                return unit
        except (FileNotFoundError, subprocess.TimeoutExpired):
            break
    return None


def _systemctl_run(*args: str, timeout: float = 15) -> subprocess.CompletedProcess[str]:
    base = ["systemctl", *args]
    try:
        proc = subprocess.run(
            base,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode == 0 or not shutil.which("sudo"):
            return proc
        return subprocess.run(
            ["sudo", "-n", *base],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise OSError(str(exc)) from exc


def _sshd_active() -> bool | None:
    unit = resolve_ssh_unit()
    if unit:
        try:
            proc = _systemctl_run("is-active", unit, timeout=3)
            if proc.stdout.strip() == "active":
                return True
            if proc.stdout.strip() in ("inactive", "failed", "dead"):
                pass
        except OSError:
            pass
    port = _port_open(22)
    if port["listening"] or port["reachable_localhost"]:
        return True
    if not shutil.which("systemctl"):
        return None
    return False


def list_interactive_users() -> list[dict[str, str]]:
    users: list[dict[str, str]] = []
    try:
        with open("/etc/passwd", encoding="utf-8") as fh:
            for line in fh:
                parts = line.strip().split(":")
                if len(parts) < 7:
                    continue
                username, _pw, uid_s, _gid, gecos, home, shell = parts[:7]
                try:
                    uid = int(uid_s)
                except ValueError:
                    continue
                if uid < 1000 and username not in ("root",):
                    continue
                if shell.endswith("nologin") or shell.endswith("false"):
                    continue
                if not re.match(r"^[-a-zA-Z0-9_]+$", username):
                    continue
                users.append(
                    {
                        "username": username,
                        "uid": uid_s,
                        "home": home,
                        "shell": shell,
                        "name": gecos.split(",")[0] if gecos else "",
                        "source": "system",
                    }
                )
    except OSError:
        pass
    return sorted(users, key=lambda u: u["username"])


def inspect_ssh() -> dict[str, Any]:
    ports = [_port_open(p) for p in _SSHD_PORTS]
    any_open = any(p["listening"] or p["reachable_localhost"] for p in ports)
    unit = resolve_ssh_unit()
    return {
        "sshd_active": _sshd_active(),
        "ssh_unit": unit,
        "ssh_port_listening": any_open,
        "ports": ports,
        "any_open": any_open,
        "has_ss_command": shutil.which("ss") is not None,
        "has_systemctl": shutil.which("systemctl") is not None,
    }