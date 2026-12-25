"""Tests for the command queue in DiodLEDController and how the entities use it.

The hardware takes one command per TCP connection with a delay between them, so
these tests use a fake connection that records each command, and block it where
a test needs commands to pile up.
"""

import asyncio
import types
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.dmx_diodeled import dmx_controller
from custom_components.dmx_diodeled.const import (
    CMD_TYPE_BLUE,
    CMD_TYPE_BRIGHTNESS,
    CMD_TYPE_EFFECT,
    CMD_TYPE_EFFECT_STOP,
    CMD_TYPE_GREEN,
    CMD_TYPE_POWER,
    CMD_TYPE_RED,
    CMD_TYPE_SPEED,
)
from custom_components.dmx_diodeled.dmx_controller import DiodLEDController
from custom_components.dmx_diodeled.light import DiodLEDLight
from custom_components.dmx_diodeled.number import DiodLEDSpeed

NAMES = {
    tuple(CMD_TYPE_BRIGHTNESS): "bri",
    tuple(CMD_TYPE_RED): "r",
    tuple(CMD_TYPE_GREEN): "g",
    tuple(CMD_TYPE_BLUE): "b",
    tuple(CMD_TYPE_SPEED): "speed",
}


def describe(packet: bytes) -> str:
    """Turn a packet into e.g. "1:on" or "2:r=10" (zone:command)."""
    # Byte 6 is the zone bitmask: 1, 2, 4 for zones 1, 2, 3.
    zone, cmd_type, val = packet[5].bit_length(), tuple(packet[6:8]), packet[8]
    if cmd_type == tuple(CMD_TYPE_POWER):
        name = "on" if val == 0xAB else "off"
    elif cmd_type == tuple(CMD_TYPE_EFFECT):
        name = f"effect={val:#x}"
    elif cmd_type == tuple(CMD_TYPE_EFFECT_STOP):
        name = "stop"
    else:
        name = f"{NAMES[cmd_type]}={val}"
    return f"{zone}:{name}"


class FakeHardware:
    """Record commands; connections wait while the gate is closed."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.gate = asyncio.Event()
        self.gate.set()
        self.fail_on: Callable[[str], bool] = lambda command: False
        self.on_sent: Callable[[str], None] = lambda command: None

    async def open_connection(self, host: Any, port: Any) -> tuple[Any, Any]:
        await self.gate.wait()

        def write(packet: bytes) -> None:
            command = describe(packet)
            if self.fail_on(command):
                raise OSError("no route")
            self.sent.append(command)
            self.on_sent(command)

        writer = MagicMock()
        writer.write.side_effect = write
        writer.drain = AsyncMock()
        writer.wait_closed = AsyncMock()
        return MagicMock(), writer


@pytest.fixture
def controller() -> DiodLEDController:
    return DiodLEDController("192.0.2.10", 8899)


@pytest.fixture
def hardware(monkeypatch: pytest.MonkeyPatch) -> FakeHardware:
    fake = FakeHardware()
    monkeypatch.setattr("asyncio.open_connection", fake.open_connection)
    monkeypatch.setattr(dmx_controller, "THROTTLE_DELAY", 0.0)
    return fake


@pytest.fixture
def entry() -> Any:
    return types.SimpleNamespace(
        entry_id="e",
        data={"host": "192.0.2.10", "name": "X"},
        options={},
        unique_id=None,
    )


@pytest.fixture
def light(controller: DiodLEDController, entry: Any) -> DiodLEDLight:
    return DiodLEDLight(controller, entry)


async def start(*coros: Any) -> list[asyncio.Task[Any]]:
    """Start calls in order and let them queue their commands."""
    tasks = []
    for coro in coros:
        tasks.append(asyncio.ensure_future(coro))
        for _ in range(5):
            await asyncio.sleep(0)
    return tasks


@pytest.mark.asyncio
async def test_burst_sends_only_first_and_newest_color(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    """A slider drag must not replay every intermediate color."""
    hardware.gate.clear()
    tasks = await start(*(light.async_turn_on(rgb_color=(i, i, i)) for i in range(20)))
    hardware.gate.set()
    await asyncio.gather(*tasks)

    assert hardware.sent == [
        *("1:on", "1:r=0", "1:g=0", "1:b=0"),
        *("1:on", "1:r=19", "1:g=19", "1:b=19"),
    ]
    assert light._attr_rgb_color == (19, 19, 19)


@pytest.mark.asyncio
async def test_constant_stream_still_finishes_batches(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    """New colors arriving with every packet must not starve green and blue."""
    tasks: list[asyncio.Task[None]] = []

    def queue_another(command: str) -> None:
        if len(tasks) < 12:
            color = (len(tasks),) * 3
            tasks.append(asyncio.ensure_future(light.async_turn_on(rgb_color=color)))

    hardware.on_sent = queue_another
    await light.async_turn_on(rgb_color=(100, 100, 100))
    await asyncio.gather(*tasks)

    names = [command.split("=")[0] for command in hardware.sent]
    assert len(names) % 4 == 0
    assert names == ["1:on", "1:r", "1:g", "1:b"] * (len(names) // 4)
    assert hardware.sent[-1] == "1:b=11"


@pytest.mark.asyncio
async def test_overlapping_calls_keep_each_others_changes(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    """Regression: a color call overwrote the brightness of an overlapping call."""
    await asyncio.gather(
        light.async_turn_on(brightness=50), light.async_turn_on(rgb_color=(1, 2, 3))
    )

    assert light._attr_brightness == 50
    assert light._attr_rgb_color == (1, 2, 3)
    # Both calls fit in one batch, with a single power-on.
    assert hardware.sent == ["1:on", "1:bri=2", "1:r=1", "1:g=2", "1:b=3"]


@pytest.mark.asyncio
async def test_power_off_goes_first_and_color_returns_at_power_on(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    """Off cancels the rest of the batch; the unsent color is not lost."""
    hardware.gate.clear()
    tasks = await start(
        light.async_turn_on(rgb_color=(1, 2, 3)),
        light.async_turn_on(brightness=255),
        light.async_turn_off(),
    )
    hardware.gate.set()
    await asyncio.gather(*tasks)

    # The first command was already on its way when the off arrived.
    assert hardware.sent == ["1:on", "1:off"]
    assert light._attr_is_on is False
    assert light._attr_rgb_color == (1, 2, 3)

    hardware.sent.clear()
    await light.async_turn_on()
    assert hardware.sent[0] == "1:on"
    assert sorted(hardware.sent[1:]) == ["1:b=3", "1:bri=8", "1:g=2", "1:r=1"]

    # They are sent once, not with every later power-on.
    hardware.sent.clear()
    await light.async_turn_on()
    assert hardware.sent == ["1:on"]


@pytest.mark.asyncio
async def test_new_color_wins_over_color_kept_by_power_off(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    hardware.gate.clear()
    tasks = await start(
        light.async_turn_on(rgb_color=(1, 1, 1)),
        light.async_turn_on(rgb_color=(2, 2, 2)),
        light.async_turn_off(),
        light.async_turn_on(rgb_color=(3, 3, 3)),
    )
    hardware.gate.set()
    await asyncio.gather(*tasks)

    assert hardware.sent == ["1:on", "1:off", "1:on", "1:r=3", "1:g=3", "1:b=3"]
    assert light._attr_is_on is True
    assert light._attr_rgb_color == (3, 3, 3)


@pytest.mark.asyncio
async def test_power_off_passes_other_zones(
    hardware: FakeHardware, controller: DiodLEDController, entry: Any
) -> None:
    """Off in zone 2 is sent before the rest of zone 1, which then continues."""
    one, two = (DiodLEDLight(controller, entry, zone) for zone in (1, 2))
    hardware.gate.clear()
    tasks = await start(one.async_turn_on(rgb_color=(1, 2, 3)), two.async_turn_off())
    hardware.gate.set()
    await asyncio.gather(*tasks)

    assert hardware.sent == ["1:on", "2:off", "1:r=1", "1:g=2", "1:b=3"]


COLOR = ["1:r=1", "1:g=2", "1:b=3"]


@pytest.mark.asyncio
async def test_effect_off_replaces_an_effect_that_is_still_queued(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    """The effect must not start at all, and the light stays on."""
    light._attr_rgb_color = (1, 2, 3)
    hardware.gate.clear()
    tasks = await start(
        light.async_turn_on(),
        light.async_turn_on(effect="Rainbow"),
        light.async_turn_on(effect="off"),
    )
    hardware.gate.set()
    await asyncio.gather(*tasks)

    assert light._attr_effect is None
    assert light._attr_is_on is True
    assert hardware.sent == ["1:on", "1:on", "1:stop", *COLOR]


@pytest.mark.asyncio
async def test_newest_effect_wins(hardware: FakeHardware, light: DiodLEDLight) -> None:
    hardware.gate.clear()
    tasks = await start(
        light.async_turn_on(),
        light.async_turn_on(effect="Rainbow"),
        light.async_turn_on(effect="off"),
        light.async_turn_on(effect="RGB Jump"),
    )
    hardware.gate.set()
    await asyncio.gather(*tasks)

    assert light._attr_effect == "RGB Jump"
    assert hardware.sent[-1] == "1:effect=0x1c"
    assert "1:stop" not in hardware.sent


@pytest.mark.asyncio
async def test_effect_off_keeps_a_color_that_is_still_queued(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    """The color sent after the stop is the requested one, not the stored one."""
    hardware.gate.clear()
    tasks = await start(
        light.async_turn_on(rgb_color=(1, 2, 3), effect="Rainbow"),
        light.async_turn_on(effect="off"),
    )
    hardware.gate.set()
    await asyncio.gather(*tasks)

    assert hardware.sent[-3:] == COLOR
    assert light._attr_rgb_color == (1, 2, 3)
    assert light._attr_effect is None


@pytest.mark.asyncio
async def test_stop_dropped_by_power_off_is_sent_at_power_on(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    """The hardware resumes an effect at power-on, so the stop must not be lost."""
    await light.async_turn_on(rgb_color=(1, 2, 3), effect="Rainbow")
    hardware.sent.clear()
    hardware.gate.clear()
    tasks = await start(light.async_turn_on(effect="off"), light.async_turn_off())
    hardware.gate.set()
    await asyncio.gather(*tasks)
    assert hardware.sent == ["1:on", "1:off"]
    assert light._attr_effect is None

    hardware.sent.clear()
    await light.async_turn_on()
    # Stop goes before the color, or it would freeze the effect's color.
    assert hardware.sent == ["1:on", "1:stop", *COLOR]


@pytest.mark.asyncio
async def test_effect_cleared_while_off_is_stopped_at_power_on(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    await light.async_turn_on(rgb_color=(1, 2, 3), effect="Rainbow")
    await light.async_turn_off()
    hardware.sent.clear()

    await light.async_turn_on(effect="off")
    assert hardware.sent == []
    assert light._attr_is_on is False

    await light.async_turn_on()
    assert hardware.sent == ["1:on", "1:stop", *COLOR]

    # Only once.
    hardware.sent.clear()
    await light.async_turn_on()
    assert hardware.sent == ["1:on"]


@pytest.mark.asyncio
async def test_effect_resumes_after_plain_off_and_on(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    """The hardware resumes the effect, so Home Assistant keeps showing it."""
    await light.async_turn_on(effect="Rainbow")
    await light.async_turn_off()
    hardware.sent.clear()
    await light.async_turn_on()

    assert hardware.sent == ["1:on"]
    assert light._attr_effect == "Rainbow"


@pytest.mark.asyncio
async def test_failure_reaches_callers_and_queue_recovers(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    hardware.fail_on = lambda command: command == "1:g=2"
    results = await asyncio.gather(
        light.async_turn_on(),
        light.async_turn_on(rgb_color=(1, 2, 3)),
        return_exceptions=True,
    )

    # The plain power-on arrived; the color call did not complete.
    assert results[0] is None
    assert isinstance(results[1], HomeAssistantError)
    assert light._attr_is_on is True
    assert light._attr_rgb_color == (254, 254, 254)
    assert "1:b=3" not in hardware.sent

    hardware.fail_on = lambda command: False
    await light.async_turn_on(rgb_color=(4, 5, 6))
    assert light._attr_rgb_color == (4, 5, 6)


@pytest.mark.asyncio
async def test_kept_color_survives_a_failed_power_on(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    hardware.gate.clear()
    tasks = await start(
        light.async_turn_on(rgb_color=(1, 2, 3)), light.async_turn_off()
    )
    hardware.gate.set()
    await asyncio.gather(*tasks)

    hardware.fail_on = lambda command: True
    with pytest.raises(HomeAssistantError):
        await light.async_turn_on()

    hardware.fail_on = lambda command: False
    hardware.sent.clear()
    await light.async_turn_on()
    assert hardware.sent == ["1:on", "1:r=1", "1:g=2", "1:b=3"]


@pytest.mark.asyncio
async def test_cancelled_call_still_updates_state(
    hardware: FakeHardware, light: DiodLEDLight
) -> None:
    """A script restart cancels the call, but its commands are still sent."""
    hardware.gate.clear()
    (task,) = await start(light.async_turn_on(rgb_color=(1, 2, 3)))
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    hardware.gate.set()
    await light._controller._worker
    for _ in range(5):
        await asyncio.sleep(0)

    assert hardware.sent == ["1:on", "1:r=1", "1:g=2", "1:b=3"]
    assert light._attr_rgb_color == (1, 2, 3)


@pytest.mark.asyncio
async def test_speed_slider_keeps_newest_value(
    hardware: FakeHardware, controller: DiodLEDController, entry: Any
) -> None:
    speed = DiodLEDSpeed(controller, entry)
    hardware.gate.clear()
    tasks = await start(*(speed.async_set_native_value(v) for v in (1, 2, 3, 9)))
    hardware.gate.set()
    await asyncio.gather(*tasks)

    assert hardware.sent == ["1:speed=1", "1:speed=9"]
    assert speed._attr_native_value == 9


@pytest.mark.asyncio
async def test_close_drops_queue_and_rejects_new_commands(
    hardware: FakeHardware, light: DiodLEDLight, controller: DiodLEDController
) -> None:
    hardware.gate.clear()
    (task,) = await start(light.async_turn_on(rgb_color=(1, 2, 3)))
    (closing,) = await start(controller.async_close())
    # The command on its way is finished first: one connection at a time.
    assert not closing.done()
    hardware.gate.set()
    await closing

    with pytest.raises(HomeAssistantError, match="closed"):
        await task
    with pytest.raises(HomeAssistantError, match="closed"):
        await light.async_turn_off()
    assert hardware.sent == ["1:on"]


@pytest.mark.asyncio
async def test_invalid_command_queues_nothing(
    hardware: FakeHardware, controller: DiodLEDController
) -> None:
    with pytest.raises(ValueError, match="zone must be one of"):
        await controller.async_send_commands(
            [(CMD_TYPE_RED, 1, 1), (CMD_TYPE_RED, 1, 999)]
        )
    assert controller._pending == {}
    assert hardware.sent == []
