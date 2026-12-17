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


def test_kb_get_progress_populates_status_from_stage(monkeypatch, tmp_path):
    """GET /api/knowledge-bases/{kb_name}/progress must validate when ProgressTracker returns stage without status."""
    from deeptutor.api.contracts.responses import knowledge as knowledge_responses
    from deeptutor.api.routers.knowledge import indexing_and_sources as mod
    from pydantic import TypeAdapter

    class _FakeResource:
        name = "demo_kb"
        base_dir = tmp_path

    class _FakeTracker:
        def __init__(self, _name, _base_dir):
            pass

        def get_progress(self):
            return {
                "kb_name": "demo_kb",
                "task_id": "kb_upload_1",
                "stage": "completed",
                "message": "Successfully processed 3 files!",
                "current": 3,
                "total": 3,
                "progress_percent": 100,
            }

    monkeypatch.setattr(mod, "resolve_kb", lambda _kb: _FakeResource())
    monkeypatch.setattr(mod, "ProgressTracker", _FakeTracker)

    payload = mod.get_progress("demo_kb")
    validated = TypeAdapter(knowledge_responses.GetProgressResponse).validate_python(payload)
    assert validated is not None
    assert validated.status == "completed"
    assert validated.message == "Successfully processed 3 files!"
    assert payload["stage"] == "completed"
    assert payload["progress_percent"] == 100


def test_privacy_scrub_preserves_cjk_punctuation_around_loopback_urls():
    """Loopback URL redaction must stop at CJK commas and closing parentheses."""
    from deeptutor.notes.anki_export import scrub_export_privacy

    raw = (
        "（调试痕迹 sk-proj-secretkey999888777666，"
        "http://127.0.0.1:8001/api/debug，"
        "C:\\Users\\bob\\AppData\\Lucern）参考价 $10"
    )
    scrubbed = scrub_export_privacy(raw)
    assert "sk-proj-" not in scrubbed
    assert "127.0.0.1" not in scrubbed
    assert "bob" not in scrubbed
    assert "[redacted-key]" in scrubbed
    assert "[local-url]" in scrubbed
    assert "$10" in scrubbed
    # Chinese comma and closing parenthesis must remain intact
    assert "（调试痕迹 [redacted-key]，[local-url]，" in scrubbed
    assert scrubbed.endswith("）参考价 $10")


def test_request_validation_sanitizer_serializes_pydantic_value_errors():
    """Pydantic v2 ctx.error ValueError objects must serialize cleanly to JSON instead of crashing 422 -> 500."""
    import json

    from deeptutor.api.main import _sanitize_validation_payload

    payload = [
        {
            "type": "value_error",
            "loc": ("body", "origin_ref"),
            "msg": "Value error, origin_ref required",
            "ctx": {"error": ValueError("origin_ref required")},
        }
    ]
    sanitized = _sanitize_validation_payload(payload)
    dumped = json.dumps({"detail": sanitized})
    assert "origin_ref required" in dumped


