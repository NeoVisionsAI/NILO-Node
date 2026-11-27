"""HTTP client for CardMed API (external OCR service)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import httpx

from nilo_node.cardmed.binding_store import CardmedBinding
from nilo_node.config.models import CardmedConfig

logger = logging.getLogger(__name__)


class CardmedApiError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class CardmedPlatformClient:
    def __init__(self, config: CardmedConfig) -> None:
        self._config = config
        self._access_token: str | None = None
        self._client: httpx.AsyncClient | None = None

    def configured(self) -> bool:
        base = (self._config.api_base or "").strip().rstrip("/")
        return bool(base)

    def _base(self) -> str:
        return (self._config.api_base or "").strip().rstrip("/")

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._config.request_timeout_sec),
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def health(self) -> dict[str, Any]:
        client = await self._get_client()
        response = await client.get(f"{self._base()}/health")
        response.raise_for_status()
        return response.json()

    async def login(self, *, force: bool = False) -> str:
        if self._access_token and not force:
            return self._access_token
        user = self._config.login_username.strip()
        password = self._config.login_password
        if not user or not password:
            raise CardmedApiError("CardMed login no configurado (CARDMED_LOGIN_USER/PASSWORD)")
        client = await self._get_client()
        response = await client.post(
            f"{self._base()}/auth/login",
            json={"username": user, "password": password},
        )
        if response.status_code != 200:
            raise CardmedApiError(
                f"CardMed login HTTP {response.status_code}",
                status_code=response.status_code,
            )
        token = response.json().get("access_token")
        if not token:
            raise CardmedApiError("CardMed login sin access_token")
        self._access_token = token
        logger.info("CardMed JWT obtenido (usuario=%s)", user)
        return token

    def _auth_headers(self) -> dict[str, str]:
        if not self._access_token:
            raise CardmedApiError("No autenticado — llama login() primero")
        return {"Authorization": f"Bearer {self._access_token}"}

    async def get_public_configuration(self, public_id: str) -> dict[str, Any]:
        client = await self._get_client()
        response = await client.get(f"{self._base()}/configurations/public/{public_id}")
        if response.status_code == 404:
            raise CardmedApiError("Configuración no encontrada (404)", status_code=404)
        response.raise_for_status()
        return response.json()

    async def _request_authed(
        self,
        method: str,
        path: str,
        *,
        retry_on_401: bool = True,
        **kwargs: Any,
    ) -> httpx.Response:
        await self.login()
        client = await self._get_client()
        url = f"{self._base()}{path}"
        response = await client.request(method, url, headers=self._auth_headers(), **kwargs)
        if response.status_code == 401 and retry_on_401:
            self._access_token = None
            await self.login(force=True)
            response = await client.request(method, url, headers=self._auth_headers(), **kwargs)
        return response

    async def process_image(
        self,
        binding: CardmedBinding,
        *,
        file_bytes: bytes,
        filename: str,
        content_type: str,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "config_id": binding.process_config_id(),
        }
        if binding.device_number is not None and binding.device_token:
            data["device_number"] = str(binding.device_number)
            data["device_token"] = binding.device_token

        files = {"file": (filename, file_bytes, content_type)}
        response = await self._request_authed(
            "POST",
            "/cardmed/process",
            files=files,
            data=data,
        )
        if response.status_code == 403:
            raise CardmedApiError("Dispositivo no autorizado (403) — nuevo QR cardmed:dev:", status_code=403)
        if response.status_code == 404:
            raise CardmedApiError("Config borrada en CardMed (404)", status_code=404)
        if response.status_code == 400:
            raise CardmedApiError(f"Petición inválida: {response.text[:300]}", status_code=400)
        if response.status_code >= 500:
            raise CardmedApiError(f"CardMed error servidor {response.status_code}", status_code=response.status_code)
        response.raise_for_status()
        return response.json()

    async def track_device_adoption(
        self,
        public_id: str,
        *,
        device_id: str,
        device_label: str,
    ) -> None:
        """Opcional §6.5 — sin JWT."""
        client = await self._get_client()
        try:
            response = await client.post(
                f"{self._base()}/configurations/public/{public_id}/devices",
                json={"device_id": device_id, "device_label": device_label},
            )
            if response.status_code < 400:
                logger.debug("CardMed adoption metric OK public_id=%s", public_id)
        except Exception as exc:
            logger.debug("CardMed adoption metric skipped: %s", exc)