from copy import deepcopy
from time import time
from types import SimpleNamespace

import pytest

from deeptutor.core.context import UnifiedContext
from deeptutor.services.llm import prompt_cache


@pytest.mark.asyncio
async def test_previous_turn_time_uses_the_selected_sqlite_branch(tmp_path):
    from deeptutor.services.session.context_builder import ContextBuilder
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store = SQLiteSessionStore(tmp_path / "history.db")
    sid = (await store.create_session())["id"]
    left = await store.add_message(sid, "user", "left question", parent_message_id=None)
    reply = await store.add_message(sid, "assistant", "left answer", parent_message_id=left)
    right = await store.add_message(sid, "user", "right question", parent_message_id=None)
    with store._connect() as conn:
        conn.executemany(
            "UPDATE messages SET created_at=? WHERE id=?", [(110, left), (120, reply), (210, right)]
        )
    cfg = SimpleNamespace(model="fixture", max_tokens=1000, context_window=12000, binding="openai")
    builder = ContextBuilder(store=store)
    branch = await builder.build(session_id=sid, llm_config=cfg, leaf_message_id=reply)
    latest = await builder.build(session_id=sid, llm_config=cfg)
    assert branch.previous_user_turn_at == 110
    assert latest.previous_user_turn_at == 210
    assert all("created_at" not in item for item in branch.conversation_history)


def schema(name):
    return {
        "type": "function",
        "function": {"name": name, "parameters": {"type": "object", "properties": {}}},
    }


def conversation():
    return [
        {"role": "system", "content": "Persistent course policy. " * 1400},
        {"role": "user", "content": "Earlier question"},
        {"role": "assistant", "content": "Answer that was saved"},
        {"role": "user", "content": "Updated annotations"},
        {"role": "user", "content": "Current question"},
    ]


def test_new_deferred_tool_and_new_notes_preserve_the_marked_core_and_durable_history():
    context = UnifiedContext(
        session_id="session", user_message="read", active_capability="immersive_reading"
    )
    context.runtime.previous_user_turn_at = time() - 360
    before = {
        "model": "anthropic/claude-sonnet",
        "messages": conversation(),
        "tools": [schema("read"), schema("write")],
    }
    untouched = deepcopy(before)
    after = deepcopy(before)
    after["tools"].append(schema("additional_lookup"))
    after["messages"][-2]["content"] = "Changed annotations"
    with prompt_cache.cache_turn(context, ["read", "write"]):
        prompt_cache.apply_prompt_cache_policy(before, "openrouter")
        prompt_cache.apply_prompt_cache_policy(after, "openrouter")
    assert after["tools"][:2] == before["tools"]
    assert [i for i, item in enumerate(after["tools"]) if "cache_control" in item] == [1]
    assert after["messages"][:3] == before["messages"][:3]
    for i in [0, 2, 4]:
        assert before["messages"][i]["content"][-1]["cache_control"] == {
            "type": "ephemeral",
            "ttl": "1h",
        }
    assert after["messages"][3]["content"] == "Changed annotations"
    assert untouched["messages"][2]["content"] == "Answer that was saved"


def test_native_anthropic_preserves_durable_breakpoint_before_merging_consecutive_user_messages():
    from deeptutor.services.llm.provider_core.anthropic_provider import AnthropicProvider

    provider = AnthropicProvider(api_key="fixture", binding="custom_anthropic")
    request = provider._build_kwargs(conversation(), [schema("read")], None, 128, 0.2, None, None)
    assert [message["role"] for message in request["messages"]] == ["user", "assistant", "user"]
    assistant = request["messages"][1]["content"][-1]
    assert assistant == {
        "type": "text",
        "text": "Answer that was saved",
        "cache_control": {"type": "ephemeral"},
    }
    tail = request["messages"][-1]["content"]
    assert "cache_control" not in tail[0]
    assert tail[-1]["cache_control"] == {"type": "ephemeral"}
    assert request["system"][0]["cache_control"] == request["tools"][0]["cache_control"]


@pytest.mark.parametrize(
    "binding, model",
    [("openrouter", "anthropic/claude"), ("openai", "gpt-5"), ("dashscope", "qwen-plus")],
)
def test_short_single_call_has_no_cache_fields(binding, model):
    kwargs = {"model": model, "messages": [{"role": "user", "content": "short question"}]}
    baseline = deepcopy(kwargs)
    prompt_cache.apply_prompt_cache_policy(kwargs, binding)
    assert kwargs == baseline


def test_long_qwen_and_unknown_compat_routes_use_their_supported_wire_formats():
    kwargs = {"model": "qwen-plus", "messages": conversation(), "tools": [schema("read")]}
    original = deepcopy(kwargs)
    prompt_cache.apply_prompt_cache_policy(kwargs, "custom")
    assert kwargs == original
    prompt_cache.apply_prompt_cache_policy(kwargs, "dashscope")
    assert kwargs["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert kwargs["tools"] == original["tools"]


def test_openai_cache_key_is_stable_for_a_turn_and_scoped_to_the_account_and_session(monkeypatch):
    account = SimpleNamespace(id="first-account")
    monkeypatch.setattr("deeptutor.multi_user.context.get_current_user_or_none", lambda: account)

    def key(sid, tail):
        messages = conversation()
        messages[-1]["content"] = tail
        kwargs = {"model": "gpt-5", "messages": messages}
        prompt_cache.apply_prompt_cache_policy(kwargs, "openai", session_id=sid)
        assert kwargs["messages"] == messages
        return kwargs["prompt_cache_key"]

    first = key("first-session", "hello")
    assert first == key("first-session", "another topic")
    assert first != key("second-session", "hello")
    account.id = "other-account"
    assert first != key("first-session", "hello")
    assert "session" not in first and "account" not in first


@pytest.mark.asyncio
async def test_specific_gateway_rejection_retries_once_without_dropping_application_schema_fields():
    class Rejected(Exception):
        status_code = 400
        body = {"error": "unsupported field cache_control"}

    request = {"model": "anthropic/claude", "messages": conversation(), "tools": [schema("read")]}
    request["tools"][0]["function"]["parameters"]["properties"]["cache_control"] = {
        "type": "string"
    }
    prompt_cache.apply_prompt_cache_policy(request, "openrouter")
    calls = []

    async def create(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise Rejected()
        return "ok"

    assert await prompt_cache.create_with_cache_fallback(create, request) == "ok"
    assert len(calls) == 2 and "cache_control" not in calls[1]["tools"][0]
    assert "cache_control" in calls[1]["tools"][0]["function"]["parameters"]["properties"]
    assert "cache_control" in request["messages"][0]["content"][0]


def test_reading_annotation_updates_leave_static_playbook_and_tool_manifest_stable(monkeypatch):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.capabilities.reading.capability import ReadingCapability

    reading = ReadingCapability()
    values = {"annotation": "annotation A"}
    monkeypatch.setattr(reading, "_material_facts", lambda *args, **kwargs: values["annotation"])
    monkeypatch.setattr(reading, "_workspace_facts", lambda *args: "")
    pipeline = AgenticChatPipeline(language="en")
    monkeypatch.setattr(pipeline, "_active_loop_capabilities", lambda ctx: (reading,))
    monkeypatch.setattr(
        pipeline,
        "_tool_manifest",
        lambda tools, *, concise=False: "compact" if concise else "full manifest",
    )
    context = UnifiedContext(
        user_message="explain", metadata={"reading_material_id": "test-document"}
    )
    first = pipeline._build_system_prompt(["read_material"], context)
    before = dict(pipeline._runtime_snapshots)
    context.extension("reading")["brief_page_answer"] = True
    values["annotation"] = "annotation B"
    second = pipeline._build_system_prompt(["read_material"], context)
    assert first == second and "annotation A" not in first
    assert before["tools"] == pipeline._runtime_snapshots["tools"]
    assert (
        "annotation A" in before["reading_state"]
        and "annotation B" in pipeline._runtime_snapshots["reading_state"]
    )
