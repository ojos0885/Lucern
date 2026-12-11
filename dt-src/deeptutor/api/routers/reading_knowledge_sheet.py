"""Knowledge Sheet Engine HTTP & Skeleton-First SSE endpoints mounted under ``/api/reading``."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
import hashlib
import json
import logging
from pathlib import Path
import time
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from deeptutor.api.contracts.media import media_response
from deeptutor.api.contracts.responses import reading as reading_responses
from deeptutor.multi_user.learning_access import (
    assigned_reading_material_ids,
    assert_learning_material,
    assert_learning_material_mutation,
    assert_learning_surface,
)
from deeptutor.reading.concept_map import _parse_exam_target
from deeptutor.reading.knowledge_sheet import (
    delete_deck,
    find_reusable_deck,
    get_deck_index,
    list_material_decks,
    load_hydrated_deck,
    resolve_workspace_id,
    save_deck,
    validate_deck_id,
)
from deeptutor.reading.knowledge_sheet_extractor import (
    compute_scope_hash,
    extract_knowledge_sheet_deck,
    make_deck_id,
)
from deeptutor.reading.models import MaterialNotFound, ReadingError
from deeptutor.reading.store import ReadingStore

logger = logging.getLogger(__name__)

router = APIRouter()

HEARTBEAT_INTERVAL_SECONDS = 12.0
DISCONNECT_POLL_SECONDS = 0.5


class KnowledgeSheetScopeRequest(BaseModel):
    mode: Literal["full", "pages", "chapters"] = "full"
    page_range: tuple[int, int] | None = None
    toc_node_ids: list[str] = Field(default_factory=list, max_length=64)


class KnowledgeSheetExtraSourceRequest(BaseModel):
    material_id: str = Field(min_length=4, max_length=80)
    role: Literal["textbook", "slides", "notes", "mistakes"] = "notes"


class StreamKnowledgeSheetRequest(BaseModel):
    scope: KnowledgeSheetScopeRequest = Field(default_factory=KnowledgeSheetScopeRequest)
    extra_sources: list[KnowledgeSheetExtraSourceRequest] = Field(default_factory=list, max_length=12)
    aspect_target: Literal["a4_landscape", "a3_poster", "infinite_canvas"] = "a4_landscape"
    preferred_archetype: Literal["auto", "brace_taxonomy", "axiom_derivation", "contrast_matrix"] = "auto"
    language: str = Field(default="zh", max_length=16)
    exam_date: str | None = Field(default=None, max_length=32)
    enable_figures: bool = True
    force_rebuild: bool = False


def _reading():
    from deeptutor.api.routers import reading as reading_mod

    return reading_mod


def _store() -> ReadingStore:
    return _reading()._store()


def _db_path() -> Path:
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    return Path(get_sqlite_session_store().db_path)


def _map_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, ValueError) and not isinstance(exc, ReadingError):
        return HTTPException(status_code=422, detail=str(exc))
    return _reading()._http_error(exc)


def _format_sse(event_name: str, payload: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


# ---------------------------------------------------------------------------
# Single-Flight In-Memory Flight Registry
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class _InflightFlight:
    key: tuple[str, str, str]
    deck_id: str
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    subscribers: set[asyncio.Queue[tuple[str, dict[str, Any]] | None]] = field(default_factory=set)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    finished: bool = False
    task: asyncio.Task[None] | None = None

    async def publish(self, event_name: str, payload: dict[str, Any]) -> None:
        item = (event_name, payload)
        self.events.append(item)
        for q in list(self.subscribers):
            await q.put(item)

    async def finish(self) -> None:
        self.finished = True
        for q in list(self.subscribers):
            await q.put(None)


_INFLIGHT: dict[tuple[str, str, str], _InflightFlight] = {}
_INFLIGHT_LOCK = asyncio.Lock()


async def _run_flight(
    flight: _InflightFlight,
    *,
    store: ReadingStore,
    material_id: str,
    db_path: Path,
    workspace_id: str,
    scope_hash: str,
    payload: StreamKnowledgeSheetRequest,
) -> None:
    started = time.perf_counter()
    partial_saved = False
    try:
        async def _on_event(ev: str, data: dict[str, Any]) -> None:
            await flight.publish(ev, data)

        deck, _report, token_usage, status = await extract_knowledge_sheet_deck(
            store,
            material_id,
            deck_id=flight.deck_id,
            db_path=db_path,
            scope=payload.scope.model_dump(),
            extra_sources=[s.model_dump() for s in payload.extra_sources],
            aspect_target=payload.aspect_target,
            preferred_archetype=payload.preferred_archetype,
            language=payload.language,
            exam_date=payload.exam_date,
            enable_figures=payload.enable_figures,
            on_event=_on_event,
            cancel_event=flight.cancel_event,
        )

        if deck is not None:
            meta = await asyncio.to_thread(
                save_deck,
                store,
                material_id,
                deck,
                workspace_id=workspace_id,
                status=status,
                scope_hash=scope_hash,
            )
            if status == "partial":
                partial_saved = True
            else:
                etag_raw = f"{meta['deck_id']}:{meta['active_ai_rev']}:{meta['material_revision']}"
                etag = hashlib.sha1(etag_raw.encode("utf-8")).hexdigest()[:16]
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                await flight.publish(
                    "done",
                    {
                        "deck_id": meta["deck_id"],
                        "ai_base_rev": int(meta["active_ai_rev"]),
                        "etag": etag,
                        "elapsed_ms": elapsed_ms,
                        "token_usage": token_usage,
                    },
                )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Knowledge sheet extraction failed for %s: %s", material_id, exc, exc_info=True)
        await flight.publish(
            "error",
            {
                "code": type(exc).__name__,
                "message": str(exc),
                "recoverable": True,
                "partial_deck_saved": partial_saved,
            },
        )
    finally:
        await flight.finish()
        async with _INFLIGHT_LOCK:
            if _INFLIGHT.get(flight.key) is flight:
                _INFLIGHT.pop(flight.key, None)


@router.post(
    "/materials/{material_id}/knowledge-sheets/stream",
    operation_id="stream_knowledge_sheet",
    response_class=StreamingResponse,
    responses=media_response("text/event-stream"),
    openapi_extra={"x-contract-surface": "browser"},
)
async def stream_knowledge_sheet_endpoint(
    material_id: str,
    payload: StreamKnowledgeSheetRequest,
    request: Request,
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
) -> StreamingResponse:
    """Skeleton-First SSE endpoint for Knowledge Sheet generation with Single-Flight and 12s heartbeat."""
    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        for src in payload.extra_sources:
            assert_learning_material(src.material_id)

        store = _store()
        mid = store._validate_id(material_id)
        manifest = await asyncio.to_thread(store.manifest, mid)
        _parse_exam_target(payload.exam_date)
        workspace_id = resolve_workspace_id()
        db_path = _db_path()
    except Exception as exc:
        raise _map_error(exc) from exc

    scope_hash = compute_scope_hash(
        payload.scope.model_dump(),
        aspect_target=payload.aspect_target,
        preferred_archetype=payload.preferred_archetype,
        language=payload.language,
        extra_sources=[s.model_dump() for s in payload.extra_sources],
    )
    flight_key = (workspace_id, mid, scope_hash)

    # Check reusable cached deck when force_rebuild=False and no active flight
    if not payload.force_rebuild and not (x_idempotency_key or "").strip():
        async with _INFLIGHT_LOCK:
            active = _INFLIGHT.get(flight_key)
        if active is None:
            reusable = await asyncio.to_thread(
                find_reusable_deck,
                store,
                mid,
                workspace_id=workspace_id,
                scope_hash=scope_hash,
                material_revision=int(manifest.revision or 1),
            )
            if reusable is not None:
                try:
                    hydrated, meta, summary, _, _ = await asyncio.to_thread(
                        load_hydrated_deck,
                        store,
                        db_path,
                        mid,
                        reusable["deck_id"],
                        workspace_id=workspace_id,
                        exam_date=payload.exam_date,
                    )

                    async def _cached_stream():
                        yield _format_sse(
                            "skeleton",
                            {
                                "deck_id": hydrated["deckId"],
                                "revision": int(meta["active_ai_rev"]),
                                "pages": hydrated["pages"][:1],
                                "fsrs_heatmap": summary,
                            },
                        )
                        yield _format_sse(
                            "budget_plan",
                            {
                                "pages": [
                                    {
                                        "page_id": p["pageId"],
                                        "title": p["title"],
                                        "primaryArchetype": p["primaryArchetype"],
                                        "page_span": p.get("pageSpan") or [1, manifest.unit_count],
                                        "branch_plan": [],
                                    }
                                    for p in hydrated["pages"]
                                ],
                                "split_reason": "cached_reuse",
                            },
                        )
                        vsum = hydrated.get("verificationSummary") or {}
                        yield _format_sse(
                            "verification_report",
                            {
                                "katex_fixed_count": int(vsum.get("katexAutoFixed") or 0),
                                "katex_failed_ids": list(vsum.get("katexFailedIds") or []),
                                "downgraded_anchors": int(vsum.get("downgradedToSynthesisCount") or 0),
                                "sympy_verified_count": int(vsum.get("sympyCheckedCount") or 0),
                                "whitespace_ratio": float(
                                    ((hydrated["pages"][0].get("budgetMetrics") or {}).get("whitespaceRatio"))
                                    or 0.25
                                ),
                            },
                        )
                        etag_raw = f"{meta['deck_id']}:{meta['active_ai_rev']}:{meta['material_revision']}"
                        etag = hashlib.sha1(etag_raw.encode("utf-8")).hexdigest()[:16]
                        yield _format_sse(
                            "done",
                            {
                                "deck_id": meta["deck_id"],
                                "ai_base_rev": int(meta["active_ai_rev"]),
                                "etag": etag,
                                "elapsed_ms": 1,
                                "token_usage": {"estimated_prompt_tokens": 0, "estimated_completion_tokens": 0},
                            },
                        )

                    return StreamingResponse(
                        _cached_stream(),
                        media_type="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                    )
                except Exception:
                    pass

    # Join existing Single-Flight or start a new one
    sub_queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
    async with _INFLIGHT_LOCK:
        flight = _INFLIGHT.get(flight_key)
        if flight is None or flight.cancel_event.is_set():
            deck_id = make_deck_id(mid, scope_hash)
            flight = _InflightFlight(key=flight_key, deck_id=deck_id)
            _INFLIGHT[flight_key] = flight
            flight.subscribers.add(sub_queue)
            replay_snapshot: list[tuple[str, dict[str, Any]]] = []
            flight.task = asyncio.create_task(
                _run_flight(
                    flight,
                    store=store,
                    material_id=mid,
                    db_path=db_path,
                    workspace_id=workspace_id,
                    scope_hash=scope_hash,
                    payload=payload,
                )
            )
        else:
            replay_snapshot = list(flight.events)
            flight.subscribers.add(sub_queue)

    async def _event_stream():
        last_sent = time.monotonic()
        try:
            for ev_name, ev_payload in replay_snapshot:
                if await request.is_disconnected():
                    return
                yield _format_sse(ev_name, ev_payload)
                last_sent = time.monotonic()
                if ev_name in {"done", "error"}:
                    return

            if flight.finished and sub_queue.empty():
                return

            while True:
                if await request.is_disconnected():
                    return
                poll_timeout = min(DISCONNECT_POLL_SECONDS, max(0.05, HEARTBEAT_INTERVAL_SECONDS))
                try:
                    item = await asyncio.wait_for(sub_queue.get(), timeout=poll_timeout)
                except asyncio.TimeoutError:
                    now = time.monotonic()
                    if now - last_sent >= HEARTBEAT_INTERVAL_SECONDS:
                        yield ": ping\n\n"
                        last_sent = now
                    if flight.finished and sub_queue.empty():
                        return
                    continue

                if item is None:
                    return
                ev_name, ev_payload = item
                yield _format_sse(ev_name, ev_payload)
                last_sent = time.monotonic()
                if ev_name in {"done", "error"}:
                    return
        finally:
            async with _INFLIGHT_LOCK:
                flight.subscribers.discard(sub_queue)
                if not flight.subscribers and not flight.finished:
                    flight.cancel_event.set()

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/materials/{material_id}/knowledge-sheets",
    response_model=reading_responses.ListKnowledgeSheetsResponse,
    operation_id="list_material_knowledge_sheets",
    openapi_extra={"x-contract-surface": "browser"},
)
async def list_material_knowledge_sheets_endpoint(
    material_id: str,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        assigned = assigned_reading_material_ids()
        store = _store()
        mid = store._validate_id(material_id)
        if assigned is not None and mid not in assigned:
            raise PermissionError("This reading material is not assigned to this learning account.")
        workspace_id = resolve_workspace_id()
        items = await asyncio.to_thread(
            list_material_decks,
            store,
            mid,
            workspace_id=workspace_id,
            limit=limit,
        )
        return {"items": items}
    except Exception as exc:
        raise _map_error(exc) from exc


@router.get(
    "/materials/{material_id}/knowledge-sheets/{deck_id}",
    response_model=reading_responses.GetKnowledgeSheetResponse,
    response_model_exclude_none=True,
    operation_id="get_material_knowledge_sheet",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_material_knowledge_sheet_endpoint(
    material_id: str,
    deck_id: str,
    exam_date: str | None = Query(default=None, max_length=32),
) -> dict[str, Any]:
    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        store = _store()
        mid = store._validate_id(material_id)
        did = validate_deck_id(deck_id)
        workspace_id = resolve_workspace_id()
        db_path = _db_path()
        hydrated, meta, summary, exam_iso, exam_days_left = await asyncio.to_thread(
            load_hydrated_deck,
            store,
            db_path,
            mid,
            did,
            workspace_id=workspace_id,
            exam_date=exam_date,
        )
        return {
            "deck": hydrated,
            "status": str(meta.get("status") or "ready"),
            "workspace_id": workspace_id,
            "exam_date": exam_iso,
            "exam_days_left": exam_days_left,
            "heatmap_summary": summary,
        }
    except Exception as exc:
        raise _map_error(exc) from exc


@router.get(
    "/knowledge-sheets/{deck_id}",
    response_model=reading_responses.GetKnowledgeSheetResponse,
    response_model_exclude_none=True,
    operation_id="get_knowledge_sheet_by_id",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_knowledge_sheet_by_id_endpoint(
    deck_id: str,
    exam_date: str | None = Query(default=None, max_length=32),
) -> dict[str, Any]:
    try:
        assert_learning_surface("reading")
        store = _store()
        did = validate_deck_id(deck_id)
        workspace_id = resolve_workspace_id()
        meta = await asyncio.to_thread(get_deck_index, store, did, workspace_id=workspace_id)
        if meta is None:
            raise MaterialNotFound(f"knowledge sheet {did!r} not found")
        primary_mid = str(meta.get("primary_material_id") or "")
        assigned = assigned_reading_material_ids()
        if assigned is not None and primary_mid not in assigned:
            raise PermissionError("This reading material is not assigned to this learning account.")
        assert_learning_material(primary_mid)

        db_path = _db_path()
        hydrated, meta_loaded, summary, exam_iso, exam_days_left = await asyncio.to_thread(
            load_hydrated_deck,
            store,
            db_path,
            primary_mid,
            did,
            workspace_id=workspace_id,
            exam_date=exam_date,
        )
        return {
            "deck": hydrated,
            "status": str(meta_loaded.get("status") or "ready"),
            "workspace_id": workspace_id,
            "exam_date": exam_iso,
            "exam_days_left": exam_days_left,
            "heatmap_summary": summary,
        }
    except Exception as exc:
        raise _map_error(exc) from exc


@router.delete(
    "/materials/{material_id}/knowledge-sheets/{deck_id}",
    response_model=reading_responses.DeleteKnowledgeSheetResponse,
    operation_id="delete_material_knowledge_sheet",
    openapi_extra={"x-contract-surface": "browser"},
)
async def delete_material_knowledge_sheet_endpoint(
    material_id: str,
    deck_id: str,
) -> dict[str, Any]:
    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        assert_learning_material_mutation(material_id)
        store = _store()
        mid = store._validate_id(material_id)
        did = validate_deck_id(deck_id)
        workspace_id = resolve_workspace_id()
        deleted = await asyncio.to_thread(
            delete_deck,
            store,
            mid,
            did,
            workspace_id=workspace_id,
        )
        if not deleted:
            raise MaterialNotFound(f"knowledge sheet {did!r} not found")
        return {"ok": True, "deck_id": did}
    except Exception as exc:
        raise _map_error(exc) from exc
