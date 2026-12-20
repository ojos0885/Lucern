"""Response contracts for the Pure SymPy Kaoyan Calculation 300-Level Engine (`calc_drill`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from . import ResponsePayload


class CalcLevelItem(ResponsePayload):
    level_no: int
    code: str
    title_zh: str
    title_en: str
    generator_id: str
    atlas_kc_id: str
    difficulty: int
    kaoyan_tracks: list[str]
    status: Literal["available", "completed", "mastered"]
    best_accuracy_pct: float | None = None
    attempts_count: int = 0
    streak: int = 0


class CalcDomainCurriculum(ResponsePayload):
    domain_id: str
    title_zh: str
    title_en: str
    total_count: int
    completed_count: int
    levels: list[CalcLevelItem]


class CalcCurriculumResponse(ResponsePayload):
    track: Literal["M1", "M2", "M3"]
    total_levels: int
    completed_levels: int
    mastered_levels: int
    domains: list[CalcDomainCurriculum]


class CalcSessionItem(BaseModel):
    """Strict zero-leak session item (extra='forbid' prevents expected answers on the wire)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True, defer_build=True)

    item_index: int
    seed: int
    prompt_latex: str
    prompt_zh: str
    prompt_en: str = ""
    hint_zh: str
    hint_en: str = ""
    input_kind: Literal["expr", "number", "matrix", "equation", "tuple"]
    expected_format_hint_zh: str
    expected_format_hint_en: str = ""


class CalcSessionResponse(BaseModel):
    """Strict zero-leak session payload (extra='forbid' prevents expected answers on the wire)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True, defer_build=True)

    session_token: str
    level_no: int
    track: Literal["M1", "M2", "M3"]
    domain_id: str
    generator_id: str
    atlas_kc_id: str
    items: list[CalcSessionItem]


class CalcLevelProgressOut(ResponsePayload):
    status: Literal["available", "completed", "mastered"]
    attempts_count: int
    pass_count: int
    best_elapsed_sec: float | None = None
    streak: int


class CalcGradeResponse(ResponsePayload):
    passed: bool
    level_no: int
    seed: int
    misconception_code: str | None = None
    zero_spoiler_hint_zh: str
    zero_spoiler_hint_en: str = ""
    expected_latex: str
    feedback_zh: str
    feedback_en: str = ""
    level_progress: CalcLevelProgressOut
    mutates_learner_kc_state: Literal[False] = False


class CalcDomainRadar(ResponsePayload):
    domain_id: str
    title_zh: str
    title_en: str
    attempts: int
    accuracy_pct: float
    avg_elapsed_sec: float | None = None
    mastery_ratio: float


class CalcSlipSummary(ResponsePayload):
    misconception_code: str
    tag_zh: str
    tag_en: str = ""
    hit_count: int
    recommended_levels: list[int]


class CalcWeaknessRadarResponse(ResponsePayload):
    track: Literal["M1", "M2", "M3"]
    total_attempts: int
    overall_accuracy_pct: float
    domains: list[CalcDomainRadar]
    top_slips: list[CalcSlipSummary]
    recommended_level_nos: list[int]


class CalcDispatchResponse(ResponsePayload):
    dispatched: Literal[True] = True
    path_id: str
    director_session_id: str
    injected_count: int
    launch_href: str
