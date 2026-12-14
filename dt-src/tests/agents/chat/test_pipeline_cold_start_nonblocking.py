"""Regression tests for Task 3: non-blocking OpenAI client build in pipeline.run()
and post-home-ready background warmup isolation.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from deeptutor.agents.loop.pipeline import AgenticLoopPipeline
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.stream_bus import StreamBus


@pytest.mark.asyncio
async def test_pipeline_run_builds_openai_client_in_worker_thread_concurrently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`pipeline.run()` must run `_build_openai_client` via `asyncio.to_thread` concurrently."""
    main_thread_id = threading.get_ident()
    client_thread_ids: list[int] = []
    event_loop_ticks_during_client_build = 0
    client_started = threading.Event()
    allow_client_finish = threading.Event()
    sentinel_client = object()
    captured_loop_client: list[Any] = []

    pipeline = AgenticLoopPipeline.__new__(AgenticLoopPipeline)
    pipeline.language = "en"
    pipeline.workspace_namespace = "chat"
    pipeline._tool_view = None

    monkeypatch.setattr(pipeline, "_bind_reply_language", lambda _ctx: None)

    async def _prep_tools(_ctx: UnifiedContext) -> None:
        nonlocal event_loop_ticks_during_client_build
        # Wait until worker thread enters `_build_openai_client`, prove event loop stays responsive.
        for _ in range(50):
            if client_started.is_set():
                event_loop_ticks_during_client_build += 1
                allow_client_finish.set()
                return
            await asyncio.sleep(0.01)

    async def _prep_kb(_ctx: UnifiedContext) -> None:
        await asyncio.sleep(0)

    async def _exec_ok(_ctx: UnifiedContext) -> bool:
        return False

    def _slow_build_client() -> Any:
        client_thread_ids.append(threading.get_ident())
        client_started.set()
        allow_client_finish.wait(timeout=2.0)
        return sentinel_client

    monkeypatch.setattr(pipeline, "_prepare_deferred_tools", _prep_tools)
    monkeypatch.setattr(pipeline, "_prepare_kb_manifests", _prep_kb)
    monkeypatch.setattr(pipeline, "_exec_allowed", _exec_ok)
    monkeypatch.setattr(pipeline, "_build_openai_client", _slow_build_client)
    monkeypatch.setattr(pipeline, "_compose_enabled_tools", lambda _ctx: [])
    monkeypatch.setattr(pipeline, "_can_use_native_tool_calling", lambda: False)

    class _FakeLoop:
        def __init__(self, *, client: Any, **_kw: Any) -> None:
            captured_loop_client.append(client)

        async def run(self) -> dict[str, Any]:
            return {"response": "ok"}

    monkeypatch.setattr("deeptutor.agents.loop.agent_loop.AgentLoop", _FakeLoop)

    ctx = UnifiedContext(session_id="cold_1", user_message="hello")
    ctx.runtime.workspace = SimpleNamespace(output_dir=".")
    res = await pipeline.run(ctx, StreamBus())

    assert res == {"response": "ok"}
    assert captured_loop_client == [sentinel_client]
    assert len(client_thread_ids) == 1
    assert client_thread_ids[0] != main_thread_id
    assert event_loop_ticks_during_client_build >= 1


def test_main_desktop_warmup_imports_are_confined_to_post_home_ready_thread() -> None:
    """Warmup imports must live inside `_warm_deferred_routers`, never at top-level `api/main.py`."""
    main_py = (
        Path(__file__).resolve().parents[3] / "deeptutor" / "api" / "main.py"
    ).read_text(encoding="utf-8")
    # Never imported eagerly at top level
    top_slice = main_py.split("def _warm_deferred_routers", 1)[0]
    assert "from openai import AsyncOpenAI" not in top_slice
    assert "from deeptutor.runtime.orchestrator import ChatOrchestrator" not in top_slice
    # Present inside the post-desktop-home-ready background warmup function
    warm_slice = main_py.split("def _warm_deferred_routers", 1)[1].split("threading.Thread(", 1)[0]
    assert "from openai import AsyncOpenAI" in warm_slice
    assert "ChatOrchestrator" in warm_slice
    assert "AgenticLoopPipeline" in warm_slice
    assert "AgentLoop" in warm_slice
