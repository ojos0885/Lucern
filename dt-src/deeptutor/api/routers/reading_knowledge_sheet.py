"""Knowledge Sheet Engine HTTP & Skeleton-First SSE endpoints mounted under ``/api/reading``."""

from __future__ import annotations

import asyncio
from asyncio import Queue, create_task
from dataclasses import dataclass, field
import hashlib
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import reading as reading_responses
from deeptutor.api.routers._streaming import StreamingResponse, stream_disconnected
from deeptutor.multi_user.context import current_account_id
from deeptutor.multi_user.learning_access import (
    assert_learning_material,
    assert_learning_material_mutation,
    assert_learning_surface,
    assigned_reading_material_ids,
)
from deeptutor.reading.concept_map import _parse_exam_target
from deeptutor.reading.knowledge_sheet import (
    KnowledgeSheetConflict,
    apply_overrides_patch,
    assert_sheet_access,
    clear_partial_resume_state,
    delete_deck,
    expand_branch_with_occ,
    find_reusable_deck,
    get_deck_index,
    list_material_decks,
    list_snapshots,
    load_hydrated_deck,
    load_partial_resume_state,
    load_raw_ai_base_deck,
    resolve_workspace_id,
    rollback_overrides_snapshot,
    save_deck,
    save_partial_resume_state,
    validate_deck_id,
)
from deeptutor.reading.knowledge_sheet_extractor import (
    build_legacy_resume_state,
    compute_scope_hash,
    extract_knowledge_sheet_deck,
    make_deck_id,
    resolve_effective_scope,
    run_stage0_precheck,
)
from deeptutor.reading.models import MaterialNotFound, ReadingError
from deeptutor.reading.store import ReadingStore

logger = logging.getLogger(__name__)

router = APIRouter()

HEARTBEAT_INTERVAL_SECONDS = 12.0
DISCONNECT_POLL_SECONDS = 0.5
# ``no-transform`` prevents Next.js / proxy gzip middleware from buffering small
# SSE frames (skeleton / stage / heartbeat) in a 16 KB compression window.
_SSE_HEADERS: dict[str, str] = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
}


class SheetWriteModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class KnowledgeSheetScopeRequest(SheetWriteModel):
    mode: Literal["full", "pages", "chapters", "current_chapter"] = "full"
    page_range: tuple[int, int] | None = None
    subject_id: (
        Literal[
            "general",
            "j_math",
            "h_math",
            "u_calc",
            "u_linalg",
            "u_prob",
            "j_phys",
            "h_phys",
            "j_chem",
            "h_chem",
            "h_bio",
            "cs",
            "econ",
            "history",
            "law",
            "med",
        ]
        | None
    ) = None
    toc_node_ids: list[str] = Field(default_factory=list, max_length=64)
    include_front_matter: bool = False
    current_locator: int | None = Field(default=None, ge=1)


class KnowledgeSheetExtraSourceRequest(SheetWriteModel):
    material_id: str = Field(min_length=4, max_length=80)
    role: Literal["textbook", "slides", "notes", "mistakes"] = "notes"


class StreamKnowledgeSheetRequest(SheetWriteModel):
    scope: KnowledgeSheetScopeRequest = Field(default_factory=KnowledgeSheetScopeRequest)
    extra_sources: list[KnowledgeSheetExtraSourceRequest] = Field(
        default_factory=list, max_length=12
    )
    aspect_target: Literal["a4_landscape", "a3_poster", "infinite_canvas"] = "a4_landscape"
    preferred_archetype: Literal[
        "auto",
        "brace_taxonomy",
        "axiom_derivation",
        "contrast_matrix",
        "decision_router",
        "pathway_web",
        "chrono_causal_lane",
    ] = "auto"
    language: str = Field(default="zh", max_length=16)
    exam_date: str | None = Field(default=None, max_length=32)
    enable_figures: bool = True
    force_rebuild: bool = False
    rebuild_deck_id: str | None = Field(default=None, max_length=64)
    current_locator: int | None = Field(default=None, ge=1)
    resume_partial: bool = False


class FigureCandidateInput(SheetWriteModel):
    locator: int = Field(ge=1, strict=True)
    bboxNorm: list[float] = Field(min_length=4, max_length=4)
    caption: str | None = Field(default=None, max_length=180)
    score: float | None = Field(default=None, ge=0, le=1)


class FigureOverrideInput(SheetWriteModel):
    track: Literal["visual_asset", "zero_vlm", "vlm", "user_manual", "inline_svg_schematic"]
    assetId: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    materialId: str | None = Field(default=None, max_length=80)
    locator: int | None = Field(default=None, ge=1, strict=True)
    bboxNorm: list[float] | None = Field(default=None, min_length=4, max_length=4)
    caption: str | None = Field(default=None, max_length=180)
    figureLabel: str | None = Field(default=None, max_length=32)
    confidence: float | None = Field(default=None, ge=0, le=1)
    placement: Literal["right_rail", "inline_below", "side_card"] | None = None
    candidateAlternatives: list[FigureCandidateInput] | None = Field(default=None, max_length=5)

    @model_validator(mode="after")
    def validate_crop(self):
        from deeptutor.reading.knowledge_sheet import _sanitize_figure_override

        if _sanitize_figure_override(self.model_dump(exclude_none=True)) is None:
            raise ValueError("Invalid figure reference or crop")
        return self


class EditedSlotsInput(SheetWriteModel):
    features: list[str] = Field(default_factory=list, max_length=6)
    laws: list[str] = Field(default_factory=list, max_length=8)
    corollaries: list[str] = Field(default_factory=list, max_length=8)
    specialCases: list[str] = Field(default_factory=list, max_length=6)
    applications: list[str] = Field(default_factory=list, max_length=6)


class NodePatchInput(SheetWriteModel):
    titleOverride: str | None = Field(default=None, max_length=140)
    subtitleOverride: str | None = Field(default=None, max_length=140)
    collapsed: bool | None = None
    hidden: bool | None = None
    orderIndex: int | None = Field(default=None, ge=0)
    editedSlots: EditedSlotsInput | None = None
    redlineOverride: str | None = Field(default=None, max_length=280)
    customNote: str | None = Field(default=None, max_length=600)
    figureOverride: FigureOverrideInput | None = None
    pinnedMistakeIds: list[int] | None = Field(default=None, max_length=10)


class ArchivedPatchInput(NodePatchInput):
    migratedFrom: str | None = None
    updatedAt: str | None = None


class ArchivedNoteInput(SheetWriteModel):
    originalNodeId: str = Field(min_length=1, max_length=64)
    originalTitle: str | None = None
    patch: ArchivedPatchInput
    detachedAt: str


class DetachedOverrideAction(SheetWriteModel):
    action: Literal["restore", "clear", "clear_all"]
    original_node_id: str = Field(default="", max_length=64)
    target_node_id: str = Field(default="", max_length=64)


class PatchOverridesRequest(SheetWriteModel):
    nodes: dict[str, NodePatchInput | None] = Field(default_factory=dict)
    page_order: list[str] | None = None
    expected_version: int | None = Field(default=None, ge=1)
    detached_overrides: list[ArchivedNoteInput] | None = Field(default=None, max_length=100)
    detached_action: DetachedOverrideAction | None = None
    label: str = Field(default="manual_edit", max_length=64)


class RollbackSnapshotRequest(SheetWriteModel):
    expected_seq: int = Field(ge=1, strict=True)
    expected_version: int = Field(ge=1, strict=True)
    snapshot_id: str = Field(pattern=r"^snap_(?:00[1-9]|010)$")


class ExpandBranchRequest(SheetWriteModel):
    page_id: str = Field(min_length=2, max_length=48)
    target_node_id: str = Field(min_length=2, max_length=64)
    instruction: str = Field(min_length=1, max_length=1000)
    extra_source_ids: list[str] = Field(default_factory=list, max_length=8)
    depth_delta: int = Field(default=1, ge=1, le=2)
    include_examples: bool = True
    include_figures: bool = True
    mode: Literal["model", "template"] = "model"
    client_ai_rev: int = Field(ge=1)


class StageSheetCardItem(SheetWriteModel):
    node_id: str = Field(min_length=1, max_length=64)
    item_kind: Literal["formula", "redline", "cloze", "node"] = "node"
    question: str = Field(min_length=1, max_length=2000)
    correct_answer: str = Field(min_length=1, max_length=1000)
    explanation: str = Field(default="", max_length=3000)
    source_excerpt: str = Field(default="", max_length=2000)
    locator: int = Field(default=0, ge=0)


class StageSheetCardsRequest(SheetWriteModel):
    items: list[StageSheetCardItem] = Field(min_length=1, max_length=30)
    language: str = Field(default="zh", max_length=16)


class SaveSheetOutcomeRequest(SheetWriteModel):
    title: str = Field(default="", max_length=240)
    page_ids: list[str] = Field(default_factory=list, max_length=24)
    include_clozes: bool = True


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
    if isinstance(exc, KnowledgeSheetConflict):
        return HTTPException(
            status_code=409,
            detail={
                "code": "ai_rev_conflict",
                "message": str(exc),
                "client_ai_rev": exc.client_ai_rev,
                "current_ai_rev": exc.current_ai_rev,
                "meta": exc.meta,
            },
        )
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
    key: tuple[str, ...]
    deck_id: str
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    subscribers: set[Queue[tuple[str, dict[str, Any]] | None]] = field(default_factory=set)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    finished: bool = False
    task: asyncio.Task[None] | None = None

    async def publish(self, event_name: str, payload: dict[str, Any]) -> None:
        item = (event_name, payload)
        self.events.append(item)
        for q in list(self.subscribers):
            q.put_nowait(item)

    async def finish(self) -> None:
        self.finished = True
        for q in list(self.subscribers):
            q.put_nowait(None)


_INFLIGHT: dict[tuple[str, ...], _InflightFlight] = {}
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
    explicit_scope: bool = False,
    current_locator: int | None = None,
    resume_state: dict[str, Any] | None = None,
    legacy_resume_deck: dict[str, Any] | None = None,
) -> None:
    started = time.perf_counter()
    partial_saved = False
    saved_deck_id: str | None = None
    try:

        async def _on_event(ev: str, data: dict[str, Any]) -> None:
            await flight.publish(ev, data)

        effective_resume_state = resume_state
        if (
            payload.resume_partial
            and effective_resume_state is None
            and legacy_resume_deck is not None
        ):
            try:
                legacy_stage0 = await asyncio.to_thread(
                    run_stage0_precheck,
                    store,
                    material_id,
                    scope=payload.scope.model_dump(),
                    language=payload.language,
                    extra_sources=[s.model_dump() for s in payload.extra_sources],
                    eager_all_pages=False,
                    current_locator=current_locator if explicit_scope else None,
                    explicit_scope=True,
                )
                effective_resume_state = build_legacy_resume_state(
                    legacy_resume_deck,
                    legacy_stage0,
                    preferred_archetype=payload.preferred_archetype,
                )
            except Exception:
                effective_resume_state = None

        partial_state_out: dict[str, Any] = {}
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
            current_locator=current_locator,
            explicit_scope=explicit_scope,
            resume_state=effective_resume_state,
            partial_state_out=partial_state_out,
        )

        if status == "error":
            zh = str(payload.language or "zh").lower().startswith("zh")
            report_dict = _report if isinstance(_report, dict) else {}
            timed_out = bool(
                report_dict.get("budget_exhausted") or report_dict.get("stage_timeouts")
            )
            if timed_out:
                err_code = "generation_timeout"
                err_msg = (
                    "生成超时：模型响应过慢或达到时间预算上限，请稍后重试或按章节/页码范围分批生成。"
                    if zh
                    else "Generation timed out before branches completed. Retry or generate a smaller chapter/page range."
                )
            else:
                err_code = "no_usable_output"
                err_msg = (
                    "未能从模型获取可用知识节点，请检查模型配置或额度后重试。"
                    if zh
                    else "No usable model output. Check provider settings and retry."
                )
            await flight.publish(
                "error",
                {
                    "code": err_code,
                    "message": err_msg,
                    "recoverable": True,
                    "partial_deck_saved": False,
                },
            )
            return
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
                if partial_state_out:
                    await asyncio.to_thread(
                        save_partial_resume_state,
                        store,
                        material_id,
                        meta["deck_id"],
                        partial_state_out,
                        workspace_id=workspace_id,
                    )
                partial_saved = True
                saved_deck_id = str(meta["deck_id"])
                if not flight.cancel_event.is_set():
                    zh = str(payload.language or "zh").lower().startswith("zh")
                    report_dict = _report if isinstance(_report, dict) else {}
                    await flight.publish(
                        "error",
                        {
                            "code": "partial_generation",
                            "recoverable": True,
                            "message": (
                                "部分分支生成超时或失败，已自动保存可用的阶段草稿，可先查看或点击「继续补全未完成分支」。"
                                if zh
                                else "Some branches timed out or failed. A usable partial draft has been saved — review it or resume missing branches."
                            ),
                            "partial_deck_saved": True,
                            "deck_id": saved_deck_id,
                            "pending_branches": int(report_dict.get("pending_branches") or 0),
                            "completed_branches": int(report_dict.get("completed_branches") or 0),
                        },
                    )
            else:
                await asyncio.to_thread(
                    clear_partial_resume_state,
                    store,
                    material_id,
                    meta["deck_id"],
                    workspace_id=workspace_id,
                )
                etag_raw = f"{meta['deck_id']}:{meta['active_ai_rev']}:{meta['material_revision']}"
                etag = hashlib.sha1(etag_raw.encode("utf-8"), usedforsecurity=False).hexdigest()[
                    :16
                ]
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
        logger.warning(
            "Knowledge sheet extraction failed for %s: %s", material_id, exc, exc_info=True
        )
        zh = str(payload.language or "zh").lower().startswith("zh")
        if isinstance(exc, TimeoutError):
            err_code = "generation_timeout"
            err_msg = str(exc).strip() or (
                "提取教材目录或构建骨架超时，请稍后重试或按章节/页码范围分批生成。"
                if zh
                else "Knowledge sheet extraction timed out. Retry or narrow the chapter/page range."
            )
        else:
            err_code = type(exc).__name__
            err_msg = str(exc).strip() or (
                "知识挂图生成失败，请稍后重试。"
                if zh
                else "Knowledge sheet generation failed. Please retry."
            )
        err_payload: dict[str, Any] = {
            "code": err_code,
            "message": err_msg,
            "recoverable": True,
            "partial_deck_saved": partial_saved,
        }
        if partial_saved and saved_deck_id:
            err_payload["deck_id"] = saved_deck_id
        await flight.publish("error", err_payload)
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
        assert_learning_material_mutation(material_id)
        for src in payload.extra_sources:
            assert_learning_material(src.material_id)

        store = _store()
        mid = store._validate_id(material_id)
        manifest = await asyncio.to_thread(store.manifest, mid)
        raw_outline = await asyncio.to_thread(store.outline, mid)
        _parse_exam_target(payload.exam_date)
        workspace_id = resolve_workspace_id()
        db_path = _db_path()
    except Exception as exc:
        raise _map_error(exc) from exc

    scope_fields = payload.scope.model_fields_set if "scope" in payload.model_fields_set else set()
    explicit_scope = bool(
        {"mode", "page_range", "toc_node_ids", "include_front_matter"} & scope_fields
    )
    effective_locator = (
        payload.scope.current_locator
        if payload.scope.current_locator is not None
        else payload.current_locator
    )
    _, canonical_scope, _, _ = resolve_effective_scope(
        max(1, int(manifest.unit_count or 1)),
        raw_outline,
        payload.scope.model_dump(),
        current_locator=effective_locator,
        explicit_scope=explicit_scope,
    )
    scope_hash = compute_scope_hash(
        canonical_scope,
        aspect_target=payload.aspect_target,
        preferred_archetype=payload.preferred_archetype,
        language=payload.language,
        extra_sources=[s.model_dump() for s in payload.extra_sources],
    )
    current_material_rev = max(1, int(manifest.revision or 1))

    # Resolve target deck_id when force_rebuild=True or resume_partial=True so user_overrides.json
    # is preserved and flight_key deduplicates cleanly against the canonical deck_id & scope_hash.
    rebuild_target_id: str | None = None
    resume_state: dict[str, Any] | None = None
    legacy_resume_deck: dict[str, Any] | None = None

    async def _load_resume_artifacts(target_did: str, meta_row: dict[str, Any]) -> None:
        nonlocal scope_hash, resume_state, legacy_resume_deck
        if meta_row.get("scope_hash"):
            scope_hash = str(meta_row["scope_hash"])
        if int(meta_row.get("material_revision") or current_material_rev) == current_material_rev:
            loaded_state = await asyncio.to_thread(
                load_partial_resume_state, store, mid, target_did, workspace_id=workspace_id
            )
            if loaded_state is not None:
                saved_rev = loaded_state.get("material_revision")
                if saved_rev is None or int(saved_rev) == current_material_rev:
                    resume_state = loaded_state
            if resume_state is None:
                raw_loaded = await asyncio.to_thread(
                    load_raw_ai_base_deck, store, mid, target_did, workspace_id=workspace_id
                )
                if raw_loaded is not None:
                    legacy_resume_deck = raw_loaded[0]

    async def _fallback_latest_partial(*, require_scope_match: bool = False) -> None:
        nonlocal rebuild_target_id
        try:
            prior_decks = await asyncio.to_thread(
                list_material_decks, store, mid, workspace_id=workspace_id, limit=20
            )
            partials = [
                pm for pm in prior_decks if pm.get("status") == "partial" and pm.get("deck_id")
            ]
            chosen = next(
                (pm for pm in partials if str(pm.get("scope_hash") or "") == scope_hash),
                None,
            )
            if chosen is None and not require_scope_match and partials:
                chosen = partials[0]
            if chosen is not None:
                rebuild_target_id = str(chosen["deck_id"])
                await _load_resume_artifacts(rebuild_target_id, chosen)
        except Exception:
            rebuild_target_id = None

    if payload.rebuild_deck_id:
        try:
            rebuild_did = validate_deck_id(payload.rebuild_deck_id)
            existing_meta = await asyncio.to_thread(
                get_deck_index, store, rebuild_did, workspace_id=workspace_id
            )
            if existing_meta is not None:
                if existing_meta.get("primary_material_id") != mid:
                    raise MaterialNotFound(
                        f"knowledge sheet {rebuild_did!r} not found for material {mid!r}"
                    )
                assert_sheet_access(existing_meta)
                rebuild_target_id = rebuild_did
                if payload.resume_partial:
                    await _load_resume_artifacts(rebuild_did, existing_meta)
            elif payload.resume_partial:
                # Defensive fallback: if client sent an unsaved/stale deck_id (e.g. from a failed
                # stream), fall back to a matching-scope saved partial deck or a clean fresh
                # generation instead of throwing HTTP 404 or hijacking another chapter's draft.
                logger.warning(
                    "resume_partial requested missing deck %s for material %s; falling back cleanly",
                    rebuild_did,
                    mid,
                )
                await _fallback_latest_partial(require_scope_match=True)
            elif payload.force_rebuild:
                logger.warning(
                    "force_rebuild requested missing deck %s for material %s; starting fresh rebuild",
                    rebuild_did,
                    mid,
                )
                rebuild_target_id = None
            else:
                raise MaterialNotFound(
                    f"knowledge sheet {rebuild_did!r} not found for material {mid!r}"
                )
        except Exception as exc:
            raise _map_error(exc) from exc
    elif payload.resume_partial:
        await _fallback_latest_partial(require_scope_match=explicit_scope)
    elif payload.force_rebuild:
        try:
            prior_decks = await asyncio.to_thread(
                list_material_decks, store, mid, workspace_id=workspace_id, limit=20
            )
            for pm in prior_decks:
                if str(pm.get("scope_hash") or "") == scope_hash and pm.get("deck_id"):
                    rebuild_target_id = str(pm["deck_id"])
                    break
        except Exception:
            rebuild_target_id = None

    if resume_state is not None and isinstance(resume_state.get("extra_sources"), list):
        try:
            for ex_src in resume_state["extra_sources"]:
                if isinstance(ex_src, dict) and ex_src.get("material_id"):
                    assert_learning_material(str(ex_src["material_id"]))
        except Exception as exc:
            raise _map_error(exc) from exc

    flight_key = (
        current_account_id(),
        workspace_id,
        mid,
        scope_hash,
        rebuild_target_id or "",
        "resume" if payload.resume_partial else "",
    )

    # Check reusable cached deck when force_rebuild=False, resume_partial=False, and no active flight
    if (
        not payload.force_rebuild
        and not payload.resume_partial
        and not (x_idempotency_key or "").strip()
    ):
        async with _INFLIGHT_LOCK:
            active = _INFLIGHT.get(flight_key)
        if active is None:
            reusable = await asyncio.to_thread(
                find_reusable_deck,
                store,
                mid,
                workspace_id=workspace_id,
                scope_hash=scope_hash,
                material_revision=current_material_rev,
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
                                "downgraded_anchors": int(
                                    vsum.get("downgradedToSynthesisCount") or 0
                                ),
                                "sympy_verified_count": int(vsum.get("sympyCheckedCount") or 0),
                                "whitespace_ratio": float(
                                    (
                                        (hydrated["pages"][0].get("budgetMetrics") or {}).get(
                                            "whitespaceRatio"
                                        )
                                    )
                                    or 0.25
                                ),
                            },
                        )
                        etag_raw = (
                            f"{meta['deck_id']}:{meta['active_ai_rev']}:{meta['material_revision']}"
                        )
                        etag = hashlib.sha1(
                            etag_raw.encode("utf-8"), usedforsecurity=False
                        ).hexdigest()[:16]
                        yield _format_sse(
                            "done",
                            {
                                "deck_id": meta["deck_id"],
                                "ai_base_rev": int(meta["active_ai_rev"]),
                                "etag": etag,
                                "elapsed_ms": 1,
                                "token_usage": {
                                    "estimated_prompt_tokens": 0,
                                    "estimated_completion_tokens": 0,
                                },
                            },
                        )

                    return StreamingResponse(
                        _cached_stream(),
                        media_type="text/event-stream",
                        headers=_SSE_HEADERS,
                    )
                except Exception:
                    pass

    async def _event_stream():
        # Register only after headers are delivered. Closing an unstarted async
        # generator never runs its finally block, leaving a phantom subscriber.
        sub_queue: Queue[tuple[str, dict[str, Any]] | None] = Queue()
        async with _INFLIGHT_LOCK:
            flight = _INFLIGHT.get(flight_key)
            if flight is None or flight.cancel_event.is_set() or flight.finished:
                deck_id = rebuild_target_id or make_deck_id(mid, scope_hash)
                flight = _InflightFlight(key=flight_key, deck_id=deck_id)
                _INFLIGHT[flight_key] = flight
                flight.subscribers.add(sub_queue)
                replay_snapshot: list[tuple[str, dict[str, Any]]] = []
                flight.task = create_task(
                    _run_flight(
                        flight,
                        store=store,
                        material_id=mid,
                        db_path=db_path,
                        workspace_id=workspace_id,
                        scope_hash=scope_hash,
                        payload=payload,
                        explicit_scope=explicit_scope,
                        current_locator=effective_locator,
                        resume_state=resume_state,
                        legacy_resume_deck=legacy_resume_deck,
                    )
                )
            else:
                replay_snapshot = list(flight.events)
                flight.subscribers.add(sub_queue)

        # The producer may already have enqueued the skeleton while this subscriber
        # is resuming from a timeout. Start its heartbeat only after first delivery.
        last_sent: float | None = None
        try:
            for ev_name, ev_payload in replay_snapshot:
                if await stream_disconnected(request):
                    return
                yield _format_sse(ev_name, ev_payload)
                last_sent = time.monotonic()
                if ev_name in {"done", "error"}:
                    return

            if flight.finished and sub_queue.empty():
                return

            while True:
                if await stream_disconnected(request):
                    return
                poll_timeout = min(DISCONNECT_POLL_SECONDS, max(0.05, HEARTBEAT_INTERVAL_SECONDS))
                try:
                    item = await asyncio.wait_for(sub_queue.get(), timeout=poll_timeout)
                except asyncio.TimeoutError:
                    now = time.monotonic()
                    if last_sent is not None and now - last_sent >= HEARTBEAT_INTERVAL_SECONDS:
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
        headers=_SSE_HEADERS,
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
    "/materials/{material_id}/knowledge-sheets/figure-crop",
    operation_id="get_knowledge_sheet_figure_crop",
    response_class=WireResponse,
    responses=media_response("image/png"),
    openapi_extra={"x-contract-surface": "internal"},
)
async def get_knowledge_sheet_figure_crop_endpoint(
    material_id: str,
    locator: int | None = Query(default=None, ge=1),
    bbox: str = Query(default="", max_length=120),
    asset_id: str = Query(default="", max_length=64),
    dpi: int = Query(default=240, ge=72, le=300),
) -> Response:
    """Serve authenticated 240 DPI PDF crop PNG or Tier-0 VisualAssetStore image."""
    import math

    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        assigned = assigned_reading_material_ids()
        store = _store()
        mid = store._validate_id(material_id)
        if assigned is not None and mid not in assigned:
            raise PermissionError("This reading material is not assigned to this learning account.")
    except Exception as exc:
        raise _map_error(exc) from exc

    clean_asset_id = asset_id.strip().lower()
    if clean_asset_id:
        if not re.fullmatch(r"^[0-9a-f]{64}$", clean_asset_id):
            raise HTTPException(status_code=400, detail="invalid asset_id")
        from deeptutor.reading.kb_link import knowledge_base_for_material
        from deeptutor.services.path_service import get_path_service
        from deeptutor.services.rag.source_visuals import source_state
        from deeptutor.services.rag.visual_assets import VisualAssetStore

        kb_name = await asyncio.to_thread(knowledge_base_for_material, mid)
        if not kb_name:
            raise HTTPException(status_code=404, detail="knowledge base asset not found")
        kb_dir = get_path_service().get_knowledge_bases_root() / kb_name
        loaded = await asyncio.to_thread(VisualAssetStore(kb_dir).read, clean_asset_id)
        if loaded is None:
            raise HTTPException(status_code=404, detail="visual asset not found")
        record, data = loaded
        state = await asyncio.to_thread(source_state, kb_dir, record)
        manifest = await asyncio.to_thread(store.manifest, mid)
        from deeptutor.reading.figure_locator import asset_matches_material

        if state != "current" or not asset_matches_material(record, manifest.source_hash):
            raise HTTPException(status_code=404, detail="visual asset source changed or missing")
        media_type = str(record.get("mime_type") or "image/png")
        return Response(
            content=data,
            media_type=media_type,
            headers={
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, no-store",
            },
        )

    if locator is None:
        raise HTTPException(status_code=422, detail="locator is required when asset_id is empty")

    parts = [p.strip() for p in bbox.split(",") if p.strip()]
    if len(parts) != 4:
        raise HTTPException(status_code=422, detail="bbox must contain 4 comma-separated floats")
    try:
        x0, y0, x1, y1 = (float(p) for p in parts)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="bbox coordinates must be numbers") from exc
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        raise HTTPException(status_code=422, detail="bbox coordinates must be finite")
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        raise HTTPException(
            status_code=422, detail="bbox must satisfy 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1"
        )

    from deeptutor.reading.page_render import render_studio_region_png

    png_bytes = await asyncio.to_thread(
        render_studio_region_png,
        mid,
        locator,
        clip_norm=(x0, y0, x1, y1),
        dpi=float(dpi),
        store=store,
    )
    if not png_bytes:
        raise HTTPException(status_code=404, detail="unable to render figure crop")

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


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
        snapshots = await asyncio.to_thread(
            list_snapshots, store, mid, did, workspace_id=workspace_id
        )
        return {
            "deck": hydrated,
            "status": str(meta.get("status") or "ready"),
            "workspace_id": workspace_id,
            "exam_date": exam_iso,
            "exam_days_left": exam_days_left,
            "heatmap_summary": summary,
            "snapshots": snapshots,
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
        snapshots = await asyncio.to_thread(
            list_snapshots, store, primary_mid, did, workspace_id=workspace_id
        )
        return {
            "deck": hydrated,
            "status": str(meta_loaded.get("status") or "ready"),
            "workspace_id": workspace_id,
            "exam_date": exam_iso,
            "exam_days_left": exam_days_left,
            "heatmap_summary": summary,
            "snapshots": snapshots,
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


@router.patch(
    "/materials/{material_id}/knowledge-sheets/{deck_id}/overrides",
    response_model=reading_responses.PatchKnowledgeSheetOverridesResponse,
    response_model_exclude_none=True,
    operation_id="patch_material_knowledge_sheet_overrides",
    openapi_extra={"x-contract-surface": "browser"},
)
async def patch_material_knowledge_sheet_overrides_endpoint(
    material_id: str,
    deck_id: str,
    payload: PatchOverridesRequest,
) -> dict[str, Any]:
    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        assert_learning_material_mutation(material_id)
        store = _store()
        mid = store._validate_id(material_id)
        did = validate_deck_id(deck_id)
        workspace_id = resolve_workspace_id()
        db_path = _db_path()

        nodes_dict: dict[str, dict[str, Any] | None] = {}
        for nid, patch_item in payload.nodes.items():
            if patch_item is None:
                nodes_dict[nid] = None
            else:
                nodes_dict[nid] = patch_item.model_dump(exclude_unset=True)

        detached_dict = (
            payload.detached_action.model_dump() if payload.detached_action is not None else None
        )
        return await asyncio.to_thread(
            apply_overrides_patch,
            store,
            db_path,
            mid,
            did,
            nodes=nodes_dict,
            page_order=payload.page_order,
            detached_action=detached_dict,
            expected_version=payload.expected_version,
            detached_overrides=(
                [note.model_dump(exclude_unset=True) for note in payload.detached_overrides]
                if payload.detached_overrides is not None
                else None
            ),
            label=payload.label,
            workspace_id=workspace_id,
        )
    except Exception as exc:
        raise _map_error(exc) from exc


@router.post(
    "/materials/{material_id}/knowledge-sheets/{deck_id}/snapshots/rollback",
    response_model=reading_responses.RollbackKnowledgeSheetSnapshotResponse,
    response_model_exclude_none=True,
    operation_id="rollback_material_knowledge_sheet_snapshot",
    openapi_extra={"x-contract-surface": "browser"},
)
async def rollback_material_knowledge_sheet_snapshot_endpoint(
    material_id: str,
    deck_id: str,
    payload: RollbackSnapshotRequest,
) -> dict[str, Any]:
    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        assert_learning_material_mutation(material_id)
        store = _store()
        mid = store._validate_id(material_id)
        did = validate_deck_id(deck_id)
        workspace_id = resolve_workspace_id()
        db_path = _db_path()
        return await asyncio.to_thread(
            rollback_overrides_snapshot,
            store,
            db_path,
            mid,
            did,
            payload.snapshot_id,
            expected_seq=payload.expected_seq,
            expected_version=payload.expected_version,
            workspace_id=workspace_id,
        )
    except Exception as exc:
        raise _map_error(exc) from exc


@router.post(
    "/materials/{material_id}/knowledge-sheets/{deck_id}/expand-branch",
    response_model=reading_responses.ExpandKnowledgeSheetBranchResponse,
    response_model_exclude_none=True,
    operation_id="expand_material_knowledge_sheet_branch",
    openapi_extra={"x-contract-surface": "browser"},
)
async def expand_material_knowledge_sheet_branch_endpoint(
    material_id: str,
    deck_id: str,
    payload: ExpandBranchRequest,
) -> dict[str, Any]:
    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        assert_learning_material_mutation(material_id)
        for eid in payload.extra_source_ids:
            assert_learning_material(eid)
        store = _store()
        mid = store._validate_id(material_id)
        did = validate_deck_id(deck_id)
        workspace_id = resolve_workspace_id()
        db_path = _db_path()
        from deeptutor.services.llm import complete

        return await expand_branch_with_occ(
            store,
            db_path,
            mid,
            did,
            page_id=payload.page_id,
            target_node_id=payload.target_node_id,
            instruction=payload.instruction,
            extra_source_ids=payload.extra_source_ids,
            depth_delta=payload.depth_delta,
            include_examples=payload.include_examples,
            include_figures=payload.include_figures,
            client_ai_rev=payload.client_ai_rev,
            llm_complete=complete if payload.mode == "model" else None,
            workspace_id=workspace_id,
        )
    except Exception as exc:
        raise _map_error(exc) from exc


@router.post(
    "/materials/{material_id}/knowledge-sheets/{deck_id}/stage-cards",
    response_model=reading_responses.StageKnowledgeSheetCardsResponse,
    operation_id="stage_material_knowledge_sheet_cards",
    openapi_extra={"x-contract-surface": "browser"},
)
async def stage_material_knowledge_sheet_cards_endpoint(
    material_id: str,
    deck_id: str,
    payload: StageSheetCardsRequest,
) -> dict[str, Any]:
    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        assert_learning_material_mutation(material_id)
        store = _store()
        mid = store._validate_id(material_id)
        did = validate_deck_id(deck_id)
        workspace_id = resolve_workspace_id()
        db_path = _db_path()
        meta = await asyncio.to_thread(get_deck_index, store, did, workspace_id=workspace_id)
        if meta is None or meta.get("primary_material_id") != mid:
            raise MaterialNotFound(f"knowledge sheet {did!r} not found for material {mid!r}")
        assert_sheet_access(meta)
        manifest = await asyncio.to_thread(store.manifest, mid)
        mat_title = str(manifest.title or meta.get("title") or mid)

        from deeptutor.services.practice.card_inbox import (
            get_card_inbox_overview,
            stage_card_to_inbox,
        )

        def _stage_all() -> dict[str, Any]:
            cards_out: list[dict[str, Any]] = []
            created = 0
            dedup = 0
            for item in payload.items:
                res = stage_card_to_inbox(
                    db_path,
                    question=item.question,
                    correct_answer=item.correct_answer,
                    explanation=item.explanation,
                    source_excerpt=item.source_excerpt,
                    source_kind="knowledge_sheet",
                    question_type="fill_in_blank" if item.item_kind == "cloze" else "short_answer",
                    material_id=mid,
                    material_title=mat_title,
                    locator=item.locator,
                    knowledge_point_id=f"ks:{did}:{item.node_id}",
                )
                if res.get("deduplicated"):
                    dedup += 1
                else:
                    created += 1
                cards_out.append(
                    {
                        "draft_id": str(res.get("draft_id") or ""),
                        "deduplicated": bool(res.get("deduplicated", False)),
                        "status": str(res.get("status") or "pending"),
                        "source_kind": str(res.get("source_kind") or "knowledge_sheet"),
                        "quality_score": int(res.get("quality_score") or 80),
                        "quality_issues": list(res.get("quality_issues") or []),
                        "question": str(res.get("question") or item.question),
                        "correct_answer": str(res.get("correct_answer") or item.correct_answer),
                    }
                )
            overview = get_card_inbox_overview(db_path, language=payload.language)
            return {
                "created_count": created,
                "deduplicated_count": dedup,
                "total_cards": len(cards_out),
                "cards": cards_out,
                "over_daily_soft_cap": bool(overview.get("over_daily_soft_cap", False)),
                "advisory": str(overview.get("advisory") or ""),
            }

        return await asyncio.to_thread(_stage_all)
    except Exception as exc:
        raise _map_error(exc) from exc


def _build_outcome_markdown(
    *,
    title: str,
    material_id: str,
    material_title: str,
    pages: list[dict[str, Any]],
    include_clozes: bool,
) -> str:
    lines: list[str] = [f"# {title}", ""]
    cite_name = (material_title or material_id).strip()
    for page in pages:
        lines.append(f"## {page.get('title') or page.get('pageId')}")
        lines.append("")
        for node in page.get("nodes") or ():
            if not isinstance(node, dict) or node.get("tier") == "root":
                continue
            loc = None
            source_name = cite_name
            for a in node.get("sourceAnchors") or ():
                if isinstance(a, dict) and isinstance(a.get("locator"), int) and a["locator"] >= 1:
                    loc = int(a["locator"])
                    if a.get("materialId") and a["materialId"] != material_id:
                        source_name = str(a["materialId"])
                    break
            cite = f" [[{source_name}#p.{loc}]]" if loc else ""
            lines.append(f"### {node.get('title', '')}{cite}")
            for f in node.get("formulas") or ():
                if not isinstance(f, dict) or not f.get("latex"):
                    continue
                lbl = f"{f['label']}: " if f.get("label") else ""
                if include_clozes and f.get("clozeMaskLatex"):
                    lines.append(f"- {lbl}$${f['latex']}$$ (Cloze: `{f['clozeMaskLatex']}`)")
                else:
                    lines.append(f"- {lbl}$${f['latex']}$$")
            rl = node.get("redline")
            if isinstance(rl, dict) and rl.get("text"):
                lines.append(f"- **{rl.get('label') or '前提红线'}**: {rl['text']}")
            ex = node.get("microExample")
            if isinstance(ex, dict) and ex.get("stem"):
                lines.append(f"- **微例题**: {ex['stem']}")
            lines.append("")
    return "\n".join(lines).strip() + "\n"


@router.post(
    "/materials/{material_id}/knowledge-sheets/{deck_id}/save-outcome",
    response_model=reading_responses.SaveKnowledgeSheetOutcomeResponse,
    operation_id="save_material_knowledge_sheet_outcome",
    openapi_extra={"x-contract-surface": "browser"},
)
async def save_material_knowledge_sheet_outcome_endpoint(
    material_id: str,
    deck_id: str,
    payload: SaveSheetOutcomeRequest,
) -> dict[str, Any]:
    try:
        assert_learning_surface("reading")
        assert_learning_material(material_id)
        assert_learning_material_mutation(material_id)
        store = _store()
        mid = store._validate_id(material_id)
        did = validate_deck_id(deck_id)
        workspace_id = resolve_workspace_id()
        db_path = _db_path()

        hydrated, meta, _summary, _exam_iso, _days = await asyncio.to_thread(
            load_hydrated_deck,
            store,
            db_path,
            mid,
            did,
            workspace_id=workspace_id,
        )
        manifest = await asyncio.to_thread(store.manifest, mid)
        mat_title = str(manifest.title or mid)
        pages = [p for p in (hydrated.get("pages") or []) if isinstance(p, dict)]
        if payload.page_ids:
            wanted = set(payload.page_ids)
            pages = [p for p in pages if p.get("pageId") in wanted]
            if not pages:
                raise MaterialNotFound("requested page_ids not found in knowledge sheet")

        out_title = (payload.title or hydrated.get("title") or mat_title)[:240]
        body_md = _build_outcome_markdown(
            title=out_title,
            material_id=mid,
            material_title=mat_title,
            pages=pages,
            include_clozes=payload.include_clozes,
        )

        from deeptutor.reading.bilinks import sync_knowledge_sheet_bilinks
        from deeptutor.reading.outcomes import OutcomeStore, source_snapshot

        def _persist() -> dict[str, Any]:
            # Collect up to 2 unique source snapshots; tolerate empty/scanned or >16k pages cleanly
            unique_locs: list[tuple[str, int]] = []
            for p in pages:
                for n in p.get("nodes") or ():
                    if not isinstance(n, dict):
                        continue
                    for a in n.get("sourceAnchors") or ():
                        if (
                            isinstance(a, dict)
                            and isinstance(a.get("locator"), int)
                            and a["locator"] >= 1
                        ):
                            ref = (str(a.get("materialId") or mid), int(a["locator"]))
                            if ref not in unique_locs:
                                unique_locs.append(ref)
            snapshots: list[dict[str, Any]] = []
            for source_id, loc in unique_locs:
                if len(snapshots) >= 2:
                    break
                try:
                    snap = source_snapshot(
                        store,
                        {
                            "material_id": source_id,
                            "locator": loc,
                            "revision": store.manifest(source_id).revision,
                        },
                    )
                    snapshots.append(snap)
                except ReadingError:
                    continue

            metadata = {
                "artifact_kind": "knowledge_sheet",
                "deck_id": did,
                "primary_material_id": mid,
                "page_count": len(pages),
                "include_in_cheatsheet": False,
            }
            saved = OutcomeStore(store).save(
                {
                    "kind": "note",
                    "title": out_title,
                    "body": body_md,
                    "prompt": "",
                    "sources": snapshots,
                    "origin": {
                        "deck_id": did,
                        "ai_base_rev": int(meta.get("active_ai_rev") or 1),
                    },
                    "template": "knowledge-sheet-v2",
                    "confirmed": True,
                    "metadata": metadata,
                }
            )
            bilink_res = sync_knowledge_sheet_bilinks(
                db_path,
                deck_id=did,
                title=out_title,
                material_id=mid,
                material_title=mat_title,
                pages=pages,
                outcome_id=str(saved.get("id") or ""),
            )
            return {
                "outcome_id": str(saved.get("id") or ""),
                "revision": int(saved.get("revision") or 1),
                "title": str(saved.get("title") or out_title),
                "links_indexed": int(bilink_res.get("links_indexed") or 0),
                "metadata": saved.get("metadata") or metadata,
            }

        return await asyncio.to_thread(_persist)
    except Exception as exc:
        raise _map_error(exc) from exc
