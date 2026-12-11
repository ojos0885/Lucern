"""Domain constants, types, and subject labels for the silent focus ledger."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

SurfaceKind = Literal[
    "whiteboard",
    "step_scaffold",
    "reading",
    "review_card",
    "calc_drill",
]
ActiveSource = Literal["interaction", "whiteboard_audio"]
FlushReason = Literal["blur", "unload", "route_change", "idle", "suspend"]
SegmentStatus = Literal["open", "closed", "truncated_suspend", "truncated_cap"]

VALID_SURFACE_KINDS: frozenset[str] = frozenset(
    {"whiteboard", "step_scaffold", "reading", "review_card", "calc_drill"}
)
VALID_ACTIVE_SOURCES: frozenset[str] = frozenset({"interaction", "whiteboard_audio"})
VALID_FLUSH_REASONS: frozenset[str] = frozenset(
    {"blur", "unload", "route_change", "idle", "suspend"}
)

MAX_HEARTBEAT_DELTA_SEC: float = 45.0
IDLE_GAP_SEC: float = 105.0
MAX_SEGMENT_SEC: float = 14_400.0  # 4 hours
MAX_DAILY_SEC: float = 57_600.0  # 16 hours

SUBJECT_LABELS_ZH: dict[str, str] = {
    "u_calc": "高等数学",
    "u_linalg": "线性代数",
    "u_prob": "概率统计",
    "h_math": "高中数学",
    "h_phys": "高中物理",
    "h_chem": "高中化学",
    "h_bio": "高中生物",
    "j_math": "初中数学",
    "j_phys": "初中物理",
    "j_chem": "初中化学",
}


def subject_label_zh(subject_id: str | None) -> str:
    clean = str(subject_id or "").strip()
    if not clean:
        return "综合学习"
    return SUBJECT_LABELS_ZH.get(clean, clean)


@dataclass(slots=True)
class WrappedFocusAndRoiSnapshot:
    """Read-only wrapped snapshot combining focus duration, calc_drill, and mastery ROI."""

    schema_version: int
    days: int
    timezone: str
    total_focus_minutes: float
    active_days: int
    top_subjects: list[dict[str, Any]]
    calc_drill_levels_passed: int
    calc_drill_attempts: int
    roi_goldmine_resolved: int
    truncated_suspend_count: int
    generated_at: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "days": self.days,
            "timezone": self.timezone,
            "total_focus_minutes": self.total_focus_minutes,
            "active_days": self.active_days,
            "top_subjects": self.top_subjects,
            "calc_drill_levels_passed": self.calc_drill_levels_passed,
            "calc_drill_attempts": self.calc_drill_attempts,
            "roi_goldmine_resolved": self.roi_goldmine_resolved,
            "truncated_suspend_count": self.truncated_suspend_count,
            "generated_at": self.generated_at,
        }
