"""Persistent CardMed API binding (docs/nilo-cardmed-integration.md §4)."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

QrKind = Literal["config", "device"]


class CardmedBinding(BaseModel):
    version: int = 1
    api_base: str
    public_id: str
    config_id: str
    config_snapshot: dict[str, Any] = Field(default_factory=dict)
    device_number: int | None = None
    device_token: str | None = None
    qr_kind: QrKind = "config"
    bound_at: str = ""

    def safe_dict(self) -> dict[str, Any]:
        """For API/UI — sin device_token."""
        return {
            "version": self.version,
            "api_base": self.api_base,
            "public_id": self.public_id,
            "config_id": self.config_id,
            "config_snapshot": self.config_snapshot,
            "device_number": self.device_number,
            "device_configured": bool(self.device_number is not None and self.device_token),
            "qr_kind": self.qr_kind,
            "bound_at": self.bound_at,
        }

    def process_config_id(self) -> str:
        """config_id aceptado por /cardmed/process (public_id o _id)."""
        return self.public_id if "-" in self.public_id else self.config_id


class CardmedBindingStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> CardmedBinding | None:
        if not self._path.is_file():
            return None
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return CardmedBinding.model_validate(data)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("Invalid CardMed binding file %s: %s", self._path, exc)
            return None

    def save(self, binding: CardmedBinding) -> CardmedBinding:
        if not binding.bound_at:
            binding.bound_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = binding.model_dump(mode="json")
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(self._path)
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            pass
        logger.info("CardMed binding saved public_id=%s qr_kind=%s", binding.public_id, binding.qr_kind)
        return binding

    def clear(self) -> bool:
        if not self._path.is_file():
            return False
        self._path.unlink(missing_ok=True)
        logger.info("CardMed binding cleared")
        return True