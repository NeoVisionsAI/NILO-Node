"""Tests for YOLO weights download helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from nilo_node.camera.pose.yolo_weights import find_ultralytics_weights_file


def test_find_ultralytics_weights_from_ckpt_path(tmp_path: Path) -> None:
    weights = tmp_path / "yolo26n-pose.pt"
    weights.write_bytes(b"x" * 2048)
    model = MagicMock(ckpt_path=str(weights))
    found = find_ultralytics_weights_file("yolo26n-pose.pt", model)
    assert found == weights.resolve()


def test_find_ultralytics_weights_from_cwd(tmp_path: Path, monkeypatch) -> None:
    weights = tmp_path / "yolo26n-pose.pt"
    weights.write_bytes(b"x" * 2048)
    monkeypatch.chdir(tmp_path)
    found = find_ultralytics_weights_file("yolo26n-pose.pt", None)
    assert found == weights.resolve()
