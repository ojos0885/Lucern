"""FastAPI router for SymPy Interactive Formula Anatomy Card (`/api/formula-anatomy/*`)."""

from __future__ import annotations

from fastapi import APIRouter

from deeptutor.services.formula_anatomy.schemas import (
    FormulaAnatomyRequest,
    FormulaAnatomyResponse,
)

router = APIRouter()


@router.post(
    "/analyze",
    response_model=FormulaAnatomyResponse,
    operation_id="analyze_formula_anatomy",
    summary="Dissect a single LaTeX formula with SymPy verification, symbol anatomy, and 0-LLM cross-page origin lookup",
)
async def analyze_formula_endpoint(
    payload: FormulaAnatomyRequest,
) -> FormulaAnatomyResponse:
    """Analyze a formula with isolated SymPy verification and optional LLM semantic enrichment."""
    from deeptutor.services.formula_anatomy.service import analyze_formula_anatomy

    return await analyze_formula_anatomy(payload)
