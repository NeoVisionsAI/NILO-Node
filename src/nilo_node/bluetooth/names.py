"""Nombres legibles para dispositivos Bluetooth/USB (p. ej. evitar «suspended» de BlueZ)."""

from __future__ import annotations

_UNUSABLE_EXACT = frozenset(
    {
        "",
        "suspended",
        "unknown",
        "n/a",
        "not available",
        "not set",
        "(null)",
    }
)


def is_unusable_bt_name(name: str | None) -> bool:
    n = (name or "").strip().lower()
    if not n:
        return True
    if n in _UNUSABLE_EXACT:
        return True
    if n.endswith(" suspended"):
        return True
    # BlueZ a veces devuelve alias con sufijo de estado
    if " suspended" in n and len(n) < 48:
        return True
    return False


def polish_bt_name(name: str | None, *, fallback: str = "Desconocido") -> str:
    if not is_unusable_bt_name(name):
        return (name or "").strip()
    return fallback


def polish_usb_description(description: str | None, *, pulse_source: str | None = None) -> str:
    if not is_unusable_bt_name(description):
        return (description or "").strip()
    if pulse_source:
        tail = pulse_source.split(".")[-1].replace("_", " ")
        if tail and not is_unusable_bt_name(tail):
            return tail
    return "Desconocido"