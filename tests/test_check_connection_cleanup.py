"""Tests for the connection-probe cleanup path in async_check_connection.

The controller is write-only and never answers, so a successful TCP connect
is the only reachability signal available. Closing the probe connection can
still hang or fail (a stuck FIN, a reset peer); that cleanup error must not
turn a reachable controller into "cannot_connect". The existing tests cover
the success, refused and null-byte paths only — the ``except (TimeoutError,
OSError): pass`` around ``writer.wait_closed()`` in the finally block had no
test.
"""

import asyncio
import unittest.mock
from typing import Any

import pytest

from custom_components.dmx_diodeled.dmx_controller import DiodLEDController


def _fake_writer(wait_closed_error: Exception | None) -> Any:
    """A stream writer whose wait_closed() fails like a stuck/half-open peer."""
    # StreamWriter.close() is synchronous; only wait_closed() is awaitable.
    writer = unittest.mock.MagicMock()
    writer.wait_closed = unittest.mock.AsyncMock()
    if wait_closed_error is not None:
        writer.wait_closed.side_effect = wait_closed_error
    return writer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [TimeoutError(), ConnectionResetError("closed while writing")],
)
async def test_check_connection_ignores_failing_close(
    error: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A probe connection that cannot be closed cleanly still counts as reachable.

    The connect succeeded — that is the reachability signal — so a cleanup
    failure must be swallowed, not raised as OSError (which the config flow
    would report as "cannot_connect").
    """
    writer = _fake_writer(error)

    async def fake_open(*_args: Any, **_kwargs: Any) -> tuple[Any, Any]:
        return None, writer

    monkeypatch.setattr(asyncio, "open_connection", fake_open)

    ctrl = DiodLEDController("192.0.2.1", 6454)

    # Must return without raising: the controller is reachable.
    await ctrl.async_check_connection()

    # The probe connection was closed, and the failing wait_closed ran.
    writer.close.assert_called_once()
    writer.wait_closed.assert_awaited_once()


@pytest.mark.asyncio
async def test_check_connection_releases_lock_after_failing_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The send lock must be released even when cleanup fails.

    async_check_connection holds the controller's single-connection lock;
    if a swallowed cleanup error leaked out of the finally block or skipped
    the release, every later command would deadlock behind it. A second
    check on the same controller proves the lock is free again.
    """
    writers = [_fake_writer(TimeoutError()), _fake_writer(None)]

    async def fake_open(*_args: Any, **_kwargs: Any) -> tuple[Any, Any]:
        return None, writers.pop(0)

    monkeypatch.setattr(asyncio, "open_connection", fake_open)

    ctrl = DiodLEDController("192.0.2.1", 6454)

    # Bounded so a leaked lock fails the test instead of hanging it.
    await asyncio.wait_for(ctrl.async_check_connection(), timeout=1)
    # Second probe: only completes if the first call released the lock.
    await asyncio.wait_for(ctrl.async_check_connection(), timeout=1)

    assert writers == []
