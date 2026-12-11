"""Unit tests for R85 declarative task step checklist service."""

from __future__ import annotations

from deeptutor.services.plan_steps import (
    MAX_PLAN_STEPS,
    PlanStepItem,
    build_steps_snapshot_metadata,
    finalize_steps_snapshot,
    normalize_plan_steps,
)


def test_normalize_plan_steps_enforces_cap_and_validates_statuses() -> None:
    raw = [
        {"id": "dup", "title": "  Step   one  ", "status": "done", "detail": "0.8s"},
        {"id": "dup", "title": "Step two", "status": "in_progress"},
        {"id": "bad-status", "title": "Step three", "status": "bogus_state"},
        {"id": "empty", "title": "   ", "status": "pending"},
        *[
            {"id": f"extra-{i}", "title": f"Extra {i}", "status": "pending"}
            for i in range(20)
        ],
    ]
    steps = normalize_plan_steps(raw)
    assert len(steps) == MAX_PLAN_STEPS
    assert steps[0].title == "Step one"
    assert steps[0].status == "done"
    assert steps[1].id == "dup-2"
    assert steps[2].status == "pending"


def test_finalize_steps_snapshot_closes_lingering_in_progress_on_success() -> None:
    steps = [
        PlanStepItem(id="s1", title="Fetch context", status="done"),
        PlanStepItem(id="s2", title="Compose answer", status="in_progress"),
        PlanStepItem(id="s3", title="Verify citations", status="pending"),
    ]
    settled = finalize_steps_snapshot(steps, succeeded=True)
    assert [s.status for s in settled] == ["done", "done", "pending"]


def test_finalize_steps_snapshot_marks_interrupted_step_failed_and_retryable() -> None:
    steps = [
        PlanStepItem(id="s1", title="Parse PDF", status="done"),
        PlanStepItem(id="s2", title="OCR scanned pages", status="in_progress"),
        PlanStepItem(id="s3", title="Approve cost", status="waiting_approval", approval_token="tok"),
        PlanStepItem(id="s4", title="Build index", status="pending"),
    ]
    settled = finalize_steps_snapshot(steps, succeeded=False)
    assert [s.status for s in settled] == ["done", "failed", "skipped", "pending"]
    assert settled[1].retryable is True
    assert settled[2].approval_token == ""


def test_build_steps_snapshot_metadata_wire_shape() -> None:
    meta = build_steps_snapshot_metadata(
        [
            {"id": "a", "title": "Read outline", "status": "done", "detail": "0.3s"},
            {"id": "b", "title": "Inspect page 42", "status": "in_progress"},
            {"id": "c", "title": "Draft proof", "status": "pending"},
        ],
        source="deep_research",
        title="Literature synthesis",
    )
    assert meta["trace_kind"] == "steps_snapshot"
    snap = meta["steps_snapshot"]
    assert snap["version"] == 1
    assert snap["completed_count"] == 1
    assert snap["total_count"] == 3
    assert snap["active_step_id"] == "b"
    assert len(snap["steps"]) == 3
