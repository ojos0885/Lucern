"""Transport-only error handling for WebSocket routers."""

import asyncio
from collections.abc import Coroutine
from contextlib import contextmanager, suppress
from typing import Any, TypeVar

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from starlette.requests import ClientDisconnect
from starlette.websockets import WebSocket, WebSocketDisconnect

from deeptutor.api.routers._stream_cleanup import cancel_and_drain

T = TypeVar("T")
_CLOSE_TIMEOUT_SECONDS = 2.0


@contextmanager
def websocket_io():
    """Normalize a lost peer only around socket I/O, never around storage or model work."""
    try:
        yield
    except (
        ClientDisconnect,
        OSError,
        BrokenResourceError,
        ClosedResourceError,
        EndOfStream,
    ) as exc:
        raise WebSocketDisconnect(code=1006) from exc
    except RuntimeError as exc:
        if not str(exc).startswith(
            (
                'Cannot call "send" once a close message has been sent',
                'Cannot call "receive" once a disconnect message has been received',
                "Unexpected ASGI message 'websocket.send', after sending 'websocket.close'",
                "Unexpected ASGI message 'websocket.close', after sending 'websocket.close'",
                "Unexpected ASGI message 'websocket.accept', after sending 'websocket.close'",
            )
        ):
            raise
        raise WebSocketDisconnect(code=1006) from exc


async def finish_websocket(websocket: WebSocket) -> None:
    """A final close frame must not hold the request's identity indefinitely."""
    with suppress(WebSocketDisconnect), websocket_io():
        async with asyncio.timeout(_CLOSE_TIMEOUT_SECONDS):
            await websocket.close()


async def run_until_disconnect(
    websocket: WebSocket,
    work: Coroutine[Any, Any, T],
    *,
    send_failed: asyncio.Future[None] | None = None,
) -> T:
    """After a one-request socket's initial JSON, only peer loss is actionable."""

    async def watch() -> None:
        with websocket_io():
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    return

    # JSON-only adapters report disconnects on send. ASGI sockets can also notify
    # us while the upstream model is idle, well before its next token or timeout.
    monitors: list[asyncio.Future[None]] = []
    if callable(getattr(websocket, "receive", None)):
        monitors.append(asyncio.create_task(watch()))
    if send_failed is not None:
        monitors.append(send_failed)
    if not monitors:
        return await work
    request = asyncio.create_task(work)
    tasks = [request, *monitors]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for monitor in monitors:
            if monitor in done:
                monitor.result()
                raise WebSocketDisconnect(code=1006)
        return request.result()
    finally:
        await cancel_and_drain(*tasks)
