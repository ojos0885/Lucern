"""HTTP streams own their iterators until the ASGI call has finished cleanup."""

import asyncio
from collections.abc import Awaitable, Callable
from contextvars import ContextVar

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from starlette.requests import ClientDisconnect, Request
from starlette.responses import StreamingResponse as StarletteStreamingResponse
from starlette.types import Message, Receive, Scope, Send
from starlette.websockets import WebSocketDisconnect

from deeptutor.api.routers._stream_cleanup import cancel_and_drain, wait_for_cleanup

_peer_lost: ContextVar[asyncio.Event | None] = ContextVar("stream_peer_lost", default=None)


async def stream_disconnected(request: Request) -> bool:
    """Share the ASGI listener. Direct iteration has no listener and still polls."""
    lost = _peer_lost.get()
    if lost is None or not isinstance(request, Request):
        return await request.is_disconnected()
    # Give the listener a turn even when the producer has buffered its next batch.
    await asyncio.sleep(0)
    return lost.is_set()


async def listen_for_peer_loss(receive: Receive) -> None:
    """Consume the remaining request messages until the transport goes away."""
    try:
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
    except (
        ClientDisconnect,
        WebSocketDisconnect,
        OSError,
        BrokenResourceError,
        ClosedResourceError,
        EndOfStream,
    ):
        return


async def _finalize(release: Callable[[], Awaitable[None]]) -> None:
    # A late disconnect must not replace an earlier producer error or cancellation.
    try:
        await release()
    except (ClientDisconnect, WebSocketDisconnect):
        pass


class StreamingResponse(StarletteStreamingResponse):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await super().__call__(scope, receive, send)

        closing = False
        lost = asyncio.Event()
        # Check early for clients that left at startup, then use larger batches.
        writes_left = 64

        async def write(message: Message) -> None:
            nonlocal writes_left
            # A producer or send can deliver a buffered result despite task
            # cancellation. Never send that result or request another chunk.
            if lost.is_set():
                raise ClientDisconnect()
            try:
                await send(message)
            except (OSError, BrokenResourceError, ClosedResourceError, EndOfStream) as exc:
                # A producer's own OSError (e.g. a failed disk read) must still surface.
                raise ClientDisconnect() from exc
            # Buffered producers and local sends may never suspend. Allow
            # both an I/O callback and the listener it wakes to run.
            writes_left -= 1
            if writes_left == 0:
                writes_left = 128
                await asyncio.sleep(0)
                await asyncio.sleep(0)
            if lost.is_set():
                raise ClientDisconnect()

        async def stream() -> None:
            nonlocal closing
            token = _peer_lost.set(lost)
            try:
                await self.stream_response(write)
            except (ClientDisconnect, WebSocketDisconnect):
                pass
            finally:
                # A failed send leaves the producer suspended at yield. Finalize it in
                # the same task so ContextVar tokens and cancel scopes remain valid.
                closing = True
                try:
                    close = getattr(self.body_iterator, "aclose", None)
                    if close is not None:
                        await _finalize(close)
                finally:
                    _peer_lost.reset(token)

        async def watch() -> None:
            await listen_for_peer_loss(receive)
            lost.set()
            # Cancel in the same loop turn. Otherwise a buffered producer may
            # see the flag, enter its own aclose(), and only then get cancelled
            # by the parent waking from wait(). The drain skips pending cancels.
            if not closing and not writer.cancelling():
                writer.cancel()

        # Even ASGI 2.4 needs a reader: an idle producer may never attempt another send.
        writer = asyncio.create_task(stream())
        listener = asyncio.create_task(watch())
        try:
            await asyncio.wait((writer, listener), return_when=asyncio.FIRST_COMPLETED)
        finally:
            if not writer.done():
                lost.set()  # Server shutdown can arrive without http.disconnect.
            try:
                await cancel_and_drain(writer, listener, finishing=(writer,) if closing else ())
                for task in (writer, listener):
                    if not task.cancelled():
                        task.result()
            finally:
                if self.background is not None:
                    await wait_for_cleanup(_finalize(self.background))
