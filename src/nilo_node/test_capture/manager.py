"""Short-lived capture test sessions for the setup portal."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from nilo_node.bluetooth.manager import BluetoothManager
from nilo_node.camera.manager import CameraManager
from nilo_node.cardmed.service import CardmedService
from nilo_node.config.models import AppConfig
from nilo_node.mqtt.service import MqttService
from nilo_node.network.wifi_manager import WifiApManager

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from nilo_node.ingestion.export_orchestrator import ExportOrchestrator

SessionPhase = Literal["idle", "running", "finished", "stopped"]


class TestCaptureManager:
    def __init__(
        self,
        config: AppConfig,
        node_id: str,
        *,
        camera: CameraManager,
        bluetooth: BluetoothManager,
        wifi: WifiApManager,
        cardmed: CardmedService,
        mqtt: MqttService | None,
        export_orchestrator: ExportOrchestrator | None = None,
        storage_base: Path | None = None,
    ) -> None:
        self._config = config
        self._node_id = node_id
        self._camera = camera
        self._bluetooth = bluetooth
        self._wifi = wifi
        self._cardmed = cardmed
        self._mqtt = mqtt
        self._export = export_orchestrator
        self._storage_base = storage_base or Path(self._config.storage.base_path)
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._phase: SessionPhase = "idle"
        self._session_id = ""
        self._duration_sec = 60
        self._remaining_sec = 0
        self._started_at: datetime | None = None
        self._devices: list[dict[str, Any]] = []
        self._feeds: dict[str, list[dict[str, Any]]] = {}
        self._last_error: str | None = None

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _ts(self) -> str:
        return self._now().strftime("%H:%M:%S")

    async def build_device_list(self) -> list[dict[str, Any]]:
        devices: list[dict[str, Any]] = []

        cam = self._camera.get_status()
        model = self._camera.get_model_state()
        cam_state = cam.connection_state.value if hasattr(cam.connection_state, "value") else str(cam.connection_state)
        devices.append(
            {
                "id": "camera_oak",
                "kind": "camera",
                "label": "Cámara OAK",
                "connected": cam_state == "connected",
                "detail": cam_state,
                "extra": {
                    "pose_backend": model.get("backend") or self._config.camera.pose_backend,
                    "model_ready": bool(model.get("inference_ready")),
                },
            }
        )

        mqtt_status = self._mqtt.get_status() if self._mqtt else None
        mqtt_detail = (
            f"{self._config.mqtt.broker_host}:{self._config.mqtt.broker_port}"
            if self._config.mqtt.enabled
            else "MQTT deshabilitado"
        )
        devices.append(
            {
                "id": "mqtt_broker",
                "kind": "mqtt",
                "label": "Broker MQTT",
                "connected": bool(mqtt_status and mqtt_status.connected),
                "detail": mqtt_detail,
                "extra": {"mock": bool(mqtt_status and mqtt_status.mock)},
            }
        )

        bt = self._bluetooth.get_status()
        mics = bt.mics or []
        if not mics:
            devices.append(
                {
                    "id": "audio_none",
                    "kind": "audio",
                    "label": "Audio BT",
                    "connected": False,
                    "detail": "Sin micrófonos emparejados",
                    "extra": {},
                }
            )
        else:
            for mic in mics:
                devices.append(
                    {
                        "id": f"audio_{mic.mac_address}",
                        "kind": "audio",
                        "label": mic.label or mic.device_name or mic.mac_address,
                        "connected": bool(mic.connected),
                        "detail": "Grabando" if mic.recording_active else ("Conectado" if mic.connected else "Desconectado"),
                        "extra": {
                            "mac_address": mic.mac_address,
                            "recording_active": mic.recording_active,
                            "record_enabled": mic.record_enabled,
                        },
                    }
                )

        registered = {d.device_id: d for d in self._cardmed.get_status().devices}
        ap_clients = self._wifi.list_ap_clients()
        cardmed_wifi = [c for c in ap_clients if c.get("is_cardmed")]
        if not cardmed_wifi and not registered:
            devices.append(
                {
                    "id": "cardmed_none",
                    "kind": "cardmed",
                    "label": "CardMed",
                    "connected": False,
                    "detail": "Sin dispositivos en la red AP",
                    "extra": {},
                }
            )
        else:
            seen: set[str] = set()
            for client in cardmed_wifi:
                mac = str(client.get("mac_address") or "")
                seen.add(mac)
                reg = next(
                    (r for r in registered.values() if r.mac_address == mac),
                    None,
                )
                devices.append(
                    {
                        "id": f"cardmed_{mac or client.get('ip_address')}",
                        "kind": "cardmed",
                        "label": client.get("hostname") or reg.device_name if reg else "CardMed",
                        "connected": True,
                        "detail": client.get("ip_address") or mac,
                        "extra": {
                            "registered": reg is not None,
                            "online": bool(reg and reg.online) if reg else True,
                        },
                    }
                )
            for reg in registered.values():
                if reg.mac_address in seen:
                    continue
                devices.append(
                    {
                        "id": f"cardmed_{reg.device_id}",
                        "kind": "cardmed",
                        "label": reg.device_name or reg.device_id,
                        "connected": reg.online,
                        "detail": "Registrado" if reg.online else "Sin actividad reciente",
                        "extra": {"registered": True, "online": reg.online},
                    }
                )

        return devices

    def _status_payload(self, devices: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        return {
            "phase": self._phase,
            "session_id": self._session_id,
            "duration_sec": self._duration_sec,
            "remaining_sec": self._remaining_sec,
            "started_at": self._started_at.isoformat() if self._started_at else None,
            "devices": devices if devices is not None else self._devices,
            "feeds": self._feeds,
            "last_error": self._last_error,
        }

    async def get_status(self) -> dict[str, Any]:
        async with self._lock:
            devices = self._devices
        if not devices:
            devices = await self.build_device_list()
        async with self._lock:
            return self._status_payload(devices)

    async def start(self, session_id: str, duration_sec: int) -> dict[str, Any]:
        async with self._lock:
            if self._phase == "running":
                raise RuntimeError("Ya hay una prueba en curso")
            self._session_id = session_id.strip() or f"test-{self._now().strftime('%Y%m%d-%H%M%S')}"
            self._duration_sec = max(5, min(int(duration_sec), 3600))
            self._remaining_sec = self._duration_sec
            self._started_at = self._now()
            self._phase = "running"
            self._last_error = None
            self._devices = await self.build_device_list()
            self._feeds = {"session": [], **{d["id"]: [] for d in self._devices}}
            if self._task and not self._task.done():
                self._task.cancel()
            self._task = asyncio.create_task(self._run_loop())
            return self._status_payload(self._devices)

    async def stop(self) -> dict[str, Any]:
        async with self._lock:
            if self._task and not self._task.done():
                self._task.cancel()
            if self._phase == "running":
                self._phase = "stopped"
                self._remaining_sec = 0
            self._append("session", "Prueba detenida manualmente")
            return self._status_payload(self._devices)

    def _append(self, device_id: str, message: str, *, metrics: dict[str, Any] | None = None) -> None:
        entry = {"at": self._ts(), "message": message}
        if metrics:
            entry["metrics"] = metrics
        bucket = self._feeds.setdefault(device_id, [])
        bucket.append(entry)
        if len(bucket) > 120:
            del bucket[:-120]

    async def _sample_devices(self) -> None:
        devices = await self.build_device_list()
        self._devices = devices
        for device in devices:
            dev_id = device["id"]
            kind = device["kind"]
            if kind == "camera":
                landmarks = 0
                if device.get("connected") and device.get("extra", {}).get("model_ready"):
                    try:
                        result = await self._camera.test_pose()
                        landmarks = int(result.get("landmarks_detected") or 0)
                    except Exception as exc:
                        self._append(dev_id, f"Error pose: {exc}")
                        continue
                self._append(
                    dev_id,
                    f"Frame pose — {landmarks} landmarks visibles",
                    metrics={"landmarks_detected": landmarks},
                )
            elif kind == "audio":
                active = device.get("extra", {}).get("recording_active")
                self._append(
                    dev_id,
                    "Grabación activa" if active else "Canal inactivo",
                    metrics={"recording": bool(active)},
                )
            elif kind == "cardmed":
                self._append(
                    dev_id,
                    "Datos registrados — vitales/foto pendiente de volcado",
                    metrics={"events": 1, "connected": device.get("connected")},
                )
            elif kind == "mqtt":
                self._append(
                    dev_id,
                    "Broker conectado" if device.get("connected") else "Sin conexión al broker",
                    metrics={"connected": device.get("connected")},
                )

    async def _run_loop(self) -> None:
        try:
            self._append("session", f"Inicio sesión {self._session_id} ({self._duration_sec}s)")
            while self._remaining_sec > 0:
                await self._sample_devices()
                await asyncio.sleep(1)
                async with self._lock:
                    if self._phase != "running":
                        break
                    self._remaining_sec -= 1
            async with self._lock:
                if self._phase == "running":
                    self._phase = "finished"
                    self._remaining_sec = 0
                    self._append("session", "Prueba finalizada")
            await self._finalize_test_export()
        except asyncio.CancelledError:
            async with self._lock:
                if self._phase == "running":
                    self._phase = "stopped"
            raise
        except Exception as exc:
            logger.exception("Test capture loop failed")
            async with self._lock:
                self._phase = "stopped"
                self._last_error = str(exc)
                self._append("session", f"Error: {exc}")

    async def _finalize_test_export(self) -> None:
        session_id = self._session_id or "test-unknown"
        session_dir = self._storage_base / "test-sessions" / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        summary = {
            "session_id": session_id,
            "finished_at": self._now().isoformat(),
            "devices": self._devices,
            "feeds_tail": {k: v[-5:] for k, v in self._feeds.items()},
        }
        (session_dir / "session_summary.json").write_text(
            json.dumps(summary, indent=2, default=str),
            encoding="utf-8",
        )
        if self._export is None:
            self._append("session", "Volcado: carpeta local test-sessions (orquestador no disponible)")
            return
        try:
            result = await self._export.export_test_session_dir(session_dir)
            ok_targets = [k for k, v in result.get("targets", {}).items() if v.get("ok")]
            if ok_targets:
                self._append(
                    "session",
                    f"Volcado completado → {', '.join(ok_targets)}",
                    metrics={"export": result},
                )
            else:
                self._append(
                    "session",
                    "Volcado configurado — revisa destinos en Monitorización o activa backend.ingestion",
                    metrics={"export": result},
                )
        except Exception as exc:
            logger.warning("Test session export failed: %s", exc)
            self._append("session", f"Error en volcado: {exc}")

    @staticmethod
    async def check_backend_ingestion(
        *,
        base_url: str,
        node_id: str,
        email: str | None = None,
        password: str | None = None,
    ) -> dict[str, Any]:
        base = base_url.rstrip("/")
        if base.endswith("/api/v1"):
            api = base
        else:
            api = f"{base}/api/v1"

        user = email or os.environ.get("NILO_EMAIL", "clinician@niloai.net")
        pwd = password or os.environ.get("NILO_PASSWORD", "clinician")

        logger.info(
            "Backend ingestion check: api=%s node_id=%s user=%s",
            api,
            node_id,
            user,
        )

        try:
            client_ctx = httpx.AsyncClient(timeout=httpx.Timeout(15.0), follow_redirects=True)
        except Exception as exc:
            logger.warning("Backend check client init failed: %s", exc)
            return {"ok": False, "step": "client", "error": str(exc), "api_base": api}

        async with client_ctx as client:
            try:
                login = await client.post(
                    f"{api}/auth/login",
                    data={"username": user, "password": pwd},
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            except httpx.HTTPError as exc:
                logger.warning("Backend login request failed (%s): %s", api, exc)
                return {
                    "ok": False,
                    "step": "login",
                    "error": f"No se pudo conectar a {api}: {exc}",
                    "api_base": api,
                }
            if login.status_code != 200:
                logger.warning(
                    "Backend login HTTP %s: %s",
                    login.status_code,
                    login.text[:200],
                )
                return {
                    "ok": False,
                    "step": "login",
                    "status_code": login.status_code,
                    "error": login.text[:500],
                    "api_base": api,
                }
            token = login.json().get("access_token")
            if not token:
                return {"ok": False, "step": "login", "error": "Sin access_token", "api_base": api}

            try:
                patients = await client.get(
                    f"{api}/patients",
                    params={"node_id": node_id, "active_only": "true"},
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.HTTPError as exc:
                logger.warning("Backend patients request failed: %s", exc)
                return {
                    "ok": False,
                    "step": "patients",
                    "error": str(exc),
                    "api_base": api,
                }
            if patients.status_code != 200:
                logger.warning(
                    "Backend patients HTTP %s: %s",
                    patients.status_code,
                    patients.text[:200],
                )
                return {
                    "ok": False,
                    "step": "patients",
                    "status_code": patients.status_code,
                    "error": patients.text[:500],
                    "api_base": api,
                }
            rows = patients.json()
            if isinstance(rows, dict):
                rows = rows.get("items") or rows.get("patients") or []
            count = len(rows) if isinstance(rows, list) else 0
            patient_id = rows[0].get("id") if count == 1 and isinstance(rows[0], dict) else None
            if count == 0:
                return {
                    "ok": False,
                    "step": "patients",
                    "error": "Ningún paciente activo asignado a este nodo",
                    "api_base": api,
                    "patient_count": 0,
                }
            if count > 1:
                return {
                    "ok": False,
                    "step": "patients",
                    "error": f"Varios pacientes ({count}) asignados al nodo — revisa configuración",
                    "api_base": api,
                    "patient_count": count,
                }
            result = {
                "ok": True,
                "api_base": api,
                "patient_id": patient_id,
                "patient_count": count,
                "detail": "Backend operativo — login y paciente asignado OK",
            }
            logger.info("Backend ingestion check OK: patient_id=%s api=%s", patient_id, api)
            return result
