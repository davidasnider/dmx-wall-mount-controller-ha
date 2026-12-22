"""Tests for the post-connect failure path of DiodLEDController.async_send_commands.

test_framing.py covers the happy path and test_dmx_controller.py covers
connection failures (writer is None). These tests cover the branch where the
TCP connection opens but a later step fails: the writer must still be closed,
the throttle timestamp must NOT advance (a failed send is not a successful one),
and the original error must reach the caller even if cleanup itself fails.
"""

import time
import unittest.mock
from typing import Any

import pytest

from custom_components.dmx_diodeled.const import (
    CMD_TYPE_POWER,
    VAL_POWER_ON,
)
from custom_components.dmx_diodeled.dmx_controller import DiodLEDController


@pytest.fixture
def controller() -> DiodLEDController:
    return DiodLEDController("127.0.0.1", 8899)


def _make_writer(
    drain_error: Exception, wait_closed_error: Exception | None = None
) -> unittest.mock.AsyncMock:
    """Return a mock writer whose drain() raises drain_error."""
    writer = unittest.mock.AsyncMock()
    writer.write = unittest.mock.Mock()
    writer.close = unittest.mock.Mock()
    writer.drain.side_effect = drain_error
    if wait_closed_error is not None:
        writer.wait_closed.side_effect = wait_closed_error
    return writer


@pytest.mark.asyncio
@unittest.mock.patch("asyncio.open_connection")
async def test_drain_failure_closes_writer_and_reraises_original_error(
    mock_open_connection: Any, controller: DiodLEDController
) -> None:
    """A failed drain must close the half-open connection and re-raise as-is."""
    boom = ConnectionRefusedError("drain failed")
    writer = _make_writer(boom)
    mock_open_connection.return_value = (unittest.mock.AsyncMock(), writer)

    with pytest.raises(ConnectionRefusedError) as exc_info:
        await controller.async_send_command(CMD_TYPE_POWER, VAL_POWER_ON)

    # The error must be re-raised unchanged (not wrapped as OSError, which is
    # reserved for null-byte hosts) and the writer must have been cleaned up.
    assert exc_info.value is boom
    writer.close.assert_called_once()
    writer.wait_closed.assert_awaited_once()


@pytest.mark.asyncio
@unittest.mock.patch("asyncio.open_connection")
async def test_drain_failure_does_not_advance_throttle_timestamp(
    mock_open_connection: Any, controller: DiodLEDController
) -> None:
    """_last_send_time must only advance after a fully successful send."""
    writer = _make_writer(OSError("drain failed"))
    mock_open_connection.return_value = (unittest.mock.AsyncMock(), writer)

    # Sentinel value: if the failure path advanced it, this assert fails. It must
    # be in the past: time.monotonic() is the uptime on Linux, so a fixed value
    # makes the throttle sleep for hours on a freshly booted CI runner.
    sentinel = time.monotonic() - 3600.0
    controller._last_send_time = sentinel

    with pytest.raises(OSError):
        await controller.async_send_command(CMD_TYPE_POWER, VAL_POWER_ON)

    assert controller._last_send_time == sentinel


@pytest.mark.asyncio
@unittest.mock.patch("asyncio.open_connection")
async def test_cleanup_failure_does_not_mask_original_error(
    mock_open_connection: Any, controller: DiodLEDController
) -> None:
    """If wait_closed() also fails during cleanup, the drain error must win."""
    original = OSError("drain failed")
    writer = _make_writer(original, wait_closed_error=TimeoutError())
    mock_open_connection.return_value = (unittest.mock.AsyncMock(), writer)

    with pytest.raises(OSError) as exc_info:
        await controller.async_send_command(CMD_TYPE_POWER, VAL_POWER_ON)

    # The TimeoutError from cleanup must be swallowed; the caller sees the
    # original drain failure, not the cleanup error.
    assert exc_info.value is original
