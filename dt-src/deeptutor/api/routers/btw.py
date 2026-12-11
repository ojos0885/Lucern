"""Ephemeral zero-pollution /btw side-question endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from deeptutor.api.contracts.responses.btw import BtwRequest, BtwResponse

router = APIRouter()


@router.post(
    "/btw",
    response_model=BtwResponse,
    operation_id="ask_chat_btw",
    summary="Ask a zero-pollution ephemeral side-question",
    openapi_extra={"x-contract-surface": "browser"},
)
async def ask_btw(payload: BtwRequest) -> BtwResponse:
    """Answer an ephemeral /btw side-question without mutating sessions, FSRS, or hint state."""
    from deeptutor.services.session.btw_service import answer_btw_question

    result = await answer_btw_question(
        question=payload.question,
        context_excerpt=payload.context_excerpt,
        parent_session_id=payload.parent_session_id,
        material_id=payload.material_id,
        locator=payload.locator,
        step_scaffold_session_id=payload.step_scaffold_session_id,
        frame_id=payload.frame_id,
        language=payload.language,
    )
    return BtwResponse(**result)
