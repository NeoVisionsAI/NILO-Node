"""Reensamblado de notificaciones BLE con framing {\"t\":\"f\",\"i\",\"n\",\"d\"}."""

from __future__ import annotations

import json
from typing import Any


class BleRxFramer:
    """Acumula fragmentos TX hasta obtener un objeto JSON completo."""

    def __init__(self) -> None:
        self._parts: dict[int, str] = {}
        self._total: int | None = None

    def reset(self) -> None:
        self._parts.clear()
        self._total = None

    def feed_text(self, text: str) -> list[dict[str, Any]]:
        text = text.strip()
        if not text:
            return []
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            self.reset()
            return []

        if obj.get("t") != "f":
            self.reset()
            return [obj]

        i = int(obj["i"])
        n = int(obj["n"])
        d = str(obj["d"])
        if self._total is None:
            self._total = n
            self._parts = {}
        self._parts[i] = d
        if len(self._parts) < n:
            return []
        full = "".join(self._parts[j] for j in range(n))
        self.reset()
        try:
            return [json.loads(full)]
        except json.JSONDecodeError:
            return []

    def feed_bytes(self, data: bytes | bytearray) -> list[dict[str, Any]]:
        try:
            return self.feed_text(data.decode("utf-8"))
        except UnicodeDecodeError:
            self.reset()
            return []


def split_tx_frames(
    json_text: str,
    *,
    max_single_bytes: int = 512,
    frame_payload_bytes: int = 200,
) -> list[str]:
    """Si el JSON supera el tope ATT, devuelve líneas JSON de frames; si no, una sola."""
    raw = json_text.encode("utf-8")
    if len(raw) <= max_single_bytes:
        return [json_text]

    chunks: list[str] = []
    buf = json_text
    while buf:
        piece = buf[:frame_payload_bytes]
        buf = buf[frame_payload_bytes:]
        chunks.append(piece)
    n = len(chunks)
    return [
        json.dumps({"t": "f", "i": i, "n": n, "d": d}, separators=(",", ":"))
        for i, d in enumerate(chunks)
    ]