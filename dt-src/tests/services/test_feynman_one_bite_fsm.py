"""M1-04 & M1-05 tests: Feynman-First + One-Bite 6-gate FSM, persistent branch cooldown,
160-char ring-buffer <<pace-meta>> filter, overflow telemetry, Stage-2 page_lookup arbitration,
review preservation, TurnRequest.pedagogy_turn replay, and SQLite + DONE.metadata persistence.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.agent_loop import AgentLoop
from deeptutor.agents.loop.answer_review import needs_answer_review
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.core.turn_request import (
    PedagogyTurnClientConfig,
    TrustPostureMeta,
    TurnPedagogyMeta,
    TurnRequest,
)
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.cognition.pedagogy_policy import compile_turn_delta
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.practice.closed_loop_engine.pedagogy import (
    decide_feynman_one_bite_stage,
)
from deeptutor.services.session._turn_runtime_shared import (
    PaceMetaStreamFilter,
    _request_snapshot_metadata,
    compute_effective_body_chars,
    strip_pace_meta_tags,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from deeptutor.services.session.turns.executor import _format_answer_bands
from deeptutor.services.session.turns.request_preparer import _REPLAY_SNAPSHOT_FIELDS
from deeptutor.services.settings.beta_telemetry import (
    ALLOWED_BETA_EVENTS,
    build_beta_health_export,
    record_beta_event,
)


def test_turn_request_pedagogy_turn_and_replay_snapshot() -> None:
    req = TurnRequest(
        content="什么是特征值？",
        pedagogy_turn=PedagogyTurnClientConfig(
            feynman_action="skip_direct",
            one_bite_action="continue",
            one_bite_step_index=2,
            cognitive_lens="analogy",
            lens_selection_excerpt="Av = lambda v",
            pace_delta_step=-1,
            session_band_override="foundational",
        ),
    )
    payload = req.to_payload()
    assert payload["pedagogy_turn"]["feynman_action"] == "skip_direct"
    assert payload["pedagogy_turn"]["pace_delta_step"] == -1
    assert _REPLAY_SNAPSHOT_FIELDS["pedagogy_turn"] == "pedagogyTurn"

    snap_meta = _request_snapshot_metadata(
        payload=payload,
        content=req.content,
        capability="chat",
        config={},
        attachments=[],
        notebook_references=[],
        history_references=[],
        partner_group_references=[],
        question_notebook_references=[],
        book_references=[],
        persona="",
        memory_references=[],
        llm_selection=None,
    )
    assert snap_meta["request_snapshot"]["pedagogyTurn"] == payload["pedagogy_turn"]

    # Strict extra="forbid" on PedagogyTurnClientConfig, TurnPedagogyMeta, TrustPostureMeta
    with pytest.raises(Exception):
        PedagogyTurnClientConfig(unknown_key="bad")  # type: ignore[call-arg]
    with pytest.raises(Exception):
        TurnPedagogyMeta(stage="direct", extra_field=1)  # type: ignore[call-arg]
    with pytest.raises(Exception):
        TrustPostureMeta(posture="grounded", extra_field=1)  # type: ignore[call-arg]


def test_feynman_one_bite_all_6_gates_and_non_zh_en_fallback() -> None:
    # Gate 1: feynman_first="off" / research_pro / paper bypasses feynman_invite
    d_off = decide_feynman_one_bite_stage(
        user_text="为什么梯度下降能收敛到局部极小值？",
        configured_mode="auto",
        resolved_style="concept_probe",
        feynman_first="off",
        one_bite="auto",
    )
    assert d_off.stage == "concept_probe"

    d_research = decide_feynman_one_bite_stage(
        user_text="为什么梯度下降能收敛到局部极小值？",
        configured_mode="auto",
        resolved_style="direct",
        cognitive_band="research_pro",
    )
    assert d_research.stage == "direct"

    d_paper = decide_feynman_one_bite_stage(
        user_text="为什么梯度下降能收敛到局部极小值？",
        configured_mode="auto",
        resolved_style="direct",
        material_kind="paper",
    )
    assert d_paper.stage == "direct"

    # Gate 2: non-concept_explain or cognitive_lens != None bypasses
    d_lens = decide_feynman_one_bite_stage(
        user_text="为什么梯度下降能收敛？",
        configured_mode="auto",
        resolved_style="concept_probe",
        cognitive_lens="analogy",
    )
    assert d_lens.stage == "direct"
    assert d_lens.skip_answer_review is True

    # Gate 3: explicit skip or skip phrase
    d_skip = decide_feynman_one_bite_stage(
        user_text="直接讲一下特征值的意义",
        configured_mode="auto",
        resolved_style="concept_probe",
    )
    assert d_skip.stage == "direct"
    assert d_skip.feynman_skipped is True

    # Gate 4: short lookup (<8 zh chars or <4 en words without principle keyword) -> one_bite_step
    d_short = decide_feynman_one_bite_stage(
        user_text="什么是方差",
        configured_mode="auto",
        resolved_style="concept_probe",
    )
    assert d_short.stage == "one_bite_step"
    assert d_short.one_bite_step_index == 1

    # Gate 5: learner already supplied >=22 chars intuition -> feynman_diagnose
    d_intuition = decide_feynman_one_bite_stage(
        user_text="为什么条件概率要除以P(B)？我觉得是因为样本空间缩小到了B内部再重新归一化",
        configured_mode="auto",
        resolved_style="concept_probe",
    )
    assert d_intuition.stage == "feynman_diagnose"
    assert d_intuition.one_bite_has_more is True

    # Gate 6 (all 6 pass) -> feynman_invite
    d_invite = decide_feynman_one_bite_stage(
        user_text="请直观解释一下为什么傅里叶变换可以把卷积变成乘积？",
        configured_mode="auto",
        resolved_style="concept_probe",
    )
    assert d_invite.stage == "feynman_invite"
    assert d_invite.feynman_skippable is True
    assert d_invite.skip_answer_review is True
    assert d_invite.suppress_micro_check_bar is True

    # Non-zh/en fallback: Japanese prompt under gentle skips regex feynman_invite -> controlled via enum
    d_ja_gentle = decide_feynman_one_bite_stage(
        user_text="フーリエ変換がなぜ畳み込みを積に変えるのか説明してください",
        configured_mode="auto",
        resolved_style="concept_probe",
        intent="concept_explain",
        feynman_first="gentle",
        one_bite="auto",
    )
    assert d_ja_gentle.stage == "one_bite_step"

    d_ja_enum_skip = decide_feynman_one_bite_stage(
        user_text="フーリエ変換を説明してください",
        configured_mode="auto",
        resolved_style="concept_probe",
        intent="concept_explain",
        feynman_action="skip_direct",
    )
    assert d_ja_enum_skip.stage == "direct"
    assert d_ja_enum_skip.feynman_skipped is True


@pytest.mark.asyncio
async def test_persistent_branch_3_turn_cooldown_and_2_skips_degrade_across_reload(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "branch_cooldown.db"
    store1 = SQLiteSessionStore(db_path)
    sess = await store1.create_session("Cooldown Test")
    sid = sess["id"]

    # Root turn: feynman_invite
    u1 = await store1.add_message(sid, "user", "解释贝叶斯定理的原理")
    a1 = await store1.add_message(
        sid,
        "assistant",
        "先说说你对贝叶斯更新的直觉？",
        parent_message_id=u1,
        metadata={"turn_pedagogy_meta": TurnPedagogyMeta(stage="feynman_invite", feynman_skippable=True).model_dump()},
    )
    # Turn 2 on main branch: user skipped (skip #1)
    u2 = await store1.add_message(sid, "user", "直接讲", parent_message_id=a1)
    a2 = await store1.add_message(
        sid,
        "assistant",
        "贝叶斯定理用先验乘以似然并归一化。",
        parent_message_id=u2,
        metadata={"turn_pedagogy_meta": TurnPedagogyMeta(stage="direct", feynman_skipped=True).model_dump()},
    )
    # Sibling branch from a1 that does NOT affect main branch a2!
    u_sib = await store1.add_message(sid, "user", "另一个分支", parent_message_id=a1)
    await store1.add_message(
        sid,
        "assistant",
        "分支回复",
        parent_message_id=u_sib,
        metadata={"turn_pedagogy_meta": TurnPedagogyMeta(stage="direct", feynman_skipped=True).model_dump()},
    )

    # Simulate process/page reload with a fresh SQLiteSessionStore instance
    store2 = SQLiteSessionStore(db_path)
    branch_metas = await store2.get_recent_branch_assistant_pedagogy_meta(
        sid, leaf_message_id=a2, limit=6
    )
    # Chronological order on main branch: [a1, a2] (sibling excluded)
    assert [m["message_id"] for m in branch_metas] == [a1, a2]

    # Within 3-turn cooldown -> must NOT fire feynman_invite
    d_cool = decide_feynman_one_bite_stage(
        user_text="为什么梯度下降需要学习率衰减？",
        configured_mode="auto",
        resolved_style="concept_probe",
        recent_assistant_metas=branch_metas,
    )
    assert d_cool.cooldown_active is True
    assert d_cool.stage == "one_bite_step"

    # Add 2nd skip right after a2, then 3 quiet turns so 3-turn cooldown expires
    # while >=2 skips remain in the last 6 assistant messages on this branch!
    u3 = await store2.add_message(sid, "user", "跳过", parent_message_id=a2)
    curr = await store2.add_message(
        sid,
        "assistant",
        "跳过2",
        parent_message_id=u3,
        metadata={"turn_pedagogy_meta": TurnPedagogyMeta(stage="direct", feynman_skipped=True).model_dump()},
    )
    for idx in range(3):
        ux = await store2.add_message(sid, "user", f"q{idx}", parent_message_id=curr)
        curr = await store2.add_message(
            sid,
            "assistant",
            f"a{idx}",
            parent_message_id=ux,
            metadata={"turn_pedagogy_meta": TurnPedagogyMeta(stage="one_bite_step", one_bite_step_index=1).model_dump()},
        )

    store3 = SQLiteSessionStore(db_path)
    metas_after_2_skips = await store3.get_recent_branch_assistant_pedagogy_meta(
        sid, leaf_message_id=curr, limit=6
    )
    assert len(metas_after_2_skips) == 6
    d_degraded = decide_feynman_one_bite_stage(
        user_text="请解释为什么拉格朗日对偶成立？",
        configured_mode="auto",
        resolved_style="concept_probe",
        recent_assistant_metas=metas_after_2_skips,
    )
    assert d_degraded.cooldown_active is False
    assert d_degraded.session_skip_count >= 2
    assert d_degraded.stage == "one_bite_step"


def test_ring_buffer_160_strips_split_pace_meta_and_preserves_math_lt() -> None:
    # Case 1: Inline <<pace-meta {...}>> split 1 char at a time
    text_inline = '第一步先看特征方程。\n<<pace-meta {"has_more": true, "next_label": "继续第 2 步", "estimated_total": 3}>>'
    filt1 = PaceMetaStreamFilter(hold_chars=160)
    emitted1 = "".join(filt1.feed(ch) for ch in text_inline) + filt1.flush()
    assert "pace-meta" not in emitted1
    assert "<<" not in emitted1
    assert emitted1.strip() == "第一步先看特征方程。"
    assert filt1.parsed_meta == {
        "has_more": True,
        "next_label": "继续第 2 步",
        "estimated_total": 3,
    }

    # Case 2: Paired <<pace-meta>>...<</pace-meta>> split across boundaries
    chunks = [
        "When x < y and ",
        "y << z, we stop here.\n<",
        "<pace-meta>>",
        '{"has_more": false, ',
        '"next_label": "Done"}',
        "<</pace-",
        "meta>>",
    ]
    filt2 = PaceMetaStreamFilter(hold_chars=160)
    emitted2 = "".join(filt2.feed(c) for c in chunks) + filt2.flush()
    assert "pace-meta" not in emitted2
    assert "When x < y and y << z, we stop here." in emitted2
    assert filt2.parsed_meta == {"has_more": False, "next_label": "Done"}

    # Case 3: Malformed JSON never crashes and still strips cleanly
    cleaned, parsed = strip_pace_meta_tags("正文内容 <<pace-meta {not-valid-json>>")
    assert cleaned == "正文内容"
    assert parsed is None


def test_overflow_telemetry_tightening_and_format_answer_bands(tmp_path: Path) -> None:
    assert "one_bite_overflow" in ALLOWED_BETA_EVENTS
    math_heavy = "核心结论。$$" + ("\\alpha + " * 120) + "\\beta$$"
    assert compute_effective_body_chars(math_heavy) <= 10

    prose_heavy = "这是一段很长的解释内容。" * 60
    body_chars = compute_effective_body_chars(prose_heavy)
    assert body_chars > 450

    db_path = tmp_path / "telemetry.sqlite3"
    ev = record_beta_event(
        "one_bite_overflow",
        status_code="ok",
        meta={"surface": "chat", "cognitive_band": "foundational", "effective_body_chars": body_chars},
        db_path=db_path,
    )
    assert ev["event_name"] == "one_bite_overflow"
    assert ev["meta"]["cognitive_band"] == "foundational"
    export = build_beta_health_export(db_path=db_path)
    assert export["event_counts"]["one_bite_overflow"] == 1

    tightened_delta = compile_turn_delta(language="zh", one_bite_overflow=True)
    assert "TIGHTEN:" in tightened_delta

    # _format_answer_bands honors enable_details_fold and removes 💡 emoji
    default_bands = _format_answer_bands(has_material=False, user_text="什么是梯度？", language="zh")
    assert "💡" not in default_bands
    assert "<details>" in default_bands

    no_fold_bands = _format_answer_bands(
        has_material=False, user_text="什么是梯度？", language="zh", enable_details_fold=False
    )
    assert "<details>" not in no_fold_bands
    assert "[!KEY]" not in no_fold_bands
    assert "💡" not in no_fold_bands

    suppressed = _format_answer_bands(
        has_material=False, user_text="什么是梯度？", language="zh", suppress_all=True
    )
    assert suppressed == ""


@pytest.mark.asyncio
async def test_stage2_page_lookup_arbitration_and_review_preservation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # AnswerReview skips feynman_invite and exploration lenses
    assert (
        needs_answer_review(
            UnifiedContext(
                knowledge_bases=["kb1"],
                metadata={"pedagogy_stage": "feynman_invite"},
            )
        )
        is False
    )
    assert (
        needs_answer_review(
            UnifiedContext(
                knowledge_bases=["kb1"],
                metadata={"cognitive_lens": "analogy"},
            )
        )
        is False
    )

    # Stage-2 page_lookup arbitration in pipeline._build_loop_messages after pre_loop()
    pipeline = AgenticChatPipeline(language="zh")
    ctx = UnifiedContext(
        session_id="sess_page_lookup",
        user_message="这一页写了什么定义？",
        language="zh",
        knowledge_bases=["kb_math"],
        metadata={
            "turn_pedagogy_snapshot": "【费曼热身诱导】请先用直觉说说看",
            "effective_pedagogy": "concept_probe",
            "pedagogy_stage": "feynman_invite",
            "turn_pedagogy_meta": TurnPedagogyMeta(
                stage="feynman_invite",
                feynman_skippable=True,
                suppress_micro_check_bar=False,
            ).model_dump(),
        },
    )

    async def fake_pre_loop(context, _stream):
        context.extension("reading")["brief_page_answer"] = True
        return ""

    captured_messages = []

    async def fake_run_loop(self_loop, *, messages, state, checkpoint_boundary):
        captured_messages.extend(messages)
        return SimpleNamespace(final_text="第 12 页定义了条件概率 [p.12]。", completed=True, provider_response_state=None)

    monkeypatch.setattr(pipeline, "_capability_pre_loop_briefings", fake_pre_loop)
    monkeypatch.setattr(pipeline, "_retrieve_kb_seed_block", AsyncMock(return_value=""))
    monkeypatch.setattr(AgentLoop, "_run_loop", fake_run_loop)

    loop = AgentLoop(
        pipeline=pipeline,
        context=ctx,
        stream=StreamBus(),
        client=None,
        enabled_tools=[],
        tool_schemas=None,
    )
    # Before pre_loop(), strict_answer_review/cloud would be True if enabled; force True to verify refresh
    loop._answer_review = True
    await loop.run()

    assert ctx.metadata["skip_answer_review"] is True
    assert ctx.metadata["effective_pedagogy"] == "direct"
    assert ctx.metadata["turn_pedagogy_meta"]["stage"] == "direct"
    assert ctx.metadata["turn_pedagogy_meta"]["suppress_micro_check_bar"] is True
    assert loop._answer_review is False
    ephemeral_msgs = [m for m in captured_messages if m.get("_ephemeral_turn")]
    assert len(ephemeral_msgs) == 1
    assert "[DELTA: page_lookup]" in ephemeral_msgs[0]["content"]
    assert "费曼热身诱导" not in ephemeral_msgs[0]["content"]

    # Verify _review_answer appends preserve_scaffolds_in_grounded_review directive
    reviewed_instructions: list[str] = []

    async def fake_call_llm(self_loop, *, messages, **_kwargs):
        reviewed_instructions.append(messages[-1]["content"])
        return SimpleNamespace(
            text="保留类比与3行短例后的答案",
            visible_text="保留类比与3行短例后的答案",
            tool_calls=[],
            finish_reason="stop",
            reasoning_content="",
            thinking_blocks=[],
            response_output_items=[],
            completion_metadata={},
            deferred_completion_metadata=None,
            deferred_chunk_metadata=None,
        )

    monkeypatch.setattr(AgentLoop, "_call_llm", fake_call_llm)
    review_ctx = UnifiedContext(
        session_id="s_rev",
        metadata={"preserve_scaffolds_in_grounded_review": True},
    )
    review_loop = AgentLoop(
        pipeline=pipeline,
        context=review_ctx,
        stream=StreamBus(),
        client=None,
        enabled_tools=[],
        tool_schemas=None,
    )
    draft = SimpleNamespace(
        text="草稿类比",
        deferred_completion_metadata=None,
        deferred_chunk_metadata=None,
    )
    await review_loop._review_answer([], draft, [])  # type: ignore[arg-type]
    assert "保留教学所需的 1 个类比（含边界）或 3 行同类短例题" in reviewed_instructions[0]

    # Even with strict_answer_review=True, feynman_invite / cognitive_lens bypass Tier 2 review.
    from deeptutor.agents.loop.answer_review import resolve_answer_review_mode

    for bypass_meta in (
        {"strict_answer_review": True, "pedagogy_stage": "feynman_invite"},
        {"strict_answer_review": True, "cognitive_lens": "analogy"},
    ):
        bypass_ctx = UnifiedContext(
            session_id="s_bypass",
            knowledge_bases=["book"],
            metadata=bypass_meta,
        )
        assert needs_answer_review(bypass_ctx) is False
        assert resolve_answer_review_mode(bypass_ctx) == "tier0_audit"


@pytest.mark.asyncio
async def test_turn_runtime_persists_meta_and_strips_pace_meta_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "rt_data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "rt_home"))
    cle.set_pedagogy_mode("auto")

    store = SQLiteSessionStore(tmp_path / "rt_turns.db")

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

    class OneBiteStreamingOrchestrator:
        async def handle(self, context):
            chunks = [
                "条件概率是样本空间缩",
                "小到 $B$ 后的占比。\n<",
                "<pace-meta ",
                '{"has_more": true, "next_label": "继续第 2 块", "estimated_total": 2}',
                ">>",
            ]
            for c in chunks:
                yield StreamEvent(
                    type=StreamEventType.CONTENT,
                    content=c,
                    metadata={"call_kind": "llm_final_response"},
                )
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata={},
            )

    async def _noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.ContextBuilder", FakeContextBuilder
    )
    monkeypatch.setattr(
        "deeptutor.runtime.orchestrator.ChatOrchestrator", OneBiteStreamingOrchestrator
    )
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: "", emit=_noop_async),
    )
    monkeypatch.setattr(
        "deeptutor.services.persona.get_persona_service",
        lambda: SimpleNamespace(load_for_context=lambda _name: ""),
    )
    monkeypatch.setattr(TurnRuntimeManager, "_maybe_generate_session_title", _noop_async)

    runtime = TurnRuntimeManager(store)
    session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "什么是条件概率",
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "zh",
            "pedagogy_turn": {
                "feynman_action": "skip_direct",
                "one_bite_action": "auto",
                "pace_delta_step": -1,
            },
        }
    )

    streamed: list[str] = []
    done_ev: dict | None = None
    async for ev in runtime.subscribe_turn(turn["id"], after_seq=0):
        if ev["type"] == "content":
            streamed.append(ev.get("content") or "")
        elif ev["type"] == "done":
            done_ev = ev

    live_text = "".join(streamed)
    assert "pace-meta" not in live_text
    assert "<<" not in live_text
    assert "条件概率是样本空间缩小到 $B$ 后的占比。" in live_text
    assert done_ev is not None
    assert "turn_pedagogy_meta" in done_ev["metadata"]
    assert "trust_posture_meta" in done_ev["metadata"]
    assert done_ev["metadata"]["turn_pedagogy_meta"]["pace_delta"] == -1
    assert done_ev["metadata"]["trust_posture_meta"]["posture"] == "general_pedagogy"

    # Verify SQLite persistence matches DONE.metadata and has zero <<pace-meta>>
    msgs = await store.get_messages(session["id"])
    assistant_msgs = [m for m in msgs if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert "pace-meta" not in assistant_msgs[0]["content"]
    assert assistant_msgs[0]["metadata"]["turn_pedagogy_meta"] == done_ev["metadata"]["turn_pedagogy_meta"]
    assert assistant_msgs[0]["metadata"]["trust_posture_meta"] == done_ev["metadata"]["trust_posture_meta"]


def test_ring_buffer_160_holds_long_paired_pace_meta_over_160_chars() -> None:
    payload = "Intro. <<pace-meta>>" + (" " * 170) + '{"step": 1, "has_more": true}<</pace-meta>> Tail $x < y$ and $a << b$.'
    for chunk_size in (1, 2, 7):
        filt = PaceMetaStreamFilter(hold_chars=160)
        out_parts = [
            filt.feed(payload[i : i + chunk_size])
            for i in range(0, len(payload), chunk_size)
        ]
        out_parts.append(filt.flush())
        emitted = "".join(out_parts)
        assert "pace-meta" not in emitted
        assert "</pace-meta>" not in emitted
        assert '"step"' not in emitted
        assert emitted == "Intro.  Tail $x < y$ and $a << b$."
        assert filt.parsed_meta == {"step": 1, "has_more": True}


@pytest.mark.asyncio
async def test_turn_runtime_stage2_page_lookup_bypasses_stage1_spoiler_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "rt_s2_data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "rt_s2_home"))
    cle.set_pedagogy_mode("coach")

    store = SQLiteSessionStore(tmp_path / "rt_s2_turns.db")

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

    class Stage2PageLookupOrchestrator:
        async def handle(self, context):
            # Simulate Stage-2 arbitration after pre_loop() downgrading effective_pedagogy -> "direct"
            context.extension("reading")["brief_page_answer"] = True
            context.metadata["effective_pedagogy"] = "direct"
            context.metadata["pedagogy_stage"] = "direct"
            context.metadata["skip_answer_review"] = True
            if isinstance(context.metadata.get("turn_pedagogy_meta"), dict):
                tpm = dict(context.metadata["turn_pedagogy_meta"])
                tpm["stage"] = "direct"
                tpm["suppress_micro_check_bar"] = True
                context.metadata["turn_pedagogy_meta"] = tpm

            chunks = [
                "第 12 页给出的定义是：",
                "该方程的最终答案是 $x = 2$ 与 $x = 3$。",
            ]
            for c in chunks:
                yield StreamEvent(
                    type=StreamEventType.CONTENT,
                    content=c,
                    metadata={"call_kind": "llm_final_response"},
                )
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata={},
            )

    async def _noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.ContextBuilder", FakeContextBuilder
    )
    monkeypatch.setattr(
        "deeptutor.runtime.orchestrator.ChatOrchestrator", Stage2PageLookupOrchestrator
    )
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: "", emit=_noop_async),
    )
    monkeypatch.setattr(
        "deeptutor.services.persona.get_persona_service",
        lambda: SimpleNamespace(load_for_context=lambda _name: ""),
    )
    monkeypatch.setattr(TurnRuntimeManager, "_maybe_generate_session_title", _noop_async)

    runtime = TurnRuntimeManager(store)
    # Prompt looks like a math problem in Stage 1 (so _spoiler_gate is created),
    # then Stage-2 arbitration switches effective_pedagogy -> "direct".
    _session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "求解方程 x^2 - 5x + 6 = 0",
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "zh",
        }
    )

    streamed: list[str] = []
    done_ev: dict | None = None
    async for ev in runtime.subscribe_turn(turn["id"], after_seq=0):
        if ev["type"] == "content":
            streamed.append(ev.get("content") or "")
        elif ev["type"] == "done":
            done_ev = ev

    live_text = "".join(streamed)
    assert "第 12 页给出的定义是：该方程的最终答案是 $x = 2$ 与 $x = 3$。" in live_text
    assert done_ev is not None
    assert "turn_guard" not in done_ev["metadata"] or not done_ev["metadata"]["turn_guard"].get("leaked")


@pytest.mark.asyncio
async def test_feynman_invite_suppresses_conflicting_full_lecture_prompts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Task 4 regression: feynman_invite must not mix warm-up invite with full-lecture deltas/routes/cards."""
    from deeptutor.services.cognition.memory_prompt import tokens
    from deeptutor.services.cognition.microcard_gating import resolve_microcards_gate
    from deeptutor.services.cognition.pedagogy_policy import compile_tail_anchor_compact

    # 1. Policy helpers suppress turn_delta & emit bounded feynman_invite anchor
    assert (
        compile_turn_delta(
            language="zh",
            mastery_level="novice",
            pace_delta=2,
            pedagogy_stage="feynman_invite",
        )
        == ""
    )
    zh_anchor = compile_tail_anchor_compact(
        band="undergrad_exam", language="zh", pedagogy_stage="feynman_invite"
    )
    en_anchor = compile_tail_anchor_compact(
        band="undergrad_exam", language="en", pedagogy_stage="feynman_invite"
    )
    assert "stage=feynman_invite" in zh_anchor and "禁详讲" in zh_anchor
    assert "stage=feynman_invite" in en_anchor and "stop after asking" in en_anchor
    assert tokens(zh_anchor) <= 40
    assert tokens(en_anchor) <= 40

    # 2. Microcards gate disables optional lucern-card blocks during feynman_invite
    mc_dec = resolve_microcards_gate(
        UnifiedContext(
            session_id="fi_mc",
            user_message="请直观解释为什么傅里叶变换能把卷积变成乘积？",
            metadata={"pedagogy_stage": "feynman_invite"},
        ),
        binding="gemini",
        model="gemini-4-neon",
    )
    assert mc_dec.enabled is False
    assert mc_dec.reason == "disabled_feynman_invite"

    # 3. End-to-end executor snapshot check during a live feynman_invite turn
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "fi_data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "fi_home"))
    cle.set_pedagogy_mode("auto")
    store = SQLiteSessionStore(tmp_path / "feynman_invite_prompt.db")
    captured_meta: list[dict] = []

    class _CaptureOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured_meta.append(dict(context.metadata or {}))
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="先不急着上公式，想象把一段信号拆成不同频率的波：你直觉里为什么时域叠在一起，到了频域就变成各自相乘了？想让我直接讲也随时说。",
                source="chat",
                stage="answering",
                metadata={"call_kind": "llm_final_response"},
            )
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata={},
            )

    class _FakeContextBuilder:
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

    async def _noop_async(*_a, **_kw) -> None:
        return None

    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.ContextBuilder", _FakeContextBuilder
    )
    monkeypatch.setattr(
        "deeptutor.runtime.orchestrator.ChatOrchestrator", _CaptureOrchestrator
    )
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: "", emit=_noop_async),
    )
    monkeypatch.setattr(
        "deeptutor.services.persona.get_persona_service",
        lambda: SimpleNamespace(load_for_context=lambda _name: ""),
    )
    monkeypatch.setattr(TurnRuntimeManager, "_maybe_generate_session_title", _noop_async)

    runtime = TurnRuntimeManager(store)
    _session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "请直观解释一下为什么傅里叶变换可以把卷积变成乘积？",
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "zh",
        }
    )
    async for _ev in runtime.subscribe_turn(turn["id"], after_seq=0):
        pass

    assert len(captured_meta) == 1
    meta = captured_meta[0]
    assert meta["pedagogy_stage"] == "feynman_invite"
    snapshot = str(meta.get("turn_pedagogy_snapshot") or "")
    assert "问完即止" in snapshot
    assert "严禁在提问后继续展开完整推导" in snapshot
    assert "直接讲" in snapshot
    # Conflicting full-explanation / delta / STEM derivation prompts must be absent
    assert "[DELTA:" not in snapshot
    assert "首段直给结论" not in snapshot
    assert "【费曼热身诱导" not in snapshot


@pytest.mark.asyncio
async def test_p0_5_compound_request_skips_feynman_and_skip_direct_anchors_prior_topic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P0-5 regression:
    1) Explicit thorough/compound prompt (textbook + visual + quick check) skips feynman_invite.
    2) feynman_invite warm-up strips heavy tools, KB seed, inline visuals, and full-book _locate.
    3) Clicking '直接讲' / sending '请直接讲解。' anchors RAG, reading _locate, visual gating,
       and LLM prompt onto the prior user question instead of drifting to unrelated page examples.
    """
    from deeptutor.agents.loop.pipeline import _resolve_followup_seed_query
    from deeptutor.capabilities.reading.capability import ReadingCapability
    from deeptutor.visualizers.inline_gating import resolve_inline_visuals_gate

    # 1. Exact compound Turn-1 prompt from defect report MUST skip feynman_invite -> direct
    compound_prompt = (
        "怎么直观理解拉格朗日中值定理？请结合教材原文和几何直觉讲透，"
        "最好配一个可交互图解帮我直观感受，再出一道随堂验真小题。"
    )
    d_compound = decide_feynman_one_bite_stage(
        user_text=compound_prompt,
        configured_mode="auto",
        resolved_style="concept_probe",
        feynman_first="gentle",
        one_bite="auto",
    )
    assert d_compound.stage == "direct"
    assert d_compound.feynman_skipped is False
    assert d_compound.gate_reason == "explicit_compound_or_full_request"

    # Also verify under strict + one_bite=always that explicit compound request still goes direct
    d_compound_strict = decide_feynman_one_bite_stage(
        user_text="请详细解释牛顿-莱布尼茨公式的几何直觉并配一个可交互图解",
        configured_mode="coach",
        resolved_style="concept_probe",
        feynman_first="strict",
        one_bite="always",
    )
    assert d_compound_strict.stage == "direct"
    assert d_compound_strict.gate_reason == "explicit_compound_or_full_request"

    # Simple concept question without compound/full cues still enters feynman_invite
    d_simple = decide_feynman_one_bite_stage(
        user_text="为什么拉格朗日中值定理一定存在切线平行于割线？",
        configured_mode="auto",
        resolved_style="concept_probe",
    )
    assert d_simple.stage == "feynman_invite"

    # 2. feynman_invite warm-up fast-path: keeps canonical tool list for KV prompt-cache
    # parity across Turn 1 -> Turn 2 (loop_host forces tool_choice="none") while still
    # skipping KB seed, inline visuals, and full-book _locate.
    pipeline = AgenticChatPipeline(language="zh")
    fi_ctx = UnifiedContext(
        session_id="fi_fast",
        user_message="为什么拉格朗日中值定理一定存在切线平行于割线？",
        knowledge_bases=["calc_book"],
        enabled_tools=["rag", "read_material", "search_material", "show_inline_visual"],
        metadata={
            "pedagogy_stage": "feynman_invite",
            "reading_material_id": "mat_calc_01",
            "reading_viewport": {"locator": 55},
        },
    )
    direct_ctx = UnifiedContext(
        session_id="fi_fast",
        user_message="请直接讲解：为什么拉格朗日中值定理一定存在切线平行于割线？",
        knowledge_bases=["calc_book"],
        enabled_tools=["rag", "read_material", "search_material", "show_inline_visual"],
        metadata={
            "pedagogy_stage": "direct",
            "reading_material_id": "mat_calc_01",
            "reading_viewport": {"locator": 55},
        },
    )
    assert pipeline._compose_enabled_tools(fi_ctx) == pipeline._compose_enabled_tools(direct_ctx)
    seed_out = await pipeline._retrieve_kb_seed_block(fi_ctx, StreamBus())
    assert seed_out == ""
    assert fi_ctx.extension("kb_lookup").get("skipped_reason") == "feynman_invite_fastpath"

    viz_fi = resolve_inline_visuals_gate(fi_ctx, binding="openai", model="gpt-5.4")
    assert viz_fi.enabled is False
    assert viz_fi.reason == "disabled_feynman_invite"

    locate_calls: list[str] = []
    cap = ReadingCapability()
    monkeypatch.setattr(
        cap,
        "_locate",
        lambda _mid, q, **_kw: locate_calls.append(q) or None,
    )
    pre_fi = await cap.pre_loop(fi_ctx, StreamBus(), usage=None)
    assert pre_fi is None
    assert locate_calls == []

    # 3. Cross-turn anchoring on '直接讲' / '请直接讲解。' via TurnRuntimeManager
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "p05_data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "p05_home"))
    cle.set_pedagogy_mode("auto")
    store = SQLiteSessionStore(tmp_path / "p05_anchor.db")
    captured_contexts: list[UnifiedContext] = []

    class _CaptureAnchorOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured_contexts.append(context)
            reply = (
                "先不急着上公式，你直觉里为什么割线和切线一定会平行？想让我直接讲也随时说。"
                if context.metadata.get("pedagogy_stage") == "feynman_invite"
                else "拉格朗日中值定理的核心几何直觉是：光滑曲线上必存在一点的切线与端点割线平行。"
            )
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content=reply,
                source="chat",
                stage="answering",
                metadata={"call_kind": "llm_final_response"},
            )
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata={},
            )

    class _HistoryContextBuilder:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def build(self, *, session_id: str, **_kwargs):
            msgs = await store.get_messages(session_id)
            hist = [{"role": m["role"], "content": m["content"]} for m in msgs]
            return SimpleNamespace(
                conversation_history=hist,
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    async def _noop_async(*_a, **_kw) -> None:
        return None

    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.ContextBuilder", _HistoryContextBuilder
    )
    monkeypatch.setattr(
        "deeptutor.runtime.orchestrator.ChatOrchestrator", _CaptureAnchorOrchestrator
    )
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: "", emit=_noop_async),
    )
    monkeypatch.setattr(
        "deeptutor.services.persona.get_persona_service",
        lambda: SimpleNamespace(load_for_context=lambda _name: ""),
    )
    monkeypatch.setattr(TurnRuntimeManager, "_maybe_generate_session_title", _noop_async)

    runtime = TurnRuntimeManager(store)
    origin_q = "为什么拉格朗日中值定理一定存在切线平行于割线？"
    sess, turn1 = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": origin_q,
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "zh",
        }
    )
    async for _ev in runtime.subscribe_turn(turn1["id"], after_seq=0):
        pass

    assert len(captured_contexts) == 1
    assert captured_contexts[0].metadata["pedagogy_stage"] == "feynman_invite"
    snapshot1 = str(captured_contexts[0].metadata.get("turn_pedagogy_snapshot") or "")
    assert "lucern-card" in snapshot1
    assert "不要替学习者列举现成选项或帮他猜测答案" in snapshot1

    # Turn 2: user clicks '直接讲' sending bare '请直接讲解。' with feynman_action=skip_direct
    _sess2, turn2 = await runtime.start_turn(
        {
            "type": "start_turn",
            "session_id": sess["id"],
            "content": "请直接讲解。",
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "zh",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )
    async for _ev in runtime.subscribe_turn(turn2["id"], after_seq=0):
        pass

    assert len(captured_contexts) == 2
    ctx2 = captured_contexts[1]
    assert ctx2.metadata["pedagogy_stage"] == "direct"
    assert ctx2.metadata.get("feynman_origin_question") == origin_q
    snapshot2 = str(ctx2.metadata.get("turn_pedagogy_snapshot") or "")
    assert "直接讲解主题锚定" in snapshot2
    assert "拉格朗日中值定理" in snapshot2
    assert "严禁假定学习者猜测" in snapshot2
    assert "绝不是学习者的观点" in snapshot2

    # Downstream RAG seed & ReadingCapability.pre_loop both search origin_q instead of '请直接讲解。'
    assert _resolve_followup_seed_query("请直接讲解。", ctx2) == origin_q
    ctx2_reading = UnifiedContext(
        session_id=sess["id"],
        user_message="请直接讲解。",
        conversation_history=ctx2.conversation_history,
        metadata={
            "pedagogy_stage": "direct",
            "feynman_origin_question": origin_q,
            "reading_material_id": "mat_calc_01",
            "reading_viewport": {"locator": 55},
        },
    )
    await cap.pre_loop(ctx2_reading, StreamBus(), usage=None)
    assert locate_calls == [origin_q]

    # Inline visual gating also preserves prior explicit visual request via feynman_origin_question
    ctx_visual_origin = UnifiedContext(
        session_id=sess["id"],
        user_message="请直接讲解。",
        metadata={
            "pedagogy_stage": "direct",
            "feynman_origin_question": "讲一下拉格朗日中值定理，最好配一个可交互图解",
            "_model_tier": "local_7b_14b",
        },
    )
    viz_direct = resolve_inline_visuals_gate(ctx_visual_origin)
    assert viz_direct.enabled is True
    assert viz_direct.explicit_request is True


def test_p0_5_compound_variants_microcard_anchoring_and_feynman_image_notice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.capabilities.reading.capability import ReadingCapability
    from deeptutor.services.cognition.microcard_gating import resolve_microcards_gate
    from deeptutor.services.session.turns.executor import _resolve_feynman_origin_question

    # Varied explicit compound/thorough prompts (gap words, 交互演示, 选择题, EN quick check, 不要费曼热身)
    for prompt in (
        "请结合第55页教材原文和几何直觉，帮我把拉格朗日中值定理彻底讲明白，附一个交互演示和一道选择题。",
        "What is Lagrange MVT? Please include a quick check and an interactive visual.",
        "求解例2.12，不要费曼热身，请直接完整讲解并配一个交互图解。",
    ):
        intent = cle.classify_learning_intent(prompt)
        dec = cle.decide_feynman_one_bite_stage(
            user_text=prompt,
            configured_mode="auto",
            resolved_style="concept_probe",
            intent=intent,
        )
        assert dec.stage == "direct", (prompt, intent, dec)

    # Fallback anchored direct-explain prompt recovers full untruncated Turn-1 question even without feynman_action
    long_origin = "为什么拉格朗日中值定理一定存在切线平行于割线？" + ("补充说明教材背景" * 18)
    recovered = _resolve_feynman_origin_question(
        raw_user_content=f"请直接讲解：{long_origin[:120]}…",
        feynman_action="auto",
        prior_stage="feynman_invite",
        conversation_history=[
            {"role": "user", "content": long_origin},
            {"role": "assistant", "content": "你先凭直觉猜猜看？"},
        ],
    )
    assert recovered == long_origin

    # Microcard gating honors feynman_origin_question explicit quick-check request
    ctx_mc = UnifiedContext(
        session_id="s_mc",
        user_message="请直接讲解。",
        active_capability="immersive_reading",
        metadata={
            "pedagogy_stage": "direct",
            "feynman_origin_question": "为什么拉格朗日中值定理不能去掉闭区间连续？再出一道随堂验真小题。",
            "_model_tier": "frontier",
        },
    )
    mc = resolve_microcards_gate(ctx_mc)
    assert mc.enabled is True
    assert mc.suggested_kind == "quick_check"

    # ReadingCapability.pre_loop_seed must NOT falsely claim viewport images are attached on feynman_invite
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.learning_material_allowed",
        lambda _mid: True,
    )
    monkeypatch.setattr(ReadingCapability, "_embedded_image_count", staticmethod(lambda _m, _l: 2))
    monkeypatch.setattr(ReadingCapability, "_page_render_attached", staticmethod(lambda _m, _l: True))
    monkeypatch.setattr(ReadingCapability, "_figure_caption_line", staticmethod(lambda _m, _l: ""))
    ctx_feynman_vp = UnifiedContext(
        session_id="s_vp",
        user_message="为什么拉格朗日中值定理一定存在切线平行于割线？",
        metadata={
            "pedagogy_stage": "feynman_invite",
            "reading_material_id": "mat_calc_01",
            "reading_viewport": {"locator": 55},
        },
    )
    prefix = ReadingCapability().pre_loop_seed(ctx_feynman_vp)
    assert "locator 55" in prefix
    assert "attached to this message" not in prefix


def test_feynman_turn1_to_turn2_kv_cache_prefix_parity_and_tool_choice_none() -> None:
    """Turn 1 feynman_invite -> Turn 2 direct skip keeps exact KV prefix (tools + system + snapshots)
    while AgentLoopHost forces tool_choice='none' on Turn 1.
    """
    import asyncio
    from types import SimpleNamespace
    from deeptutor.agents.loop.loop_host import AgentLoopHost
    from deeptutor.core.context import TurnRuntimeContext
    from deeptutor.services.llm.request_cache import compare_requests, fingerprint_request

    pipeline = AgenticChatPipeline(language="zh")
    pipeline.binding = "openai"
    pipeline.model = "deepseek-ai/DeepSeek-V4.1-Flash"

    t1_ctx = UnifiedContext(
        session_id="kv_parity_s1",
        user_message="怎么理解大数定律",
        knowledge_bases=["prob_textbook"],
        enabled_tools=[],
        metadata={
            "pedagogy_stage": "feynman_invite",
            "reading_material_id": "mat_prob_01",
            "reading_viewport": {"locator": 129},
        },
    )
    t1_tools = pipeline._compose_enabled_tools(t1_ctx)
    t1_msgs = pipeline._build_loop_messages(context=t1_ctx, enabled_tools=t1_tools)
    t1_schemas = pipeline._build_llm_tool_schemas(t1_tools, t1_ctx)

    # Turn 2: learner clicks "直接讲" without ever providing a guess
    t2_history = list(t1_msgs[1:]) + [
        {
            "role": "assistant",
            "content": "大数定律讲的是重复试验下频率与平均值的稳定趋势。你觉得它背后依赖的核心条件是什么？",
        }
    ]
    t2_ctx = UnifiedContext(
        session_id="kv_parity_s1",
        user_message="请直接讲解：怎么理解大数定律",
        knowledge_bases=["prob_textbook"],
        enabled_tools=[],
        metadata={
            "pedagogy_stage": "direct",
            "feynman_skipped": True,
            "feynman_origin_question": "怎么理解大数定律",
            "reading_material_id": "mat_prob_01",
            "reading_viewport": {"locator": 129},
        },
        runtime=TurnRuntimeContext(model_history=t2_history),
    )
    t2_tools = pipeline._compose_enabled_tools(t2_ctx)
    t2_msgs = pipeline._build_loop_messages(context=t2_ctx, enabled_tools=t2_tools)
    t2_schemas = pipeline._build_llm_tool_schemas(t2_tools, t2_ctx)

    assert t1_tools == t2_tools and len(t1_tools) > 0
    assert t1_msgs[0] == t2_msgs[0]
    route = f"{pipeline.binding}:{pipeline.model}"
    fp1 = fingerprint_request(t1_msgs, t1_schemas, route)
    fp2 = fingerprint_request(t2_msgs, t2_schemas, route)
    assert fp1["tools"] == fp2["tools"]
    assert fp1["tool_schema_hashes"] == fp2["tool_schema_hashes"]
    report = compare_requests(fp1, fp2)
    assert report["first_change"] == "append", report
    assert report["shared_prefix_messages"] == len(t1_msgs)

    # AgentLoopHost.call_model forces tool_choice="none" on feynman_invite turns, leaves direct turns None
    captured_choices: list[object] = []

    async def fake_call_llm(**kwargs):
        captured_choices.append(kwargs.get("tool_choice"))
        return SimpleNamespace(
            requested_max_tokens=1024,
            finish_reason="stop",
            content="ok",
            text="ok",
            visible_text="ok",
            reasoning_text="",
            reasoning_tokens=0,
            output_tokens=10,
            tool_arguments_complete=True,
            tool_calls=[],
        )

    async def _noop_inbox() -> None:
        return None

    for ctx in (t1_ctx, t2_ctx):
        fake_loop = SimpleNamespace(
            tool_schemas=t1_schemas,
            _answer_review=False,
            _call_llm=fake_call_llm,
            _clean=lambda s: s,
        )
        host = AgentLoopHost.__new__(AgentLoopHost)
        host.pipeline = pipeline
        host.loop = fake_loop
        host.context = ctx
        host.messages = list(t1_msgs)
        host.recovery_schemas = None
        host.recovery_tools = None
        host.round_max_tokens = 1024
        host.next_round_max_tokens = None
        host.next_round_reasoning_effort = None
        host._r1_pending_local_slot = False
        host.state = SimpleNamespace(reasoning_budget_recoveries=0)
        host.result = None
        host.read_inbox = _noop_inbox
        asyncio.run(host.call_round(settling=False, first=True))

    assert captured_choices == ["none", None]

