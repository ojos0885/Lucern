"""FastAPI router for 100-point Feynman Rubric Verification (`/api/feynman/*`)."""

from __future__ import annotations

from fastapi import APIRouter

from deeptutor.services.feynman.schemas import (
    FeynmanRubricRequest,
    FeynmanRubricResponse,
)

router = APIRouter()


@router.post(
    "/evaluate",
    response_model=FeynmanRubricResponse,
    operation_id="evaluate_feynman_rubric",
    summary="Evaluate a learner's Feynman teach-back explanation on a 0–100 rubric with strict FSRS-6 promotion gating",
    openapi_extra={"x-contract-surface": "browser"},
)
async def evaluate_feynman_endpoint(
    payload: FeynmanRubricRequest,
) -> FeynmanRubricResponse:
    """Run 100-point Feynman rubric scoring with honest offline degradation and strict >=80 FSRS-6 promotion gate."""
    from deeptutor.services.feynman.service import evaluate_feynman_rubric

    return await evaluate_feynman_rubric(payload)
