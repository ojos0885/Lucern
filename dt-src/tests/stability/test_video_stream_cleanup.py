"""The media proxy owns its HTTPX client until a streaming response takes over."""

import asyncio
from types import SimpleNamespace

from anyio import CancelScope, sleep
from fastapi import HTTPException
import httpx
import pytest


async def _pending():
    await asyncio.Event().wait()


@pytest.mark.asyncio
@pytest.mark.parametrize("while_redirecting", [False, True])
async def test_cancel_during_upstream_open_closes_client(monkeypatch, while_redirecting):
    from deeptutor.api.routers import video_learning as video

    events = []
    base = "https://media.invalid"
    settings = {"invidious": {"api_base_url": base, "public_base_url": base}}
    monkeypatch.setattr(video, "load_video_learning_settings", lambda: settings)

    async def close_redirect():
        events.append("redirect")
        scope.cancel()
        await sleep(0)

    async def send(request, *, stream):
        assert stream is True
        if while_redirecting:
            return SimpleNamespace(
                is_redirect=True, headers={"location": "/next"}, aclose=close_redirect
            )
        scope.cancel()
        await sleep(0)

    async def close():
        await sleep(0)
        events.append("client")

    client = SimpleNamespace(build_request=lambda *a, **kw: object(), send=send, aclose=close)
    monkeypatch.setattr(video.httpx, "AsyncClient", lambda **kw: client)

    with CancelScope() as scope:
        await video._open_upstream(base + "/file", "video/mp4", "bytes=2-")
    assert scope.cancelled_caught
    assert events == (["redirect", "client"] if while_redirecting else ["client"])


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["headers", "body", "status", "invalid-header"])
@pytest.mark.parametrize("close_error", [False, True])
async def test_video_disconnection_releases_response_then_client(monkeypatch, stage, close_error):
    from deeptutor.api.routers import video_learning as video

    events = []

    async def stream():
        try:
            yield b"video"
            await _pending()
        finally:
            events.append("iterator")

    async def close_response():
        events.append("response")
        if close_error:
            raise httpx.CloseError("peer reset")

    async def close_client():
        await asyncio.sleep(0)
        events.append("client")

    async def live_url(material_id, format_id):
        return "https://media.invalid/file", "video/mp4"

    async def upstream(url, mime, range_header):
        assert range_header == "bytes=0-"
        client = SimpleNamespace(aclose=close_client)
        response = SimpleNamespace(
            headers={"etag": "雪"} if stage == "invalid-header" else {},
            status_code=503 if stage == "status" else 206,
            aiter_bytes=stream,
            aclose=close_response,
        )
        return client, response

    async def send(message):
        if stage == "headers" or message["type"] == "http.response.body":
            raise BrokenPipeError("gone")

    monkeypatch.setattr(video, "assert_learning_material", lambda mid: None)
    monkeypatch.setattr(video, "_live_stream_url", live_url)
    monkeypatch.setattr(video, "_open_upstream", upstream)
    request = SimpleNamespace(headers={"range": "bytes=0-"}, method="GET")

    if stage in {"status", "invalid-header"}:
        with pytest.raises(HTTPException) as exc:
            await video.stream_video("mat", "18", request)
        assert exc.value.status_code == (503 if stage == "status" else 500)
    else:
        response = await video.stream_video("mat", "18", request)
        scope = {"type": "http", "asgi": {"spec_version": "2.4"}}
        await asyncio.wait_for(response(scope, _pending, send), 1)

    assert events == (["iterator"] if stage == "body" else []) + ["response", "client"]
