"""Direct tests for entity.async_run_to_completion.

The light and number entities route their final state update through this
helper so that a cancelled service call (for example, a script restart) still
finishes the state update belonging to commands that were already queued.
The cancellation branch has no other coverage: its done callback must consume
a late failure so asyncio does not log "Task exception was never retrieved".
"""

import asyncio
import gc
import logging
from typing import Any

import pytest

from custom_components.dmx_diodeled.entity import async_run_to_completion


@pytest.mark.asyncio
async def test_coroutine_runs_to_completion() -> None:
    finished: list[bool] = []

    async def work() -> None:
        await asyncio.sleep(0)
        finished.append(True)

    await async_run_to_completion(work())

    assert finished == [True]


@pytest.mark.asyncio
async def test_failure_of_the_coroutine_is_reraised() -> None:
    """A failed state update must reach the caller, not vanish."""

    async def work() -> None:
        raise ValueError("send failed")

    with pytest.raises(ValueError, match="send failed"):
        await async_run_to_completion(work())


@pytest.mark.asyncio
async def test_cancellation_lets_the_coroutine_finish() -> None:
    """A cancelled caller must not cancel the state update it started."""
    finished: list[bool] = []

    async def work() -> None:
        await asyncio.sleep(0)
        finished.append(True)

    task = asyncio.ensure_future(async_run_to_completion(work()))
    await asyncio.sleep(0)  # let the helper reach its wait
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    # The inner coroutine keeps running to completion after the cancellation.
    for _ in range(10):
        if finished:
            break
        await asyncio.sleep(0)

    assert finished == [True]


@pytest.mark.asyncio
async def test_failure_after_cancellation_is_not_reported_as_unretrieved(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Nobody is left to receive a late failure; the callback consumes it."""
    caplog.set_level(logging.ERROR)
    handler_calls: list[dict[str, Any]] = []
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(lambda _loop, context: handler_calls.append(context))

    inner: list[asyncio.Task[Any]] = []

    async def work() -> None:
        inner.append(asyncio.current_task())
        await asyncio.sleep(0)
        raise RuntimeError("late failure")

    task = asyncio.ensure_future(async_run_to_completion(work()))
    await asyncio.sleep(0)  # let the helper reach its wait
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    (late,) = inner
    for _ in range(10):
        if late.done():
            break
        await asyncio.sleep(0)
    assert late.done() and not late.cancelled()

    # Drop every reference so the task is finalized now. Without the done
    # callback, asyncio would report "Task exception was never retrieved"
    # through the loop's exception handler (and caplog) at that point.
    del task
    inner.clear()
    for _ in range(5):
        await asyncio.sleep(0)
    del late
    gc.collect()

    assert handler_calls == []
    assert "never retrieved" not in caplog.text
