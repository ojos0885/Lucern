"""M1-04 KV-Cache 3-zone prefix invariance tests.

Proves 100% SHA-256 invariance of `messages[0]` (Zone A) across all combinations of
`cognitive_band`, `sub_band`, `learning_worldview`, `topic_mastery`, `pace_delta`, and
`material_kind`, while verifying Zone B (`pedagogy_policy_base`) emits diff-only snapshots.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.core.context import TurnRuntimeContext, UnifiedContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.services.cognition.pedagogy_policy import (
    ContextOverrideSignal,
    compile_interaction_policy,
    compile_snapshot_base,
)
from deeptutor.services.cognition.topic_mastery import TopicMasterySignal
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from deeptutor.services.settings.cognitive_profile import (
    EffectiveLearningProfile,
    LearningWorldviewPrefs,
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_messages_0_sha256_invariant_across_all_control_plane_axes() -> None:
    pipeline = AgenticChatPipeline(language="zh")
    configs = [
        ("foundational", "junior_high", "none", "", "novice", -2, "general"),
        ("foundational", "senior_high", "cafe_ops", "", "intermediate", -1, "general"),
        ("undergrad_exam", "default", "game_systems", "", "intermediate", 0, "general"),
        ("research_pro", "default", "custom", "Distributed Systems", "novice", 1, "paper"),
        ("research_pro", "default", "software_architecture", "", "proficient", 2, "paper"),
    ]

    zone_a_hashes: set[str] = set()
    zone_b_snapshots: list[str] = []

    for band, sub_band, wv_preset, custom_dom, mastery_lvl, pace, mat_kind in configs:
        profile = EffectiveLearningProfile(
            initialized=True,
            cognitive_band=band,  # type: ignore[arg-type]
            sub_band=sub_band,  # type: ignore[arg-type]
            learning_worldview=LearningWorldviewPrefs(
                preset=wv_preset,  # type: ignore[arg-type]
                custom_domain=custom_dom,
            ),
            source_scope="account",
        )
        mastery = TopicMasterySignal(
            level=mastery_lvl,  # type: ignore[arg-type]
            is_cross_domain=(band == "research_pro" and mastery_lvl == "novice"),
        )
        policy = compile_interaction_policy(
            profile=profile,
            topic_mastery=mastery,
            context=ContextOverrideSignal(
                material_kind=mat_kind,  # type: ignore[arg-type]
                session_pace_delta=pace,
            ),
            language="zh",
        )
        ctx = UnifiedContext(
            session_id="kv_invariance",
            user_message="解释条件概率",
            language="zh",
            metadata={
                "pedagogy_policy_base": policy.prompt_block.snapshot_base,
                "turn_pedagogy_snapshot": policy.prompt_block.turn_delta,
            },
        )
        msgs = pipeline._build_loop_messages(
            context=ctx,
            enabled_tools=[],
            kb_seed="",
            include_tool_manifest=False,
        )
        assert msgs[0]["role"] == "system"
        assert "## command_safety_policy" in msgs[0]["content"]
        assert "## pedagogy_policy_base" not in msgs[0]["content"]
        assert "foundational_junior" not in msgs[0]["content"]
        assert "research_pro" not in msgs[0]["content"]
        assert "cafe_ops" not in msgs[0]["content"]
        assert "learning_worldview" not in msgs[0]["content"]
        assert "custom_domain" not in msgs[0]["content"]
        assert "[DELTA:" not in msgs[0]["content"]
        zone_a_hashes.add(_sha256(msgs[0]["content"]))

        snap_b = [m for m in msgs if m.get("_context_snapshot") == "pedagogy_policy_base"]
        assert len(snap_b) == 1
        zone_b_snapshots.append(snap_b[0]["content"])

    assert len(zone_a_hashes) == 1
    assert len(set(zone_b_snapshots)) == len(configs)
    assert "Distributed Systems" in zone_b_snapshots[3]
    # Verify compile_snapshot_base escapes angle brackets even if called directly
    escaped_snap = compile_snapshot_base(
        "research_pro",
        language="zh",
        worldview_preset="custom",
        custom_domain="Distributed <script>systems</script>",
    )
    assert "\\u003cscript\\u003e" in escaped_snap
    assert "<script>" not in escaped_snap


def test_pedagogy_policy_base_emits_diff_only_in_zone_b() -> None:
    pipeline = AgenticChatPipeline(language="en")
    p1 = compile_interaction_policy(
        profile=EffectiveLearningProfile(
            initialized=True, cognitive_band="undergrad_exam", source_scope="account"
        ),
        topic_mastery=TopicMasterySignal(level="intermediate"),
        language="en",
    )
    ctx1 = UnifiedContext(
        session_id="diff_only",
        user_message="Turn 1",
        language="en",
        metadata={
            "pedagogy_policy_base": p1.prompt_block.snapshot_base,
            "turn_pedagogy_snapshot": "[DELTA: novice]",
        },
    )
    msgs1 = pipeline._build_loop_messages(
        context=ctx1, enabled_tools=[], kb_seed="", include_tool_manifest=False
    )
    assert len([m for m in msgs1 if m.get("_context_snapshot") == "pedagogy_policy_base"]) == 1

    # Turn 2: SAME pedagogy_policy_base -> 0 bytes emitted in Zone B, messages[0] identical!
    frozen_history = [
        *(m for m in msgs1[1:] if not m.get("_ephemeral_turn")),
        {"role": "assistant", "content": "Answer 1"},
    ]
    ctx2 = UnifiedContext(
        session_id="diff_only",
        user_message="Turn 2",
        language="en",
        runtime=TurnRuntimeContext(model_history=frozen_history),
        metadata={
            "pedagogy_policy_base": p1.prompt_block.snapshot_base,
            "turn_pedagogy_snapshot": "[DELTA: proficient]",
        },
    )
    msgs2 = pipeline._build_loop_messages(
        context=ctx2, enabled_tools=[], kb_seed="", include_tool_manifest=False
    )
    assert msgs2[0] == msgs1[0]
    assert msgs2[1 : 1 + len(frozen_history)] == frozen_history
    assert len([m for m in msgs2 if m.get("_context_snapshot") == "pedagogy_policy_base"]) == 1

    # Turn 3: CHANGED pedagogy_policy_base (user switches band to research_pro) -> tail-appended!
    p3 = compile_interaction_policy(
        profile=EffectiveLearningProfile(
            initialized=True, cognitive_band="research_pro", source_scope="account"
        ),
        topic_mastery=TopicMasterySignal(level="proficient"),
        language="en",
    )
    frozen_history_2 = [
        *(m for m in msgs2[1:] if not m.get("_ephemeral_turn")),
        {"role": "assistant", "content": "Answer 2"},
    ]
    ctx3 = UnifiedContext(
        session_id="diff_only",
        user_message="Turn 3",
        language="en",
        runtime=TurnRuntimeContext(model_history=frozen_history_2),
        metadata={
            "pedagogy_policy_base": p3.prompt_block.snapshot_base,
            "turn_pedagogy_snapshot": p3.prompt_block.turn_delta,
        },
    )
    msgs3 = pipeline._build_loop_messages(
        context=ctx3, enabled_tools=[], kb_seed="", include_tool_manifest=False
    )
    assert msgs3[0] == msgs1[0]
    assert msgs3[1 : 1 + len(frozen_history_2)] == frozen_history_2
    assert (
        len([m for m in msgs3 if m.get("_context_snapshot") == "pedagogy_policy_base"]) == 2
    )
    assert "research_pro" in msgs3[-3]["content"]


@pytest.mark.asyncio
async def test_executor_never_injects_learner_profile_prompt_into_zone_a(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "exec_zonea"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "exec_zonea_home"))
    cle.set_pedagogy_mode("auto")

    captured_meta: list[dict] = []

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

    class CapturingOrchestrator:
        async def handle(self, context):
            captured_meta.append(dict(context.metadata))
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="Direct answer.",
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
        "deeptutor.runtime.orchestrator.ChatOrchestrator", CapturingOrchestrator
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

    runtime = TurnRuntimeManager(SQLiteSessionStore(tmp_path / "zonea.db"))
    _, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "Explain eigenvalues",
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "en",
        }
    )
    async for _ev in runtime.subscribe_turn(turn["id"], after_seq=0):
        pass

    assert len(captured_meta) == 1
    assert not captured_meta[0].get("learner_profile_prompt")
    assert "pedagogy_policy_base" in captured_meta[0]
