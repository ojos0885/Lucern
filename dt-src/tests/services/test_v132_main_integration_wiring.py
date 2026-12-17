"""Integration tests for Lucern v1.3.2 main-control wiring across merged tracks."""

from __future__ import annotations

from pathlib import Path

from deeptutor.api.utils.task_id_manager import TaskIDManager
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.scheduler import recommend_cost_aware_retention
from deeptutor.services.cognition.analogy_transfer_store import (
    record_analogy_transfer_signal,
    suggest_familiar_domain_prompt,
)
from deeptutor.visualizers.inline_gating import resolve_inline_visuals_gate


def test_task_id_manager_rotates_terminal_keys_without_breaking_active_reuse() -> None:
    mgr = TaskIDManager()
    mgr._task_ids = {}
    mgr._task_metadata = {}

    first_id = mgr.generate_task_id("kb_upload", "demo_kb_key")
    # Active running task keeps idempotent reuse
    assert mgr.generate_task_id("kb_upload", "demo_kb_key") == first_id

    # Terminal status releases task_key and detaches archived metadata (#3393)
    mgr.update_task_status(first_id, "completed")
    second_id = mgr.generate_task_id("kb_upload", "demo_kb_key")
    assert second_id != first_id
    assert mgr.get_task_id("demo_kb_key") == second_id
    assert mgr.get_task_metadata(first_id)["task_key"] is None


def test_inline_visuals_gate_exposes_weak_model_degradation_metadata() -> None:
    frontier_ctx = UnifiedContext(
        user_message="画一个二次函数图像解释顶点变化",
        language="zh",
        metadata={"_model_tier": "frontier"},
    )
    frontier_dec = resolve_inline_visuals_gate(frontier_ctx)
    assert frontier_dec.enabled is True
    assert frontier_dec.visual_mode == "interactive_html"
    assert frontier_dec.use_static_svg_template is False

    local_ctx = UnifiedContext(
        user_message="画个示意图解释二次函数顶点变化",
        language="zh",
        metadata={"_model_tier": "local_7b_14b"},
    )
    local_dec = resolve_inline_visuals_gate(local_ctx)
    assert local_dec.enabled is True
    assert local_dec.visual_mode == "static_svg_template"
    assert local_dec.use_static_svg_template is True
    assert local_dec.to_metadata()["degradation_strategy"] == "static_deterministic_svg_template"


def test_fsrs6_cost_aware_retention_bounds_and_exam_floor() -> None:
    normal = recommend_cost_aware_retention(
        stability_days=12.0,
        review_cost_seconds=25.0,
        lapse_penalty_seconds=120.0,
    )
    assert 0.75 <= normal["desired_retention"] <= 0.96
    assert normal["recommended_interval_days"] > 0

    exam_soon = recommend_cost_aware_retention(
        stability_days=12.0,
        review_cost_seconds=25.0,
        lapse_penalty_seconds=120.0,
        days_until_exam=5.0,
    )
    assert exam_soon["desired_retention"] >= 0.92


def test_gentle_familiar_domain_suggestion_respects_pure_math_opt_out(tmp_path: Path) -> None:
    db = tmp_path / "analogy.sqlite"
    # Positive transfer signals + 0 configured domains -> gentle suggestion
    record_analogy_transfer_signal(
        db,
        signal_kind="explicit_feedback",
        outcome="helpful",
        subject_id="u_linalg",
        now=1000.0,
    )
    record_analogy_transfer_signal(
        db,
        signal_kind="followup_success",
        outcome="passed",
        subject_id="u_linalg",
        now=1010.0,
    )
    pos = suggest_familiar_domain_prompt(
        db,
        subject_id="u_linalg",
        existing_domains=(),
        now=1020.0,
    )
    assert pos["should_suggest"] is True
    assert pos["message"]

    # Already configured >= 2 domains -> never nag
    configured = suggest_familiar_domain_prompt(
        db,
        subject_id="u_linalg",
        existing_domains=("音乐", "摄影"),
        now=1020.0,
    )
    assert configured["should_suggest"] is False

    # Two consecutive pure-math opt-outs -> sentinel downweights and suppresses suggestion
    record_analogy_transfer_signal(
        db,
        signal_kind="pure_math_opt_out",
        outcome="opt_out",
        subject_id="u_linalg",
        now=1030.0,
    )
    record_analogy_transfer_signal(
        db,
        signal_kind="pure_math_opt_out",
        outcome="opt_out",
        subject_id="u_linalg",
        now=1040.0,
    )
    opted_out = suggest_familiar_domain_prompt(
        db,
        subject_id="u_linalg",
        existing_domains=(),
        now=1050.0,
    )
    assert opted_out["should_suggest"] is False
