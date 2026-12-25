"""Tests for the built-in effects and the effect stop command.

These pin the exact 12-byte packets, as verified on hardware, with a fake TCP
connection so nothing is sent over the network.
"""

import unittest.mock
from typing import Any

import pytest

from custom_components.dmx_diodeled.const import (
    CMD_TYPE_EFFECT,
    EFFECTS,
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


def test_effects_cover_every_distinct_pattern() -> None:
    """The hardware has ten distinct patterns, 0x15-0x1E."""
    assert list(EFFECTS.values()) == list(range(0x15, 0x1F))
    # Existing automations select this name.
    assert EFFECTS["Rainbow"] == 0x17


@pytest.mark.parametrize(("effect", "value"), EFFECTS.items())
def test_get_effect_command(
    controller: DiodLEDController, effect: str, value: int
) -> None:
    assert controller.get_effect_command(effect, zone=3) == (CMD_TYPE_EFFECT, value, 3)


@pytest.mark.asyncio
async def test_set_effect_sends_single_packet(
    controller: DiodLEDController, sent: list[bytes]
) -> None:
    await controller.async_set_effect("Rainbow", zone=2)

    expected = bytes.fromhex("55997ebd0102024e176aaaaa")  # pragma: allowlist secret
    assert sent == [expected]


@pytest.mark.asyncio
async def test_stop_effect_sends_stop_not_power_off(
    controller: DiodLEDController, sent: list[bytes]
) -> None:
    """Stopping an effect must leave the light on."""
    await controller.async_stop_effect()

    expected = bytes.fromhex("55997ebd0101024f1568aaaa")  # pragma: allowlist secret
    assert sent == [expected]
