"""Practice momentum, interactive drill helpers, round recap & question import routes.

Gamified growth passport, XP chests, custom warmup, and Gongkao exam rail routes have
been moved to branch ``side/exam-rails-and-gamification``.
"""

from __future__ import annotations

import asyncio
import csv
import io
from typing import Literal
import zipfile

from defusedxml.ElementTree import ParseError
from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import practice as practice_responses
from deeptutor.services.practice.feedback_engine import build_partner_reaction
from deeptutor.services.practice.importing import MAX_APKG_BYTES, MAX_BYTES, preview
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session import get_sqlite_session_store

from ..question_notebook import _course_session_ids
from .shared import (
    CommitRequest,
    FeynmanDefuseRequest,
    RoundRecapRequest,
    _entry,
    _practice_scope,
)

router = APIRouter()


@router.get(
    "/momentum",
    response_model=practice_responses.PracticeMomentumResponse,
    response_model_exclude_unset=True,
)
async def practice_momentum():
    owner_id, workspace_id = _practice_scope()
    store = PracticeStore(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(store.momentum_state, owner_id=owner_id, workspace_id=workspace_id)


@router.get(
    "/questions/{entry_id}/step-audit",
    response_model=practice_responses.PracticeStepAuditResponse,
    response_model_exclude_unset=True,
)
async def practice_step_audit(entry_id: int):
    from deeptutor.services.practice.feedback_engine import build_step_audit

    entry = await _entry(entry_id)
    return build_step_audit(entry)


@router.get(
    "/questions/{entry_id}/triad-lock",
    response_model=practice_responses.PracticeTriadLockResponse,
    response_model_exclude_unset=True,
)
async def practice_triad_lock(entry_id: int):
    from deeptutor.services.practice.feedback_engine import build_triad_lock

    entry = await _entry(entry_id)
    return build_triad_lock(entry)


@router.post(
    "/questions/{entry_id}/feynman-defuse",
    response_model=practice_responses.PracticeFeynmanDefuseResponse,
    response_model_exclude_unset=True,
)
async def practice_feynman_defuse(entry_id: int, payload: FeynmanDefuseRequest):
    from deeptutor.services.practice.feedback_engine import evaluate_feynman_defuse

    entry = await _entry(entry_id)
    return evaluate_feynman_defuse(entry, payload.explanation, language=payload.language)


@router.get(
    "/questions/{entry_id}/alchemy-sandbox",
    response_model=practice_responses.PracticeAlchemySandboxResponse,
    response_model_exclude_unset=True,
)
async def practice_alchemy_sandbox(entry_id: int):
    from deeptutor.services.practice.stage3_sandbox import build_alchemy_sandbox

    entry = await _entry(entry_id)
    return build_alchemy_sandbox(entry)


@router.post(
    "/round-recap",
    response_model=practice_responses.PracticeRoundRecapResponse,
    response_model_exclude_unset=True,
)
async def practice_round_recap(payload: RoundRecapRequest):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    owner_id, workspace_id = _practice_scope()
    store = PracticeStore(get_sqlite_session_store().db_path)
    allowed_ids = assigned_reading_material_ids()
    items, momentum = await asyncio.gather(
        asyncio.to_thread(
            store.round_recap,
            payload.ids,
            session_run_id=payload.session_run_id,
            allowed_material_ids=allowed_ids,
        ),
        asyncio.to_thread(store.momentum_state, owner_id=owner_id, workspace_id=workspace_id),
    )
    again_set = {row["id"] for row in items}.intersection(payload.again_ids)
    cleared_count = len(items) - len(again_set)
    reaction = build_partner_reaction(
        "lucern-tutor",
        "insight" if not again_set and items else "hit",
        streak=momentum.get("comboCount", 0),
        language=payload.language,
    )
    return {
        "total": len(items),
        "clearedCount": cleared_count,
        "againCount": len(again_set),
        "durationSec": payload.duration_sec,
        "items": items,
        "momentum": momentum,
        "partnerReaction": reaction,
        "fieldNoteDraft": None,
    }


@router.get(
    "/import/template",
    response_class=WireResponse,
    responses=media_response(
        "text/csv", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ),
)
def import_template(format: Literal["csv", "xlsx"] = "csv"):
    rows = [
        [
            "question",
            "question_type",
            "A",
            "B",
            "C",
            "D",
            "correct_answer",
            "explanation",
            "tags",
            "user_answer",
        ],
        ["2 + 2 = ?", "single_choice", "3", "4", "5", "6", "B", "2 + 2 = 4", "Math,Addition", ""],
        [
            "Select the prime numbers",
            "multi_choice",
            "2",
            "3",
            "4",
            "6",
            "A,B",
            "2 and 3 are prime",
            "Math",
            "",
        ],
        ["The Earth orbits the Sun", "true_false", "", "", "", "", "true", "", "Science", ""],
        [
            "Explain photosynthesis",
            "short_answer",
            "",
            "",
            "",
            "",
            "Plants convert light into chemical energy.",
            "",
            "Biology",
            "",
        ],
    ]
    if format == "xlsx":
        from openpyxl import Workbook

        book = Workbook()
        for row in rows:
            book.active.append(row)
        output = io.BytesIO()
        book.save(output)
        book.close()
        data = output.getvalue()
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        output = io.StringIO(newline="")
        csv.writer(output).writerows(rows)
        data, media = output.getvalue().encode("utf-8-sig"), "text/csv"
    return Response(
        data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="practice-template.{format}"'},
    )


@router.post(
    "/import/preview",
    response_model=practice_responses.ImportPreviewResponse,
    response_model_exclude_unset=True,
)
async def import_preview(
    file: UploadFile = File(...),
    target: Literal["bank", "mistakes"] = Form("bank"),
    course_id: str = Form("", max_length=200),
):
    session_store = get_sqlite_session_store()
    await _course_session_ids(session_store, course_id)
    store = PracticeStore(session_store.db_path)
    is_apkg = (file.filename or "").lower().endswith(".apkg")
    try:
        read_limit = MAX_APKG_BYTES if is_apkg else MAX_BYTES
        data = await file.read(read_limit + 1)
        matcher = None
        if is_apkg and 0 < len(data) <= read_limit:
            matcher = await asyncio.to_thread(store.import_matcher)
        parsed = await asyncio.to_thread(preview, data, file.filename or "", existing_match=matcher)
    except (ValueError, UnicodeError, OSError, zipfile.BadZipFile, KeyError, ParseError) as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        await file.close()
    token = None
    if not parsed["errors"]:
        token = await asyncio.to_thread(
            store.stage_import,
            file.filename or "",
            target,
            parsed["questions"],
            course_id,
        )
    return {
        "token": token,
        **{key: value for key, value in parsed.items() if key not in {"questions", "errors"}},
        "total": parsed.get("source_total", len(parsed["questions"]) + len(parsed["errors"])),
        "valid": len(parsed["questions"]),
        "errors": parsed["errors"],
        "samples": parsed["questions"][:5],
    }


@router.post(
    "/import/commit",
    response_model=practice_responses.ImportCommitResponse,
    response_model_exclude_unset=True,
)
async def import_commit(payload: CommitRequest):
    try:
        return await asyncio.to_thread(
            PracticeStore(get_sqlite_session_store().db_path).commit_import,
            payload.token,
            include_entry_ids=payload.include_entry_ids,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
