"""Regression tests for the Lucern v1.1.0 Before-vs-After tutor voice & inline visuals eval."""

from __future__ import annotations

from deeptutor.eval.tutor_voice_visuals_eval import (
    EVAL_SCENARIOS,
    run_before_after_evaluation,
)


def test_before_after_tutor_voice_and_inline_visuals_eval() -> None:
    report = run_before_after_evaluation()
    assert report["schema"] == "lucern.tutor_voice_visuals_eval.v1"
    assert report["evidence_mode"] == "offline_deterministic_contract_audit"
    assert report["scenario_count"] == len(EVAL_SCENARIOS)
    assert report["scenario_count"] >= 18

    summary = report["before_vs_after"]
    # Part A: bureaucratic templates stripped, overfit removed, direct_escape contradiction fixed
    assert summary["bureaucratic_markers_in_core_prompts"]["before"] > 0
    assert summary["bureaucratic_markers_in_core_prompts"]["after"] == 0
    assert summary["reading_yaml_overfit_patch_present"]["before"] is True
    assert summary["reading_yaml_overfit_patch_present"]["after"] is False
    assert summary["direct_escape_vs_try_first_contradiction"]["before"] is True
    assert summary["direct_escape_vs_try_first_contradiction"]["after"] is False
    assert summary["guardian_strict_lock_preserved"] is True
    assert summary["persona_elevated_above_pedagogy"] is True
    assert summary["voice_preserving_review_prompts"] == {"zh": True, "en": True}
    assert summary["citation_and_security_invariants_retained"] == {"zh": True, "en": True}
    assert summary["direct_escape_consistency"] == "3/3"

    # Part B: inline visuals coverage, anti-overdraw, local 7B-14B gating, lean standing tokens, KV-cache
    assert summary["visual_worthy_chat_coverage"]["before"].startswith("0/")
    assert summary["visual_worthy_chat_coverage"]["after"].endswith("(100%)")
    assert summary["anti_overdraw_blocking"]["after"].endswith("(100%)")
    assert summary["local_7b_14b_tier_gating_accuracy"] == "2/2"
    assert summary["overall_visual_gate_accuracy"] == f"{len(EVAL_SCENARIOS)}/{len(EVAL_SCENARIOS)}"
    assert summary["standing_visual_hint_tokens_zh"] <= 400
    assert summary["kv_cache_zone_a_sha256_invariant"] is True
    assert summary["kv_cache_zone_a_tokens"] <= 1500

    # Part C (v1.2.0): microcards gating & anti-abuse, passive visual state anti-redraw, 2D conflicts
    v12 = report["v1_2_microcards_and_visual_loop"]
    assert v12["microcard_gate_accuracy"] == "7/7"
    assert v12["microcard_hint_bureaucracy_hits"] == 0
    assert v12["microcard_parser_roundtrip_ok"] is True
    assert v12["passive_state_anti_redraw_ok"] is True
    assert v12["whiteboard_2d_conflict_detector_ok"] is True

    # Zero bureaucratic markers across every single compiled scenario policy
    assert all(row["policy_bureaucracy_hits"] == 0 for row in report["scenarios"])
