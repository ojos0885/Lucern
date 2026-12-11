"""Import-quality spot-check API (task T10).

A thin adapter over :mod:`deeptutor.quality.review`: it authorises the KB,
resolves the workspace paths, and maps review errors to status codes. The
review rules, the ordered sample and the JSONL log all live in the service, so
``tools/dt-quality-review.py`` (which runs without HTTP) produces the exact
same verdicts and summaries as the UI.

Original-page pixels are *not* served here: the reader already has
``GET /api/knowledge-bases/{kb}/source-page``, which renders from the KB's own
raw copy and answers with an immutable hash check. Duplicating it would create
a second, drifting way to show a page.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import workspace as workspace_responses
from deeptutor.multi_user.knowledge_access import resolve_kb
from deeptutor.multi_user.paths import get_current_path_service
from deeptutor.quality.review import (
    ISSUE_TYPES,
    VERDICTS,
    QualityReviewError,
    append_record,
    page_catalog,
    page_detail,
    read_records,
    reparse_plan,
    review_root,
    sample_pages,
    summary,
)

logger = logging.getLogger(__name__)

router = APIRouter()


def _kb_dir(kb_name: str) -> Path:
    """Directory of a KB the caller may read (raises 404 when it may not)."""
    resource = resolve_kb(kb_name)
    return (Path(resource.base_dir) / resource.name).resolve()


def _kb_slug(kb_name: str) -> str:
    """The KB's physical name, for the review log's directory.

    A request may address the same KB as ``MIT微积分-Strang`` or as the
    workspace-qualified ``account-kb-MIT微积分-Strang``. Keying the log by the
    *requested* string would split one KB's verdicts across two directories
    that never add up, so both spellings resolve to the same folder.
    """
    return resolve_kb(kb_name).name


def _source_path(kb_dir: Path, source_path: str) -> str:
    """Reject a path that is not inside this KB's ``raw/``.

    The parser reads ``raw/`` only, so a review of any other file would claim
    to describe text that was never indexed. ``..`` and absolute paths are
    refused rather than normalised.
    """
    raw = kb_dir / "raw"
    candidate = (raw / source_path).resolve()
    if not candidate.is_relative_to(raw.resolve()):
        raise HTTPException(status_code=400, detail="source_path 必须位于该知识库的 raw/ 内")
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail=f"{source_path} 不在该知识库中")
    return source_path


def _paths() -> tuple[Path, Path]:
    paths = get_current_path_service()
    return paths.get_parse_cache_root(), review_root(paths)


def _page_count(kb_dir: Path, source_path: str, parse_cache_root: Path) -> int:
    catalog = page_catalog(kb_dir, source_path, parse_cache_root=parse_cache_root)
    return int(catalog["page_count"])


class IssueIn(BaseModel):
    type: str = Field(..., description="formula_lost / table_broken / caption_missing / page_offset / other")
    note: str = ""
    severity: str = "medium"


class RecordIn(BaseModel):
    source_path: str = Field(..., min_length=1)
    page: int = Field(..., ge=1)
    verdict: str
    issues: list[IssueIn] = Field(default_factory=list)
    rule_flags: list[dict[str, Any]] = Field(default_factory=list)
    reviewer: str = ""
    note: str = ""
    parser_signature: str = ""
    source_digest: str = ""


@router.get(
    "/knowledge-bases/{kb_name}/pages",
    response_model=workspace_responses.QualityPagesResponse,
    response_model_exclude_unset=True,
)
async def quality_pages(kb_name: str, source_path: str = Query(..., min_length=1)):
    """Every page's size, block mix and rule candidates (no page text)."""
    kb_dir = _kb_dir(kb_name)
    source = _source_path(kb_dir, source_path)
    parse_cache_root, _ = _paths()
    try:
        return await asyncio.to_thread(page_catalog, kb_dir, source, parse_cache_root=parse_cache_root)
    except QualityReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get(
    "/knowledge-bases/{kb_name}/pages/{page}",
    response_model=workspace_responses.QualityPageResponse,
    response_model_exclude_unset=True,
)
async def quality_page(
    kb_name: str,
    page: int,
    source_path: str = Query(..., min_length=1),
):
    """One page's rebuilt text plus rule candidates — the slider's payload."""
    kb_dir = _kb_dir(kb_name)
    source = _source_path(kb_dir, source_path)
    parse_cache_root, _ = _paths()
    try:
        return await asyncio.to_thread(
            page_detail, kb_dir, source, page, parse_cache_root=parse_cache_root
        )
    except QualityReviewError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/knowledge-bases/{kb_name}/sample",
    response_model=workspace_responses.QualitySampleResponse,
    response_model_exclude_unset=True,
)
async def quality_sample(
    kb_name: str,
    source_path: str = Query(..., min_length=1),
    count: int = Query(5, ge=1, le=50),
    pages: str = Query("", description="逗号分隔的指定页，如 23,57"),
    seed: str = Query("", description="抽样种子；空则用当天日期"),
):
    """Reviewer pages plus a seeded random sample of readable pages."""
    kb_dir = _kb_dir(kb_name)
    source = _source_path(kb_dir, source_path)
    parse_cache_root, _ = _paths()
    requested = [part for part in pages.replace("，", ",").split(",") if part.strip()]
    try:
        return await asyncio.to_thread(
            sample_pages,
            kb_dir,
            source,
            parse_cache_root=parse_cache_root,
            count=count,
            pages=requested,
            seed=seed or None,
        )
    except QualityReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post(
    "/knowledge-bases/{kb_name}/records",
    response_model=workspace_responses.QualityRecordResponse,
    response_model_exclude_unset=True,
)
async def quality_record(kb_name: str, payload: RecordIn):
    """Append one page verdict. Append-only: a re-review supersedes by order."""
    kb_dir = _kb_dir(kb_name)
    slug = _kb_slug(kb_name)
    source = _source_path(kb_dir, payload.source_path)
    parse_cache_root, root = _paths()
    page_count = await asyncio.to_thread(_page_count, kb_dir, source, parse_cache_root)
    if payload.page > page_count:
        raise HTTPException(status_code=422, detail=f"第 {payload.page} 页超出范围（1–{page_count}）")
    try:
        stored = await asyncio.to_thread(
            append_record,
            root,
            slug,
            {
                **payload.model_dump(),
                "source_path": source,
            },
        )
    except QualityReviewError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    reviewed = await asyncio.to_thread(
        summary, root, slug, source_path=source, page_count=page_count
    )
    return {**stored, "summary": reviewed}


@router.get(
    "/knowledge-bases/{kb_name}/records",
    response_model=workspace_responses.QualityRecordsResponse,
    response_model_exclude_unset=True,
)
async def quality_records(
    kb_name: str,
    date: str = Query("", description="YYYY-MM-DD；空则读取全部"),
    source_path: str = Query(""),
):
    kb_dir = _kb_dir(kb_name)
    slug = _kb_slug(kb_name)
    source = _source_path(kb_dir, source_path) if source_path else None
    _, root = _paths()
    rows = await asyncio.to_thread(
        read_records, root, slug, day=date or None, source_path=source
    )
    return {"kb": slug, "rows": rows, "total": len(rows)}


@router.get(
    "/knowledge-bases/{kb_name}/summary",
    response_model=workspace_responses.QualitySummaryResponse,
    response_model_exclude_unset=True,
)
async def quality_summary(
    kb_name: str,
    date: str = Query("", description="YYYY-MM-DD；空则汇总全部"),
    source_path: str = Query(""),
):
    """Problem rate + distribution over confirmed verdicts."""
    kb_dir = _kb_dir(kb_name)
    slug = _kb_slug(kb_name)
    source = _source_path(kb_dir, source_path) if source_path else None
    parse_cache_root, root = _paths()
    page_count = None
    if source:
        page_count = await asyncio.to_thread(_page_count, kb_dir, source, parse_cache_root)
    return await asyncio.to_thread(
        summary, root, slug, day=date or None, source_path=source, page_count=page_count
    )


@router.get(
    "/knowledge-bases/{kb_name}/reparse-plan",
    response_model=workspace_responses.QualityReparsePlanResponse,
    response_model_exclude_unset=True,
)
def quality_reparse_plan(kb_name: str):
    """What "re-parse this page" can honestly offer today (see service docstring)."""
    _kb_dir(kb_name)  # authorise before describing an action
    return reparse_plan()


@router.get("/types")
def quality_types() -> dict[str, Any]:
    """The vocabulary the reviewer UI renders; kept in one place server-side."""
    return {"issue_types": list(ISSUE_TYPES), "verdicts": list(VERDICTS)}
