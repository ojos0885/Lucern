"""Lazy-loaded Personal Learning Wiki REST router (``/api/wiki``).

All heavy service and database imports live inside route handlers/helpers so
``deferrable_lifespan(router)`` remains True and desktop cold-start avoids loading
numpy/torch/pdfium2/jsonschema.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, is_dataclass
import urllib.parse
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status

from deeptutor.api.contracts.responses import wiki as wiki_responses

router = APIRouter()


def _scope() -> tuple[str, str]:
    from deeptutor.services.cognition.identity import scope_keys

    return scope_keys(None, None)


def _wiki_root():
    from deeptutor.services.path_service import get_path_service

    return get_path_service().get_wiki_dir()


def _allowed_material_ids() -> set[str] | None:
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    return assigned_reading_material_ids()


def _enforce_material_acl(material_id: str | None) -> None:
    mid = str(material_id or "").strip()
    if not mid:
        return
    from deeptutor.multi_user.learning_access import assert_learning_material

    try:
        assert_learning_material(mid)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


def _decode_and_validate_page_key(raw_page_key: str) -> Any:
    from deeptutor.services.wiki.paths import validate_page_key

    decoded = urllib.parse.unquote(raw_page_key or "").strip()
    if decoded.endswith(".md"):
        decoded = decoded[:-3]
    try:
        return validate_page_key(decoded)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


def _enforce_parsed_page_acl(
    parsed: Any,
    conn: Any = None,
    user_id: str = "",
    workspace_id: str = "",
) -> None:
    allowed_ids = _allowed_material_ids()
    if allowed_ids is None:
        return
    mid = str(getattr(parsed, "material_id", "") or "").strip()
    if mid:
        _enforce_material_acl(mid)
        return
    page_kind = str(getattr(parsed, "page_kind", "") or "")
    if page_kind in {"book_root", "book_section"}:
        resolved_mid = ""
        if conn is not None:
            row = conn.execute(
                "SELECT material_id FROM wiki_pages WHERE user_id=? AND workspace_id=? AND page_key=?",
                (user_id, workspace_id, parsed.page_key),
            ).fetchone()
            if row and row[0]:
                resolved_mid = str(row[0])
        if resolved_mid:
            _enforce_material_acl(resolved_mid)
            return
        from deeptutor.services.wiki.paths import book_folder_slug

        mid8 = str(getattr(parsed, "material_id_8", "") or "").strip()
        if not mid8 or not any(
            book_folder_slug("", m).endswith(f"_{mid8}") for m in allowed_ids
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This reading material is not assigned to this learning account.",
            )


def _assert_obsidian_access(vault_path: str | None = None) -> str | None:
    from deeptutor.api.routers.practice.ecosystem_routes import _assert_local_ecosystem_admin

    _assert_local_ecosystem_admin()
    if vault_path is None:
        return None
    raw = str(vault_path or "").strip()
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="vault_path is required.",
        )
    from deeptutor.services.rag.linked_kb import LINK_ROOTS_ENV, assert_path_allowed

    try:
        resolved = assert_path_allowed(raw)
        return str(resolved)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        if "outside" in msg.lower() or LINK_ROOTS_ENV in msg:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=msg) from exc
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg) from exc


def _to_dict(value: Any) -> dict[str, Any]:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, dict):
        return dict(value)
    return dict(vars(value))


def _normalize_anchor_dict(anchor: dict[str, Any]) -> dict[str, Any]:
    out = dict(anchor)
    ws = str(out.get("content_workspace_id") or "").strip()
    out["content_workspace_id"] = "" if ws in {"", "default"} else ws
    if "pdf_sha256" in out and not out.get("sha256"):
        out["sha256"] = str(out.get("pdf_sha256") or "")
    if out.get("bbox_norm") is None and all(
        out.get(k) is not None for k in ("bbox_x0", "bbox_y0", "bbox_x1", "bbox_y1")
    ):
        out["bbox_norm"] = [
            round(float(out["bbox_x0"]), 6),
            round(float(out["bbox_y0"]), 6),
            round(float(out["bbox_x1"]), 6),
            round(float(out["bbox_y1"]), 6),
        ]
    quote = str(out.get("fallback_quote") or "")
    if len(quote) > 200:
        out["fallback_quote"] = quote[:200]
    return out


def _normalize_page_detail(detail: dict[str, Any], *, allowed_ids: set[str] | None) -> dict[str, Any]:
    out = dict(detail)
    page_key = str(out.get("page_key") or "")
    if "page_meta" not in out or not isinstance(out["page_meta"], dict):
        out["page_meta"] = {
            "page_key": page_key,
            "page_kind": str(out.get("page_kind") or ""),
            "title": str(out.get("title") or page_key),
            "subject_id": str(out.get("subject_id") or ""),
            "atlas_kc_id": str(out.get("atlas_kc_id") or ""),
            "material_id": str(out.get("material_id") or ""),
            "section_key": str(out.get("section_key") or ""),
            "rel_path": str(out.get("rel_path") or ""),
            "compiled_rev": int(out.get("compiled_rev") or 0),
            "compiled_hash": str(out.get("compiled_hash") or ""),
            "user_section_hash": str(out.get("user_section_hash") or ""),
            "lint_status": str(out.get("lint_status") or "clean"),
            "is_dirty": bool(out.get("is_dirty", False)),
            "aliases": list(out.get("aliases") or []),
            "tags": list(out.get("tags") or []),
            "last_compiled_at": out.get("last_compiled_at"),
            "updated_at": out.get("updated_at"),
        }
    page_key = str(out["page_meta"].get("page_key") or page_key)
    revs = list(out.get("recent_revisions") or out.get("revisions") or [])
    norm_revs: list[dict[str, Any]] = []
    for rev in revs:
        r = dict(rev)
        r.setdefault("page_key", page_key)
        r["safety_checked"] = bool(r.get("safety_checked", True))
        norm_revs.append(r)
    out["recent_revisions"] = norm_revs
    pending = list(out.get("pending_revisions") or [])
    norm_pending: list[dict[str, Any]] = []
    for rev in pending:
        r = dict(rev)
        r.setdefault("page_key", page_key)
        r["safety_checked"] = bool(r.get("safety_checked", True))
        norm_pending.append(r)
    out["pending_revisions"] = norm_pending

    raw_blocks = list(out.get("blocks") or [])
    norm_blocks: list[dict[str, Any]] = []
    for idx, blk in enumerate(raw_blocks, start=1):
        b = dict(blk)
        bid = str(b.get("block_id") or b.get("id") or f"block_{idx}")
        b["block_id"] = bid
        b.setdefault("id", bid)
        norm_blocks.append(b)
    out["blocks"] = norm_blocks

    raw_anchors = list(out.get("anchors") or [])
    filtered_anchors: list[dict[str, Any]] = []
    for anchor in raw_anchors:
        item = _normalize_anchor_dict(_to_dict(anchor))
        amid = str(item.get("material_id") or "").strip()
        if allowed_ids is not None and amid and amid not in allowed_ids:
            continue
        filtered_anchors.append(item)
    out["anchors"] = filtered_anchors
    return out


def _map_service_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if exc.__class__.__name__ == "WikiHashConflictError":
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, (FileNotFoundError, KeyError)):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Wiki service could not complete the request.",
    )


# ── Tree & Page Endpoints ─────────────────────────────────────────────────────
# NOTE: Specific suffix routes (/compile, /user-section) MUST be registered BEFORE
# GET /pages/{page_key:path} so Starlette's greedy :path matcher never swallows them.


@router.get(
    "/tree",
    response_model=wiki_responses.WikiTreeResponse,
    operation_id="get_wiki_tree",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_wiki_tree_endpoint(
    kc: str | None = Query(default=None, max_length=160),
    subject_id: str | None = Query(default=None, max_length=80),
) -> dict[str, Any]:
    """Return the closed personal wiki navigation tree (Fail-Closed on material ACLs)."""
    from deeptutor.services.wiki.compiler import get_wiki_tree
    from deeptutor.services.wiki.schema import open_wiki_db

    user_id, workspace_id = _scope()
    allowed_ids = _allowed_material_ids()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            result = _to_dict(
                get_wiki_tree(
                    conn,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    allowed_material_ids=allowed_ids,
                    filter_kc_id=kc,
                    subject_id=subject_id,
                )
            )
        norm_subjects: list[dict[str, Any]] = []
        for sub in result.get("subjects") or []:
            s = dict(sub)
            sid = str(s.get("subject_id") or "")
            if not s.get("title"):
                s["title"] = str(s.get("name_zh") or s.get("name_en") or sid)
            pages = []
            for pg in s.get("pages") or []:
                p = dict(pg)
                p.setdefault("page_kind", "subject_kc")
                p.setdefault("subject_id", sid)
                pages.append(p)
            s["pages"] = pages
            s.setdefault("kc_count", len(pages))
            s.setdefault("compiled_count", sum(1 for p in pages if int(p.get("compiled_rev") or 0) > 0))
            s.setdefault("stale_count", sum(1 for p in pages if p.get("is_dirty")))
            norm_subjects.append(s)
        result["subjects"] = norm_subjects

        raw_books = list(result.get("books") or [])
        norm_books: list[dict[str, Any]] = []
        for book in raw_books:
            b = dict(book)
            if allowed_ids is not None and str(b.get("material_id") or "") not in allowed_ids:
                continue
            if not b.get("book_root_key") and b.get("book_page_key"):
                b["book_root_key"] = str(b["book_page_key"])
            secs = []
            for sec in b.get("sections") or []:
                sc = dict(sec)
                sc.setdefault("page_kind", "book_section")
                sc.setdefault("material_id", str(b.get("material_id") or ""))
                secs.append(sc)
            b["sections"] = secs
            if "section_count" not in b:
                b["section_count"] = len(secs)
            norm_books.append(b)
        result["books"] = norm_books

        special_kind_map = {"index": "index", "errors/index": "errors_index", "log": "log"}
        norm_special = []
        for sp in result.get("special_pages") or []:
            sp_d = dict(sp)
            sp_d.setdefault("page_kind", special_kind_map.get(str(sp_d.get("page_key") or ""), "index"))
            norm_special.append(sp_d)
        result["special_pages"] = norm_special
        return result

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


@router.post(
    "/pages/{page_key:path}/compile",
    response_model=wiki_responses.WikiCompileResponse,
    operation_id="compile_wiki_page",
    openapi_extra={"x-contract-surface": "browser"},
)
async def compile_wiki_page_endpoint(
    page_key: str,
    payload: wiki_responses.WikiCompileRequest | None = None,
) -> dict[str, Any]:
    """Run Track A deterministic compile or schedule Track B LLM refine for one wiki page."""
    from deeptutor.services.wiki.compiler import (
        compile_page_deterministic,
        schedule_llm_refine,
    )
    from deeptutor.services.wiki.schema import open_wiki_db

    parsed = _decode_and_validate_page_key(page_key)
    req = payload or wiki_responses.WikiCompileRequest()
    user_id, workspace_id = _scope()
    wiki_root = _wiki_root()
    allowed_ids = _allowed_material_ids()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            _enforce_parsed_page_acl(parsed, conn, user_id, workspace_id)
            if req.mode == "llm_refine":
                res = _to_dict(
                    schedule_llm_refine(
                        conn,
                        parsed.page_key,
                        user_id=user_id,
                        workspace_id=workspace_id,
                        wiki_root=wiki_root,
                    )
                )
                return {
                    "page_key": parsed.page_key,
                    "mode": "llm_refine",
                    "status": str(res.get("status") or "queued"),
                    "compiled_rev": int(res.get("compiled_rev") or 0),
                    "compiled_hash": str(res.get("compiled_hash") or ""),
                    "revision_id": str(res.get("revision_id") or ""),
                    "job_id": str(res.get("job_id") or ""),
                    "message": str(res.get("reason") or res.get("message") or ""),
                }
            detail = _to_dict(
                compile_page_deterministic(
                    conn,
                    parsed.page_key,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    wiki_root=wiki_root,
                    allowed_material_ids=allowed_ids,
                )
            )
            revs = list(detail.get("revisions") or [])
            rev_id = str(revs[0].get("revision_id") or "") if revs else ""
            return {
                "page_key": parsed.page_key,
                "mode": "deterministic",
                "status": "applied",
                "compiled_rev": int(detail.get("compiled_rev") or 0),
                "compiled_hash": str(detail.get("compiled_hash") or ""),
                "revision_id": rev_id,
                "job_id": "",
                "message": "",
            }

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


@router.put(
    "/pages/{page_key:path}/user-section",
    response_model=wiki_responses.WikiUserSectionUpdateResponse,
    operation_id="update_wiki_user_section",
    openapi_extra={"x-contract-surface": "browser"},
)
async def update_wiki_user_section_endpoint(
    page_key: str,
    payload: wiki_responses.WikiUserSectionUpdateRequest,
) -> dict[str, Any]:
    """Update only the user-owned fence section with optimistic expected_user_hash lock (409 on conflict)."""
    from deeptutor.services.wiki.compiler import edit_user_section
    from deeptutor.services.wiki.schema import open_wiki_db

    parsed = _decode_and_validate_page_key(page_key)
    user_id, workspace_id = _scope()
    wiki_root = _wiki_root()
    allowed_ids = _allowed_material_ids()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            _enforce_parsed_page_acl(parsed, conn, user_id, workspace_id)
            res = _to_dict(
                edit_user_section(
                    conn,
                    parsed.page_key,
                    markdown=payload.markdown,
                    expected_user_hash=payload.expected_user_hash,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    wiki_root=wiki_root,
                    allowed_material_ids=allowed_ids,
                )
            )
        revs = list(res.get("revisions") or [])
        rev_id = str(res.get("revision_id") or (revs[0].get("revision_id") if revs else "") or "")
        return {
            "page_key": parsed.page_key,
            "user_section_md": str(res.get("user_section_md") or ""),
            "user_section_hash": str(res.get("user_section_hash") or ""),
            "revision_id": rev_id,
            "updated_at": float(res.get("updated_at") or 0.0),
        }

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


# ── Zero-Key Web-AI Relay Endpoints (MUST precede /pages/{page_key:path}) ────


@router.post(
    "/web-ai-relay/prompt",
    response_model=wiki_responses.WikiWebAiRelayPromptResponse,
    operation_id="build_wiki_web_ai_relay_prompt",
    openapi_extra={"x-contract-surface": "browser"},
)
async def build_wiki_web_ai_relay_prompt_endpoint(
    payload: wiki_responses.WikiWebAiRelayPromptRequest,
) -> dict[str, Any]:
    """Build a zero-key Web-AI relay prompt (Fail-Closed on material and entry ACLs)."""
    import sqlite3

    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.wiki.schema import default_wiki_db_path
    from deeptutor.services.wiki.web_ai_relay import (
        build_web_ai_relay_prompt,
        load_notebook_entry_for_relay,
    )

    if payload.material_id:
        _enforce_material_acl(payload.material_id)

    def _run() -> dict[str, Any]:
        kc_id = payload.kc_id.strip()
        material_id = payload.material_id.strip()
        locator = payload.locator
        question = payload.question
        user_answer = payload.user_answer

        if payload.entry_id is not None:
            with open_sqlite(
                default_wiki_db_path(),
                timeout=15.0,
                row_factory=sqlite3.Row,
            ) as conn:
                entry = load_notebook_entry_for_relay(conn, payload.entry_id)
            entry_mid = str(entry.get("resolved_material_id") or "").strip()
            if entry_mid:
                _enforce_material_acl(entry_mid)
            if not material_id:
                material_id = entry_mid
            if not kc_id:
                kc_id = str(entry.get("knowledge_point_id") or "").strip()
            if locator is None and entry.get("locator") is not None:
                locator = int(entry["locator"])
            if not question.strip():
                question = str(entry.get("question") or "")
            if not user_answer.strip():
                user_answer = str(entry.get("user_answer") or "")

        return build_web_ai_relay_prompt(
            strategy=payload.strategy,
            kc_id=kc_id,
            material_id=material_id,
            locator=locator,
            question=question,
            user_answer=user_answer,
            language=payload.language,
        )

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


@router.post(
    "/web-ai-relay/import",
    response_model=wiki_responses.WikiWebAiRelayImportResponse,
    operation_id="import_wiki_web_ai_relay_reply",
    openapi_extra={"x-contract-surface": "browser"},
)
async def import_wiki_web_ai_relay_reply_endpoint(
    payload: wiki_responses.WikiWebAiRelayImportRequest,
) -> dict[str, Any]:
    """Sanitize and import a pasted Web-AI reply without touching mastery or FSRS ledgers."""
    import sqlite3

    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.wiki.schema import default_wiki_db_path
    from deeptutor.services.wiki.web_ai_relay import (
        import_web_ai_relay_reply,
        load_notebook_entry_for_relay,
    )

    if payload.material_id:
        _enforce_material_acl(payload.material_id)

    user_id, workspace_id = _scope()
    wiki_root = _wiki_root()
    allowed_ids = _allowed_material_ids()

    def _run() -> dict[str, Any]:
        with open_sqlite(
            default_wiki_db_path(),
            timeout=15.0,
            row_factory=sqlite3.Row,
        ) as conn:
            if payload.entry_id is not None:
                entry = load_notebook_entry_for_relay(conn, payload.entry_id)
                entry_mid = str(entry.get("resolved_material_id") or "").strip()
                if entry_mid:
                    _enforce_material_acl(entry_mid)
            return import_web_ai_relay_reply(
                conn,
                raw_reply=payload.raw_reply,
                prompt_digest=payload.prompt_digest,
                strategy=payload.strategy,
                entry_id=payload.entry_id,
                kc_id=payload.kc_id,
                material_id=payload.material_id,
                locator=payload.locator,
                apply_to_wiki=payload.apply_to_wiki,
                apply_to_mistake=payload.apply_to_mistake,
                stage_flashcard=payload.stage_flashcard,
                user_id=user_id,
                workspace_id=workspace_id,
                wiki_root=wiki_root,
                allowed_material_ids=allowed_ids,
            )

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


@router.get(
    "/pages/{page_key:path}",
    response_model=wiki_responses.WikiPageDetailResponse,
    operation_id="get_wiki_page",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_wiki_page_endpoint(page_key: str) -> dict[str, Any]:
    """Load one closed-schema wiki page with 4 blocks, user section, anchors, lint, and revisions."""
    from deeptutor.services.wiki.compiler import get_wiki_page_detail
    from deeptutor.services.wiki.schema import open_wiki_db

    parsed = _decode_and_validate_page_key(page_key)
    user_id, workspace_id = _scope()
    wiki_root = _wiki_root()
    allowed_ids = _allowed_material_ids()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            _enforce_parsed_page_acl(parsed, conn, user_id, workspace_id)
            raw_detail = _to_dict(
                get_wiki_page_detail(
                    conn,
                    parsed.page_key,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    wiki_root=wiki_root,
                    allowed_material_ids=allowed_ids,
                )
            )
        detail = _normalize_page_detail(raw_detail, allowed_ids=allowed_ids)
        meta_mid = str(detail["page_meta"].get("material_id") or "").strip()
        if meta_mid:
            _enforce_material_acl(meta_mid)
        return detail

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


# ── Revision Decision, External Ingest & Legacy Import ────────────────────────


@router.post(
    "/revisions/{revision_id}/decision",
    response_model=wiki_responses.WikiRevisionDecisionResponse,
    operation_id="decide_wiki_revision",
    openapi_extra={"x-contract-surface": "browser"},
)
async def decide_wiki_revision_endpoint(
    revision_id: str,
    payload: wiki_responses.WikiRevisionDecisionRequest,
) -> dict[str, Any]:
    """Approve, reject, or roll back a wiki page revision."""
    from deeptutor.services.wiki.compiler import decide_revision
    from deeptutor.services.wiki.schema import open_wiki_db

    user_id, workspace_id = _scope()
    wiki_root = _wiki_root()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            row = conn.execute(
                "SELECT page_key FROM wiki_page_revisions WHERE user_id=? AND workspace_id=? AND revision_id=?",
                (user_id, workspace_id, revision_id),
            ).fetchone()
            if row and row[0]:
                from deeptutor.services.wiki.paths import validate_page_key

                _enforce_parsed_page_acl(
                    validate_page_key(str(row[0])), conn, user_id, workspace_id
                )
            res = _to_dict(
                decide_revision(
                    conn,
                    revision_id,
                    action=payload.action,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    wiki_root=wiki_root,
                )
            )
        res.setdefault("revision_id", revision_id)
        res.setdefault("action", payload.action)
        res.setdefault("applied", res.get("status") == "applied")
        return res

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


@router.post(
    "/ingest",
    response_model=wiki_responses.WikiIngestResponse,
    operation_id="ingest_wiki_external_clip",
    openapi_extra={"x-contract-surface": "browser"},
)
async def ingest_wiki_clip_endpoint(
    payload: wiki_responses.WikiIngestRequest,
) -> dict[str, Any]:
    """Ingest external OCR, ASR, Web-AI relay, or clip data into the wiki without touching FSRS or mastery."""
    from deeptutor.services.wiki.ingest import ExternalWikiClipInput, ingest_external_clip
    from deeptutor.services.wiki.schema import open_wiki_db

    if payload.material_id:
        _enforce_material_acl(payload.material_id)

    user_id, workspace_id = _scope()
    wiki_root = _wiki_root()
    clip_input = ExternalWikiClipInput(
        source_kind=payload.source_kind,
        idempotency_key=payload.idempotency_key,
        target_kc_id=payload.target_kc_id,
        material_id=payload.material_id,
        page_1based=payload.page_1based,
        bbox_norm=payload.bbox_norm,
        audio_timestamp_sec=payload.audio_timestamp_sec,
        title=payload.title,
        excerpt_markdown=payload.excerpt_markdown,
        reading_collection_id=payload.reading_collection_id,
        content_workspace_id=payload.content_workspace_id or "",
        reading_workspace_id=payload.reading_workspace_id,
        pdf_sha256=payload.pdf_sha256,
        fallback_quote=payload.fallback_quote[:200],
        metadata=payload.metadata,
    )

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            receipt = _to_dict(
                ingest_external_clip(
                    conn,
                    clip_input,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    wiki_root=wiki_root,
                )
            )
        receipt["mutates_verified_mastered"] = False
        receipt["mutates_fsrs"] = False
        return receipt

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


@router.post(
    "/import-legacy",
    response_model=wiki_responses.WikiLegacyImportResponse,
    operation_id="import_legacy_notes_to_wiki",
    openapi_extra={"x-contract-surface": "browser"},
)
async def import_legacy_notes_endpoint(
    payload: wiki_responses.WikiLegacyImportRequest | None = None,
) -> dict[str, Any]:
    """Read-only import of legacy notebook clips and co-writer documents into the wiki."""
    from deeptutor.services.wiki.compiler import import_legacy_notes
    from deeptutor.services.wiki.schema import open_wiki_db

    req = payload or wiki_responses.WikiLegacyImportRequest()
    user_id, workspace_id = _scope()
    wiki_root = _wiki_root()
    allowed_ids = _allowed_material_ids()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            res = _to_dict(
                import_legacy_notes(
                    conn,
                    source=req.source,
                    notebook_ids=req.notebook_ids,
                    doc_ids=req.doc_ids,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    allowed_material_ids=allowed_ids,
                    wiki_root=wiki_root,
                )
            )
        res["compiled_pages"] = list(
            res.get("compiled_pages") or res.get("target_page_keys") or []
        )
        res["mutates_verified_mastered"] = False
        res["mutates_fsrs"] = False
        return res

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


# ── Reverse Memory Lint Endpoints ─────────────────────────────────────────────


def _filter_lint_findings_acl(
    conn: Any,
    findings: list[dict[str, Any]],
    *,
    allowed_ids: set[str] | None,
    user_id: str,
    workspace_id: str,
) -> list[dict[str, Any]]:
    if allowed_ids is None:
        return list(findings)
    from deeptutor.services.wiki.paths import book_folder_slug, validate_page_key

    page_material_cache: dict[str, str] = {}
    filtered: list[dict[str, Any]] = []
    for item in findings:
        f = dict(item)
        payload_obj = f.get("payload") if isinstance(f.get("payload"), dict) else {}
        payload_mid = str(payload_obj.get("material_id") or "").strip()
        if payload_mid and payload_mid not in allowed_ids:
            continue
        pk = str(f.get("page_key") or "").strip()
        if pk.startswith("books/"):
            if pk not in page_material_cache:
                row = conn.execute(
                    "SELECT material_id FROM wiki_pages WHERE user_id=? AND workspace_id=? AND page_key=?",
                    (user_id, workspace_id, pk),
                ).fetchone()
                page_material_cache[pk] = str(row[0] or "") if row else ""
            resolved_mid = page_material_cache[pk]
            if resolved_mid:
                if resolved_mid not in allowed_ids:
                    continue
            else:
                try:
                    mid8 = validate_page_key(pk).material_id_8
                except ValueError:
                    mid8 = ""
                if not mid8 or not any(
                    book_folder_slug("", m).endswith(f"_{mid8}") for m in allowed_ids
                ):
                    continue
        filtered.append(f)
    return filtered


@router.get(
    "/lint",
    response_model=wiki_responses.WikiLintListResponse,
    operation_id="list_wiki_lint_findings",
    openapi_extra={"x-contract-surface": "browser"},
)
async def list_wiki_lint_endpoint(
    page_key: str | None = Query(default=None, max_length=256),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    rule_code: str | None = Query(default=None, max_length=64),
) -> dict[str, Any]:
    """List deterministic reverse memory lint findings."""
    from deeptutor.services.wiki.linter import list_lint_findings
    from deeptutor.services.wiki.schema import open_wiki_db

    parsed = (
        _decode_and_validate_page_key(page_key)
        if page_key is not None and page_key.strip()
        else None
    )
    validated_key = parsed.page_key if parsed is not None else None
    user_id, workspace_id = _scope()
    allowed_ids = _allowed_material_ids()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            if parsed is not None:
                _enforce_parsed_page_acl(parsed, conn, user_id, workspace_id)
            raw_findings = list(
                list_lint_findings(
                    conn,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    page_key=validated_key,
                    status=status_filter,
                    rule_code=rule_code,
                )
            )
            findings = _filter_lint_findings_acl(
                conn,
                raw_findings,
                allowed_ids=allowed_ids,
                user_id=user_id,
                workspace_id=workspace_id,
            )
        open_count = sum(1 for item in findings if item.get("status") == "open")
        return {
            "findings": findings,
            "total": len(findings),
            "open_count": open_count,
        }

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


@router.post(
    "/lint/run",
    response_model=wiki_responses.WikiLintRunResponse,
    operation_id="run_wiki_lint",
    openapi_extra={"x-contract-surface": "browser"},
)
async def run_wiki_lint_endpoint(
    payload: wiki_responses.WikiLintRunRequest | None = None,
) -> dict[str, Any]:
    """Execute deterministic 0-LLM reverse memory lint rules."""
    from deeptutor.services.wiki.linter import run_wiki_lint
    from deeptutor.services.wiki.schema import open_wiki_db

    req = payload or wiki_responses.WikiLintRunRequest()
    validated_key: str | None = None
    if req.page_key is not None and req.page_key.strip():
        parsed = _decode_and_validate_page_key(req.page_key)
        validated_key = parsed.page_key
    else:
        parsed = None

    user_id, workspace_id = _scope()
    wiki_root = _wiki_root()
    allowed_ids = _allowed_material_ids()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            if parsed is not None:
                _enforce_parsed_page_acl(parsed, conn, user_id, workspace_id)
            res = _to_dict(
                run_wiki_lint(
                    conn,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    wiki_root=wiki_root,
                    page_key=validated_key,
                )
            )
            filtered = _filter_lint_findings_acl(
                conn,
                list(res.get("findings") or []),
                allowed_ids=allowed_ids,
                user_id=user_id,
                workspace_id=workspace_id,
            )
        open_count = (
            sum(1 for item in filtered if item.get("status") == "open")
            if allowed_ids is not None
            else int(res.get("open_count") or 0)
        )
        return {
            **res,
            "findings": filtered,
            "new_count": int(res.get("new_count") or res.get("findings_created") or 0),
            "open_count": open_count,
            "scanned_pages": int(res.get("scanned_pages") or res.get("checked_pages") or 0),
        }

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


@router.patch(
    "/lint/{finding_id}",
    response_model=wiki_responses.WikiLintUpdateResponse,
    operation_id="update_wiki_lint_finding",
    openapi_extra={"x-contract-surface": "browser"},
)
async def update_wiki_lint_endpoint(
    finding_id: str,
    payload: wiki_responses.WikiLintUpdateRequest,
) -> dict[str, Any]:
    """Acknowledge, resolve, or dismiss one lint finding."""
    from deeptutor.services.wiki.linter import update_lint_finding_status
    from deeptutor.services.wiki.schema import open_wiki_db

    user_id, workspace_id = _scope()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            res = _to_dict(
                update_lint_finding_status(
                    conn,
                    finding_id,
                    status=payload.status,
                    user_id=user_id,
                    workspace_id=workspace_id,
                )
            )
        if "finding" in res and isinstance(res["finding"], dict):
            return res
        return {"finding": res}

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


# ── Obsidian 3-Way Safe Mirror Endpoints (Admin + Path Allowlist Guarded) ─────


@router.get(
    "/obsidian/status",
    response_model=wiki_responses.WikiObsidianStatusResponse,
    operation_id="get_wiki_obsidian_status",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_wiki_obsidian_status_endpoint(
    vault_path: str | None = Query(default=None, max_length=1024),
) -> dict[str, Any]:
    """Inspect configured Obsidian vaults and Lucern/Wiki mirror sync state (admin-only)."""
    from deeptutor.services.wiki.obsidian_mirror import get_obsidian_mirror_status
    from deeptutor.services.wiki.schema import open_wiki_db

    resolved_vault = _assert_obsidian_access(vault_path)
    user_id, workspace_id = _scope()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            res = _to_dict(
                get_obsidian_mirror_status(
                    conn,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    vault_path=resolved_vault,
                )
            )
        states = list(res.get("states") or [])
        conflict_items = [
            {
                "page_key": str(row.get("page_key") or ""),
                "conflict_file_rel": str(row.get("conflict_file_rel") or ""),
                "conflict_status": str(row.get("conflict_status") or "conflict_pending"),
            }
            for row in states
            if row.get("conflict_status") == "conflict_pending"
        ]
        last_synced = res.get("last_synced_at")
        return {
            "vaults": list(res.get("configured_vaults") or res.get("vaults") or []),
            "selected_vault_path": str(res.get("vault_path") or res.get("selected_vault_path") or ""),
            "mirror_subdir": str(res.get("mirror_subdir") or "Lucern/Wiki"),
            "synced_pages": int(res.get("tracked_pages") or res.get("synced_pages") or 0),
            "pending_conflicts": conflict_items,
            "last_synced_at": float(last_synced) if last_synced else None,
        }

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc


@router.post(
    "/obsidian/sync",
    response_model=wiki_responses.WikiObsidianSyncResponse,
    operation_id="sync_wiki_obsidian_mirror",
    openapi_extra={"x-contract-surface": "browser"},
)
async def sync_wiki_obsidian_endpoint(
    payload: wiki_responses.WikiObsidianSyncRequest,
) -> dict[str, Any]:
    """Run 3-way hash-checked mirror sync with <vault>/Lucern/Wiki/ (admin-only)."""
    from deeptutor.services.wiki.obsidian_mirror import sync_obsidian_mirror
    from deeptutor.services.wiki.schema import open_wiki_db

    resolved_vault = _assert_obsidian_access(payload.vault_path)
    assert resolved_vault is not None
    user_id, workspace_id = _scope()
    wiki_root = _wiki_root()

    def _run() -> dict[str, Any]:
        with open_wiki_db() as conn:
            res = _to_dict(
                sync_obsidian_mirror(
                    conn,
                    vault_path=resolved_vault,
                    direction=payload.direction,
                    dry_run=payload.dry_run,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    wiki_root=wiki_root,
                )
            )
        staged = list(res.get("staged_revisions") or [])
        pending_reviews = [
            str(item.get("page_key") or item.get("revision_id") or "")
            if isinstance(item, dict)
            else str(item)
            for item in staged
        ]
        return {
            **res,
            "mirror_dir": str(res.get("mirror_dir") or res.get("mirror_root") or ""),
            "pending_reviews": pending_reviews,
        }

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        raise _map_service_error(exc) from exc
