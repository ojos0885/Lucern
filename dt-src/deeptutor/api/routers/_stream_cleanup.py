"""Drain request-owned tasks without cancelling their async finalizers twice."""

import asyncio
from collections.abc import Awaitable, Container
from typing import Any

from anyio import CancelScope


async def wait_for_cleanup(cleanup: Awaitable[Any]) -> None:
    # AnyIO shields repeated scope cancellation. Direct Task.cancel() (e.g.
    # server shutdown after a lost peer) also needs an asyncio shield. Defer
    # that cancellation until the existing cleanup has actually finished.
    with CancelScope(shield=True):
        pending = asyncio.ensure_future(cleanup)
        interrupted = None
        while not pending.done():
            try:
                await asyncio.shield(pending)
            except asyncio.CancelledError as exc:
                interrupted = exc
        pending.result()
        if interrupted is not None:
            raise interrupted


async def cancel_and_drain(
    *tasks: asyncio.Future[Any], finishing: Container[asyncio.Future[Any]] = ()
) -> None:
    for task in tasks:
        if task in finishing or (isinstance(task, asyncio.Task) and task.cancelling()):
            continue
        task.cancel()
    if tasks:
        await wait_for_cleanup(asyncio.gather(*tasks, return_exceptions=True))
