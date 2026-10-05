"""Build pose engine from camera config."""

from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from nilo_node.camera.pose.base import PoseEngine
from nilo_node.camera.pose.mediapipe_engine import MediapipePoseEngine
from nilo_node.camera.pose.stub_engine import StubPoseEngine
from nilo_node.camera.pose.yolo_engine import YoloPoseEngine
from nilo_node.camera.pose.yolo_openvino_engine import YoloOpenVinoPoseEngine
from nilo_node.config.models import CameraConfig

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from nilo_node.camera.model_runtime import ModelRuntimeState


def probe_pose_engine(backend: str) -> tuple[bool, str | None]:
    """Verify pose engine can initialize (deps, GPU libs, weights)."""
    if backend == "mediapipe":
        engine = MediapipePoseEngine()
    elif backend == "yolo":
        engine = YoloPoseEngine("yolo-pose")
    else:
        return False, f"Backend de pose desconocido: {backend}"
    try:
        if engine.available:
            return True, None
        if backend == "mediapipe":
            detail = getattr(engine, "init_error", None) or "MediaPipe no pudo inicializarse"
            return False, detail
        return False, f"Motor {backend} no disponible — revisa dependencias y pesos del modelo"
    finally:
        close = getattr(engine, "close", None)
        if callable(close):
            close()


def build_pose_engine(config: CameraConfig, *, runtime: "ModelRuntimeState | None" = None) -> PoseEngine:
    if runtime is not None and runtime.loaded and runtime.backend:
        return build_pose_engine_from_runtime(config, runtime)
    backend = config.pose_backend
    model = config.pose_model

    if backend == "mediapipe":
        return MediapipePoseEngine(model)
    if backend == "yolo":
        return YoloPoseEngine(model)
    if backend == "custom":
        plugin = config.pose_plugin.strip()
        if not plugin:
            logger.warning("pose_backend=custom but pose_plugin empty — using stub")
            return StubPoseEngine(model)
        return _load_custom_engine(plugin, model)

    logger.warning("Unknown pose_backend=%s — using stub", backend)
    return StubPoseEngine(model)


def build_pose_engine_from_runtime(config: CameraConfig, runtime: "ModelRuntimeState") -> PoseEngine:
    backend = runtime.backend or config.pose_backend
    model = config.pose_model

    if backend == "mediapipe":
        return MediapipePoseEngine(model)

    if backend == "yolo":
        if runtime.openvino_xml:
            ov = YoloOpenVinoPoseEngine(Path(runtime.openvino_xml))
            if ov.available:
                return ov
        if runtime.placement == "device" and runtime.device_blob_ready():
            logger.info(
                "YOLO Myriad blob listo (%s); inferencia NN en grafo DepthAI en evolución — OpenVINO/CPU sobre frames OAK",
                runtime.blob_path,
            )
        return YoloPoseEngine(model)

    if backend == "custom":
        return build_pose_engine(config)

    return StubPoseEngine(model)


def _load_custom_engine(plugin_path: str, model_name: str) -> PoseEngine:
    module_path, _, class_name = plugin_path.rpartition(".")
    if not module_path or not class_name:
        raise ValueError(f"Invalid pose_plugin path: {plugin_path}")

    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    engine = cls(model_name)
    if not isinstance(engine, PoseEngine):
        raise TypeError(f"{plugin_path} does not implement PoseEngine")
    return engine
