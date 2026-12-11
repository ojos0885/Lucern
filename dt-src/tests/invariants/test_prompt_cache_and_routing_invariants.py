"""Compare captured provider requests across reading edits and deferred tool loads."""

from copy import deepcopy
import json

import httpx
from openai import AsyncOpenAI
import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.capabilities.reading.capability import ReadingCapability
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.registry.deferred_tools import DeferredToolLoader
from deeptutor.runtime.registry.tool_registry import get_tool_registry
from deeptutor.services.llm import prompt_cache
from deeptutor.services.llm.request_cache import compare_requests, fingerprint_request
from deeptutor.tools.builtin import LoadToolsTool


@pytest.mark.asyncio
async def test_reading_edits_and_load_tools_preserve_their_wire_prefixes(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setattr(
        "deeptutor.services.session.loaded_tools.record_loaded_tools", lambda *args: None
    )
    reading = ReadingCapability()
    annotations = ["First note"]
    monkeypatch.setattr(reading, "_material_facts", lambda *args, **kwargs: annotations[-1])
    monkeypatch.setattr(reading, "_workspace_facts", lambda *args: "")
    pipeline = AgenticChatPipeline(language="en")
    monkeypatch.setattr(pipeline, "_active_loop_capabilities", lambda ctx: (reading,))
    context = UnifiedContext(
        session_id="lesson", user_message="Read", metadata={"reading_material_id": "book"}
    )
    registry = get_tool_registry()
    core = sorted(["ask_user", "load_tools"])
    tools = registry.build_openai_schemas(core)
    loader = DeferredToolLoader(
        registry=registry,
        session_id="lesson",
        loaded=set(),
        allowed={"read_source"},
        capability_names={"read_source"},
    )
    loader.bind_live_schemas(tools)
    wire = []

    def serve(request):
        wire.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "test",
                "object": "chat.completion",
                "created": 1,
                "model": "anthropic/claude-sonnet",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "Done"},
                    }
                ],
            },
        )

    async with AsyncOpenAI(
        api_key="fixture",
        base_url="https://model.example/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(serve)),
    ) as client:

        async def send():
            stable = pipeline._build_system_prompt(core, context)
            request = {
                "model": "anthropic/claude-sonnet",
                "tools": deepcopy(tools),
                "messages": [
                    {"role": "system", "content": stable},
                    {"role": "user", "content": "Earlier question"},
                    {"role": "assistant", "content": "Saved answer"},
                    {"role": "user", "content": pipeline._runtime_snapshots["reading_state"]},
                    {"role": "user", "content": context.user_message},
                ],
            }
            with prompt_cache.cache_turn(context, core):
                prompt_cache.apply_prompt_cache_policy(request, "openrouter")
            await client.chat.completions.create(**request)

        await send()
        annotations.append("Revised note")
        await send()
        outcome = await LoadToolsTool().execute(names=["read_source"], _tool_loader=loader)
        assert outcome.success and outcome.metadata["loaded"] == ["read_source"]
        await send()

    def fingerprint(body):
        return fingerprint_request(
            body["messages"], body["tools"], {"provider": "openrouter", "model": body["model"]}
        )

    original, edited, expanded = wire
    annotation_report = compare_requests(fingerprint(original), fingerprint(edited))
    assert annotation_report["first_change"] == "history"
    assert annotation_report["shared_prefix_messages"] == 3
    assert original["messages"][:3] == edited["messages"][:3]
    assert "First note" in str(original["messages"][3]) and "Revised note" in str(
        edited["messages"][3]
    )
    tool_report = compare_requests(fingerprint(edited), fingerprint(expanded))
    assert tool_report["first_change"] == "tools" and tool_report["tools_appended"]
    assert tool_report["shared_prefix_tools"] == len(core)
    assert expanded["tools"][: len(core)] == edited["tools"]
    assert expanded["messages"] == edited["messages"]
    assert expanded["tools"][len(core) - 1]["cache_control"]["type"] == "ephemeral"
