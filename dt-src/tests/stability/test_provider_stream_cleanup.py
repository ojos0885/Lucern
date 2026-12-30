"""Closing a router's response must also close its nested provider stream."""

import asyncio
from types import SimpleNamespace

import pytest


async def _idle():
    await asyncio.Event().wait()


@pytest.mark.asyncio
async def test_preview_disconnect_awaits_inflight_provider(monkeypatch):
    from deeptutor.api.routers.settings_domains import diagnostics
    from deeptutor.services import voice
    from deeptutor.services.settings import service_preview
    from deeptutor.services.voice import discovery

    started = asyncio.Event()
    stopped = asyncio.Event()
    streams = []
    preview = service_preview.preview_events

    def track(*args):
        streams.append(preview(*args))
        return streams[-1]

    async def transcribe(*args, **kwargs):
        started.set()
        try:
            await _idle()
        finally:
            await asyncio.sleep(0)
            stopped.set()

    async def send(message):
        if message["type"] == "http.response.body":
            assert b"requesting" in message["body"]
            await started.wait()
            raise BrokenPipeError("left settings")

    def catalog():
        return SimpleNamespace(load=dict, resolve_connections=lambda value: value)

    monkeypatch.setattr(diagnostics.common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(diagnostics.common, "get_model_catalog_service", catalog)
    monkeypatch.setattr(diagnostics.common, "get_settings_draft_service", catalog)
    monkeypatch.setattr(diagnostics, "restore_catalog_secrets", lambda payload, current: payload)
    for module in (discovery, service_preview):
        monkeypatch.setattr(module, "selected_catalog", lambda draft, *args: draft)
    monkeypatch.setattr(voice, "transcribe_audio", transcribe)
    monkeypatch.setattr(service_preview, "preview_events", track)
    payload = diagnostics.ServicePreviewPayload(
        catalog={}, profile_id="draft", audio="YWJj", content_type="audio/wav"
    )

    response = await diagnostics.preview_service("stt", payload)
    try:
        await asyncio.wait_for(response({"type": "http"}, _idle, send), 2)
        assert stopped.is_set()
    finally:
        for stream in streams:
            await stream.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("peer_loss", ["send", "poll"])
async def test_sidecar_closes_llm_on_first_token_disconnect(monkeypatch, tmp_path, peer_loss):
    from deeptutor.api.routers import reading_browser_sidecar_routes as sidecar
    from deeptutor.services import session
    from deeptutor.services.llm import factory
    from deeptutor.video_learning import sidecar_rag

    events = []
    streams = []

    async def tokens():
        try:
            events.append("started")
            yield "token"
            pytest.fail("continued generation after peer loss")
        finally:
            await asyncio.sleep(0)
            events.append("closed")

    def stream(*args, **kwargs):
        streams.append(tokens())
        return streams[-1]

    async def context(**kwargs):
        return {}

    async def disconnected():
        return peer_loss == "poll" and bool(streams)

    async def send(message):
        if b"event: delta" in message.get("body", b""):
            assert peer_loss == "send"
            raise ConnectionResetError("left reading")

    reading = SimpleNamespace(_ingestion=SimpleNamespace, _assigned_material_ids=set)
    monkeypatch.setattr(sidecar, "assert_learning_surface", lambda key: None)
    monkeypatch.setattr(sidecar, "_reading", lambda: reading)
    monkeypatch.setattr(
        session,
        "get_sqlite_session_store",
        lambda: SimpleNamespace(db_path=tmp_path / "session.db"),
    )
    monkeypatch.setattr(sidecar_rag, "assemble_sidecar_rag_context", context)
    monkeypatch.setattr(factory, "stream", stream)
    response = await sidecar.ask_browser_sidecar_stream(
        sidecar.BrowserSidecarAskRequest(question="Explain this.", rag_mode="off"),
        SimpleNamespace(is_disconnected=disconnected),
    )
    try:
        await asyncio.wait_for(response({"type": "http"}, _idle, send), 2)
        assert events == ["started", "closed"]
    finally:
        for iterator in streams:
            await iterator.aclose()
