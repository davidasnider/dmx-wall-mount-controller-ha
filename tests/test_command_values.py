"""Direct tests for command value math in DiodLEDController.

get_brightness_command and get_speed_command are mocked away in
test_light.py / test_number.py, so the real scaling and clamping logic
had no direct coverage. These tests pin the exact hardware values sent
for HA brightness (0-255 -> 0x01-0x08) and pattern speed (clamped to
SPEED_MIN..SPEED_MAX), plus the negative-value clamp in _build_packet.
"""

import pytest

from custom_components.dmx_diodeled.const import (
    BRIGHTNESS_MAX,
    BRIGHTNESS_MIN,
    CMD_TYPE_RED,
    SPEED_MAX,
    SPEED_MIN,
)
from custom_components.dmx_diodeled.dmx_controller import DiodLEDController


@pytest.fixture
def controller() -> DiodLEDController:
    return DiodLEDController("127.0.0.1", 8899)


@pytest.mark.parametrize(
    ("ha_brightness", "expected_val"),
    [
        (0, BRIGHTNESS_MIN),  # HA off -> hardware minimum (never 0)
        (91, 3),  # ~25% -> round((91/255) * 7) + 1 = 3
        (128, 5),  # midpoint -> round((128/255) * 7) + 1 = 5
        (255, BRIGHTNESS_MAX),  # HA full -> hardware maximum (never 0xFF)
    ],
)
def test_brightness_command_scaling(
    controller: DiodLEDController, ha_brightness: int, expected_val: int
) -> None:
    """HA brightness 0-255 scales to hardware bytes BRIGHTNESS_MIN..BRIGHTNESS_MAX."""
    cmd_type, val, zone = controller.get_brightness_command(ha_brightness)
    assert val == expected_val
    assert cmd_type[0] == 0x08 and cmd_type[1] == 0x23
    # Zone defaults to zone 1 and is passed through unchanged.
    assert zone == 0x01


def test_brightness_command_passes_zone_through(
    controller: DiodLEDController,
) -> None:
    """An explicit zone reaches the command tuple untouched."""
    _, _, zone = controller.get_brightness_command(200, zone=0x03)
    assert zone == 0x03


@pytest.mark.parametrize(
    ("speed", "expected_val"),
    [
        (-5, SPEED_MIN),  # negative clamps up to the minimum
        (0, SPEED_MIN),  # zero clamps up to the minimum
        (SPEED_MIN, SPEED_MIN),  # minimum passes through
        (5, 5),  # in-range value passes through unchanged
        (SPEED_MAX, SPEED_MAX),  # maximum passes through
        (SPEED_MAX + 1, SPEED_MAX),  # just above the maximum clamps down
        (255, SPEED_MAX),  # far out of range clamps down to the maximum
    ],
)
def test_speed_command_clamping(
    controller: DiodLEDController, speed: int, expected_val: int
) -> None:
    """Speed is clamped into SPEED_MIN..SPEED_MAX before being sent."""
    cmd_type, val, zone = controller.get_speed_command(speed)
    assert val == expected_val
    assert cmd_type[0] == 0x08 and cmd_type[1] == 0x22
    assert zone == 0x01


def test_build_packet_clamps_negative_value(controller: DiodLEDController) -> None:
    """A negative value is clamped to 0 and the checksum reflects the clamp.

    CMD_TYPE_RED = [0x08, 0x48]; clamped val = 0x00;
    checksum = (0x01 + 0x01 + 0x08 + 0x48 + 0x00) & 0xFF = 0x52.
    """
    expected = "55997ebd010108480052aaaa"  # pragma: allowlist secret
    assert controller._build_packet(CMD_TYPE_RED, -5).hex() == expected


def test_build_packet_clamps_oversized_value(
    controller: DiodLEDController,
) -> None:
    """A value above 254 is clamped to 0xFE and the checksum reflects the clamp.

    CMD_TYPE_RED = [0x08, 0x48]; clamped val = 0xFE;
    checksum = (0x01 + 0x01 + 0x08 + 0x48 + 0xFE) & 0xFF = 0x50.
    """
    expected = "55997ebd01010848fe50aaaa"  # pragma: allowlist secret
    assert controller._build_packet(CMD_TYPE_RED, 300).hex() == expected
