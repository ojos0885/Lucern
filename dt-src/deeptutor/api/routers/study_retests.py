from __future__ import annotations

import asyncio
from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from deeptutor.api.card_access import require_card_material as _assert_material_access
from deeptutor.api.contracts.responses import practice as practice_responses
from deeptutor.services.practice.closed_book import (
    list_due_closed_book_retests,
    register_hint_assisted_solve,
    submit_closed_book_retest,
)
from deeptutor.services.practice.scheduler import load_study_target, save_study_target
from deeptutor.services.session import get_sqlite_session_store

router = APIRouter()


def _db_path() -> Path:
    return Path(get_sqlite_session_store().db_path)


async def _bound_card_material(entry_id: int, supplied: str) -> str:
    """Retests and their derived records must retain their original provenance."""
    _assert_material_access(supplied)
    if not entry_id:
        return supplied
    entry = await get_sqlite_session_store().get_notebook_entry(entry_id)
    if entry is None:
        raise HTTPException(404, "Question not found")
    stored = str(entry.get("material_id") or "")
    _assert_material_access(stored)
    if stored and supplied and stored != supplied:
        raise HTTPException(422, "Conflicting material for this question")
    return stored or supplied


class ClosedBookRegisterRequest(BaseModel):
    solve_event_id: str | None = Field(default=None, min_length=1, max_length=200)
    entry_id: int = Field(default=0, ge=0)
    kc_id: str = Field(default="", max_length=120)
    material_id: str = Field(default="", max_length=120)
    question: str = Field(..., min_length=1, max_length=2000)
    expected_answer: str = Field(..., min_length=1, max_length=600)
    hints_used: int = Field(..., ge=0, le=20)
    misconception_code: str = Field(default="", max_length=80)
    retest_delay_hours: float = Field(default=24.0, ge=24, le=720)


class ClosedBookSubmitRequest(BaseModel):
    retest_id: str = Field(..., min_length=3, max_length=64)
    user_answer: str = Field(..., min_length=1, max_length=2000)
    hints_used: int = Field(default=0, ge=0, le=20)
    derivation_steps: str = Field(default="", max_length=8000)
    language: str = Field(default="zh", max_length=16)


@router.get(
    "/closed-book/retests",
    response_model=practice_responses.GetClosedBookRetestsResponse,
    response_model_exclude_unset=True,
)
async def get_closed_book_retests(include_upcoming: bool = Query(default=True)):
    """WP-P2.2 / SYN-34: List due or upcoming 24h anti-illusion closed-book retests."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    allowed_ids = assigned_reading_material_ids()
    items = await asyncio.to_thread(
        list_due_closed_book_retests,
        _db_path(),
        include_upcoming=include_upcoming,
    )
    if allowed_ids is not None:
        visible = []
        for item in items:
            try:
                await _bound_card_material(
                    int(item.get("entry_id") or 0), str(item.get("material_id") or "")
                )
            except HTTPException:
                continue
            visible.append(item)
        items = visible
    return {"synergy_id": "SYN-34", "count": len(items), "retests": items}


@router.post(
    "/closed-book/register",
    response_model=practice_responses.PostRegisterClosedBookResponse,
    response_model_exclude_unset=True,
)
async def post_register_closed_book(payload: ClosedBookRegisterRequest):
    """WP-P2.2 / SYN-34: Trigger 24h closed-book gate & FSRS stability cap when hints_used > 0."""
    material_id = await _bound_card_material(payload.entry_id, payload.material_id)
    try:
        return await asyncio.to_thread(
            register_hint_assisted_solve,
            _db_path(),
            entry_id=payload.entry_id,
            kc_id=payload.kc_id,
            material_id=material_id,
            question=payload.question,
            expected_answer=payload.expected_answer,
            hints_used=payload.hints_used,
            misconception_code=payload.misconception_code,
            solve_event_id=payload.solve_event_id,
            retest_delay_hours=payload.retest_delay_hours,
        )
    except LookupError as exc:
        raise HTTPException(404, "Question not found") from exc


@router.post(
    "/closed-book/submit",
    response_model=practice_responses.PostSubmitClosedBookResponse,
    response_model_exclude_unset=True,
)
async def post_submit_closed_book(payload: ClosedBookSubmitRequest):
    """WP-P2.2 / SYN-34: Submit closed-book retest (requires hints_used == 0 to unlock mastery)."""
    db = _db_path()
    if db.exists():
        with closing(sqlite3.connect(db, timeout=5)) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_closed_book_retests'"
            ).fetchone()
            if has_tbl:
                row = conn.execute(
                    "SELECT material_id,entry_id FROM practice_closed_book_retests WHERE retest_id = ?",
                    (payload.retest_id,),
                ).fetchone()
                if row:
                    await _bound_card_material(int(row[1] or 0), str(row[0] or ""))
    try:
        return await asyncio.to_thread(
            submit_closed_book_retest,
            db,
            retest_id=payload.retest_id,
            user_answer=payload.user_answer,
            hints_used=payload.hints_used,
            derivation_steps=payload.derivation_steps,
            language=payload.language,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


GoalTier = Literal["L0_overview", "L1_pass60", "L2_solid80", "L3_high90", "L4_mastery95"]


class MaterialStudyTarget(BaseModel):
    tier: GoalTier
    exam_date: date | None = None


def _public_target(target: dict) -> dict:
    return {"tier": target.get("active_goal_tier"), "exam_date": target.get("exam_date")}


@router.get("/materials/{material_id}/study-target")
async def get_material_target(material_id: str):
    _assert_material_access(material_id)
    target = await asyncio.to_thread(load_study_target, material_id=material_id)
    return _public_target(target)


@router.put(
    "/materials/{material_id}/study-target",
    response_model=practice_responses.SetMaterialTargetResponse,
    response_model_exclude_unset=True,
)
async def set_material_target(material_id: str, payload: MaterialStudyTarget):
    _assert_material_access(material_id)
    from deeptutor.reading.paper_guard import resolve_material_kind

    if resolve_material_kind(material_id) == "paper":
        if payload.tier != "L0_overview" or payload.exam_date is not None:
            raise HTTPException(
                422,
                "Academic papers stay on L0 overview mode and cannot set exam-prep tiers or exam dates.",
            )
    target = await asyncio.to_thread(
        save_study_target,
        material_id=material_id,
        active_goal_tier=payload.tier,
        desired_retention={
            "L0_overview": 0.8,
            "L1_pass60": 0.85,
            "L2_solid80": 0.90,
            "L3_high90": 0.93,
            "L4_mastery95": 0.95,
        }[payload.tier],
        overview_only_no_debt=payload.tier == "L0_overview",
        exam_date=payload.exam_date.isoformat() if payload.exam_date else "",
    )
    return _public_target(target)
