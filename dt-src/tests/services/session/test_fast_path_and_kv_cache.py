"""Tests for Track B2: Teaching Fast-Path, KV Cache Lock, No-Think, and Lazy jsonschema."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
import yaml

from deeptutor.agents.loop.prompt_blocks import RUNTIME_BLOCK_NAMES, ChatPromptAssembler
from deeptutor.core.context import TurnRuntimeContext, UnifiedContext, WorkspaceRuntimeContext
from deeptutor.services.llm.exceptions import LLMConfigError
from deeptutor.services.llm.model_tier import ThinkBudgetPolicy
from deeptutor.services.session._turn_runtime_shared import _extract_followup_question_context
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from deeptutor.services.session.turns import fast_path
from deeptutor.services.session.turns.fast_path import (
    build_fast_path_messages,
    is_fast_path_eligible,
)

DT_SRC = Path(__file__).resolve().parents[3]


def _base_eligibility_kwargs(**overrides):
    kwargs = {
        "capability_name": "chat",
        "workspace_mode": "chat",
        "strict_answer_review": False,
        "visualize": False,
        "is_regenerate": False,
        "is_vague_study_goal": False,
        "attachments": [],
        "attachment_records": [],
        "document_texts": [],
        "prior_images": [],
        "notebook_references": [],
        "history_references": [],
        "book_references": [],
        "partner_group_references": [],
        "question_notebook_references": [],
        "explicit_kbs": [],
        "cognitive_lens": None,
        "followup_question_context": {"question_id": "q1", "question": "What is 1+1?"},
        "side_chat_context": None,
        "reading_material_id": "",
        "reading_viewport": None,
        "viewport_has_render": False,
        "user_query": "为什么这一步要这样做？",
    }
    kwargs.update(overrides)
    return kwargs


def test_fast_path_eligibility_matrix() -> None:
    # Accepts plain/chat/immersive_reading with followup/selection or positive reading viewport
    assert is_fast_path_eligible(**_base_eligibility_kwargs(capability_name="")) is True
    assert is_fast_path_eligible(**_base_eligibility_kwargs(capability_name="chat")) is True
    assert (
        is_fast_path_eligible(
            **_base_eligibility_kwargs(
                capability_name="immersive_reading",
                workspace_mode="immersive_reading",
                followup_question_context=None,
                reading_material_id="mat-123",
                reading_viewport={"locator": 3},
                user_query="请通俗解释这一页的核心概念",
            )
        )
        is True
    )
    assert (
        is_fast_path_eligible(
            **_base_eligibility_kwargs(
                followup_question_context=None,
                side_chat_context={"parent_session_id": "s1"},
            )
        )
        is True
    )

    # Hard lock: NEVER intercept mastery_path
    assert is_fast_path_eligible(**_base_eligibility_kwargs(capability_name="mastery_path")) is False

    # Rejects strict review, visualize, regenerate, vague study goal, lenses, refs, tools
    assert is_fast_path_eligible(**_base_eligibility_kwargs(strict_answer_review=True)) is False
    assert is_fast_path_eligible(**_base_eligibility_kwargs(visualize=True)) is False
    assert is_fast_path_eligible(**_base_eligibility_kwargs(is_regenerate=True)) is False
    assert is_fast_path_eligible(**_base_eligibility_kwargs(is_vague_study_goal=True)) is False
    assert is_fast_path_eligible(**_base_eligibility_kwargs(explicit_kbs=["kb-1"])) is False
    assert is_fast_path_eligible(**_base_eligibility_kwargs(notebook_references=["nb-1"])) is False
    assert is_fast_path_eligible(**_base_eligibility_kwargs(history_references=["h-1"])) is False
    assert is_fast_path_eligible(**_base_eligibility_kwargs(cognitive_lens="steelman")) is False
    assert is_fast_path_eligible(**_base_eligibility_kwargs(cognitive_lens="visual_sketch")) is False
    assert (
        is_fast_path_eligible(
            **_base_eligibility_kwargs(user_query="请联网搜索并总结全书第1到第5章")
        )
        is False
    )
    assert (
        is_fast_path_eligible(**_base_eligibility_kwargs(user_query="请运行python代码画图"))
        is False
    )
    assert (
        is_fast_path_eligible(
            **_base_eligibility_kwargs(
                capability_name="immersive_reading",
                workspace_mode="immersive_reading",
                followup_question_context=None,
                reading_material_id="mat-123",
                reading_viewport={"locator": 3},
                viewport_has_render=True,
                user_query="解释这张图里的曲线",
            )
        )
        is False
    )


def test_extract_followup_question_context_preserves_atlas_fields() -> None:
    cfg = {
        "followup_question_context": {
            "question_id": "q_1",
            "question": "Compute 2+2",
            "atlas_kc_id": "j_math.u01.t01.s1",
            "step_id": "s2",
            "misconception_code": "m_sign_flip",
        }
    }
    extracted = _extract_followup_question_context(cfg)
    assert extracted is not None
    assert extracted["atlas_kc_id"] == "j_math.u01.t01.s1"
    assert extracted["step_id"] == "s2"
    assert extracted["misconception_code"] == "m_sign_flip"


@pytest.mark.asyncio
async def test_fast_path_entry3_offline_prebaked_under_50ms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home"))

    # Provide a deterministic offline_tutor_store module stub so test passes
    # regardless of Track B1 state.
    fake_store = SimpleNamespace(
        PREBAKED_INTENT_RE=fast_path._FALLBACK_PREBAKED_INTENT_RE,
        match_prebaked_reply=lambda kc_id, step_id=None, user_query="", misconception_code=None: {
            "kind": "why_this_step",
            "text": "这一步先把未知数移到左边，方便消元。",
            "kc_id": kc_id,
            "step_id": step_id or "s1",
        },
        get_feynman_card=lambda kc_id: {"intuition_30s_zh": "核心直觉：保持等式平衡。"},
    )
    import deeptutor.learning.atlas as atlas_pkg

    monkeypatch.setattr(atlas_pkg, "offline_tutor_store", fake_store, raising=False)
    monkeypatch.setitem(sys.modules, "deeptutor.learning.atlas.offline_tutor_store", fake_store)
    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())

    store = SQLiteSessionStore(tmp_path / "session.db")
    runtime = TurnRuntimeManager(store)
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    _, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "为什么这一步要移项？",
            "capability": "chat",
            "language": "zh",
            "config": {
                "followup_question_context": {
                    "question_id": "q_atlas",
                    "question": "解方程 $2x + 3 = 7$",
                    "atlas_kc_id": "j_math.u03.t01.s1",
                    "step_id": "s1",
                }
            },
        }
    )
    events = [e async for e in runtime.subscribe_turn(turn["id"], after_seq=0)]
    content_events = [e for e in events if e["type"] == "content"]
    done_events = [e for e in events if e["type"] == "done"]

    assert len(content_events) == 1
    assert "消元" in content_events[0]["content"]
    assert content_events[0]["metadata"]["source"] == "prebaked_offline"
    assert len(done_events) == 1
    assert done_events[0]["metadata"]["turn_latency"]["fast_path"] == "offline_prebaked"
    assert done_events[0]["metadata"]["turn_latency"]["visible_ttft_ms"] < 100
    assert done_events[0]["metadata"]["turn_latency"]["total_ms"] < 150
    assert done_events[0]["metadata"]["user_message_id"]
    assert done_events[0]["metadata"]["assistant_message_id"]

    # Second turn (warm module/prompt cache) hits < 50 ms TTFT and total.
    _, turn2 = await runtime.start_turn(
        {
            "type": "start_turn",
            "session_id": turn["session_id"],
            "content": "换个生活类比讲一下？",
            "capability": "chat",
            "language": "zh",
            "config": {
                "followup_question_context": {
                    "question_id": "q_atlas",
                    "question": "解方程 $2x + 3 = 7$",
                    "atlas_kc_id": "j_math.u03.t01.s1",
                    "step_id": "s1",
                }
            },
        }
    )
    events2 = [e async for e in runtime.subscribe_turn(turn2["id"], after_seq=0)]
    done2 = [e for e in events2 if e["type"] == "done"]
    assert len(done2) == 1
    assert done2[0]["metadata"]["turn_latency"]["fast_path"] == "offline_prebaked"
    assert done2[0]["metadata"]["turn_latency"]["visible_ttft_ms"] < 50
    assert done2[0]["metadata"]["turn_latency"]["total_ms"] < 50

    detail = await store.get_session_with_messages(turn["session_id"])
    assert detail is not None
    roles = [m["role"] for m in detail["messages"]]
    assert roles.count("user") == 2
    assert roles.count("assistant") == 2


@pytest.mark.asyncio
async def test_fast_path_fallback_on_llm_config_error_zero_duplicate_users(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data2"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home2"))

    async def failing_stream(*_args, **_kwargs):
        raise LLMConfigError("missing api key")
        yield ""  # pragma: no cover

    class FakeContextBuilder:
        def __init__(self, *_a, **_kw):
            pass

        async def build(self, **_kw):
            return SimpleNamespace(
                conversation_history=[],
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    class FallbackOrchestrator:
        async def handle(self, context):
            yield SimpleNamespace(
                type="content",
                content="Fallback answer.",
                source="chat",
                stage="responding",
                metadata={"call_kind": "llm_final_response"},
            )

    from deeptutor.core.stream import StreamEvent, StreamEventType

    class RealEventOrchestrator:
        async def handle(self, _context):
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="Fallback answer.",
                source="chat",
                metadata={"call_kind": "llm_final_response"},
            )
            yield StreamEvent(type=StreamEventType.DONE, source="chat", metadata={})

    monkeypatch.setattr("deeptutor.services.llm.stream", failing_stream)
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(model="gpt-4o", api_key="sk-fake", provider_name="openai", binding="openai"),
    )
    monkeypatch.setattr("deeptutor.services.session.context_builder.ContextBuilder", FakeContextBuilder)
    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", RealEventOrchestrator)

    store = SQLiteSessionStore(tmp_path / "session2.db")
    runtime = TurnRuntimeManager(store)
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "Explain the derivative here.",
            "capability": "chat",
            "language": "en",
            "config": {
                "followup_question_context": {
                    "question_id": "q_fb",
                    "question": "Find d/dx (x^2)",
                }
            },
        }
    )
    events = [e async for e in runtime.subscribe_turn(turn["id"], after_seq=0)]
    assert any(e["type"] == "content" and "Fallback answer." in e["content"] for e in events)
    detail = await store.get_session_with_messages(session["id"])
    assert detail is not None
    user_rows = [m for m in detail["messages"] if m["role"] == "user"]
    assert len(user_rows) == 1


def test_fast_path_messages_under_1200_tokens() -> None:
    msgs = build_fast_path_messages(
        language="zh",
        user_query="请通俗解释为什么需要这一步？",
        followup_question_context={
            "question": "计算积分 $\\int_0^1 x e^x dx$" * 20,
            "options": {"A": "1", "B": "e", "C": "e-1", "D": "2"},
            "user_answer": "B",
        },
        conversation_history=[
            {"role": "user", "content": "第1步怎么做？" * 30},
            {"role": "assistant", "content": "可以先尝试分部积分法。" * 30},
        ],
        topic_mastery_level="intermediate",
        effective_band="undergrad_exam",
    )
    assert len(msgs) == 2
    assert msgs[0]["role"] == "system"
    assert msgs[1]["role"] == "user"
    import tiktoken

    enc = tiktoken.get_encoding("cl100k_base")
    total_tokens = len(enc.encode(msgs[0]["content"])) + len(enc.encode(msgs[1]["content"]))
    assert total_tokens <= 1200


def test_kv_cache_locks_mutable_blocks_and_yaml_size_budget() -> None:
    for name in (
        "learner_preferences",
        "learner_profile",
        "course_conventions",
        "workspace_instructions",
    ):
        assert name in RUNTIME_BLOCK_NAMES

    for lang, max_bytes in (("zh", 14000), ("en", 16000)):
        yaml_path = DT_SRC / "deeptutor" / "agents" / "chat" / "prompts" / lang / "agentic_chat.yaml"
        assert yaml_path.stat().st_size <= max_bytes
        prompts = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        asm = ChatPromptAssembler(prompts=prompts, language=lang)

        ctx1 = UnifiedContext(
            user_message="hi",
            memory_context='<learner_preferences untrusted_data="true">concise</learner_preferences>',
            runtime=TurnRuntimeContext(
                workspace=WorkspaceRuntimeContext(instructions="Always reply in bullet points.")
            ),
            metadata={
                "learner_profile_prompt": "band=foundational",
                "course_conventions": "Use SI units",
            },
        )
        ctx2 = UnifiedContext(
            user_message="hi",
            memory_context='<learner_preferences untrusted_data="true">detailed proofs</learner_preferences>',
            runtime=TurnRuntimeContext(
                workspace=WorkspaceRuntimeContext(instructions="Always write formal proofs.")
            ),
            metadata={
                "learner_profile_prompt": "band=research_pro",
                "course_conventions": "Use CGS units",
            },
        )
        s1, snap1 = asm.split_for_replay(asm.blocks(context=ctx1, tool_manifest=""))
        s2, snap2 = asm.split_for_replay(asm.blocks(context=ctx2, tool_manifest=""))
        h1 = hashlib.sha256(asm.render(s1).encode("utf-8")).hexdigest()
        h2 = hashlib.sha256(asm.render(s2).encode("utf-8")).hexdigest()
        assert h1 == h2
        for k in (
            "learner_preferences",
            "learner_profile",
            "course_conventions",
            "workspace_instructions",
        ):
            assert k in snap1 and k in snap2
            assert snap1[k] != snap2[k]

        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        assert len(enc.encode(asm.render(s1))) <= 1500


def test_default_no_think_for_routine_queries() -> None:
    for routine in ("推导牛顿第二定律", "怎么解这道方程", "求解 x^2-1=0", "错在哪", "solve x+1=2"):
        assert ThinkBudgetPolicy.classify_query_think_class(routine) == "concept_explain"
        effort = ThinkBudgetPolicy.resolve_auto_reasoning_effort(
            routine, binding="dashscope", model="qwen3-235b-a22b"
        )
        assert effort in ("none", "minimal")

    assert ThinkBudgetPolicy.classify_query_think_class("请推导并证明高斯-马尔可夫定理") == "derivation_proof"
    macro_effort = ThinkBudgetPolicy.resolve_auto_reasoning_effort(
        "总结全书知识体系", binding="openai", model="o3-mini"
    )
    assert macro_effort in ("medium", "high", "low", "adaptive")
    deep_effort = ThinkBudgetPolicy.resolve_auto_reasoning_effort(
        "解释极限",
        binding="openai",
        model="o3-mini",
        metadata={"deep_reasoning": True},
    )
    assert deep_effort in ("medium", "high", "low", "adaptive")


def test_jsonschema_not_imported_on_clean_api_main_import(tmp_path: Path) -> None:
    env = dict(os.environ)
    env["DEEPTUTOR_HOME"] = str(tmp_path / "h")
    env["DEEPTUTOR_DATA_DIR"] = str(tmp_path / "d")
    env["DEEPTUTOR_DESKTOP_LAZY_ROUTERS"] = "1"
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, r'"
            + str(DT_SRC)
            + "'); import deeptutor.api.main; assert 'jsonschema' not in sys.modules",
        ],
        cwd=str(DT_SRC),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"


@pytest.mark.asyncio
async def test_fast_path_direct_stream_strips_thinking_tags_before_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_think"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home_think"))

    async def thinking_stream(*_args, **_kwargs):
        yield "<think>secret chain of thought</think>"
        yield "Here is the intuition."

    class FakeContextBuilder:
        def __init__(self, *_a, **_kw):
            pass

        async def build(self, **_kw):
            return SimpleNamespace(
                conversation_history=[],
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    monkeypatch.setattr("deeptutor.services.llm.stream", thinking_stream)
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            model="gpt-4o",
            api_key="sk-fake",
            provider_name="openai",
            binding="openai",
        ),
    )
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.ContextBuilder",
        FakeContextBuilder,
    )

    store = SQLiteSessionStore(tmp_path / "session_think.db")
    runtime = TurnRuntimeManager(store)
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "Explain why this works.",
            "capability": "chat",
            "language": "en",
            "config": {
                "followup_question_context": {
                    "question_id": "q_think",
                    "question": "Compute d/dx(x^3)",
                }
            },
        }
    )
    events = [e async for e in runtime.subscribe_turn(turn["id"], after_seq=0)]
    visible_chunks = [e["content"] for e in events if e["type"] == "content"]
    assert "".join(visible_chunks) == "Here is the intuition."
    detail = await store.get_session_with_messages(session["id"])
    assert detail is not None
    assistant_msgs = [m for m in detail["messages"] if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert "<think>" not in assistant_msgs[0]["content"]
    assert "secret chain of thought" not in assistant_msgs[0]["content"]
    assert "Here is the intuition." in assistant_msgs[0]["content"]


@pytest.mark.asyncio
async def test_fast_path_spoiler_gate_trip_redacts_and_does_not_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.practice.tutor_guard import StreamingSpoilerGate
    from deeptutor.services.session.turns.fast_path import try_run_teaching_fast_path

    async def leaky_stream(*_args, **_kwargs):
        yield "最终答案是 42。"

    monkeypatch.setattr("deeptutor.services.llm.stream", leaky_stream)

    store = SQLiteSessionStore(tmp_path / "session_spoiler.db")
    session = await store.create_session(title="Spoiler")
    session_id = session["id"]
    turn_id = "turn-spoiler-1"
    await store.begin_turn(session_id=session_id, capability="chat", turn_id=turn_id)

    user_persists = 0

    async def persist_user():
        nonlocal user_persists
        user_persists += 1
        return await store.add_message(
            session_id=session_id,
            role="user",
            content="请求解 x",
            capability="chat",
        )

    published: list[Any] = []

    async def publish_event(_execution, ev):
        published.append(ev)
        return ev.to_dict()

    async def flush_events(_execution):
        return None

    async def transition_exec(_execution, _status, _err=""):
        return True

    execution = SimpleNamespace(cancel_requested=False, shutdown_requested=False, lease_lost=False, settling_usage=False)
    gate = StreamingSpoilerGate(user_prompt="请求解 x", language="zh", hold_chars=40, strip_think=True)

    handled = await try_run_teaching_fast_path(
        store=store,
        execution=execution,
        session_id=session_id,
        turn_id=turn_id,
        capability_name="chat",
        workspace_mode="chat",
        language="zh",
        turn_lang="zh",
        raw_user_content="请求解 x",
        llm_config=SimpleNamespace(model="gpt-4o", api_key="sk-fake", provider_name="openai", binding="openai"),
        persist_user_fn=persist_user,
        branch_parent_explicit=False,
        branch_parent_id=None,
        publish_event=publish_event,
        flush_events=flush_events,
        transition_execution=transition_exec,
        turn_started_at=0.0,
        prep_ms=1,
        followup_question_context={"question_id": "q_sp", "question": "请求解 x"},
        spoiler_gate=gate,
        expected_answer="42",
        effective_pedagogy_for_guard="try_first",
        is_first_problem_turn=True,
        is_problem_turn=True,
        trust_posture_meta={"stage": "try_first", "tutor_consistency": "unchecked"},
    )
    assert handled is True
    assert gate.tripped is True
    assert user_persists == 1
    detail = await store.get_session_with_messages(session_id)
    assert detail is not None
    assistant_msgs = [m for m in detail["messages"] if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert "42" not in assistant_msgs[0]["content"]
    done_events = [e for e in published if getattr(e.type, "value", e.type) == "done"]
    assert len(done_events) == 1
    assert done_events[0].metadata["turn_guard"]["leaked"] is True


@pytest.mark.asyncio
async def test_fast_path_llm_api_error_never_double_calls_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.llm.exceptions import LLMAPIError

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_err"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home_err"))

    provider_calls = 0
    orchestrator_calls = 0

    async def api_failing_stream(*_args, **_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        raise LLMAPIError("upstream 500")
        yield ""  # pragma: no cover

    class FakeContextBuilder:
        def __init__(self, *_a, **_kw):
            pass

        async def build(self, **_kw):
            return SimpleNamespace(
                conversation_history=[],
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    class FailIfCalledOrchestrator:
        async def handle(self, _context):
            nonlocal orchestrator_calls
            orchestrator_calls += 1
            yield SimpleNamespace(type="done", metadata={})

    monkeypatch.setattr("deeptutor.services.llm.stream", api_failing_stream)
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            model="gpt-4o",
            api_key="sk-fake",
            provider_name="openai",
            binding="openai",
        ),
    )
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.ContextBuilder",
        FakeContextBuilder,
    )
    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", FailIfCalledOrchestrator)

    store = SQLiteSessionStore(tmp_path / "session_err.db")
    runtime = TurnRuntimeManager(store)
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    _, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "Explain why this step fails.",
            "capability": "chat",
            "language": "en",
            "config": {
                "followup_question_context": {
                    "question_id": "q_err",
                    "question": "Find d/dx (x^2)",
                }
            },
        }
    )
    events = [e async for e in runtime.subscribe_turn(turn["id"], after_seq=0)]
    assert any(e["type"] == "error" for e in events)
    assert provider_calls == 1
    assert orchestrator_calls == 0
