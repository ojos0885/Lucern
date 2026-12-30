"""Memory v3 API — workbench backend.

Three layers, three modes (update / audit / dedup). Long-running work
is owned by the :mod:`runs` manager so a refresh / nav-away does not
kill it; clients re-attach by polling ``/runs/{id}/events?since=N``.

- ``GET  /overview``                              → all 11 docs' state + L1 backlog
- ``GET  /doc/{layer}/{key}``                     → raw MD
- ``GET  /doc/{layer}/{key}/lines``               → line-numbered view
- ``PUT  /doc/{layer}/{key}``                     → user-edited save
- ``DELETE /doc/{layer}/{key}/entry/{id}``        → drop one entry
- ``POST /runs/start``                            → start update/audit/dedup; returns run_id
- ``GET  /runs/{id}``                             → run state
- ``GET  /runs/{id}/events?since=N``              → SSE-replay events from cursor N
- ``POST /runs/{id}/cancel``                      → cooperative cancellation
- ``POST /runs/{id}/undo``                        → restore latest run write
- ``GET  /runs?layer=L2&key=chat``                → active+recent runs for one doc
- ``GET  /settings``                              → memory: settings subtree
- ``PUT  /settings``                              → save memory: settings subtree
- ``GET  /trace/{surface}``                       → paginated L1 events
- ``DELETE /trace/{surface}/day/{date}``          → drop one day of trace
- ``DELETE /trace/{surface}``                     → drop all trace for a surface
- ``GET  /backup``                                → list v1-migration backup dirs (if any)

The legacy per-mode endpoints (``POST /doc/{layer}/{key}/update`` etc.)
are kept for the moment as thin wrappers that start a run and stream
its events — older clients keep working.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date as date_cls
import json
import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import memory as memory_responses
from deeptutor.api.routers._streaming import StreamingResponse
from deeptutor.api.routers.auth import require_admin
from deeptutor.services.memory import (
    L3_SLOTS,
    SURFACES,
    Surface,
    get_memory_store,
    paths,
)

_ENTRY_ID_RE = re.compile(r"^m_[0-9A-HJKMNP-TV-Z]{26}$")

logger = logging.getLogger(__name__)
router = APIRouter()

Layer = Literal["L2", "L3"]


# ── Helpers ──────────────────────────────────────────────────────────────


def _validate_doc_key(layer: Layer, key: str) -> None:
    if layer == "L2" and key not in SURFACES:
        raise HTTPException(status_code=404, detail=f"unknown surface {key!r}")
    if layer == "L3" and key not in L3_SLOTS:
        raise HTTPException(status_code=404, detail=f"unknown L3 slot {key!r}")


def _validate_layer(layer: str) -> Layer:
    if layer not in {"L2", "L3"}:
        raise HTTPException(status_code=400, detail="layer must be L2 or L3")
    return layer  # type: ignore[return-value]


def _validate_surface(surface: str) -> Surface:
    if surface not in SURFACES:
        raise HTTPException(status_code=404, detail=f"unknown surface {surface!r}")
    return surface  # type: ignore[return-value]


# ── Overview / list ──────────────────────────────────────────────────────


@router.get(
    "/overview",
    response_model=memory_responses.GetOverviewResponse,
    response_model_exclude_unset=True,
)
def get_overview():
    store = get_memory_store()
    rows = [asdict(r) for r in store.overview()]
    backup_dir = paths.backup_root()
    backups: list[str] = []
    if backup_dir.exists():
        backups = sorted(p.name for p in backup_dir.iterdir() if p.is_dir())
    return {"docs": rows, "backups": backups}


@router.get(
    "/resolve_entry/{entry_id}",
    response_model=memory_responses.ResolveEntryResponse,
    response_model_exclude_unset=True,
)
def resolve_entry(entry_id: str):
    """Find which L2 doc owns this entry id.

    L3 docs cite L2 entries by their ``m_<ULID>`` entry id; the workbench
    UI uses this resolver to turn an L3 footnote click into a navigation
    to the right L2 surface + scroll-to anchor.

    Scans the seven L2 mds in order; first hit wins. 404 if no L2 doc
    contains the id (e.g. the entry was deleted or the id is stale).
    """
    if not _ENTRY_ID_RE.match(entry_id):
        raise HTTPException(status_code=400, detail="not a valid entry id")
    from deeptutor.services.memory.document import parse

    for surface in SURFACES:
        path = paths.l2_file(surface)
        if not path.exists():
            continue
        try:
            doc = parse(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 — malformed L2 should not 500 the resolver
            continue
        for entry in doc.all_entries():
            if entry.id == entry_id:
                return {"layer": "L2", "key": surface, "entry_id": entry_id}
    raise HTTPException(status_code=404, detail="entry not found in any L2 doc")


@router.get(
    "/backup",
    response_model=memory_responses.ListBackupsResponse,
    response_model_exclude_unset=True,
)
def list_backups():
    backup_dir = paths.backup_root()
    if not backup_dir.exists():
        return {"backups": []}
    out: list[dict] = []
    for entry in sorted(backup_dir.iterdir()):
        if entry.is_dir():
            files = sorted(p.name for p in entry.iterdir())
            out.append({"name": entry.name, "files": files})
    return {"backups": out}


# ── Doc read / write / delete ────────────────────────────────────────────


@router.get(
    "/doc/{layer}/{key}",
    response_model=memory_responses.GetDocResponse,
    response_model_exclude_unset=True,
)
def get_doc(layer: str, key: str):
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    return {"layer": lyr, "key": key, "content": get_memory_store().read_raw(lyr, key)}


class DocWriteRequest(BaseModel):
    content: str


@router.put(
    "/doc/{layer}/{key}",
    response_model=memory_responses.PutDocResponse,
    response_model_exclude_unset=True,
)
async def put_doc(layer: str, key: str, payload: DocWriteRequest):
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    try:
        await get_memory_store().overwrite_doc(lyr, key, payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"layer": lyr, "key": key, "saved": True}


class EntryCreateRequest(BaseModel):
    text: str
    section: str = ""


class EntryPatchRequest(BaseModel):
    text: str
    section: str | None = None


@router.post(
    "/doc/{layer}/{key}/entry",
    response_model=memory_responses.CreateDocEntryResponse,
    response_model_exclude_unset=True,
)
async def create_doc_entry(layer: str, key: str, payload: EntryCreateRequest):
    """R73 P2-1: Add a human-readable memory bullet (including L3/preferences) safely under lock."""
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    from deeptutor.services.memory.consolidator.runs import get_run_manager

    if get_run_manager().active_for(lyr, key) is not None:
        raise HTTPException(
            status_code=409,
            detail="a consolidator run is active on this doc; wait or cancel before editing",
        )
    try:
        entry = await get_memory_store().add_entry(
            lyr, key, text=payload.text, section=payload.section
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"layer": lyr, "key": key, "entry": entry}


@router.patch(
    "/doc/{layer}/{key}/entry/{entry_id}",
    response_model=memory_responses.UpdateDocEntryResponse,
    response_model_exclude_unset=True,
)
async def update_doc_entry(layer: str, key: str, entry_id: str, payload: EntryPatchRequest):
    """R73 P2-1: Edit a single memory bullet inline while preserving refs and handwritten bullets."""
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    from deeptutor.services.memory.consolidator.runs import get_run_manager

    if get_run_manager().active_for(lyr, key) is not None:
        raise HTTPException(
            status_code=409,
            detail="a consolidator run is active on this doc; wait or cancel before editing",
        )
    try:
        updated = await get_memory_store().update_entry(
            lyr, key, entry_id, text=payload.text, section=payload.section
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="entry not found")
    return {"layer": lyr, "key": key, "entry": updated}


@router.delete(
    "/doc/{layer}/{key}/entry/{entry_id}",
    response_model=memory_responses.DeleteEntryResponse,
    response_model_exclude_unset=True,
)
async def delete_entry(layer: str, key: str, entry_id: str):
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    from deeptutor.services.memory.consolidator.runs import get_run_manager

    if get_run_manager().active_for(lyr, key) is not None:
        raise HTTPException(
            status_code=409,
            detail="a consolidator run is active on this doc; wait or cancel before editing",
        )
    ok = await get_memory_store().delete_entry(lyr, key, entry_id)
    if not ok:
        raise HTTPException(status_code=404, detail="entry not found")
    return {"layer": lyr, "key": key, "deleted": entry_id}


@router.post(
    "/doc/{layer}/{key}/reset",
    response_model=memory_responses.ResetDocResponse,
    response_model_exclude_unset=True,
)
def reset_doc(layer: str, key: str):
    """Wipe the doc + its meta sidecar so the next update starts fresh.

    Destructive — the caller has confirmed. After this returns the .md
    file is gone *and* the ``seen_entity_refs`` set is cleared, so a
    subsequent ``run_update`` re-ingests every L1 entity instead of
    treating them as already-seen.

    Refuses while a consolidator run is active on this doc; the caller
    can cancel first.
    """
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)

    from deeptutor.services.memory.consolidator.runs import get_run_manager

    if get_run_manager().active_for(lyr, key) is not None:
        raise HTTPException(
            status_code=409,
            detail="cancel the active run before resetting this doc",
        )

    from deeptutor.services.memory.consolidator import meta as meta_mod

    doc_path = paths.l2_file(key) if lyr == "L2" else paths.l3_file(key)  # type: ignore[arg-type]
    meta_path = (
        meta_mod.l2_meta_path(key)  # type: ignore[arg-type]
        if lyr == "L2"
        else meta_mod.l3_meta_path(key)  # type: ignore[arg-type]
    )

    removed_doc = False
    removed_meta = False
    try:
        if doc_path.exists():
            doc_path.unlink()
            removed_doc = True
        if meta_path.exists():
            meta_path.unlink()
            removed_meta = True
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"reset failed: {exc}") from exc

    return {
        "layer": lyr,
        "key": key,
        "reset": True,
        "removed_doc": removed_doc,
        "removed_meta": removed_meta,
    }


# ── Doc update (SSE-streamed consolidator) ───────────────────────────────


class LLMSelectionPayload(BaseModel):
    profile_id: str
    model_id: str


class RunStartRequest(BaseModel):
    layer: str
    key: str
    mode: Literal["update", "audit", "dedup", "merge"]
    language: str = "en"
    budget: int | None = None
    iterations: int | None = None
    llm_selection: LLMSelectionPayload | None = None


def _runner_for(req: RunStartRequest):
    """Return an ``async on_event → None`` runner for the requested mode."""
    from deeptutor.services.memory.consolidator import (
        run_audit,
        run_dedup,
        run_merge,
        run_update,
    )

    selection = (
        {"profile_id": req.llm_selection.profile_id, "model_id": req.llm_selection.model_id}
        if req.llm_selection
        else None
    )

    if req.mode == "update":

        async def go(on_event):
            await run_update(
                req.layer,
                req.key,
                language=req.language,
                budget=req.budget,
                llm_selection=selection,
                on_event=on_event,
            )

        return go
    if req.mode == "audit":

        async def go(on_event):
            await run_audit(
                req.layer,
                req.key,
                language=req.language,
                budget=req.budget,
                llm_selection=selection,
                on_event=on_event,
            )

        return go
    if req.mode == "dedup":

        async def go(on_event):
            await run_dedup(
                req.layer,
                req.key,
                language=req.language,
                iterations=req.iterations,
                llm_selection=selection,
                on_event=on_event,
            )

        return go
    if req.mode == "merge":

        async def go(on_event):
            await run_merge(
                req.layer,
                req.key,
                language=req.language,
                on_event=on_event,
            )

        return go
    raise HTTPException(status_code=400, detail=f"unknown mode {req.mode!r}")


@router.post(
    "/runs/start",
    response_model=memory_responses.StartRunResponse,
    response_model_exclude_unset=True,
)
async def start_run(req: RunStartRequest):
    """Start one consolidator mode and return a run handle.

    The run survives client disconnects; reconnect via
    ``GET /runs/{id}/events?since=N``.
    """
    lyr = _validate_layer(req.layer)
    _validate_doc_key(lyr, req.key)
    if lyr == "L3" and req.key == "preferences" and req.mode not in ("dedup", "merge"):
        raise HTTPException(
            status_code=405,
            detail="preferences is written by the write_memory tool, not consolidated",
        )
    from deeptutor.services.memory.consolidator.runs import (
        RunBusyError,
        get_run_manager,
    )

    manager = get_run_manager()
    runner = _runner_for(req)
    selection = (
        {"profile_id": req.llm_selection.profile_id, "model_id": req.llm_selection.model_id}
        if req.llm_selection
        else None
    )
    try:
        run = await manager.start(
            layer=lyr,
            key=req.key,
            mode=req.mode,
            runner=runner,
            params={
                "budget": req.budget,
                "iterations": req.iterations,
                "language": req.language,
                "llm_selection": selection,
            },
            language=req.language,
        )
    except RunBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return run.to_dict()


@router.get(
    "/runs/{run_id}",
    response_model=memory_responses.GetRunResponse,
    response_model_exclude_unset=True,
)
def get_run(run_id: str):
    from deeptutor.services.memory.consolidator.runs import get_run_manager

    run = get_run_manager().get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="unknown run_id")
    return run.to_dict()


@router.post(
    "/runs/{run_id}/cancel",
    response_model=memory_responses.CancelRunResponse,
    response_model_exclude_unset=True,
)
async def cancel_run(run_id: str):
    from deeptutor.services.memory.consolidator.runs import get_run_manager

    ok = await get_run_manager().cancel(run_id)
    if not ok:
        raise HTTPException(status_code=409, detail="not active")
    return {"run_id": run_id, "cancelled": True}


@router.post(
    "/runs/{run_id}/undo",
    response_model=memory_responses.UndoRunEditResponse,
    response_model_exclude_unset=True,
)
async def undo_run_edit(run_id: str):
    from deeptutor.services.memory.consolidator.runs import (
        RunBusyError,
        get_run_manager,
    )

    manager = get_run_manager()
    try:
        event = await manager.undo_last(run_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown run_id")
    except RunBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if event is None:
        raise HTTPException(status_code=409, detail="nothing to undo")
    run = manager.get(run_id)
    return {
        "run_id": run_id,
        "undone": True,
        "undo_count": len(run.undo_stack) if run else 0,
        "event": {"seq": event.seq, "ts": event.ts, **event.payload},
    }


@router.get(
    "/runs", response_model=memory_responses.ListRunsResponse, response_model_exclude_unset=True
)
def list_runs(layer: str | None = None, key: str | None = None):
    from deeptutor.services.memory.consolidator.runs import get_run_manager

    lyr = _validate_layer(layer) if layer is not None else None
    if lyr and key is not None:
        _validate_doc_key(lyr, key)
    runs = get_run_manager().list_for(layer=lyr, key=key)
    return {"runs": [r.to_dict() for r in runs]}


@router.get(
    "/runs/{run_id}/events",
    response_class=WireResponse,
    responses=media_response("text/event-stream"),
)
async def stream_run_events(run_id: str, since: int = 0):
    """SSE-replay events from the next sequence cursor until the run ends.

    Reconnecting after a refresh: pass ``last_seen_seq + 1``. The manager
    replays the buffered tail, then blocks on new events until the run reaches
    a terminal state.
    """
    from deeptutor.services.memory.consolidator.runs import get_run_manager

    manager = get_run_manager()
    run = manager.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="unknown run_id")

    async def producer():
        cursor = max(0, since)
        # Initial backfill (if any) is delivered as a batch up front.
        while True:
            events = await manager.wait_for_events(run, since=cursor)
            for ev in events:
                yield (
                    "data: "
                    + json.dumps(
                        {"seq": ev.seq, "ts": ev.ts, **ev.payload},
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                cursor = max(cursor, ev.seq + 1)
            if not run.active:
                # Drain any final events that arrived between wait return and now.
                final = [event for event in run.events if event.seq >= cursor]
                for ev in final:
                    yield (
                        "data: "
                        + json.dumps(
                            {"seq": ev.seq, "ts": ev.ts, **ev.payload},
                            ensure_ascii=False,
                        )
                        + "\n\n"
                    )
                break

    return StreamingResponse(producer(), media_type="text/event-stream")


# ── Legacy per-mode endpoints (kept as thin wrappers over /runs/start) ──


def _legacy_run_stream(req: RunStartRequest) -> StreamingResponse:
    """Old contract: POST /doc/{layer}/{key}/<mode> streams events inline."""
    from deeptutor.services.memory.consolidator.runs import (
        RunBusyError,
        get_run_manager,
    )

    async def producer():
        manager = get_run_manager()
        runner = _runner_for(req)
        selection = (
            {"profile_id": req.llm_selection.profile_id, "model_id": req.llm_selection.model_id}
            if req.llm_selection
            else None
        )
        try:
            run = await manager.start(
                layer=req.layer,
                key=req.key,
                mode=req.mode,
                runner=runner,
                params={
                    "budget": req.budget,
                    "iterations": req.iterations,
                    "language": req.language,
                    "llm_selection": selection,
                },
                language=req.language,
            )
        except RunBusyError as exc:
            yield (
                "data: "
                + json.dumps({"stage": "error", "message": str(exc)}, ensure_ascii=False)
                + "\n\n"
            )
            return
        cursor = 0
        while True:
            events = await manager.wait_for_events(run, since=cursor)
            for ev in events:
                yield (
                    "data: "
                    + json.dumps({**ev.payload, "seq": ev.seq}, ensure_ascii=False)
                    + "\n\n"
                )
                cursor = ev.seq + 1
            if not run.active:
                break

    return StreamingResponse(producer(), media_type="text/event-stream")


class UpdateRequest(BaseModel):
    language: str = "en"
    budget: int | None = None
    llm_selection: LLMSelectionPayload | None = None


class AuditRequest(BaseModel):
    language: str = "en"
    budget: int | None = None
    llm_selection: LLMSelectionPayload | None = None


class DedupRequest(BaseModel):
    language: str = "en"
    iterations: int | None = None
    llm_selection: LLMSelectionPayload | None = None


@router.post(
    "/doc/{layer}/{key}/update",
    response_class=WireResponse,
    responses=media_response("text/event-stream"),
)
def update_doc(layer: str, key: str, payload: UpdateRequest | None = None):
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    req = RunStartRequest(
        layer=lyr,
        key=key,
        mode="update",
        language=(payload.language if payload else "en") or "en",
        budget=payload.budget if payload else None,
        llm_selection=payload.llm_selection if payload else None,
    )
    return _legacy_run_stream(req)


@router.post(
    "/doc/{layer}/{key}/audit",
    response_class=WireResponse,
    responses=media_response("text/event-stream"),
)
def audit_doc(layer: str, key: str, payload: AuditRequest | None = None):
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    req = RunStartRequest(
        layer=lyr,
        key=key,
        mode="audit",
        language=(payload.language if payload else "en") or "en",
        budget=payload.budget if payload else None,
        llm_selection=payload.llm_selection if payload else None,
    )
    return _legacy_run_stream(req)


@router.post(
    "/doc/{layer}/{key}/dedup",
    response_class=WireResponse,
    responses=media_response("text/event-stream"),
)
def dedup_doc(layer: str, key: str, payload: DedupRequest | None = None):
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    req = RunStartRequest(
        layer=lyr,
        key=key,
        mode="dedup",
        language=(payload.language if payload else "en") or "en",
        iterations=payload.iterations if payload else None,
        llm_selection=payload.llm_selection if payload else None,
    )
    return _legacy_run_stream(req)


@router.get(
    "/doc/{layer}/{key}/lines",
    response_model=memory_responses.GetDocLinesResponse,
    response_model_exclude_unset=True,
)
def get_doc_lines(layer: str, key: str):
    """Return the line-numbered, footnote-stripped view of a doc.

    Used by the workbench's "show line numbers" toggle so the same line
    indices the audit/dedup LLMs see are visible to the user. Footnote
    block is omitted because edit ops never reference it directly.
    """
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    from deeptutor.services.memory.consolidator.line_doc import render_view
    from deeptutor.services.memory.document import Document, parse

    raw = get_memory_store().read_raw(lyr, key)
    doc = parse(raw) if raw else Document(title=_default_title(lyr, key))
    view = render_view(doc)
    return {
        "layer": lyr,
        "key": key,
        "lines": [
            {
                "number": line.number,
                "kind": line.kind,
                "text": line.display_text,
                "entry_id": line.entry_id,
                "section": line.section,
            }
            for line in view.lines
        ],
    }


# ── Settings ────────────────────────────────────────────────────────────


@router.get(
    "/settings",
    response_model=memory_responses.GetMemorySettingsEndpointResponse,
    response_model_exclude_unset=True,
)
def get_memory_settings_endpoint():
    """Return the current ``memory:`` subtree (defaults merged in)."""
    from deeptutor.services.memory.settings import memory_settings_dict

    return memory_settings_dict()


@router.put(
    "/settings",
    dependencies=[Depends(require_admin)],
    response_model=memory_responses.PutMemorySettingsResponse,
    response_model_exclude_unset=True,
)
def put_memory_settings(payload: dict):
    """Merge the payload into the ``memory:`` subtree and persist."""
    from deeptutor.services.memory.settings import (
        memory_settings_dict,
        save_memory_settings,
    )

    save_memory_settings(payload)
    return memory_settings_dict()


def _default_title(layer: str, key: str) -> str:
    if layer == "L2":
        return f"{key} memory"
    return {
        "recent": "Recent summary",
        "profile": "User profile",
        "scope": "Knowledge scope",
        "preferences": "Preferences",
    }.get(key, f"{key} memory")


class ApplyOpsRequest(BaseModel):
    ops: list[dict]


@router.post(
    "/doc/{layer}/{key}/apply",
    response_model=memory_responses.ApplyDocOpsResponse,
    response_model_exclude_unset=True,
)
async def apply_doc_ops(layer: str, key: str, payload: ApplyOpsRequest):
    """Commit a list of previously-previewed ops to a doc atomically."""
    lyr = _validate_layer(layer)
    _validate_doc_key(lyr, key)
    if lyr == "L3" and key == "preferences":
        raise HTTPException(
            status_code=405,
            detail="preferences is written by the write_memory tool, not consolidated",
        )
    if not payload.ops:
        return {"accepted": True, "reason": "no ops to apply", "results": []}

    report = await get_memory_store().apply_ops_payload(lyr, key, payload.ops)
    return {
        "accepted": report.accepted,
        "reason": report.reason,
        "results": [
            {
                "status": r.status,
                "entry_id": r.entry_id,
                "detail": r.detail,
            }
            for r in report.results
        ],
    }


# ── Trace browser ────────────────────────────────────────────────────────


@router.get(
    "/trace/{surface}",
    response_model=memory_responses.GetTraceResponse,
    response_model_exclude_unset=True,
)
def get_trace(surface: str, limit: int = 200, offset: int = 0):
    surf = _validate_surface(surface)
    from deeptutor.services.memory.trace import iter_since

    events = []
    for i, event in enumerate(iter_since(surf)):
        if i < offset:
            continue
        if len(events) >= max(1, min(limit, 1000)):
            break
        events.append(asdict(event))
    return {"surface": surf, "events": events, "offset": offset, "limit": limit}


@router.delete(
    "/trace/{surface}",
    response_model=memory_responses.ClearTraceResponse,
    response_model_exclude_unset=True,
)
def clear_trace(surface: str):
    surf = _validate_surface(surface)
    removed = 0
    for path in paths.trace_dir(surf).glob("*.jsonl"):
        try:
            path.unlink()
            removed += 1
        except OSError:
            continue
    return {"surface": surf, "removed_files": removed}


@router.delete(
    "/trace/{surface}/day/{day}",
    response_model=memory_responses.ClearTraceDayResponse,
    response_model_exclude_unset=True,
)
def clear_trace_day(surface: str, day: str):
    surf = _validate_surface(surface)
    try:
        parsed = date_cls.fromisoformat(day)
    except ValueError:
        raise HTTPException(status_code=400, detail="day must be YYYY-MM-DD")
    path = paths.trace_file(surf, parsed)
    if not path.exists():
        raise HTTPException(status_code=404, detail="no trace for that day")
    try:
        path.unlink()
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return {"surface": surf, "day": day, "deleted": True}


# ── Snapshot (L1 workspace mirror) ───────────────────────────────────────


@router.get(
    "/snapshot/{surface}",
    response_model=memory_responses.GetSnapshotResponse,
    response_model_exclude_unset=True,
)
def get_snapshot(surface: str):
    """Return the current entity list for ``surface`` from workspace.

    Snapshot is always derived live from workspace at call time. The response
    also includes ``pending_changes`` — the diff vs the last persisted state.
    Refresh commits these pending changes into ``changes.jsonl``.
    """
    surf = _validate_surface(surface)
    from deeptutor.services.memory import snapshot as snap

    entities = snap.read_snapshot(surf)
    pending = snap.pending_changes(surf, entities)
    state = snap.current_state(surf)
    return {
        "surface": surf,
        "entities": [e.to_dict() for e in entities],
        "last_refresh": state.get("last_refresh"),
        "pending_changes": [c.to_dict() for c in pending],
    }


@router.post(
    "/snapshot/{surface}/refresh",
    response_model=memory_responses.RefreshSnapshotResponse,
    response_model_exclude_unset=True,
)
def refresh_snapshot(surface: str):
    """Reconcile persisted state with current workspace; record diffs."""
    surf = _validate_surface(surface)
    from deeptutor.services.memory import snapshot as snap

    changes = snap.refresh_snapshot(surf)
    state = snap.current_state(surf)
    return {
        "surface": surf,
        "changes": [c.to_dict() for c in changes],
        "last_refresh": state.get("last_refresh"),
    }


@router.get(
    "/snapshot/{surface}/changes",
    response_model=memory_responses.GetChangesResponse,
    response_model_exclude_unset=True,
)
def get_changes(surface: str, limit: int = 200, offset: int = 0):
    surf = _validate_surface(surface)
    from deeptutor.services.memory import snapshot as snap

    entries = snap.read_changes(surf, limit=limit, offset=offset)
    return {
        "surface": surf,
        "changes": [c.to_dict() for c in entries],
        "limit": limit,
        "offset": offset,
    }


@router.delete(
    "/snapshot/{surface}/changes",
    response_model=memory_responses.ClearSnapshotChangesResponse,
    response_model_exclude_unset=True,
)
def clear_snapshot_changes(surface: str):
    surf = _validate_surface(surface)
    from deeptutor.services.memory import snapshot as snap

    snap.clear_changes(surf)
    return {"surface": surf, "cleared": True}


# ── Bi-Temporal Cognitive Evolution Graph (Graphiti-inspired) ────────────


class TemporalCognitiveRecordRequest(BaseModel):
    concept_label: str
    epistemic_state: Literal["misconception", "fragile", "mastered"]
    summary: str
    surface: Surface = "quiz"
    concept_key: str | None = None
    evidence_ref: str = ""
    valid_from: str | None = None


@router.get(
    "/temporal",
    response_model=memory_responses.GetTemporalCognitionResponse,
    response_model_exclude_unset=True,
)
async def get_temporal_cognition(sync: bool = False):
    """Return bi-temporal cognitive evolution edges and breakthrough statistics.

    Read-only by default so repeated GET requests never mutate temporal_cognition.json.
    """
    import asyncio

    from deeptutor.services.memory.temporal_cognition import (
        get_temporal_cognition_snapshot,
    )

    return await asyncio.to_thread(
        get_temporal_cognition_snapshot,
        sync_learning=sync,
        persist_sync=False,
    )


@router.post(
    "/temporal",
    response_model=memory_responses.PostTemporalCognitionResponse,
    response_model_exclude_unset=True,
)
async def post_temporal_cognition(payload: TemporalCognitiveRecordRequest):
    """Record a learner epistemic state transition, preserving invalidated history."""
    import asyncio

    from deeptutor.services.memory.temporal_cognition import record_cognitive_state

    if payload.valid_from is not None and not payload.valid_from.strip():
        raise HTTPException(status_code=400, detail="Invalid temporal evidence timestamp")
    try:
        return await asyncio.to_thread(
            record_cognitive_state,
            concept_label=payload.concept_label,
            epistemic_state=payload.epistemic_state,
            summary=payload.summary,
            surface=payload.surface,
            concept_key=payload.concept_key,
            evidence_ref=payload.evidence_ref,
            valid_from=payload.valid_from,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ── Recording pause switch & lossless blindspot ledger (R73 P2-1) ────────


class RecordingStateRequest(BaseModel):
    paused: bool


@router.get(
    "/recording",
    response_model=memory_responses.GetMemoryRecordingResponse,
    response_model_exclude_unset=True,
)
def get_memory_recording():
    """Return this tenant's memory recording pause state."""
    from deeptutor.services.memory.recording import get_recording_state

    return get_recording_state()


@router.put(
    "/recording",
    response_model=memory_responses.PutMemoryRecordingResponse,
    response_model_exclude_unset=True,
)
def put_memory_recording(payload: RecordingStateRequest):
    """Pause or resume automatic memory recording across all 8 write channels."""
    from deeptutor.services.memory.recording import set_recording_state

    return set_recording_state(paused=payload.paused)


class BlindspotTagRequest(BaseModel):
    tag: str
    reason: str = "mastered"


@router.get(
    "/blindspots",
    response_model=memory_responses.GetMemoryBlindspotsResponse,
    response_model_exclude_unset=True,
)
async def get_memory_blindspots():
    """Return active + dismissed blindspots for transparent learner control."""
    import asyncio

    from deeptutor.services.cognition.memory_claims import MemoryScope
    from deeptutor.services.cognition.memory_rewrite import visible_memory_audits
    from deeptutor.services.practice.closed_loop_engine import (
        list_active_blindspots,
        list_dismissed_blindspots,
    )
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    scope = MemoryScope.current()
    db_path = get_sqlite_session_store().db_path
    active = await asyncio.to_thread(
        list_active_blindspots, db_path, limit=20, allowed_material_ids=scope.allowed_materials
    )
    dismissed = (
        await asyncio.to_thread(list_dismissed_blindspots, db_path)
        if scope.allowed_materials is None
        else []
    )
    return {
        "active": active,
        "dismissed": dismissed,
        "memory_audits": await asyncio.to_thread(visible_memory_audits, scope),
    }


@router.post(
    "/blindspots/dismiss",
    response_model=memory_responses.DismissMemoryBlindspotResponse,
    response_model_exclude_unset=True,
)
async def dismiss_memory_blindspot(payload: BlindspotTagRequest):
    """Mark a blindspot mastered/dismissed without mutating FSRS scheduling state."""
    import asyncio

    from deeptutor.services.practice.closed_loop_engine import dismiss_blindspot_tag
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    db_path = get_sqlite_session_store().db_path
    try:
        item = await asyncio.to_thread(
            dismiss_blindspot_tag, db_path, payload.tag, reason=payload.reason
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "dismissed": item}


@router.post(
    "/blindspots/restore",
    response_model=memory_responses.RestoreMemoryBlindspotResponse,
    response_model_exclude_unset=True,
)
async def restore_memory_blindspot(payload: BlindspotTagRequest):
    """Restore a previously dismissed blindspot back into active awareness."""
    import asyncio

    from deeptutor.services.practice.closed_loop_engine import restore_dismissed_blindspot_tag
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    db_path = get_sqlite_session_store().db_path
    restored = await asyncio.to_thread(restore_dismissed_blindspot_tag, db_path, payload.tag)
    return {"ok": True, "restored": restored, "tag": payload.tag}


@router.get(
    "/core-card",
    response_model=memory_responses.CoreMemoryCardResponse,
    response_model_exclude_unset=True,
)
async def get_core_memory_card(
    path_id: str = "",
    subject_id: str = "",
    language: Literal["zh", "en"] = "zh",
):
    """Return the deterministic <=120-char dynamic CoreMemoryCard for the current learner."""
    import asyncio

    from deeptutor.services.cognition.memory_claims import MemoryScope
    from deeptutor.services.cognition.memory_prompt import compile_core_memory_card

    scope = MemoryScope.current()
    card = await asyncio.to_thread(
        compile_core_memory_card,
        scope,
        subject_id=subject_id,
        path_id=path_id,
        max_chars=120,
        language=language,
    )
    payload = asdict(card)
    payload["weak_spots"] = list(card.weak_spots)
    return payload
