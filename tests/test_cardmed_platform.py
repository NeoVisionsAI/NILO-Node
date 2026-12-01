"""CardMed platform integration (QR, binding, client)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from nilo_node.cardmed.binding_store import CardmedBinding, CardmedBindingStore
from nilo_node.cardmed.platform_client import CardmedPlatformClient
from nilo_node.cardmed.platform_service import CardmedPlatformService
from nilo_node.cardmed.qr_image_decode import decode_qr_from_image
from nilo_node.cardmed.qr_parser import parse_cardmed_qr
from nilo_node.config.models import CardmedConfig


def test_parse_qr_config():
    p = parse_cardmed_qr("cardmed:a1b2c3d4-e5f6-7890-abcd-ef1234567890:1732723200000")
    assert p.kind == "config"
    assert p.public_id.startswith("a1b2")
    assert p.device_token is None


def test_decode_qr_from_image_invalid():
    from nilo_node.cardmed.qr_image_decode import QrImageDecodeError

    with pytest.raises(QrImageDecodeError, match="vacía"):
        decode_qr_from_image(b"")


def test_parse_qr_device():
    p = parse_cardmed_qr("cardmed:dev:uuid-here:42:secret-token:1732723200000")
    assert p.kind == "device"
    assert p.device_number == 42
    assert p.device_token == "secret-token"


def test_binding_store_roundtrip(tmp_path):
    path = tmp_path / "cardmed-binding.json"
    store = CardmedBindingStore(path)
    b = CardmedBinding(
        api_base="https://example/cardmed/api",
        public_id="pub",
        config_id="cfg",
        device_number=1,
        device_token="tok",
        qr_kind="device",
    )
    store.save(b)
    loaded = store.load()
    assert loaded is not None
    assert loaded.device_token == "tok"
    assert "device_token" not in loaded.safe_dict()


@pytest.mark.asyncio
async def test_bind_from_qr_mock(tmp_path):
    cfg = CardmedConfig(
        api_base="https://cm.example/api",
        login_username="u",
        login_password="p",
    )
    client = CardmedPlatformClient(cfg)
    client.get_public_configuration = AsyncMock(  # type: ignore[method-assign]
        return_value={
            "_id": "674abc",
            "brand": "Philips",
            "model": "MX",
            "public_id": "pub-id",
        }
    )
    client.track_device_adoption = AsyncMock()  # type: ignore[method-assign]

    svc = CardmedPlatformService(
        cfg,
        tmp_path,
        "node-1",
        client=client,
        binding_store=CardmedBindingStore(tmp_path / "bind.json"),
    )
    qr = "cardmed:dev:pub-id:7:tok:1000"
    result = await svc.bind_from_qr(qr, track_adoption=False)
    assert result["ok"] is True
    assert result["binding"]["device_number"] == 7
    assert result["binding"]["device_configured"] is True
    await svc.close()