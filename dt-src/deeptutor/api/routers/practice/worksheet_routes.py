"""Practice A4 worksheet return-grading & photo OCR routes (decomposed from closed_loop_routes)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import practice as practice_responses
from deeptutor.services.practice.answers import check_answer_detailed
from deeptutor.services.practice.scheduler import Rating
from deeptutor.services.practice.storage import PracticeStore, ReviewConflict
from deeptutor.services.session import get_sqlite_session_store

from .shared import _entry, _practice_scope, _validate_timezone

router = APIRouter()


class WorksheetReturnItemPayload(BaseModel):
    entry_id: int = Field(..., ge=1)
    transcribed_answer: str = Field(default="", max_length=2000)
    request_id: str = Field(default="", max_length=120)


class WorksheetGradeReturnRequest(BaseModel):
    worksheet_id: str = Field(..., min_length=2, max_length=80)
    items: list[WorksheetReturnItemPayload] = Field(..., min_length=1, max_length=40)
    timezone: str = Field(default="UTC", max_length=64)
    language: str = Field(default="zh", max_length=16)


def _grade_and_commit_worksheet_return(
    db_path: Path,
    *,
    worksheet_id: str,
    items: list[dict[str, Any]],
    timezone: str,
    language: str,
    owner_id: str,
    workspace_id: str,
) -> dict[str, Any]:
    """SYN-09: SymPy/deterministic batch return-grading for printed A4 worksheets with idempotent FSRS-6 write-back."""
    from deeptutor.services.practice.grading import _is_chem_context, grade_deterministic
    from deeptutor.services.practice.taxonomy import STEM_SUBJECT_IDS

    pstore = PracticeStore(db_path)
    results: list[dict[str, Any]] = []
    graded_count = 0
    correct_count = 0
    replayed_count = 0

    # R6-MAJOR-03: Pre-check cross-entry request_id collisions atomically before grading/mutating any item.
    with pstore.connect() as pre_conn:
        for item in items:
            eid = int(item["entry_id"])
            rid = str(item.get("request_id") or "").strip() or f"lws:{worksheet_id}:{eid}"
            prev_row = pre_conn.execute(
                "SELECT entry_id FROM practice_review_events WHERE request_id = ?",
                (rid,),
            ).fetchone()
            if prev_row is not None and int(prev_row["entry_id"]) != eid:
                raise PermissionError(
                    f"request_id {rid!r} already belongs to a different practice entry"
                )

    for item in items:
        entry_id = int(item["entry_id"])
        ans = str(item.get("transcribed_answer") or "").strip()
        req_id = str(item.get("request_id") or "").strip() or f"lws:{worksheet_id}:{entry_id}"

        with pstore.connect() as conn:
            existing_evt = conn.execute(
                "SELECT request_id, entry_id, rating, answer, outcome_json FROM practice_review_events WHERE request_id = ?",
                (req_id,),
            ).fetchone()
            if existing_evt is not None and int(existing_evt["entry_id"]) != entry_id:
                raise PermissionError(
                    f"request_id {req_id!r} already belongs to a different practice entry"
                )
            entry_row = conn.execute(
                "SELECT * FROM notebook_entries WHERE id = ?",
                (entry_id,),
            ).fetchone()
            if entry_row is None:
                results.append(
                    {
                        "entry_id": entry_id,
                        "request_id": req_id,
                        "status": "not_found",
                        "correct": False,
                        "idempotent_replay": False,
                    }
                )
                continue
            entry_dict = dict(entry_row)
            state_row = conn.execute(
                "SELECT version FROM practice_review_state WHERE entry_id = ?",
                (entry_id,),
            ).fetchone()
            cur_version = int(state_row["version"]) if state_row is not None else 0

        if existing_evt is not None:
            replayed_count += 1
            prev_rating = str(existing_evt["rating"] or "again")
            prev_correct = prev_rating in {"good", "easy"}
            if prev_correct:
                correct_count += 1
            results.append(
                {
                    "entry_id": entry_id,
                    "request_id": req_id,
                    "status": "replayed",
                    "correct": prev_correct,
                    "rating": prev_rating,
                    "grading_tier": "idempotent_replay",
                    "idempotent_replay": True,
                }
            )
            continue

        expected_ans = str(entry_dict.get("correct_answer") or "").strip()
        correct = False
        grading_tier = "normalized_text"
        grading_reason = ""
        if ans and expected_ans:
            subject_id = str(entry_dict.get("subject_id") or "").strip()
            if not subject_id:
                kp_id = str(entry_dict.get("knowledge_point_id") or "").strip()
                if "." in kp_id:
                    prefix = kp_id.split(".", 1)[0].strip()
                    if prefix in STEM_SUBJECT_IDS:
                        subject_id = prefix
            verifier_plugin = str(entry_dict.get("verifier_plugin") or "").strip()
            checker = str(entry_dict.get("checker") or entry_dict.get("verifier_checker") or "").strip()
            question_text = str(entry_dict.get("question") or "")

            det_ans = check_answer_detailed(entry_dict, ans, language=language)
            if det_ans is not None and det_ans.correct is not None:
                correct = bool(det_ans.correct)
                grading_tier = "exact_choice" if det_ans.tier == "option_match" else det_ans.tier
                grading_reason = str(det_ans.feedback or "")
            else:
                det = grade_deterministic(
                    expected_ans,
                    ans,
                    question=question_text,
                    language=language,
                    subject_id=subject_id,
                    verifier_plugin=verifier_plugin,
                    checker=checker,
                )
                if det.correct is not None:
                    correct = bool(det.correct)
                    grading_tier = det.tier
                    grading_reason = str(det.feedback or "")
                else:
                    is_chem = _is_chem_context(
                        expected_ans,
                        ans,
                        subject_id=subject_id,
                        verifier_plugin=verifier_plugin,
                        checker=checker,
                        question=question_text,
                    )
                    if is_chem:
                        correct = " ".join(ans.split()) == " ".join(expected_ans.split())
                    else:
                        correct = " ".join(ans.lower().split()) == " ".join(expected_ans.lower().split())
                    grading_tier = "normalized_text"

        rating: Rating = "good" if correct else "again"
        review_res = pstore.review(
            entry_id,
            req_id,
            cur_version,
            rating,
            ans or "[blank_worksheet_unanswered]",
            self_report=True,
            timezone=timezone,
            owner_id=owner_id,
            workspace_id=workspace_id,
            language=language,
        )
        graded_count += 1
        if correct:
            correct_count += 1
        results.append(
            {
                "entry_id": entry_id,
                "request_id": req_id,
                "status": "graded",
                "correct": correct,
                "rating": rating,
                "grading_tier": grading_tier,
                "reason": grading_reason,
                "idempotent_replay": False,
                "next_due_at": (review_res.get("state") or {}).get("due_at"),
                "stability": (review_res.get("state") or {}).get("stability"),
            }
        )

    return {
        "worksheet_id": worksheet_id,
        "total": len(items),
        "graded_count": graded_count,
        "replayed_count": replayed_count,
        "correct_count": correct_count,
        "items": results,
    }


@router.post(
    "/worksheet/grade-return",
    response_model=practice_responses.GradeA4WorksheetReturnEndpointResponse,
    response_model_exclude_unset=True,
)
async def grade_a4_worksheet_return_endpoint(payload: WorksheetGradeReturnRequest):
    """SYN-09: Batch SymPy return-grading for printed A4 Blank Self-Test worksheets with idempotent FSRS-6 write-back."""
    from deeptutor.multi_user.learning_access import assert_learning_material

    _validate_timezone(payload.timezone)
    store = get_sqlite_session_store()
    # R5-BLOCKER-01 + R6-MAJOR-03: Enforce reading-material ACL (including legacy origin_ref fallback)
    # on every target entry_id before grading/mutating FSRS state.
    for it in payload.items:
        existing = await store.get_notebook_entry(int(it.entry_id))
        if existing is not None:
            mat_id = str(existing.get("material_id") or "").strip()
            if not mat_id and str(existing.get("origin_type") or "").strip().lower() in {
                "reading",
                "material",
                "immersive_reading",
            }:
                mat_id = str(existing.get("origin_ref") or "").strip()
            if mat_id:
                try:
                    assert_learning_material(mat_id)
                except PermissionError as exc:
                    raise HTTPException(403, str(exc)) from exc
    owner_id, workspace_id = _practice_scope()
    db_path = Path(store.db_path)
    try:
        return await asyncio.to_thread(
            _grade_and_commit_worksheet_return,
            db_path,
            worksheet_id=payload.worksheet_id.strip(),
            items=[it.model_dump() for it in payload.items],
            timezone=payload.timezone,
            language=payload.language,
            owner_id=owner_id,
            workspace_id=workspace_id,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


_MAX_WORKSHEET_PHOTO_BYTES = 10 * 1024 * 1024


def _is_supported_image_magic(data: bytes) -> bool:
    if len(data) < 12:
        return False
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if data.startswith(b"\xff\xd8\xff"):
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return False


async def _parse_worksheet_photo_bytes(
    image_bytes: bytes,
    *,
    vision_caller: Any | None = None,
) -> dict[str, Any]:
    """R7-LOW-05 / SYN-09: Extract worksheet QR ID (`lws_...`) & handwritten answers from a photo."""
    import json as _json
    import re as _re

    if not image_bytes or len(image_bytes) > _MAX_WORKSHEET_PHOTO_BYTES:
        raise ValueError("Worksheet photo must be non-empty and <= 10 MB.")
    if not _is_supported_image_magic(image_bytes):
        raise ValueError("Unsupported image format; upload a PNG, JPEG, or WebP photo.")

    caller = vision_caller
    if caller is None:
        try:
            from deeptutor.reading.vision_ocr import _default_vision_caller

            caller = _default_vision_caller
        except Exception:
            caller = None

    if caller is None:
        return {
            "status": "vision_not_configured",
            "worksheet_id": "",
            "items": [],
            "lines_text": "",
            "provider_model": "",
        }

    sys_prompt = (
        "You read photographed Lucern A4 Blank Self-Test worksheets. "
        "Extract the worksheet ID near the QR code (pattern `lws_...`) and each handwritten answer "
        "mapped to its printed entry ID (`#42` or `[#Q1] #42`). "
        'Return ONLY JSON: {"worksheet_id": "lws_...", "items": [{"entry_id": 42, "transcribed_answer": "..."}]}.'
    )
    user_prompt = "Transcribe the worksheet ID and every handwritten answer accurately. Preserve math expressions in SymPy/LaTeX form."
    try:
        raw_text, model_name = await caller(image_bytes, sys_prompt, user_prompt)
    except Exception as exc:
        return {
            "status": "vision_unavailable",
            "worksheet_id": "",
            "items": [],
            "lines_text": "",
            "provider_model": "",
            "detail": type(exc).__name__,
        }

    text = str(raw_text or "").strip()
    worksheet_id = ""
    items: list[dict[str, Any]] = []

    m_json = _re.search(r"\{[\s\S]*\}", text)
    if m_json:
        try:
            parsed = _json.loads(m_json.group(0))
            if isinstance(parsed, dict):
                worksheet_id = str(parsed.get("worksheet_id") or "").strip()
                raw_items = parsed.get("items") or []
                if isinstance(raw_items, list):
                    for row in raw_items:
                        if not isinstance(row, dict):
                            continue
                        try:
                            eid = int(row.get("entry_id") or 0)
                        except (TypeError, ValueError):
                            eid = 0
                        ans = str(row.get("transcribed_answer") or row.get("answer") or "").strip()
                        if eid > 0 and ans:
                            items.append({"entry_id": eid, "transcribed_answer": ans})
        except ValueError:
            pass

    if not worksheet_id:
        m_ws = _re.search(r"\b(lws_[A-Za-z0-9_-]{4,64})\b", text)
        if m_ws:
            worksheet_id = m_ws.group(1)

    if not items:
        for line in text.splitlines():
            m_line = _re.match(r"^\s*(?:\[#Q\d+\]\s*)?#?(\d+)\s*[:：=]\s*(.+)$", line)
            if m_line:
                eid = int(m_line.group(1))
                ans = m_line.group(2).strip()
                if eid > 0 and ans:
                    items.append({"entry_id": eid, "transcribed_answer": ans})

    lines_text = "\n".join(f"{it['entry_id']}: {it['transcribed_answer']}" for it in items)
    return {
        "status": "parsed" if (worksheet_id or items) else "no_answers_detected",
        "worksheet_id": worksheet_id,
        "items": items,
        "lines_text": lines_text,
        "provider_model": str(model_name or ""),
    }


@router.post(
    "/worksheet/parse-photo",
    response_model=practice_responses.ParseA4WorksheetPhotoEndpointResponse,
    response_model_exclude_unset=True,
)
async def parse_a4_worksheet_photo_endpoint(file: UploadFile = File(...)):
    """R7-LOW-05 / SYN-09: Upload a photographed A4 worksheet to prefill worksheet ID + handwritten answers."""
    raw = await file.read(_MAX_WORKSHEET_PHOTO_BYTES + 1)
    if len(raw) > _MAX_WORKSHEET_PHOTO_BYTES:
        raise HTTPException(413, "Worksheet photo exceeds 10 MB limit.")
    try:
        return await _parse_worksheet_photo_bytes(raw)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


class IsomorphicVariantRequest(BaseModel):
    variant_id: str = Field(default="", max_length=64)
    misconception_code: str = Field(default="", max_length=64)
    seed: str = Field(default="", max_length=64)
    language: str = Field(default="zh", max_length=16)
    student_answer: str = Field(default="", max_length=1000)


@router.post(
    "/entries/{entry_id}/isomorphic-variant",
    response_model=practice_responses.GenerateOrGradeIsomorphicVariantEndpointResponse,
    response_model_exclude_unset=True,
)
async def generate_or_grade_isomorphic_variant_endpoint(
    entry_id: int, payload: IsomorphicVariantRequest | None = None
):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.isomorphic_variant_service import (
        generate_variant,
        grade_variant,
    )

    await _entry(entry_id)
    req = payload or IsomorphicVariantRequest()
    db = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()
    try:
        if req.student_answer.strip():
            return await asyncio.to_thread(
                grade_variant,
                db,
                entry_id,
                req.variant_id,
                req.student_answer.strip(),
                allowed,
                language=req.language,
            )
        return await generate_variant(
            db,
            entry_id,
            allowed=allowed,
            language=req.language,
            misconception_code=req.misconception_code,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
