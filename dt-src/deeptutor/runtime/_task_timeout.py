"""Preserve request cancellation when a timed operation finishes concurrently."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import TypeVar

_T = TypeVar("_T")


async def wait_for_result(operation: Awaitable[_T], timeout: float | None) -> _T:
    """Use wait_for semantics without accepting a result after caller cancellation."""
    owner = asyncio.current_task()
    pending = owner.cancelling() if owner is not None else 0
    try:
        if timeout is not None and timeout <= 0:
            # A zero deadline must not run a fresh coroutine, even if the
            # operation could complete without suspending.
            result = await asyncio.wait_for(operation, timeout)
        else:
            # In 3.11 wait_for can lose an exception from a cancelled child.
            # Keep the operation and its teardown in the caller's task.
            async with asyncio.timeout(timeout):
                result = await operation
    except Exception:
        # A transport can turn cancellation into a connection error while
        # draining. It must not cause another attempt after the caller left.
        if owner is not None and owner.cancelling() > pending:
            raise asyncio.CancelledError from None
        raise
    # A transport can also return a buffered result after catching cancellation.
    if owner is not None and owner.cancelling() > pending:
        raise asyncio.CancelledError
    return result
