"""CardMed platform integration orchestration (QR → binding → process)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from nilo_node.backend.client import BackendClient
from nilo_node.cardmed.binding_store import CardmedBinding, CardmedBindingStore
from nilo_node.cardmed.platform_client import CardmedApiError, CardmedPlatformClient
from nilo_node.cardmed.qr_parser import CardmedQrError, parse_cardmed_qr
from nilo_node.config.models import CardmedConfig
from nilo_node.sources.physiology.store import PhysiologyStore

logger = logging.getLogger(__name__)


class CardmedPlatformService:
    def __init__(
        self,
        config: CardmedConfig,
        storage_base: Path,
        node_id: str,
        *,
        physiology_store: PhysiologyStore | None = None,
        backend: BackendClient | None = None,
        client: CardmedPlatformClient | None = None,
        binding_store: CardmedBindingStore | None = None,
    ) -> None:
        self._config = config
        self._node_id = node_id
        self._physiology = physiology_store
        self._backend = backend
        binding_path = Path(config.binding_path) if config.binding_path else storage_base / config.binding_filename
        self._bindings = binding_store or CardmedBindingStore(binding_path)
        self._client = client or CardmedPlatformClient(config)

    async def close(self) -> None:
        await self._client.close()

    def platform_status(self) -> dict[str, Any]:
        binding = self._bindings.load()
        return {
            "platform_enabled": self._config.platform_enabled,
            "api_configured": self._client.configured(),
            "api_base": self._base_for_ui(),
            "ready_to_capture": binding is not None and self._client.configured(),
            "binding": binding.safe_dict() if binding else None,
            "binding_path": str(self._bindings.path),
        }

    def _base_for_ui(self) -> str:
        base = (self._config.api_base or "").strip().rstrip("/")
        return base or ""

    async def check_health(self) -> dict[str, Any]:
        if not self._client.configured():
            return {"ok": False, "error": "CARDMED_API_BASE no configurado"}
        try:
            body = await self._client.health()
            return {"ok": True, "health": body}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def bind_from_qr(self, qr_text: str, *, track_adoption: bool = True) -> dict[str, Any]:
        if not self._client.configured():
            raise CardmedApiError("CARDMED_API_BASE no configurado en el nodo")
        payload = parse_cardmed_qr(qr_text)
        remote = await self._client.get_public_configuration(payload.public_id)
        config_id = str(remote.get("_id") or remote.get("config_id") or payload.public_id)
        snapshot = {
            k: remote.get(k)
            for k in ("brand", "model", "customname", "public_id")
            if remote.get(k) is not None
        }
        binding = CardmedBinding(
            api_base=self._base_for_ui(),
            public_id=payload.public_id,
            config_id=config_id,
            config_snapshot=snapshot,
            device_number=payload.device_number,
            device_token=payload.device_token,
            qr_kind=payload.kind,
        )
        self._bindings.save(binding)
        if track_adoption and self._config.track_adoption:
            await self._client.track_device_adoption(
                payload.public_id,
                device_id=f"nilo-node-{self._node_id[:8]}",
                device_label=f"NILO-Node {self._node_id[:8]}",
            )
        return {"ok": True, "binding": binding.safe_dict()}

    def clear_binding(self) -> dict[str, Any]:
        cleared = self._bindings.clear()
        return {"ok": True, "cleared": cleared}

    async def bind_manual(
        self,
        *,
        public_id: str,
        device_number: int,
        device_token: str,
    ) -> dict[str, Any]:
        if not self._client.configured():
            raise CardmedApiError("CARDMED_API_BASE no configurado en el nodo")
        pid = public_id.strip()
        if not pid:
            raise ValueError("Identificador de configuración vacío")
        if device_number < 0:
            raise ValueError("Número de dispositivo inválido")
        token = device_token.strip()
        if not token:
            raise ValueError("Token del dispositivo vacío")
        snapshot: dict[str, Any] = {}
        config_id = pid
        try:
            remote = await self._client.get_public_configuration(pid)
            config_id = str(remote.get("_id") or remote.get("config_id") or pid)
            snapshot = {
                k: remote.get(k)
                for k in ("brand", "model", "customname", "public_id")
                if remote.get(k) is not None
            }
        except Exception as exc:
            logger.warning("CardMed bind_manual sin snapshot remoto: %s", exc)
        binding = CardmedBinding(
            api_base=self._base_for_ui(),
            public_id=pid,
            config_id=config_id,
            config_snapshot=snapshot,
            device_number=device_number,
            device_token=token,
            qr_kind="device",
        )
        self._bindings.save(binding)
        return {"ok": True, "binding": binding.safe_dict()}

    async def process_capture(
        self,
        *,
        image_bytes: bytes,
        mime_type: str,
        filename: str = "capture.jpg",
        device_id: str = "cardmed-platform",
        capture_ts: datetime | None = None,
    ) -> dict[str, Any]:
        binding = self._bindings.load()
        if binding is None:
            raise CardmedApiError("Sin binding CardMed — escanea QR primero")
        if mime_type not in self._config.allowed_mime_types:
            raise ValueError(f"Tipo no permitido: {mime_type}")

        result = await self._client.process_image(
            binding,
            file_bytes=image_bytes,
            filename=filename,
            content_type=mime_type,
        )
        readings = result.get("data") or []
        metrics, units = _map_readings_to_metrics(readings)

        stored: dict[str, Any] | None = None
        ts = capture_ts or datetime.now(timezone.utc)
        if self._physiology is not None:
            try:
                ingest = self._physiology.ingest_photo(
                    device_id=device_id,
                    data=image_bytes,
                    mime_type=mime_type,
                    capture_ts=ts,
                    metadata={
                        "cardmed": {
                            "config_id": result.get("config_id"),
                            "image": result.get("image"),
                            "data": readings,
                            "metrics": metrics,
                        }
                    },
                )
                stored = ingest.model_dump(mode="json")
            except Exception as exc:
                logger.warning("Physiology store after CardMed process: %s", exc)

        forwarded = False
        if self._backend and self._config.forward_to_backend and metrics:
            payload = {
                "node_id": self._node_id,
                "device_id": device_id,
                "timestamp": ts.isoformat(),
                "metrics": metrics,
                "units": units,
                "source": "cardmed",
                "public_id": binding.public_id,
            }
            try:
                forwarded = await self._backend.forward_physiology(payload)
            except Exception as exc:
                logger.warning("Forward CardMed vitals to NILO backend: %s", exc)

        return {
            "ok": True,
            "cardmed": result,
            "metrics": metrics,
            "units": units,
            "stored_locally": stored,
            "forwarded_to_nilo_backend": forwarded,
        }


def _map_readings_to_metrics(
    rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, str]]:
    metrics: dict[str, Any] = {}
    units: dict[str, str] = {}
    for row in rows:
        param = str(row.get("param") or "").strip()
        if not param:
            continue
        key = _normalize_param_key(param)
        value = row.get("value")
        if value is None:
            continue
        metrics[key] = value
        conf = row.get("confident")
        if conf is not None:
            metrics[f"{key}_confidence"] = conf
    if "heart_rate" in metrics:
        units.setdefault("heart_rate", "bpm")
    if "spo2" in metrics:
        units.setdefault("spo2", "%")
    return metrics, units


def _normalize_param_key(param: str) -> str:
    upper = param.upper().replace(" ", "")
    aliases = {
        "ECG": "heart_rate",
        "HR": "heart_rate",
        "HEARTRATE": "heart_rate",
        "SP02": "spo2",
        "SPO2": "spo2",
        "SPO₂": "spo2",
    }
    return aliases.get(upper, param.lower())