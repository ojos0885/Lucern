"""Ephemeral zero-pollution /btw side-question endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import ConfigDict, Field, field_validator

from deeptutor.api.contracts.responses.btw import BtwRequest, BtwResponse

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
