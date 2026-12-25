import unittest.mock
from typing import Any

import pytest

from custom_components.dmx_diodeled.const import (
    CMD_TYPE_BLUE,
    CMD_TYPE_GREEN,
    CMD_TYPE_POWER,
    CMD_TYPE_RED,
    CMD_TYPE_WHITE,
    VAL_POWER_OFF,
    VAL_POWER_ON,
)
from custom_components.dmx_diodeled.dmx_controller import DiodLEDController


@pytest.fixture
def controller() -> DiodLEDController:
    return DiodLEDController("127.0.0.1", 8899)


def test_power_on_framing(controller: DiodLEDController) -> None:
    packet_on = controller._build_packet(CMD_TYPE_POWER, VAL_POWER_ON)
    assert packet_on.hex() == "55997ebd01010212abc1aaaa"  # pragma: allowlist secret


def test_power_off_framing(controller: DiodLEDController) -> None:
    packet_off = controller._build_packet(CMD_TYPE_POWER, VAL_POWER_OFF)
    assert packet_off.hex() == "55997ebd01010212a9bfaaaa"  # pragma: allowlist secret


@pytest.mark.parametrize(
    ("zone", "expected"),
    [
        (0, "55997ebd01ff0212abbfaaaa"),  # pragma: allowlist secret
        (1, "55997ebd01010212abc1aaaa"),  # pragma: allowlist secret
        (2, "55997ebd01020212abc2aaaa"),  # pragma: allowlist secret
        (3, "55997ebd01040212abc4aaaa"),  # pragma: allowlist secret
    ],
)
def test_zone_framing(controller: DiodLEDController, zone: int, expected: str) -> None:
    """Byte 6 is the zone bitmask (0 = all zones), and the checksum covers it.

    The hardware ignored packets that put the zone in Byte 5 and left it out of
    the checksum, so both the byte position and the checksum matter.
    """
    packet = controller._build_packet(CMD_TYPE_POWER, VAL_POWER_ON, zone=zone)
    assert packet.hex() == expected
    assert packet[9] == sum(packet[4:9]) & 0xFF


@pytest.mark.parametrize("bad_zone", [-1, 4, 0xFF, 0x100, None])
def test_zone_framing_rejects_unknown_zone(
    controller: DiodLEDController, bad_zone: Any
) -> None:
    """Unknown zones are rejected, never turned into an all-zones command."""
    with pytest.raises(ValueError, match="zone must be one of"):
        controller._build_packet(CMD_TYPE_POWER, VAL_POWER_ON, zone=bad_zone)


def test_checksum_calculation(controller: DiodLEDController) -> None:
    # CMD_TYPE_RED: [0x08, 0x48], Val: 0xFF
    # Value is capped at 0xFE (254).
    # Sum: 0x01 + 0x01 (zone 1) + 0x08 + 0x48 + 0xFE = 0x150. 0x150 % 256 = 0x50
    packet_red = controller._build_packet([0x08, 0x48], 0xFF)
    assert packet_red[9] == 0x50


def test_rgb_commands_omit_white(controller: DiodLEDController) -> None:
    """get_rgb_commands sends R, G, B only; get_rgbw_commands adds white last."""
    assert controller.get_rgb_commands(10, 20, 30, zone=0x02) == [
        (CMD_TYPE_RED, 10, 0x02),
        (CMD_TYPE_GREEN, 20, 0x02),
        (CMD_TYPE_BLUE, 30, 0x02),
    ]
    assert controller.get_rgbw_commands(10, 20, 30, 40, zone=0x02) == [
        (CMD_TYPE_RED, 10, 0x02),
        (CMD_TYPE_GREEN, 20, 0x02),
        (CMD_TYPE_BLUE, 30, 0x02),
        (CMD_TYPE_WHITE, 40, 0x02),
    ]


@pytest.mark.asyncio
@unittest.mock.patch("asyncio.open_connection")
@unittest.mock.patch("asyncio.sleep")
async def test_async_send_commands_chunking(
    mock_sleep: Any, mock_open_connection: Any, controller: DiodLEDController
) -> None:
    """Test that each command of a call gets its own connection."""
    # Create 20 mock commands. With the current chunk size of 1,
    # we should see 20 connection opens and 20 writes.

    commands = [([0x08, 0x00], i) for i in range(20)]

    mock_reader = unittest.mock.AsyncMock()
    mock_writer = unittest.mock.AsyncMock()
    mock_writer.write = unittest.mock.Mock()
    mock_writer.close = unittest.mock.Mock()
    mock_open_connection.return_value = (mock_reader, mock_writer)

    await controller.async_send_commands(commands)

    # Assert connection was opened for each command (since chunk size is 1)
    assert mock_open_connection.call_count == 20
    assert mock_writer.write.call_count == 20

    # In each write, payload should have exactly 1 command (12 bytes)
    for i in range(20):
        write_arg = mock_writer.write.call_args_list[i][0][0]
        assert len(write_arg) == 12


@pytest.mark.asyncio
@unittest.mock.patch("asyncio.open_connection")
@unittest.mock.patch("asyncio.sleep")
@unittest.mock.patch("custom_components.dmx_diodeled.dmx_controller.time.monotonic")
async def test_async_send_commands_throttling_monotonic(
    mock_monotonic: Any,
    mock_sleep: Any,
    mock_open_connection: Any,
    controller: DiodLEDController,
) -> None:
    """Test that async_send_commands uses time.monotonic() for rate-limit throttling."""
    mock_reader = unittest.mock.AsyncMock()
    mock_writer = unittest.mock.AsyncMock()
    mock_writer.write = unittest.mock.Mock()
    mock_writer.close = unittest.mock.Mock()
    mock_open_connection.return_value = (mock_reader, mock_writer)

    current_time = 100.0

    def get_time() -> float:
        return current_time

    mock_monotonic.side_effect = get_time

    await controller.async_send_commands([([0x08, 0x00], 1)])
    assert controller._last_send_time == 100.0

    current_time = 100.01
    await controller.async_send_commands([([0x08, 0x00], 2)])
    assert controller._last_send_time == 100.01

    # asyncio.sleep should have been called to sleep for remaining throttle delay (0.1 - 0.01 = 0.09)
    mock_sleep.assert_called_once()
    sleep_arg = mock_sleep.call_args[0][0]
    assert pytest.approx(sleep_arg, abs=1e-3) == 0.09
