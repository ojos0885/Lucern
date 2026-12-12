"""Thin typed adapter for the optional study records on an existing course."""

from __future__ import annotations

from contextlib import contextmanager

from fastapi import APIRouter, HTTPException

from deeptutor.services.course_study.access import put_settings
from deeptutor.services.course_study.lookup import consult, save_note
from deeptutor.services.course_study.models import (
    ConfirmStudyOutline,
    CourseStudyView,
    ProposeStudyOutline,
    PutStudySettings,
    SaveStudyNote,
    StudyConsultation,
    StudyLookup,
    StudyNote,
    StudyOutline,
)
from deeptutor.services.course_study.outline import confirm_outline, propose_outline, view
from deeptutor.services.course_study.store import StudyError, StudyStore

router = APIRouter(prefix="/{course_id}/study")


@contextmanager
def study_scope(course_id: str):
    try:
        yield StudyStore(course_id)
    except StudyError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.code) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="study_forbidden") from exc


@router.get("", response_model=CourseStudyView)
def get_course_study(course_id: str):
    with study_scope(course_id) as store:
        return view(store)


@router.put("", response_model=CourseStudyView)
def put_course_study(course_id: str, payload: PutStudySettings):
    with study_scope(course_id) as store:
        put_settings(store, payload)
        return view(store)


@router.post("/consult", response_model=StudyLookup)
async def consult_course_materials(course_id: str, payload: StudyConsultation):
    with study_scope(course_id) as store:
        return await consult(store, payload)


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
