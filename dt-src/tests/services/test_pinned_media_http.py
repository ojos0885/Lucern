"""Offline behavioral contracts for pinned HTTP and generated media."""

from __future__ import annotations

import socket
import ssl
from types import SimpleNamespace

import httpx
import pytest

from deeptutor.services import media_http as media
from deeptutor.utils import pinned_http as pinned


def fake_dns(monkeypatch, addresses):
    calls = []

    def resolve(host, port, *, type):
        calls.append((host, port))
        return [(socket.AF_INET, type, 0, "", (ip, port)) for ip in addresses.get(host, [])]

    monkeypatch.setattr(pinned.socket, "getaddrinfo", resolve)
    return calls


@pytest.mark.asyncio
async def test_public_redirect_has_one_resolution_per_hop_and_keeps_origins_separate(monkeypatch):
    dns = fake_dns(monkeypatch, {"media.example": ["8.8.8.8"], "cdn.example": ["8.8.8.8"]})
    transports = []
    calls = []

    def factory(**options):
        transports.append(options)

        def serve(request):
            calls.append(
                (request.url.host, request.headers["Host"], request.extensions["sni_hostname"])
            )
            assert "authorization" not in request.headers
            assert "cookie" not in request.headers
            if request.url.path == "/start":
                return httpx.Response(302, headers={"location": "https://cdn.example/image"})
            return httpx.Response(200, content=b"image")

        return httpx.MockTransport(serve)

    monkeypatch.setattr(media, "require_media_online", lambda: None)
    wire = pinned.PinnedAsyncTransport(route=lambda _: {"trust_env": False}, factory=factory)
    async with httpx.AsyncClient(
        transport=wire, headers={"Authorization": "fixture"}, cookies={"session": "fixture"}
    ) as client:
        result = await media.safe_download_media(client, "https://media.example/start", "image")
    assert result.content == b"image"
    assert dns == [("media.example", 443), ("cdn.example", 443)]
    assert len(transports) == 2
    assert calls == [("8.8.8.8", name, name) for name in ("media.example", "cdn.example")]


def test_sync_transport_and_connect_tls_keep_original_hostname(monkeypatch):
    dns = fake_dns(monkeypatch, {"rank.example": ["8.8.8.8"]})
    options = []

    def factory(**kwargs):
        options.append(kwargs)
        return httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "host": request.headers["host"],
                    "ip": request.url.host,
                    "sni": request.extensions["sni_hostname"],
                },
            )
        )

    proxy = "http://127.0.0.1:18443"
    wire = pinned.PinnedTransport(
        route=lambda _: {"trust_env": False, "proxy": proxy}, factory=factory
    )
    with httpx.Client(transport=wire) as client:
        result = client.get("https://rank.example:8443/v1/models")
    assert result.json() == {"host": "rank.example:8443", "ip": "8.8.8.8", "sni": "rank.example"}
    assert dns == [("rank.example", 8443)]
    assert options[0]["proxy"] == proxy
    tls = options[0]["verify"]
    assert tls.verify_mode == ssl.CERT_REQUIRED and tls.check_hostname
    stream = tls.wrap_bio(ssl.MemoryBIO(), ssl.MemoryBIO(), False, "8.8.8.8", None)
    assert stream.server_hostname == "rank.example"


@pytest.mark.parametrize("answers", [[], ["8.8.8.8", "127.0.0.1"]])
def test_unverifiable_dns_does_not_open_any_transport(monkeypatch, answers):
    fake_dns(monkeypatch, {"media.example": answers})
    wire = pinned.PinnedTransport(
        private_origin="https://media.example",
        factory=lambda **_: pytest.fail("No connection expected"),
    )
    with httpx.Client(transport=wire) as client, pytest.raises(pinned.DestinationRejected):
        client.get("https://media.example/file")


@pytest.mark.asyncio
async def test_stream_limit_without_content_length_and_response_close(monkeypatch):
    class Stream(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            yield b"book"
            yield b"cover"

        async def aclose(self):
            self.closed = True

    body = Stream()
    monkeypatch.setattr(media, "require_media_online", lambda: None)
    monkeypatch.setattr(media, "AUDIO_IMAGE_LIMIT", 6)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=body))
    ) as client:
        with pytest.raises(httpx.RequestError, match="limit"):
            await media.safe_download_media(client, "https://cdn.example/cover", "image")
    assert body.closed


@pytest.mark.asyncio
async def test_validate_task_id_rejects_whitespace() -> None:
    assert media.validate_task_id("task-123_1") == "task-123_1"
    with pytest.raises(media.GenerationProviderError, match="identifier"):
        media.validate_task_id("two words")


@pytest.mark.asyncio
async def test_speech_websocket_uses_configured_proxy_and_dns(monkeypatch):
    dns = fake_dns(monkeypatch, {"speech.example": ["8.8.8.8"]})
    proxy = "http://127.0.0.1:18443"
    monkeypatch.setattr(media, "media_route", lambda _: {"proxy": proxy, "trust_env": False})
    target, authority, name, selected, trace = await media.pinned_websocket(
        "wss://speech.example/recognize"
    )
    assert (target, authority, name, selected) == (
        "wss://8.8.8.8/recognize",
        "speech.example",
        "speech.example",
        proxy,
    )
    assert dns == [("speech.example", 443)]
    assert len(trace.on_request_redirect) == 1
