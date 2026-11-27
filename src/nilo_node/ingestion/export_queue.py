"""Durable background queue for portal export (NAS + backend ingestion)."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from nilo_node.monitoring.models import ChunkRecord

if TYPE_CHECKING:
    from nilo_node.ingestion.export_orchestrator import ExportOrchestrator
    from nilo_node.state.repository import StateRepository

logger = logging.getLogger(__name__)


class ExportQueueService:
    def __init__(
        self,
        config,
        repo: StateRepository,
        orchestrator: ExportOrchestrator,
    ) -> None:
        self._config = config
        self._repo = repo
        self._orchestrator = orchestrator
        self._task: asyncio.Task[None] | None = None
        self._processing = asyncio.Lock()

    @property
    def _queue_cfg(self):
        return self._config.monitoring.export_queue

    def start(self) -> None:
        if not self._queue_cfg.enabled:
            logger.info("Export queue disabled")
            return
        if self._task is not None:
            return
        self._task = asyncio.create_task(self._loop())
        logger.info(
            "Export queue started (parallel=%s interval=%ss)",
            self._queue_cfg.max_parallel,
            self._queue_cfg.process_interval_sec,
        )

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def enqueue_chunk(self, chunk: ChunkRecord) -> list[str]:
        """Schedule export jobs for configured destinations. Returns new job ids."""
        if not self._queue_cfg.enabled:
            return []
        dests = self._orchestrator.destinations_from_settings()
        job_ids: list[str] = []
        for dest in dests:
            if dest not in ("nas", "backend"):
                continue
            if dest == "backend" and not self._orchestrator._ingestion.configured():
                logger.debug(
                    "Skip backend export enqueue chunk=%s (ingestion disabled; datos en local)",
                    chunk.chunk_id,
                )
                continue
            job_id = self._repo.insert_export_job(chunk.chunk_id, dest)
            if job_id:
                job_ids.append(job_id)
        if job_ids:
            logger.info(
                "Export jobs enqueued chunk=%s destinations=%s",
                chunk.chunk_id,
                [d for d in dests if d in ("nas", "backend")],
            )
        return job_ids

    def schedule_process(self) -> None:
        if not self._queue_cfg.enabled:
            return
        asyncio.create_task(self.process_pending())

    async def process_pending(self) -> int:
        if not self._queue_cfg.enabled:
            return 0
        if self._processing.locked():
            return 0
        async with self._processing:
            jobs = self._repo.fetch_pending_export_jobs(limit=100)
            if not jobs:
                return 0
            max_attempts = self._queue_cfg.max_attempts
            parallel = max(1, self._queue_cfg.max_parallel)
            sem = asyncio.Semaphore(parallel)

            async def run_job(job: dict) -> bool:
                if job["attempts"] >= max_attempts:
                    return False
                chunk = self._repo.get_chunk(job["chunk_id"])
                if chunk is None:
                    self._repo.update_export_job(
                        job["job_id"],
                        "failed",
                        last_error="chunk not found",
                        increment_attempts=True,
                    )
                    return False
                chunk_path = Path(chunk.path)
                if not chunk_path.is_dir():
                    self._repo.update_export_job(
                        job["job_id"],
                        "failed",
                        last_error="chunk path missing",
                        increment_attempts=True,
                    )
                    return False
                async with sem:
                    self._repo.update_export_job(job["job_id"], "in_progress")
                    try:
                        await self._orchestrator.execute_destination(
                            job["destination"],
                            chunk,
                            chunk_path,
                        )
                        now = datetime.now(timezone.utc).isoformat()
                        self._repo.update_export_job(job["job_id"], "complete")
                        target_id = (
                            "export_backend"
                            if job["destination"] == "backend"
                            else "export_nas"
                        )
                        self._repo.upsert_chunk_replication(
                            chunk.chunk_id, target_id, "complete", now
                        )
                        return True
                    except Exception as exc:
                        logger.warning(
                            "Export job failed chunk=%s dest=%s: %s",
                            chunk.chunk_id,
                            job["destination"],
                            exc,
                        )
                        self._repo.update_export_job(
                            job["job_id"],
                            "failed",
                            last_error=str(exc),
                            increment_attempts=True,
                        )
                        return False

            results = await asyncio.gather(*(run_job(j) for j in jobs))
            return sum(1 for r in results if r)

    async def _loop(self) -> None:
        interval = max(1, self._queue_cfg.process_interval_sec)
        while True:
            try:
                await self.process_pending()
            except Exception as exc:
                logger.warning("Export queue loop error: %s", exc)
            await asyncio.sleep(interval)

    def stats(self) -> dict[str, int]:
        return self._repo.export_queue_stats()
