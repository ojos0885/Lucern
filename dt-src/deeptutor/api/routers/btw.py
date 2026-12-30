"""Ephemeral zero-pollution /btw side-question endpoint."""

from __future__ import annotations

from collections.abc import AsyncGenerator
import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses.btw import (
    BtwRequest,
    BtwResponse,
    BtwStreamRequest,
)
from deeptutor.api.routers._streaming import StreamingResponse, stream_disconnected

router = APIRouter()


class BtwStepBranchRequest(BtwRequest):
    """Backward-compatible /btw request adding optional step/equation /branch anchors."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    step_index: int | None = Field(
        default=None,
        ge=1,
        le=200,
        description="Optional 1-based derivation step index being branched.",
    )
    derivation_anchor: str | None = Field(
        default=None,
        max_length=240,
        description="Optional derivation step label or equation anchor.",
    )
    anchor_excerpt: str | None = Field(
        default=None,
        max_length=1500,
        description="Optional focused excerpt of the anchored derivation step or equation.",
    )

    @field_validator("step_index", mode="before")
    @classmethod
    def _reject_non_int_step_index(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("step_index must be a positive integer, not a boolean or float")
        return value


@router.post(
    "/btw",
    response_model=BtwResponse,
    operation_id="ask_chat_btw",
    summary="Ask a zero-pollution ephemeral side-question",
    openapi_extra={"x-contract-surface": "browser"},
)
async def ask_btw(payload: BtwStepBranchRequest) -> BtwResponse:
    """Answer an ephemeral /btw or step-branched side-question without mutating sessions, FSRS, or hint state."""
    from deeptutor.services.session.btw_service import answer_btw_question

    result = await answer_btw_question(
        question=payload.question,
        context_excerpt=payload.context_excerpt,
        parent_session_id=payload.parent_session_id,
        material_id=payload.material_id,
        locator=payload.locator,
        step_scaffold_session_id=payload.step_scaffold_session_id,
        frame_id=payload.frame_id,
        step_index=payload.step_index,
        derivation_anchor=payload.derivation_anchor,
        anchor_excerpt=payload.anchor_excerpt,
        language=payload.language,
    )
    return BtwResponse(**result)


def _format_sse_event(event_name: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event_name}\ndata: {payload}\n\n"


@router.post(
    "/btw/stream",
    response_class=WireResponse,
    responses=media_response("text/event-stream"),
    operation_id="stream_chat_btw",
    summary="Stream a zero-pollution fast-intuition side-question over SSE",
    openapi_extra={"x-contract-surface": "browser"},
)
async def stream_btw(payload: BtwStreamRequest, request: Request) -> StreamingResponse:
    """True-streaming SSE endpoint for fast-intuition reading side-questions (meta/delta/done/error)."""
    from deeptutor.services.btw_drill_tree import MathSafeStreamBuffer, balance_math_delimiters
    from deeptutor.services.session.btw_service import stream_btw_question

    async def event_stream() -> AsyncGenerator[str, None]:
        gen = stream_btw_question(
            question=payload.question,
            search_scope=payload.search_scope.model_dump(exclude_none=True)
            if payload.search_scope
            else None,
            context_excerpt=payload.context_excerpt,
            parent_session_id=payload.parent_session_id,
            material_id=payload.material_id,
            locator=payload.locator,
            step_scaffold_session_id=payload.step_scaffold_session_id,
            frame_id=payload.frame_id,
            step_index=payload.step_index,
            derivation_anchor=payload.derivation_anchor,
            anchor_excerpt=payload.anchor_excerpt,
            analogy_directive=payload.analogy_directive,
            image_base64=payload.image_base64,
            image_mime_type=payload.image_mime_type,
            language=payload.language,
        )
        math_guard = MathSafeStreamBuffer()
        emitted_visible_parts: list[str] = []
        try:
            async for item in gen:
                if await stream_disconnected(request):
                    break
                event_name = str(item.get("event") or "delta")
                raw_data = item.get("data")
                data = dict(raw_data) if isinstance(raw_data, dict) else {}
                if event_name == "delta":
                    raw_text = str(data.get("text") or "")
                    if not raw_text:
                        continue
                    safe_text = math_guard.filter_visible(raw_text)
                    if not safe_text:
                        continue
                    emitted_visible_parts.append(safe_text)
                    data["text"] = safe_text
                    yield _format_sse_event("delta", data)
                    continue
                if event_name in ("done", "error"):
                    tail = math_guard.flush_visible()
                    if tail:
                        emitted_visible_parts.append(tail)
                        yield _format_sse_event("delta", {"text": tail})
                    if event_name == "done" and isinstance(data.get("answer"), str):
                        data["answer"] = balance_math_delimiters(data["answer"])
                    elif event_name == "error" and emitted_visible_parts:
                        preserved = str(
                            data.get("preserved_answer") or "".join(emitted_visible_parts)
                        )
                        data["partial_preserved"] = True
                        data["preserved_answer"] = balance_math_delimiters(preserved)
                yield _format_sse_event(event_name, data)
        finally:
            await gen.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# v1.3.0 Boost #2: In-Place Drill-Down Follow-Up Tree & Bidirectional Export
# ---------------------------------------------------------------------------

DrillActionKind = Literal[
    "root",
    "prereq",
    "drill",
    "counterexample",
    "plain",
    "formula_step",
    "custom",
]


def _resolve_workspace_id(explicit: str | None, request: Request) -> str:
    clean = str(explicit or "").strip()
    if clean:
        return clean
    return str(request.headers.get("x-workspace-id") or "").strip()[:128]


def _parse_optional_page_number(value: Any) -> Any:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("page_number must be a positive integer, not a boolean")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        raw = value.strip()
        if raw.isdigit():
            return int(raw)
    raise ValueError("page_number must be a positive integer")


class DrillPrereqConceptOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    question: str


class DrillNodeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    parent_id: str | None = None
    session_id: str
    workspace_id: str = ""
    material_id: str = ""
    anchor_quote: str = ""
    page_number: int | None = None
    question: str
    answer_markdown: str = ""
    depth: int = Field(default=0, ge=0)
    action_kind: DrillActionKind = "drill"
    prereq_concepts: list[DrillPrereqConceptOut] = Field(default_factory=list)
    status: Literal["streaming", "ok", "no_llm_configured", "error"] = "ok"
    source: Literal["llm", "prebaked_offline", "fallback", "synced"] = "llm"
    created_at: str
    updated_at: str


class DrillTreeListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    workspace_id: str = ""
    nodes: list[DrillNodeOut] = Field(default_factory=list)
    roots: list[dict[str, Any]] = Field(default_factory=list)
    total_count: int = 0
    max_depth: int = 0


class DrillNodeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: str = Field(..., min_length=1, max_length=128)
    workspace_id: str = Field(default="", max_length=128)
    material_id: str = Field(default="", max_length=160)
    parent_id: str | None = Field(default=None, max_length=128)
    node_id: str | None = Field(default=None, max_length=128)
    anchor_quote: str = Field(default="", max_length=1200)
    page_number: int | None = Field(default=None, ge=1, le=99999)
    question: str = Field(..., min_length=1, max_length=1000)
    answer_markdown: str = Field(default="", max_length=20000)
    action_kind: DrillActionKind = "root"
    prereq_concepts: list[DrillPrereqConceptOut] = Field(default_factory=list)
    status: Literal["streaming", "ok", "no_llm_configured", "error"] = "ok"
    source: Literal["llm", "prebaked_offline", "fallback", "synced"] = "synced"
    idempotency_key: str | None = Field(default=None, max_length=128)
    allow_duplicate: bool = False
    language: Literal["zh", "en"] = "zh"

    @field_validator("page_number", mode="before")
    @classmethod
    def _coerce_page(cls, value: Any) -> Any:
        return _parse_optional_page_number(value)


class DrillNodeCreateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node: DrillNodeOut
    created: bool


class DrillNodeStreamRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: str = Field(..., min_length=1, max_length=128)
    workspace_id: str = Field(default="", max_length=128)
    material_id: str = Field(default="", max_length=160)
    parent_id: str | None = Field(default=None, max_length=128)
    anchor_quote: str = Field(default="", max_length=1200)
    page_number: int | None = Field(default=None, ge=1, le=99999)
    question: str = Field(..., min_length=1, max_length=1000)
    context_excerpt: str | None = Field(default=None, max_length=3000)
    action_kind: DrillActionKind = "drill"
    language: Literal["zh", "en"] = "zh"
    idempotency_key: str | None = Field(default=None, max_length=128)
    allow_duplicate: bool = False

    @field_validator("page_number", mode="before")
    @classmethod
    def _coerce_page(cls, value: Any) -> Any:
        return _parse_optional_page_number(value)


class DrillNodeDeleteResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted_count: int = Field(default=0, ge=0)
    node_id: str | None = None


class DrillTreeExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: str = Field(..., min_length=1, max_length=128)
    workspace_id: str = Field(default="", max_length=128)
    root_node_id: str | None = Field(default=None, max_length=128)
    title: str | None = Field(default=None, max_length=240)
    language: Literal["zh", "en"] = "zh"
    save_to_notebook: bool = False
    notebook_id: str | None = Field(default=None, max_length=128)
    notebook_name: str | None = Field(default=None, max_length=120)


class DrillNotebookSaveReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notebook_id: str
    notebook_name: str
    record_id: str
    title: str
    node_count: int


class DrillTreeExportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str
    markdown: str
    node_count: int = Field(..., ge=1)
    max_depth: int = Field(..., ge=0)
    concepts: list[str] = Field(default_factory=list)
    notebook_save: DrillNotebookSaveReceipt | None = None


@router.get(
    "/btw/drill-tree",
    response_model=DrillTreeListResponse,
    operation_id="list_btw_drill_tree",
    summary="List persisted in-place drill-down follow-up tree nodes for a reading session",
    openapi_extra={"x-contract-surface": "browser"},
)
async def list_btw_drill_tree(
    request: Request,
    session_id: str = Query(..., min_length=1, max_length=128),
    workspace_id: str = Query(default="", max_length=128),
    material_id: str | None = Query(default=None, max_length=160),
) -> DrillTreeListResponse:
    from deeptutor.services.btw_drill_tree import build_nested_tree, list_drill_nodes

    resolved_ws = _resolve_workspace_id(workspace_id, request)
    nodes = list_drill_nodes(
        session_id,
        workspace_id=resolved_ws,
        material_id=material_id,
    )
    max_depth = max((n.depth for n in nodes), default=0)
    return DrillTreeListResponse(
        session_id=session_id,
        workspace_id=resolved_ws,
        nodes=[DrillNodeOut(**n.to_dict()) for n in nodes],
        roots=build_nested_tree(nodes),
        total_count=len(nodes),
        max_depth=max_depth,
    )


@router.post(
    "/btw/drill-tree/nodes",
    response_model=DrillNodeCreateResponse,
    operation_id="create_btw_drill_node",
    summary="Create or idempotently upsert a persisted drill-tree node",
    openapi_extra={"x-contract-surface": "browser"},
)
async def create_btw_drill_node(
    payload: DrillNodeCreateRequest,
    request: Request,
) -> DrillNodeCreateResponse:
    from deeptutor.services.btw_drill_tree import create_drill_node

    resolved_ws = _resolve_workspace_id(payload.workspace_id, request)
    try:
        node, created = create_drill_node(
            session_id=payload.session_id,
            workspace_id=resolved_ws,
            material_id=payload.material_id,
            parent_id=payload.parent_id,
            node_id=payload.node_id,
            anchor_quote=payload.anchor_quote,
            page_number=payload.page_number,
            question=payload.question,
            answer_markdown=payload.answer_markdown,
            action_kind=payload.action_kind,
            prereq_concepts=[c.model_dump() for c in payload.prereq_concepts],
            status=payload.status,
            source=payload.source,
            client_key=payload.idempotency_key,
            allow_duplicate=payload.allow_duplicate,
            language=payload.language,
        )
    except ValueError as exc:
        msg = str(exc)
        status_code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=status_code, detail=msg) from exc

    return DrillNodeCreateResponse(node=DrillNodeOut(**node.to_dict()), created=created)


@router.post(
    "/btw/drill-tree/stream",
    response_class=WireResponse,
    responses=media_response("text/event-stream"),
    operation_id="stream_btw_drill_node",
    summary="Create a drill-tree node and stream its bounded-context answer over SSE",
    openapi_extra={"x-contract-surface": "browser"},
)
async def stream_btw_drill_node(
    payload: DrillNodeStreamRequest,
    request: Request,
) -> StreamingResponse:
    from deeptutor.services.btw_drill_tree import assemble_ancestor_context, stream_drill_node

    resolved_ws = _resolve_workspace_id(payload.workspace_id, request)
    # Validate parent & depth synchronously before starting SSE response so HTTP 400/404 is accurate.
    try:
        ancestor_ctx = assemble_ancestor_context(
            parent_id=payload.parent_id,
            session_id=payload.session_id,
            workspace_id=resolved_ws,
            language=payload.language,
        )
    except ValueError as exc:
        msg = str(exc)
        status_code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=status_code, detail=msg) from exc

    async def event_stream() -> AsyncGenerator[str, None]:
        gen = stream_drill_node(
            session_id=payload.session_id,
            workspace_id=resolved_ws,
            material_id=payload.material_id,
            parent_id=payload.parent_id,
            anchor_quote=payload.anchor_quote,
            page_number=payload.page_number,
            question=payload.question,
            context_excerpt=payload.context_excerpt,
            action_kind=payload.action_kind,
            language=payload.language,
            idempotency_key=payload.idempotency_key,
            allow_duplicate=payload.allow_duplicate,
            precomputed_ancestor_ctx=ancestor_ctx,
        )
        try:
            async for item in gen:
                if await stream_disconnected(request):
                    break
                event_name = str(item.get("event") or "delta")
                data = item.get("data")
                yield _format_sse_event(event_name, data if isinstance(data, dict) else {})
        finally:
            await gen.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete(
    "/btw/drill-tree/nodes/{node_id}",
    response_model=DrillNodeDeleteResponse,
    operation_id="delete_btw_drill_node",
    summary="Delete a drill-tree node and its descendant subtree",
    openapi_extra={"x-contract-surface": "browser"},
)
async def delete_btw_drill_node(
    node_id: str,
    request: Request,
    session_id: str = Query(..., min_length=1, max_length=128),
    workspace_id: str = Query(default="", max_length=128),
) -> DrillNodeDeleteResponse:
    from deeptutor.services.btw_drill_tree import delete_drill_node

    resolved_ws = _resolve_workspace_id(workspace_id, request)
    deleted = delete_drill_node(
        node_id,
        session_id=session_id,
        workspace_id=resolved_ws,
    )
    return DrillNodeDeleteResponse(deleted_count=deleted, node_id=node_id)


@router.delete(
    "/btw/drill-tree",
    response_model=DrillNodeDeleteResponse,
    operation_id="clear_btw_drill_tree",
    summary="Clear all persisted drill-tree nodes for a session",
    openapi_extra={"x-contract-surface": "browser"},
)
async def clear_btw_drill_tree(
    request: Request,
    session_id: str = Query(..., min_length=1, max_length=128),
    workspace_id: str = Query(default="", max_length=128),
) -> DrillNodeDeleteResponse:
    from deeptutor.services.btw_drill_tree import clear_session_drill_tree

    resolved_ws = _resolve_workspace_id(workspace_id, request)
    deleted = clear_session_drill_tree(session_id, workspace_id=resolved_ws)
    return DrillNodeDeleteResponse(deleted_count=deleted)


@router.post(
    "/btw/drill-tree/export-markdown",
    response_model=DrillTreeExportResponse,
    operation_id="export_btw_drill_tree_markdown",
    summary="Export a drill tree or subtree as Obsidian/Logseq bidirectional Markdown",
    openapi_extra={"x-contract-surface": "browser"},
)
async def export_btw_drill_tree_markdown(
    payload: DrillTreeExportRequest,
    request: Request,
) -> DrillTreeExportResponse:
    from deeptutor.services.btw_drill_tree import export_drill_tree_markdown

    resolved_ws = _resolve_workspace_id(payload.workspace_id, request)
    try:
        result = export_drill_tree_markdown(
            session_id=payload.session_id,
            workspace_id=resolved_ws,
            root_node_id=payload.root_node_id,
            title=payload.title,
            language=payload.language,
            save_to_notebook=payload.save_to_notebook,
            notebook_id=payload.notebook_id,
            notebook_name=payload.notebook_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return DrillTreeExportResponse(
        filename=result.filename,
        markdown=result.markdown,
        node_count=result.node_count,
        max_depth=result.max_depth,
        concepts=list(result.concepts),
        notebook_save=(
            DrillNotebookSaveReceipt(**result.notebook_save)
            if result.notebook_save is not None
            else None
        ),
    )
