"""M10-Fast Track 2.5C tests: Prep DAG, Anti-Spoiler False-Positive Fix, Telemetry & Wave 2 Guardrails."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.practice.closed_loop_engine.pedagogy import classify_learning_intent
from deeptutor.services.practice.tutor_guard import (
    EXPLICIT_LEAK_MARKERS_EN,
    EXPLICIT_LEAK_MARKERS_ZH,
    StreamingSpoilerGate,
)
from deeptutor.services.session._turn_runtime_shared import (
    _count_branch_user_turns,
    _request_snapshot_metadata,
    _should_render_viewport_page,
)
from deeptutor.services.session.source_inventory import (
    build_inventory,
    collect_prior_image_attachments,
    fresh_source_ids,
    slice_lineage_from_messages,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from deeptutor.services.settings.beta_telemetry import (
    _SAFE_ENUM_VALUES,
    _SAFE_INT_LIMITS,
    record_beta_event,
    sanitize_event_meta,
)
from deeptutor.services.skill.service import SkillService

# ---------------------------------------------------------------------------
# 1. Anti-Spoiler False-Positive Fix (Pedagogy Intent + Orphan Think Routing)
# ---------------------------------------------------------------------------


def test_concept_derivation_inquiries_route_to_concept_explain() -> None:
    assert (
        classify_learning_intent(r"公式 $v = \omega \times r$ 的推导过程是什么？")
        == "concept_explain"
    )
    assert classify_learning_intent("为什么傅里叶变换会有负频率？") == "concept_explain"
    assert (
        classify_learning_intent(
            "How is the Euler-Lagrange equation derived from the action principle?"
        )
        == "concept_explain"
    )
    assert (
        classify_learning_intent(r"这个 $E = mc^2$ 公式的物理意义是什么，怎么证明的？")
        == "concept_explain"
    )


def test_real_problem_and_scratchpad_still_route_to_problem_solving() -> None:
    assert (
        classify_learning_intent(r"计算极限 $\lim_{x \to 0} \frac{\sin x}{x}$ 的值，帮我求解这道题")
        == "problem_solving"
    )
    assert (
        classify_learning_intent("请帮我检查我的手写推导对不对", has_scratchpad_image=True)
        == "problem_solving"
    )


def test_streaming_spoiler_gate_routes_orphan_holdback_by_model_and_preserves_markers() -> None:
    # Cloud / standard models -> orphan_close_holdback = 0 (no 160-char stall)
    cloud_gate = StreamingSpoilerGate(
        user_prompt=r"求解 $\int_0^1 x e^x dx$",
        language="zh",
        strip_think=True,
        model_name="deepseek-chat",
    )
    assert cloud_gate._think_filter is not None
    assert cloud_gate._think_filter._orphan_close_holdback == 0

    std_gate = StreamingSpoilerGate(
        user_prompt="Solve x + 2 = 5",
        language="en",
        strip_think=True,
        model_name="qwen2.5-14b-instruct",
    )
    assert std_gate._think_filter is not None
    assert std_gate._think_filter._orphan_close_holdback == 0

    # Distilled reasoning models -> orphan_close_holdback >= 160
    r1_gate = StreamingSpoilerGate(
        user_prompt="Solve x + 2 = 5",
        language="en",
        strip_think=True,
        model_name="deepseek-r1-distill-qwen-7b",
    )
    assert r1_gate._think_filter is not None
    assert r1_gate._think_filter._orphan_close_holdback >= 160

    qwq_gate = StreamingSpoilerGate(
        user_prompt="Solve x + 2 = 5",
        language="en",
        strip_think=True,
        model_name="qwq-32b",
    )
    assert qwq_gate._think_filter is not None
    assert qwq_gate._think_filter._orphan_close_holdback >= 160

    # Legacy fallback without model_name preserves 160-char guard
    legacy_gate = StreamingSpoilerGate(strip_think=True)
    assert legacy_gate._think_filter is not None
    assert legacy_gate._think_filter._orphan_close_holdback >= 160

    # Wave 2 guardrail: all 48 explicit leak markers preserved intact
    assert len(EXPLICIT_LEAK_MARKERS_ZH) + len(EXPLICIT_LEAK_MARKERS_EN) >= 48


# ---------------------------------------------------------------------------
# 2. Ephemeral Viewport & Single-Fetch Lineage / Fresh Source IDs
# ---------------------------------------------------------------------------


def test_should_render_viewport_page_gates_on_visual_cues(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "deeptutor.reading.ReadingStore.unit_text",
        lambda _self, _mid, _loc: "x " * 200,
    )
    assert (
        _should_render_viewport_page(
            "mat-1",
            {"locator": 3},
            "第 3 页的核心定理是什么？",
        )
        is False
    )
    assert (
        _should_render_viewport_page(
            "mat-1",
            {"locator": 3},
            "Explain the diagram in Figure 2 on this page",
        )
        is True
    )
    assert (
        _should_render_viewport_page(
            "mat-1",
            {"locator": 3},
            "请解释这张图里的斜率变化",
        )
        is True
    )


@pytest.mark.asyncio
async def test_preloaded_lineage_eliminates_extra_get_messages_and_skips_ephemeral_viewport() -> None:
    messages = [
        {
            "id": 1,
            "parent_message_id": None,
            "role": "user",
            "content": "look at image 1",
            "attachments": [
                {
                    "id": "u1",
                    "type": "image",
                    "url": "/api/attachments/user.png",
                    "filename": "user.png",
                    "mime_type": "image/png",
                },
                {
                    "id": "rv-mat1-p3",
                    "type": "image",
                    "url": "/api/attachments/rv.png",
                    "filename": "page_3.png",
                    "mime_type": "image/png",
                },
                {
                    "id": "custom-vp",
                    "type": "image",
                    "url": "/api/attachments/vp.png",
                    "filename": "vp.png",
                    "mime_type": "image/png",
                    "ephemeral_viewport": True,
                },
                {
                    "id": "rp-mat1-p3-0",
                    "type": "image",
                    "url": "/api/attachments/rp.png",
                    "filename": "fig.png",
                    "mime_type": "image/png",
                },
            ],
        },
        {"id": 2, "parent_message_id": 1, "role": "assistant", "content": "ok", "attachments": []},
    ]

    class ExplodingStore:
        async def get_messages(self, _session_id: str):
            raise AssertionError("store.get_messages should NOT be called when preloaded_lineage is passed")

    lineage = slice_lineage_from_messages(messages, leaf_message_id=2)
    assert len(lineage) == 2

    prior_imgs = await collect_prior_image_attachments(
        ExplodingStore(),  # type: ignore[arg-type]
        session_id="s1",
        leaf_message_id=2,
        preloaded_lineage=lineage,
    )
    assert [img["id"] for img in prior_imgs] == ["u1"]

    turns = await _count_branch_user_turns(
        ExplodingStore(),  # type: ignore[arg-type]
        "s1",
        2,
        preloaded_messages=lineage,
    )
    assert turns == 1

    inv = await build_inventory(
        ExplodingStore(),  # type: ignore[arg-type]
        session_id="s1",
        leaf_message_id=2,
        current_turn_ordinal=2,
        fresh_attachment_records=[
            {
                "id": "doc-now",
                "type": "file",
                "filename": "notes.md",
                "extracted_text": "Euler-Lagrange derivation notes",
            }
        ],
        fresh_notebook_records=[],
        fresh_book_context_text="",
        fresh_book_references=[],
        fresh_history_session_ids=[],
        fresh_question_entry_ids=[],
        preloaded_lineage=lineage,
    )
    assert fresh_source_ids(inv) == ["at-doc-now"]


# ---------------------------------------------------------------------------
# 3. Telemetry Schema & Beta Telemetry Sanitization
# ---------------------------------------------------------------------------


def test_beta_telemetry_retains_turn_latency_fields_and_bounds() -> None:
    assert "prep_ms" in _SAFE_INT_LIMITS
    assert "visible_ttft_ms" in _SAFE_INT_LIMITS
    assert "total_ms" in _SAFE_INT_LIMITS
    assert "explore_path" in _SAFE_ENUM_VALUES
    assert "answer_review_mode" in _SAFE_ENUM_VALUES

    sanitized = sanitize_event_meta(
        {
            "surface": "chat",
            "prep_ms": 42,
            "visible_ttft_ms": 180,
            "total_ms": 620,
            "explore_path": "bucket1_direct",
            "explore_ms": 15,
            "model_stream_ms": 400,
            "answer_review_mode": "tier0_audit",
            "answer_review_ms": 3,
            "read_source_calls": 2,
            "unsafe_pii_field": "secret",
        }
    )
    assert sanitized["prep_ms"] == 42
    assert sanitized["visible_ttft_ms"] == 180
    assert sanitized["total_ms"] == 620
    assert sanitized["explore_path"] == "bucket1_direct"
    assert sanitized["answer_review_mode"] == "tier0_audit"
    assert "unsafe_pii_field" not in sanitized


def test_request_snapshot_metadata_records_strict_answer_review() -> None:
    snap = _request_snapshot_metadata(
        payload={"strict_answer_review": True},
        content="Verify derivation",
        capability="chat",
        config={},
        attachments=[],
        notebook_references=[],
        history_references=[],
        partner_group_references=[],
        question_notebook_references=[],
        book_references=[],
        reading_references=[],
        persona="",
        memory_references=[],
        llm_selection=None,
    )
    assert snap["request_snapshot"]["strictAnswerReview"] is True


# ---------------------------------------------------------------------------
# 4. End-to-End TurnExecutor Prep DAG, Iron Rules & Latency Breakdown
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["direct_concept", "problem_thinking_suppress"])
async def test_turn_executor_prep_dag_iron_rules_spoiler_and_latency_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / f"data_{mode}"))
    cle.set_pedagogy_mode("coach" if mode == "problem_thinking_suppress" else "auto")

    events_order: list[str] = []
    get_messages_calls = 0
    captured_contexts: list[UnifiedContext] = []

    class FakeAttachmentStore:
        async def materialize_session(self, _sid: str) -> None:
            events_order.append("materialize_session")

        async def put(self, *, session_id: str, attachment_id: str, filename: str, **_kw) -> str:
            await asyncio.sleep(0.01)
            events_order.append(f"put:{attachment_id}:{filename}")
            return f"/api/attachments/{session_id}/{attachment_id}/{filename}"

    monkeypatch.setattr(
        "deeptutor.services.storage.get_attachment_store", lambda: FakeAttachmentStore()
    )
    monkeypatch.setattr(
        "deeptutor.services.session.turns.executor._reading_viewport_image_attachments",
        lambda *_args, **_kw: [
            {
                "id": "rv-mat-p1",
                "type": "image",
                "kind": "page_render",
                "url": "/api/attachments/rv.png",
                "filename": "page_1.png",
                "mime_type": "image/png",
                "base64": "",
            }
        ],
    )
    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(model="deepseek-chat", provider_name="openai"),
    )

    class FakeContextBuilder:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def build(self, **_kwargs):
            return SimpleNamespace(
                conversation_history=[],
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    monkeypatch.setattr("deeptutor.services.session.context_builder.ContextBuilder", FakeContextBuilder)
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: ""),
    )
    monkeypatch.setattr(
        "deeptutor.services.skill.get_skill_service",
        lambda: SkillService(root=tmp_path / "skills", builtin_root=None),
    )
    monkeypatch.setattr(
        "deeptutor.services.persona.get_persona_service",
        lambda: SimpleNamespace(load_for_context=lambda _name: ""),
    )

    async def fake_ref(*_args, **_kwargs):
        return {"final_answer": "42", "key_steps": ["Step 1"]}

    monkeypatch.setattr("deeptutor.services.practice.tutor_guard.solve_reference_solution", fake_ref)

    prep_get_messages_calls: list[int] = []

    class StubOrchestrator:
        async def handle(self, context: UnifiedContext):
            prep_get_messages_calls.append(get_messages_calls)
            captured_contexts.append(context)
            lat = context.extension("turn_latency")
            lat.setdefault("schema", "lucern.turn_latency.v1")
            lat["explore_path"] = "bucket0_skip"
            lat["explore_ms"] = 1
            if mode == "problem_thinking_suppress":
                yield StreamEvent(
                    type=StreamEventType.THINKING,
                    content="Hidden chain: the answer is 42!",
                )
                yield StreamEvent(
                    type=StreamEventType.CONTENT,
                    content="第一步你会先设什么变量？最终答案是 42。",
                    metadata={"call_kind": "llm_final_response"},
                )
            else:
                # Short 28-char answer should flush immediately in direct mode (PaceMetaStreamFilter bypassed)
                yield StreamEvent(
                    type=StreamEventType.CONTENT,
                    content="速度由角速度叉乘位矢得到。",
                    metadata={"call_kind": "llm_final_response"},
                )
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata={},
            )

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", StubOrchestrator)

    store = SQLiteSessionStore(tmp_path / f"{mode}.db")
    orig_get_messages = store.get_messages
    orig_add_message = store.add_message

    async def tracked_get_messages(session_id: str):
        nonlocal get_messages_calls
        get_messages_calls += 1
        return await orig_get_messages(session_id)

    async def tracked_add_message(*args, **kwargs):
        role = kwargs.get("role")
        if role == "user":
            events_order.append("add_message:user")
        return await orig_add_message(*args, **kwargs)

    monkeypatch.setattr(store, "get_messages", tracked_get_messages)
    monkeypatch.setattr(store, "add_message", tracked_add_message)

    telemetry_records: list[tuple[str, dict]] = []

    def fake_record_beta(event_name: str, **kwargs) -> None:
        telemetry_records.append((event_name, kwargs))

    monkeypatch.setattr(
        "deeptutor.services.settings.beta_telemetry.record_beta_event", fake_record_beta
    )

    runtime = TurnRuntimeManager(store)
    content_prompt = (
        r"求解 $x + 1 = 43$"
        if mode == "problem_thinking_suppress"
        else r"公式 $v = \omega \times r$ 的推导过程是什么？"
    )
    session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": content_prompt,
            "session_id": None,
            "capability": "chat",
            # Enter coaching explicitly. The chat default can select a direct
            # walkthrough even when the learner's pedagogy mode is "coach".
            **(
                {"workspace_mode": "immersive_reading"}
                if mode == "direct_concept"
                else {"guidance_policy": "guided_flexible"}
            ),
            "tools": [],
            "knowledge_bases": [],
            "attachments": [
                {
                    "id": "att-1",
                    "type": "image",
                    "filename": "note.png",
                    "mime_type": "image/png",
                    "base64": "AQID",
                }
            ],
            "language": "zh",
            "config": {"strict_answer_review": True},
        }
    )

    live_events: list[dict] = []
    done_ev: dict | None = None
    async for ev in runtime.subscribe_turn(turn["id"], after_seq=0):
        live_events.append(ev)
        if ev.get("type") == "done":
            done_ev = ev

    # Give background telemetry task a tick
    await asyncio.sleep(0.05)

    # 1) Single-fetch store.get_messages during prep DAG (instead of 3 separate scans)
    assert prep_get_messages_calls == [1]

    # 2) Iron Rule: ALL attachment_store.put calls finish BEFORE add_message(user)
    put_indices = [i for i, tag in enumerate(events_order) if tag.startswith("put:")]
    add_user_idx = events_order.index("add_message:user")
    assert put_indices and max(put_indices) < add_user_idx

    # 3) Cross-track contracts on UnifiedContext
    ctx = captured_contexts[0]
    assert ctx.language == "zh"
    assert ctx.metadata["strict_answer_review"] is True
    assert "fresh_source_ids" in ctx.metadata
    if mode == "direct_concept":
        assert ctx.extension("reading")["viewport_has_render"] is True
        # Concept derivation never activates spoiler gate & PaceMetaFilter is bypassed -> instant stream
        assert ctx.metadata["effective_pedagogy"] == "direct"
        content_chunks = [e["content"] for e in live_events if e.get("type") == "content"]
        assert "速度由角速度叉乘位矢得到。" in "".join(content_chunks)
    else:
        # Iron Rule: zero raw THINKING leaked on anti-spoiler turn & spoiler stripped on live wire
        assert not any(e.get("type") == "thinking" for e in live_events)
        live_text = "".join(e.get("content", "") for e in live_events if e.get("type") == "content")
        assert "Hidden chain" not in live_text
        assert "42" not in live_text

    # 4) Latency breakdown merged to DONE, assistant message metadata, and beta_telemetry
    assert done_ev is not None
    done_lat = done_ev["metadata"]["turn_latency"]
    assert done_lat["schema"] == "lucern.turn_latency.v1"
    assert isinstance(done_lat["prep_ms"], int) and done_lat["prep_ms"] >= 0
    assert isinstance(done_lat["visible_ttft_ms"], int) and done_lat["visible_ttft_ms"] >= 1
    assert isinstance(done_lat["total_ms"], int) and done_lat["total_ms"] >= 0
    assert done_lat["explore_path"] == "bucket0_skip"

    saved_msgs = await orig_get_messages(session["id"])
    assistant_msg = [m for m in saved_msgs if m["role"] == "assistant"][-1]
    assert assistant_msg["metadata"]["turn_latency"]["schema"] == "lucern.turn_latency.v1"
    assert assistant_msg["metadata"]["turn_latency"]["visible_ttft_ms"] == done_lat["visible_ttft_ms"]

    qa_tel = [kw for name, kw in telemetry_records if name == "grounded_qa_turn"]
    assert qa_tel
    assert qa_tel[0]["meta"]["prep_ms"] == done_lat["prep_ms"]
    assert qa_tel[0]["meta"]["visible_ttft_ms"] == done_lat["visible_ttft_ms"]


# ---------------------------------------------------------------------------
# 5. Mastery Per-Turn Cache & Wave 2 `detour:` Preservation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mastery_pipeline_reuses_turn_cache_and_preserves_detour_guards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.capabilities.mastery.pipeline import MasteryLoopPipeline

    load_calls = 0

    class FakeProgress:
        active_knowledge_point_id = "detour:kp1:kc_algebra"
        selected_scope = ["kp1"]
        material_ids: list[str] = []
        knowledge_points: list = []
        modules: list = [SimpleNamespace(id="m1")]

    class FakeLearningStore:
        def load(self, _path_id: str):
            nonlocal load_calls
            load_calls += 1
            return FakeProgress()

        def get_topic(self, _path_id: str, **_kwargs):
            return None

    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", FakeLearningStore)
    monkeypatch.setattr(
        "deeptutor.learning.policy.next_objective",
        lambda _prog: SimpleNamespace(
            knowledge_point_id="detour:kp1:kc_algebra",
            mode="remediation",
        ),
    )

    cap = MasteryLoopPipeline()
    ctx = UnifiedContext(
        session_id="s-mastery",
        user_message="explain this",
        metadata={
            "mastery_mode": True,
            "mastery_path_id": "path-1",
            "mastery_session_mode": "teaching",
        },
    )
    ctx.runtime.model_turn = 0

    await cap._load_cached_mastery_state("path-1")
    assert await cap.prepare_model_request(ctx, None, []) == []  # detour: early return preserved
    assert await cap._retrieve_kb_seed_block(ctx, None) == ""  # detour: early return preserved
    assert load_calls == 1

    # Refresh explicitly when model_turn advances
    await cap._load_cached_mastery_state("path-1", force_refresh=True)
    assert load_calls == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("policy", "prompt"),
    [
        ("guided_flexible", "我怕被笑。x + 1 = 43，只给我一步提示。"),
        ("strict_lock", "求解 x + 1 = 43，只给我一步提示。"),
        ("strict_lock", "求解 x + 1 = 43"),
    ],
)
async def test_regenerated_hint_is_folded_in_stream_done_and_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    policy: str,
    prompt: str,
) -> None:
    from deeptutor.services.practice.tutor_guard import get_turn_guard

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    ref_calls = []
    policies = []

    async def fake_ref(*_args, **_kwargs):
        ref_calls.append(True)
        return {"final_answer": "42", "key_steps": ["Step 1"]}

    class SpoilingOrchestrator:
        async def handle(self, context: UnifiedContext):
            policies.append(context.metadata.get("guidance_policy"))
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="最终答案是 x=42。",
                metadata={"call_kind": "llm_final_response"},
            )
            yield StreamEvent(
                type=StreamEventType.DONE, source=context.active_capability, metadata={}
            )

    monkeypatch.setattr(
        "deeptutor.services.practice.tutor_guard.solve_reference_solution", fake_ref
    )
    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", SpoilingOrchestrator)
    store = SQLiteSessionStore(tmp_path / "turns.db")
    runtime = TurnRuntimeManager(store)
    session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": prompt,
            "session_id": None,
            "capability": "chat",
            "tools": [],
            "guidance_policy": policy,
            "language": "zh",
        }
    )
    ids = set()
    for attempt in range(2):
        if attempt:
            count = len(ref_calls)
            _, turn = await runtime.regenerate_last_turn(session["id"])
        events = [e async for e in runtime.subscribe_turn(turn["id"], after_seq=0)]
        assert not any(e["type"] == "error" for e in events)
        assert "42" not in "".join(e["content"] for e in events if e["type"] == "content")
        done = next(e["metadata"] for e in events if e["type"] == "done")
        msg_id = done["assistant_message_id"]
        ids.add(msg_id)
        restored = get_turn_guard(store.db_path, str(msg_id))
        for state in (done["turn_guard"], restored):
            assert state["leaked"] is True
            assert state["leak_fold_char_offset"] == 0
            assert state["full_content"] == "最终答案是 x=42。"
        if attempt:
            assert len(ref_calls) == count
    assert policies == [policy, policy]
    assert len(ids) == 2
    assert len([m for m in await store.get_messages(session["id"]) if m["role"] == "user"]) == 1
