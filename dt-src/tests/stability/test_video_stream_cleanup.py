"""The media proxy owns its HTTPX client until a streaming response takes over."""

import asyncio
from types import SimpleNamespace

from anyio import CancelScope, sleep
from fastapi import HTTPException
import httpx
import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["metadata", "head", "media", "handoff"])
@pytest.mark.parametrize("loss", ["event", "reset"])
async def test_client_leaving_before_video_headers_cancels_open_and_reclaims_handles(
    monkeypatch, stage, loss
):
    from starlette.requests import Request

    from deeptutor.api.routers import video_learning as video

    started = asyncio.Event()
    closed = []
    scope = {
        "type": "http",
        "method": "HEAD" if stage == "head" else "GET",
        "headers": [(b"range", b"bytes=5-")],
    }

    async def receive():
        await started.wait()
        if loss == "reset":
            raise ConnectionResetError()
        return {"type": "http.disconnect"}

    async def live_url(material_id, format_id):
        if stage in {"metadata", "head"}:
            started.set()
            try:
                await _pending()
            finally:
                await asyncio.sleep(0)
                closed.append("metadata")
        return "https://media.invalid/file", "video/mp4"

    async def close_response():
        await asyncio.sleep(0)
        closed.append("response")

    async def close_client():
        await asyncio.sleep(0)
        closed.append("client")

    async def open_media(url, mime, range_header):
        assert range_header == "bytes=5-"
        started.set()
        try:
            await _pending()
        except asyncio.CancelledError:
            if stage == "handoff":
                # The HTTP transport finished connecting while cancellation
                # was in flight and hands its resources back to the caller.
                return SimpleNamespace(aclose=close_client), SimpleNamespace(
                    status_code=206, headers={}, aiter_bytes=lambda: iter(()), aclose=close_response
                )
            await close_client()
            raise

    monkeypatch.setattr(video, "assert_learning_material", lambda mid: None)
    monkeypatch.setattr(video, "_live_stream_url", live_url)
    monkeypatch.setattr(video, "_open_upstream", open_media)
    response = await asyncio.wait_for(video.stream_video("mat", "18", Request(scope, receive)), 1)
    assert response.status_code == 499

    async def send(message):
        raise BrokenPipeError("peer left before headers")

    await asyncio.wait_for(response(scope, _pending, send), 1)
    assert closed == (
        ["metadata"]
        if stage in {"metadata", "head"}
        else ["response", "client"]
        if stage == "handoff"
        else ["client"]
    )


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


@pytest.mark.asyncio
@pytest.mark.parametrize("where", ["redirect", "handoff_response", "handoff_client"])
async def test_video_shutdown_waits_for_an_in_progress_upstream_close(monkeypatch, where):
    from starlette.requests import Request

    from deeptutor.api.routers import video_learning as video

    opened = asyncio.Event()
    closing = asyncio.Event()
    release = asyncio.Event()
    events = []
    base = "https://media.invalid"
    settings = {"invidious": {"api_base_url": base, "public_base_url": base}}

    async def close_response():
        if where != "handoff_client":
            closing.set()
            await release.wait()
        events.append("response")

    async def close_client():
        if where == "handoff_client":
            closing.set()
            await release.wait()
        events.append("client")

    async def send(request, *, stream):
        assert stream
        events.append("open")
        opened.set()
        if where != "redirect":
            try:
                await _pending()
            except asyncio.CancelledError:
                pass  # The transport delivered handles just as the browser left.
        return SimpleNamespace(
            is_redirect=where == "redirect", headers={"location": "/next"}, aclose=close_response
        )

    async def receive():
        await opened.wait()
        return {"type": "http.disconnect"}

    async def live_url(*args):
        return base + "/file", "video/mp4"

    client = SimpleNamespace(
        build_request=lambda *a, **kw: object(), send=send, aclose=close_client
    )
    monkeypatch.setattr(video, "load_video_learning_settings", lambda: settings)
    monkeypatch.setattr(video, "assert_learning_material", lambda mid: None)
    monkeypatch.setattr(video, "_live_stream_url", live_url)
    monkeypatch.setattr(video.httpx, "AsyncClient", lambda **kwargs: client)
    request = Request({"type": "http", "method": "GET", "headers": []}, receive)
    owner = asyncio.create_task(video.stream_video("mat", "18", request))
    try:
        await asyncio.wait_for(closing.wait(), 2)
        for _ in range(8):
            await asyncio.sleep(0)
        if not owner.done():
            owner.cancel("shutdown")
        for _ in range(8):
            await asyncio.sleep(0)
        assert not owner.done(), events
    finally:
        release.set()
        result = await asyncio.wait_for(asyncio.gather(owner, return_exceptions=True), 2)
    assert isinstance(result[0], asyncio.CancelledError)
    assert events == ["open", "response", "client"]
