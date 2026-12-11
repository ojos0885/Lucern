"""Tier 2 boundary, negative, and security tests for F3 (Adaptive Pedagogy Control Plane & 3-Zone KV-Cache)."""

from __future__ import annotations

import json
from pathlib import Path
import time

from pydantic import ValidationError
import pytest

from deeptutor.core.turn_request import PedagogyTurnClientConfig, TurnRequest
from deeptutor.multi_user.learner_profile import (
    infer_initial_cognitive_band_from_v1,
    normalize_profile,
)


def test_f03_topic_mastery_hysteresis_latency_and_material_isolation(tmp_path: Path) -> None:
    """Axis B topic_mastery enforces +/-0.05 hysteresis, <2ms indexed SQL, and material isolation."""
    import sqlite3

    from deeptutor.services.cognition.schema import ensure_cognition_schema
    from deeptutor.services.cognition.store import append_cognitive_evidence, resolve_or_mint_kc
    from deeptutor.services.cognition.topic_mastery import (
        _discretize_with_hysteresis,
        estimate_topic_mastery,
    )

    # Hysteresis deadzones: novice <-> intermediate (0.40/0.30),
    # intermediate <-> proficient (0.77/0.67).
    assert _discretize_with_hysteresis(0.38, prev_level="novice", bypass_deadzone=False) == "novice"
    assert (
        _discretize_with_hysteresis(0.41, prev_level="novice", bypass_deadzone=False)
        == "intermediate"
    )
    assert (
        _discretize_with_hysteresis(0.32, prev_level="intermediate", bypass_deadzone=False)
        == "intermediate"
    )
    assert (
        _discretize_with_hysteresis(0.29, prev_level="intermediate", bypass_deadzone=False)
        == "novice"
    )
    assert (
        _discretize_with_hysteresis(0.75, prev_level="intermediate", bypass_deadzone=False)
        == "intermediate"
    )
    assert (
        _discretize_with_hysteresis(0.78, prev_level="intermediate", bypass_deadzone=False)
        == "proficient"
    )
    assert (
        _discretize_with_hysteresis(0.68, prev_level="proficient", bypass_deadzone=False)
        == "proficient"
    )
    assert (
        _discretize_with_hysteresis(0.66, prev_level="proficient", bypass_deadzone=False)
        == "intermediate"
    )

    # Active misconception / pace click bypasses deadzone (0.70 < 0.72 -> intermediate)
    assert (
        _discretize_with_hysteresis(0.70, prev_level="proficient", bypass_deadzone=True)
        != "proficient"
    )

    db_path = tmp_path / "topic_mastery.sqlite3"
    conn = sqlite3.connect(db_path)
    try:
        ensure_cognition_schema(conn)
        kc_id = resolve_or_mint_kc(conn, workspace_id="ws1", label="eigenvalues", user_id="u1")
        now_ts = time.time()
        for idx in range(5):
            append_cognitive_evidence(
                conn,
                user_id="u1",
                workspace_id="ws1",
                event={
                    "kc_id": kc_id,
                    "source_brain": "practice",
                    "source_ref_id": f"ev-{idx}",
                    "material_id": "mat_a",
                    "event_kind": "quiz_attempt",
                    "is_correct": True,
                    "score": 0.95,
                    "observed_at": now_ts + idx,
                },
            )
        conn.commit()

        sig_a = estimate_topic_mastery(
            conn,
            user_id="u1",
            workspace_id="ws1",
            material_id="mat_a",
            user_text="eigenvalues",
            now=now_ts + 10,
        )
        assert sig_a.matched_kc_count >= 1
        assert sig_a.score > 0.50

        # Cross-material isolation: mat_b must not inherit mat_a's KC evidence
        sig_b = estimate_topic_mastery(
            conn,
            user_id="u1",
            workspace_id="ws1",
            material_id="mat_b",
            user_text="eigenvalues",
            now=now_ts + 10,
        )
        assert sig_b.matched_kc_count == 0
        assert sig_b.score < sig_a.score

        t0 = time.perf_counter()
        for _ in range(20):
            estimate_topic_mastery(
                conn,
                user_id="u1",
                workspace_id="ws1",
                material_id="mat_a",
                user_text="eigenvalues",
                now=now_ts + 10,
            )
        avg_ms = ((time.perf_counter() - t0) / 20.0) * 1000.0
        assert avg_ms < 2.0
    finally:
        conn.close()


def test_f03_pedagogy_policy_uninitialized_default_and_priority_chain() -> None:
    """D4 uninitialized profile defaults to undergrad_exam; guardian > session > paper > ws > acct."""
    from deeptutor.services.cognition.pedagogy_policy import (
        ContextOverrideSignal,
        compile_interaction_policy,
    )
    from deeptutor.services.settings.cognitive_profile import (
        UnifiedLearningProfile,
        WorkspaceLearningOverride,
    )

    uninit = compile_interaction_policy(profile=None, context=ContextOverrideSignal())
    assert uninit.effective_band == "undergrad_exam"
    assert uninit.band_source == "default"

    acct_profile = UnifiedLearningProfile(initialized=True, cognitive_band="foundational")

    # Workspace beats account
    ws_wins = compile_interaction_policy(
        profile=acct_profile,
        context=ContextOverrideSignal(
            workspace_override=WorkspaceLearningOverride(cognitive_band="research_pro")
        ),
    )
    assert ws_wins.effective_band == "research_pro"
    assert ws_wins.band_source == "workspace"

    # Paper overrides pedagogy/source above workspace
    paper_wins = compile_interaction_policy(
        profile=acct_profile,
        context=ContextOverrideSignal(
            material_kind="paper",
            workspace_override=WorkspaceLearningOverride(cognitive_band="foundational"),
        ),
    )
    assert paper_wins.band_source == "material_paper"
    assert paper_wins.effective_pedagogy == "direct"

    # Session overrides paper & workspace
    session_wins = compile_interaction_policy(
        profile=acct_profile,
        context=ContextOverrideSignal(
            material_kind="paper",
            workspace_override=WorkspaceLearningOverride(cognitive_band="foundational"),
            session_band_override="undergrad_exam",
        ),
    )
    assert session_wins.effective_band == "undergrad_exam"
    assert session_wins.band_source == "session"

    # Guardian lock overrides session, paper, and workspace
    guardian_wins = compile_interaction_policy(
        profile=acct_profile,
        context=ContextOverrideSignal(
            material_kind="paper",
            workspace_override=WorkspaceLearningOverride(cognitive_band="research_pro"),
            session_band_override="research_pro",
            guardian_locked_band="foundational",
        ),
    )
    assert guardian_wins.effective_band == "foundational"
    assert guardian_wins.band_source == "guardian_lock"


def test_f03_learner_profile_v1_vs_v2_schema_version_and_validation() -> None:
    """Legacy 6-field payloads retain schema_version==1 while v2 payloads emit schema_version==2."""
    v1_payload = {
        "age": 14,
        "grade_level": "junior_high",
        "curriculum": "math",
        "language": "zh-CN",
        "reading_level": "intermediate",
        "explanation_style": "step_by_step",
    }
    norm_v1 = normalize_profile(v1_payload)
    assert norm_v1 is not None
    assert norm_v1["schema_version"] == 1
    band, sub = infer_initial_cognitive_band_from_v1(norm_v1)
    assert (band, sub) == ("foundational", "junior_high")

    v2_payload = {
        **v1_payload,
        "cognitive_band": "foundational",
        "sub_band": "junior_high",
        "guardian_band_lock": True,
    }
    norm_v2 = normalize_profile(v2_payload)
    assert norm_v2 is not None
    assert norm_v2["schema_version"] == 2
    assert norm_v2["guardian_band_lock"] is True

    for invalid in (
        {"age": 2},
        {"age": 121},
        {"age": True},
        {"cognitive_band": "olympiad_pro"},
        {"sub_band": "kindergarten"},
        {"guardian_band_lock": "yes"},
        {"grade_level": "bad\x00value"},
        {"curriculum": "x" * 81},
    ):
        with pytest.raises(ValueError):
            normalize_profile(invalid)


def test_f03_turn_request_pedagogy_turn_rejects_extra_and_out_of_range() -> None:
    """TurnRequest.pedagogy_turn forbids extra fields and enforces step/pace/excerpt bounds."""
    valid = TurnRequest(
        content="Explain Bayes rule",
        pedagogy_turn=PedagogyTurnClientConfig(
            feynman_action="auto",
            one_bite_action="continue",
            one_bite_step_index=12,
            pace_delta_step=-1,
            cognitive_lens="analogy",
            lens_selection_excerpt="P(A|B) = P(B|A)P(A)/P(B)",
        ),
    )
    assert valid.pedagogy_turn is not None
    assert valid.pedagogy_turn.one_bite_step_index == 12

    for bad_cfg in (
        {"unknown_field": 1},
        {"one_bite_step_index": 13},
        {"one_bite_step_index": -1},
        {"pace_delta_step": 2},
        {"pace_delta_step": -2},
        {"feynman_action": "force_skip"},
        {"one_bite_action": "skip"},
        {"cognitive_lens": "invalid_lens"},
        {"lens_selection_excerpt": "a" * 2001},
    ):
        with pytest.raises(ValidationError):
            TurnRequest(content="hi", pedagogy_turn=bad_cfg)  # type: ignore[arg-type]


def test_f03_ws_rejects_invalid_protocol_version_and_invalid_json(e2e_client) -> None:
    """WS /ws returns structured protocol_error on invalid JSON, non-dict, bad version, or invalid pedagogy_turn."""
    client, _env = e2e_client
    with client.websocket_connect("/ws") as ws:
        ws.send_text("{not valid json")
        err_json = ws.receive_json()
        assert err_json["type"] == "protocol_error"
        assert err_json["error_code"] == "invalid_json"

        ws.send_text(json.dumps(["not", "an", "object"]))
        err_arr = ws.receive_json()
        assert err_arr["type"] == "protocol_error"
        assert err_arr["error_code"] == "invalid_command"

        ws.send_json({"type": "ping", "protocol_version": "1.0"})
        err_ver = ws.receive_json()
        assert err_ver["type"] == "protocol_error"
        assert err_ver["error_code"] == "unsupported_protocol_version"

        ws.send_json(
            {
                "type": "start_turn",
                "protocol_version": "2.0",
                "content": "hello",
                "pedagogy_turn": {"one_bite_step_index": 13, "unknown_key": True},
            }
        )
        err_cmd = ws.receive_json()
        assert err_cmd["type"] == "protocol_error"
        assert err_cmd["error_code"] == "invalid_command"
