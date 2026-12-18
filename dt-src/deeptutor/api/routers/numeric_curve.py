"""Standalone FastAPI router for Lucern v1.3.5 Boost #6C:
- ``POST /api/lab/numeric-curve`` — local deterministic Python/SymPy (<2s) curve plotting
- ``POST /api/whiteboard/lecture-closure`` — end-of-lecture mistake capture (FSRS-6) + isomorphic variant

Note: Intentionally standalone (exports ``router`` without mutating ``deeptutor/api/main.py``).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.services.lab.numeric_curve_plotter import (
    DEFAULT_SAMPLES,
    DEFAULT_TIMEOUT_SECONDS,
    NumericCurveError,
    plot_numeric_curves_async,
)
from deeptutor.services.practice.lecture_closure import (
    build_ten_subject_verification_summary,
    collect_lecture_wrong_question_and_variant,
    resolve_stem_subject_id,
)

lab_router = APIRouter()
closure_router = APIRouter()
router = APIRouter(tags=["numeric-curve", "whiteboard-closure"])


class CurveExpressionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = ""
    expr: str = ""
    x_expr: str = ""
    y_expr: str = ""
    t_range: list[float] | None = None
    label: str = ""
    tone: Literal["focal", "info", "ok", "risk"] | None = None
    kind: Literal["explicit", "parametric"] | None = None
    include_derivative: bool | None = None


class ShadedAreaInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    curve_id: str = ""
    x0: float
    x1: float
    label: str = ""


class NumericCurveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expressions: list[str | CurveExpressionSpec] = Field(..., min_length=1, max_length=4)
    x_range: list[float] = Field(default_factory=lambda: [-4.0, 4.0], min_length=2, max_length=2)
    shaded_area: list[float] | ShadedAreaInput | None = None
    sample_count: int = Field(default=DEFAULT_SAMPLES)
    title_zh: str = ""
    include_derivatives: bool = False
    subject_id: str = "h_math"
    surface: Literal["chat", "whiteboard", "practice", "reading"] = "whiteboard"
    language: Literal["zh", "en"] = "zh"
    timeout_s: float = Field(default=DEFAULT_TIMEOUT_SECONDS)


class FunctionCurveItem(BaseModel):
    id: str
    label: str
    points: list[list[float]]
    tone: Literal["focal", "info", "ok", "risk"]


class FunctionShadedArea(BaseModel):
    curve_id: str
    x0: float
    x1: float
    label: str | None = None


class FunctionAnnotationItem(BaseModel):
    x: float
    y: float
    text: str


class NumericCurveResponse(BaseModel):
    kind: Literal["function_micro_element"] = "function_micro_element"
    title_zh: str
    x_range: list[float]
    y_range: list[float]
    curves: list[FunctionCurveItem]
    shaded_area: FunctionShadedArea | None = None
    annotations: list[FunctionAnnotationItem] = Field(default_factory=list)
    verification_meta: dict[str, Any]
    verification_summary: dict[str, Any] | None = None


class LectureClosureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=1, max_length=4000)
    correct_answer: str = ""
    user_answer: str = ""
    explanation: str = ""
    subject_id: str = ""
    knowledge_point_id: str = ""
    mastery_path_id: str = ""
    deck_id: str = ""
    frame_id: str = ""
    question_id: str = ""
    options: dict[str, str] | None = None
    misconception_code: str = ""
    language: Literal["zh", "en"] = "zh"
    session_id: str = ""
    allow_llm_variant: bool = False


class LectureClosureResponse(BaseModel):
    notebook_item_id: int
    fsrs_scheduled: bool = True
    mutates_verified_mastered: Literal[False] = False
    fsrs_state: dict[str, Any]
    isomorphic_variant: dict[str, Any]
    verification_summary: dict[str, Any]


def _landmark_quantities(result: dict[str, Any], *, zh: bool) -> list[dict[str, str]]:
    landmarks = (result.get("verification_meta") or {}).get("exact_landmarks") or {}
    quantities: list[dict[str, str]] = []
    for item in (landmarks.get("extrema") or [])[:3]:
        kind = str(item.get("kind") or "")
        tag = "极大值" if kind == "local_max" else ("极小值" if kind == "local_min" else "驻点")
        if not zh:
            tag = (
                "Local max"
                if kind == "local_max"
                else ("Local min" if kind == "local_min" else "Stationary")
            )
        quantities.append(
            {
                "label": tag,
                "value": f"({item.get('exact_x', item.get('x'))}, {item.get('exact_y', item.get('y'))})",
                "unit": "",
                "exact": f"({item.get('exact_x', item.get('x'))}, {item.get('exact_y', item.get('y'))})",
            }
        )
    for item in (landmarks.get("zeros") or [])[:3]:
        quantities.append(
            {
                "label": "零点" if zh else "zero",
                "value": f"x = {item.get('exact_x', item.get('x'))}",
                "unit": "",
                "exact": str(item.get("exact_x", item.get("x"))),
            }
        )
    for item in (landmarks.get("intersections") or [])[:2]:
        quantities.append(
            {
                "label": "交点" if zh else "intersection",
                "value": f"({item.get('exact_x', item.get('x'))}, {item.get('exact_y', item.get('y'))})",
                "unit": "",
                "exact": f"({item.get('exact_x', item.get('x'))}, {item.get('exact_y', item.get('y'))})",
            }
        )
    for item in (landmarks.get("singularities") or [])[:2]:
        is_rem = item.get("kind") == "removable"
        lbl = ("可去奇点" if is_rem else "极点") if zh else ("removable" if is_rem else "pole")
        val = (
            f"x = {item.get('exact_x', item.get('x'))} → {item.get('limit', item.get('y'))}"
            if is_rem
            else f"x = {item.get('exact_x', item.get('x'))}"
        )
        quantities.append({"label": lbl, "value": val, "unit": "", "exact": val})
    integral = landmarks.get("integral")
    if isinstance(integral, dict) and integral.get("value") is not None:
        quantities.append(
            {
                "label": "定积分" if zh else "integral",
                "value": str(integral.get("exact") or integral.get("value")),
                "unit": "",
                "exact": str(integral.get("exact") or integral.get("value")),
            }
        )
    return quantities


@lab_router.post(
    "/numeric-curve",
    response_model=NumericCurveResponse,
    response_model_exclude_none=True,
)
async def plot_numeric_curve_endpoint(payload: NumericCurveRequest) -> NumericCurveResponse:
    """Compute a SymPy-verified numeric curve spec inside an isolated pure-math subprocess."""
    expr_items: list[str | dict[str, Any]] = [
        item if isinstance(item, str) else item.model_dump(exclude_none=True)
        for item in payload.expressions
    ]
    shade_arg: list[float] | dict[str, Any] | None = (
        payload.shaded_area.model_dump(exclude_none=True)
        if isinstance(payload.shaded_area, ShadedAreaInput)
        else payload.shaded_area
    )

    try:
        result = await plot_numeric_curves_async(
            expr_items,
            x_range=payload.x_range,
            shaded_area=shade_arg,
            sample_count=payload.sample_count,
            title_zh=payload.title_zh,
            include_derivatives=payload.include_derivatives,
            timeout_s=payload.timeout_s,
        )
    except NumericCurveError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    zh = payload.language == "zh"
    try:
        resolved_subj = resolve_stem_subject_id(payload.subject_id or "h_math")
    except ValueError:
        resolved_subj = "h_math"

    expr_summary = ", ".join(
        item if isinstance(item, str) else (item.expr or f"({item.x_expr}, {item.y_expr})")
        for item in payload.expressions
    )
    vm = result.get("verification_meta") or {}
    is_symbolic_mode = vm.get("verification_mode") == "symbolic"
    verified_flag = bool(vm.get("sympy_verified", False))
    summary = build_ten_subject_verification_summary(
        resolved_subj,
        surface=payload.surface,
        verified=verified_flag,
        elapsed_ms=vm.get("elapsed_ms"),
        engine_override="sympy_symbolic",
        expression=expr_summary,
        verified_quantities=_landmark_quantities(result, zh=zh),
        steps=[
            {
                "index": 1,
                "title": "纯数学安全表达式校验" if zh else "Pure-math expression safety check",
                "detail": expr_summary,
                "result": "通过" if zh else "Passed",
            },
            {
                "index": 2,
                "title": (
                    ("隔离子进程 SymPy 符号求导与关键点精确求解" if is_symbolic_mode else "隔离子进程 SymPy 解析与高精度数值关键点求解")
                    if zh
                    else (
                        "Isolated subprocess SymPy symbolic & landmark verification"
                        if is_symbolic_mode
                        else "Isolated subprocess SymPy parse & high-precision numeric landmarks"
                    )
                ),
                "detail": (
                    f"{vm.get('sample_count', DEFAULT_SAMPLES)} 采样点 · {vm.get('elapsed_ms', 0)} ms"
                    if zh
                    else f"{vm.get('sample_count', DEFAULT_SAMPLES)} pts · {vm.get('elapsed_ms', 0)} ms"
                ),
                "result": ("已验算" if verified_flag else "待复核") if zh else ("Verified" if verified_flag else "Unverified"),
            },
        ],
        language=payload.language,
    )

    return NumericCurveResponse(**result, verification_summary=summary)


@closure_router.post("/lecture-closure", response_model=LectureClosureResponse)
async def whiteboard_lecture_closure_endpoint(
    payload: LectureClosureRequest,
) -> LectureClosureResponse:
    """Capture a lecture wrong question into Question Notebook (FSRS-6) and return 1 isomorphic variant."""
    try:
        res = await collect_lecture_wrong_question_and_variant(
            question=payload.question,
            correct_answer=payload.correct_answer,
            user_answer=payload.user_answer,
            explanation=payload.explanation,
            subject_id=payload.subject_id,
            knowledge_point_id=payload.knowledge_point_id,
            mastery_path_id=payload.mastery_path_id,
            deck_id=payload.deck_id,
            frame_id=payload.frame_id,
            question_id=payload.question_id,
            options=payload.options,
            misconception_code=payload.misconception_code,
            language=payload.language,
            session_id=payload.session_id,
            allow_llm_variant=payload.allow_llm_variant,
        )
        return LectureClosureResponse(**res)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


router.include_router(lab_router, prefix="/api/lab")
router.include_router(closure_router, prefix="/api/whiteboard")


__all__ = [
    "CurveExpressionSpec",
    "LectureClosureRequest",
    "LectureClosureResponse",
    "NumericCurveRequest",
    "NumericCurveResponse",
    "ShadedAreaInput",
    "closure_router",
    "lab_router",
    "router",
]
