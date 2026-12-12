"""Clamping behaviour of the RGBW -> RGB conversion in async_turn_on.

The hardware forbids channel value 255, so async_turn_on clamps twice: the
RGBW mix is capped at 255 (min(255, channel + white)) and the RGB branch then
caps every channel at 254. The existing tests only exercise sums below both
thresholds (100 + 50 = 150); these tests cover the clamping paths.
"""

import types
import unittest.mock
from typing import Any

import pytest

from custom_components.dmx_diodeled.light import DiodLEDLight


@pytest.fixture
def mock_controller() -> Any:
    """Create a mock controller that tracks calls (same shape as test_light)."""
    controller = unittest.mock.AsyncMock()
    controller.ip = "192.0.2.10"
    controller.port = 8899
    controller.get_rgb_commands = unittest.mock.Mock(
        side_effect=lambda r, g, b, zone=1: [
            ("RED", r),
            ("GREEN", g),
            ("BLUE", b),
        ]
    )
    controller.get_power_command = unittest.mock.Mock(
        side_effect=lambda x, zone=1: ("POWER", x)
    )
    return controller


@pytest.fixture
def entry() -> Any:
    """A config entry as the light sees it."""
    return types.SimpleNamespace(
        entry_id="test_entry_id",
        data={"host": "192.0.2.10", "name": "Test Light"},
        options={},
        unique_id=None,
    )


@pytest.fixture
def light(mock_controller: Any, entry: Any) -> DiodLEDLight:
    """Create a DiodLEDLight instance with a mock controller."""
    return DiodLEDLight(mock_controller, entry)


@pytest.mark.asyncio
async def test_rgbw_mix_over_255_clamps_to_254(
    light: DiodLEDLight, mock_controller: Any
) -> None:
    """A channel whose mix exceeds 255 must reach the hardware as 254."""
    await light.async_turn_on(rgbw_color=(200, 100, 50, 100))

    # Mix: (min(255, 300), min(255, 200), min(255, 150)) = (255, 200, 150),
    # then the RGB clamp caps red at 254.
    mock_controller.get_rgb_commands.assert_called_once_with(254, 200, 150, zone=1)
    assert light._attr_rgb_color == (254, 200, 150)
    expected_cmds = [("POWER", True), ("RED", 254), ("GREEN", 200), ("BLUE", 150)]
    mock_controller.async_send_commands.assert_awaited_once_with(expected_cmds)


@pytest.mark.asyncio
async def test_rgbw_all_channels_saturated_never_send_255(
    light: DiodLEDLight, mock_controller: Any
) -> None:
    """Fully saturated RGBW (255, 255, 255, 255) must clamp to (254, 254, 254)."""
    await light.async_turn_on(rgbw_color=(255, 255, 255, 255))

    mock_controller.get_rgb_commands.assert_called_once_with(254, 254, 254, zone=1)
    assert light._attr_rgb_color == (254, 254, 254)
    # The stored state must reflect the clamped values, not the requested ones.
    sent = mock_controller.async_send_commands.await_args.args[0]
    channel_values = [val for name, val in sent if name != "POWER"]
    assert channel_values == [254, 254, 254]


@pytest.mark.asyncio
async def test_rgbw_mix_exactly_254_is_not_clamped(
    light: DiodLEDLight, mock_controller: Any
) -> None:
    """A mix landing exactly on 254 stays at 254 (boundary of the clamp)."""
    await light.async_turn_on(rgbw_color=(154, 100, 200, 100))

    # Mix: (254, 200, min(255, 300) = 255 -> clamped to 254).
    mock_controller.get_rgb_commands.assert_called_once_with(254, 200, 254, zone=1)
    assert light._attr_rgb_color == (254, 200, 254)
