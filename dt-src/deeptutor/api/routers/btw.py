"""Ephemeral zero-pollution /btw side-question endpoint."""

from __future__ import annotations

from collections.abc import AsyncGenerator
import json
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import ConfigDict, Field, field_validator

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses.btw import (
    BtwRequest,
    BtwResponse,
    BtwStreamRequest,
)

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
    from deeptutor.services.session.btw_service import stream_btw_question

    async def event_stream() -> AsyncGenerator[str, None]:
        gen = stream_btw_question(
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
            analogy_directive=payload.analogy_directive,
            image_base64=payload.image_base64,
            image_mime_type=payload.image_mime_type,
            language=payload.language,
        )
        try:
            async for item in gen:
                if await request.is_disconnected():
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
