"""Close an owned model or turn stream when its consumer exits early."""

from contextlib import asynccontextmanager
from typing import Any


async def close_stream(stream: Any) -> None:
    import asyncio
    import inspect
    import logging

    close = getattr(stream, "aclose", None) or getattr(stream, "close", None)
    if not callable(close):
        return
    try:
        async with asyncio.timeout(5):
            # Async generators reset ContextVars in their own consuming task.
            if inspect.isasyncgen(stream) or inspect.iscoroutinefunction(close):
                result = close()
            else:
                result = await asyncio.to_thread(close)
            if inspect.isawaitable(result):
                await result
    except Exception:
        logging.getLogger(__name__).warning("Stream teardown failed", exc_info=True)


@asynccontextmanager
async def owned_stream(stream: Any):
    try:
        yield stream
    finally:
        await close_stream(stream)
