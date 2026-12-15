"""Pydantic schemas and SQLite DDL for SocraticDrill (M2-02)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DrillTrack = Literal["textbook", "paper"]
DrillStatus = Literal["active", "completed", "abandoned"]
DrillVerdict = Literal["solid", "partial", "misconception", "slip", "unclear"]
DrillRouteDest = Literal["none", "fsrs_staged", "paper_note", "fsrs_opt_in"]

SOCRATIC_DRILLS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS reading_socratic_drills (
    drill_id TEXT PRIMARY KEY,
    material_id TEXT NOT NULL,
    material_revision INTEGER NOT NULL,
    track TEXT NOT NULL,
    page_from INTEGER NOT NULL,
    page_to INTEGER NOT NULL,
    status TEXT NOT NULL,
    current_index INTEGER NOT NULL DEFAULT 0,
    session_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_socratic_drills_material
    ON reading_socratic_drills(material_id, created_at DESC);
"""


class SocraticDrillItemServer(BaseModel):
    """Server-only drill item persisted in SQLite; NEVER serialized to clients directly."""

    model_config = ConfigDict(extra="forbid")

    item_id: str
    index: int = Field(ge=0, le=5)
    question: str = Field(min_length=1, max_length=600)
    locator: int = Field(ge=1)
    expected_key_points: list[str] = Field(min_length=1, max_length=4)
    evidence_quote: str = Field(min_length=1, max_length=600)
    common_misconception: str = Field(default="", max_length=300)
    followup_count: int = Field(default=0, ge=0, le=2)
    max_followups: int = Field(default=1, ge=1, le=2)
    active_followup_prompt: str = Field(default="", max_length=600)
    attempts: list[dict[str, str]] = Field(default_factory=list)
    resolved: bool = False
    final_verdict: DrillVerdict | None = None
    blindspot_summary: str = Field(default="", max_length=400)
    routed_destination: DrillRouteDest = "none"
    routed_ref_id: str = ""


class SocraticDrillSessionServer(BaseModel):
    """Server-only persisted drill session state."""

    model_config = ConfigDict(extra="forbid")

    drill_id: str
    material_id: str
    material_revision: int = Field(ge=1)
    track: DrillTrack
    page_from: int = Field(ge=1)
    page_to: int = Field(ge=1)
    language: Literal["zh", "en"] = "zh"
    session_id: str = ""
    status: DrillStatus = "active"
    current_index: int = Field(default=0, ge=0)
    items: list[SocraticDrillItemServer] = Field(min_length=1, max_length=5)
    created_at: float
    updated_at: float


class SocraticDrillItemPublic(BaseModel):
    """Client-safe projection: hides rubric/key-points and withholds evidence_quote until resolved."""

    model_config = ConfigDict(extra="forbid")

    item_id: str
    index: int
    question: str
    locator: int
    followup_count: int
    max_followups: int
    active_followup_prompt: str = ""
    resolved: bool = False
    final_verdict: DrillVerdict | None = None
    blindspot_summary: str = ""
    evidence_quote: str = ""
    routed_destination: DrillRouteDest = "none"
    routed_ref_id: str = ""


class SocraticDrillPublicView(BaseModel):
    """Client-safe drill session view exposing only unlocked items [:current_index + 1]."""

    model_config = ConfigDict(extra="forbid")

    drill_id: str
    material_id: str
    material_revision: int
    track: DrillTrack
    page_from: int
    page_to: int
    status: DrillStatus
    current_index: int
    total_items: int
    items: list[SocraticDrillItemPublic]


class StartDrillRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_from: int = Field(ge=1)
    page_to: int = Field(ge=1)
    language: Literal["zh", "en"] = "zh"
    session_id: str = Field(default="", max_length=200)


class DrillAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    item_id: str = Field(min_length=1, max_length=64)
    answer_text: str = Field(min_length=1, max_length=4_000)
    input_mode: Literal["text", "voice", "math"] = "text"


class DrillAnswerResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str
    verdict: DrillVerdict
    what_is_solid: str
    misalignment: str
    missing_link: str
    needs_followup: bool
    followup_prompt: str = ""
    unlocked_next: bool
    routed_destination: DrillRouteDest = "none"
    routed_ref_id: str = ""
    session: SocraticDrillPublicView


class DrillOptInMemoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_ids: list[str] = Field(min_length=1, max_length=3)
    practice_today_variant: bool = False


class DrillOptInMemoryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    committed_count: int
    entry_ids: list[int]
    immediate_practice_ready: bool = False
    same_day_variant: dict[str, Any] | None = None


def project_drill_item_public(item: SocraticDrillItemServer) -> SocraticDrillItemPublic:
    """Project a server item to public view without rubric leakage."""
    return SocraticDrillItemPublic(
        item_id=item.item_id,
        index=item.index,
        question=item.question,
        locator=item.locator,
        followup_count=item.followup_count,
        max_followups=item.max_followups,
        active_followup_prompt=item.active_followup_prompt,
        resolved=item.resolved,
        final_verdict=item.final_verdict,
        blindspot_summary=item.blindspot_summary if item.resolved else "",
        evidence_quote=item.evidence_quote if item.resolved else "",
        routed_destination=item.routed_destination,
        routed_ref_id=item.routed_ref_id,
    )


def project_drill_public_view(session: SocraticDrillSessionServer) -> SocraticDrillPublicView:
    """Project a drill session exposing strictly unlocked items [:current_index + 1]."""
    total = len(session.items)
    end_idx = min(total, max(1, session.current_index + 1))
    visible = [project_drill_item_public(item) for item in session.items[:end_idx]]
    return SocraticDrillPublicView(
        drill_id=session.drill_id,
        material_id=session.material_id,
        material_revision=session.material_revision,
        track=session.track,
        page_from=session.page_from,
        page_to=session.page_to,
        status=session.status,
        current_index=min(session.current_index, max(0, total - 1)),
        total_items=total,
        items=visible,
    )
