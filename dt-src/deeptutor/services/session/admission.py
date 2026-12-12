"""Cancellation ordering for the writes that establish or unwind turn ownership."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import TypeVar

_T = TypeVar("_T")


async def finish_admission_write(operation: Awaitable[_T]) -> _T:
    """Let a bounded write settle before rollback, even on repeated cancellation.

    Cancelling a to_thread waiter cannot stop a running SQLite transaction.
    A compensating write issued too early can observe no row and lose the race.
    """
    task = asyncio.ensure_future(operation)
    cancellation = None
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError as exc:
            cancellation = exc
        except Exception:
            break  # Retrieve the exception below, preserving caller cancellation.
    if cancellation is not None:
        if not task.cancelled():
            task.exception()
        raise cancellation
    return task.result()
