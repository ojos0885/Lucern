"""HTTP streams own their iterators until the ASGI call has finished cleanup."""

import asyncio

from anyio import BrokenResourceError, CancelScope, ClosedResourceError, EndOfStream
from starlette.requests import ClientDisconnect
from starlette.responses import StreamingResponse as StarletteStreamingResponse
from starlette.types import Message, Receive, Scope, Send
from starlette.websockets import WebSocketDisconnect


class StreamingResponse(StarletteStreamingResponse):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await super().__call__(scope, receive, send)

        closing = False

        async def write(message: Message) -> None:
            try:
                await send(message)
            except (OSError, BrokenResourceError, ClosedResourceError, EndOfStream) as exc:
                # A producer's own OSError (e.g. a failed disk read) must still surface.
                raise ClientDisconnect() from exc

        async def stream() -> None:
            nonlocal closing
            try:
                await self.stream_response(write)
            except (ClientDisconnect, WebSocketDisconnect):
                pass
            finally:
                # A failed send leaves the producer suspended at yield. Finalize it in
                # the same task so ContextVar tokens and cancel scopes remain valid.
                closing = True
                close = getattr(self.body_iterator, "aclose", None)
                if close is not None:
                    await close()

        async def watch() -> None:
            try:
                await self.listen_for_disconnect(receive)
            except (
                ClientDisconnect,
                WebSocketDisconnect,
                OSError,
                BrokenResourceError,
                ClosedResourceError,
                EndOfStream,
            ):
                pass

        # Even ASGI 2.4 needs a reader: an idle producer may never attempt another send.
        writer = asyncio.create_task(stream())
        listener = asyncio.create_task(watch())
        try:
            await asyncio.wait((writer, listener), return_when=asyncio.FIRST_COMPLETED)
        finally:
            if not closing:
                writer.cancel()
            listener.cancel()
            with CancelScope(shield=True):
                try:
                    await asyncio.gather(writer, listener, return_exceptions=True)
                    for task in (writer, listener):
                        if not task.cancelled():
                            task.result()
                finally:
                    if self.background is not None:
                        await self.background()
