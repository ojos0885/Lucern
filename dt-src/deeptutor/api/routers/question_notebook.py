"""
Question Notebook API — persists quiz questions, bookmarks, and categories.
"""

from __future__ import annotations

import asyncio
import base64 as _b64
from hashlib import sha256 as _sha256
import logging
from typing import Any, Literal
import uuid as _uuid

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field, model_validator

from deeptutor.api.card_access import require_card_material
from deeptutor.api.contracts.responses import practice as practice_responses
from deeptutor.core.assessment import AssessmentResult, AssessmentSource, QuestionOriginType
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.storage import get_attachment_store

logger = logging.getLogger(__name__)

router = APIRouter()
ScoreTrend = Literal["new", "improved", "declined", "unchanged"]

# ── Models ────────────────────────────────────────────────────────


class AnswerImageItem(BaseModel):
    """Persisted reference to one image attached to a learner's answer.

    The bytes live in the AttachmentStore at ``url``; we never round-trip
    base64 back to the client so notebook lookups stay cheap.
    """

    id: str = ""
    url: str = ""
    filename: str = ""
    mime_type: str = ""


class CategoryItem(BaseModel):
    id: int
    name: str
    created_at: float = 0
    entry_count: int = 0


class NotebookEntryItem(BaseModel):
    id: int
    session_id: str = ""
    session_title: str = ""
    origin_type: QuestionOriginType = "conversation"
    origin_ref: str = ""
    turn_id: str = ""
    question_id: str = ""
    question: str
    question_type: str = ""
    options: dict[str, str | dict[str, Any]] = {}
    correct_answer: str = ""
    explanation: str = ""
    difficulty: str = ""
    user_answer: str = ""
    user_answer_images: list[AnswerImageItem] = []
    source: AssessmentSource = "deep_question"
    material_id: str = ""
    material_title: str = ""
    section_id: str = ""
    section_title: str = ""
    score_trend: ScoreTrend = "new"
    assessment_type: str = ""
    result: AssessmentResult | str = ""
    mastery_path_id: str = ""
    knowledge_point_id: str = ""
    kc_label: str = ""
    grade_band: str = ""
    subject_id: str = ""
    module_id: str = ""
    taxonomy_source: str = ""
    attempt_count: int = 1
    hints_used: int = 0
    confidence: float | None = None
    response_time: float | None = None
    quality: float | None = None
    is_correct: bool | None = False
    resolved: bool = False
    bookmarked: bool = False
    followup_session_id: str = ""
    ai_judgment: str = ""
    created_at: float
    updated_at: float
    categories: list[CategoryItem] | None = None
    practice: dict[str, Any] | None = None


class NotebookEntryListResponse(BaseModel):
    items: list[NotebookEntryItem]
    total: int


# ── T11 chain: mistake → source page → conversation message → notes ──
#
# The question row stores snapshots (session_title/material_title) because the
# originals can be renamed or deleted after the answer was recorded. A link
# therefore cannot be built from those snapshots alone: it must be resolved
# against the live session/material stores, so a renamed title still links and
# a deleted original becomes a visible "expired" state instead of a 404.
# One batch request per page keeps the bank from issuing N+1 probes.


class EntryLinkSession(BaseModel):
    status: Literal["ok", "missing"] = "missing"
    session_id: str = ""
    title: str = ""
    turn_id: str = ""
    message_id: int | None = None
    message_status: Literal["ok", "missing", "untracked"] = "untracked"


class EntryLinkMaterial(BaseModel):
    status: Literal["ok", "missing"] = "missing"
    kind: Literal["reading", "book", "other"] = "other"
    material_id: str = ""
    title: str = ""
    section_id: str = ""
    page: int | None = None
    bbox: list[int] | None = None
    workspace_id: str = ""


class EntryLinkNote(BaseModel):
    kind: Literal["annotation", "notebook_record"] = "annotation"
    id: str = ""
    title: str = ""
    excerpt: str = ""
    locator: int | None = None
    notebook_id: str = ""


class EntryLinks(BaseModel):
    entry_id: int
    session: EntryLinkSession = EntryLinkSession()
    material: EntryLinkMaterial = EntryLinkMaterial()
    notes: list[EntryLinkNote] = []


class EntryLinksRequest(BaseModel):
    entry_ids: list[int] = Field(..., min_length=1, max_length=200)


class EntryLinksResponse(BaseModel):
    items: list[EntryLinks]


class EntryUpdateRequest(BaseModel):
    bookmarked: bool | None = None
    followup_session_id: str | None = None
    ai_judgment: str | None = None
    resolved: bool | None = None


class CategoryCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


class CategoryRenameRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


class CategoryAddRequest(BaseModel):
    category_id: int


class BulkCategoryRequest(BaseModel):
    """File (or unfile) many entries at once.

    One round-trip per bulk action keeps the list view consistent: the
    client re-reads once instead of racing N per-entry writes.
    """

    entry_ids: list[int] = Field(..., min_length=1, max_length=500)
    category_id: int
    link: bool = True


class QuestionBankStats(BaseModel):
    total: int = 0
    wrong: int = 0
    unresolved: int = 0
    bookmarked: int = 0
    uncategorized: int = 0


class QuestionBankMaterial(BaseModel):
    source: str
    material_id: str
    material_title: str
    entry_count: int
    unresolved_count: int


class AnswerImageUpload(BaseModel):
    """One image attached to the learner's answer.

    Either ``base64`` (new upload) or ``url`` (re-submit of an already
    persisted image) must be set. ``id`` is preserved when the client
    sends one so the same logical image keeps a stable AttachmentStore
    record across resubmissions.
    """

    id: str = ""
    base64: str = ""
    url: str = ""
    filename: str = "answer.png"
    mime_type: str = "image/png"


class UpsertEntryRequest(BaseModel):
    session_id: str = ""
    origin_type: QuestionOriginType = "conversation"
    origin_ref: str = ""
    turn_id: str = ""
    question_id: str
    question: str
    question_type: str = ""
    options: dict[str, str | dict[str, Any]] | None = None
    correct_answer: str = ""
    explanation: str = ""
    difficulty: str = ""
    user_answer: str = ""
    # Optional: list of images attached as part of the learner's answer.
    # ``None`` means "don't touch any previously-stored images on update";
    # an empty list explicitly clears them.
    user_answer_images: list[AnswerImageUpload] | None = None
    source: AssessmentSource = "deep_question"
    material_id: str = ""
    material_title: str = ""
    section_id: str = ""
    section_title: str = ""
    is_correct: bool | None = False
    assessment_type: str = ""
    result: str = ""
    mastery_path_id: str = ""
    knowledge_point_id: str = ""
    kc_label: str = ""
    grade_band: str = ""
    subject_id: str = ""
    module_id: str = ""
    taxonomy_source: str = ""
    attempt_count: int = 1
    hints_used: int = 0
    confidence: float | None = None
    response_time: float | None = None
    quality: float | None = None

    @model_validator(mode="after")
    def _validate_origin(self) -> "UpsertEntryRequest":
        self.session_id = self.session_id.strip()
        self.origin_ref = self.origin_ref.strip()
        if self.origin_type == "conversation":
            if not self.session_id:
                raise ValueError("conversation entries require session_id")
            if self.origin_ref and self.origin_ref != self.session_id:
                raise ValueError("conversation origin_ref must match session_id")
            self.origin_ref = self.session_id
        elif not self.origin_ref:
            raise ValueError(f"{self.origin_type} entries require origin_ref")
        return self


# ── Entry endpoints ──────────────────────────────────────────────


def _answer_image_owner(
    session_id: str,
    origin_type: str,
    origin_ref: str,
) -> str:
    """Stable AttachmentStore owner for conversation and independent entries."""
    if session_id:
        return session_id
    digest = _sha256(f"{origin_type}:{origin_ref}".encode()).hexdigest()[:24]
    return f"question-notebook-{digest}"


async def _persist_answer_images(
    owner_id: str, images: list[AnswerImageUpload] | None
) -> list[dict[str, str]] | None:
    """Materialise base64 image uploads into the AttachmentStore.

    Returns a list of ``{id, url, filename, mime_type}`` records suitable
    for ``notebook_entries.user_answer_images_json``. ``None`` is returned
    when ``images`` is ``None`` (no change to existing stored images).
    Records whose bytes fail to upload are dropped from the result with
    a warning — losing an image is better than failing the whole upsert.
    """
    if images is None:
        return None

    attachment_store = get_attachment_store()
    records: list[dict[str, str]] = []
    for image in images:
        record_id = (image.id or _uuid.uuid4().hex[:12]).strip()
        filename = (image.filename or "answer.png").strip() or "answer.png"
        mime_type = (image.mime_type or "image/png").strip() or "image/png"
        url = (image.url or "").strip()

        if not url and image.base64:
            try:
                raw_bytes = _b64.b64decode(image.base64, validate=False)
            except Exception as exc:
                logger.warning("answer image %s rejected: invalid base64 (%s)", filename, exc)
                continue
            try:
                url = await attachment_store.put(
                    session_id=owner_id,
                    attachment_id=record_id,
                    filename=filename,
                    data=raw_bytes,
                    mime_type=mime_type,
                )
            except Exception as exc:
                logger.warning("attachment store rejected answer image %s: %s", filename, exc)
                continue

        if not url:
            # No url and no base64 — nothing usable.
            continue
        records.append(
            {
                "id": record_id,
                "url": url,
                "filename": filename,
                "mime_type": mime_type,
            }
        )
    return records


def _entry_material_id(entry: dict[str, Any] | None) -> str:
    if not entry:
        return ""
    mid = str(entry.get("material_id") or "").strip()
    if mid:
        return mid
    if str(entry.get("origin_type") or "").strip().lower() in {
        "reading",
        "material",
        "immersive_reading",
    }:
        return str(entry.get("origin_ref") or "").strip()
    return ""


def _assert_notebook_material_access(material_id: str) -> None:
    require_card_material(material_id)


def _assert_notebook_entry_access(entry: dict[str, Any] | None) -> None:
    mid = _entry_material_id(entry)
    if mid:
        _assert_notebook_material_access(mid)


@router.post(
    "/entries/upsert",
    response_model=practice_responses.UpsertSingleEntryResponse,
    response_model_exclude_unset=True,
)
async def upsert_single_entry(payload: UpsertEntryRequest):
    store = get_sqlite_session_store()
    from deeptutor.services.session.notebook_source import NotebookSourceError, bind_notebook_source

    item = payload.model_dump()
    if "source" not in payload.model_fields_set:
        item.pop("source", None)
    if payload.origin_type == "conversation":
        try:
            item = (await bind_notebook_source(store, payload.session_id, payload.turn_id, [item]))[
                0
            ]
        except NotebookSourceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    existing = await store.find_notebook_entry_by_origin(
        payload.origin_type,
        payload.origin_ref,
        payload.question_id,
        turn_id=payload.turn_id,
    )
    _assert_notebook_entry_access(item)
    if existing is not None:
        _assert_notebook_entry_access(existing)
    if item.get("_paper_fsrs_suppressed"):
        item["suppress_fsrs"] = 1
    else:
        mat_id = str(
            item.get("material_id") or (existing.get("material_id") if existing else "") or ""
        ).strip()
        if mat_id:
            from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

            if not enforce_paper_fsrs_guard(mat_id, source="question_notebook_upsert").allowed:
                item["suppress_fsrs"] = 1
    owner_id = _answer_image_owner(
        payload.session_id,
        payload.origin_type,
        payload.origin_ref,
    )
    images_records = await _persist_answer_images(owner_id, payload.user_answer_images)
    # The store expects ``user_answer_images`` as a plain list of dicts
    # (or absent to mean "leave the stored images alone"). Strip the
    # upload payload version and replace with the persisted records.
    item.pop("user_answer_images", None)
    if images_records is not None:
        item["user_answer_images"] = images_records
    try:
        await store.upsert_notebook_entries(payload.session_id or None, [item])
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    entry = await store.find_notebook_entry_by_origin(
        payload.origin_type,
        payload.origin_ref,
        payload.question_id,
        turn_id=payload.turn_id,
    )
    if entry is None:
        raise HTTPException(status_code=500, detail="Upsert failed")
    if images_records is not None and existing is not None:
        retained = {str(image.get("id") or "") for image in images_records}
        old_owner = _answer_image_owner(
            str(existing.get("session_id") or ""),
            str(existing.get("origin_type") or "conversation"),
            str(existing.get("origin_ref") or ""),
        )
        attachment_store = get_attachment_store()
        for image in existing.get("user_answer_images") or []:
            image_id = str(image.get("id") or "")
            if image_id and image_id not in retained:
                await attachment_store.delete_attachment(old_owner, image_id)
    return entry


async def _course_session_ids(store: Any, course_id: str) -> list[str] | None:
    """Resolve a course to the sessions whose questions belong to it.

    Course membership remains conversation-derived until Question Bank entries
    gain an explicit course association. Independent origins are intentionally
    excluded. Returns ``None`` for no course (do not scope) and ``[]`` for a
    course with no conversations yet — which must scope to nothing rather than
    quietly fall back to the whole library.
    """
    if not course_id:
        return None
    from deeptutor.services.courses import CourseNotFoundError, get_course_service
    from deeptutor.services.session.organization import list_all_sessions_snapshot

    try:
        get_course_service().get(course_id)
    except CourseNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Course not found") from exc

    sessions = await list_all_sessions_snapshot(store)
    return [
        session["session_id"]
        for session in sessions
        if str((session.get("preferences") or {}).get("course_id") or "") == course_id
    ]


@router.get("/entries", response_model=NotebookEntryListResponse)
async def list_entries(
    category_id: int | None = Query(default=None),
    mistakes_only: bool = Query(default=False),
    uncategorized: bool = Query(
        default=False,
        description="Only entries filed under no category — the triage inbox. "
        "Ignored when category_id is set.",
    ),
    bookmarked: bool | None = Query(default=None),
    is_correct: bool | None = Query(default=None),
    course_id: str = Query(default=""),
    source: AssessmentSource | Literal[""] = Query(default=""),
    material_id: str = Query(default="", max_length=500),
    section_id: str = Query(default="", max_length=500),
    assessment_type: str = Query(default="", pattern="^(quiz|focus_check|qualitative|review)?$"),
    result: str = Query(default="", pattern="^(correct|incorrect|partial|ungraded)?$"),
    mastery_path_id: str = Query(default="", max_length=500),
    knowledge_point_id: str = Query(default="", max_length=500),
    grade_band: str = Query(default="", max_length=32),
    subject_id: str = Query(default="", max_length=128),
    module_id: str = Query(default="", max_length=128),
    resolved: bool | None = Query(default=None),
    score_trend: str = Query(default="", pattern="^(new|improved|declined|unchanged)?$"),
    search: str = Query(default="", max_length=200),
    sort: str = Query(default="recent", pattern="^(recent|oldest)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> NotebookEntryListResponse:
    def _u(v: Any) -> Any:
        return v.default if not isinstance(v, (str, bool, int, float, type(None))) and hasattr(v, "default") else v

    category_id = _u(category_id)
    mistakes_only = bool(_u(mistakes_only))
    uncategorized = bool(_u(uncategorized))
    bookmarked = _u(bookmarked)
    is_correct = _u(is_correct)
    course_id = str(_u(course_id) or "")
    source = str(_u(source) or "")
    material_id = str(_u(material_id) or "")
    section_id = str(_u(section_id) or "")
    assessment_type = str(_u(assessment_type) or "")
    result = str(_u(result) or "")
    mastery_path_id = str(_u(mastery_path_id) or "")
    knowledge_point_id = str(_u(knowledge_point_id) or "")
    grade_band = str(_u(grade_band) or "")
    subject_id = str(_u(subject_id) or "")
    module_id = str(_u(module_id) or "")
    resolved = _u(resolved)
    score_trend = str(_u(score_trend) or "")
    search = str(_u(search) or "")
    sort = str(_u(sort) or "recent")
    limit = int(_u(limit))
    offset = int(_u(offset))

    store = get_sqlite_session_store()
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    allowed_ids = assigned_reading_material_ids()
    if material_id.strip() and allowed_ids is not None and material_id.strip() not in allowed_ids:
        raise HTTPException(
            status_code=403,
            detail="This reading material is not assigned to this learning account.",
        )
    session_ids = await _course_session_ids(store, course_id)
    listing = await store.list_notebook_entries(
        session_ids=session_ids,
        category_id=category_id,
        mistakes_only=mistakes_only,
        uncategorized=uncategorized,
        bookmarked=bookmarked,
        is_correct=is_correct,
        source=source,
        material_id=material_id,
        section_id=section_id,
        assessment_type=assessment_type,
        result=result,
        mastery_path_id=mastery_path_id,
        knowledge_point_id=knowledge_point_id,
        grade_band=grade_band,
        subject_id=subject_id,
        module_id=module_id,
        resolved=resolved,
        score_trend=score_trend,
        search=search,
        allowed_material_ids=allowed_ids,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return NotebookEntryListResponse(
        items=[NotebookEntryItem(**item) for item in listing["items"]],
        total=listing["total"],
    )


@router.get(
    "/entries/lookup/by-question",
    response_model=practice_responses.LookupEntryResponse,
    response_model_exclude_unset=True,
)
async def lookup_entry(
    session_id: str = Query(default=""),
    origin_type: QuestionOriginType = Query(default="conversation"),
    origin_ref: str = Query(default=""),
    question_id: str = Query(...),
    turn_id: str | None = Query(default=None),
    missing_ok: bool = Query(
        default=False,
        description="Return 204 No Content instead of 404 when the entry is "
        "absent — used by the quiz viewer to probe not-yet-saved questions "
        "without logging noisy 404s.",
    ),
):
    store = get_sqlite_session_store()
    resolved_ref = origin_ref.strip() or session_id.strip()
    if not resolved_ref:
        raise HTTPException(status_code=400, detail="session_id or origin_ref is required")
    if origin_type == "conversation" and session_id.strip() and resolved_ref != session_id.strip():
        raise HTTPException(
            status_code=400,
            detail="conversation origin_ref must match session_id",
        )
    entry = await store.find_notebook_entry_by_origin(
        origin_type,
        resolved_ref,
        question_id,
        turn_id=turn_id,
    )
    if entry is None:
        if missing_ok:
            return Response(status_code=204)
        raise HTTPException(status_code=404, detail="Entry not found")
    _assert_notebook_entry_access(entry)
    return entry


@router.post("/entries/links", response_model=EntryLinksResponse)
async def resolve_entry_links(payload: EntryLinksRequest) -> EntryLinksResponse:
    """Resolve the mistake → page → message → note chain for a page of rows.

    Titles are deliberately read from the live stores, not from the snapshots
    on the row: a learner can rename a conversation or a material long after
    the question was saved, and a link that keeps the old label looks broken
    even when it still works. Deleted originals become an explicit
    ``status="missing"`` so the card can say "original deleted" instead of
    offering a 404.
    """
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.services.notebook import get_notebook_manager

    store = get_sqlite_session_store()
    allowed_ids = assigned_reading_material_ids()
    entries: list[dict[str, Any]] = []
    for entry_id in dict.fromkeys(payload.entry_ids):
        entry = await store.get_notebook_entry(entry_id)
        if entry is not None:
            mid = _entry_material_id(entry)
            if allowed_ids is not None and mid and mid not in allowed_ids:
                continue
            _assert_notebook_entry_access(entry)
            entries.append(entry)

    reading = ReadingStore()
    catalog = ReadingCatalogStore()
    sessions: dict[str, dict[str, Any] | None] = {}
    turns: dict[str, dict[str, Any] | None] = {}
    materials: dict[str, dict[str, Any]] = {}
    annotations: dict[str, list[Any]] = {}

    async def session_for(session_id: str) -> dict[str, Any] | None:
        if session_id not in sessions:
            sessions[session_id] = await store.get_session(session_id)
        return sessions[session_id]

    async def turn_for(turn_id: str) -> dict[str, Any] | None:
        if turn_id not in turns:
            turns[turn_id] = await store.get_turn(turn_id)
        return turns[turn_id]

    async def reading_material(material_id: str, page: int | None) -> dict[str, Any]:
        if material_id not in materials:
            info: dict[str, Any] = {
                "exists": False,
                "title": "",
                "workspace_id": "",
                "annotations": [],
            }
            try:
                exists = await asyncio.to_thread(reading.exists, material_id)
                if exists:
                    manifest = await asyncio.to_thread(reading.manifest, material_id)
                    info["exists"] = True
                    info["title"] = str(getattr(manifest, "title", "") or "")
                    collections = await asyncio.to_thread(
                        catalog.collections_for_material, material_id
                    )
                    # Prefer the collection that already shows this book; a
                    # collection where the tab is inactive would open on a
                    # different material, which is the wrong page.
                    chosen = ""
                    for row in collections:
                        workspace = await asyncio.to_thread(
                            catalog.get_workspace, row.get("workspace_id", "")
                        )
                        if workspace is not None and workspace.active_material_id == material_id:
                            chosen = workspace.workspace_id
                            break
                    info["workspace_id"] = chosen or (
                        collections[0].get("workspace_id", "") if collections else ""
                    )
                    info["annotations"] = await asyncio.to_thread(reading.annotations, material_id)
            except Exception as exc:  # noqa: BLE001 - a broken store is "missing", not a 500
                logger.warning(
                    "question link: reading material %s unavailable: %s", material_id, exc
                )
            materials[material_id] = info
        return materials[material_id]

    def notebook_notes(session_id: str, material_id: str) -> list[EntryLinkNote]:
        """Notebook records saved from the same conversation/material.

        Notebooks are few and small; a full scan here is bounded by their
        on-disk index and avoids adding a reverse index for a read path that
        runs once per question-bank page.
        """

        def matches_source(
            metadata: dict[str, Any], source_id: str, singular: str, plurals: tuple[str, ...]
        ) -> bool:
            if not source_id:
                return False
            value = metadata.get(singular)
            if isinstance(value, str) and value == source_id:
                return True
            for key in plurals:
                values = metadata.get(key)
                # Capture metadata is JSON. A string/dict is not an ID list,
                # and string coercion or substring matching can link unrelated notes.
                if isinstance(values, list) and any(
                    isinstance(value, str) and value == source_id for value in values
                ):
                    return True
            return False

        notes: list[EntryLinkNote] = []
        try:
            manager = get_notebook_manager()
            for summary in manager.list_notebooks() or []:
                if not isinstance(summary, dict):
                    continue
                notebook_id = str(summary.get("id") or "")
                if not notebook_id:
                    continue
                notebook = manager.get_notebook(notebook_id) or {}
                if not isinstance(notebook, dict) or not isinstance(notebook.get("records"), list):
                    continue
                for record in notebook["records"]:
                    if not isinstance(record, dict):
                        continue
                    metadata = (
                        record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
                    )
                    same_session = matches_source(
                        metadata, session_id, "session_id", ("session_ids",)
                    )
                    same_material = matches_source(
                        metadata,
                        material_id,
                        "material_id",
                        ("material_ids", "reading_material_ids"),
                    )
                    if not (same_session or same_material):
                        continue
                    notes.append(
                        EntryLinkNote(
                            kind="notebook_record",
                            id=str(record.get("id") or ""),
                            title=str(record.get("title") or ""),
                            excerpt=str(record.get("summary") or record.get("user_query") or "")[
                                :200
                            ],
                            notebook_id=notebook_id,
                        )
                    )
                    if len(notes) >= 3:
                        return notes
        except Exception as exc:  # noqa: BLE001 - notes are an add-on, never a failed link
            logger.warning("question link: notebook scan failed: %s", exc)
        return notes

    items: list[EntryLinks] = []
    for entry in entries:
        entry_id = int(entry.get("id") or 0)
        source = str(entry.get("source") or "deep_question")
        session_id = str(entry.get("session_id") or "")
        # Deleting a conversation nulls ``notebook_entries.session_id`` through
        # the FK, but the origin ref keeps the id the question came from. Read
        # it back so a deleted original can say "conversation deleted" instead
        # of the row silently losing its provenance.
        if not session_id and str(entry.get("origin_type") or "") == "conversation":
            session_id = str(entry.get("origin_ref") or "")
        session_title = str(entry.get("session_title") or "")
        turn_id = str(entry.get("turn_id") or "")
        material_id = str(entry.get("material_id") or "")
        section_id = str(entry.get("section_id") or "")
        section_title = str(entry.get("section_title") or "")
        page: int | None = None
        if section_id.isdigit() and int(section_id) > 0:
            page = int(section_id)
        parsed_bbox: list[int] | None = None
        if "[bbox:" in section_title:
            try:
                raw_coords = section_title.split("[bbox:", 1)[1].split("]", 1)[0]
                nums = [int(x.strip()) for x in raw_coords.split(",")]
                if len(nums) == 4:
                    parsed_bbox = nums
            except (ValueError, IndexError):
                parsed_bbox = None

        link_session = EntryLinkSession(session_id=session_id, turn_id=turn_id)
        if session_id:
            live = await session_for(session_id)
            if live is not None and not live.get("deleted_at"):
                link_session.status = "ok"
                link_session.title = str(live.get("title") or session_title)
                if turn_id:
                    turn = await turn_for(turn_id)
                    message_id = (turn or {}).get("assistant_message_id")
                    if isinstance(message_id, int) and message_id > 0:
                        link_session.message_id = message_id
                        link_session.message_status = "ok"
                    else:
                        link_session.message_status = "missing"
                else:
                    link_session.message_status = "untracked"
            else:
                link_session.title = session_title
        else:
            link_session.title = session_title

        link_material = EntryLinkMaterial(
            material_id=material_id,
            section_id=section_id,
            page=page,
            bbox=parsed_bbox,
        )
        notes: list[EntryLinkNote] = []
        if material_id:
            if source == "book":
                book = None
                link_material.kind = "book"
                if book is not None:
                    link_material.status = "ok"
                    link_material.title = str(getattr(book, "title", "") or "")
                else:
                    link_material.title = str(entry.get("material_title") or "")
            else:
                info = await reading_material(material_id, page)
                link_material.kind = "reading"
                if info["exists"]:
                    link_material.status = "ok"
                    link_material.title = info["title"] or str(entry.get("material_title") or "")
                    link_material.workspace_id = info["workspace_id"]
                    for annotation in info["annotations"]:
                        if page is not None and int(getattr(annotation, "locator", 0) or 0) != page:
                            continue
                        notes.append(
                            EntryLinkNote(
                                kind="annotation",
                                id=str(getattr(annotation, "annotation_id", "") or ""),
                                title=str(getattr(annotation, "quote", "") or "批注")[:80],
                                excerpt=str(
                                    getattr(annotation, "note", "")
                                    or getattr(annotation, "quote", "")
                                )[:200],
                                locator=int(getattr(annotation, "locator", 0) or 0),
                            )
                        )
                        if len(notes) >= 5:
                            break
                else:
                    link_material.title = str(entry.get("material_title") or "")

        notes.extend(notebook_notes(session_id, material_id))
        items.append(
            EntryLinks(
                entry_id=entry_id,
                session=link_session,
                material=link_material,
                notes=notes,
            )
        )
    return EntryLinksResponse(items=items)


@router.get("/entries/{entry_id}", response_model=NotebookEntryItem)
async def get_entry(entry_id: int) -> NotebookEntryItem:
    store = get_sqlite_session_store()
    entry = await store.get_notebook_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    _assert_notebook_entry_access(entry)
    return NotebookEntryItem(**entry)


@router.patch(
    "/entries/{entry_id}",
    response_model=practice_responses.UpdateEntryResponse,
    response_model_exclude_unset=True,
)
async def update_entry(entry_id: int, payload: EntryUpdateRequest):
    store = get_sqlite_session_store()
    entry = await store.get_notebook_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    _assert_notebook_entry_access(entry)
    updates = payload.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")
    updated = await store.update_notebook_entry(entry_id, updates)
    if not updated:
        raise HTTPException(status_code=404, detail="Entry not found")
    return {"updated": True, "id": entry_id}


@router.delete(
    "/entries/{entry_id}",
    response_model=practice_responses.DeleteEntryResponse,
    response_model_exclude_unset=True,
)
async def delete_entry(entry_id: int):
    store = get_sqlite_session_store()
    entry = await store.get_notebook_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    _assert_notebook_entry_access(entry)
    deleted = await store.delete_notebook_entry(entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Entry not found")
    owner_id = _answer_image_owner(
        str(entry.get("session_id") or ""),
        str(entry.get("origin_type") or "conversation"),
        str(entry.get("origin_ref") or ""),
    )
    attachment_store = get_attachment_store()
    for image in entry.get("user_answer_images") or []:
        image_id = str(image.get("id") or "")
        if image_id:
            await attachment_store.delete_attachment(owner_id, image_id)
    return {"deleted": True, "id": entry_id}


# ── Entry ↔ Category linking ────────────────────────────────────


@router.post(
    "/entries/categories/bulk",
    response_model=practice_responses.BulkLinkEntriesResponse,
    response_model_exclude_unset=True,
)
async def bulk_link_entries(payload: BulkCategoryRequest):
    store = get_sqlite_session_store()
    for eid in payload.entry_ids:
        entry = await store.get_notebook_entry(eid)
        if entry is not None:
            _assert_notebook_entry_access(entry)
    changed = await store.link_entries_to_category(
        payload.entry_ids, payload.category_id, link=payload.link
    )
    return {
        "changed": changed,
        "requested": len(payload.entry_ids),
        "category_id": payload.category_id,
        "link": payload.link,
    }


@router.post(
    "/entries/{entry_id}/categories",
    response_model=practice_responses.AddEntryToCategoryResponse,
    response_model_exclude_unset=True,
)
async def add_entry_to_category(entry_id: int, payload: CategoryAddRequest):
    store = get_sqlite_session_store()
    entry = await store.get_notebook_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    _assert_notebook_entry_access(entry)
    ok = await store.add_entry_to_category(entry_id, payload.category_id)
    if not ok:
        raise HTTPException(status_code=400, detail="Failed to add to category")
    return {"added": True, "entry_id": entry_id, "category_id": payload.category_id}


@router.delete(
    "/entries/{entry_id}/categories/{category_id}",
    response_model=practice_responses.RemoveEntryFromCategoryResponse,
    response_model_exclude_unset=True,
)
async def remove_entry_from_category(entry_id: int, category_id: int):
    store = get_sqlite_session_store()
    entry = await store.get_notebook_entry(entry_id)
    if entry is None:
        raise HTTPException(404, "Entry not found")
    _assert_notebook_entry_access(entry)
    removed = await store.remove_entry_from_category(entry_id, category_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Link not found")
    return {"removed": True, "entry_id": entry_id, "category_id": category_id}


# ── Overview ─────────────────────────────────────────────────────


@router.get("/stats", response_model=QuestionBankStats)
async def question_bank_stats(
    course_id: str = Query(default=""),
) -> QuestionBankStats:
    """Counts behind the filter chips; also the agent's one-call overview.

    Takes the same course scope as the listing: showing one course's questions
    next to whole-library counts would make the rail lie about how much is there.
    """
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    store = get_sqlite_session_store()
    session_ids = await _course_session_ids(store, course_id)
    allowed_ids = assigned_reading_material_ids()
    return QuestionBankStats(
        **await store.question_bank_stats(
            session_ids,
            allowed_material_ids=sorted(allowed_ids) if allowed_ids is not None else None,
        )
    )


@router.get("/materials", response_model=list[QuestionBankMaterial])
async def list_question_bank_materials(
    course_id: str = Query(default=""),
) -> list[QuestionBankMaterial]:
    """Materials represented in the unified review history."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    store = get_sqlite_session_store()
    allowed_ids = assigned_reading_material_ids()
    session_ids = await _course_session_ids(store, course_id)
    items = await store.list_question_bank_materials(session_ids)
    if allowed_ids is not None:
        items = [
            it
            for it in items
            if not str(it.get("material_id") or "").strip()
            or str(it.get("material_id") or "").strip() in allowed_ids
        ]
    return [QuestionBankMaterial(**item) for item in items]


# ── Category CRUD ────────────────────────────────────────────────


@router.get("/categories", response_model=list[CategoryItem])
async def list_categories(course_id: str = Query(default="")):
    """Categories, with their counts scoped the same way the listing is.

    Without the scope the rail would offer "Address translation 3" inside a
    course holding none of those three.
    """
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    store = get_sqlite_session_store()
    session_ids = await _course_session_ids(store, course_id)
    allowed_ids = assigned_reading_material_ids()
    return await store.list_categories(
        session_ids,
        allowed_material_ids=sorted(allowed_ids) if allowed_ids is not None else None,
    )


@router.post("/categories", response_model=CategoryItem, status_code=201)
async def create_category(payload: CategoryCreateRequest):
    store = get_sqlite_session_store()
    try:
        return await store.create_category(payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.patch(
    "/categories/{category_id}",
    response_model=practice_responses.RenameCategoryResponse,
    response_model_exclude_unset=True,
)
async def rename_category(category_id: int, payload: CategoryRenameRequest):
    store = get_sqlite_session_store()
    try:
        updated = await store.rename_category(category_id, payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="Category not found")
    return {"updated": True, "id": category_id, "name": payload.name}


@router.delete(
    "/categories/{category_id}",
    response_model=practice_responses.DeleteCategoryResponse,
    response_model_exclude_unset=True,
)
async def delete_category(category_id: int):
    store = get_sqlite_session_store()
    deleted = await store.delete_category(category_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Category not found")
    return {"deleted": True, "id": category_id}


# ── Batch W3: 3-Dim Mistake Triage, Mistakes Index & Teacher Taste Feedback ──


class MistakeTriageUpsertRequest(BaseModel):
    reason_dim: Literal[
        "formula_theorem_gap",
        "reasoning_derail_step_k",
        "calculation_slip",
    ]
    derail_step_k: int | None = Field(default=None, ge=1, le=20)
    note_short: str = Field(default="", max_length=240)
    artifact_id: str = Field(default="", max_length=160)
    chapter_key: str = Field(default="", max_length=240)
    anchor_id: str = Field(default="", max_length=160)


class TasteFeedbackUpsertRequest(BaseModel):
    entry_id: int | None = Field(default=None, ge=1)
    question_id: str = Field(default="", max_length=160)
    question_text: str = Field(default="", max_length=4000)
    subject_id: str = Field(default="", max_length=128)
    kc_id: str = Field(default="", max_length=160)
    verdict: Literal["gem", "awkward"]
    reason_code: str = Field(default="", max_length=64)


@router.post(
    "/entries/{entry_id}/triage",
    response_model=practice_responses.MistakeTriageUpsertResponse,
    operation_id="upsert_notebook_entry_triage",
    openapi_extra={"x-contract-surface": "browser"},
)
async def upsert_notebook_entry_triage(
    entry_id: int,
    payload: MistakeTriageUpsertRequest,
) -> practice_responses.MistakeTriageUpsertResponse:
    """Tag a mistake entry with a 3-dim reason and compile Track A Wiki pages."""
    store = get_sqlite_session_store()
    entry = await store.get_notebook_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    _assert_notebook_entry_access(entry)

    import sqlite3

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.mistake_triage import upsert_mistake_triage_tag
    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.wiki.schema import default_wiki_db_path

    allowed_ids = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        db_path = default_wiki_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
            res = upsert_mistake_triage_tag(
                conn,
                entry_id=entry_id,
                reason_dim=payload.reason_dim,
                derail_step_k=payload.derail_step_k,
                note_short=payload.note_short,
                artifact_id=payload.artifact_id,
                chapter_key=payload.chapter_key,
                anchor_id=payload.anchor_id,
                allowed_material_ids=allowed_ids,
            )
            conn.commit()
            return res

    try:
        result = await asyncio.to_thread(_run)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return practice_responses.MistakeTriageUpsertResponse(**result)


@router.get(
    "/mistakes/index",
    response_model=practice_responses.MistakesIndexResponse,
    operation_id="get_notebook_mistakes_index",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_notebook_mistakes_index(
    subject_id: str = Query(default="", max_length=128),
    material_id: str = Query(default="", max_length=160),
    chapter_key: str = Query(default="", max_length=240),
    reason_dim: Literal[
        "",
        "formula_theorem_gap",
        "reasoning_derail_step_k",
        "calculation_slip",
    ] = Query(default=""),
    high_confidence_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=200),
) -> practice_responses.MistakesIndexResponse:
    """List chapter-tree & 3-dim mistake archive with Fail-Closed material ACL."""
    import sqlite3

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.mistake_triage import list_mistakes_index
    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.wiki.schema import default_wiki_db_path

    allowed_ids = assigned_reading_material_ids()
    clean_mid = material_id.strip()
    if clean_mid and allowed_ids is not None and clean_mid not in allowed_ids:
        raise HTTPException(
            status_code=403,
            detail="This reading material is not assigned to this learning account.",
        )

    def _run() -> dict[str, Any]:
        db_path = default_wiki_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
            return list_mistakes_index(
                conn,
                subject_id=subject_id,
                material_id=clean_mid,
                chapter_key=chapter_key,
                reason_dim=reason_dim,
                high_confidence_only=high_confidence_only,
                limit=limit,
                allowed_material_ids=allowed_ids,
            )

    try:
        result = await asyncio.to_thread(_run)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return practice_responses.MistakesIndexResponse(**result)


@router.put(
    "/taste-feedback",
    response_model=practice_responses.TasteFeedbackUpsertResponse,
    operation_id="upsert_question_taste_feedback",
    openapi_extra={"x-contract-surface": "browser"},
)
async def upsert_question_taste_feedback(
    payload: TasteFeedbackUpsertRequest,
) -> practice_responses.TasteFeedbackUpsertResponse:
    """Record local-only teacher taste verdict (0 outbound network calls)."""
    resolved_subject_id = payload.subject_id.strip()
    resolved_kc_id = payload.kc_id.strip()
    resolved_question_id = payload.question_id.strip()
    resolved_question_text = payload.question_text

    if payload.entry_id is not None:
        store = get_sqlite_session_store()
        entry = await store.get_notebook_entry(payload.entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Entry not found")
        _assert_notebook_entry_access(entry)
        resolved_subject_id = resolved_subject_id or str(entry.get("subject_id") or "").strip()
        resolved_kc_id = resolved_kc_id or str(entry.get("knowledge_point_id") or "").strip()
        resolved_question_id = resolved_question_id or str(entry.get("question_id") or "").strip()
        if not resolved_question_id and not resolved_question_text:
            resolved_question_text = str(entry.get("question") or "")

    import sqlite3

    from deeptutor.services.practice.taste_feedback import upsert_taste_feedback
    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.wiki.schema import default_wiki_db_path

    def _run() -> dict[str, Any]:
        db_path = default_wiki_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
            res = upsert_taste_feedback(
                conn,
                verdict=payload.verdict,
                reason_code=payload.reason_code,
                entry_id=payload.entry_id,
                question_id=resolved_question_id,
                question_text=resolved_question_text,
                subject_id=resolved_subject_id,
                kc_id=resolved_kc_id,
            )
            conn.commit()
            return res

    try:
        result = await asyncio.to_thread(_run)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return practice_responses.TasteFeedbackUpsertResponse(**result)


@router.get(
    "/taste-feedback/export",
    response_model=practice_responses.TasteFeedbackExportResponse,
    operation_id="export_question_taste_feedback",
    openapi_extra={"x-contract-surface": "browser"},
)
async def export_question_taste_feedback(
    verdict: Literal["", "gem", "awkward"] = Query(default=""),
    subject_id: str = Query(default="", max_length=128),
) -> practice_responses.TasteFeedbackExportResponse:
    """Export strictly allowlisted PII-free taste feedback JSONL for user-initiated download."""
    import sqlite3

    from deeptutor.services.practice.taste_feedback import export_anonymized_taste_jsonl
    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.wiki.schema import default_wiki_db_path

    def _run() -> dict[str, Any]:
        db_path = default_wiki_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
            return export_anonymized_taste_jsonl(
                conn,
                verdict=verdict,
                subject_id=subject_id,
            )

    try:
        result = await asyncio.to_thread(_run)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return practice_responses.TasteFeedbackExportResponse(**result)
