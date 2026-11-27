"""Parse CardMed QR payloads (docs/nilo-cardmed-integration.md §3)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


class CardmedQrError(ValueError):
    pass


@dataclass(frozen=True)
class CardmedQrPayload:
    kind: Literal["config", "device"]
    public_id: str
    timestamp_ms: int | None
    device_number: int | None = None
    device_token: str | None = None


def parse_cardmed_qr(raw: str) -> CardmedQrPayload:
    s = (raw or "").strip()
    if not s:
        raise CardmedQrError("QR vacío")

    if s.startswith("cardmed:dev:"):
        body = s[len("cardmed:dev:") :]
        parts = body.split(":")
        if len(parts) != 4:
            raise CardmedQrError("Formato cardmed:dev: inválido (esperado public_id:number:token:timestamp)")
        public_id, num_s, token, ts_s = parts
        if not public_id:
            raise CardmedQrError("public_id vacío")
        try:
            device_number = int(num_s)
            timestamp_ms = int(ts_s)
        except ValueError as exc:
            raise CardmedQrError("device_number o timestamp_ms no numérico") from exc
        if not token:
            raise CardmedQrError("device_token vacío")
        return CardmedQrPayload(
            kind="device",
            public_id=public_id,
            timestamp_ms=timestamp_ms,
            device_number=device_number,
            device_token=token,
        )

    if s.startswith("cardmed:"):
        body = s[len("cardmed:") :]
        sep = body.find(":")
        if sep <= 0:
            raise CardmedQrError("Formato cardmed: inválido (esperado public_id:timestamp)")
        public_id = body[:sep]
        ts_s = body[sep + 1 :]
        try:
            timestamp_ms = int(ts_s)
        except ValueError as exc:
            raise CardmedQrError("timestamp_ms no numérico") from exc
        if not public_id:
            raise CardmedQrError("public_id vacío")
        return CardmedQrPayload(
            kind="config",
            public_id=public_id,
            timestamp_ms=timestamp_ms,
            device_number=None,
            device_token=None,
        )

    raise CardmedQrError("No es un QR CardMed (prefijo cardmed: o cardmed:dev:)")