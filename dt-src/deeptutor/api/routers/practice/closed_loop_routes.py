"""Practice closed-loop routes: pedagogy, micro-check, transfer, placement, course bootstrap, grading, checkpoints & KC."""

from __future__ import annotations

import asyncio
import csv
import io
from pathlib import Path
import sqlite3
import time
from typing import Any, Literal
import zipfile

from defusedxml.ElementTree import ParseError
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator

from deeptutor.api.contracts.responses import practice as practice_responses
from deeptutor.services.practice.answers import check_answer
from deeptutor.services.practice.hints import (
    PROMPT_VERSION,
    HintGenerationError,
    generate_hint,
)
from deeptutor.services.practice.importing import MAX_APKG_BYTES, MAX_BYTES, preview
from deeptutor.services.practice.scheduler import (
    ConfidenceLevel,
    Rating,
    day_bounds,
    end_vacation_and_smooth_ramp,
    enrich_state_with_fsrs,
    load_study_target,
    save_study_target,
    save_vacation_mode,
)
from deeptutor.services.practice.storage import PracticeStore, ReviewConflict
from deeptutor.services.session import get_sqlite_session_store

from ..question_notebook import NotebookEntryItem, _course_session_ids
from .core_routes import (
    queue,
)
from .shared import (
    PracticeQuestion,
    StudyTargetPayload,
    VacationModePayload,
    VacationResumePayload,
    _entry,
    _practice_scope,
    _validate_timezone,
)

router = APIRouter()


def _enforce_optional_material_id(material_id: str) -> None:
    clean = str(material_id or "").strip()
    if not clean:
        return
    from deeptutor.multi_user.learning_access import assert_learning_material

    try:
        assert_learning_material(clean)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


class PedagogyModePayload(BaseModel):
    mode: Literal["auto", "direct", "coach"]


class SmartImportExtractPayload(BaseModel):
    target: Literal["mistakes", "bank"] = "mistakes"
    raw_text: str = Field(default="", max_length=60000)
    file_base64: str = Field(default="", max_length=22000000)
    filename: str = Field(default="", max_length=240)
    mime_type: str = Field(default="", max_length=120)
    language: str = Field(default="zh", max_length=16)
    page_start: int | None = Field(default=None, ge=1, le=5000)
    page_end: int | None = Field(default=None, ge=1, le=5000)
    material_id: str = Field(default="", max_length=128)
    locator: int = Field(default=0, ge=0, le=100000)
    bbox: list[int] | None = None
    strict_vision: bool = False


class SmartImportCommitPayload(BaseModel):
    token: str = Field(min_length=4, max_length=80)
    selected_ids: list[str] | None = None
    overrides: list[dict] = Field(default_factory=list)
    target: Literal["mistakes", "bank"] | None = None


class AnnotationToCardPayload(BaseModel):
    quote: str = Field(min_length=4, max_length=4000)
    note: str = Field(default="", max_length=2000)
    material_id: str = Field(default="", max_length=128)
    material_title: str = Field(default="", max_length=300)
    locator: int = Field(default=0, ge=0, le=100000)
    timestamp_seconds: float = Field(default=0.0, ge=0.0, le=86400.0)
    source_kind: Literal["reading", "video"] = "reading"
    image_url: str = Field(default="", max_length=1_500_000)
    language: str = Field(default="zh", max_length=16)


class AnnotationBatchItemInput(BaseModel):
    annotation_id: str = Field(default="", max_length=128)
    kind: str = Field(default="highlight", max_length=32)
    locator: int = Field(default=0, ge=0, le=100000)
    quote: str = Field(default="", max_length=4000)
    note: str = Field(default="", max_length=2000)


class AnnotationBatchPreviewPayload(BaseModel):
    material_id: str = Field(min_length=1, max_length=128)
    material_title: str = Field(default="", max_length=300)
    annotations: list[AnnotationBatchItemInput] = Field(default_factory=list, max_length=80)
    language: str = Field(default="zh", max_length=16)


class AnnotationBatchCommitPayload(BaseModel):
    token: str = Field(min_length=4, max_length=80)
    selected_ids: list[str] | None = None
    overrides: list[dict] = Field(default_factory=list)


class SprintRecallItemPayload(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    expected_answer: str = Field(default="", max_length=4000)
    user_answer: str = Field(default="", max_length=4000)
    locator: int = Field(default=0, ge=0, le=100000)
    subject_id: str = Field(default="", max_length=120)
    knowledge_point_id: str = Field(default="", max_length=160)
    verifier_plugin: str = Field(default="", max_length=80)
    checker: str = Field(default="", max_length=80)


class SprintGradeRecallPayload(BaseModel):
    plan_title: str = Field(default="", max_length=240)
    topic_title: str = Field(default="", max_length=240)
    material_id: str = Field(default="", max_length=128)
    subject_id: str = Field(default="", max_length=120)
    items: list[SprintRecallItemPayload] = Field(default_factory=list, max_length=30)
    language: str = Field(default="zh", max_length=16)


class KaoyanSubjectInput(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    label: str = Field(default="", max_length=120)


class KaoyanAutoPlanPayload(BaseModel):
    subjects: list[KaoyanSubjectInput] = Field(default_factory=list, max_length=12)
    week_start: str = Field(default="", max_length=32)
    language: str = Field(default="zh", max_length=16)


class MicroCheckGeneratePayload(BaseModel):
    user_prompt: str = Field(default="", max_length=4000)
    assistant_answer: str = Field(min_length=10, max_length=24000)
    session_id: str = Field(default="", max_length=128)
    turn_id: str = Field(default="", max_length=128)
    material_id: str = Field(default="", max_length=128)
    material_title: str = Field(default="", max_length=300)
    locator: int = Field(default=0, ge=0, le=100000)
    mode: Literal["choice", "generative"] = "choice"
    language: str = Field(default="zh", max_length=16)


class MicroCheckCommitPayload(BaseModel):
    check_id: str = Field(min_length=4, max_length=80)
    user_answer: str = Field(min_length=1, max_length=1200)
    session_title: str = Field(default="", max_length=300)
    language: str = Field(default="zh", max_length=16)


class TransferChallengePayload(BaseModel):
    user_answer: str = Field(default="", max_length=4000)
    was_correct: bool = False
    mode: Literal["choice", "generative"] = "choice"
    focus_bug: str = Field(default="", max_length=200)
    language: str = Field(default="zh", max_length=16)


class TransferVerifyPayload(BaseModel):
    challenge_id: str = Field(min_length=4, max_length=80)
    answer: str = Field(min_length=1, max_length=1200)


class StepDiagnosePayload(BaseModel):
    steps_text: str = Field(min_length=2, max_length=6000)
    language: str = Field(default="zh", max_length=16)


class MasteryPlacementGeneratePayload(BaseModel):
    path_id: str = Field(min_length=1, max_length=128)
    max_questions: int = Field(default=5, ge=1, le=8)
    language: str = Field(default="zh", max_length=16)


class MasteryPlacementSubmitPayload(BaseModel):
    path_id: str = Field(min_length=1, max_length=128)
    token: str = Field(min_length=4, max_length=80)
    answers: dict[str, str] = Field(default_factory=dict)
    language: str = Field(default="zh", max_length=16)


@router.get(
    "/pedagogy-mode",
    response_model=practice_responses.ReadPedagogyModeResponse,
    response_model_exclude_unset=True,
)
async def read_pedagogy_mode():
    from deeptutor.services.practice.closed_loop_engine import get_pedagogy_mode

    mode = await asyncio.to_thread(get_pedagogy_mode)
    return {"mode": mode}


@router.put("/pedagogy-mode")
async def update_pedagogy_mode(payload: PedagogyModePayload):
    from deeptutor.services.practice.closed_loop_engine import set_pedagogy_mode

    mode = await asyncio.to_thread(set_pedagogy_mode, payload.mode)
    return {"mode": mode}


@router.get(
    "/closed-loop/stats",
    response_model=practice_responses.ClosedLoopStatsResponse,
    response_model_exclude_unset=True,
)
async def closed_loop_stats():
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.closed_loop_engine import get_closed_loop_stats

    store = get_sqlite_session_store()
    return await asyncio.to_thread(
        get_closed_loop_stats,
        store.db_path,
        allowed_material_ids=assigned_reading_material_ids(),
    )


@router.post(
    "/micro-check/generate",
    response_model=practice_responses.MicroCheckGenerateResponse,
    response_model_exclude_unset=True,
)
async def micro_check_generate(payload: MicroCheckGeneratePayload):
    from deeptutor.services.practice.closed_loop_engine import generate_turn_micro_check

    _enforce_optional_material_id(payload.material_id)
    store = get_sqlite_session_store()
    return await generate_turn_micro_check(
        store.db_path,
        user_prompt=payload.user_prompt,
        assistant_answer=payload.assistant_answer,
        session_id=payload.session_id,
        turn_id=payload.turn_id,
        material_id=payload.material_id,
        material_title=payload.material_title,
        locator=payload.locator,
        mode=payload.mode,
        language=payload.language,
    )


@router.post(
    "/micro-check/commit",
    response_model=practice_responses.MicroCheckCommitResponse,
    response_model_exclude_unset=True,
)
async def micro_check_commit(payload: MicroCheckCommitPayload):
    from deeptutor.services.practice.closed_loop_engine import commit_turn_micro_check

    store = get_sqlite_session_store()
    try:
        return await commit_turn_micro_check(
            store,
            check_id=payload.check_id,
            user_answer=payload.user_answer,
            session_title=payload.session_title,
            language=payload.language,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/{entry_id}/transfer-challenge",
    response_model=practice_responses.CreateEntryTransferChallengeResponse,
    response_model_exclude_unset=True,
)
async def create_entry_transfer_challenge(entry_id: int, payload: TransferChallengePayload):
    from deeptutor.services.practice.closed_loop_engine import create_transfer_challenge

    entry = await _entry(entry_id)
    store = get_sqlite_session_store()
    return await create_transfer_challenge(
        store.db_path,
        entry=entry,
        user_answer=payload.user_answer,
        was_correct=payload.was_correct,
        mode=payload.mode,
        focus_bug=payload.focus_bug,
        language=payload.language,
    )


@router.post(
    "/{entry_id}/diagnose-steps",
    response_model=practice_responses.DiagnoseEntryDerivationStepsResponse,
    response_model_exclude_unset=True,
)
async def diagnose_entry_derivation_steps(entry_id: int, payload: StepDiagnosePayload):
    from deeptutor.services.practice.closed_loop_engine import diagnose_derivation_steps

    entry = await _entry(entry_id)
    store = get_sqlite_session_store()
    try:
        result = await diagnose_derivation_steps(
            store.db_path,
            entry=entry,
            steps_text=payload.steps_text,
            language=payload.language,
        )
        # The success schema requires a real step number. Older clients mark any 200 as a mistake.
        if result.get("status") == "unverified":
            raise HTTPException(503, detail={
                "error_code": "unverified",
                "retryable": True,
                "message": result["diagnosis"],
            })
        return result
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/{entry_id}/transfer-verify",
    response_model=practice_responses.VerifyEntryTransferChallengeResponse,
    response_model_exclude_unset=True,
)
async def verify_entry_transfer_challenge(entry_id: int, payload: TransferVerifyPayload):
    from deeptutor.services.practice.closed_loop_engine import verify_transfer_challenge

    await _entry(entry_id)
    store = get_sqlite_session_store()
    try:
        return await asyncio.to_thread(
            verify_transfer_challenge,
            store.db_path,
            entry_id=entry_id,
            challenge_id=payload.challenge_id,
            answer=payload.answer,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/mastery-placement/generate",
    response_model=practice_responses.MasteryPlacementGenerateResponse,
    response_model_exclude_unset=True,
)
async def mastery_placement_generate(payload: MasteryPlacementGeneratePayload):
    from deeptutor.services.practice.closed_loop_engine import generate_mastery_placement

    store = get_sqlite_session_store()
    try:
        return await generate_mastery_placement(
            store.db_path,
            path_id=payload.path_id,
            max_questions=payload.max_questions,
            language=payload.language,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post(
    "/mastery-placement/submit",
    response_model=practice_responses.MasteryPlacementSubmitResponse,
    response_model_exclude_unset=True,
)
async def mastery_placement_submit(payload: MasteryPlacementSubmitPayload):
    from deeptutor.services.practice.closed_loop_engine import submit_mastery_placement

    store = get_sqlite_session_store()
    try:
        return await asyncio.to_thread(
            submit_mastery_placement,
            store.db_path,
            path_id=payload.path_id,
            token=payload.token,
            answers=payload.answers,
            language=payload.language,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post(
    "/import/smart-extract",
    response_model=practice_responses.SmartImportExtractResponse,
    response_model_exclude_unset=True,
)
async def smart_import_extract(payload: SmartImportExtractPayload):
    from deeptutor.services.practice.question_harvester import harvest_questions_preview

    _enforce_optional_material_id(payload.material_id)
    store = get_sqlite_session_store()
    try:
        return await harvest_questions_preview(
            store.db_path,
            target=payload.target,
            raw_text=payload.raw_text,
            file_base64=payload.file_base64,
            filename=payload.filename,
            mime_type=payload.mime_type,
            language=payload.language,
            page_start=payload.page_start,
            page_end=payload.page_end,
            material_id=payload.material_id,
            locator=payload.locator,
            bbox=payload.bbox,
            strict_vision=payload.strict_vision,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/import/smart-commit",
    response_model=practice_responses.SmartImportCommitResponse,
    response_model_exclude_unset=True,
)
async def smart_import_commit(payload: SmartImportCommitPayload):
    from deeptutor.services.practice.question_harvester import commit_harvested_questions

    store = get_sqlite_session_store()
    try:
        return await commit_harvested_questions(
            store,
            token=payload.token,
            selected_ids=payload.selected_ids,
            overrides=payload.overrides,
            target_override=payload.target,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/annotations/to-card",
    response_model=practice_responses.AnnotationToRecallCardResponse,
    response_model_exclude_unset=True,
)
async def annotation_to_recall_card(payload: AnnotationToCardPayload):
    from deeptutor.services.practice.closed_loop_engine import convert_annotation_to_recall_card

    _enforce_optional_material_id(payload.material_id)
    store = get_sqlite_session_store()
    try:
        return await convert_annotation_to_recall_card(
            store,
            quote=payload.quote,
            note=payload.note,
            material_id=payload.material_id,
            material_title=payload.material_title,
            locator=payload.locator,
            timestamp_seconds=payload.timestamp_seconds,
            source_kind=payload.source_kind,
            image_url=payload.image_url,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/annotations/batch-cards/preview",
    response_model=practice_responses.AnnotationsBatchCardsPreviewResponse,
    response_model_exclude_unset=True,
)
async def annotations_batch_cards_preview(payload: AnnotationBatchPreviewPayload):
    """R73 P1-2: Preview reading highlights as active-recall flashcards with deterministic dedup."""
    from deeptutor.services.practice.question_harvester import preview_annotations_batch_cards

    _enforce_optional_material_id(payload.material_id)
    store = get_sqlite_session_store()
    return await preview_annotations_batch_cards(
        Path(store.db_path),
        material_id=payload.material_id,
        material_title=payload.material_title,
        annotations=[a.model_dump() for a in payload.annotations],
        language=payload.language,
    )


@router.post(
    "/annotations/batch-cards/commit",
    response_model=practice_responses.AnnotationsBatchCardsCommitResponse,
    response_model_exclude_unset=True,
)
async def annotations_batch_cards_commit(payload: AnnotationBatchCommitPayload):
    """R73 P1-2: Commit previewed reading highlight flashcards into FSRS with ann_<sha256> dedup."""
    from deeptutor.services.practice.question_harvester import commit_annotations_batch_cards

    store = get_sqlite_session_store()
    try:
        return await commit_annotations_batch_cards(
            store,
            Path(store.db_path),
            token=payload.token,
            selected_ids=payload.selected_ids,
            overrides=payload.overrides,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post(
    "/sprint/grade-recall",
    response_model=practice_responses.SprintGradeRecallResponse,
    response_model_exclude_unset=True,
)
async def sprint_grade_recall(payload: SprintGradeRecallPayload):
    from deeptutor.services.practice.closed_loop_engine import grade_sprint_recall_answers

    _enforce_optional_material_id(payload.material_id)
    store = get_sqlite_session_store()
    try:
        return await grade_sprint_recall_answers(
            store,
            plan_title=payload.plan_title,
            topic_title=payload.topic_title,
            material_id=payload.material_id,
            items=[it.model_dump() for it in payload.items],
            language=payload.language,
            subject_id=payload.subject_id,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/kaoyan/auto-plan",
    response_model=practice_responses.KaoyanAutoPlanResponse,
    response_model_exclude_unset=True,
)
async def kaoyan_auto_plan(payload: KaoyanAutoPlanPayload):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.closed_loop_engine import generate_smart_kaoyan_tasks

    store = get_sqlite_session_store()
    return await asyncio.to_thread(
        generate_smart_kaoyan_tasks,
        store.db_path,
        subjects=[s.model_dump() for s in payload.subjects],
        week_start=payload.week_start,
        language=payload.language,
        allowed_material_ids=assigned_reading_material_ids(),
    )


class MicroRemediatePayload(BaseModel):
    wrong_answer: str = Field(default="", max_length=4000)
    language: str = Field(default="zh", max_length=16)


class CourseBootstrapPayload(BaseModel):
    course_title: str = Field(min_length=1, max_length=160)
    raw_text: str = Field(default="", max_length=60000)
    file_base64: str = Field(default="", max_length=22000000)
    filename: str = Field(default="", max_length=240)
    mime_type: str = Field(default="", max_length=120)
    language: str = Field(default="zh", max_length=16)


@router.get(
    "/source-snippet",
    response_model=practice_responses.ReadInlineSourceSnippetResponse,
    response_model_exclude_unset=True,
)
async def read_inline_source_snippet(
    material_id: str = Query(min_length=1, max_length=160),
    locator: int = Query(default=1, ge=1, le=100000),
):
    from deeptutor.services.practice.closed_loop_engine import get_inline_source_snippet

    try:
        return await asyncio.to_thread(get_inline_source_snippet, material_id, locator)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post(
    "/{entry_id}/micro-remediate",
    response_model=practice_responses.CreateEntryMicroRemediationResponse,
    response_model_exclude_unset=True,
)
async def create_entry_micro_remediation(entry_id: int, payload: MicroRemediatePayload):
    from deeptutor.services.practice.closed_loop_engine import generate_targeted_micro_remediation

    entry = await _entry(entry_id)
    store = get_sqlite_session_store()
    return await generate_targeted_micro_remediation(
        store.db_path,
        entry=entry,
        wrong_answer=payload.wrong_answer,
        language=payload.language,
    )


@router.get(
    "/cognitive-ledger",
    response_model=practice_responses.ReadCognitiveHabitLedgerResponse,
    response_model_exclude_unset=True,
)
async def read_cognitive_habit_ledger(language: str = Query(default="zh", max_length=16)):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.closed_loop_engine import get_cognitive_habit_ledger

    store = get_sqlite_session_store()
    return await asyncio.to_thread(
        get_cognitive_habit_ledger,
        store.db_path,
        language,
        allowed_material_ids=assigned_reading_material_ids(),
    )


@router.post(
    "/course-bootstrap",
    response_model=practice_responses.RunCourseBootstrapResponse,
    response_model_exclude_unset=True,
)
async def run_course_bootstrap(payload: CourseBootstrapPayload):
    from deeptutor.services.practice.closed_loop_engine import bootstrap_course_closed_loop

    store = get_sqlite_session_store()
    try:
        return await bootstrap_course_closed_loop(
            store,
            course_title=payload.course_title,
            raw_text=payload.raw_text,
            file_base64=payload.file_base64,
            filename=payload.filename,
            mime_type=payload.mime_type,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class SubjectiveGradePayload(BaseModel):
    user_answer: str = Field(default="", max_length=12000)
    image_base64: str = Field(default="", max_length=18000000)
    language: str = Field(default="zh", max_length=16)
    exam_mode: bool = False


class CaptureTurnQuestionPayload(BaseModel):
    user_prompt: str = Field(default="", max_length=6000)
    assistant_answer: str = Field(default="", max_length=24000)
    session_id: str = Field(default="", max_length=128)
    turn_id: str = Field(default="", max_length=128)
    material_id: str = Field(default="", max_length=128)
    material_title: str = Field(default="", max_length=300)
    locator: int = Field(default=0, ge=0, le=100000)
    language: str = Field(default="zh", max_length=16)


class ExamCheatsheetPayload(BaseModel):
    course_filter: str = Field(default="", max_length=120)
    language: str = Field(default="zh", max_length=16)
    path_id: str = Field(default="", max_length=128)


@router.post(
    "/{entry_id}/grade-submission",
    response_model=practice_responses.GradeEntrySubmissionResponse,
    response_model_exclude_unset=True,
)
async def grade_entry_submission(entry_id: int, payload: SubjectiveGradePayload):
    from deeptutor.services.practice.closed_loop_engine import RubricUnavailableError, grade_subjective_submission

    entry = await _entry(entry_id)
    store = get_sqlite_session_store()
    try:
        return await grade_subjective_submission(
            store.db_path,
            entry=entry,
            user_answer=payload.user_answer,
            image_base64=payload.image_base64,
            language=payload.language,
            exam_mode=payload.exam_mode,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RubricUnavailableError as exc:
        raise HTTPException(503, str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(503, "The grade could not be saved. Please try again.") from exc


@router.post(
    "/capture-turn-question",
    response_model=practice_responses.CaptureChatTurnQuestionResponse,
    response_model_exclude_unset=True,
)
async def capture_chat_turn_question(payload: CaptureTurnQuestionPayload):
    from deeptutor.services.practice.closed_loop_engine import capture_turn_as_mistake

    _enforce_optional_material_id(payload.material_id)
    store = get_sqlite_session_store()
    try:
        return await capture_turn_as_mistake(
            store,
            user_prompt=payload.user_prompt,
            assistant_answer=payload.assistant_answer,
            session_id=payload.session_id,
            turn_id=payload.turn_id,
            material_id=payload.material_id,
            material_title=payload.material_title,
            locator=payload.locator,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/exam-cheatsheet",
    response_model=practice_responses.BuildExamCheatsheetResponse,
    response_model_exclude_unset=True,
)
async def build_exam_cheatsheet(payload: ExamCheatsheetPayload):
    from deeptutor.multi_user.learning_access import (
        assert_learning_material,
        assigned_reading_material_ids,
    )
    from deeptutor.reading import ReadingStore
    from deeptutor.reading.outcomes import OutcomeStore
    from deeptutor.services.practice.closed_loop_engine import generate_exam_cheatsheet

    def _collect_pinned_notes() -> list[dict[str, str]]:
        notes_out: list[dict[str, str]] = []
        clean_pid = str(payload.path_id or "").strip()
        clean_filter = str(payload.course_filter or "").strip().casefold()
        try:
            rows = OutcomeStore(ReadingStore()).list()
        except Exception:
            return []
        for row in rows:
            if row.get("kind") != "note":
                continue
            allowed = True
            for src in row.get("sources") or ():
                if isinstance(src, dict) and src.get("material_id"):
                    try:
                        assert_learning_material(src["material_id"])
                    except PermissionError:
                        allowed = False
                        break
            if not allowed:
                continue
            meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
            if meta.get("include_in_cheatsheet") is False:
                continue
            note_pid = str(meta.get("path_id") or "").strip()
            if clean_pid and note_pid != clean_pid:
                continue
            title = str(row.get("title") or "").strip()
            body = str(row.get("body") or "").strip()
            kp_id = str(meta.get("kp_id") or "").strip()
            if clean_filter and not clean_pid:
                if clean_filter not in title.casefold() and clean_filter not in body.casefold() and clean_filter not in kp_id.casefold():
                    continue
            if title or body:
                notes_out.append(
                    {
                        "title": title,
                        "body": body,
                        "kp_id": kp_id,
                        "frame_id": str(meta.get("frame_id") or "").strip(),
                    }
                )
        return notes_out

    pinned_notes = await asyncio.to_thread(_collect_pinned_notes)
    store = get_sqlite_session_store()
    return await generate_exam_cheatsheet(
        store.db_path,
        course_filter=payload.course_filter,
        language=payload.language,
        path_id=payload.path_id,
        allowed_material_ids=assigned_reading_material_ids(),
        pinned_notes=pinned_notes,
    )


class ReadingBriefPayload(BaseModel):
    material_id: str = Field(min_length=1, max_length=160)
    locator: int = Field(default=1, ge=1, le=100000)
    language: str = Field(default="zh", max_length=16)


@router.post(
    "/reading-brief",
    response_model=practice_responses.CreateReadingActiveBriefResponse,
    response_model_exclude_unset=True,
)
async def create_reading_active_brief(payload: ReadingBriefPayload):
    from deeptutor.services.practice.closed_loop_engine import generate_reading_active_brief

    _enforce_optional_material_id(payload.material_id)
    store = get_sqlite_session_store()
    try:
        return await generate_reading_active_brief(
            store.db_path,
            material_id=payload.material_id,
            locator=payload.locator,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get(
    "/study-target",
    response_model=practice_responses.GetPracticeStudyTargetResponse,
    response_model_exclude_unset=True,
)
async def get_practice_study_target(timezone: str = "UTC"):
    _validate_timezone(timezone)
    return await asyncio.to_thread(load_study_target, timezone)


@router.put(
    "/study-target",
    response_model=practice_responses.UpdatePracticeStudyTargetResponse,
    response_model_exclude_unset=True,
)
async def update_practice_study_target(payload: StudyTargetPayload):
    _validate_timezone(payload.timezone)
    try:
        return await asyncio.to_thread(
            save_study_target,
            exam_date=payload.exam_date,
            daily_budget=payload.daily_budget,
            new_cards_per_day=payload.new_cards_per_day,
            add_extra_new_today=payload.add_extra_new_today,
            desired_retention=payload.desired_retention,
            timezone=payload.timezone,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/study-target/vacation",
    response_model=practice_responses.VacationModeResponse,
    response_model_exclude_unset=True,
    operation_id="set_practice_vacation_mode",
    openapi_extra={"x-contract-surface": "browser"},
)
async def set_practice_vacation_mode(payload: VacationModePayload):
    _validate_timezone(payload.timezone)
    try:
        return await asyncio.to_thread(
            save_vacation_mode,
            days=payload.days,
            start_date=payload.start_date,
            end_date=payload.end_date,
            daily_cap=payload.daily_cap,
            note=payload.note,
            timezone=payload.timezone,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/study-target/vacation/resume",
    response_model=practice_responses.VacationResumeResponse,
    response_model_exclude_unset=True,
    operation_id="resume_from_practice_vacation",
    openapi_extra={"x-contract-surface": "browser"},
)
async def resume_from_practice_vacation(payload: VacationResumePayload | None = None):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    req = payload or VacationResumePayload()
    _validate_timezone(req.timezone)
    db_path = Path(get_sqlite_session_store().db_path)
    allowed_ids = assigned_reading_material_ids()
    try:
        return await asyncio.to_thread(
            end_vacation_and_smooth_ramp,
            db_path,
            spread_days=req.spread_days,
            keep_today=req.keep_today,
            timezone=req.timezone,
            allowed_material_ids=allowed_ids,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class VideoSlideMicroCheckPayload(BaseModel):
    material_id: str = Field(min_length=1, max_length=160)
    keyframe_id: str = Field(default="", max_length=120)
    timestamp: float = Field(default=0.0, ge=0.0)
    time_label: str = Field(default="", max_length=24)
    caption: str = Field(default="", max_length=2000)
    language: str = Field(default="zh", max_length=16)


@router.post(
    "/slide-micro-check",
    response_model=practice_responses.CreateVideoSlideMicroCheckResponse,
    response_model_exclude_unset=True,
)
async def create_video_slide_micro_check(payload: VideoSlideMicroCheckPayload):
    from deeptutor.services.practice.closed_loop_engine import generate_video_slide_micro_check

    _enforce_optional_material_id(payload.material_id)
    store = get_sqlite_session_store()
    try:
        return await generate_video_slide_micro_check(
            store.db_path,
            material_id=payload.material_id,
            keyframe_id=payload.keyframe_id,
            timestamp=payload.timestamp,
            time_label=payload.time_label,
            caption=payload.caption,
            language=payload.language,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get(
    "/turn-guard/{turn_or_message_id}",
    response_model=practice_responses.GetPracticeTurnGuardResponse,
    response_model_exclude_unset=True,
)
async def get_practice_turn_guard(turn_or_message_id: str):
    """Round 66 P0.2: Retrieve post-stream leakage folding & tutor consistency metadata for a chat turn."""
    from pathlib import Path
    from deeptutor.services.practice.tutor_guard import get_turn_guard

    db_path = Path(get_sqlite_session_store().db_path)
    guard = await asyncio.to_thread(get_turn_guard, db_path, turn_or_message_id)
    return {"guard": guard}


@router.get("/session-guards/{session_id}")
async def get_practice_session_guards(session_id: str):
    """Round 66 P0.2: Batch retrieve turn-guard metadata for all problem-solving turns in a chat session."""
    from pathlib import Path
    from deeptutor.services.practice.tutor_guard import list_session_turn_guards

    db_path = Path(get_sqlite_session_store().db_path)
    guards = await asyncio.to_thread(list_session_turn_guards, db_path, session_id)
    return {"guards": guards}


class DailySessionPrepareRequest(BaseModel):
    timezone: str = "UTC"
    limit: int | None = Field(default=None, ge=1, le=100)
    language: str = Field(default="zh", max_length=16)
    all_workspaces: bool = False
    allow_manual_review_override: bool = False
    mode: Literal["daily", "targeted"] = "daily"
    grade_band: str = Field(default="", max_length=32)

    @field_validator("mode", mode="before")
    @classmethod
    def _normalize_mode_alias(cls, value: Any) -> Any:
        if isinstance(value, str) and value.strip().lower() == "interleaved":
            return "daily"
        return value
    subject_id: str = Field(default="", max_length=128)
    module_id: str = Field(default="", max_length=128)
    kc_id: str = Field(default="", max_length=128)
    misconception_code: str = Field(default="", max_length=64)
    course_id: str = Field(default="", max_length=128)
    material_id: str = Field(default="", max_length=256)


class Phase2LessonInfo(BaseModel):
    path_id: str
    path_name: str
    module_name: str = ""
    kp_id: str
    kp_name: str
    href: str


class DailySessionCounts(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    practice: int = 0
    mastery: int = 0
    sprint: int = 0
    new_bank: int = 0


class DailySessionPrepareResponse(BaseModel):
    entry_ids: list[int] = Field(default_factory=list)
    questions: list[PracticeQuestion] = Field(default_factory=list)
    counts: DailySessionCounts = Field(default_factory=DailySessionCounts)
    total_due: int = 0
    suppressed_due_count: int = 0
    daily_budget: int = 20
    overview_only_no_debt: bool = False
    active_goal_tier: str | None = None
    vacation_active: bool = False
    vacation_start_date: str | None = None
    vacation_until: str | None = None
    vacation_days: int | None = None
    vacation_daily_cap: int = 0
    vacation_note: str = ""
    vacation_suppressed_due_count: int = 0
    needs_post_vacation_ramp: bool = False
    safe_dr_clamped: bool = False
    phase2_new_lesson: Phase2LessonInfo | None = None


@router.post("/daily-session/prepare", response_model=DailySessionPrepareResponse)
async def prepare_daily_session_endpoint(payload: DailySessionPrepareRequest):
    """Round 66 P0.3: Prepare inline Phase-1 interleaved due queue (Practice + Mastery + Sprint)
    and Phase-2 New Learning lesson target."""
    from deeptutor.services.practice.daily_session import prepare_daily_learning_session
    from deeptutor.services.practice.taxonomy import PracticeScopeFilter

    _validate_timezone(payload.timezone)
    scope_filter = PracticeScopeFilter(
        grade_band=payload.grade_band,
        subject_id=payload.subject_id,
        module_id=payload.module_id,
        kc_id=payload.kc_id,
        misconception_code=payload.misconception_code,
        course_id=payload.course_id,
        material_id=payload.material_id,
    )
    eff_scope = None if scope_filter.is_empty() else scope_filter
    store = get_sqlite_session_store()
    prepared = await prepare_daily_learning_session(
        store,
        timezone=payload.timezone,
        limit=payload.limit,
        language=payload.language,
        allow_manual_review_override=payload.allow_manual_review_override,
        mode=payload.mode,
        scope_filter=eff_scope,
    )
    if payload.all_workspaces and not (
        prepared.get("overview_only_no_debt") and not payload.allow_manual_review_override
    ):
        extra_rows = await queue(
            timezone=payload.timezone,
            limit=prepared["daily_budget"],
            all_workspaces=True,
            allow_manual_review_override=payload.allow_manual_review_override,
        )
        seen_keys = {
            (str(q.get("content_workspace_id") or ""), int(q["entry"]["id"]))
            for q in prepared["questions"]
        }
        for row in extra_rows:
            k = (str(row.get("content_workspace_id") or ""), int(row["entry"]["id"]))
            if k not in seen_keys and len(prepared["questions"]) < prepared["daily_budget"]:
                seen_keys.add(k)
                prepared["questions"].append(row)
                prepared["entry_ids"].append(int(row["entry"]["id"]))
        prepared["total_due"] = max(int(prepared["total_due"]), len(prepared["questions"]))
    return prepared


class PersonalizedFsrsProfileResponse(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    active: bool = False
    valid_reviews: int = 0
    min_reviews_required: int = 400
    default_holdout_log_loss: float | None = None
    personalized_holdout_log_loss: float | None = None
    fitted_at: float | None = None
    weights: list[float] = Field(default_factory=list)
    easy_days: dict[str, Any] | None = None
    hard_misuse_drift: dict[str, Any] | None = None


class EasyDaysUpdateRequest(BaseModel):
    weekday_weights: list[float] | dict[str, float] | None = None
    specific_dates: list[str] | None = None
    apply_now: bool = False
    dry_run: bool = True
    timezone: str = Field(default="UTC", max_length=64)
    horizon_days: int = Field(default=35, ge=7, le=90)


class ScheduleBreakRequest(BaseModel):
    break_days: int = Field(ge=1, le=60)
    spread_days: int = Field(default=7, ge=1, le=60)
    break_start_date: str | None = Field(default=None, max_length=32)
    direction: Literal["advance", "postpone"] = "advance"
    timezone: str = Field(default="UTC", max_length=64)
    dry_run: bool = True


class DisperseSiblingsRequest(BaseModel):
    group_strategy: Literal["auto", "knowledge_point"] = "auto"
    timezone: str = Field(default="UTC", max_length=64)
    dry_run: bool = True


class HardMisuseRemedyRequest(BaseModel):
    start_ts: float = Field(gt=0)
    end_ts: float = Field(gt=0)
    note: str = Field(default="", max_length=240)
    dry_run: bool = True


class HardMisuseUndoRequest(BaseModel):
    batch_id: str | None = Field(default=None, max_length=80)
    force: bool = False


class FsrsOperationResponse(BaseModel):
    model_config = ConfigDict(extra="allow", json_schema_serialization_defaults_required=True)

    ok: bool = True
    dry_run: bool = False
    easy_days: dict[str, Any] | None = None
    apply_result: dict[str, Any] | None = None
    migrated_count: int | None = None
    rescheduled_count: int | None = None
    groups_processed: int | None = None
    cards_evaluated: int | None = None
    moved_count: int | None = None
    batch_id: str | None = None
    affected_event_count: int | None = None
    affected_cognition_count: int | None = None
    affected_card_count: int | None = None
    restored_event_count: int | None = None
    restored_cognition_count: int | None = None
    skipped_conflict_count: int | None = None
    already_undone: bool | None = None
    reversible: bool | None = None
    reason: str | None = None


def _enforce_remedy_batch_acl(
    db_path: Path,
    batch_id: str | None,
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> None:
    if allowed_material_ids is None or not db_path.exists():
        return
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    with open_sqlite(db_path, timeout=5.0, row_factory=sqlite3.Row) as conn:
        has_batches = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_fsrs_remedy_batches'"
        ).fetchone()
        if not has_batches:
            return
        if batch_id is not None:
            row = conn.execute(
                "SELECT batch_id FROM practice_fsrs_remedy_batches WHERE batch_id = ?",
                (str(batch_id),),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT batch_id FROM practice_fsrs_remedy_batches WHERE undone_at IS NULL "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return
        resolved_id = str(row["batch_id"])
        has_nb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_nb:
            raise PermissionError("Scoped learners cannot undo remedy batches without material ACL.")
        items = conn.execute(
            "SELECT DISTINCT entry_id FROM practice_fsrs_remedy_items WHERE batch_id = ? AND entry_id IS NOT NULL",
            (resolved_id,),
        ).fetchall()
        for item in items:
            eid = int(item["entry_id"])
            nb_row = conn.execute(
                "SELECT material_id FROM notebook_entries WHERE id = ?",
                (eid,),
            ).fetchone()
            mat_id = str(nb_row["material_id"] or "").strip() if nb_row is not None else ""
            if not mat_id or mat_id not in allowed_material_ids:
                raise PermissionError(f"Remedy batch {resolved_id} contains entries outside allowed scope.")


def _latest_undoable_remedy_batch_id(
    db_path: Path,
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> str | None:
    if not db_path.exists():
        return None
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    with open_sqlite(db_path, timeout=5.0, row_factory=sqlite3.Row) as conn:
        has_batches = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_fsrs_remedy_batches'"
        ).fetchone()
        if not has_batches:
            return None
        rows = conn.execute(
            "SELECT batch_id FROM practice_fsrs_remedy_batches WHERE undone_at IS NULL "
            "ORDER BY created_at DESC, rowid DESC LIMIT 20"
        ).fetchall()
        if not rows:
            return None
        if allowed_material_ids is None:
            for row in rows:
                batch_id = str(row["batch_id"] or "").strip()
                if batch_id:
                    return batch_id
            return None
        has_nb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_nb:
            return None
        for row in rows:
            batch_id = str(row["batch_id"] or "").strip()
            if not batch_id:
                continue
            items = conn.execute(
                "SELECT DISTINCT entry_id FROM practice_fsrs_remedy_items WHERE batch_id = ? AND entry_id IS NOT NULL",
                (batch_id,),
            ).fetchall()
            in_scope = True
            for item in items:
                nb_row = conn.execute(
                    "SELECT material_id FROM notebook_entries WHERE id = ?",
                    (int(item["entry_id"]),),
                ).fetchone()
                mat_id = str(nb_row["material_id"] or "").strip() if nb_row is not None else ""
                if not mat_id or mat_id not in allowed_material_ids:
                    in_scope = False
                    break
            if in_scope:
                return batch_id
        return None


def _enrich_fsrs_profile(
    profile: dict[str, Any],
    db_path: Path,
    allowed: set[str] | frozenset[str] | None,
) -> dict[str, Any]:
    from deeptutor.services.practice.fsrs_optimizer_local import detect_hard_misuse_drift
    from deeptutor.services.practice.scheduler import get_easy_days_config

    enriched = dict(profile)
    try:
        enriched["easy_days"] = get_easy_days_config()
    except Exception:  # noqa: BLE001
        enriched["easy_days"] = None
    try:
        drift = detect_hard_misuse_drift(db_path, allowed_material_ids=allowed)
        if isinstance(drift, dict):
            drift = dict(drift)
            drift["latest_undoable_batch_id"] = _latest_undoable_remedy_batch_id(
                db_path, allowed
            )
        enriched["hard_misuse_drift"] = drift
    except Exception:  # noqa: BLE001
        enriched["hard_misuse_drift"] = None
    return enriched


@router.get("/fsrs-profile", response_model=PersonalizedFsrsProfileResponse)
async def get_fsrs_profile_endpoint():
    """Round 66 P1.1: Inspect local personalized FSRS optimizer state, Easy Days & Hard-misuse drift."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import get_personalized_fsrs_profile

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _load() -> dict[str, Any]:
        return _enrich_fsrs_profile(
            get_personalized_fsrs_profile(db_path, allowed_material_ids=allowed),
            db_path,
            allowed,
        )

    return await asyncio.to_thread(_load)


@router.post("/fsrs-profile/refit", response_model=PersonalizedFsrsProfileResponse)
async def refit_fsrs_profile_endpoint():
    """Round 66 P1.1: Run local FSRS weight fit (switches only if chronological holdout Log-Loss improves)."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import fit_personalized_fsrs_weights

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        return _enrich_fsrs_profile(
            fit_personalized_fsrs_weights(db_path, force=True, allowed_material_ids=allowed),
            db_path,
            allowed,
        )

    return await asyncio.to_thread(_run)


@router.post("/fsrs-profile/reset", response_model=PersonalizedFsrsProfileResponse)
async def reset_fsrs_profile_endpoint():
    """Round 66 P1.1 (Q12): 1-click restore to default FSRS parameters."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import reset_personalized_fsrs_weights

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        return _enrich_fsrs_profile(
            reset_personalized_fsrs_weights(db_path, allowed_material_ids=allowed),
            db_path,
            allowed,
        )

    return await asyncio.to_thread(_run)


@router.post(
    "/fsrs-profile/easy-days",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def update_fsrs_easy_days_endpoint(payload: EasyDaysUpdateRequest):
    """Save Easy Days weekday load factors and optionally preview/apply schedule smoothing."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.scheduler import (
        apply_easy_days_in_db,
        preview_easy_days_config,
        save_easy_days_config,
    )

    _validate_timezone(payload.timezone)
    tz = str(payload.timezone or "UTC").strip() or "UTC"
    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        cfg = (
            preview_easy_days_config(
                payload.weekday_weights,
                specific_dates=payload.specific_dates,
            )
            if payload.dry_run
            else save_easy_days_config(
                payload.weekday_weights,
                specific_dates=payload.specific_dates,
            )
        )
        out: dict[str, Any] = {
            "ok": True,
            "dry_run": bool(payload.dry_run),
            "easy_days": cfg,
        }
        if payload.apply_now:
            out["apply_result"] = apply_easy_days_in_db(
                db_path,
                easy_days_weights=cfg["weekday_weights"],
                easy_specific_dates=cfg["specific_dates"],
                timezone=tz,
                horizon_days=payload.horizon_days,
                dry_run=payload.dry_run,
                allowed_material_ids=allowed,
            )
        return out

    try:
        return await asyncio.to_thread(_run)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/fsrs-profile/schedule-break",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def schedule_fsrs_break_endpoint(payload: ScheduleBreakRequest):
    """Preview or apply Schedule Break front-loading / post-break smoothing without mutating stability."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.scheduler import schedule_break_in_db

    _validate_timezone(payload.timezone)
    tz = str(payload.timezone or "UTC").strip() or "UTC"
    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()
    try:
        res = await asyncio.to_thread(
            schedule_break_in_db,
            db_path,
            break_days=payload.break_days,
            spread_days=payload.spread_days,
            break_start_date=payload.break_start_date,
            direction=payload.direction,
            timezone=tz,
            dry_run=payload.dry_run,
            allowed_material_ids=allowed,
        )
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/fsrs-profile/disperse-siblings",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def disperse_fsrs_siblings_endpoint(payload: DisperseSiblingsRequest):
    """Preview or execute bounded sibling dispersion across review cards."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.scheduler import disperse_siblings_in_db

    _validate_timezone(payload.timezone)
    tz = str(payload.timezone or "UTC").strip() or "UTC"
    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()
    try:
        res = await asyncio.to_thread(
            disperse_siblings_in_db,
            db_path,
            group_strategy=payload.group_strategy,
            timezone=tz,
            dry_run=payload.dry_run,
            allowed_material_ids=allowed,
        )
        return {"ok": bool(res.get("ok", True)), **res}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/fsrs-profile/hard-remedy",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def remedy_fsrs_hard_misuse_endpoint(payload: HardMisuseRemedyRequest):
    """Preview or reversibly relabel historical Hard -> Again misuse reviews inside a date range."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import remedy_hard_misuse_range

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()
    try:
        res = await asyncio.to_thread(
            remedy_hard_misuse_range,
            db_path,
            start_ts=payload.start_ts,
            end_ts=payload.end_ts,
            note=payload.note,
            dry_run=payload.dry_run,
            allowed_material_ids=allowed,
        )
        return {"ok": bool(res.get("ok", True)), **res}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/fsrs-profile/hard-remedy/undo",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def undo_fsrs_hard_misuse_endpoint(payload: HardMisuseUndoRequest):
    """Losslessly undo a previously applied Hard-misuse remedy snapshot."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import undo_hard_misuse_remedy

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        _enforce_remedy_batch_acl(db_path, payload.batch_id, allowed)
        res = undo_hard_misuse_remedy(
            db_path,
            batch_id=payload.batch_id,
            force=payload.force,
        )
        return {"ok": bool(res.get("ok", False)), "dry_run": False, **res}

    try:
        return await asyncio.to_thread(_run)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class EncodingLadderStartRequest(BaseModel):
    user_prompt: str = Field(default="", max_length=2000)
    assistant_answer: str = Field(default="", max_length=6000)
    kc_id: str = Field(default="", max_length=120)
    kc_label: str = Field(default="", max_length=120)
    session_id: str = Field(default="", max_length=120)
    turn_id: str = Field(default="", max_length=120)
    path_id: str = Field(default="", max_length=120)
    material_id: str = Field(default="", max_length=120)
    assessment_modality: Literal[
        "stem_symbolic", "verbal_reasoning", "exam_mcq", "concept_written"
    ] | None = None
    language: str = Field(default="zh", max_length=16)


class EncodingLadderStartResponse(BaseModel):
    ladder_id: str
    kc_id: str
    kc_label: str
    stage: str
    completion_prompt: str
    self_explain_prompt: str
    independent_prompt: str
    fallback_count: int = 0
    completed: bool = False


class EncodingLadderSubmitRequest(BaseModel):
    step: Literal["completion", "independent"]
    answer: str = Field(default="", max_length=1000)
    self_explanation: str = Field(default="", max_length=1000)
    language: str = Field(default="zh", max_length=16)


class EncodingLadderSubmitResponse(BaseModel):
    ladder_id: str
    step: str
    passed: bool
    answer_correct: bool
    self_explanation_passed: bool
    self_explanation_feedback: str = ""
    grading_tier: str = ""
    stage: str
    stepped_down: bool = False
    fallback_count: int = 0
    hint: str = ""
    feedback: str = ""
    committed_entry_id: int | None = None
    completed: bool = False


@router.post("/encoding-ladder/start", response_model=EncodingLadderStartResponse)
async def start_encoding_ladder_endpoint(payload: EncodingLadderStartRequest):
    """Round 66 P1.2 (Q15): Start a 2-step worked-example fading ladder (`completion -> independent`)."""
    from pathlib import Path
    from deeptutor.services.practice.encoding_ladder import start_encoding_ladder

    _enforce_optional_material_id(payload.material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    return await start_encoding_ladder(
        db_path,
        user_prompt=payload.user_prompt,
        assistant_answer=payload.assistant_answer,
        kc_id=payload.kc_id,
        kc_label=payload.kc_label,
        session_id=payload.session_id,
        turn_id=payload.turn_id,
        path_id=payload.path_id,
        material_id=payload.material_id,
        assessment_modality=payload.assessment_modality,
        language=payload.language,
    )


@router.post("/encoding-ladder/{ladder_id}/submit", response_model=EncodingLadderSubmitResponse)
async def submit_encoding_ladder_endpoint(ladder_id: str, payload: EncodingLadderSubmitRequest):
    """Round 66 P1.2 (Q15): Grade a fading-ladder step via unified `grade_recall`."""
    from deeptutor.services.practice.encoding_ladder import submit_encoding_ladder_step

    store = get_sqlite_session_store()
    try:
        return await submit_encoding_ladder_step(
            store,
            ladder_id,
            step=payload.step,
            answer=payload.answer,
            self_explanation=payload.self_explanation,
            language=payload.language,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReviewConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


class ColdStartDiagnosticQuestion(BaseModel):
    item_id: str
    unit_locator: int
    kc_id: str
    kc_label: str
    question: str
    hint: str = ""
    question_type: str = "fill_blank"
    options: dict[str, str] = Field(default_factory=dict)


class ColdStartDiagnosticKcNode(BaseModel):
    kc_id: str
    label: str
    p_mastery: float
    status: str
    verified_attempts: int = 0
    next_review_at: float | None = None


class ColdStartDiagnosticStatusResponse(BaseModel):
    material_id: str
    material_title: str = ""
    status: str = "unstarted"
    questions: list[ColdStartDiagnosticQuestion] = Field(default_factory=list)
    results: list[dict[str, Any]] = Field(default_factory=list)
    kc_mastery_map: list[ColdStartDiagnosticKcNode] = Field(default_factory=list)
    linked_path_id: str = ""


class ColdStartDiagnosticGenerateRequest(BaseModel):
    material_id: str = Field(..., min_length=1, max_length=128)
    language: str = Field(default="zh", max_length=16)
    force: bool = False


class ColdStartDiagnosticSubmitRequest(BaseModel):
    material_id: str = Field(..., min_length=1, max_length=128)
    answers: dict[str, str] = Field(default_factory=dict)
    language: str = Field(default="zh", max_length=16)


class ColdStartDiagnosticSubmitResponse(BaseModel):
    material_id: str
    material_title: str = ""
    status: str = "completed"
    score: int = 0
    total: int = 0
    results: list[dict[str, Any]] = Field(default_factory=list)
    kc_mastery_map: list[ColdStartDiagnosticKcNode] = Field(default_factory=list)
    linked_path_id: str = ""


class ColdStartDiagnosticSkipRequest(BaseModel):
    material_id: str = Field(..., min_length=1, max_length=128)
    language: str = Field(default="zh", max_length=16)


class ReadingUnitCompleteRequest(BaseModel):
    material_id: str = Field(..., min_length=1, max_length=128)
    check_id: str = Field(..., min_length=1, max_length=128)
    locator: int = Field(default=1, ge=1, le=100000)
    language: str = Field(default="zh", max_length=16)


class ReadingUnitCompleteResponse(BaseModel):
    path_id: str
    kp_id: str
    kp_name: str
    mastered: bool = True
    next_kp_id: str = ""
    next_kp_name: str = ""
    complete: bool = False


@router.get("/cold-start-diagnostic/status", response_model=ColdStartDiagnosticStatusResponse)
async def get_cold_start_diagnostic_status_endpoint(material_id: str = Query(..., min_length=1)):
    """Round 66 P1.2 (Q16): Check whether a newly imported reading material has a pending/completed/skipped diagnostic."""
    from pathlib import Path
    from deeptutor.services.practice.encoding_ladder import get_cold_start_diagnostic_status

    _enforce_optional_material_id(material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(get_cold_start_diagnostic_status, db_path, material_id)


@router.post("/cold-start-diagnostic/generate", response_model=ColdStartDiagnosticStatusResponse)
async def generate_cold_start_diagnostic_endpoint(payload: ColdStartDiagnosticGenerateRequest):
    """Round 66 P1.2 (Q16): Generate up to 5 quality-gated cold-start diagnostic questions from an imported material."""
    from pathlib import Path
    from deeptutor.services.practice.encoding_ladder import generate_cold_start_diagnostic

    _enforce_optional_material_id(payload.material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await generate_cold_start_diagnostic(
            db_path,
            material_id=payload.material_id,
            language=payload.language,
            force=payload.force,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/cold-start-diagnostic/submit", response_model=ColdStartDiagnosticSubmitResponse)
async def submit_cold_start_diagnostic_endpoint(payload: ColdStartDiagnosticSubmitRequest):
    """Round 66 P1.2 (Q16): Grade cold-start diagnostic, initialize KC priors (never mastered upfront) & initial FSRS cards."""
    from deeptutor.services.practice.encoding_ladder import submit_cold_start_diagnostic

    _enforce_optional_material_id(payload.material_id)
    store = get_sqlite_session_store()
    try:
        return await submit_cold_start_diagnostic(
            store,
            material_id=payload.material_id,
            answers=payload.answers,
            language=payload.language,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/cold-start-diagnostic/skip",
    response_model=practice_responses.SkipColdStartDiagnosticEndpointResponse,
    response_model_exclude_unset=True,
)
async def skip_cold_start_diagnostic_endpoint(payload: ColdStartDiagnosticSkipRequest):
    """Round 66 P1.2 + Round 67 P0.3 (Q5): Skip diagnostic and auto-link multi-section material spine."""
    from pathlib import Path
    from deeptutor.services.practice.encoding_ladder import skip_cold_start_diagnostic

    _enforce_optional_material_id(payload.material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        skip_cold_start_diagnostic,
        db_path,
        material_id=payload.material_id,
        language=payload.language,
    )


@router.post("/reading-unit/complete", response_model=ReadingUnitCompleteResponse)
async def complete_reading_unit_checkpoint_endpoint(payload: ReadingUnitCompleteRequest):
    """Round 67 P0.3 (Q5): Advance the linked Mastery Spine KP when learner passes a Reading 1-question gate."""
    from pathlib import Path
    from deeptutor.services.practice.encoding_ladder import complete_reading_unit_checkpoint

    _enforce_optional_material_id(payload.material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            complete_reading_unit_checkpoint,
            db_path,
            material_id=payload.material_id,
            locator=payload.locator,
            check_id=payload.check_id,
            language=payload.language,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class StepCheckRequest(BaseModel):
    steps_text: str = Field(..., min_length=1, max_length=12000)
    expected_answer: str = Field(default="", max_length=2000)
    question: str = Field(default="", max_length=4000)
    language: str = Field(default="zh", max_length=16)
    entry_id: int | None = Field(default=None, ge=1)
    subject_id: str = Field(default="", max_length=120)
    verifier_plugin: str = Field(default="", max_length=80)
    checker: str = Field(default="", max_length=80)


class StepVerdictItem(BaseModel):
    index: int
    text: str
    status: str
    hint: str = ""
    confidence: float = 1.0


class StepCheckResponse(BaseModel):
    steps: list[StepVerdictItem]
    earliest_error_step: int | None = None
    earliest_error_text: str = ""
    error_category: str = "complete"
    socratic_followup: str = ""
    all_valid: bool = False
    verification_tier: str = "deterministic_sympy"
    protocol_version: str = "processbench_v1"
    detected_misconception: dict[str, Any] | None = None
    recommended_isomorphic_variant: dict[str, Any] | None = None
    misconception_persisted: bool = False


@router.post("/step-check", response_model=StepCheckResponse)
async def check_derivation_steps_endpoint(payload: StepCheckRequest):
    """Round 67 P1.1 + SYN-02: ProcessBench Step-k verifier wired to Misconception Taxonomy & SymPy clearance."""
    from deeptutor.services.practice.misconceptions import record_step_k_misconception
    from deeptutor.services.practice.step_verifier import is_step_number, verify_derivation_steps

    eff_subject_id = str(payload.subject_id or "").strip()
    eff_verifier_plugin = str(payload.verifier_plugin or "").strip()
    eff_checker = str(payload.checker or "").strip()
    if payload.entry_id is not None:
        entry = await _entry(payload.entry_id)
        if not eff_subject_id:
            from deeptutor.services.practice.taxonomy import STEM_SUBJECT_IDS

            kp_prefix = str(entry.get("knowledge_point_id") or "").split(".", 1)[0].strip()
            eff_subject_id = str(entry.get("subject_id") or (kp_prefix if kp_prefix in STEM_SUBJECT_IDS else "")).strip()
        eff_verifier_plugin = eff_verifier_plugin or str(entry.get("verifier_plugin") or "").strip()
        eff_checker = eff_checker or str(entry.get("checker") or entry.get("verifier_checker") or "").strip()
    try:
        res = await verify_derivation_steps(
            payload.steps_text,
            expected_answer=payload.expected_answer,
            question=payload.question,
            language=payload.language,
            allow_llm=True,
            subject_id=eff_subject_id,
            verifier_plugin=eff_verifier_plugin,
            checker=eff_checker,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    persisted = False
    detected = res.get("detected_misconception")
    step = res.get("earliest_error_step")
    if (
        payload.entry_id
        and isinstance(detected, dict)
        and res.get("all_valid") is False
        and is_step_number(step, len(res["steps"]))
        and res["steps"][step - 1].get("status") == "error"
    ):
        db_path = Path(get_sqlite_session_store().db_path)
        persisted = await asyncio.to_thread(
            record_step_k_misconception,
            db_path,
            payload.entry_id,
            detected,
        )
    res["misconception_persisted"] = persisted
    return res


class ChapterCheckpointStartRequest(BaseModel):
    path_id: str = Field(..., min_length=1, max_length=128)
    module_id: str = Field(..., min_length=1, max_length=128)
    mode: Literal["boss", "pretest"] = "boss"
    language: str = Field(default="zh", max_length=16)


class ChapterCheckpointSubmitRequest(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict)
    confidences: dict[str, Literal["certain", "unsure", "guess"]] = Field(default_factory=dict)
    elapsed_sec: int = Field(default=0, ge=0, le=86400)
    language: str = Field(default="zh", max_length=16)


@router.post(
    "/chapter-checkpoint/start",
    response_model=practice_responses.StartChapterBossCheckpointEndpointResponse,
    response_model_exclude_unset=True,
)
async def start_chapter_boss_checkpoint_endpoint(payload: ChapterCheckpointStartRequest):
    """Round 67 P1.2 + Round 68 P0.2/P1: Start Boss Checkpoint or Optional 3-Q Pre-Test Baseline."""
    from pathlib import Path
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.chapter_checkpoint import start_chapter_checkpoint_async
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await start_chapter_checkpoint_async(
            db_path,
            path_id=payload.path_id,
            module_id=payload.module_id,
            mode=payload.mode,
            language=payload.language,
            allow_llm=True,
            allow_unverifiable_practice=True,
            allowed_material_ids=assigned_reading_material_ids(),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/chapter-checkpoint/{checkpoint_id}/submit",
    response_model=practice_responses.SubmitChapterBossCheckpointEndpointResponse,
    response_model_exclude_unset=True,
)
async def submit_chapter_boss_checkpoint_endpoint(
    checkpoint_id: str,
    payload: ChapterCheckpointSubmitRequest,
):
    """Round 67 P1.2 (Q10): Grade Chapter Boss Checkpoint; >=80% unlocks badge, misses enter Phase-1."""
    from deeptutor.services.practice.chapter_checkpoint import submit_chapter_checkpoint
    store = get_sqlite_session_store()
    try:
        return await submit_chapter_checkpoint(
            store,
            checkpoint_id,
            answers=payload.answers,
            confidences=payload.confidences,
            elapsed_sec=payload.elapsed_sec,
            language=payload.language,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class KcBackfillRequest(BaseModel):
    limit: int = Field(default=500, ge=1, le=5000)
    use_llm: bool = False
    language: str = Field(default="zh", max_length=16)


class EntryKcRetagRequest(BaseModel):
    kc_label: str = Field(default="", max_length=64)
    kc_id: str = Field(default="", max_length=64)
    grade_band: str | None = Field(default=None, max_length=32)
    subject_id: str | None = Field(default=None, max_length=128)
    module_id: str | None = Field(default=None, max_length=128)
    merge_old_alias: bool = False
    merge_old_kc: bool = False


@router.get(
    "/kc/registry",
    response_model=practice_responses.GetKcRegistryEndpointResponse,
    response_model_exclude_unset=True,
)
async def get_kc_registry_endpoint(limit: int = Query(default=200, ge=1, le=500)):
    """Round 68 P0.1 (Q1+Q2): List canonical KCs with entry counts and KC tagging coverage."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.learner_model import list_canonical_kcs

    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        list_canonical_kcs,
        db_path,
        limit=limit,
        allowed_material_ids=assigned_reading_material_ids(),
    )


@router.post(
    "/kc/backfill",
    response_model=practice_responses.TriggerKcBackfillEndpointResponse,
    response_model_exclude_unset=True,
)
async def trigger_kc_backfill_endpoint(payload: KcBackfillRequest | None = None):
    """Round 68 P0.1 (Q1): Run instant Tier-1 rule backfill (and optional Tier-2 LLM refinement)."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.learner_model import (
        backfill_missing_kcs,
        refine_kcs_with_llm,
    )

    allowed_ids = assigned_reading_material_ids()
    req = payload or KcBackfillRequest()
    db_path = Path(get_sqlite_session_store().db_path)
    rule_res = await asyncio.to_thread(
        backfill_missing_kcs,
        db_path,
        limit=req.limit,
        allowed_material_ids=allowed_ids,
    )
    llm_res: dict | None = None
    if req.use_llm:
        llm_res = await refine_kcs_with_llm(
            db_path,
            batch_size=20,
            language=req.language,
            allowed_material_ids=allowed_ids,
        )
    return {
        **rule_res,
        "llm_refinement": llm_res,
    }


@router.put(
    "/entries/{entry_id}/kc",
    response_model=practice_responses.RetagEntryKcEndpointResponse,
    response_model_exclude_unset=True,
)
async def retag_entry_kc_endpoint(entry_id: int, payload: EntryKcRetagRequest):
    """Round 68 P0.1 (Q2): 1-click user KC re-tag/merge on a Question Card (records kc_aliases)."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.learner_model import retag_entry_kc

    await _entry(entry_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            retag_entry_kc,
            db_path,
            entry_id=entry_id,
            kc_label=payload.kc_label,
            kc_id=payload.kc_id,
            grade_band=payload.grade_band,
            subject_id=payload.subject_id,
            module_id=payload.module_id,
            merge_old_alias=payload.merge_old_alias,
            allowed_material_ids=assigned_reading_material_ids(),
            merge_old_kc=payload.merge_old_kc,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.patch(
    "/entries/{entry_id}/taxonomy",
    response_model=practice_responses.RetagEntryKcEndpointResponse,
    response_model_exclude_unset=True,
    operation_id="patch_practice_entry_taxonomy",
)
async def patch_entry_taxonomy_endpoint(entry_id: int, payload: EntryKcRetagRequest):
    """M8-Review §1.5 semantic alias for manual 4-level taxonomy + KC correction."""
    await _entry(entry_id)
    return await retag_entry_kc_endpoint(entry_id, payload)


class ReminderPrefsUpdateRequest(BaseModel):
    enabled: bool | None = None
    reminder_time: str | None = Field(default=None, max_length=10)
    asked_once: bool | None = None
    timezone: str | None = Field(default=None, max_length=64)


class ReminderCalendarSyncRequest(BaseModel):
    reminder_time: str = Field(default="", max_length=10)
    timezone: str = Field(default="", max_length=64)
    language: str = Field(default="zh", max_length=16)


@router.post(
    "/staged-cards/{draft_id}/undo-auto",
    response_model=practice_responses.UndoAutoEnqueuedCardEndpointResponse,
    response_model_exclude_unset=True,
)
async def undo_auto_enqueued_card_endpoint(draft_id: str):
    """Round 68 P0.3 (Q6): 1-click remove an auto-enqueued deterministic card from FSRS queue."""
    from pathlib import Path

    from deeptutor.services.practice.closed_loop_engine import undo_auto_enqueued_card

    from .core_routes import _assert_staged_card_access

    db_path = Path(get_sqlite_session_store().db_path)
    await asyncio.to_thread(_assert_staged_card_access, db_path, draft_id)
    try:
        return await asyncio.to_thread(undo_auto_enqueued_card, db_path, draft_id)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/reminder-prefs",
    response_model=practice_responses.GetReminderPrefsEndpointResponse,
    response_model_exclude_unset=True,
)
async def get_reminder_prefs_endpoint():
    """Round 68 P0.3 (Q7): Fetch daily spaced-review reminder preferences."""
    from pathlib import Path
    from deeptutor.services.practice.reminders import get_reminder_prefs

    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(get_reminder_prefs, db_path)


@router.put(
    "/reminder-prefs",
    response_model=practice_responses.UpdateReminderPrefsEndpointResponse,
    response_model_exclude_unset=True,
)
async def update_reminder_prefs_endpoint(payload: ReminderPrefsUpdateRequest):
    """Round 68 P0.3 (Q7): Update daily spaced-review reminder preferences."""
    from pathlib import Path
    from deeptutor.services.practice.reminders import update_reminder_prefs

    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            update_reminder_prefs,
            db_path,
            enabled=payload.enabled,
            reminder_time=payload.reminder_time,
            asked_once=payload.asked_once,
            timezone=payload.timezone,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/reminder-calendar-sync",
    response_model=practice_responses.SyncReminderCalendarEndpointResponse,
    response_model_exclude_unset=True,
)
async def sync_reminder_calendar_endpoint(payload: ReminderCalendarSyncRequest | None = None):
    """Round 68 P0.3 (Q7): Create/update an idempotent daily recurring Calendar review block."""
    from pathlib import Path
    from deeptutor.services.practice.reminders import sync_reminder_to_calendar

    req = payload or ReminderCalendarSyncRequest()
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            sync_reminder_to_calendar,
            db_path,
            reminder_time=req.reminder_time,
            timezone=req.timezone,
            language=req.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ── R82-B1: Unified Card Inbox (SAQUET + Soft Cap + Leech Sweeper), Image Occlusion & Exam Triage ──


class CardInboxStageRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    correct_answer: str = Field(min_length=1, max_length=600)
    explanation: str = Field(default="", max_length=3000)
    source_excerpt: str = Field(default="", max_length=2000)
    source_kind: Literal["chat", "reading", "paper", "image_occlusion", "video", "leech_split"] = "chat"
    question_type: str = Field(default="fill_in_blank", max_length=32)
    session_id: str = Field(default="", max_length=128)
    turn_id: str = Field(default="", max_length=128)
    material_id: str = Field(default="", max_length=128)
    material_title: str = Field(default="", max_length=240)
    locator: int = Field(default=0, ge=0, le=100000)
    knowledge_point_id: str = Field(default="", max_length=120)
    occlusion: dict[str, Any] | None = None


class OcclusionBoxPayload(BaseModel):
    id: str = Field(default="", max_length=40)
    x0: float = Field(ge=0.0, le=1.0)
    y0: float = Field(ge=0.0, le=1.0)
    x1: float = Field(ge=0.0, le=1.0)
    y1: float = Field(ge=0.0, le=1.0)
    label: str = Field(default="", max_length=120)


class ImageOcclusionStageRequest(BaseModel):
    image_data_url: str = Field(min_length=20, max_length=1_500_000)
    boxes: list[OcclusionBoxPayload] = Field(min_length=1, max_length=24)
    mode: Literal["hide_all_guess_one", "hide_one_guess_one", "hide_all_guess_all"] = "hide_all_guess_one"
    title: str = Field(default="", max_length=160)
    material_id: str = Field(default="", max_length=128)
    material_title: str = Field(default="", max_length=240)
    locator: int = Field(default=0, ge=0, le=100000)
    bbox: list[int] | None = None
    language: str = Field(default="zh", max_length=16)


class ExamTriageAnalyzeRequest(BaseModel):
    exam_date: str = Field(min_length=8, max_length=32)
    daily_minutes: int = Field(default=30, ge=5, le=360)
    target_retention: float = Field(default=0.88, ge=0.70, le=0.95)
    material_id: str = Field(default="", max_length=128)
    subject_id: str = Field(default="", max_length=128)
    module_id: str = Field(default="", max_length=128)
    grade_band: str = Field(default="", max_length=32)
    kc_id: str = Field(default="", max_length=128)
    language: str = Field(default="zh", max_length=16)


class ExamTriageCramRequest(BaseModel):
    exam_date: str = Field(min_length=8, max_length=32)
    limit: int = Field(default=30, ge=1, le=100)
    threshold: float = Field(default=0.78, ge=0.30, le=0.95)
    material_id: str = Field(default="", max_length=128)
    subject_id: str = Field(default="", max_length=128)
    module_id: str = Field(default="", max_length=128)
    grade_band: str = Field(default="", max_length=32)
    kc_id: str = Field(default="", max_length=128)


@router.get(
    "/inbox",
    response_model=practice_responses.GetCardInboxEndpointResponse,
    response_model_exclude_unset=True,
)
async def get_card_inbox_endpoint(
    limit: int = Query(default=25, ge=1, le=100),
    language: str = Query(default="zh"),
):
    """R82-B1: Fetch unified Card Inbox (SAQUET pending cards, daily soft cap stats & active Leeches)."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.card_inbox import get_card_inbox_overview

    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        get_card_inbox_overview,
        db_path,
        limit=limit,
        language=language,
        allowed_material_ids=assigned_reading_material_ids(),
    )


@router.post(
    "/inbox/stage",
    response_model=practice_responses.StageCardToInboxEndpointResponse,
    response_model_exclude_unset=True,
)
async def stage_card_to_inbox_endpoint(payload: CardInboxStageRequest):
    """R82-B1: Stage one candidate card into Card Inbox with SAQUET validation & dedup."""
    from deeptutor.services.practice.card_inbox import stage_card_to_inbox

    _enforce_optional_material_id(payload.material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            stage_card_to_inbox,
            db_path,
            question=payload.question,
            correct_answer=payload.correct_answer,
            explanation=payload.explanation,
            source_excerpt=payload.source_excerpt,
            source_kind=payload.source_kind,
            question_type=payload.question_type,
            session_id=payload.session_id,
            turn_id=payload.turn_id,
            material_id=payload.material_id,
            material_title=payload.material_title,
            locator=payload.locator,
            knowledge_point_id=payload.knowledge_point_id,
            occlusion=payload.occlusion,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/inbox/image-occlusion",
    response_model=practice_responses.StageImageOcclusionEndpointResponse,
    response_model_exclude_unset=True,
)
async def stage_image_occlusion_endpoint(payload: ImageOcclusionStageRequest):
    """R82-B1: Stage Hide-All-Guess-One image occlusion cards into Card Inbox."""
    from deeptutor.services.practice.card_inbox import stage_image_occlusion_set

    _enforce_optional_material_id(payload.material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            stage_image_occlusion_set,
            db_path,
            image_data_url=payload.image_data_url,
            boxes=[b.model_dump() for b in payload.boxes],
            mode=payload.mode,
            title=payload.title,
            material_id=payload.material_id,
            material_title=payload.material_title,
            locator=payload.locator,
            bbox=payload.bbox,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/leeches/{entry_id}/suspend",
    response_model=practice_responses.SuspendLeechEndpointResponse,
    response_model_exclude_unset=True,
)
async def suspend_leech_endpoint(entry_id: int):
    """R82-B1: 1-click suspend a stubborn Leech card (>= 4 lapses)."""
    from deeptutor.services.practice.card_inbox import suspend_leech_card

    await _entry(entry_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(suspend_leech_card, db_path, entry_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class ConfirmSplitRequest(BaseModel):
    preview_token: str = Field(min_length=16, max_length=24000)
    confirmed: bool
    suspend_original: bool = False


@router.post(
    "/leeches/{entry_id}/split",
    response_model=practice_responses.SplitLeechEndpointResponse,
    response_model_exclude_unset=True,
)
async def split_leech_endpoint(entry_id: int, language: str = Query(default="zh")):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.leech_splitter_service import preview_leech_split

    await _entry(entry_id)
    try:
        return await preview_leech_split(
            Path(get_sqlite_session_store().db_path),
            entry_id,
            allowed=assigned_reading_material_ids(),
            language=language,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/leeches/{entry_id}/split/commit",
    response_model=practice_responses.CommitSplitEndpointResponse,
    response_model_exclude_unset=True,
)
async def commit_split_endpoint(entry_id: int, payload: ConfirmSplitRequest):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.leech_splitter_service import commit_leech_split

    await _entry(entry_id)
    try:
        return await asyncio.to_thread(
            commit_leech_split,
            Path(get_sqlite_session_store().db_path),
            entry_id,
            allowed=assigned_reading_material_ids(),
            **payload.model_dump(),
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/exam-triage/analyze",
    response_model=practice_responses.AnalyzeExamTriageEndpointResponse,
    response_model_exclude_unset=True,
)
async def analyze_exam_triage_endpoint(payload: ExamTriageAnalyzeRequest):
    """R82-B1: 0-Token FSRS-6 exam-day retrievability simulation & workload circuit breaker."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.exam_triage import analyze_exam_triage

    _enforce_optional_material_id(payload.material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            analyze_exam_triage,
            db_path,
            exam_date=payload.exam_date,
            daily_minutes=payload.daily_minutes,
            target_retention=payload.target_retention,
            material_id=payload.material_id,
            subject_id=payload.subject_id,
            module_id=payload.module_id,
            grade_band=payload.grade_band,
            kc_id=payload.kc_id,
            language=payload.language,
            allowed_material_ids=assigned_reading_material_ids(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/exam-triage/apply-stop-bleeding",
    response_model=practice_responses.ApplyExamStopBleedingEndpointResponse,
    response_model_exclude_unset=True,
)
async def apply_exam_stop_bleeding_endpoint(payload: ExamTriageAnalyzeRequest):
    """R82-B1: 1-click stop-bleeding (pause new cards=0, hold safe DR <= 0.90)."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.exam_triage import apply_exam_bleeding_stop

    _enforce_optional_material_id(payload.material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            apply_exam_bleeding_stop,
            db_path,
            exam_date=payload.exam_date,
            daily_minutes=payload.daily_minutes,
            subject_id=payload.subject_id,
            material_id=payload.material_id,
            allowed_material_ids=assigned_reading_material_ids(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/exam-triage/cram-queue",
    response_model=practice_responses.BuildExamCramQueueEndpointResponse,
    response_model_exclude_unset=True,
)
async def build_exam_cram_queue_endpoint(payload: ExamTriageCramRequest):
    """R82-B1: Build isolated high-risk cram queue (cram_only=True, never mutates FSRS stability)."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.exam_triage import build_exam_cram_queue

    _enforce_optional_material_id(payload.material_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            build_exam_cram_queue,
            db_path,
            exam_date=payload.exam_date,
            limit=payload.limit,
            threshold=payload.threshold,
            material_id=payload.material_id,
            subject_id=payload.subject_id,
            module_id=payload.module_id,
            grade_band=payload.grade_band,
            kc_id=payload.kc_id,
            allowed_material_ids=assigned_reading_material_ids(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


from .worksheet_routes import (  # noqa: E402, F401
    IsomorphicVariantRequest,
    WorksheetGradeReturnRequest,
    WorksheetReturnItemPayload,
    _grade_and_commit_worksheet_return,
    _is_supported_image_magic,
    _parse_worksheet_photo_bytes,
    generate_or_grade_isomorphic_variant_endpoint,
    grade_a4_worksheet_return_endpoint,
    parse_a4_worksheet_photo_endpoint,
)
