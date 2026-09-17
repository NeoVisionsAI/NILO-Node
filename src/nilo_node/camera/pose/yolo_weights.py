"""Download and cache Ultralytics YOLO pose weights."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_YOLO_POSE_WEIGHTS = "yolo26n-pose.pt"


def find_ultralytics_weights_file(weights_id: str, model: Any | None = None) -> Path | None:
    """Locate a .pt file after ultralytics YOLO() download/load."""
    filename = Path(weights_id).name
    candidates: list[Path] = []

    if model is not None:
        ckpt = getattr(model, "ckpt_path", None)
        if ckpt:
            candidates.append(Path(str(ckpt)))
        overrides = getattr(model, "overrides", None) or {}
        model_ref = overrides.get("model")
        if model_ref:
            candidates.append(Path(str(model_ref)))

    candidates.extend(
        [
            Path(weights_id),
            Path.cwd() / filename,
            Path("/app") / filename,
        ]
    )

    try:
        from ultralytics.utils import SETTINGS

        weights_dir = SETTINGS.get("weights_dir")
        if weights_dir:
            candidates.append(Path(str(weights_dir)) / filename)
    except Exception:
        pass

    for base in (
        Path.home() / ".cache" / "ultralytics",
        Path("/root/.cache/ultralytics"),
    ):
        try:
            if not base.is_dir():
                continue
            candidates.extend(base.rglob(filename))
        except OSError:
            continue

    seen: set[str] = set()
    for raw in candidates:
        if not raw:
            continue
        path = Path(raw)
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        try:
            if path.is_file() and path.stat().st_size > 1024:
                return path.resolve()
        except OSError:
            continue
    return None


def ensure_yolo_pose_weights(weights_id: str, dest: Path) -> Path:
    """Download YOLO pose weights on first use and copy them to dest."""
    dest = dest.resolve()
    if dest.is_file() and dest.stat().st_size > 1024:
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    weights_id = Path(weights_id).name

    from ultralytics import YOLO

    logger.info(
        "Descargando pesos YOLO %s (primera vez; puede tardar unos minutos)...",
        weights_id,
    )
    model = YOLO(weights_id)
    source = find_ultralytics_weights_file(weights_id, model)
    if source is None:
        raise FileNotFoundError(
            f"No se encontró {weights_id} tras la descarga automática de Ultralytics"
        )

    if source != dest:
        shutil.copy2(source, dest)
    logger.info("Pesos YOLO guardados en %s", dest)
    return dest
