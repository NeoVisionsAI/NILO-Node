"""Datalake client helpers."""

from nilo_node.ingestion.datalake_client import DatalakeClient
from nilo_node.ingestion.datalake_discovery import _expand_candidates


def test_sha256_path(tmp_path):
    p = tmp_path / "x.mp4"
    p.write_bytes(b"hello-mp4")
    assert len(DatalakeClient.sha256_path(p)) == 64


def test_expand_candidates_prefers_seed():
    urls = _expand_candidates("http://192.168.7.2:8088", None)
    assert urls[0] == "http://192.168.7.2:8088"