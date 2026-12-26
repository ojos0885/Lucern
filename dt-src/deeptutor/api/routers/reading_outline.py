from __future__ import annotations

import asyncio
from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from deeptutor.api.card_access import require_card_material as _assert_material_access
from deeptutor.api.contracts.responses import library as library_responses
from deeptutor.reading.bilinks import (
    query_unified_bilinks,
    stage_note_inline_outline_cards,
    stage_outline_node_to_fsrs_card,
    sync_note_outline_bilinks,
)
from deeptutor.services.session import get_sqlite_session_store

router = APIRouter()


def _db_path() -> Path:
    return Path(get_sqlite_session_store().db_path)


def _get_synced_fts_index(*, allowed_material_ids: set[str] | None = None) -> Any | None:
    """Return an access-scoped ReadingFtsIndex lazily synced with ReadingStore."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.reading import ReadingStore
    from deeptutor.reading.fts_index import ReadingFtsIndex
    from deeptutor.services.path_service import get_path_service

    try:
        effective_allowed = (
            assigned_reading_material_ids()
            if allowed_material_ids is None
            else set(allowed_material_ids)
        )
        r_store = ReadingStore(get_path_service().get_reading_dir())
        fts_idx = ReadingFtsIndex()
        fts_idx.sync_from_reading_store(r_store)
        return fts_idx.scoped(effective_allowed)
    except Exception:
        return None


class SyncOutlineBilinksRequest(BaseModel):
    doc_id: str = Field(..., min_length=1, max_length=120)
    title: str = Field(default="", max_length=240)
    content: str = Field(default="", max_length=120000)


class OutlineNodeToCardRequest(BaseModel):
    heading: str = Field(..., min_length=1, max_length=240)
    summary: str = Field(default="", max_length=2000)
    material_id: str = Field(default="", max_length=160)
    material_title: str = Field(default="", max_length=240)
    locator: int = Field(default=1, ge=1)
    source_doc_id: str = Field(default="", max_length=120)
    language: str = Field(default="zh", max_length=16)


class ExtractNoteOutlineCardsRequest(BaseModel):
    doc_id: str = Field(..., min_length=1, max_length=120)
    doc_title: str = Field(default="", max_length=240)
    content: str = Field(default="", max_length=120000)
    material_id: str = Field(default="", max_length=160)
    language: str = Field(default="zh", max_length=16)


@router.post(
    "/outline/sync-bilinks",
    response_model=library_responses.PostSyncOutlineBilinksResponse,
    response_model_exclude_unset=True,
)
async def post_sync_outline_bilinks(payload: SyncOutlineBilinksRequest):
    """Persist outgoing [[WikiLinks]], [p.X] anchors & RemNote-style :: outline cards for a note."""
    return await asyncio.to_thread(
        sync_note_outline_bilinks,
        _db_path(),
        doc_id=payload.doc_id,
        title=payload.title,
        content=payload.content,
    )


@router.get(
    "/outline/bilinks",
    response_model=library_responses.GetOutlineBilinksResponse,
    response_model_exclude_unset=True,
)
async def get_outline_bilinks(
    doc_id: str = Query(default="", max_length=120),
    doc_title: str = Query(default="", max_length=240),
    material_id: str = Query(default="", max_length=160),
    material_title: str = Query(default="", max_length=240),
    concept_query: str = Query(default="", max_length=200),
    locator: int = Query(default=0, ge=0),
):
    """Unified bi-directional backlinks across Notes <-> PDF Outline/Pages <-> FSRS-6 Cards (0 LLM tokens)."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.notes.doc_store import get_co_writer_storage

    _assert_material_access(material_id)
    allowed_ids = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        storage = None
        content = ""
        resolved_title = doc_title
        try:
            storage = get_co_writer_storage()
            if doc_id and storage.doc_exists(doc_id):
                d = storage.load_document(doc_id)
                content = str(d.content or "")
                if not resolved_title:
                    resolved_title = str(d.title or "")
        except Exception:
            storage = None
        fts_idx = _get_synced_fts_index(allowed_material_ids=allowed_ids)
        return query_unified_bilinks(
            _db_path(),
            doc_id=doc_id,
            doc_title=resolved_title,
            content=content,
            material_id=material_id,
            material_title=material_title,
            concept_query=concept_query,
            locator=locator,
            co_writer_storage=storage,
            allowed_material_ids=allowed_ids,
            fts_index=fts_idx,
        )

    return await asyncio.to_thread(_run)


def _section_evidence(text: str, heading: str, page_titles: frozenset[str] = frozenset()) -> str:
    """Return a complete sentence immediately below one unambiguous heading."""
    title = heading.strip().rstrip(".。")
    if not title or re.fullmatch(
        r"references|bibliography|(?:table of )?contents|目录|参考文献", title, re.I
    ):
        return ""
    anchor = r"\s+".join(re.escape(token) for token in title.split())
    matches = list(re.finditer(rf"^[ \t]*(?:#{{1,6}}[ \t]+)?{anchor}[.。]?[ \t]*$", text, re.M))
    if len(matches) != 1:
        return ""
    start = matches[0].end()
    tail = text[start : start + 900].strip()
    lines = re.split(r"\n[ \t]*\n|\n[ \t]*#{1,6}[ \t]", tail, maxsplit=1)[0]
    # A PDF often omits both Markdown markers and paragraph breaks.
    # Stop at any other bookmark on this page, even for a title-only section.
    body = []
    for line in lines.splitlines():
        if line.strip().rstrip(".。") in page_titles:
            break
        body.append(line)
    paragraph = " ".join(" ".join(body).split())
    end = re.search(r"[。！？]|[.!?](?=\s|$)", paragraph)
    if not end or not 12 <= end.end() <= 360:
        return ""
    sentence = paragraph[: end.end()]
    if (
        sentence.endswith(("?", "？", "..."))
        or re.search(r"^[#>|]|(?:\.\s*){3}|https?://|[<>]|\\(?:begin|end)\b", sentence)
        or sentence.count("$") % 2
        or sum(ch.isalpha() for ch in sentence) < 8
    ):
        return ""
    return sentence


def _verified_outline_quote(payload: OutlineNodeToCardRequest) -> str:
    """Only read the selected, authorized unit if its real outline matches."""
    if payload.summary.strip() or not payload.material_id.strip() or not payload.heading.strip():
        return ""
    from deeptutor.reading import ReadingError, ReadingStore
    from deeptutor.services.path_service import get_path_service

    store = ReadingStore(get_path_service().get_reading_dir())
    try:
        if not store.exists(payload.material_id):
            return ""
        label = payload.heading.strip()
        titles = [
            row.title.strip()
            for row in store.outline(payload.material_id)
            if row.locator == payload.locator
        ]
        if titles.count(label) != 1:
            return ""
        return _section_evidence(
            store.unit_text(payload.material_id, payload.locator),
            label,
            frozenset(title.rstrip(".。") for title in titles if title),
        )
    except (OSError, ReadingError):
        # A missing page must never turn a different page into a reference.
        return ""


@router.post(
    "/outline/node-to-card",
    response_model=library_responses.PostOutlineNodeToCardResponse,
    response_model_exclude_unset=True,
)
async def post_outline_node_to_card(payload: OutlineNodeToCardRequest):
    """RemNote-style 1-click Outline Node -> page-anchored FSRS-6 flashcard in CardInbox (0 LLM tokens)."""
    _assert_material_access(payload.material_id)

    def stage():
        return stage_outline_node_to_fsrs_card(
            _db_path(),
            heading=payload.heading,
            summary=payload.summary,
            verified_quote=_verified_outline_quote(payload),
            material_id=payload.material_id,
            material_title=payload.material_title,
            locator=payload.locator,
            source_doc_id=payload.source_doc_id,
            language=payload.language,
        )

    try:
        return await asyncio.to_thread(stage)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/outline/extract-note-cards",
    response_model=library_responses.PostExtractNoteOutlineCardsResponse,
    response_model_exclude_unset=True,
)
async def post_extract_note_outline_cards(payload: ExtractNoteOutlineCardsRequest):
    """RemNote-style 1-click batch conversion of all `Concept :: Definition` / `>>` outline bullets in a note."""
    _assert_material_access(payload.material_id)
    return await asyncio.to_thread(
        stage_note_inline_outline_cards,
        _db_path(),
        doc_id=payload.doc_id,
        doc_title=payload.doc_title,
        content=payload.content,
        material_id=payload.material_id,
        language=payload.language,
    )


@router.get(
    "/materials/{material_id}/study-chapters",
    response_model=library_responses.GetStudyChaptersResponse,
    response_model_exclude_unset=True,
)
async def get_study_chapters(material_id: str, language: str = Query("zh", max_length=16)):
    from deeptutor.reading import ReadingStore
    from deeptutor.reading.headings import extract_textbook_chapters
    from deeptutor.services.path_service import get_path_service

    _assert_material_access(material_id)
    store = ReadingStore(get_path_service().get_reading_dir())
    if not store.exists(material_id):
        raise HTTPException(404, "Material not found")
    result = await asyncio.to_thread(
        extract_textbook_chapters, store, material_id, language=language
    )
    return {
        "extraction_mode": result["extraction_mode"],
        "chapters": [
            {key: chapter[key] for key in ("node_id", "title", "start_locator", "end_locator")}
            for chapter in result["chapters"]
        ],
    }
