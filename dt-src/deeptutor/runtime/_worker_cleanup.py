"""Keep worker ownership until termination and reaping have completed."""

import asyncio
from collections.abc import Coroutine
from contextlib import nullcontext
import sys
from typing import Any


def _shield_scope():
    # Standalone workers can fail under memory pressure without ever having
    # entered an AnyIO scope. Do not load the stack just for cleanup.
    if "anyio" not in sys.modules:
        return nullcontext()
    from anyio import CancelScope

    return CancelScope(shield=True)


async def finish_worker_cleanup(stop: Coroutine[Any, Any, None]) -> None:
    # An ASGI cancel scope can be followed by direct task cancellation on
    # shutdown. Neither should free the slot or job handle while stop runs.
    with _shield_scope():
        try:
            task = asyncio.create_task(stop)
        except (MemoryError, RuntimeError):
            # The loop could not schedule the reaper. We still own the
            # child, so join it here before the caller releases its slot.
            await stop
            return
        interrupted = None
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError as exc:
                interrupted = exc
        task.result()
        if interrupted is not None:
            raise interrupted
