"""Strict Pydantic v2 schemas for the SymPy Formula Anatomy Card service."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FormulaSpan(BaseModel):
    """Exact character span `[start, end)` inside `normalized_latex`."""

    model_config = ConfigDict(extra="forbid")

    start: int = Field(..., ge=0)
    end: int = Field(..., ge=0)


class FormulaSymbolItem(BaseModel):
    """One interactive clickable symbol/operator token inside a formula."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=64)
    token_latex: str = Field(..., min_length=1, max_length=160)
    display_name: str = Field(..., min_length=1, max_length=120)
    role: Literal[
        "operator",
        "variable",
        "parameter",
        "constant",
        "function",
        "bound",
        "relation",
    ] = "variable"
    intuition: str = Field(..., max_length=600)
    dimension_or_scope: str = Field(..., max_length=320)
    common_misconception: str = Field(..., max_length=400)
    match_spans: list[FormulaSpan] = Field(default_factory=list)


class FormulaQuadrantAnalogy(BaseModel):
    """Quadrant 2: either familiar-domain structural analogy (with breakdown boundary) or geometric intuition."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["analogy", "geometric_intuition"] = "geometric_intuition"
    domain_label: str = Field(default="", max_length=120)
    content: str = Field(..., max_length=800)
    breakdown_boundary: str = Field(default="", max_length=400)
    analogy_gate_reason: str = Field(default="", max_length=80)


class FormulaCrossPageOrigin(BaseModel):
    """Quadrant 4: zero-LLM cross-page first appearance locator in a PDF/reading material."""

    model_config = ConfigDict(extra="forbid")

    symbol_latex: str = Field(..., min_length=1, max_length=120)
    plain_symbol: str = Field(..., min_length=1, max_length=64)
    first_page: int = Field(..., ge=1)
    snippet: str = Field(default="", max_length=320)
    occurrences: list[int] = Field(default_factory=list)
    source: Literal["glossary", "regex_scan"] = "regex_scan"


class FormulaQuadrants(BaseModel):
    """Four-quadrant structural breakdown of the formula."""

    model_config = ConfigDict(extra="forbid")

    essence: str = Field(..., max_length=600)
    analogy_or_intuition: FormulaQuadrantAnalogy
    preconditions_and_counterexample: str = Field(..., max_length=800)
    cross_page_origins: list[FormulaCrossPageOrigin] = Field(default_factory=list)


class FormulaDerivationStep(BaseModel):
    """One step in the interactive derivation player & self-derive mask."""

    model_config = ConfigDict(extra="forbid")

    step_index: int = Field(..., ge=1, le=50)
    title: str = Field(..., max_length=140)
    latex: str = Field(..., max_length=600)
    explanation: str = Field(..., max_length=600)
    is_key_transform: bool = False
    hint: str = Field(default="", max_length=240)


class SympyCheckDetail(BaseModel):
    """Single deterministic SymPy check result."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["identity", "numerical_probe", "dimensional", "parse", "simplify"]
    passed: bool
    label: str = Field(..., max_length=120)
    detail: str = Field(..., max_length=320)


class FormulaSympyVerification(BaseModel):
    """Summary of deterministic SymPy sandbox verification."""

    model_config = ConfigDict(extra="forbid")

    sympy_verified: bool = False
    status: Literal["verified", "partial", "flagged", "unparseable", "degraded"] = "unparseable"
    summary: str = Field(default="", max_length=400)
    parsed_symbols: list[str] = Field(default_factory=list)
    simplified_form: str = Field(default="", max_length=320)
    checks: list[SympyCheckDetail] = Field(default_factory=list)
    elapsed_ms: float = Field(default=0.0, ge=0.0)


class FormulaAnatomyRequest(BaseModel):
    """Request payload for `POST /api/formula-anatomy/analyze`."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    latex: str = Field(..., min_length=1, max_length=1200)
    context: str = Field(default="", max_length=2000)
    material_id: str | None = Field(default=None, max_length=128)
    current_page: int | None = Field(default=None, ge=1, le=100000)
    locale: Literal["zh", "en"] = "zh"
    material_kind: Literal["general", "paper"] = "general"
    explicit_pure_math: bool = False
    bypass_cache: bool = False
    workspace_id: str | None = Field(default=None, max_length=128)

    @field_validator("latex")
    @classmethod
    def _reject_empty_after_delimiters(cls, value: str) -> str:
        from .tokenizer import normalize_formula_latex

        if not normalize_formula_latex(value):
            raise ValueError("Formula LaTeX must contain non-empty math content.")
        return value


class FormulaAnatomyResponse(BaseModel):
    """Complete interactive Formula Anatomy Card response."""

    model_config = ConfigDict(extra="forbid")

    normalized_latex: str = Field(..., min_length=1, max_length=1200)
    domain_signature: str = Field(..., min_length=1, max_length=160)
    locale: Literal["zh", "en"] = "zh"
    title: str = Field(..., min_length=1, max_length=160)
    source_mode: Literal["llm_enriched", "sympy_offline"] = "sympy_offline"
    cache_hit: bool = False
    sympy_verified: bool = False
    verification: FormulaSympyVerification
    symbols: list[FormulaSymbolItem] = Field(default_factory=list)
    quadrants: FormulaQuadrants
    derivation_steps: list[FormulaDerivationStep] = Field(default_factory=list)
    latency_ms: float = Field(default=0.0, ge=0.0)
    degraded_reason: str = Field(default="", max_length=80)
