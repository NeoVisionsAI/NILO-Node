"""Tests del framing BLE NiloCardmed."""

from __future__ import annotations

import json

from nilo_node.nilocardmed.framing import BleRxFramer, split_tx_frames


def test_framer_single_message() -> None:
    framer = BleRxFramer()
    msg = {"ok": True, "cmd": "ping", "id": "1", "data": {"pong": True}}
    out = framer.feed_text(json.dumps(msg))
    assert out == [msg]


def test_framer_multiframe_reassembly() -> None:
    full = {"ok": True, "cmd": "device_status", "id": "x", "data": {"nested": "value" * 40}}
    text = json.dumps(full, separators=(",", ":"))
    frames = split_tx_frames(text, max_single_bytes=80, frame_payload_bytes=30)
    assert len(frames) > 1
    framer = BleRxFramer()
    result: list[dict] = []
    for frame in frames:
        result.extend(framer.feed_text(frame))
    assert len(result) == 1
    assert result[0]["cmd"] == "device_status"
    assert result[0]["data"]["nested"].startswith("value")


def test_split_tx_small_payload_single_write() -> None:
    assert split_tx_frames('{"a":1}', max_single_bytes=512) == ['{"a":1}']