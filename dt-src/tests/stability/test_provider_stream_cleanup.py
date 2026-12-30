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


@pytest.mark.asyncio
@pytest.mark.parametrize("exit_path", ["disconnect", "complete", "upstream_error"])
async def test_family_proxy_closes_nested_streams_before_accounting(monkeypatch, exit_path):
    from starlette.requests import ClientDisconnect

    from deeptutor.api.routers import family_proxy
    from deeptutor.services.llm import factory
    from deeptutor.services.practice import family_proxy_server as service

    streams, events, frames = [], [], []

    async def provider(**kwargs):
        owner = asyncio.current_task()
        try:
            yield "first"
            if exit_path == "disconnect":
                pytest.fail("advanced the model stream after a failed send")
            if exit_path == "upstream_error":
                raise RuntimeError("upstream unavailable")
            kwargs["outcome"].usage = {"total_tokens": 19}
        finally:
            await asyncio.sleep(0)
            events.append("closed" if asyncio.current_task() is owner else "late")

    def track(source):
        def open_stream(**kwargs):
            # Keep strong references so GC cannot hide a missing aclose().
            streams.append(source(**kwargs))
            return streams[-1]

        return open_stream

    async def send(message):
        if message["type"] == "http.response.body" and message["body"]:
            frames.append(message["body"])
            if exit_path == "disconnect":
                raise ClientDisconnect()

    parent = dict.fromkeys(
        (
            "default_model",
            "api_key",
            "base_url",
            "api_version",
            "binding",
            "extra_headers",
            "llm_network",
        )
    )
    monkeypatch.setattr(service, "_resolve_parent_llm_kwargs", lambda: parent)
    monkeypatch.setattr(
        service, "stream_parent_chat_completion", track(service.stream_parent_chat_completion)
    )
    monkeypatch.setattr(factory, "stream", track(provider))
    monkeypatch.setattr(
        service, "record_family_proxy_tokens", lambda device, n: events.append((device, n))
    )
    monkeypatch.setattr(
        family_proxy, "prepare_family_proxy_stream", lambda *_: ("local", "", [], 4, 0, 1)
    )
    response = await family_proxy.create_family_proxy_chat_completion(
        family_proxy.FamilyProxyChatCompletionRequest(
            model="local", messages=[{"role": "user", "content": "test"}], stream=True
        ),
        family_proxy.Response(),
        device=SimpleNamespace(device_id="test-device"),
    )
    try:
        await asyncio.wait_for(response({"type": "http"}, _idle, send), timeout=2)
        tokens = 19 if exit_path == "complete" else 4 + service._estimate_tokens("first")
        assert events == ["closed", ("test-device", tokens)]
        assert len(streams) == 2 and all(stream.ag_frame is None for stream in streams)
        assert b"first" in frames[0]
        if exit_path == "disconnect":
            assert len(frames) == 1
        else:
            assert frames[-1] == b"data: [DONE]\n\n"
            assert (b"upstream_error" in frames[-2]) == (exit_path == "upstream_error")
    finally:
        for source in streams:
            await source.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["socket", "http"])
@pytest.mark.parametrize("exit_path", ["send", "receive", "shutdown", "reading", "upstream"])
async def test_local_model_pull_close_failure_never_writes_to_an_aborted_stream(
    monkeypatch, failure, exit_path
):
    import httpx
    from starlette.requests import Request

    from deeptutor.api.routers.settings_domains import diagnostics
    from deeptutor.services import ollama_pull

    scope = {
        "type": "http",
        "headers": [],
        "client": ("127.0.0.1", 80),
        "asgi": {"spec_version": "2.4"},
    }
    written = asyncio.Event()
    closed = []
    bodies = []
    fault = (
        ConnectionResetError("local peer") if failure == "socket" else httpx.CloseError("closed")
    )

    async def updates(*args):
        try:
            yield "progress", {"status": "started"}
            if exit_path == "reading":
                await _idle()
        finally:
            await asyncio.sleep(0)
            closed.append(True)
            raise fault

    async def send(message):
        if message.get("body"):
            bodies.append(message["body"])
            written.set()
            if exit_path == "send":
                raise BrokenPipeError("browser left")
            if exit_path not in ("upstream", "reading"):
                await _idle()

    async def receive():
        if exit_path in ("receive", "reading"):
            await written.wait()
            return {"type": "http.disconnect"}
        await _idle()

    monkeypatch.setattr(ollama_pull, "pull_target", lambda *_: ("http://127.0.0.1", "local"))
    monkeypatch.setattr(ollama_pull, "pull_and_verify", updates)
    response = await diagnostics.pull_local_model(
        diagnostics.LocalModelPullPayload(model="local"), Request(scope, receive)
    )
    task = asyncio.create_task(response(scope, receive, send))
    try:
        await asyncio.wait_for(written.wait(), 2)
        if exit_path == "shutdown":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 2)
        else:
            await asyncio.wait_for(task, 2)
        assert closed == [True]
        assert bodies[0].startswith(b"event: progress")
        if exit_path == "upstream":
            assert len(bodies) == 2 and bodies[1].startswith(b"event: error")
        else:
            assert len(bodies) == 1
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
