"""HTTP ingest client for NILO datalake on NAS (/v1/health, batches, objects)."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_CONNECT_TIMEOUT = 5.0
_DEFAULT_READ_TIMEOUT = 1800.0


class DatalakeClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        upload_timeout: float = _DEFAULT_READ_TIMEOUT,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self._upload_timeout = upload_timeout

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    async def health(self) -> dict[str, Any]:
        timeout = httpx.Timeout(_DEFAULT_CONNECT_TIMEOUT, read=15.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.get(f"{self.base}/v1/health")
            body: Any
            try:
                body = response.json()
            except ValueError:
                body = response.text[:500]
            return {
                "ok": 200 <= response.status_code < 300,
                "status_code": response.status_code,
                "url": f"{self.base}/v1/health",
                "body": body,
            }

    async def status(self) -> dict[str, Any]:
        timeout = httpx.Timeout(_DEFAULT_CONNECT_TIMEOUT, read=15.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.get(
                f"{self.base}/v1/status",
                headers=self._auth_headers(),
            )
            body: Any
            try:
                body = response.json()
            except ValueError:
                body = response.text[:500]
            return {
                "ok": 200 <= response.status_code < 300,
                "status_code": response.status_code,
                "url": f"{self.base}/v1/status",
                "body": body,
            }

    async def open_batch(self, *, site_id: str, source: str) -> dict[str, Any]:
        timeout = httpx.Timeout(_DEFAULT_CONNECT_TIMEOUT, read=30.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.post(
                f"{self.base}/v1/batches",
                headers={**self._auth_headers(), "Content-Type": "application/json"},
                json={"site_id": site_id, "source": source},
            )
            body: Any
            try:
                body = response.json()
            except ValueError:
                body = response.text[:500]
            batch_id = body.get("batch_id") if isinstance(body, dict) else None
            return {
                "ok": 200 <= response.status_code < 300,
                "status_code": response.status_code,
                "url": f"{self.base}/v1/batches",
                "body": body,
                "batch_id": batch_id,
            }

    @staticmethod
    def sha256_path(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    async def upload_mp4(
        self,
        *,
        batch_id: str,
        mp4_path: Path,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        mp4_path = mp4_path.resolve()
        if not mp4_path.is_file():
            raise FileNotFoundError(str(mp4_path))
        digest = self.sha256_path(mp4_path)
        logical = f"video/{mp4_path.name}"
        session_id = session_id or mp4_path.stem
        size = mp4_path.stat().st_size
        headers = {
            **self._auth_headers(),
            "X-Checksum-Sha256": digest,
            "X-Kind": "video",
            "X-Session-Id": session_id,
            "Content-Type": "video/mp4",
            "Content-Length": str(size),
        }
        timeout = httpx.Timeout(_DEFAULT_CONNECT_TIMEOUT, read=self._upload_timeout, write=self._upload_timeout)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            with mp4_path.open("rb") as body:
                response = await client.put(
                    f"{self.base}/v1/batches/{batch_id}/objects",
                    params={"logical_path": logical},
                    content=body,
                    headers=headers,
                )
            payload: Any
            try:
                payload = response.json()
            except ValueError:
                payload = response.text[:500]
            return {
                "ok": 200 <= response.status_code < 300,
                "status_code": response.status_code,
                "logical_path": logical,
                "sha256": digest,
                "bytes": size,
                "body": payload,
            }

    async def commit_batch(self, batch_id: str) -> dict[str, Any]:
        timeout = httpx.Timeout(_DEFAULT_CONNECT_TIMEOUT, read=60.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.post(
                f"{self.base}/v1/batches/{batch_id}/commit",
                headers=self._auth_headers(),
            )
            body: Any
            try:
                body = response.json()
            except ValueError:
                body = response.text[:500]
            return {
                "ok": 200 <= response.status_code < 300,
                "status_code": response.status_code,
                "body": body,
            }

    async def upload_mp4_full(
        self,
        mp4_path: Path,
        *,
        site_id: str,
        source: str = "server-video-dump",
        session_id: str | None = None,
        commit: bool = True,
    ) -> dict[str, Any]:
        opened = await self.open_batch(site_id=site_id, source=source)
        if not opened.get("ok") or not opened.get("batch_id"):
            return {"ok": False, "step": "open_batch", **opened}
        batch_id = str(opened["batch_id"])
        uploaded = await self.upload_mp4(
            batch_id=batch_id,
            mp4_path=mp4_path,
            session_id=session_id,
        )
        if not uploaded.get("ok"):
            return {"ok": False, "step": "upload", "batch_id": batch_id, **uploaded}
        result: dict[str, Any] = {
            "ok": True,
            "batch_id": batch_id,
            "upload": uploaded,
        }
        if commit:
            committed = await self.commit_batch(batch_id)
            result["commit"] = committed
            result["ok"] = committed.get("ok", False)
        return result