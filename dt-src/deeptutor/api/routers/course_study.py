"""Thin typed adapter for the optional study records on an existing course."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from deeptutor.services.course_study.access import put_settings
from deeptutor.services.course_study.attempt_models import (
    AttemptImage,
    BeginStudyAttempt,
    HintStudyAttempt,
    LeaveStudyAttempt,
    ReviewStudyAttempt,
    StudyAttemptExit,
    StudyAttemptView,
    SubmitStudyAttempt,
    WriteStudyDraft,
)
from deeptutor.services.course_study.attempts import (
    attempt_area,
    begin_attempt,
    change_attempt,
    leave_attempt,
    read_attempt,
)
from deeptutor.services.course_study.lookup import consult, save_note
from deeptutor.services.course_study.models import (
    ConfirmStudyOutline,
    CourseStudyView,
    ProposeStudyOutline,
    PutStudySettings,
    SaveStudyNote,
    StudyConsultation,
    StudyKey,
    StudyLanguage,
    StudyLookup,
    StudyNote,
    StudyOutline,
)
from deeptutor.services.course_study.outline import confirm_outline, propose_outline, view
from deeptutor.services.course_study.paper_models import (
    ConfirmPaper,
    PaperIndex,
    PaperView,
    PreviewPaper,
)
from deeptutor.services.course_study.papers import (
    confirm_paper,
    paper_index,
    preview_paper,
    read_paper,
)
from deeptutor.services.course_study.progress import (
    confirm_plan,
    progress,
    save_progress,
    withdraw_plan,
)
from deeptutor.services.course_study.progress_models import (
    ConfirmCourseReviewPlan,
    CourseProgressUpdateReceipt,
    CourseStudyProgress,
    UpdateCourseProgress,
    WithdrawCourseReviewPlan,
)
from deeptutor.services.course_study.store import StudyError, StudyStore


def no_study_cache(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/{course_id}/study", dependencies=[Depends(no_study_cache)])


@contextmanager
def study_scope(course_id: str):
    try:
        yield StudyStore(course_id)
    except StudyError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.code) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="study_forbidden") from exc


@router.get("", response_model=CourseStudyView)
def get_course_study(course_id: str, overview: bool = False):
    with study_scope(course_id) as store:
        return view(store, overview=overview)


@router.put("", response_model=CourseStudyView)
def put_course_study(course_id: str, payload: PutStudySettings):
    with study_scope(course_id) as store:
        put_settings(store, payload)
        return view(store)


async def _wait_for_disconnect(request: Request) -> None:
    # FastAPI has already consumed and validated the full body. Waiting for
    # ASGI disconnect costs nothing while the model is producing an answer.
    while (await request.receive())["type"] != "http.disconnect":
        pass


@router.post("/consult", response_model=StudyLookup)
async def consult_course_materials(
    course_id: str, payload: StudyConsultation, request: Request, recover_only: bool = False
):
    with study_scope(course_id) as store:
        if recover_only or not payload.explain:
            return await consult(store, payload, recover_only=recover_only)
        answer = asyncio.create_task(consult(store, payload))
        closed = asyncio.create_task(_wait_for_disconnect(request))
        try:
            done, _ = await asyncio.wait({answer, closed}, return_when=asyncio.FIRST_COMPLETED)
            if answer in done:
                return await answer
            await closed
            raise HTTPException(status_code=499, detail="client_disconnected")
        finally:
            # The usage receipt in consult's finally block must complete even
            # when the connection disappears before we can deliver a result.
            for task in (answer, closed):
                if not task.done():
                    task.cancel()
            await asyncio.gather(answer, closed, return_exceptions=True)


@router.post("/notes", response_model=StudyNote)
def save_course_study_note(course_id: str, payload: SaveStudyNote):
    with study_scope(course_id) as store:
        return save_note(store, payload)


@router.post("/outline/preview", response_model=StudyOutline)
def preview_course_study_outline(course_id: str, payload: ProposeStudyOutline):
    with study_scope(course_id) as store:
        return propose_outline(store, payload)


@router.post("/outline/confirm", response_model=StudyOutline)
def confirm_course_study_outline(course_id: str, payload: ConfirmStudyOutline):
    with study_scope(course_id) as store:
        return confirm_outline(store, payload)


@router.get("/papers", response_model=PaperIndex)
def list_study_papers(course_id: str, language: StudyLanguage = Query(default="zh")):
    with study_scope(course_id) as store:
        return paper_index(store, language=language)


@router.post("/papers/preview", response_model=PaperView)
def analyze_study_paper(course_id: str, payload: PreviewPaper):
    with study_scope(course_id) as store:
        return preview_paper(store, payload)


@router.get("/papers/{material_id}", response_model=PaperView)
def read_study_paper(
    course_id: str, material_id: StudyKey, version: int | None = Query(default=None, ge=1)
):
    with study_scope(course_id) as store:
        return read_paper(store, material_id, version)


@router.put("/papers/{material_id}", response_model=PaperView)
def review_study_paper(course_id: str, material_id: StudyKey, payload: ConfirmPaper):
    with study_scope(course_id) as store:
        return confirm_paper(store, material_id, payload)


@router.post("/attempts", response_model=StudyAttemptView, response_model_exclude_none=True)
def start_study_attempt(course_id: str, payload: BeginStudyAttempt):
    with study_scope(course_id) as store:
        return begin_attempt(store, payload)


@router.get(
    "/attempts/{attempt_id}", response_model=StudyAttemptView, response_model_exclude_none=True
)
def get_study_attempt(course_id: str, attempt_id: StudyKey):
    with study_scope(course_id) as store:
        return read_attempt(store, attempt_id)


@router.get("/attempts/{attempt_id}/areas/{area_id}", response_model=AttemptImage)
def get_study_attempt_area(course_id: str, attempt_id: StudyKey, area_id: StudyKey):
    with study_scope(course_id) as store:
        return attempt_area(store, attempt_id, area_id)


@router.put(
    "/attempts/{attempt_id}/draft",
    response_model=StudyAttemptView,
    response_model_exclude_none=True,
)
def draft_study_attempt(course_id: str, attempt_id: StudyKey, payload: WriteStudyDraft):
    with study_scope(course_id) as store:
        return change_attempt(store, attempt_id, payload)


@router.post(
    "/attempts/{attempt_id}/hint", response_model=StudyAttemptView, response_model_exclude_none=True
)
def hint_study_attempt(course_id: str, attempt_id: StudyKey, payload: HintStudyAttempt):
    with study_scope(course_id) as store:
        return change_attempt(store, attempt_id, payload)


@router.post(
    "/attempts/{attempt_id}/submit",
    response_model=StudyAttemptView,
    response_model_exclude_none=True,
)
def submit_study_attempt(course_id: str, attempt_id: StudyKey, payload: SubmitStudyAttempt):
    with study_scope(course_id) as store:
        return change_attempt(store, attempt_id, payload)


@router.post(
    "/attempts/{attempt_id}/review",
    response_model=StudyAttemptView,
    response_model_exclude_none=True,
)
def review_study_attempt(course_id: str, attempt_id: StudyKey, payload: ReviewStudyAttempt):
    with study_scope(course_id) as store:
        return change_attempt(store, attempt_id, payload)


@router.post("/attempts/{attempt_id}/leave", response_model=StudyAttemptExit)
def leave_study_attempt(course_id: str, attempt_id: StudyKey, payload: LeaveStudyAttempt):
    with study_scope(course_id) as store:
        return leave_attempt(store, attempt_id, payload)


@router.get("/progress", response_model=CourseStudyProgress)
def get_course_study_progress(
    course_id: str, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100)
):
    with study_scope(course_id) as store:
        return progress(store, offset=offset, limit=limit)


@router.put("/progress", response_model=CourseProgressUpdateReceipt)
def put_course_study_progress(course_id: str, payload: UpdateCourseProgress):
    with study_scope(course_id) as store:
        return save_progress(store, payload)


@router.post("/plan/confirm", response_model=CourseStudyProgress)
def confirm_course_review_plan(course_id: str, payload: ConfirmCourseReviewPlan):
    with study_scope(course_id) as store:
        return confirm_plan(store, payload)


@router.post("/plan/withdraw", response_model=CourseStudyProgress)
def withdraw_course_review_plan(course_id: str, payload: WithdrawCourseReviewPlan):
    with study_scope(course_id) as store:
        return withdraw_plan(store, payload)
