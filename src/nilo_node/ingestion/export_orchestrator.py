"""Route finalized chunks / test artifacts to backend (ingestion) or NAS per portal settings."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from pathlib import Path
from typing import Any, Literal

from ulid import ULID

from nilo_node.config.models import AppConfig
from nilo_node.config.runtime_store import RuntimeSettingsStore
from nilo_node.ingestion.chunk_sync import sync_chunk_to_backend_ingestion
from nilo_node.ingestion.client import NiloIngestionClient
from nilo_node.ingestion.datalake_client import DatalakeClient
from nilo_node.ingestion.datalake_discovery import scan_datalake_hosts
from nilo_node.ingestion.probe import build_synthetic_probe_session
from nilo_node.monitoring.models import ChunkRecord
from nilo_node.storage.paths import StoragePaths
from nilo_node.storage.replication.nas_target import NasMirrorTarget

logger = logging.getLogger(__name__)

Destination = Literal["local", "backend", "nas", "ethernet"]

_VIDEO_EXPORT_KEYS = ("rgb_video", "tof_video")


class ExportOrchestrator:
    def __init__(
        self,
        config: AppConfig,
        node_id: str,
        settings_store: RuntimeSettingsStore,
        paths: StoragePaths,
        ingestion: NiloIngestionClient,
    ) -> None:
        self._config = config
        self._node_id = node_id
        self._settings = settings_store
        self._paths = paths
        self._ingestion = ingestion

    @staticmethod
    def _normalize_destination(raw: str) -> Destination | None:
        dest = raw.lower().strip()
        if dest == "server":
            dest = "backend"
        if dest in ("backend", "nas", "ethernet", "local"):
            return dest  # type: ignore[return-value]
        return None

    def datalake_settings(self) -> dict[str, Any]:
        monitoring = self._settings.load().monitoring or {}
        raw = monitoring.get("datalake") or {}
        return dict(raw) if isinstance(raw, dict) else {}

    def datalake_client(self) -> DatalakeClient | None:
        dl = self.datalake_settings()
        url = (dl.get("url") or "").strip()
        key = (dl.get("api_key") or "").strip()
        if not url or not key:
            return None
        return DatalakeClient(url, key, upload_timeout=float(dl.get("upload_timeout", 1800)))

    def video_export_to_nas(self) -> bool:
        monitoring = self._settings.load().monitoring or {}
        data_export: dict[str, Any] = monitoring.get("data_export") or {}
        for key in _VIDEO_EXPORT_KEYS:
            entry = data_export.get(key) if isinstance(data_export.get(key), dict) else {}
            dest = self._normalize_destination(str((entry or {}).get("destination") or "local"))
            if dest == "nas":
                return True
        return False

    def datalake_configured(self) -> bool:
        dl = self.datalake_settings()
        return bool((dl.get("url") or "").strip() and (dl.get("api_key") or "").strip())

    async def datalake_connectivity_check(
        self,
        *,
        create_test_batch: bool = True,
        url: str | None = None,
        api_key: str | None = None,
        site_id: str | None = None,
    ) -> dict[str, Any]:
        dl = self.datalake_settings()
        base = (url or dl.get("url") or "").strip()
        key = (api_key or dl.get("api_key") or "").strip()
        site = (site_id or dl.get("site_id") or "hospital-a").strip()
        if not base:
            return {"ok": False, "error": "URL del datalake vacía"}
        client = DatalakeClient(base, key) if key else None
        report: dict[str, Any] = {
            "ok": False,
            "url": base.rstrip("/"),
            "site_id": site,
            "steps": {},
        }
        health = await DatalakeClient(base, key or "unused").health()
        report["steps"]["health"] = health
        if not health.get("ok"):
            report["error"] = f"Health falló: HTTP {health.get('status_code')}"
            return report
        if not client:
            report["error"] = "API key vacía — no se puede probar /v1/status"
            report["ok"] = True
            report["partial"] = True
            return report
        status = await client.status()
        report["steps"]["status"] = status
        if not status.get("ok"):
            report["error"] = f"Status falló: HTTP {status.get('status_code')}"
            return report
        if create_test_batch:
            batch = await client.open_batch(site_id=site, source="server-connectivity-test")
            report["steps"]["open_batch"] = batch
            if not batch.get("ok"):
                report["error"] = "POST /v1/batches falló"
                return report
        report["ok"] = True
        return report

    async def datalake_scan(self, *, subnet: str | None = None) -> dict[str, Any]:
        dl = self.datalake_settings()
        return await scan_datalake_hosts(
            seed_url=(dl.get("url") or "").strip() or None,
            extra_hosts=dl.get("scan_hosts") if isinstance(dl.get("scan_hosts"), list) else None,
            subnet=subnet or dl.get("scan_subnet"),
        )

    async def datalake_upload_probe(self, session_dir: Path | None = None) -> dict[str, Any]:
        client = self.datalake_client()
        if client is None:
            return {"ok": False, "error": "Configura URL y API key del datalake"}
        dl = self.datalake_settings()
        site = (dl.get("site_id") or "hospital-a").strip()
        mp4: Path | None = None
        if session_dir and session_dir.is_dir():
            for candidate in session_dir.rglob("*.mp4"):
                mp4 = candidate
                break
        if mp4 is None:
            probe_id = str(ULID()).lower()
            session_dir = self._paths.base / "export-probes" / f"datalake-{probe_id}"
            build_synthetic_probe_session(session_dir, probe_id=probe_id, duration_sec=5, node_id=self._node_id)
            mp4 = session_dir / "sources" / "rgb" / "probe_segment.mp4"
        session_id = f"nilo-probe-{ULID()}"
        result = await client.upload_mp4_full(
            mp4,
            site_id=site,
            source="server-video-dump",
            session_id=session_id,
            commit=True,
        )
        result["mp4"] = str(mp4)
        return result

    def destinations_from_settings(self) -> set[Destination]:
        monitoring = self._settings.load().monitoring or {}
        data_export: dict[str, Any] = monitoring.get("data_export") or {}
        found: set[Destination] = set()
        for key, entry in data_export.items():
            if key.startswith("_") or not isinstance(entry, dict):
                continue
            norm = self._normalize_destination(str(entry.get("destination") or "local"))
            if norm and norm != "local":
                found.add(norm)
        if self._config.replication.targets.backend.enabled:
            found.add("backend")
        if self._config.replication.targets.nas.enabled:
            found.add("nas")
        found.discard("local")
        return found

    def capabilities(self) -> dict[str, Any]:
        nas_cfg = self._config.replication.targets.nas
        nas_mount = Path(nas_cfg.mount_path)
        return {
            "destinations_supported": ["local", "backend", "nas", "ethernet"],
            "ingestion_client_ready": self._ingestion.configured(),
            "backend_base_url": self._config.backend.base_url,
            "ingestion_enabled": self._config.backend.ingestion.enabled,
            "nas": {
                "enabled_in_yaml": nas_cfg.enabled,
                "mount_path": nas_cfg.mount_path,
                "mount_exists": nas_mount.exists(),
                "relative_path": nas_cfg.relative_path,
                "datalake_configured": self.datalake_configured(),
                "video_to_nas": self.video_export_to_nas(),
                "mode": "datalake_http"
                if self.datalake_configured() and self.video_export_to_nas()
                else "mount_copy",
            },
            "datalake": {
                "configured": self.datalake_configured(),
                "url": (self.datalake_settings().get("url") or "").strip() or None,
                "site_id": (self.datalake_settings().get("site_id") or "").strip() or None,
                "has_api_key": bool((self.datalake_settings().get("api_key") or "").strip()),
            },
            "active_destinations": sorted(self.destinations_from_settings()),
            "ethernet_export": "stub — selección guardada; transferencia directa pendiente",
            "export_async": "Los chunks encolan volcado NAS/backend — no bloquean captura",
        }

    async def verify_destinations(self) -> dict[str, Any]:
        dests = self.destinations_from_settings()
        report: dict[str, Any] = {"destinations": sorted(dests), "checks": {}}
        if "backend" in dests:
            if not self._ingestion.configured():
                report["checks"]["backend"] = {
                    "ok": False,
                    "detail": "backend.ingestion.enabled y base_url real requeridos",
                }
            else:
                try:
                    await self._ingestion.login()
                    patient_id = await self._ingestion.resolve_patient_id()
                    report["checks"]["backend"] = {"ok": True, "patient_id": patient_id}
                except Exception as exc:
                    report["checks"]["backend"] = {"ok": False, "error": str(exc)}
        if "nas" in dests:
            if self.datalake_configured() and self.video_export_to_nas():
                conn = await self.datalake_connectivity_check(create_test_batch=False)
                report["checks"]["nas"] = {
                    "ok": conn.get("ok"),
                    "mode": "datalake_http",
                    "detail": conn.get("error") or "Datalake /v1/health OK",
                    "steps": conn.get("steps"),
                }
            else:
                mount = Path(self._config.replication.targets.nas.mount_path)
                ok = mount.exists()
                report["checks"]["nas"] = {
                    "ok": ok,
                    "mode": "mount_copy",
                    "mount_path": str(mount),
                    "detail": "Montaje accesible" if ok else "Montaje NAS no encontrado — monta /mnt/nilo-nas",
                }
        if "ethernet" in dests:
            report["checks"]["ethernet"] = {"ok": False, "detail": "Volcado Ethernet aún no implementado"}
        report["ok"] = all(c.get("ok") for c in report["checks"].values()) if report["checks"] else True
        return report

    async def on_chunk_finalized(self, chunk: ChunkRecord, chunk_path: Path) -> None:
        """Legacy synchronous path — prefer ExportQueueService.enqueue_chunk."""
        dests = self.destinations_from_settings()
        if not dests:
            return
        tasks = []
        if "nas" in dests:
            tasks.append(self.execute_destination("nas", chunk, chunk_path))
        if "backend" in dests:
            tasks.append(self.execute_destination("backend", chunk, chunk_path))
        if tasks:
            await asyncio.gather(*tasks)
        if "ethernet" in dests:
            logger.info(
                "Ethernet export selected for chunk %s — stub (config guardada en portal)",
                chunk.chunk_id,
            )

    async def execute_destination(
        self,
        destination: str,
        chunk: ChunkRecord,
        chunk_path: Path,
    ) -> None:
        if destination == "nas":
            await self._mirror_to_nas(chunk, chunk_path)
        elif destination == "backend":
            await self._push_to_backend(chunk, chunk_path)
        else:
            raise ValueError(f"Unknown export destination: {destination}")

    async def _mirror_to_nas(self, chunk: ChunkRecord, chunk_path: Path) -> None:
        import asyncio

        client = self.datalake_client()
        if client is not None and self.video_export_to_nas():
            mp4_files = sorted(chunk_path.rglob("*.mp4"))
            if not mp4_files:
                logger.warning("NAS datalake: sin MP4 en chunk=%s — omitido", chunk.chunk_id)
                return
            dl = self.datalake_settings()
            site = (dl.get("site_id") or "hospital-a").strip()
            source = f"nilo-node-{chunk.chunk_id}"
            opened = await client.open_batch(site_id=site, source=source)
            if not opened.get("ok") or not opened.get("batch_id"):
                raise RuntimeError(f"Datalake open batch failed: {opened}")
            batch_id = str(opened["batch_id"])
            uploaded: list[str] = []
            for mp4 in mp4_files:
                up = await client.upload_mp4(
                    batch_id=batch_id,
                    mp4_path=mp4,
                    session_id=chunk.recording_run_id or chunk.chunk_id,
                )
                if not up.get("ok"):
                    raise RuntimeError(f"Datalake upload failed {mp4.name}: {up}")
                uploaded.append(mp4.name)
            commit = await client.commit_batch(batch_id)
            if not commit.get("ok"):
                raise RuntimeError(f"Datalake commit failed: {commit}")
            logger.info(
                "NAS datalake export chunk=%s batch=%s files=%s",
                chunk.chunk_id,
                batch_id,
                uploaded,
            )
            return

        nas_cfg = self._config.replication.targets.nas
        target = NasMirrorTarget(nas_cfg, self._paths)
        try:
            await asyncio.to_thread(target.replicate_sync, chunk, chunk_path)
        except Exception as exc:
            logger.warning("NAS export failed chunk=%s: %s", chunk.chunk_id, exc)
            raise

    async def _push_to_backend(self, chunk: ChunkRecord, chunk_path: Path) -> None:
        if not self._ingestion.configured():
            raise RuntimeError(
                "backend.ingestion disabled — datos en disco local; activar ingestión cuando el API esté listo"
            )
        try:
            await sync_chunk_to_backend_ingestion(self._ingestion, chunk, chunk_path)
        except Exception as exc:
            logger.warning("Backend ingestion export failed chunk=%s: %s", chunk.chunk_id, exc)
            raise

    async def export_test_session_dir(self, session_dir: Path) -> dict[str, Any]:
        """Copy or upload a test session folder according to portal export prefs."""
        session_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = session_dir / "export_manifest.json"
        dests = self.destinations_from_settings()
        results: dict[str, Any] = {"destinations": sorted(dests), "targets": {}}

        if "nas" in dests:
            nas_root = Path(self._config.replication.targets.nas.mount_path)
            rel = self._config.replication.targets.nas.relative_path
            dest = nas_root / rel / "test-sessions" / session_dir.name
            try:
                if not nas_root.exists():
                    raise FileNotFoundError(f"NAS mount missing: {nas_root}")
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(session_dir, dest)
                results["targets"]["nas"] = {"ok": True, "path": str(dest)}
            except Exception as exc:
                results["targets"]["nas"] = {"ok": False, "error": str(exc)}

        if "backend" in dests and self._ingestion.configured():
            summary = session_dir / "session_summary.json"
            if not summary.is_file():
                summary.write_text(json.dumps({"note": "test session stub"}, indent=2), encoding="utf-8")
            try:
                await self._ingestion.login()
                patient_id = await self._ingestion.resolve_patient_id()
                rec_id = await self._ingestion.create_recording(
                    patient_id,
                    device_id=f"test-{session_dir.name}",
                )
                await self._ingestion.end_recording(rec_id)
                results["targets"]["backend"] = {
                    "ok": True,
                    "recording_id": rec_id,
                    "patient_id": patient_id,
                    "detail": "Sesión test registrada en backend (archivos locales pendientes de segmentos reales)",
                }
            except Exception as exc:
                results["targets"]["backend"] = {"ok": False, "error": str(exc)}
        elif "backend" in dests:
            results["targets"]["backend"] = {
                "ok": False,
                "error": "backend.ingestion no activo — activar cuando el API esté en producción",
            }

        manifest_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
        return results

    async def run_export_probe(self, *, duration_sec: int = 20) -> dict[str, Any]:
        """Create ~duration_sec of synthetic data, push to configured targets, verify, cleanup."""
        duration_sec = max(5, min(int(duration_sec), 120))
        probe_id = str(ULID()).lower()
        session_dir = self._paths.base / "export-probes" / probe_id
        meta = build_synthetic_probe_session(
            session_dir,
            probe_id=probe_id,
            duration_sec=duration_sec,
            node_id=self._node_id,
        )
        dests = self.destinations_from_settings()
        report: dict[str, Any] = {
            "ok": True,
            "probe_id": probe_id,
            "duration_sec": duration_sec,
            "destinations": sorted(dests) if dests else ["local"],
            "meta": meta,
            "steps": {},
        }

        try:
            report["steps"]["local"] = self._probe_local(session_dir)
            if "nas" in dests:
                report["steps"]["nas"] = await self._probe_nas(session_dir, probe_id)
            if "backend" in dests:
                report["steps"]["backend"] = await self._probe_backend(session_dir, probe_id, duration_sec)
            if "ethernet" in dests:
                report["steps"]["ethernet"] = {
                    "ok": False,
                    "detail": "Volcado Ethernet no implementado — usa NAS o Servidor NILO",
                }
            if not dests:
                report["detail"] = "Solo destino local — datos sintéticos creados y verificados en disco"
        finally:
            report["steps"]["cleanup"] = self._probe_cleanup(session_dir, report.get("steps", {}))

        failures = [
            name
            for name, step in report["steps"].items()
            if name != "cleanup" and isinstance(step, dict) and step.get("ok") is False
        ]
        report["ok"] = len(failures) == 0
        if failures:
            report["failed_steps"] = failures
        return report

    def _probe_local(self, session_dir: Path) -> dict[str, Any]:
        required = [
            session_dir / "session_summary.json",
            session_dir / "physiology_samples.json",
            session_dir / "pose_landmarks.json",
            session_dir / "sources" / "rgb" / "probe_segment.mp4",
        ]
        missing = [str(p) for p in required if not p.is_file()]
        if missing:
            return {"ok": False, "error": f"Faltan ficheros locales: {missing}"}
        summary = json.loads((session_dir / "session_summary.json").read_text(encoding="utf-8"))
        return {
            "ok": True,
            "path": str(session_dir),
            "vitals_sample_count": summary.get("vitals_sample_count"),
            "pose_frame_count": summary.get("pose_frame_count"),
        }

    async def _probe_nas(self, session_dir: Path, probe_id: str) -> dict[str, Any]:
        if self.datalake_configured() and self.video_export_to_nas():
            mp4 = session_dir / "sources" / "rgb" / "probe_segment.mp4"
            if not mp4.is_file():
                return {"ok": False, "error": "No hay MP4 de prueba en sesión sintética"}
            try:
                result = await self.datalake_upload_probe(session_dir)
                return {
                    "ok": result.get("ok"),
                    "mode": "datalake_http",
                    "batch_id": result.get("batch_id"),
                    "mp4": str(mp4),
                    "detail": result,
                    "error": result.get("error") if not result.get("ok") else None,
                }
            except Exception as exc:
                return {"ok": False, "mode": "datalake_http", "error": str(exc)}

        nas_root = Path(self._config.replication.targets.nas.mount_path)
        rel = self._config.replication.targets.nas.relative_path
        dest = nas_root / rel / "export-probes" / probe_id
        if not nas_root.exists():
            return {"ok": False, "error": f"Montaje NAS no accesible: {nas_root}"}
        try:
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(session_dir, dest)
            marker = dest / "session_summary.json"
            if not marker.is_file():
                return {"ok": False, "error": "GET NAS: session_summary.json no encontrado tras copia"}
            data = json.loads(marker.read_text(encoding="utf-8"))
            if data.get("probe_id") != probe_id:
                return {"ok": False, "error": "GET NAS: probe_id no coincide"}
            shutil.rmtree(dest)
            return {"ok": True, "path": str(dest), "verified": True, "cleaned": True, "mode": "mount_copy"}
        except Exception as exc:
            if dest.exists():
                shutil.rmtree(dest, ignore_errors=True)
            return {"ok": False, "error": str(exc)}

    async def _probe_backend(
        self,
        session_dir: Path,
        probe_id: str,
        duration_sec: int,
    ) -> dict[str, Any]:
        if not self._ingestion.available_for_probe():
            return {
                "ok": False,
                "error": "backend.base_url no configurado — define URL real y backend.enabled",
            }
        recording_id: str | None = None
        patient_id: str | None = None
        posted_hr: list[int] = []
        try:
            await self._ingestion.login()
            patient_id = await self._ingestion.resolve_patient_id()
            recording_id = await self._ingestion.create_recording(
                patient_id,
                device_id=f"export-probe-{probe_id}",
            )
            vitals = json.loads(
                (session_dir / "physiology_samples.json").read_text(encoding="utf-8")
            )
            for row in vitals[: min(len(vitals), duration_sec)]:
                metrics = row.get("metrics") or {}
                posted_hr.append(int(metrics.get("heart_rate", 0)))
                await self._ingestion.post_physiological(
                    patient_id,
                    metrics,
                    device_id=row.get("device_id") or f"export-probe-{probe_id}",
                    units=row.get("units"),
                    timestamp=row.get("timestamp"),
                )

            rec = await self._ingestion.get_recording(recording_id)
            rec_ok = str(rec.get("id") or rec.get("recording_id") or recording_id) == recording_id

            listed = await self._ingestion.list_physiological(patient_id, limit=50)
            get_ok = isinstance(listed, list) and len(listed) > 0

            video = session_dir / "sources" / "rgb" / "probe_segment.mp4"
            segment_id: str | None = None
            if video.is_file():
                start_ts = meta_ts(session_dir, "start_ts")
                end_ts = meta_ts(session_dir, "end_ts")
                segment_id, upload_url = await self._ingestion.request_segment_upload(
                    recording_id,
                    seq=0,
                    start_ts=start_ts,
                    end_ts=end_ts,
                    duration_seconds=float(duration_sec),
                )
                await self._ingestion.put_presigned(upload_url, video, content_type="video/mp4")
                await self._ingestion.confirm_segment(segment_id)

            await self._ingestion.end_recording(recording_id)

            deleted = await self._ingestion.delete_recording(recording_id)
            return {
                "ok": rec_ok and get_ok,
                "recording_id": recording_id,
                "patient_id": patient_id,
                "get_recording_ok": rec_ok,
                "get_physiological_ok": get_ok,
                "physiological_count": len(listed),
                "posted_samples": len(posted_hr),
                "segment_id": segment_id,
                "recording_deleted": deleted,
                "note": (
                    "Recording cerrado"
                    + (" y eliminado" if deleted else " (DELETE no disponible en backend — revisar manualmente)")
                ),
            }
        except Exception as exc:
            logger.warning("Export backend probe failed: %s", exc)
            if recording_id:
                try:
                    await self._ingestion.end_recording(recording_id)
                except Exception:
                    pass
                try:
                    await self._ingestion.delete_recording(recording_id)
                except Exception:
                    pass
            return {"ok": False, "error": str(exc), "recording_id": recording_id}

    def _probe_cleanup(self, session_dir: Path, steps: dict[str, Any]) -> dict[str, Any]:
        nas_step = steps.get("nas") or {}
        if isinstance(nas_step, dict) and nas_step.get("path") and not nas_step.get("cleaned"):
            p = Path(str(nas_step["path"]))
            if p.exists():
                shutil.rmtree(p, ignore_errors=True)
        if session_dir.exists():
            shutil.rmtree(session_dir, ignore_errors=True)
        return {"ok": True, "local_removed": True}


def meta_ts(session_dir: Path, key: str) -> str:
    summary = json.loads((session_dir / "session_summary.json").read_text(encoding="utf-8"))
    return str(summary.get(key) or "")


