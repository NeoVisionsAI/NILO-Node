"""Push local chunk directories to NILO ingestion API."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from nilo_node.ingestion.client import NiloIngestionClient
from nilo_node.monitoring.models import ChunkRecord

logger = logging.getLogger(__name__)

_VIDEO_SUFFIXES = {".mp4", ".mkv", ".fmp4", ".mov"}


def _find_primary_video(chunk_path: Path) -> Path | None:
    candidates: list[Path] = []
    for path in chunk_path.rglob("*"):
        if path.is_file() and path.suffix.lower() in _VIDEO_SUFFIXES:
            candidates.append(path)
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_size)


async def sync_chunk_to_backend_ingestion(
    client: NiloIngestionClient,
    chunk: ChunkRecord,
    chunk_path: Path,
    *,
    patient_id: str | None = None,
) -> dict[str, str]:
    """Upload largest video file in chunk as one archive segment (spec 02)."""
    if not client.configured():
        return {"status": "skipped", "reason": "ingestion disabled or base_url placeholder"}

    video = _find_primary_video(chunk_path)
    if video is None:
        logger.info("Ingestion sync: no video in chunk %s — metadata only path TBD", chunk.chunk_id)
        return {"status": "skipped", "reason": "no_video_file"}

    pid = patient_id or await client.resolve_patient_id()
    recording_id = await client.create_recording(
        pid,
        device_id=f"nilo-node-chunk-{chunk.chunk_id}",
    )
    start = chunk.start_ts.astimezone(timezone.utc)
    end = chunk.end_ts.astimezone(timezone.utc)
    start_ts = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    end_ts = end.strftime("%Y-%m-%dT%H:%M:%SZ")
    duration = max((end - start).total_seconds(), 1.0)

    segment_id, upload_url = await client.request_segment_upload(
        recording_id,
        seq=0,
        start_ts=start_ts,
        end_ts=end_ts,
        duration_seconds=duration,
        file_extension=video.suffix.lstrip(".") or "mp4",
    )
    await client.put_presigned(upload_url, video, content_type="video/mp4")
    await client.confirm_segment(segment_id)
    await client.end_recording(recording_id)
    logger.info(
        "Ingestion chunk sync OK chunk=%s recording=%s segment=%s file=%s",
        chunk.chunk_id,
        recording_id,
        segment_id,
        video.name,
    )
    return {
        "status": "ok",
        "recording_id": recording_id,
        "segment_id": segment_id,
        "patient_id": pid,
        "file": str(video),
    }
