"""HTTP client for NILO backend ingestion (docs/02.nilo_node_ingestion_spec.md)."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from nilo_node.config.models import AppConfig

logger = logging.getLogger(__name__)


def normalize_api_base(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/api/v1"):
        return base
    return f"{base}/api/v1"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class NiloIngestionClient:
    """Staff JWT login + presigned uploads against fixed /api/v1 paths from spec 02."""

    def __init__(
        self,
        config: AppConfig,
        node_id: str,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        self._node_id = node_id
        self._api = normalize_api_base(config.backend.base_url)
        self._access_token: str | None = None
        self._refresh_token: str | None = None
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(config.backend.request_timeout_sec),
            follow_redirects=True,
        )

    @property
    def api_base(self) -> str:
        return self._api

    def _staff_credentials(self) -> tuple[str, str]:
        ing = self._config.backend.ingestion
        email = ing.staff_email or os.environ.get("NILO_EMAIL", "")
        password = ing.staff_password or os.environ.get("NILO_PASSWORD", "")
        if not email:
            email = "clinician@niloai.net"
        if not password:
            password = "clinician"
        return email, password

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def login(self) -> str:
        email, password = self._staff_credentials()
        response = await self._client.post(
            f"{self._api}/auth/login",
            data={"username": email, "password": password},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response.raise_for_status()
        data = response.json()
        token = data.get("access_token")
        if not token:
            raise RuntimeError("Login OK but access_token missing")
        self._access_token = token
        self._refresh_token = data.get("refresh_token")
        return token

    async def ensure_token(self) -> str:
        if self._access_token:
            return self._access_token
        return await self.login()

    def _auth_headers(self) -> dict[str, str]:
        if not self._access_token:
            raise RuntimeError("Not authenticated — call login() first")
        return {"Authorization": f"Bearer {self._access_token}"}

    async def resolve_patient_id(self) -> str:
        await self.ensure_token()
        response = await self._client.get(
            f"{self._api}/patients",
            params={"node_id": self._node_id, "active_only": "true"},
            headers=self._auth_headers(),
        )
        response.raise_for_status()
        rows = response.json()
        if isinstance(rows, dict):
            rows = rows.get("items") or rows.get("patients") or []
        if not isinstance(rows, list):
            raise RuntimeError("Unexpected /patients response shape")
        if len(rows) == 0:
            raise RuntimeError("No active patient assigned to this node")
        if len(rows) > 1:
            raise RuntimeError(f"Multiple patients ({len(rows)}) assigned to node — fix backend config")
        patient_id = rows[0].get("id") if isinstance(rows[0], dict) else None
        if not patient_id:
            raise RuntimeError("Patient row missing id")
        return str(patient_id)

    async def create_recording(
        self,
        patient_id: str,
        *,
        device_id: str,
        archive_chunk_seconds: int = 300,
        hls_segment_seconds: int = 6,
    ) -> str:
        await self.ensure_token()
        body = {
            "patient_id": patient_id,
            "device_id": device_id,
            "archive_chunk_seconds": archive_chunk_seconds,
            "hls_segment_seconds": hls_segment_seconds,
        }
        response = await self._client.post(
            f"{self._api}/recordings",
            json=body,
            headers={**self._auth_headers(), "Content-Type": "application/json"},
        )
        response.raise_for_status()
        data = response.json()
        rec_id = data.get("id") or data.get("recording_id")
        if not rec_id:
            raise RuntimeError("POST /recordings missing id")
        return str(rec_id)

    async def end_recording(self, recording_id: str) -> None:
        await self.ensure_token()
        response = await self._client.post(
            f"{self._api}/recordings/{recording_id}/end",
            headers=self._auth_headers(),
        )
        response.raise_for_status()

    async def request_segment_upload(
        self,
        recording_id: str,
        *,
        seq: int,
        start_ts: str,
        end_ts: str,
        duration_seconds: float,
        file_extension: str = "mp4",
    ) -> tuple[str, str]:
        """Returns (segment_id, upload_url)."""
        await self.ensure_token()
        body = {
            "seq": seq,
            "kind": "archive",
            "fmt": "mp4",
            "start_ts": start_ts,
            "end_ts": end_ts,
            "duration_seconds": duration_seconds,
            "codec": "h264",
            "width": 640,
            "height": 480,
            "fps": 25.0,
            "file_extension": file_extension,
        }
        response = await self._client.post(
            f"{self._api}/recordings/{recording_id}/segments",
            json=body,
            headers={**self._auth_headers(), "Content-Type": "application/json"},
        )
        response.raise_for_status()
        data = response.json()
        segment_id = data.get("id") or (data.get("segment") or {}).get("id")
        upload = data.get("upload") or {}
        upload_url = upload.get("upload_url") or data.get("upload_url")
        if not segment_id or not upload_url:
            raise RuntimeError("Segment response missing id or upload_url")
        return str(segment_id), str(upload_url)

    async def confirm_segment(self, segment_id: str) -> None:
        await self.ensure_token()
        response = await self._client.post(
            f"{self._api}/recordings/segments/{segment_id}/confirm",
            headers=self._auth_headers(),
        )
        response.raise_for_status()

    async def put_presigned(self, upload_url: str, file_path: Path, *, content_type: str) -> None:
        data = file_path.read_bytes()
        response = await self._client.put(
            upload_url,
            content=data,
            headers={"Content-Type": content_type},
        )
        response.raise_for_status()

    async def post_physiological(
        self,
        patient_id: str,
        metrics: dict[str, Any],
        *,
        device_id: str = "nilo-node",
        units: dict[str, str] | None = None,
        timestamp: str | None = None,
    ) -> None:
        await self.ensure_token()
        body = {
            "patient_id": patient_id,
            "timestamp": timestamp or _utc_now_iso(),
            "device_id": device_id,
            "metrics": metrics,
            "units": units or {},
        }
        response = await self._client.post(
            f"{self._api}/physiological",
            json=body,
            headers={**self._auth_headers(), "Content-Type": "application/json"},
        )
        response.raise_for_status()

    async def upload_file_via_presigned(
        self,
        upload_url: str,
        file_path: Path,
        *,
        content_type: str = "application/octet-stream",
    ) -> None:
        await self.put_presigned(upload_url, file_path, content_type=content_type)

    async def get_recording(self, recording_id: str) -> dict[str, Any]:
        await self.ensure_token()
        response = await self._client.get(
            f"{self._api}/recordings/{recording_id}",
            headers=self._auth_headers(),
        )
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else {"raw": data}

    async def list_physiological(
        self,
        patient_id: str,
        *,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        await self.ensure_token()
        response = await self._client.get(
            f"{self._api}/physiological",
            params={"patient_id": patient_id, "limit": limit},
            headers=self._auth_headers(),
        )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return data.get("items") or data.get("results") or []
        return []

    async def delete_recording(self, recording_id: str) -> bool:
        """Best-effort cleanup; returns True if DELETE succeeded."""
        await self.ensure_token()
        response = await self._client.delete(
            f"{self._api}/recordings/{recording_id}",
            headers=self._auth_headers(),
        )
        if response.status_code in (200, 204):
            return True
        if response.status_code in (404, 405, 501):
            return False
        response.raise_for_status()
        return True

    def _base_url_usable(self) -> bool:
        base = (self._config.backend.base_url or "").strip()
        return bool(base) and "example" not in base.lower()

    def configured(self) -> bool:
        if not self._config.backend.enabled:
            return False
        if not self._config.backend.ingestion.enabled:
            return False
        return self._base_url_usable()

    def available_for_probe(self) -> bool:
        """Probe may hit backend API before ingestion.enabled is flipped on."""
        return self._config.backend.enabled and self._base_url_usable()
