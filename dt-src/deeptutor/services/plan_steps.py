"""Declarative task step checklist snapshots for multi-step turns and background jobs.

Emits structured ``steps_snapshot`` payloads carried inside ``StreamEventType.PROGRESS``
metadata (100% backwards-compatible with v2 turn protocol and replayable event logs).

Key invariants enforced here:
- Discrete, event-driven steps only — never synthetic percentage progress bars.
- Bounded to at most 12 steps so the UI stays scannable (Goal-Gradient + CLT).
- Deterministic terminal reconciliation via :func:`finalize_steps_snapshot` so a
  settled or failed turn never leaves an eternal in-progress spinner on screen.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Sequence

StepStatus = Literal[
    "pending",
    "in_progress",
    "paused",
    "done",
    "waiting_approval",
    "failed",
    "skipped",
]

VALID_STEP_STATUSES: frozenset[str] = frozenset(
    {"pending", "in_progress", "paused", "done", "waiting_approval", "failed", "skipped"}
)
MAX_PLAN_STEPS = 12
MAX_STEP_TITLE_CHARS = 120
MAX_STEP_DETAIL_CHARS = 120


@dataclass(frozen=True, slots=True)
class PlanStepItem:
    id: str
    title: str
    status: StepStatus = "pending"
    detail: str = ""
    retryable: bool = False
    approval_token: str = ""
    trace_group_id: str = ""

    def to_wire(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "status": self.status,
        }
        if self.detail:
            payload["detail"] = self.detail
        if self.retryable:
            payload["retryable"] = True
        if self.approval_token:
            payload["approval_token"] = self.approval_token
        if self.trace_group_id:
            payload["trace_group_id"] = self.trace_group_id
        return payload


def normalize_plan_steps(raw_steps: Sequence[PlanStepItem | dict[str, Any]]) -> list[PlanStepItem]:
    """Validate, bound, and deduplicate a list of declarative plan steps."""
    normalized: list[PlanStepItem] = []
    seen_ids: set[str] = set()
    for idx, entry in enumerate(raw_steps):
        if len(normalized) >= MAX_PLAN_STEPS:
            break
        if isinstance(entry, PlanStepItem):
            raw_id = entry.id
            raw_title = entry.title
            raw_status = entry.status
            raw_detail = entry.detail
            retryable = entry.retryable
            approval_token = entry.approval_token
            trace_group_id = entry.trace_group_id
        elif isinstance(entry, dict):
            raw_id = str(entry.get("id") or f"step-{idx + 1}")
            raw_title = str(entry.get("title") or "")
            raw_status = str(entry.get("status") or "pending").strip().lower()
            raw_detail = str(entry.get("detail") or "")
            retryable = bool(entry.get("retryable", False))
            approval_token = str(entry.get("approval_token") or "")
            trace_group_id = str(entry.get("trace_group_id") or "")
        else:
            continue

        title = " ".join(raw_title.split()).strip()[:MAX_STEP_TITLE_CHARS]
        if not title:
            continue

        step_id = str(raw_id or f"step-{idx + 1}").strip()[:64] or f"step-{idx + 1}"
        if step_id in seen_ids:
            step_id = f"{step_id}-{idx + 1}"
        seen_ids.add(step_id)

        status: StepStatus = (
            raw_status if raw_status in VALID_STEP_STATUSES else "pending"  # type: ignore[assignment]
        )
        detail = " ".join(raw_detail.split()).strip()[:MAX_STEP_DETAIL_CHARS]

        normalized.append(
            PlanStepItem(
                id=step_id,
                title=title,
                status=status,
                detail=detail,
                retryable=retryable,
                approval_token=approval_token.strip()[:128],
                trace_group_id=trace_group_id.strip()[:128],
            )
        )
    return normalized


def finalize_steps_snapshot(
    steps: Sequence[PlanStepItem | dict[str, Any]],
    *,
    succeeded: bool,
) -> list[PlanStepItem]:
    """Deterministically close open steps when a turn or background job finishes."""
    normalized = normalize_plan_steps(steps)
    settled: list[PlanStepItem] = []
    for item in normalized:
        if item.status == "in_progress":
            next_status: StepStatus = "done" if succeeded else "failed"
            settled.append(
                PlanStepItem(
                    id=item.id,
                    title=item.title,
                    status=next_status,
                    detail=item.detail,
                    retryable=item.retryable or (not succeeded),
                    approval_token="",
                    trace_group_id=item.trace_group_id,
                )
            )
        elif item.status == "waiting_approval" and not succeeded:
            settled.append(
                PlanStepItem(
                    id=item.id,
                    title=item.title,
                    status="skipped",
                    detail=item.detail,
                    retryable=item.retryable,
                    approval_token="",
                    trace_group_id=item.trace_group_id,
                )
            )
        else:
            settled.append(item)
    return settled


def build_steps_snapshot_metadata(
    steps: Sequence[PlanStepItem | dict[str, Any]],
    *,
    source: str = "plan_steps",
    title: str = "",
    version: int = 1,
    paused: bool = False,
    pause_reason_code: str = "",
    checkpoint_saved: bool = False,
) -> dict[str, Any]:
    """Build the ``metadata`` payload attached to ``StreamEventType.PROGRESS``."""
    normalized = normalize_plan_steps(steps)
    done_count = sum(1 for s in normalized if s.status == "done")
    active_ids = [s.id for s in normalized if s.status in {"in_progress", "paused"}]
    active = next((s for s in normalized if s.status in {"in_progress", "paused"}), None)
    snapshot: dict[str, Any] = {
        "version": version,
        "title": title.strip()[:100],
        "completed_count": done_count,
        "total_count": len(normalized),
        "active_step_id": active.id if active else "",
        "steps": [item.to_wire() for item in normalized],
    }
    if version >= 2 or paused or pause_reason_code or checkpoint_saved:
        snapshot["version"] = max(2, int(version))
        snapshot["active_step_ids"] = active_ids
        snapshot["paused"] = bool(paused)
        if pause_reason_code:
            snapshot["pause_reason_code"] = pause_reason_code.strip()[:64]
        if checkpoint_saved:
            snapshot["checkpoint_saved"] = True
    return {
        "trace_kind": "steps_snapshot",
        "source": source,
        "steps_snapshot": snapshot,
    }
