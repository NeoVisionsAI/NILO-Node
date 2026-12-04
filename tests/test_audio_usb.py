"""USB audio models."""

from nilo_node.audio.models import usb_input_id


def test_usb_input_id_stable():
    a = usb_input_id("alsa_input.usb-Foo_00")
    b = usb_input_id("alsa_input.usb-Foo_00")
    assert a == b
    assert a.startswith("usb:")