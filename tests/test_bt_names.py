from nilo_node.bluetooth.names import is_unusable_bt_name, polish_bt_name, polish_usb_description


def test_suspended_names() -> None:
    assert is_unusable_bt_name("suspended")
    assert is_unusable_bt_name("My Headset suspended")
    assert polish_bt_name("suspended") == "Desconocido"
    assert polish_bt_name("Jabra Talk") == "Jabra Talk"


def test_usb_description() -> None:
    assert polish_usb_description("suspended", pulse_source="alsa_input.usb.Foo") != "suspended"