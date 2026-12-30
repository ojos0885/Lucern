"""Transport-only error handling for WebSocket routers."""

from contextlib import contextmanager

from starlette.requests import ClientDisconnect
from starlette.websockets import WebSocketDisconnect


@contextmanager
def websocket_io():
    """Normalize a lost peer only around socket I/O, never around storage or model work."""
    try:
        yield
    except (ClientDisconnect, OSError) as exc:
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
