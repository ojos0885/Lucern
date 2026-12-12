"""Dashboard API — what the home screen shows before a conversation starts.

Recent activity comes from the unified SQLite session store; the starter lines
come from :mod:`deeptutor.services.suggestions`, which reads memory.

Route order matters here: ``/{entry_id}`` at the bottom of this module matches
any single segment, so every literal path must be declared above it or it will
never be reached.
"""

import asyncio
from functools import cache
import logging
import math
import re
import time
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, HTTPException, Request

from deeptutor.api.contracts.continue_learning import ContinueLearningResponse
from deeptutor.api.contracts.responses import learning as learning_responses
from deeptutor.services.session import get_session_store

if TYPE_CHECKING:
    from deeptutor.reading.models import MaterialManifest, ReadingPosition

logger = logging.getLogger(__name__)
router = APIRouter()


def _workspace_identity() -> dict[str, str]:
    from deeptutor.services.workspace import get_content_workspace_service
    from deeptutor.services.workspace.context import current_workspace_id

    workspace_id = current_workspace_id()
    svc = get_content_workspace_service()
    is_single_fn = getattr(svc, "is_single_workspace_mode", None)
    if not workspace_id and callable(is_single_fn) and is_single_fn():
        return {"content_workspace_id": "", "content_workspace_name": "General workspace"}
    workspaces = svc.list_workspaces()
    if not workspace_id:
        name = next(
            (row["display_name"] for row in workspaces if row.get("kind") == "general"),
            "General workspace",
        )
    else:
        name = next(
            (row["display_name"] for row in workspaces if row["workspace_id"] == workspace_id),
            "",
        )
    return {"content_workspace_id": workspace_id, "content_workspace_name": name}


async def _workspace_rows(reader, identity=_workspace_identity) -> list[dict[str, Any]]:
    """Keep each row pinned to the workspace in which this request read it."""
    rows = await reader()
    if not rows:
        return []
    tags = identity()
    return [
        {
            **row,
            "content_workspace_id": row.get("content_workspace_id") or tags["content_workspace_id"],
            "content_workspace_name": row.get("content_workspace_name") or tags["content_workspace_name"],
        }
        for row in rows
    ]


_READING_DOC_EXT_RE = re.compile(
    r"\.(?:pdf|epub|docx?|pptx?|markdown|md|txt|html?|mp4|mov|m4v|webm|mkv|mp3|wav|m4a|aac|ogg)$",
    re.IGNORECASE,
)


def _normalize_reading_title(title: Any) -> str:
    text = " ".join(str(title or "").strip().split())
    if not text:
        return ""
    stripped = _READING_DOC_EXT_RE.sub("", text).strip()
    return (stripped or text).casefold()


def _reading_material_signature(row: dict[str, Any]) -> tuple[str, ...]:
    ids: set[str] = set()
    for tab in row.get("tabs") or ():
        if not isinstance(tab, dict):
            continue
        material = tab.get("material") or {}
        if not isinstance(material, dict):
            continue
        ident = str(material.get("content_id") or material.get("material_id") or "").strip()
        if ident:
            ids.add(ident)
    return tuple(sorted(ids))


def _reading_winner_rank(row: dict[str, Any]) -> tuple[float, int, float, int]:
    active_id = str(row.get("active_material_id") or "").strip()
    tabs = [tab for tab in (row.get("tabs") or ()) if isinstance(tab, dict)]
    tab_material_ids = {
        str((tab.get("material") or {}).get("material_id") or "").strip()
        for tab in tabs
        if isinstance(tab.get("material"), dict)
    }
    has_active = 1 if (active_id and active_id in tab_material_ids) else 0
    return (
        float(row.get("last_studied_at") or 0.0),
        has_active,
        float(row.get("updated_at") or 0.0),
        len(tabs),
    )


def _prefer_reading_row(candidate: dict[str, Any], incumbent: dict[str, Any]) -> bool:
    cand_rank = _reading_winner_rank(candidate)
    inc_rank = _reading_winner_rank(incumbent)
    if cand_rank != inc_rank:
        return cand_rank > inc_rank
    return str(candidate.get("workspace_id") or "") < str(incumbent.get("workspace_id") or "")


def _dedupe_navigation_reading_workspaces(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse duplicate reading workspaces sharing scope, material set, and normalized title."""
    if len(rows) <= 1:
        return rows
    kept: list[tuple[int, dict[str, Any]]] = []
    by_key: dict[tuple[str, tuple[str, ...], str], int] = {}
    for index, row in enumerate(rows):
        signature = _reading_material_signature(row)
        if not signature:
            kept.append((index, row))
            continue
        key = (
            str(row.get("content_workspace_id") or ""),
            signature,
            _normalize_reading_title(row.get("title")),
        )
        slot = by_key.get(key)
        if slot is None:
            by_key[key] = len(kept)
            kept.append((index, row))
            continue
        incumbent_index, incumbent = kept[slot]
        if _prefer_reading_row(row, incumbent):
            kept[slot] = (incumbent_index, row)
    return [row for _, row in kept]


@router.get(
    "/recent",
    response_model=learning_responses.GetRecentActivitiesResponse,
    response_model_exclude_unset=True,
)
async def get_recent_activities(limit: int = 50, type: str | None = None):
    store = get_session_store()
    sessions = await store.list_sessions(limit=limit, offset=0)
    activities: list[dict[str, Any]] = []

    for session in sessions:
        capability = str(session.get("capability") or "chat")
        activity_type = capability.replace("deep_", "")
        if type is not None and activity_type != type:
            continue
        activities.append(
            {
                "id": session.get("session_id"),
                "type": activity_type,
                "capability": capability,
                "title": session.get("title", "Untitled"),
                "timestamp": session.get("updated_at", session.get("created_at", 0)),
                "summary": (session.get("last_message") or "")[:160],
                "session_ref": f"sessions/{session.get('session_id')}",
                "message_count": session.get("message_count", 0),
                "status": session.get("status", "idle"),
                "active_turn_id": session.get("active_turn_id"),
            }
        )

    return activities[:limit]


@router.get(
    "/suggestions",
    response_model=learning_responses.GetStarterSuggestionsResponse,
    response_model_exclude_unset=True,
)
async def get_starter_suggestions():
    """The three starting points for the home composer.

    Returns immediately, even when the set is stale — regeneration happens
    behind the response. An empty ``suggestions`` list means there is nothing
    in memory to ground a suggestion in, and the client renders nothing.

    No language parameter: the output language is the learner's own
    model-output setting, resolved server-side. See
    :mod:`deeptutor.services.suggestions`.
    """
    from deeptutor.services.suggestions import get_suggestions

    return await get_suggestions()


@router.post(
    "/suggestions/refresh",
    response_model=learning_responses.RefreshStarterSuggestionsResponse,
    response_model_exclude_unset=True,
)
async def refresh_starter_suggestions():
    """Generate a new set now. Backs the reroll control.

    Synchronous, unlike the read: a human clicked and is waiting for a
    different set.
    """
    from deeptutor.services.suggestions import refresh_suggestions

    result = await refresh_suggestions()
    return {**result.to_dict(), "stale": False}


@router.get("/learning-index")
async def get_learning_index():
    """Read-only entry points into the request's workspace."""
    from deeptutor.modules.catalog import module_enabled
    from deeptutor.multi_user.learning_access import learning_surface_allowed

    async def mastery():
        from deeptutor.api.routers.mastery_path import list_topics

        return (await list_topics())["topics"]

    async def reading():
        from deeptutor.api.routers.reading import list_workspaces

        return (await list_workspaces(search="", navigation=True))["workspaces"]

    async def watching():
        return await get_session_store().watching_summaries()

    async def practice():
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids
        from deeptutor.services.session import get_sqlite_session_store

        allowed_ids = assigned_reading_material_ids()
        store = get_sqlite_session_store()
        if allowed_ids is not None:
            return await store.list_notebook_navigation(allowed_material_ids=sorted(allowed_ids))
        return await store.list_notebook_navigation()

    # Workspace display metadata is shared only by the permitted sources in this request.
    identity = cache(_workspace_identity)
    result = {"books": []}
    failed = []
    enabled_tasks: list[tuple[str, Any]] = []
    for kind, surface, reader in (
        ("mastery", "chat", mastery),
        ("reading", "reading", reading),
        ("watching", "reading", watching),
        ("practice", "chat", practice),
    ):
        # Calling a route function directly bypasses its HTTP dependencies.
        # Never load a source that the learner could not open individually.
        result[kind] = []
        owner = {"watching": "reading", "practice": "notebook"}.get(kind, kind)
        if not module_enabled(owner) or not learning_surface_allowed(surface):
            continue

        async def _load_source(src_kind: str = kind, src_reader=reader) -> list[dict[str, Any]]:
            rows = await _workspace_rows(src_reader, identity)
            if src_kind == "reading":
                rows = _dedupe_navigation_reading_workspaces(rows)
            return rows

        enabled_tasks.append((kind, _load_source()))

    if enabled_tasks:
        outcomes = await asyncio.gather(
            *(coro for _, coro in enabled_tasks),
            return_exceptions=True,
        )
        for (kind, _), outcome in zip(enabled_tasks, outcomes):
            if isinstance(outcome, BaseException):
                if not isinstance(outcome, Exception):
                    raise outcome
                logger.warning(
                    "Workspace learning index unavailable: %s",
                    kind,
                    exc_info=(type(outcome), outcome, outcome.__traceback__),
                )
                failed.append(kind)
            else:
                result[kind] = outcome
    return {"sources": result, "failed": failed}


def _paged(request, limit, offset, search):
    if not 1 <= limit <= 200 or not 0 <= offset <= 2**63 - 1 or len(search) > 500:
        raise HTTPException(422, "Invalid library page or search")
    if request is not None:
        return any(key in request.query_params for key in ("limit", "offset", "search"))
    return (limit, offset, search) != (50, 0, "")


def _page(items, total, limit, offset, **extra):
    return {
        "items": items, "total": total, "offset": offset, "limit": limit,
        "has_more": offset + len(items) < total, "unavailable_workspaces": [], **extra,
    }


def _small_index_page(rows, limit, offset, search, **extra):
    # Legacy JSON-backed indexes have no SQL catalog. Apply the same wire
    # semantics to their lightweight summaries, without changing old callers.
    term = search.strip().casefold()
    matches = [
        row for row in rows if not term or any(
            term in str(row.get(k) or "").casefold() for k in ("title", "name", "description", "preview")
        )
    ]

    def stamp(row):
        value = row.get("updated_at") or row.get("created_at") or 0
        try:
            return float(value)
        except (TypeError, ValueError):
            from datetime import datetime

            try:
                return datetime.fromisoformat(str(value)).timestamp()
            except (ValueError, OverflowError, OSError):
                return 0.0

    matches.sort(key=lambda row: (
        -stamp(row),
        str(row.get("content_workspace_id") or ""), str(row.get("id") or row.get("name") or ""),
    ))
    return _page(matches[offset:offset + limit], len(matches), limit, offset, **extra)


async def _chat_page(limit, offset, search, *, watching=False):
    from deeptutor.services.session.organization import session_picker_page

    result = await session_picker_page(
        await asyncio.to_thread(get_session_store), limit=limit, offset=offset, search=search, watching=watching
    )
    identity = await asyncio.to_thread(_workspace_identity)
    rows = [{**row, **identity} for row in result["items"]]
    return _page(rows, result["total"], limit, offset, can_create=True)


def _watching_wire_rows(rows):
    # The library's status field is reserved for material ingestion states.
    for row in rows:
        row["session_status"] = row.pop("status", "idle")


async def _reading_page(kind, limit, offset, search):
    from deeptutor.api.routers import reading
    from deeptutor.services.workspace import get_content_workspace_service
    from deeptutor.services.workspace.context import current_workspace_id, workspace_context

    origin = current_workspace_id()
    catalog = await asyncio.to_thread(reading._catalog)
    allowed = reading._assigned_material_ids()
    unavailable = []
    general = general_allowed = None
    svc = get_content_workspace_service()
    if origin and not getattr(svc, "is_single_workspace_mode", lambda: False)():
        try:
            with workspace_context(""):
                general_allowed = reading._assigned_material_ids()
                general = await asyncio.to_thread(reading._catalog)
        except Exception:
            logger.warning("General reading catalog unavailable", exc_info=True)
            unavailable.append("")

    async def keys(shared):
        return await asyncio.to_thread(
            catalog.picker_page, kind, search=search, limit=limit, offset=offset,
            allowed=allowed, general=shared, general_allowed=general_allowed,
        )

    try:
        total, page = await keys(general)
    except Exception:
        if general is None:
            raise
        logger.warning("General reading page unavailable", exc_info=True)
        unavailable.append("")
        total, page = await keys(None)

    async def hydrate(rank, repo):
        ids = [key for source, key in page if source == rank]
        if not ids:
            return {}
        records = await asyncio.to_thread(repo.picker_records, kind, ids)
        identity = await asyncio.to_thread(_workspace_identity)
        if kind == "materials":
            store = await asyncio.to_thread(reading._store)
            payloads = await reading._library_material_payloads(repo, store, records)
        else:
            def collections():
                return [reading._workspace_payload(row) for row in records]

            payloads = await asyncio.to_thread(collections)
        key = "material_id" if kind == "materials" else "workspace_id"
        return {(rank, row[key]): {**row, **identity} for row in payloads}

    rows = await hydrate(0, catalog)
    if general is not None and not unavailable:
        try:
            with workspace_context(""):
                rows.update(await hydrate(1, general))
        except Exception:
            logger.warning("General reading details unavailable", exc_info=True)
            unavailable.append("")
            total, page = await keys(None)
            rows = await hydrate(0, catalog)
    return _page(
        [rows[pair] for pair in page if pair in rows], total, limit, offset,
        can_create=True, unavailable_workspaces=unavailable,
    )


@router.get(
    "/source-library/{kind}",
    response_model=learning_responses.GetSourceLibraryResponse,
    response_model_exclude_unset=True,
)
async def get_source_library(
    kind: str, limit: int = 50, offset: int = 0, search: str = "", request: Request = None,
):
    """Source indexes of the request's workspace, for the topic and book pickers."""
    result = await _source_library(kind, limit, offset, search, request)
    if request is not None and kind != "knowledge":
        # All variants share the published source descriptor. Keep original
        # fields (e.g. session_id and last_message) alongside the common keys.
        for row in result["items"]:
            row["id"] = str(row.get("id") or row.get("session_id") or "")
            row.setdefault("name", row.get("title") or row.get("question") or row["id"])
            row.setdefault("assigned", False)
            row.setdefault("read_only", False)
            row.setdefault("provenance_label", row.get("content_workspace_name", ""))
            row.setdefault("source", kind)
    return result


async def _source_library(kind, limit, offset, search, request):
    paged = _paged(request, limit, offset, search)
    if paged and kind == "chats":
        return await _chat_page(limit, offset, search)

    async def read():
        if kind == "notebooks":
            from deeptutor.services.notebook import notebook_manager

            return await asyncio.to_thread(notebook_manager.list_notebooks)
        if kind == "chats":
            from deeptutor.services.session.organization import list_all_sessions_snapshot

            return await list_all_sessions_snapshot(get_session_store())
        if kind == "drafts":
            from deeptutor.notes.doc_store import list_documents

            return [row.model_dump() for row in (await list_documents())["documents"]]
        raise HTTPException(404, "Unknown source library")

    if kind == "knowledge":
        # The workspace's own knowledge bases plus the ones assigned to it.
        def _load_knowledge_items() -> list[dict[str, Any]]:
            from deeptutor.multi_user.knowledge_access import list_visible_knowledge_bases
            from deeptutor.services.workspace.context import current_workspace_id
            from deeptutor.services.workspace.knowledge import parse_kb_id

            items = []
            cur_ws = current_workspace_id()
            for row in list_visible_knowledge_bases():
                # Own bases carry a local id; assigned ones name their home store.
                parsed = parse_kb_id(str(row.get("id") or ""))
                origin = parsed[0] if parsed is not None else cur_ws
                items.append(
                    {
                        **row,
                        "content_workspace_id": origin,
                        "content_workspace_name": (
                            row.get("provenance_label")
                            or row.get("workspace_name")
                            or (
                                "Admin workspace"
                                if row.get("source") == "admin"
                                else "Account library"
                            )
                        ),
                    }
                )
            return items

        rows = await asyncio.to_thread(_load_knowledge_items)
        if paged:
            return _small_index_page(rows, limit, offset, search)
        return {"items": rows, "unavailable_workspaces": []}
    if kind in {"books", "practice"}:
        return await get_learning_library(kind, limit=limit, offset=offset, search=search, request=request)
    if kind not in {"notebooks", "chats", "drafts"}:
        raise HTTPException(404, "Unknown source library")
    rows = await _workspace_rows(read)
    if paged:
        return _small_index_page(rows, limit, offset, search)
    return {"items": rows, "unavailable_workspaces": []}


@router.get(
    "/learning-library/{kind}",
    response_model=learning_responses.GetLearningLibraryResponse,
    response_model_exclude_unset=True,
)
async def get_learning_library(
    kind: str, limit: int = 50, offset: int = 0, search: str = "", request: Request = None,
):
    """The request's workspace library of one kind."""
    can_create = True
    total = 0
    paged = _paged(request, limit, offset, search)

    async def read():
        nonlocal can_create, total
        if kind == "books":
            can_create = False
            return []
        if kind == "mastery":
            from deeptutor.api.routers.mastery_path import list_topics

            return (await list_topics())["topics"]
        if kind == "reading":
            from deeptutor.api.routers.reading import list_workspaces

            return (await list_workspaces(search=""))["workspaces"]
        if kind == "materials":
            from deeptutor.api.routers.reading import list_library_materials

            return (await list_library_materials(search="", status=None, library_filter="all"))[
                "materials"
            ]
        if kind == "practice":
            from deeptutor.multi_user.learning_access import assigned_reading_material_ids
            from deeptutor.services.session import get_sqlite_session_store

            store = get_sqlite_session_store()
            allowed_ids = assigned_reading_material_ids()
            list_kwargs: dict[str, Any] = {"limit": limit, "offset": offset, "search": search}
            if allowed_ids is not None:
                list_kwargs["allowed_material_ids"] = sorted(allowed_ids)
            result = await store.list_notebook_entries(**list_kwargs)
            total = result["total"]
            return result["items"]
        return await get_session_store().watching_summaries()

    if kind not in {"books", "mastery", "reading", "materials", "practice", "watching"}:
        raise HTTPException(status_code=404, detail="Unknown learning library")
    from deeptutor.multi_user.learning_access import learning_surface_allowed

    surface_map = {
        "reading": "reading",
        "materials": "reading",
        "watching": "reading",
        "mastery": "chat",
        "practice": "chat",
    }
    required_surface = surface_map.get(kind)
    if required_surface and not learning_surface_allowed(required_surface):
        return {
            "items": [],
            "unavailable_workspaces": [],
            "can_create": False,
            **(
                {
                    "total": 0,
                    "offset": offset,
                    "limit": limit,
                    "has_more": False,
                }
                if kind == "practice" or paged
                else {}
            ),
        }
    from deeptutor.services.workspace import get_content_workspace_service
    from deeptutor.services.workspace.context import current_workspace_id, workspace_context

    if paged and kind in {"materials", "reading"}:
        return await _reading_page(kind, limit, offset, search)
    if paged and kind == "watching":
        page = await _chat_page(limit, offset, search, watching=True)
        if request is not None:
            _watching_wire_rows(page["items"])
        return page
    rows = await _workspace_rows(read)
    if kind == "watching" and request is not None:
        _watching_wire_rows(rows)
    if paged and kind in {"books", "mastery"}:
        return _small_index_page(rows, limit, offset, search, can_create=can_create)
    unavailable_workspaces: list[str] = []
    svc = get_content_workspace_service()
    is_single_fn = getattr(svc, "is_single_workspace_mode", None)
    if (
        kind in {"materials", "reading"}
        and current_workspace_id()
        and not (callable(is_single_fn) and is_single_fn())
    ):
        try:
            with workspace_context(""):
                general_rows = await _workspace_rows(read)
        except Exception:
            logger.warning(
                "General workspace library merge unavailable for %s", kind, exc_info=True
            )
            general_rows = []
            unavailable_workspaces.append("")
        if general_rows:
            id_key = "material_id" if kind == "materials" else "workspace_id"
            seen_ids = {
                str(row.get(id_key) or "").strip()
                for row in rows
                if str(row.get(id_key) or "").strip()
            }
            for g_row in general_rows:
                gid = str(g_row.get(id_key) or "").strip()
                if gid and gid in seen_ids:
                    continue
                if gid:
                    seen_ids.add(gid)
                rows.append(
                    {
                        **g_row,
                        "content_workspace_id": "",
                        "content_workspace_name": g_row.get("content_workspace_name")
                        or "General workspace",
                    }
                )
    return {
        "items": rows,
        "unavailable_workspaces": unavailable_workspaces,
        "can_create": can_create,
        **(
            {
                "total": total,
                "offset": offset,
                "limit": limit,
                "has_more": offset + len(rows) < total,
            }
            if kind == "practice"
            else {}
        ),
    }


# DEEPTUTOR_PATCH_BEGIN: continue_learning
def _typed_reading_progress(
    position: "ReadingPosition | None", mode: str, manifest: "MaterialManifest | None", duration: float
) -> dict[str, Any] | None:
    if position is None:
        return None
    if mode in ("video", "audio"):
        # The player persists a media fragment. A cue index or percentage cannot recover seconds.
        anchor = re.fullmatch(r"#t=([0-9]+(?:[.][0-9]+)?)", position.source_anchor)
        if anchor is None:
            return None
        seconds = float(anchor[1])
        total = duration if math.isfinite(duration) and duration > 0 else None
        if not math.isfinite(seconds) or (total is not None and seconds > total):
            return None
        return {"kind": "time", "seconds": seconds, "duration_seconds": total, "source": "saved_playback"}
    if manifest is None or not 1 <= position.locator <= manifest.unit_count:
        return None
    if manifest.unit == "page":
        return {
            "kind": "page", "page": position.locator, "total_pages": manifest.unit_count,
            "source": "saved_reader",
        }
    return {
        "kind": "unit", "unit": manifest.unit, "locator": position.locator,
        "total_units": manifest.unit_count, "source": "saved_reader",
    }


def _continue_reading() -> dict[str, Any] | None:
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.reading import ReadingCatalogStore, ReadingError, ReadingStore

    allowed = assigned_reading_material_ids()
    store = ReadingStore()
    candidates = []
    for material, workspace_id in ReadingCatalogStore().resume_candidates():
        if allowed is not None and material.material_id not in allowed:
            continue
        try:
            position = store.saved_position(material.material_id, content_id=material.content_id)
        except ReadingError:
            # Older catalogs can include placeholder IDs without a readable source.
            continue
        saved_at = position.updated_at if position and math.isfinite(position.updated_at) else -math.inf
        candidates.append((saved_at, material, workspace_id, position))
    # Sorting is stable, so equal or missing timestamps keep the preferred workspace order.
    for _, material, workspace_id, position in sorted(candidates, key=lambda row: row[0], reverse=True):
        try:
            manifest = store.manifest(material.material_id)
        except ReadingError:
            logger.warning("Unavailable source for ready resume material %s", material.material_id)
            continue
        break
    else:
        return None
    mode = manifest.render_mode
    return {
        "material": {
            "material_id": material.material_id,
            "title": material.title or material.filename or "Untitled",
            "render_mode": mode,
            "page": position.locator if position else 1,
            "page_offset": getattr(material, "page_offset", 0) or 0,
            "total_pages": manifest.unit_count,
            "percentage": position.percentage if position else 0.0,
            "last_opened_at": float(material.last_opened_at or 0.0),
        },
        "workspace_id": workspace_id,
        "saved_at": position.updated_at if position and math.isfinite(position.updated_at) and position.updated_at > 0 else None,
        "progress": _typed_reading_progress(position, mode, manifest, material.duration_seconds),
    }


_DEFAULT_SAMPLE_PACKS = ("exam_cert", "stem_math", "humanities_reading")


def _continue_cognitive_profile_hydration() -> tuple[dict[str, Any], list[str]]:
    from deeptutor.api.routers.onboarding import (
        _cognitive_profile_hydration,
        _order_sample_packs_by_band,
    )

    summary, band = _cognitive_profile_hydration()
    return summary, _order_sample_packs_by_band(list(_DEFAULT_SAMPLE_PACKS), band)


@router.get("/continue-learning", response_model=ContinueLearningResponse)
async def get_continue_learning() -> dict[str, Any]:
    """Return saved reading/playback progress and the independent latest eligible conversation."""
    from deeptutor.services.session import get_session_store

    resume = await asyncio.to_thread(_continue_reading)
    session: dict[str, Any] | None = None
    try:
        sessions = await get_session_store().list_sessions(limit=50, offset=0)
    except Exception:
        logger.warning("Unable to read recent conversations for the home card", exc_info=True)
        sessions = []
    for entry in sessions:
        capability = str(entry.get("capability") or "chat")
        if capability not in ("chat", "deep_solve", "deep_question", "deep_research"):
            continue
        session = {
            "session_id": entry.get("session_id"),
            "title": entry.get("title") or "未命名会话",
            "capability": capability,
            "updated_at": float(entry.get("updated_at") or entry.get("created_at") or 0.0),
            "summary": str(entry.get("last_message") or "")[:160],
        }
        break

    cognitive_profile, sample_packs = await asyncio.to_thread(_continue_cognitive_profile_hydration)
    return {
        "resume": resume,
        "session": session,
        "server_time": time.time(),
        "cognitive_profile": cognitive_profile,
        "sample_packs": sample_packs,
    }


# DEEPTUTOR_PATCH_END: continue_learning
@router.get(
    "/{entry_id}",
    response_model=learning_responses.GetActivityEntryResponse,
    response_model_exclude_unset=True,
)
async def get_activity_entry(entry_id: str):
    store = get_session_store()
    session = await store.get_session_with_messages(entry_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Entry not found")

    capability = str(session.get("capability") or "chat")
    return {
        "id": session.get("session_id"),
        "type": capability.replace("deep_", ""),
        "capability": capability,
        "title": session.get("title"),
        "timestamp": session.get("updated_at", session.get("created_at")),
        "content": {
            "messages": session.get("messages", []),
            "active_turns": session.get("active_turns", []),
            "status": session.get("status", "idle"),
            "summary": session.get("compressed_summary", ""),
        },
    }
