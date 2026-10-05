"""YOLO pose via OpenVINO IR (host CPU/GPU or companion to Myriad blob export)."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)


class YoloOpenVinoPoseEngine:
    engine_id = "yolo-openvino"
    landmark_count = 17

    def __init__(self, xml_path: Path, *, bin_path: Path | None = None) -> None:
        self._xml = xml_path
        self._bin = bin_path or xml_path.with_suffix(".bin")
        self._compiled = None
        self._available = False
        if not xml_path.is_file():
            logger.warning("OpenVINO XML not found: %s", xml_path)
            return
        try:
            from openvino import Core

            core = Core()
            model = core.read_model(str(xml_path), str(self._bin) if self._bin.is_file() else None)
            self._compiled = core.compile_model(model, "CPU")
            self._available = True
            logger.info("YOLO OpenVINO engine ready: %s", xml_path)
        except Exception as exc:
            logger.warning("YOLO OpenVINO unavailable (%s)", exc)

    @property
    def available(self) -> bool:
        return self._available

    def close(self) -> None:
        self._compiled = None
        self._available = False

    def process(self, frame_bgr: np.ndarray, timestamp: float) -> np.ndarray:
        del timestamp
        landmarks = np.zeros((self.landmark_count, 4), dtype=np.float32)
        if not self._available or self._compiled is None:
            return landmarks
        try:
            import cv2

            h, w = frame_bgr.shape[:2]
            inp = cv2.resize(frame_bgr, (640, 640))
            tensor = inp.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
            outputs = self._compiled([tensor])
            out = next(iter(outputs.values()))
            arr = np.asarray(out)
            if arr.size == 0:
                return landmarks
            flat = arr.reshape(-1)
            if flat.size >= self.landmark_count * 3:
                for i in range(self.landmark_count):
                    x, y, conf = flat[i * 3 : i * 3 + 3]
                    landmarks[i, 0] = float(x) / 640.0 * w
                    landmarks[i, 1] = float(y) / 640.0 * h
                    landmarks[i, 2] = 0.0
                    landmarks[i, 3] = float(conf)
        except Exception as exc:
            logger.debug("OpenVINO pose frame failed: %s", exc)
        return landmarks
