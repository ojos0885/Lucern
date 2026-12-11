"""Tier 1 Feature Tests — F3: Adaptive Pedagogy Control Plane & 3-Zone KV-Cache."""

from __future__ import annotations

import hashlib
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
from typing import Any

from tests.e2e_unified.helpers import ws_turn


def _install_openai_stub(
    monkeypatch: Any,
    *,
    reply_text: str = "Here is a concise explanation.",
    captured_system_prompts: list[str] | None = None,
) -> None:
    from openai.resources.chat.completions import AsyncCompletions

    async def fake_create(self: Any, **kwargs: Any) -> Any:
        msgs = list(kwargs.get("messages") or [])
        if captured_system_prompts is not None and msgs and msgs[0].get("role") == "system":
            sys_content = str(msgs[0].get("content") or "")
            if "## command_safety_policy" in sys_content or len(sys_content) > 200:
                captured_system_prompts.append(sys_content)

        if kwargs.get("stream"):

            async def _gen():
                yield SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            index=0,
                            delta=SimpleNamespace(content=reply_text, role="assistant", tool_calls=None),
                            finish_reason="stop",
                        )
                    ],
                    usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
                )

            return _gen()

        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    index=0,
                    message=SimpleNamespace(content=reply_text, role="assistant", tool_calls=None),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )

    monkeypatch.setattr(AsyncCompletions, "create", fake_create)


def test_topic_mastery_axis_b_sql_convergence_and_material_isolation(tmp_path: Path) -> None:
    from deeptutor.services.cognition.schema import ensure_cognition_schema
    from deeptutor.services.cognition.topic_mastery import (
        compute_query_lexical_delta,
        estimate_topic_mastery,
        update_turn_ema_delta,
    )

    db_path = tmp_path / "cognition.db"
    now = time.time()
    with sqlite3.connect(db_path) as conn:
        ensure_cognition_schema(conn)
        conn.execute(
            """
            INSERT INTO cognitive_kcs(kc_id, workspace_id, user_id, canonical_slug, display_name, created_at, updated_at)
            VALUES
              ('kc-alpha', 'default', 'local', 'topic-alpha', 'Topic Alpha', ?, ?),
              ('kc-legacy', 'default', 'local', 'topic-alpha-old', 'Topic Alpha Legacy', ?, ?)
            """,
            (now, now, now, now),
        )
        conn.execute(
            """
            INSERT INTO learner_kc_state(
                workspace_id, user_id, kc_id, primary_material_id,
                bkt_p_known, bkt_p_peak, bkt_p_init, fsrs_stability_days,
                verified_attempts, total_attempts, epistemic_tier,
                last_evidence_at, last_verified_at, updated_at
            ) VALUES
              ('default', 'local', 'kc-alpha', 'mat-alpha', 0.92, 0.92, 0.25, 14.0, 5, 5, 'mastered_fresh', ?, ?, ?),
              ('default', 'local', 'kc-legacy', '', 0.95, 0.95, 0.25, 20.0, 6, 6, 'mastered_fresh', ?, ?, ?)
            """,
            (now, now, now, now, now, now),
        )
        conn.commit()

    sig_alpha = estimate_topic_mastery(
        db_path,
        user_id="local",
        workspace_id="default",
        material_id="mat-alpha",
        user_text="Explain Topic Alpha",
        now=now,
    )
    assert sig_alpha.matched_kc_count == 1
    assert sig_alpha.level == "proficient"
    assert sig_alpha.elapsed_ms < 50.0

    sig_fresh = estimate_topic_mastery(
        db_path,
        user_id="local",
        workspace_id="default",
        material_id="mat-fresh",
        user_text="Explain Topic Alpha",
        now=now,
    )
    assert sig_fresh.matched_kc_count == 0
    assert sig_fresh.level == "novice"

    sig_deadzone = estimate_topic_mastery(
        None,
        prior_knowledge_text="some familiarity",
        prev_level="intermediate",
        turn_ema_delta=0.22,
    )
    assert sig_deadzone.level == "intermediate"
    assert compute_query_lexical_delta("What is an eigenvalue? \\frac{1}{2}") > 0.0
    assert update_turn_ema_delta(0.0, attempt_correct=True) == 0.16


def test_pedagogy_policy_5_level_priority_tree_and_dsl() -> None:
    from deeptutor.services.cognition.pedagogy_policy import (
        ContextOverrideSignal,
        TopicMasterySignal,
        compile_interaction_policy,
    )
    from deeptutor.services.settings.cognitive_profile import (
        EffectiveLearningProfile,
        LearningWorldviewPrefs,
        WorkspaceLearningOverride,
    )

    acc_profile = EffectiveLearningProfile(
        initialized=True,
        cognitive_band="foundational",
        sub_band="junior_high",
        ui_surface_preset="focused_study",
        learning_worldview=LearningWorldviewPrefs(preset="cafe_ops"),
        source_scope="account",
    )
    p_account = compile_interaction_policy(
        profile=acc_profile,
        topic_mastery=TopicMasterySignal(level="novice"),
        language="en",
    )
    assert p_account.band_source == "account"
    assert p_account.effective_band == "foundational"
    assert p_account.prompt_block.snapshot_base_tokens_est <= 340
    assert "[POLICY]" in p_account.prompt_block.snapshot_base
    assert "[DELTA:" in p_account.prompt_block.turn_delta
    assert "[Anchor]" in p_account.prompt_block.tail_anchor_compact

    ws_profile = EffectiveLearningProfile(
        initialized=True,
        cognitive_band="undergrad_exam",
        ui_surface_preset="exam_prep",
        has_workspace_override=True,
        workspace_override=WorkspaceLearningOverride(cognitive_band="undergrad_exam"),
        source_scope="workspace",
    )
    p_workspace = compile_interaction_policy(profile=ws_profile, language="en")
    assert p_workspace.band_source == "workspace"
    assert p_workspace.effective_band == "undergrad_exam"

    p_paper = compile_interaction_policy(
        profile=ws_profile,
        context=ContextOverrideSignal(material_kind="paper"),
        language="en",
    )
    assert p_paper.band_source == "material_paper"
    assert p_paper.effective_pedagogy == "direct"
    assert p_paper.suppress_auto_fsrs_enqueue is True

    p_session = compile_interaction_policy(
        profile=ws_profile,
        context=ContextOverrideSignal(material_kind="paper", session_band_override="research_pro"),
        language="en",
    )
    assert p_session.band_source == "session"
    assert p_session.effective_band == "research_pro"

    p_guardian = compile_interaction_policy(
        profile=ws_profile,
        context=ContextOverrideSignal(
            session_band_override="research_pro",
            guardian_locked_band="foundational",
        ),
        language="en",
    )
    assert p_guardian.band_source == "guardian_lock"
    assert p_guardian.effective_band == "foundational"


def test_learner_profile_v1_and_v2_compatibility() -> None:
    from deeptutor.multi_user.learner_profile import (
        infer_initial_cognitive_band_from_v1,
        normalize_profile,
        zone_b_context_line,
    )

    v1 = normalize_profile(
        {
            "age": 14,
            "grade_level": "Junior High",
            "curriculum": "Algebra <1>",
            "language": "en",
            "reading_level": "standard",
            "explanation_style": "visual",
        }
    )
    assert v1 is not None
    assert v1["schema_version"] == 1
    band, sub_band = infer_initial_cognitive_band_from_v1(v1)
    assert (band, sub_band) == ("foundational", "junior_high")

    ctx_line = zone_b_context_line(v1)
    assert "age" not in ctx_line
    assert "\\u003c1\\u003e" in ctx_line

    v2 = normalize_profile(
        {
            "curriculum": "Graduate Analysis",
            "cognitive_band": "research_pro",
            "sub_band": "default",
            "guardian_band_lock": False,
        }
    )
    assert v2 is not None
    assert v2["schema_version"] == 2
    assert v2["cognitive_band"] == "research_pro"


def test_ws_start_turn_pedagogy_turn_emits_done_metadata(e2e_client, monkeypatch) -> None:
    client, _env = e2e_client
    _install_openai_stub(monkeypatch, reply_text="Let us trace the intuition step by step.")

    result = ws_turn(
        client,
        "请直观解释一下为什么傅里叶变换可以把卷积变成乘积？",
        pedagogy_turn={"feynman_action": "auto", "one_bite_action": "auto", "pace_delta_step": 0},
    )
    done = result["done"]
    assert done is not None
    assert done["type"] == "done"
    meta = done["metadata"]
    assert "turn_pedagogy_meta" in meta
    tpm = meta["turn_pedagogy_meta"]
    assert tpm["effective_band"] == "undergrad_exam"
    assert tpm["stage"] == "feynman_invite"
    assert tpm["feynman_skippable"] is True

    sid = done["session_id"]
    sess_resp = client.get(f"/api/sessions/{sid}")
    assert sess_resp.status_code == 200
    assistant_msgs = [m for m in sess_resp.json()["messages"] if m["role"] == "assistant"]
    assert assistant_msgs
    assert assistant_msgs[-1]["metadata"]["turn_pedagogy_meta"]["stage"] == "feynman_invite"


def test_kv_cache_3_zone_messages_0_prefix_identity_across_switches(e2e_client, monkeypatch) -> None:
    client, _env = e2e_client
    captured_sys: list[str] = []
    _install_openai_stub(
        monkeypatch,
        reply_text="Entropy measures uncertainty.",
        captured_system_prompts=captured_sys,
    )

    put1 = client.put(
        "/api/settings/learning-profile",
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "foundational",
            "sub_band": "junior_high",
            "learning_worldview": {"preset": "none", "custom_domain": ""},
        },
    )
    assert put1.status_code == 200

    res1 = ws_turn(client, "Explain entropy simply.")
    assert res1["done"] is not None and res1["done"]["type"] == "done"
    sid = res1["done"]["session_id"]

    put2 = client.put(
        "/api/settings/learning-profile",
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "research_pro",
            "sub_band": "default",
            "learning_worldview": {"preset": "cafe_ops", "custom_domain": ""},
        },
    )
    assert put2.status_code == 200

    res2 = ws_turn(client, "Now explain relative entropy.", session_id=sid)
    assert res2["done"] is not None and res2["done"]["type"] == "done"
    assert len(captured_sys) >= 2
    hashes = {hashlib.sha256(prompt.encode("utf-8")).hexdigest() for prompt in captured_sys}
    assert len(hashes) == 1


def test_research_pro_paper_and_page_lookup_direct_escape(
    e2e_client, isolated_workspace, monkeypatch
) -> None:
    client, _env = e2e_client
    _install_openai_stub(monkeypatch, reply_text="Direct technical answer [p.1].")

    # 1. research_pro -> direct
    client.put(
        "/api/settings/learning-profile",
        json={"scope": "account", "initialized": True, "cognitive_band": "research_pro"},
    )
    r_pro = ws_turn(client, "Why does AdamW decouple weight decay from adaptive gradients?")
    assert r_pro["done"] is not None
    assert r_pro["done"]["metadata"]["turn_pedagogy_meta"]["stage"] == "direct"

    # 2. paper track under foundational band -> direct escape
    client.put(
        "/api/settings/learning-profile",
        json={"scope": "account", "initialized": True, "cognitive_band": "foundational"},
    )
    paper = isolated_workspace["seed_material"](
        title="FlashAttention Paper",
        pages_text=["Page 1: FlashAttention tiles SRAM blocks to avoid HBM reads."],
        material_kind="paper",
    )
    r_paper = ws_turn(
        client,
        "Why does tiling reduce HBM IO?",
        reading_material_id=paper["material_id"],
        reading_workspace_id=paper["reading_workspace_id"],
        headers=isolated_workspace["headers"],
    )
    assert r_paper["done"] is not None
    assert r_paper["done"]["metadata"]["turn_pedagogy_meta"]["stage"] == "direct"

    # 3. page_lookup on textbook under foundational band -> direct escape
    textbook = isolated_workspace["seed_material"](
        title="Calculus Textbook",
        pages_text=["Page 1: Definition of derivative as a limit."],
        material_kind="textbook",
    )
    r_lookup = ws_turn(
        client,
        "当前页写了什么定义？",
        reading_material_id=textbook["material_id"],
        reading_workspace_id=textbook["reading_workspace_id"],
        reading_viewport={"locator": 1},
        headers=isolated_workspace["headers"],
    )
    assert r_lookup["done"] is not None
    assert r_lookup["done"]["metadata"]["turn_pedagogy_meta"]["stage"] == "direct"
