"""Synthetic export-probe session (~20s of invented monitoring data)."""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_synthetic_probe_session(
    session_dir: Path,
    *,
    probe_id: str,
    duration_sec: int = 20,
    node_id: str = "",
) -> dict[str, Any]:
    """Write fake chunk-like artifacts under session_dir. Returns manifest metadata."""
    session_dir.mkdir(parents=True, exist_ok=True)
    t0 = datetime.now(timezone.utc) - timedelta(seconds=duration_sec)
    t1 = datetime.now(timezone.utc)

    vitals: list[dict[str, Any]] = []
    for i in range(max(duration_sec, 1)):
        ts = t0 + timedelta(seconds=i)
        vitals.append(
            {
                "timestamp": _utc_iso(ts),
                "metrics": {
                    "heart_rate": random.randint(62, 88),
                    "spo2": random.randint(94, 99),
                },
                "units": {"heart_rate": "bpm", "spo2": "%"},
                "device_id": f"export-probe-{probe_id}",
            }
        )

    landmarks_frames = []
    for i in range(min(duration_sec, 30)):
        ts = t0 + timedelta(seconds=i)
        landmarks_frames.append(
            {
                "timestamp": _utc_iso(ts),
                "landmarks": [
                    {
                        "x": random.random(),
                        "y": random.random(),
                        "z": 0.0,
                        "visibility": random.random(),
                    }
                    for _ in range(17)
                ],
            }
        )

    rgb_stub = session_dir / "sources" / "rgb" / "probe_segment.mp4"
    rgb_stub.parent.mkdir(parents=True, exist_ok=True)
    rgb_stub.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00" + os_random_bytes(512))

    meta = {
        "probe_id": probe_id,
        "kind": "export_probe",
        "node_id": node_id,
        "duration_sec": duration_sec,
        "start_ts": _utc_iso(t0),
        "end_ts": _utc_iso(t1),
        "vitals_sample_count": len(vitals),
        "pose_frame_count": len(landmarks_frames),
    }
    (session_dir / "session_summary.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (session_dir / "physiology_samples.json").write_text(json.dumps(vitals, indent=2), encoding="utf-8")
    (session_dir / "pose_landmarks.json").write_text(
        json.dumps(landmarks_frames, indent=2),
        encoding="utf-8",
    )
    (session_dir / "manifest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def os_random_bytes(n: int) -> bytes:
    return bytes(random.getrandbits(8) for _ in range(n))
