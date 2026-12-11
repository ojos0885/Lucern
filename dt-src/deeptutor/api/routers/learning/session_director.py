"""Single-Authority Session Director API routes (mounted at /api/mastery-paths/director)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from deeptutor.api.contracts.responses import session_director as sd_responses
from deeptutor.learning import session_director as director_service
from deeptutor.learning.storage import LearningStore

router = APIRouter()


def _validate_path_id(path_id: str) -> None:
    if not path_id or ".." in path_id or "/" in path_id or "\\" in path_id or ":" in path_id:
        raise HTTPException(status_code=400, detail="Invalid path_id")
    from deeptutor.multi_user.learning_access import assert_learning_path_access

    try:
        assert_learning_path_access(path_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def _validate_director_session_id(director_session_id: str) -> str:
    clean = str(director_session_id or "").strip()
    if not clean or ".." in clean or "/" in clean or "\\" in clean:
        raise HTTPException(status_code=400, detail="Invalid director_session_id")
    return clean


def _practice_db_path() -> Path | None:
    try:
        from deeptutor.services.session import get_sqlite_session_store

        return Path(get_sqlite_session_store().db_path)
    except Exception:
        return None


@router.get(
    "/today",
    response_model=sd_responses.DirectorTodayResponse,
    operation_id="get_director_today_plan",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_director_today_plan_endpoint(
    path_id: str | None = Query(default=None, max_length=128),
    subject_id: str | None = Query(default=None, max_length=64),
    budget_minutes: int | None = Query(default=None, ge=10, le=240),
    language: Literal["zh", "en"] = Query(default="zh"),
) -> dict[str, object]:
    """Return today's single-authority 4-act Director plan for ``path_id`` (or active workspace path)."""
    clean_pid = (path_id or "").strip() or None
    if clean_pid is not None:
        _validate_path_id(clean_pid)

    def _run() -> dict[str, object]:
        store = LearningStore()
        try:
            plan = director_service.get_or_create_today_plan(
                clean_pid,
                subject_id=(subject_id or "").strip() or None,
                budget_minutes=budget_minutes,
                language=language,
                learning_store=store,
                practice_db_path=_practice_db_path(),
            )
        except FileNotFoundError:
            return {"has_plan": False, "path_id": clean_pid or "", "plan": None}
        if plan is None:
            return {"has_plan": False, "path_id": clean_pid or "", "plan": None}
        return {"has_plan": True, "path_id": str(plan["path_id"]), "plan": plan}

    result = await asyncio.to_thread(_run)
    resolved_pid = str(result.get("path_id") or "").strip()
    if result.get("has_plan") and resolved_pid:
        from deeptutor.multi_user.learning_access import assert_learning_path_access

        try:
            assert_learning_path_access(resolved_pid)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
    return result


@router.post(
    "/sessions/{director_session_id}/start",
    response_model=sd_responses.DirectorDailyPlanPayload,
    operation_id="start_director_session",
    openapi_extra={"x-contract-surface": "browser"},
)
async def start_director_session_endpoint(
    director_session_id: str,
    body: sd_responses.DirectorStartRequest | None = None,
) -> dict[str, object]:
    """Start or resume a Director session and mark the target item ``in_progress``."""
    clean_dsid = _validate_director_session_id(director_session_id)
    req = body or sd_responses.DirectorStartRequest()
    try:
        return await asyncio.to_thread(
            director_service.start_director_session,
            clean_dsid,
            item_id=req.item_id,
            learning_store=LearningStore(),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/sessions/{director_session_id}/advance",
    response_model=sd_responses.DirectorAdvanceResponse,
    operation_id="advance_director_item",
    openapi_extra={"x-contract-surface": "browser"},
)
async def advance_director_item_endpoint(
    director_session_id: str,
    body: sd_responses.DirectorAdvanceRequest,
) -> dict[str, object]:
    """Advance an item in the Director session, log active duration, and emit 0-LLM recap on finish."""
    clean_dsid = _validate_director_session_id(director_session_id)
    try:
        return await asyncio.to_thread(
            director_service.advance_director_item,
            clean_dsid,
            item_id=body.item_id,
            outcome=body.outcome,
            actual_active_sec=body.actual_active_sec,
            learning_store=LearningStore(),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/sessions/{director_session_id}/compress",
    response_model=sd_responses.DirectorCompressResponse,
    operation_id="compress_director_session",
    openapi_extra={"x-contract-surface": "browser"},
)
async def compress_director_session_endpoint(
    director_session_id: str,
    body: sd_responses.DirectorCompressRequest | None = None,
) -> dict[str, object]:
    """Compress remaining items to a compact high-ROI sprint and defer the rest across 2–4 days."""
    clean_dsid = _validate_director_session_id(director_session_id)
    req = body or sd_responses.DirectorCompressRequest()
    try:
        return await asyncio.to_thread(
            director_service.compress_director_session,
            clean_dsid,
            target_minutes=req.target_minutes,
            language=req.language,
            learning_store=LearningStore(),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/sessions/{director_session_id}/wrap-early",
    response_model=sd_responses.DirectorWrapEarlyResponse,
    operation_id="wrap_director_session_early",
    openapi_extra={"x-contract-surface": "browser"},
)
async def wrap_director_session_early_endpoint(
    director_session_id: str,
    body: sd_responses.DirectorWrapEarlyRequest | None = None,
) -> dict[str, object]:
    """Wrap today's session early, defer remaining items, and return a deterministic 30s recap."""
    clean_dsid = _validate_director_session_id(director_session_id)
    req = body or sd_responses.DirectorWrapEarlyRequest()
    try:
        return await asyncio.to_thread(
            director_service.wrap_director_session_early,
            clean_dsid,
            actual_active_sec=req.actual_active_sec,
            language=req.language,
            learning_store=LearningStore(),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
