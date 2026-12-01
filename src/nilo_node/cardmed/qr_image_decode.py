"""Decode QR payloads from image bytes (OpenCV QRCodeDetector)."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class QrImageDecodeError(ValueError):
    pass


def decode_qr_from_image(data: bytes) -> str:
    if not data:
        raise QrImageDecodeError("Imagen vacía")
    try:
        import cv2  # type: ignore[import-untyped]
        import numpy as np
    except ImportError as exc:
        raise QrImageDecodeError(
            "Decodificación QR no disponible: instala el extra camera/hardware (opencv-python)"
        ) from exc

    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise QrImageDecodeError("No se pudo leer la imagen (formato no soportado)")

    detector = cv2.QRCodeDetector()
    text, _points, _ = detector.detectAndDecode(img)
    if not text:
        ok, decoded, _points, _ = detector.detectAndDecodeMulti(img)
        if ok and decoded:
            for candidate in decoded:
                if candidate:
                    text = candidate
                    break
    if not text or not str(text).strip():
        raise QrImageDecodeError("No se detectó ningún código QR en la imagen")
    return str(text).strip()