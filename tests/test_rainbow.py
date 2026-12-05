"""Tests for DiodLEDController.async_set_rainbow / get_rainbow_command.

The hardware has no "rainbow off" command: deactivating the rainbow effect
must power the zone off. If that fallback regressed to a no-op, a user
turning "Rainbow" off would get nothing — the controller would keep running
the rainbow forever. These tests pin both branches of the effect selection
and the exact 12-byte packets sent, with a fake TCP connection so nothing is
sent over the network.
"""

import unittest.mock
from typing import Any

import pytest

from custom_components.dmx_diodeled.const import (
    CMD_TYPE_RAINBOW,
    VAL_RAINBOW_ON,
)
from custom_components.dmx_diodeled.dmx_controller import DiodLEDController


@pytest.fixture
def controller() -> DiodLEDController:
    return DiodLEDController("127.0.0.1", 8899)


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[bytes]:
    """Replace the TCP connection with a fake that records every payload."""
    captured: list[bytes] = []

    writer = unittest.mock.MagicMock()
    writer.write.side_effect = captured.append
    writer.drain = unittest.mock.AsyncMock()
    writer.close = unittest.mock.Mock()
    writer.wait_closed = unittest.mock.AsyncMock()

    async def _open_connection(host: Any, port: Any) -> tuple[Any, Any]:
        return unittest.mock.MagicMock(), writer

    monkeypatch.setattr("asyncio.open_connection", _open_connection)
    return captured


@pytest.mark.asyncio
async def test_rainbow_on_sends_single_packet_for_target_zone(
    controller: DiodLEDController, sent: list[bytes]
) -> None:
    """Enabling rainbow sends exactly one packet aimed at the requested zone."""
    await controller.async_set_rainbow(True, zone=0x02)

    # One 12-byte packet: header/identifier, zone 0x02, constants tail,
    # CMD_TYPE_RAINBOW + VAL_RAINBOW_ON, checksum (0x02+0x4E+0x17 & 0xFF =
    # 0x67) and footer.
    expected = bytes.fromhex("55997ebd02ff024e1767aaaa")  # pragma: allowlist secret
    assert sent == [expected]


@pytest.mark.asyncio
async def test_rainbow_off_powers_zone_off(
    controller: DiodLEDController, sent: list[bytes]
) -> None:
    """Deactivating rainbow sends a power-off for the same zone, not nothing.

    There is no "rainbow off" command on the hardware, so this is a real
    network effect: exactly one power-off packet (CMD_TYPE_POWER +
    VAL_POWER_OFF, zone 0x02, checksum 0x02+0x12+0xA9 & 0xFF = 0xBD), and no
    rainbow packet at all.
    """
    await controller.async_set_rainbow(False, zone=0x02)

    expected = bytes.fromhex("55997ebd02ff0212a9bdaaaa")  # pragma: allowlist secret
    assert sent == [expected]


@pytest.mark.asyncio
async def test_rainbow_defaults_to_zone_1(
    controller: DiodLEDController, sent: list[bytes]
) -> None:
    """Without an explicit zone the rainbow goes to zone 1."""
    await controller.async_set_rainbow(True)

    expected = bytes.fromhex("55997ebd01ff024e1767aaaa")  # pragma: allowlist secret
    assert sent == [expected]


def test_get_rainbow_command_returns_tuple_or_none(
    controller: DiodLEDController,
) -> None:
    """get_rainbow_command yields the rainbow tuple when on and None when off.

    The falsy None is what routes async_set_rainbow(False) to the power-off
    fallback, so both results matter.
    """
    assert controller.get_rainbow_command(True, zone=0x03) == (
        CMD_TYPE_RAINBOW,
        VAL_RAINBOW_ON,
        0x03,
    )
    assert controller.get_rainbow_command(False) is None
