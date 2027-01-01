"""Universal CustomLectureCompiler (v1.3.5 Boost #6B).

Compiles an interactive 3–6 frame whiteboard lecture from ANY learner input source
(photo problem, wrong question, PDF excerpt, or free question) without requiring a
pre-bound ``path_id`` + ``kp_id`` mastery syllabus node.

Two-stage pipeline:
1. **Stage 1 — SymPy Grounded Fact Sheet** (compute before speaking):
   Extracts verifiable STEM expressions/parameters (calculus extrema/derivatives/
   integrals/limits, algebraic equations/systems, matrix eigenvalues, physics
   inclined-plane mechanics & electric circuits, chemistry molar/pH) and executes
   AST-whitelisted SymPy scripts inside ``deeptutor.core.pure_math_sandbox``
   (short-lived isolated subprocess, strict timeout, zero secrets). Pure conceptual
   questions are honestly flagged ``sympy_verified=False`` (``conceptual``) and
   never receive fabricated verification badges.
2. **Stage 2 — 3–6 Frame Director Compilation & Zero-Crash Degradation**:
   Compiles a 100% ``WhiteboardLessonDeck``-compatible lecture extended with
   ``custom_meta`` (``source_kind``, ``pace_mode``, ``verified_facts``,
   ``pdf_anchor``, ``closure_seed``). Enforces ``reasoning_effort >= medium``,
   Iron Law #6 (no English degradation on Chinese queries, zero internal ID or CoT
   leakage), and deterministic grounded fallback on no-key / HTTP 429 / timeout
   without ever raising 500.

Layering contract:
- Pure learning module: MUST NOT import ``deeptutor.api``, ``fastapi``, or ``electron``.
"""

from __future__ import annotations

import ast
import asyncio
from collections.abc import AsyncGenerator, Mapping
import hashlib
import inspect
from itertools import pairwise
import logging
import math
import re
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deeptutor.core.pure_math_sandbox import (
    PureMathExecOutcome,
    inspect_pure_math_python,
    run_ephemeral_sympy_worker_async,
)
from deeptutor.learning import lecture_limits
from deeptutor.learning.whiteboard_compiler import (
    BoardMarkdownBlock,
    CitationAnchor,
    ConceptHeadingBlock,
    FormulaAnatomyCardSpec,
    FormulaAnatomySymbolItem,
    FunctionAnnotationItem,
    FunctionCurveItem,
    FunctionMicroElementSpec,
    FunctionProcessStepItem,
    FunctionShadedArea,
    KpiBarItem,
    KpiCalloutSpec,
    KpiComparisonBarSpec,
    LessonPhaseLiteral,
    MatrixGridTransformSpec,
    MicroChartBlock,
    PendingQuickChecks,
    QuickCheckAnchorBlock,
    VectorAngleItem,
    VectorArrowItem,
    VectorForceDiagramSpec,
    WhiteboardBlock,
    WhiteboardLessonDeck,
    WhiteboardLessonFrame,
    WhiteboardQuickCheckSpec,
    _build_narration,
    _clean_student_heading,
    _normalize_board_katex,
    _truncate_preserving_math,
    has_incomplete_board_math,
    normalize_chem_board_text,
)
from deeptutor.services.practice.math_verifier import latex_to_python_expr
from deeptutor.utils.latex.balanced import read_group
from deeptutor.utils.latex.compact_commands import restore_decoded_commands

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Public Schema Types
# ---------------------------------------------------------------------------

CustomLectureSourceKind = Literal[
    "photo_problem",
    "wrong_question",
    "pdf_excerpt",
    "free_question",
]
CustomLecturePaceMode = Literal["fast_45s", "standard", "socratic"]
CustomLectureLanguage = Literal["zh", "en"]
VerificationMode = Literal[
    "sympy_verified",
    "conceptual",
    "unverified_timeout",
    "unverified_error",
]
SolverDomain = Literal[
    "calculus",
    "algebra",
    "linear_algebra",
    "physics_mechanics",
    "physics_circuit",
    "chemistry_stoichiometry",
    "arithmetic",
    "conceptual",
]

MIN_CUSTOM_LECTURE_REASONING_EFFORT = "medium"
_HIGH_EFFORT_LEVELS = frozenset({"medium", "high", "xhigh", "max"})
_PACE_FRAME_BOUNDS: dict[CustomLecturePaceMode, tuple[int, int, int]] = {
    # (min_frames, default_frames, max_frames)
    "fast_45s": (3, 3, 3),
    "standard": (4, 4, 5),
    "socratic": (4, 5, 6),
}

_SYMPY_SANDBOX_TIMEOUT_S = 8.0
_SYMPY_MEMORY_LIMIT_MB = 512
_DEFAULT_LLM_TIMEOUT_S = 45.0
_FACT_PREFIX = "FACT_PY:"


class PdfContextInput(BaseModel):
    """Optional PDF source context anchoring a custom lecture to an original page."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    material_id: str = Field(default="", max_length=200)
    page_number: int | None = Field(default=None, ge=1, le=99999)
    excerpt_text: str = Field(default="", max_length=6000)
    quote_locator: str = Field(default="", max_length=400)
    title: str = Field(default="", max_length=240)
    page_anchors: list[int] = Field(default_factory=list)


class CustomLectureRequest(BaseModel):
    """Unified input contract across photo problems, wrong questions, PDF excerpts, and free questions."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_kind: CustomLectureSourceKind = "free_question"
    question_text: str = Field(default="", max_length=6000)
    image_description: str = Field(default="", max_length=4000)
    wrong_question_id: str | None = Field(default=None, max_length=200)
    pdf_context: PdfContextInput | None = None
    subject_hint: str = Field(default="", max_length=120)
    pace_mode: CustomLecturePaceMode = "standard"
    language: CustomLectureLanguage = "zh"
    data_saver_mode: bool = False

    @model_validator(mode="after")
    def _ensure_non_empty_content(self) -> CustomLectureRequest:
        has_q = bool(self.question_text.strip())
        has_img = bool(self.image_description.strip())
        has_pdf = bool(self.pdf_context and self.pdf_context.excerpt_text.strip())
        has_wrong_id = bool(self.wrong_question_id and self.wrong_question_id.strip())
        if not (has_q or has_img or has_pdf or has_wrong_id):
            raise ValueError(
                "At least one of question_text, image_description, pdf_context.excerpt_text, "
                "or wrong_question_id must be provided."
            )
        return self


class VerifiedFactCoordinate(BaseModel):
    """A SymPy-verified 2D key point (extremum, root, intercept, etc.)."""

    model_config = ConfigDict(extra="forbid")

    x: float
    y: float
    label: str = ""


class VerifiedFactSheet(BaseModel):
    """Read-only Stage-1 Grounded Fact Sheet computed before calling the director LLM."""

    model_config = ConfigDict(extra="forbid")

    sympy_verified: bool = False
    verification_mode: VerificationMode = "conceptual"
    solver_domain: SolverDomain = "conceptual"
    expressions: list[str] = Field(default_factory=list)
    computed_values: dict[str, Any] = Field(default_factory=dict)
    key_coordinates: list[VerifiedFactCoordinate] = Field(default_factory=list)
    verification_summary: str = ""
    sandbox_mode: str = "none"
    elapsed_ms: int = Field(default=0, ge=0)


class PdfAnchorSpec(BaseModel):
    """Side-by-side PDF reference anchor attached to a compiled custom lecture."""

    model_config = ConfigDict(extra="forbid")

    material_id: str = ""
    page_number: int = Field(default=1, ge=1)
    excerpt_text: str = ""
    quote_locator: str = ""
    title: str = ""
    frame_page_map: dict[str, int] = Field(default_factory=dict)


class ClosureSeedSpec(BaseModel):
    """Closure metadata enabling mistake capture and isomorphic variant generation (#6C)."""

    model_config = ConfigDict(extra="forbid")

    wrong_question_capture_ready: bool = True
    wrong_question_id: str | None = None
    capture_title: str = ""
    capture_summary: str = ""
    isomorphic_variant_seed: dict[str, Any] = Field(default_factory=dict)


class CustomLectureMeta(BaseModel):
    """Extension metadata carried alongside a WhiteboardLessonDeck."""

    model_config = ConfigDict(extra="forbid")

    source_kind: CustomLectureSourceKind
    pace_mode: CustomLecturePaceMode
    language: CustomLectureLanguage = "zh"
    data_saver_mode: bool = False
    reasoning_effort_applied: str = MIN_CUSTOM_LECTURE_REASONING_EFFORT
    degraded: bool = False
    degraded_reason: str | None = None
    verified_facts: VerifiedFactSheet
    pdf_anchor: PdfAnchorSpec | None = None
    closure_seed: ClosureSeedSpec


class CustomLectureResponse(WhiteboardLessonDeck):
    """100% WhiteboardLessonDeck-compatible response extended with ``custom_meta``."""

    custom_meta: CustomLectureMeta

    def to_whiteboard_deck(self) -> WhiteboardLessonDeck:
        """Return a pure ``WhiteboardLessonDeck`` instance without extension metadata."""
        return WhiteboardLessonDeck.model_validate(self.model_dump(exclude={"custom_meta"}))


# ---------------------------------------------------------------------------
# Text Sanitization & Iron Law #6 Helpers
# ---------------------------------------------------------------------------

_THINK_TAG_RE = re.compile(
    r"<(?:think|thought|reasoning|analysis)>[\s\S]*?</(?:think|thought|reasoning|analysis)>",
    re.IGNORECASE,
)
_COT_LINE_RE = re.compile(
    r"(?im)^(?:\s*(?:thinking process|internal reasoning|chain of thought|scratchpad)\s*[:：].*)$"
)
_INTERNAL_ID_LEAK_RE = re.compile(
    r"(?:"
    r"\bcustom:(?:photo_problem|wrong_question|pdf_excerpt|free_question):[a-f0-9]{6,32}\b"
    r"|\bdeck:custom:[a-f0-9]{6,32}\b"
    r"|\b(?:path_id|kp_id|kc_id|deck_id)\s*[:=]\s*[^\s,，。；;]+"
    r"|\b(?:j|h|u)_(?:math|phys|chem|bio|calc|linalg|prob)\.u\d+\.t\d+(?:\.s\d+)?\b"
    r"|\bpep_2012\b"
    r")"
)
_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"\b[A-Za-z]{3,}\b")
_MATH_SEGMENT_STRIP_RE = re.compile(
    r"\$\$[\s\S]*?\$\$|\$[^$\n]+\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]"
)
_MATH_TOKEN_ALLOW_EN = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "exp",
        "log",
        "sqrt",
        "abs",
        "lim",
        "max",
        "min",
        "det",
        "rank",
        "sympy",
        "pdf",
        "katex",
        "ohm",
        "emf",
        "mol",
        "ph",
        "net",
        "ext",
        "tot",
        "true",
        "false",
        "null",
        "var",
        "const",
    }
)


def _strip_cot_and_internal_ids(text: str) -> str:
    """Remove CoT tags, scratchpad prefixes, and internal curriculum/custom IDs (Iron Law #6)."""
    if not text:
        return ""
    cleaned = _THINK_TAG_RE.sub("", text)
    cleaned = _COT_LINE_RE.sub("", cleaned)
    cleaned = _INTERNAL_ID_LEAK_RE.sub("", cleaned)
    cleaned = _clean_student_heading(cleaned) if "\n" not in cleaned else cleaned
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


def _looks_like_degraded_english_prose(text: str) -> bool:
    """Return True when a supposed Chinese text has degraded into long English prose."""
    stripped = _MATH_SEGMENT_STRIP_RE.sub(" ", text or "")
    cjk_count = len(_CJK_CHAR_RE.findall(stripped))
    en_words = [
        w.lower() for w in _LATIN_WORD_RE.findall(stripped) if w.lower() not in _MATH_TOKEN_ALLOW_EN
    ]
    if len(en_words) >= 18 and cjk_count < 6:
        return True
    if len(en_words) >= 30 and cjk_count < len(en_words) * 0.25:
        return True
    return False


def _format_number_clean(value: float, digits: int = 4) -> str:
    if not math.isfinite(value):
        return str(value)
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.{digits}f}".rstrip("0").rstrip(".")


_UNICODE_SUP_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
_UNICODE_SUP_RUN_RE = re.compile(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)")
_ION_CHARGE_SUP_RE = re.compile(r"(?<=[A-Za-z)])([⁺⁻])(?![⁰¹²³⁴⁵⁶⁷⁸⁹])")
_VULGAR_FRACTION_MAP = {
    "½": "(1/2)",
    "⅓": "(1/3)",
    "⅔": "(2/3)",
    "¼": "(1/4)",
    "¾": "(3/4)",
    "⅕": "(1/5)",
    "⅖": "(2/5)",
    "⅗": "(3/5)",
    "⅘": "(4/5)",
    "⅙": "(1/6)",
    "⅚": "(5/6)",
    "⅛": "(1/8)",
    "⅜": "(3/8)",
    "⅝": "(5/8)",
    "⅞": "(7/8)",
}


def _normalize_stem_text(text: str) -> str:
    """Normalize fullwidth symbols & Unicode math punctuation for extraction."""
    s = str(text or "")
    # Preserve chemical ion charges like H⁺ -> H+, OH⁻ -> OH- before exponent grouping
    s = _ION_CHARGE_SUP_RE.sub(lambda m: "+" if m.group(1) == "⁺" else "-", s)

    # Convert contiguous Unicode superscript runs (e.g. 10⁻³ -> 10^(-3), x² -> x^2)
    def _sup_to_caret(m: re.Match[str]) -> str:
        ascii_exp = m.group(1).translate(_UNICODE_SUP_TRANS)
        if len(ascii_exp) == 1 and ascii_exp.isdigit():
            return f"^{ascii_exp}"
        return f"^({ascii_exp})"

    s = _UNICODE_SUP_RUN_RE.sub(_sup_to_caret, s)
    for frac_ch, frac_repl in _VULGAR_FRACTION_MAP.items():
        s = s.replace(frac_ch, frac_repl)
    # Convert √3 -> sqrt(3) and √(x+1) -> sqrt(x+1)
    s = re.sub(r"√\s*\(", "sqrt(", s)
    s = re.sub(r"√\s*(\d+(?:\.\d+)?|[A-Za-z])", r"sqrt(\1)", s)
    replacements = {
        "＝": "=",
        "＋": "+",
        "－": "-",
        "−": "-",
        "–": "-",
        "—": "-",
        "×": "*",
        "·": "*",
        "÷": "/",
        "（": "(",
        "）": ")",
        "［": "[",
        "］": "]",
        "，": ",",
        "；": ";",
        "：": ":",
        "°": " deg ",
        "Ω": " ohm ",
        "μ": "mu",
        "θ": "theta",
        "π": "pi",
        "√": "sqrt",
    }
    for src, dst in replacements.items():
        s = s.replace(src, dst)
    return s


def _strip_balanced_outer_parens(expr: str) -> str:
    """Strip one or more balanced outer ``(...)`` pairs without damaging ``sin(x)`` or ``(x+1)(x-1)``."""
    s = expr.strip()
    while len(s) >= 2 and s[0] == "(" and s[-1] == ")":
        depth = 0
        wraps_all = True
        for idx, ch in enumerate(s):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and idx < len(s) - 1:
                    wraps_all = False
                    break
        if wraps_all and depth == 0:
            s = s[1:-1].strip()
        else:
            break
    return s


def _iter_latex_math_segments(text: str) -> list[str]:
    """Extract inline/display LaTeX bodies from ``$...$``, ``$$...$$``, ``\\(...\\)``, and ``\\[...\\]``."""
    segments: list[str] = []
    for m in re.finditer(
        r"\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$|\\\(([\s\S]+?)\\\)|\\\[([\s\S]+?)\\\]",
        text,
    ):
        body = next((g for g in m.groups() if g is not None), "").strip()
        if body:
            segments.append(body)
    return segments


# ---------------------------------------------------------------------------
# Safe Math Expression -> SymPy AST Compiler (Zero eval / Zero sympify)
# ---------------------------------------------------------------------------

_SAFE_MATH_FUNCS: dict[str, str] = {
    "sin": "sp.sin",
    "cos": "sp.cos",
    "tan": "sp.tan",
    "asin": "sp.asin",
    "acos": "sp.acos",
    "atan": "sp.atan",
    "sinh": "sp.sinh",
    "cosh": "sp.cosh",
    "tanh": "sp.tanh",
    "exp": "sp.exp",
    "ln": "sp.log",
    "log": "sp.log",
    "sqrt": "sp.sqrt",
    "abs": "sp.Abs",
}
_SAFE_MATH_CONSTS: dict[str, str] = {
    "pi": "sp.pi",
    "e": "sp.E",
    "E": "sp.E",
}
_MAX_EXPR_AST_NODES = 120
_MAX_EXPR_EXPONENT = 16


def _insert_implicit_multiplication(expr: str) -> str:
    """Convert common algebraic notation like ``3x^2``, ``2(x+1)``, ``x e^x``, or ``x sin(x)`` into valid Python syntax."""
    s = expr.strip()
    s = s.replace("^", "**")
    # Protect function names before splitting implicit multiplication
    fn_alt = "|".join(sorted(_SAFE_MATH_FUNCS.keys(), key=len, reverse=True))
    # 3x -> 3*x, 2sin(x) -> 2*sin(x), 2(x+1) -> 2*(x+1), leaving scientific notation like 1e-3 intact
    s = re.sub(r"(\d)\s*(?!(?:e|E)[+-]?\d)([A-Za-z(])", r"\1*\2", s)
    # )( -> )*(, )x -> )*x
    s = re.sub(r"\)\s*([A-Za-z0-9(])", r")*\1", s)
    # x(x+1) -> x*(x+1), but NOT sin(x) / cos(x) / sqrt(x)
    s = re.sub(rf"\b(?!{fn_alt}\b)([A-Za-z])\s*\(", r"\1*(", s)
    # Space-separated products like `x e**x`, `x sin(x)`, `pi x`, `x ln(x)`
    s = re.sub(
        rf"\b(?!(?:{fn_alt})\b)([A-Za-z]|pi)\s+(?=(?:{fn_alt})\s*\(|[A-Za-z]\b|pi\b)",
        r"\1*",
        s,
    )
    return s


def _compile_safe_sympy_expr(
    raw_expr: str, allowed_vars: set[str], *, domain_terms: list[tuple[str, str]] | None = None
) -> str | None:
    """Convert a math/LaTeX string into an AST-verified SymPy Python expression string.

    NEVER uses ``sympify`` or ``eval``. Returns ``None`` if any token or AST node
    falls outside the strict mathematical whitelist.
    """
    raw = str(raw_expr or "").strip()
    if not raw or len(raw) > 220:
        return None
    raw = raw.strip("$").strip()
    if "\\" in raw or "{" in raw:
        # Normalize Unicode operators/superscripts before LaTeX -> Python conversion
        pre_tex = _UNICODE_SUP_RUN_RE.sub(
            lambda m: (
                f"^{m.group(1).translate(_UNICODE_SUP_TRANS)}"
                if len(m.group(1)) == 1 and m.group(1).translate(_UNICODE_SUP_TRANS).isdigit()
                else f"^({m.group(1).translate(_UNICODE_SUP_TRANS)})"
            ),
            raw,
        )
        for src, dst in (
            ("−", "-"),
            ("–", "-"),
            ("—", "-"),
            ("－", "-"),
            ("＋", "+"),
            ("×", "*"),
            ("·", "*"),
            ("÷", "/"),
            ("π", r"\pi"),
        ):
            pre_tex = pre_tex.replace(src, dst)
        converted = latex_to_python_expr(pre_tex)
    else:
        converted = _normalize_stem_text(raw)
    py_str = _insert_implicit_multiplication(converted)
    try:
        tree = ast.parse(py_str, mode="eval")
    except SyntaxError:
        return None

    node_count = 0

    def _emit(node: ast.AST) -> str | None:
        nonlocal node_count
        node_count += 1
        if node_count > _MAX_EXPR_AST_NODES:
            return None

        if isinstance(node, ast.Expression):
            return _emit(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                return None
            if isinstance(node.value, int):
                return f"sp.Integer({node.value})"
            if isinstance(node.value, float) and math.isfinite(node.value):
                return f"sp.Rational({repr(str(node.value))})"
            return None
        if isinstance(node, ast.Name):
            if node.id in allowed_vars:
                return node.id
            if node.id in _SAFE_MATH_CONSTS:
                return _SAFE_MATH_CONSTS[node.id]
            return None
        if isinstance(node, ast.UnaryOp):
            operand = _emit(node.operand)
            if operand is None:
                return None
            if isinstance(node.op, ast.UAdd):
                return f"(+{operand})"
            if isinstance(node.op, ast.USub):
                return f"(-{operand})"
            return None
        if isinstance(node, ast.BinOp):
            left = _emit(node.left)
            right = _emit(node.right)
            if left is None or right is None:
                return None
            if isinstance(node.op, ast.Add):
                return f"({left} + {right})"
            if isinstance(node.op, ast.Sub):
                return f"({left} - {right})"
            if isinstance(node.op, ast.Mult):
                return f"({left} * {right})"
            if isinstance(node.op, ast.Div):
                # The denominator may disappear even before simplify(), e.g. x/x.
                if domain_terms is not None:
                    domain_terms.append((right, "nonzero"))
                return f"({left} / {right})"
            if isinstance(node.op, ast.Pow):
                if isinstance(node.right, ast.Constant) and isinstance(
                    node.right.value, (int, float)
                ):
                    if abs(float(node.right.value)) > _MAX_EXPR_EXPONENT:
                        return None
                power = f"({left} ** {right})"
                if domain_terms is not None and not (
                    isinstance(node.right, ast.Constant) and isinstance(node.right.value, int)
                ):
                    domain_terms.append((power, "interior"))
                return power
            return None
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.keywords:
                return None
            fn = _SAFE_MATH_FUNCS.get(node.func.id)
            if fn is None or not (1 <= len(node.args) <= 2):
                return None
            compiled_args: list[str] = []
            for arg in node.args:
                emitted = _emit(arg)
                if emitted is None:
                    return None
                compiled_args.append(emitted)
            call = f"{fn}({', '.join(compiled_args)})"
            if domain_terms is not None:
                if fn in {"sp.sqrt", "sp.asin", "sp.acos"}:
                    domain_terms.append((call, "interior"))
                elif fn in {"sp.log", "sp.tan", "sp.Abs"}:
                    domain_terms.append((call, "finite"))
            return call
        return None

    return _emit(tree)


# ---------------------------------------------------------------------------
# Stage 1: Multi-Domain Problem Extraction & Isolated SymPy Execution
# ---------------------------------------------------------------------------


def _combine_input_text(req: CustomLectureRequest) -> str:
    parts: list[str] = []
    if req.question_text.strip():
        parts.append(req.question_text.strip())
    if req.image_description.strip():
        parts.append(req.image_description.strip())
    if req.pdf_context and req.pdf_context.excerpt_text.strip():
        parts.append(req.pdf_context.excerpt_text.strip())
    return "\n".join(parts)


def _extract_physics_inclined_plane_spec(text: str, subject_hint: str) -> dict[str, Any] | None:
    norm = _normalize_stem_text(text)
    lower = norm.lower()
    is_incline = any(
        kw in lower for kw in ("斜面", "倾角", "inclined plane", "incline", "slope", "滑块", "下滑")
    )
    if not is_incline:
        return None

    # Honesty guard: reject multi-body, external-force, uphill-motion, or nonzero initial-velocity
    # incline problems where the rest-release free-downhill model is invalid.
    if re.search(
        r"(?:拉力|推力|水平力|(?<!合)外力|弹簧|滑轮|轻绳|细绳|两物块|另一物块|木板|"
        r"上滑|向上滑|向上运动|沿斜面上|"
        r"初速度(?!\s*(?:为|是|=)\s*0(?:\.0+)?(?![0-9.]))|"
        r"(?<![A-Za-z])v_?0\s*=\s*(?!0(?:\.0+)?(?![0-9.]))\d|"
        r"initial\s+(?:speed|velocity)(?!\s*(?:of|is|=)\s*0(?:\.0+)?(?![0-9.]))|"
        r"pulling\s+force|applied\s+force|pushing\s+force|spring|pulley|tension|rope|string|two\s+blocks|"
        r"up\s+the\s+incline|upward|slides?\s+up)",
        lower,
    ):
        return None

    m_match = re.search(
        r"(?:质量\s*(?:为|是)?\s*m?\s*=?\s*|(?<![A-Za-z])m\s*=\s*)(\d+(?:\.\d+)?)\s*(kg|千克|g|克)?(?![A-Za-z/])",
        norm,
        re.IGNORECASE,
    )
    if m_match is None:
        m_match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|千克)(?![A-Za-z/])", norm, re.IGNORECASE)
    angle_match = re.search(
        r"(?:倾角\s*(?:为|是)?\s*(?:theta)?\s*=?\s*|theta\s*=\s*|angle\s*(?:of)?\s*)(\d+(?:\.\d+)?)\s*(?:deg|度)?",
        norm,
        re.IGNORECASE,
    )
    if angle_match is None:
        angle_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:deg|度)", norm, re.IGNORECASE)
    if angle_match is None:
        return None

    is_smooth = any(kw in lower for kw in ("光滑", "无摩擦", "不计摩擦", "frictionless", "smooth"))
    mentions_friction = any(kw in lower for kw in ("粗糙", "摩擦", "rough", "friction")) or bool(
        re.search(r"(?<![A-Za-z])mu(?![A-Za-z])", lower)
    )
    asks_uniform_mu = (
        any(kw in lower for kw in ("匀速", "constant velocity", "constant speed"))
        and mentions_friction
    )

    # Extract symbolic/numeric mu (supports decimal 0.2, fraction 1/3, radical √3/6, LaTeX \frac{\sqrt{3}}{6})
    mu_sympy: str | None = None
    for seg in _iter_latex_math_segments(text):
        m_tex_mu = re.search(r"(?:\\mu|mu)\s*=\s*(.+)", seg)
        if m_tex_mu:
            cand = re.split(r"[,;，。]", m_tex_mu.group(1), maxsplit=1)[0].strip()
            compiled_mu = _compile_safe_sympy_expr(cand, set())
            if compiled_mu:
                mu_sympy = compiled_mu
                break
    if mu_sympy is None:
        mu_match = re.search(
            r"(?:动摩擦因数\s*(?:为|是)?\s*(?:mu)?\s*=?\s*|摩擦系数\s*(?:为|是)?\s*(?:mu)?\s*=?\s*|"
            r"(?<![A-Za-z])mu\s*=\s*|friction\s*(?:coefficient)?\s*(?:of|=)?\s*)"
            r"((?:sqrt|[0-9.\s*/()^+\-])+)",
            norm,
            re.IGNORECASE,
        )
        if mu_match and re.search(r"\d", mu_match.group(1)):
            cand = mu_match.group(1).strip().rstrip(".,;:?)")
            mu_sympy = _compile_safe_sympy_expr(cand, set())

    uniform_sliding = False
    if mu_sympy is None:
        if is_smooth:
            mu_sympy = "sp.Integer(0)"
        elif asks_uniform_mu:
            uniform_sliding = True
        elif mentions_friction:
            # NEVER fabricate mu=0 on a rough incline whose friction coefficient is missing/unparsed!
            return None
        else:
            mu_sympy = "sp.Integer(0)"

    g_match = re.search(r"(?<![A-Za-z])g\s*=\s*(\d+(?:\.\d+)?)", norm)
    if g_match:
        g_val = float(g_match.group(1))
    else:
        g_unit_match = re.search(
            r"(9\.81|9\.80|9\.8|10(?:\.0)?)\s*m\s*/\s*s(?:\^2|\*\*2|2)?", norm, re.IGNORECASE
        )
        g_val = float(g_unit_match.group(1)) if g_unit_match else 10.0

    length_match = re.search(
        r"(?:斜面长\s*(?:为|度)?\s*L?\s*=?\s*|(?<![A-Za-z])[Ll]\s*=\s*)(\d+(?:\.\d+)?)\s*(cm|厘米|m|米)?(?![A-Za-z/])",
        norm,
    )
    length_val: float | None = None
    if length_match:
        raw_len = float(length_match.group(1))
        len_unit = (length_match.group(2) or "").lower()
        length_val = raw_len / 100.0 if len_unit in ("cm", "厘米") else raw_len

    mass_val = 1.0
    if m_match:
        raw_m = float(m_match.group(1))
        m_unit = (m_match.group(2) or "").lower()
        mass_val = raw_m / 1000.0 if m_unit in ("g", "克") else raw_m

    theta_deg = float(angle_match.group(1))
    if not (0.0 < theta_deg < 90.0) or mass_val <= 0 or g_val <= 0:
        return None

    return {
        "kind": "physics_inclined_plane",
        "mass": mass_val,
        "mass_explicit": m_match is not None,
        "theta_deg": theta_deg,
        "mu_sympy": mu_sympy,
        "uniform_sliding": uniform_sliding,
        "g": g_val,
        "length": length_val,
    }


def _scale_si_value(raw_num: str, prefix: str | None) -> float:
    val = float(raw_num)
    if not prefix:
        return val
    if prefix in ("k", "K", "千"):
        return val * 1_000.0
    if prefix in ("M", "兆"):
        return val * 1_000_000.0
    if prefix in ("m", "毫"):
        return val / 1_000.0
    return val


def _extract_physics_circuit_spec(text: str, subject_hint: str) -> dict[str, Any] | None:
    norm = _normalize_stem_text(text)
    lower = norm.lower()
    is_circuit = any(
        kw in lower
        for kw in (
            "电路",
            "电阻",
            "电动势",
            "内阻",
            "串联",
            "并联",
            "欧姆定律",
            "circuit",
            "resistor",
            "series",
            "parallel",
            "emf",
            "ohm",
        )
    )
    if not is_circuit:
        return None

    # Honesty guard: reject dynamic/nonlinear circuit components, unknown-EMF/branch-voltage prompts,
    # or chained equalities (e.g. R1 = R2 = 6Ω) not modeled safely by the single-value resistor extractor.
    if re.search(
        r"(?:滑动变阻器|滑片|电容|电感|二极管|交流|变压器|电桥|capacitor|inductor|diode|transformer|wheatstone|"
        r"两端电压|分压|求(?:电源)?电动势|find\s+(?:the\s+)?emf|voltage\s+across\s+r)",
        lower,
    ):
        return None
    if re.search(r"(?<![A-Za-z])R_?\{?\d+\}?\s*=\s*R_?\{?\d+\}?", norm):
        return None

    # Voltage / EMF extraction (supports V, mV, kV)
    emf_match = re.search(
        r"(?:电动势\s*(?:为|是)?\s*E?\s*=?\s*|电源电压\s*(?:为|是)?\s*U?\s*=?\s*|电压\s*(?:为|是)?\s*U?\s*=?\s*|(?<![A-Za-z])[EUV]\s*=\s*)"
        r"(\d+(?:\.\d+)?)\s*(?:(k|K|M|m|千|毫)\s*(?:V|伏)|(?:V|伏))?",
        norm,
    )
    if emf_match is None:
        emf_match = re.search(r"(\d+(?:\.\d+)?)\s*(k|K|m|千|毫)?\s*V(?![A-Za-z])", norm)

    # Internal resistance r (supports Ω, kΩ, mΩ)
    r_int_match = re.search(
        r"(?:内阻\s*(?:为|是)?\s*r?\s*=?\s*|(?<![A-Za-z])r\s*=\s*)"
        r"(\d+(?:\.\d+)?)\s*(?:(k|K|M|m|千|兆|毫)\s*(?:ohm|欧姆|欧)|(?:ohm|欧姆|欧))?",
        norm,
    )
    r_int = _scale_si_value(r_int_match.group(1), r_int_match.group(2)) if r_int_match else 0.0

    # Named resistors R1, R2, R3... or R_1, R_2... (supports Ω, kΩ, MΩ, mΩ)
    resistors: list[tuple[str, float]] = []
    for m in re.finditer(
        r"(?<![A-Za-z])R_?\{?(\d+)\}?\s*=\s*(\d+(?:\.\d+)?)\s*(?:(k|K|M|m|千|兆|毫)\s*(?:ohm|欧姆|欧)|(?:ohm|欧姆|欧))?",
        norm,
    ):
        label = f"R{m.group(1)}"
        val = _scale_si_value(m.group(2), m.group(3))
        if val > 0 and all(existing[0] != label for existing in resistors):
            resistors.append((label, val))

    if not resistors:
        single_r = re.search(
            r"(?:电阻\s*(?:为|是)?\s*R?\s*=?\s*|(?<![A-Za-z])R\s*=\s*)"
            r"(\d+(?:\.\d+)?)\s*(?:(k|K|M|m|千|兆|毫)\s*(?:ohm|欧姆|欧)|(?:ohm|欧姆|欧))?",
            norm,
        )
        if single_r:
            val = _scale_si_value(single_r.group(1), single_r.group(2))
            if val > 0:
                resistors.append(("R1", val))

    if emf_match is None or not resistors:
        return None

    emf_val = _scale_si_value(emf_match.group(1), emf_match.group(2))
    if emf_val <= 0:
        return None

    valid_labels = {lbl for lbl, _ in resistors}
    has_parallel = any(kw in lower for kw in ("并联", "parallel"))
    has_series = any(kw in lower for kw in ("串联", "series"))
    grouped_pair: list[str] | None = None

    if has_parallel and has_series:
        if len(resistors) != 3:
            # Ambiguous multi-resistor mixed network: refuse to fabricate a topology
            return None
        # Pattern 1: explicit series pair then parallel with third (e.g., "R1 与 R2 串联后再与 R3 并联")
        m_s_then_p = re.search(
            r"(?<![A-Za-z])R_?\{?(\d+)\}?[^。；;\n]{0,28}?(?:与|和|、|,|and)\s*R_?\{?(\d+)\}?[^。；;\n]{0,28}?"
            r"(?:串联|in\s+series)[^。；;\n]{0,20}?(?:再|后|then|and)[^。；;\n]{0,24}?(?:并联|parallel)",
            norm,
            re.IGNORECASE,
        )
        if m_s_then_p:
            p1, p2 = f"R{m_s_then_p.group(1)}", f"R{m_s_then_p.group(2)}"
            if p1 != p2 and p1 in valid_labels and p2 in valid_labels:
                topology = "series_then_parallel"
                grouped_pair = [p1, p2]
            else:
                return None
        else:
            # Pattern 2a: "R1 与 R2 并联后再与 R3 串联" / "R2 and R3 in parallel ... in series"
            m_p_then_s = re.search(
                r"(?<![A-Za-z])R_?\{?(\d+)\}?[^。；;\n]{0,28}?(?:与|和|、|,|and)\s*R_?\{?(\d+)\}?[^。；;\n]{0,28}?"
                r"(?:的)?\s*(?:并联|in\s+parallel)",
                norm,
                re.IGNORECASE,
            )
            # Pattern 2b: "与并联的 R2、R3 串联" / "parallel R2 and R3"
            m_p_prefix = re.search(
                r"(?:并联(?:的|组合)?|parallel(?:\s+combination\s+of)?)\s*"
                r"R_?\{?(\d+)\}?[^。；;\n]{0,28}?(?:与|和|、|,|and)\s*R_?\{?(\d+)\}?",
                norm,
                re.IGNORECASE,
            )
            m_par = m_p_prefix or m_p_then_s
            if m_par:
                p1, p2 = f"R{m_par.group(1)}", f"R{m_par.group(2)}"
                if p1 != p2 and p1 in valid_labels and p2 in valid_labels:
                    topology = "parallel_then_series"
                    grouped_pair = [p1, p2]
                else:
                    return None
            else:
                # Could not unambiguously identify which two resistors share the branch -> honest conceptual fallback
                return None
    elif has_parallel and len(resistors) >= 2:
        topology = "parallel"
    elif has_parallel:
        # Parallel requested with <2 extracted resistors (e.g. "两个电阻 R=6Ω 并联") -> never collapse to series
        return None
    elif len(resistors) < 2 and re.search(
        r"(?:两|三|四|五|多)(?:个|只|根)(?:相同(?:的)?)?电阻|\b(?:two|three|four|multiple)\s+(?:identical\s+)?resistors?\b",
        lower,
    ):
        return None
    elif has_series or len(resistors) == 1:
        topology = "series"
    else:
        # Multi-resistor circuit with neither series nor parallel stated -> never fabricate topology
        return None

    return {
        "kind": "physics_circuit",
        "emf": emf_val,
        "r_int": r_int,
        "resistors": resistors,
        "topology": topology,
        "grouped_pair": grouped_pair,
    }


def _extract_matrix_spec(text: str, subject_hint: str) -> dict[str, Any] | None:
    norm = _normalize_stem_text(text)
    rows: list[list[str]] | None = None

    # Format 1: [[a, b], [c, d]]
    m_py = re.search(
        r"\[\s*\[\s*([-+]?\d+(?:\.\d+)?(?:\s*/\s*\d+)?(?:\s*,\s*[-+]?\d+(?:\.\d+)?(?:\s*/\s*\d+)?)+)\s*\]"
        r"(?:\s*,\s*\[\s*[-+]?\d+(?:\.\d+)?(?:\s*/\s*\d+)?(?:\s*,\s*[-+]?\d+(?:\.\d+)?(?:\s*/\s*\d+)?)+\s*\])+\s*\]",
        norm,
    )
    if m_py:
        raw_inner = m_py.group(0).strip()[1:-1]
        row_strs = re.findall(r"\[([^\[\]]+)\]", raw_inner)
        parsed_rows: list[list[str]] = []
        for rs in row_strs:
            cols = [c.strip() for c in rs.split(",") if c.strip()]
            compiled_cols = [_compile_safe_sympy_expr(c, set()) for c in cols]
            if all(compiled_cols):
                parsed_rows.append([c for c in compiled_cols if c is not None])
            else:
                parsed_rows = []
                break
        if 2 <= len(parsed_rows) <= 3 and all(len(r) == len(parsed_rows) for r in parsed_rows):
            rows = parsed_rows

    # Format 2: \begin{pmatrix} a & b \\ c & d \end{pmatrix} or bmatrix (supports fractions & LaTeX)
    if rows is None:
        m_tex = re.search(
            r"\\begin\{[pbvB]?matrix\}([\s\S]*?)\\end\{[pbvB]?matrix\}",
            text,
        )
        if m_tex:
            raw_rows = [r.strip() for r in re.split(r"\\\\", m_tex.group(1)) if r.strip()]
            parsed_rows = []
            for rr in raw_rows:
                cols = [c.strip() for c in rr.split("&") if c.strip()]
                compiled_cols = [_compile_safe_sympy_expr(c, set()) for c in cols]
                if compiled_cols and all(compiled_cols):
                    parsed_rows.append([c for c in compiled_cols if c is not None])
                else:
                    parsed_rows = []
                    break
            if 2 <= len(parsed_rows) <= 3 and all(len(r) == len(parsed_rows) for r in parsed_rows):
                rows = parsed_rows

    if rows is None:
        return None
    return {"kind": "linear_algebra_matrix", "matrix_sympy": rows}


def _extract_calculus_integral_spec(text: str) -> dict[str, Any] | None:
    # Definite LaTeX integral: \int_{a}^{b} expr dx or \int_a^b expr \mathrm{d}x (supports 1-level nested braces like \frac{\pi}{2})
    m_def = re.search(
        r"\\int\s*_\s*(?:\{((?:[^{}]|\{[^{}]*\})+)\}|([-+]?\d+(?:\.\d+)?|\\pi))\s*\^\s*(?:\{((?:[^{}]|\{[^{}]*\})+)\}|([-+]?\d+(?:\.\d+)?|\\pi))\s*"
        r"(.+?)\s*(?:\\[,;!]|\s)*?(?:\\(?:mathrm|text)\{d\}|(?<![A-Za-z\\])d)\s*([a-zA-Z])(?![A-Za-z])",
        text,
    )
    if m_def:
        low_raw = (m_def.group(1) or m_def.group(2) or "").strip()
        high_raw = (m_def.group(3) or m_def.group(4) or "").strip()
        integrand_raw = _strip_balanced_outer_parens(m_def.group(5))
        var = m_def.group(6)
        compiled_expr = _compile_safe_sympy_expr(integrand_raw, {var})
        compiled_low = _compile_safe_sympy_expr(low_raw, set())
        compiled_high = _compile_safe_sympy_expr(high_raw, set())
        if compiled_expr and compiled_low and compiled_high:
            return {
                "kind": "calculus_integral",
                "var": var,
                "raw_expr": integrand_raw,
                "sympy_expr": compiled_expr,
                "definite": True,
                "low_raw": low_raw,
                "high_raw": high_raw,
                "low_sympy": compiled_low,
                "high_sympy": compiled_high,
            }

    # Indefinite LaTeX integral: \int expr dx
    m_indef = re.search(
        r"\\int\s+(.+?)\s*(?:\\[,;!]|\s)*?(?:\\(?:mathrm|text)\{d\}|(?<![A-Za-z\\])d)\s*([a-zA-Z])(?![A-Za-z])",
        text,
    )
    if m_indef:
        integrand_raw = _strip_balanced_outer_parens(m_indef.group(1))
        var = m_indef.group(2)
        compiled_expr = _compile_safe_sympy_expr(integrand_raw, {var})
        if compiled_expr:
            return {
                "kind": "calculus_integral",
                "var": var,
                "raw_expr": integrand_raw,
                "sympy_expr": compiled_expr,
                "definite": False,
            }
    return None


def _extract_calculus_extrema_spec(text: str) -> dict[str, Any] | None:
    norm = _normalize_stem_text(text)
    candidates: list[tuple[str, str]] = []

    # Prefer raw LaTeX inside $...$, $$...$$, \(...\), \[...\] first so \frac{1}{3}x^3 and \sin(x) work accurately
    for inner in _iter_latex_math_segments(text):
        m_fn = re.match(r"^(?:[fgh]\s*\(\s*([xt])\s*\)|y)\s*=\s*(.+)$", inner)
        if m_fn:
            var = m_fn.group(1) or "x"
            rhs = re.split(r"[,;，；]", m_fn.group(2), maxsplit=1)[0].strip()
            if rhs and var in rhs:
                candidates.append((var, rhs))

    # Also match plain normalized f(x) = expr or y = expr
    for m in re.finditer(
        r"(?<![A-Za-z])(?:[fgh]\s*\(\s*([xt])\s*\)|y)\s*=\s*([^\n，。！？；;？,]+)",
        norm,
    ):
        var = m.group(1) or "x"
        rhs = m.group(2).strip().strip("$").strip()
        rhs = re.sub(r"\\[\)\]]+$", "", rhs).strip()
        rhs = re.split(
            r"(?:[\u4e00-\u9fff]|(?:\s+(?:on|in|for|at|where|find|求|的|在)\b))", rhs, maxsplit=1
        )[0].strip()
        rhs = rhs.rstrip(".,;:?)") if rhs.count("(") < rhs.count(")") else rhs.rstrip(".,;:?")
        if rhs and var in rhs:
            candidates.append((var, rhs))

    if not candidates:
        return None

    for var, raw_rhs in candidates:
        domain_terms: list[tuple[str, str]] = []
        compiled = _compile_safe_sympy_expr(raw_rhs, {var}, domain_terms=domain_terms)
        if not compiled:
            continue
        # Keep a malformed closed interval from silently becoming a problem on R.
        interval: tuple[str, str] | None = None
        cue = re.search(
            r"(?:在(?:闭?区间)?|闭区间|\bon\b|\bclosed interval\b|∈|\\in\b)\s*"
            r"(?:\${1,2}|\\\(|\\\[)?\s*(?:\\left\s*)?(?=\[)",
            norm,
            re.I,
        )
        bounds = re.compile(r"(?<!\\)\[([^,\[\]\n]{1,48}),([^,\[\]\n]{1,48})\]")
        match = bounds.match(norm, cue.end()) if cue else bounds.search(norm)
        if match:
            lo = _compile_safe_sympy_expr(match[1], set(), domain_terms=domain_terms)
            hi = _compile_safe_sympy_expr(match[2], set(), domain_terms=domain_terms)
            if not lo or not hi:
                return None
            interval = lo, hi
        elif cue:
            return None

        # Capture the entire point before compiling it. A match of just the
        # number in x=1+2 or the pi in x=\pi/3 gives a different tangent.
        eval_at: str | None = None
        point = re.search(
            rf"(?:在|\bat\b)\s*(?:点|(?:the\s+)?point\b)?\s*(?P<open>\${{1,2}}|\\\(|\\\[)?"
            rf"\s*{var}\s*=\s*(?P<tail>[^\n]*)",
            norm,
            re.I,
        )
        if point:
            tail = point["tail"]
            opener = point["open"]
            if opener:
                closing = {r"\(": r"\)", r"\[": r"\]"}.get(opener, opener)
                value, closed, _ = tail.partition(closing)
                if not closed:
                    return None
            else:
                value = re.split(
                    r"[\u4e00-\u9fff,;:。！？!?]|\.(?=\s|$)|\s+(?:and|for|to|using|where|with|is|in|on)\b",
                    tail,
                    maxsplit=1,
                    flags=re.I,
                )[0]
            eval_at = _compile_safe_sympy_expr(value, set(), domain_terms=domain_terms)
            if not eval_at:
                return None

        return {
            "kind": "calculus_function",
            "var": var,
            "raw_expr": raw_rhs,
            "sympy_expr": compiled,
            "interval": interval,
            "eval_at": eval_at,
            "domain_terms": list(dict.fromkeys(domain_terms)),
        }
    return None


def _extract_algebra_equation_spec(text: str) -> dict[str, Any] | None:
    # Collect equation strings from LaTeX math segments first, then raw normalized text
    raw_eqs: list[str] = []
    for inner in _iter_latex_math_segments(text):
        if "=" in inner and not re.match(r"^[fgh]\s*\([xt]\)\s*=", inner):
            raw_eqs.append(inner)

    norm = _normalize_stem_text(text)
    # Match algebraic equations like 2x^2 - 5x - 3 = 0 or 2x + y = 7 or y = 2x + 1
    for m in re.finditer(
        r"([A-Za-z0-9()+\-*/^.\s]{1,80}?)\s*=\s*([A-Za-z0-9()+\-*/^.\s]{1,60})",
        norm,
    ):
        lhs = m.group(1).strip()
        rhs = m.group(2).strip()
        lhs = re.sub(
            r"^(?:solve|equation|given|if|let|find|roots|of|the)\s+", "", lhs, flags=re.IGNORECASE
        ).strip()
        rhs = re.split(
            r"\s+(?:find|solve|where|for|and|then|求|的)\b", rhs, maxsplit=1, flags=re.IGNORECASE
        )[0].strip()
        if lhs and rhs:
            raw_eqs.append(f"{lhs} = {rhs}")

    # Filter & compile valid equations in 1 or 2 variables
    compiled_eqs: list[tuple[str, str, str, set[str], bool]] = []
    candidate_vars = {"x", "y", "t", "z"}
    seen_raw: set[str] = set()
    for eq in raw_eqs:
        if eq.count("=") != 1:
            continue
        lhs_raw, rhs_raw = [p.strip() for p in eq.split("=", 1)]
        if not lhs_raw or not rhs_raw:
            continue
        # Reject physics unit assignments like "m = 2 kg" or "g = 10"
        if re.fullmatch(r"[mMgGrREUIVLht]", lhs_raw) and re.fullmatch(
            r"[-+]?\d+(?:\.\d+)?(?:\s*[A-Za-z/]+)?", rhs_raw
        ):
            continue
        lhs_sp = _compile_safe_sympy_expr(lhs_raw, candidate_vars)
        rhs_sp = _compile_safe_sympy_expr(rhs_raw, candidate_vars)
        if not lhs_sp or not rhs_sp:
            continue
        lhs_vars = {v for v in candidate_vars if re.search(rf"\b{v}\b", lhs_sp)}
        rhs_vars = {v for v in candidate_vars if re.search(rf"\b{v}\b", rhs_sp)}
        used_vars = lhs_vars | rhs_vars
        if not used_vars:
            continue
        is_trivial_assign = (lhs_sp in candidate_vars and not rhs_vars) or (
            rhs_sp in candidate_vars and not lhs_vars
        )
        key = f"{lhs_sp}=={rhs_sp}"
        if key in seen_raw:
            continue
        seen_raw.add(key)
        compiled_eqs.append(
            (f"{lhs_raw} = {rhs_raw}", lhs_sp, rhs_sp, used_vars, is_trivial_assign)
        )

    if not compiled_eqs:
        return None

    # 2-equation system in {x, y} (require at least one non-trivial equation so "x = 2, y = 3" conceptual prompts aren't falsely verified)
    two_var_eqs = [e for e in compiled_eqs if e[3].issubset({"x", "y"})]
    if (
        len(two_var_eqs) >= 2
        and (two_var_eqs[0][3] | two_var_eqs[1][3]) == {"x", "y"}
        and not (two_var_eqs[0][4] and two_var_eqs[1][4])
    ):
        return {
            "kind": "algebra_system",
            "vars": ["x", "y"],
            "equations": [
                {"raw": two_var_eqs[0][0], "lhs": two_var_eqs[0][1], "rhs": two_var_eqs[0][2]},
                {"raw": two_var_eqs[1][0], "lhs": two_var_eqs[1][1], "rhs": two_var_eqs[1][2]},
            ],
        }

    # Single-variable equation (reject trivial parameter assignments like "x = 3")
    for raw, lhs_sp, rhs_sp, used_vars, is_trivial_assign in compiled_eqs:
        if len(used_vars) == 1 and not is_trivial_assign:
            var = next(iter(used_vars))
            return {
                "kind": "algebra_equation",
                "var": var,
                "raw_eq": raw,
                "lhs_sympy": lhs_sp,
                "rhs_sympy": rhs_sp,
            }
    return None


def _extract_chemistry_spec(text: str, subject_hint: str) -> dict[str, Any] | None:
    norm = _normalize_stem_text(text)
    chem_norm = re.sub(r"\\(?:text|mathrm|ce)\{([^{}]+)\}", r"\1", norm)
    chem_norm = re.sub(r"10\s*\^\s*\{([^}]+)\}", r"10^(\1)", chem_norm)
    chem_norm = re.sub(r"H\s*\^\s*\{\s*\+\s*\}|H\s*\^\s*\+", "H+", chem_norm)
    lower = chem_norm.lower()
    is_chem = (
        any(kw in lower for kw in ("ph", "物质的量", "摩尔", "mol", "溶液", "浓度", "h+"))
        or "chem" in subject_hint.lower()
    )
    if not is_chem:
        return None

    # pH from c(H+) = a * 10^-b or 10^-b (supports plain and LaTeX $c(\text{H}^+) = 10^{-3}$)
    m_ph = re.search(
        r"(?:c\s*\(\s*H\s*\+\s*\)|\[H\s*\+\s*\])\s*=\s*(?:(\d+(?:\.\d+)?)\s*\*\s*)?10\s*\^\s*\(?(-?\d+(?:\.\d+)?)\)?",
        chem_norm,
        re.IGNORECASE,
    )
    if m_ph:
        coeff = float(m_ph.group(1)) if m_ph.group(1) else 1.0
        exp = float(m_ph.group(2))
        if coeff > 0:
            return {"kind": "chemistry_ph", "coeff": coeff, "exp": exp}

    # Molar calculation n = m / M (and optional c = n / V)
    m_mass = re.search(
        r"(?:质量\s*(?:为)?\s*m?\s*=?\s*|(?<![A-Za-z])m\s*=\s*)(\d+(?:\.\d+)?)\s*g(?![A-Za-z/])",
        norm,
    )
    m_molar = re.search(
        r"(?:摩尔质量\s*(?:为)?\s*M?\s*=?\s*|(?<![A-Za-z])M\s*=\s*)(\d+(?:\.\d+)?)\s*(?:g/mol)?",
        norm,
    )
    if m_mass and m_molar:
        mass_g = float(m_mass.group(1))
        molar_m = float(m_molar.group(1))
        m_vol = re.search(
            r"(?:体积\s*(?:为)?\s*V?\s*=?\s*|(?<![A-Za-z])V\s*=\s*)(\d+(?:\.\d+)?)\s*(mL|ml|L)",
            norm,
        )
        vol_l = None
        if m_vol:
            v_val = float(m_vol.group(1))
            vol_l = v_val / 1000.0 if m_vol.group(2).lower() == "ml" else v_val
        if mass_g > 0 and molar_m > 0:
            return {
                "kind": "chemistry_molar",
                "mass_g": mass_g,
                "molar_mass": molar_m,
                "volume_l": vol_l,
            }
    return None


def _build_sympy_script(spec: dict[str, Any]) -> str:
    """Build a fail-closed, AST-whitelisted SymPy script (no try/except, no json, no sympify)."""
    kind = spec["kind"]

    if kind == "power_limit":
        return lecture_limits.script(spec, _FACT_PREFIX)

    if kind == "calculus_function":
        var = spec["var"]
        expr_code = spec["sympy_expr"]
        interval = spec.get("interval")
        eval_at = spec.get("eval_at")
        lines = [
            "import math",
            "import sympy as sp",
            f"{var} = sp.Symbol({var!r}, real=True)",
            f"expr = sp.simplify({expr_code})",
            f"polynomial = expr.is_polynomial({var})",
            f"d1_raw = sp.diff(expr, {var})",
            "d1 = sp.expand(d1_raw) if polynomial else sp.simplify(d1_raw)",
            "d1_fac = sp.factor(d1) if polynomial else d1",
            f"d2_raw = sp.diff(d1, {var})",
            "d2 = sp.expand(d2_raw) if polynomial else sp.simplify(d2_raw)",
            "global_min = global_max = None",
            "x_min, x_max = -3.0, 3.0",
            "def real(*values):",
            "    return all(v.is_real is True and v.is_finite is True for v in values)",
        ]
        if interval or spec.get("domain_terms"):
            # Terms come only from the expression whitelist, before cancellation.
            terms = ", ".join(f"({code}, {rule!r})" for code, rule in spec.get("domain_terms", ()))
            lines.append(f"domain_terms = [{terms}]")
        if interval:
            lo_code, hi_code = interval
            lines.extend(
                [
                    f"lo_v = sp.simplify({lo_code})",
                    f"hi_v = sp.simplify({hi_code})",
                    "interval_ok = real(lo_v, hi_v) and lo_v <= hi_v",
                    "if interval_ok:",
                    "    closed = sp.Interval(lo_v, hi_v)",
                    "    for term, rule in domain_terms:",
                    "        part = 1/term if rule == 'nonzero' else term",
                    f"        if part.subs({var}, lo_v).is_real is not True or sp.calculus.util.continuous_domain(part, {var}, closed) != closed:",
                    "            interval_ok = False",
                    "            break",
                    # Solve on the requested interval, including translated periods.
                    # Points where the derivative is undefined can also be extrema.
                    f"raw_crit = sp.solveset(d1, {var}, closed) if interval_ok and d1 != 0 else sp.S.EmptySet",
                    f"edges = closed - sp.calculus.util.continuous_domain(d1, {var}, closed) if interval_ok and not polynomial else sp.S.EmptySet",
                    "if raw_crit.is_finite_set is not True or edges.is_finite_set is not True:",
                    "    interval_ok = False",
                    "    raw_crit = []",
                ]
            )
        else:
            lines.append(f"raw_crit = sp.solve(sp.Eq(d1, 0), {var})")
        if spec.get("domain_terms"):
            # Both tangents and stationary points require an interior point of
            # the original domain. Share the check inside the bounded script.
            lines.extend(
                [
                    "def interior_point(u):",
                    "    for term, rule in domain_terms:",
                    f"        value = term.subs({var}, u)",
                    "        if not real(value) or (rule == 'nonzero' and value.is_zero is not False):",
                    "            return False",
                    f"        if rule == 'interior' and u not in sp.calculus.util.continuous_domain(term, {var}, sp.S.Reals).interior:",
                    "            return False",
                    "    return True",
                    "raw_crit = [r for r in raw_crit if interior_point(r)]",
                ]
            )
        lines.extend(
            [
                "crit_pts = []",
                "for r in raw_crit:",
                "    if real(r):",
                "        y_val = sp.simplify(expr.subs(" + var + ", r))",
                "        d2_val = sp.simplify(d2.subs(" + var + ", r))",
                "        if real(y_val, d2_val):",
                "            rx_f, ry_f = float(r), float(y_val)",
                "            if math.isfinite(rx_f) and math.isfinite(ry_f):",
                "                test = d2_val",
                # At a flat polynomial critical point, the lowest nonzero
                # power of the shifted derivative determines a sign change.
                "                if polynomial and test.is_zero:",
                f"                    (order,), leading = sp.Poly(d1.subs({var}, {var} + r), {var}).terms()[-1]",
                "                    test = leading if order % 2 else sp.S.Zero",
                "                nature = 'local_min' if test.is_positive else ('local_max' if test.is_negative else 'stationary')",
                "                crit_pts.append({",
                "                    'x': str(r),",
                "                    'x_latex': sp.latex(r),",
                "                    'x_float': rx_f,",
                "                    'y': str(y_val),",
                "                    'y_latex': sp.latex(y_val),",
                "                    'y_float': ry_f,",
                "                    'd2_at_x': str(d2_val),",
                "                    'nature': nature,",
                "                })",
                "crit_pts.sort(key=lambda item: item['x_float'])",
            ]
        )
        if interval:
            # Compare exact ordinates. Floats for plotting can tie or even fall
            # outside a short interval after rounding.
            lines.extend(
                [
                    "if interval_ok:",
                    "    x_min, x_max = float(lo_v), float(hi_v)",
                    "    locations = [lo_v, hi_v] + list(raw_crit) + list(edges)",
                    f"    candidates = [(r, sp.simplify(expr.subs({var}, r))) for r in locations]",
                    "    if all(real(v) for r, v in candidates):",
                    "        sources = {p['x']: p['nature'] for p in crit_pts}",
                    "        extrema = []",
                    "        for r, v in (min(candidates, key=lambda item: item[1]), max(candidates, key=lambda item: item[1])):",
                    "            src = 'endpoint' if r in (lo_v, hi_v) else sources.get(str(r), 'critical')",
                    "            extrema.append({'x': str(r), 'x_float': float(r), 'y': str(v), 'y_float': float(v), 'source': src})",
                    "        global_min, global_max = extrema",
                ]
            )
        else:
            lines.extend(
                [
                    "if crit_pts:",
                    "    x_min = crit_pts[0]['x_float'] - 2.0",
                    "    x_max = crit_pts[-1]['x_float'] + 2.0",
                ]
            )

        if eval_at:
            # Check the original real domain before trusting a simplified slope.
            lines.extend(
                [
                    f"pt_x = {eval_at}",
                    f"pt_y = sp.simplify(expr.subs({var}, pt_x))",
                    f"pt_slope = sp.simplify(d1.subs({var}, pt_x))",
                    "pt_ok = real(pt_x, pt_y, pt_slope)"
                    + (" and interior_point(pt_x)" if spec.get("domain_terms") else ""),
                    "if pt_ok and not polynomial:",
                    "    h = sp.Symbol('h', positive=True)",
                    "    for delta in (-h, h):",
                    f"        quotient = (expr.subs({var}, pt_x + delta) - pt_y)/delta",
                    "        pt_ok = pt_ok and sp.simplify(sp.limit(quotient, h, 0) - pt_slope) == 0",
                    "eval_point = {'x': str(pt_x), 'y': str(pt_y), 'slope': str(pt_slope)} if pt_ok else None",
                ]
            )
        else:
            lines.append("eval_point = None")

        # The closed-interval path has already checked continuity. Otherwise
        # intersect the plotting window with the original domain before sampling.
        restrict_plot = not interval and bool(spec.get("domain_terms"))
        if restrict_plot:
            has_tan = any("sp.tan(" in code for code, _ in spec["domain_terms"])
            lines.extend(
                [
                    # Keep exact window bounds through the symbolic intersections.
                    "window = sp.Interval(sp.Rational(str(x_min)), sp.Rational(str(x_max)))",
                    *(
                        [
                            # The full set of poles can be expensive to enumerate.
                            # For more branches than samples can represent, test
                            # the domain on one period and omit the polyline.
                            f"periods = [sp.calculus.util.periodicity(wave, {var}) for term, rule in domain_terms for wave in term.atoms(sp.tan)]",
                            "dense_periods = [p for p in periods if p and 12*p < window.measure]",
                            "if dense_periods:",
                            "    window = sp.Interval(0, min(dense_periods))",
                        ]
                        if has_tan
                        else []
                    ),
                    "def real_domain(region):",
                    "    valid = region",
                    "    for term, rule in domain_terms:",
                    "        part = 1/term if rule == 'nonzero' else term",
                    # continuous_domain treats simplified constants like zoo or
                    # I*pi as continuous, even when no real input is admissible.
                    "        if part.is_real is False or part.has(sp.I, sp.zoo, sp.nan):",
                    "            return sp.S.EmptySet",
                    f"        domain = sp.calculus.util.continuous_domain(part, {var}, region)",
                    "        valid = domain if valid == region else valid.intersect(domain)",
                    "    return valid",
                    "visible = real_domain(window)",
                    "parts = visible.args if visible.is_Union else (visible,)",
                    *(["if dense_periods:", "    parts = ()"] if has_tan else []),
                    "intervals = sorted([p for p in parts if p.is_Interval], key=lambda p: p.start)",
                    "curve_pts, breaks = [], []",
                    "for part in intervals:",
                    # Share the existing 25-point budget across all branches.
                    # A single sample on each side of a pole cannot form a line.
                    "    count = 25 // len(intervals)",
                    "    if count < 2:",
                    "        break",
                    "    left, right = float(part.start), float(part.end)",
                    "    offset = int(bool(part.left_open))",
                    "    steps = count - 1 + offset + int(bool(part.right_open))",
                    "    segment = []",
                    "    for idx in range(offset, offset + count):",
                    "        xv = right if idx == steps else left + (right - left) * idx / steps",
                    "        if (part.left_open and xv <= left) or (part.right_open and xv >= right) or (segment and xv <= segment[-1][0]):",
                    "            continue",
                ]
            )
        else:
            lines.extend(
                [
                    "span = x_max - x_min",
                    "steps = 24",
                    "curve_pts = []",
                    "for idx in range(steps + 1 if span > 0 else 0):",
                    "    xv = x_max if idx == steps else x_min + span * idx / steps",
                ]
            )
        indent = "        " if restrict_plot else "    "
        target = "segment" if restrict_plot else "curve_pts"
        lines.extend(
            indent + line
            for line in [
                f"yv_raw = sp.N(expr.subs({var}, sp.Float(xv)))",
                "if yv_raw.is_real is True:",
                "    yv = float(yv_raw)",
                "    if abs(yv) < 1e6:",
                f"        {target}.append([xv, yv])",
            ]
        )
        if restrict_plot:
            lines.extend(
                [
                    "    if len(segment) > 1:",
                    "        if curve_pts:",
                    "            breaks.append(len(curve_pts))",
                    "        curve_pts.extend(segment)",
                ]
            )
        lines.extend(
            [
                "out = {",
                "    'domain': 'calculus',",
                f"    'variable': {var!r},",
                "    'expression': str(expr),",
                "    'expression_latex': sp.latex(expr),",
                "    'derivative': str(d1),",
                "    'derivative_latex': sp.latex(d1),",
                "    'derivative_factored': str(d1_fac),",
                "    'derivative_factored_latex': sp.latex(d1_fac),",
                "    'second_derivative': str(d2),",
                "    'second_derivative_latex': sp.latex(d2),",
                "    'critical_points': crit_pts,",
                "    'global_max': global_max,",
                "    'global_min': global_min,",
                "    'eval_point': eval_point,",
                "    'curve_points': curve_pts,",
                *(["    'curve_breaks': breaks,"] if restrict_plot else []),
                "    'x_range': [x_min, x_max],}",
                # No interval in the plot does not prove the real domain empty.
                *(
                    [
                        "if visible.is_finite_set is not False and real_domain(sp.S.Reals).is_finite_set is not False:",
                        "    out = None",
                    ]
                    if restrict_plot
                    else []
                ),
                f"print({_FACT_PREFIX!r} + repr(out))",
            ]
        )
        return "\n".join(lines)

    if kind == "calculus_integral":
        var = spec["var"]
        expr_code = spec["sympy_expr"]
        lines = [
            "import math",
            "import sympy as sp",
            f"{var} = sp.Symbol({var!r}, real=True)",
            f"expr = sp.simplify({expr_code})",
            f"antideriv = sp.simplify(sp.integrate(expr, {var}))",
        ]
        if spec["definite"]:
            lines.extend(
                [
                    f"lo_v = sp.simplify({spec['low_sympy']})",
                    f"hi_v = sp.simplify({spec['high_sympy']})",
                    f"def_val = sp.simplify(sp.integrate(expr, ({var}, lo_v, hi_v)))",
                    "lo_f = float(sp.N(lo_v))",
                    "hi_f = float(sp.N(hi_v))",
                    "def_ok = (def_val.is_real is True and def_val.is_finite is True and not def_val.has(sp.Integral))",
                    "def_f = float(sp.N(def_val)) if def_ok else float('nan')",
                    "if def_ok and math.isfinite(def_f) and math.isfinite(lo_f) and math.isfinite(hi_f):",
                    "    x_min = min(lo_f, hi_f) - 0.5",
                    "    x_max = max(lo_f, hi_f) + 0.5",
                    "    curve_pts = []",
                    "    for idx in range(25):",
                    "        xv = x_min + (x_max - x_min) * idx / 24",
                    f"        yv_raw = sp.N(expr.subs({var}, sp.Float(xv)))",
                    "        if yv_raw.is_real is True and yv_raw.is_finite is True:",
                    "            yv = float(yv_raw)",
                    "            if math.isfinite(yv) and abs(yv) < 1e6:",
                    "                curve_pts.append([round(xv, 4), round(yv, 4)])",
                    "    out = {",
                    "        'domain': 'calculus',",
                    f"        'variable': {var!r},",
                    "        'kind': 'definite_integral',",
                    "        'expression': str(expr),",
                    "        'expression_latex': sp.latex(expr),",
                    "        'antiderivative': str(antideriv),",
                    "        'antiderivative_latex': sp.latex(antideriv),",
                    "        'lower': str(lo_v),",
                    "        'upper': str(hi_v),",
                    "        'lower_float': round(lo_f, 6),",
                    "        'upper_float': round(hi_f, 6),",
                    "        'definite_value': str(def_val),",
                    "        'definite_value_latex': sp.latex(def_val),",
                    "        'definite_value_float': round(def_f, 6),",
                    "        'curve_points': curve_pts,",
                    "        'x_range': [round(x_min, 3), round(x_max, 3)],",
                    "    }",
                    "else:",
                    "    out = None",
                ]
            )
        else:
            lines.extend(
                [
                    "if antideriv.has(sp.Integral):",
                    "    out = None",
                    "else:",
                    "    out = {",
                    "        'domain': 'calculus',",
                    f"        'variable': {var!r},",
                    "        'kind': 'indefinite_integral',",
                    "        'expression': str(expr),",
                    "        'expression_latex': sp.latex(expr),",
                    "        'antiderivative': str(antideriv),",
                    "        'antiderivative_latex': sp.latex(antideriv),",
                    "    }",
                ]
            )
        lines.append(f"print({_FACT_PREFIX!r} + repr(out))")
        return "\n".join(lines)

    if kind == "algebra_equation":
        var = spec["var"]
        lhs_code = spec["lhs_sympy"]
        rhs_code = spec["rhs_sympy"]
        lines = [
            "import sympy as sp",
            f"{var} = sp.Symbol({var!r})",
            f"lhs = {lhs_code}",
            f"rhs = {rhs_code}",
            "std = sp.simplify(lhs - rhs)",
            "expanded = sp.expand(std)",
            "factored = sp.factor(expanded)",
            f"roots = sp.solve(sp.Eq(lhs, rhs), {var})",
            "roots_info = []",
            "for r in roots:",
            "    r_s = sp.simplify(r)",
            "    is_real = r_s.is_real is True",
            "    roots_info.append({",
            "        'exact': str(r_s),",
            "        'latex': sp.latex(r_s),",
            "        'float': round(float(sp.N(r_s)), 6) if is_real else None,",
            "        'is_real': is_real,",
            "    })",
            f"poly_deg = sp.Poly(expanded, {var}).degree() if expanded.is_polynomial({var}) else -1",
            "disc = None",
            "vertex = None",
            "if poly_deg == 2:",
            f"    coeffs = sp.Poly(expanded, {var}).all_coeffs()",
            "    a_c, b_c, c_c = coeffs[0], coeffs[1], coeffs[2]",
            "    disc_v = sp.simplify(b_c**2 - 4*a_c*c_c)",
            "    disc = str(disc_v)",
            "    vx = sp.simplify(-b_c / (2*a_c))",
            f"    vy = sp.simplify(expanded.subs({var}, vx))",
            "    vertex = {'x': str(vx), 'y': str(vy), 'x_float': round(float(sp.N(vx)), 6), 'y_float': round(float(sp.N(vy)), 6)}",
            "real_xs = [r['float'] for r in roots_info if r['float'] is not None]",
            "x_min = (min(real_xs) - 2.0) if real_xs else -4.0",
            "x_max = (max(real_xs) + 2.0) if real_xs else 4.0",
            "curve_pts = []",
            "if poly_deg in (1, 2, 3):",
            "    for idx in range(25):",
            "        xv = x_min + (x_max - x_min) * idx / 24",
            f"        yv = float(sp.N(expanded.subs({var}, sp.Float(xv))))",
            "        if abs(yv) < 1e6:",
            "            curve_pts.append([round(xv, 4), round(yv, 4)])",
            "out = {",
            "    'domain': 'algebra',",
            f"    'variable': {var!r},",
            "    'standard_expr': str(expanded),",
            "    'standard_latex': sp.latex(expanded),",
            "    'factored': str(factored),",
            "    'factored_latex': sp.latex(factored),",
            "    'degree': int(poly_deg),",
            "    'discriminant': disc,",
            "    'vertex': vertex,",
            "    'roots': roots_info,",
            "    'curve_points': curve_pts,",
            "    'x_range': [round(x_min, 3), round(x_max, 3)],",
            "}",
            f"print({_FACT_PREFIX!r} + repr(out))",
        ]
        return "\n".join(lines)

    if kind == "algebra_system":
        eq1 = spec["equations"][0]
        eq2 = spec["equations"][1]
        lines = [
            "import sympy as sp",
            "x, y = sp.symbols('x y')",
            f"e1 = sp.Eq({eq1['lhs']}, {eq1['rhs']})",
            f"e2 = sp.Eq({eq2['lhs']}, {eq2['rhs']})",
            "sols = sp.solve([e1, e2], (x, y), dict=True)",
            "sol_list = []",
            "for s in sols:",
            "    xv = sp.simplify(s.get(x, x))",
            "    yv = sp.simplify(s.get(y, y))",
            "    sol_list.append({",
            "        'x': str(xv), 'x_latex': sp.latex(xv),",
            "        'x_float': round(float(sp.N(xv)), 6) if (xv.is_real is True and xv.is_finite is True and not xv.free_symbols) else None,",
            "        'y': str(yv), 'y_latex': sp.latex(yv),",
            "        'y_float': round(float(sp.N(yv)), 6) if (yv.is_real is True and yv.is_finite is True and not yv.free_symbols) else None,",
            "    })",
            "out = {'domain': 'algebra', 'kind': 'system', 'solutions': sol_list}",
            f"print({_FACT_PREFIX!r} + repr(out))",
        ]
        return "\n".join(lines)

    if kind == "linear_algebra_matrix":
        mat_rows = spec["matrix_sympy"]
        mat_lit = "[[" + "], [".join(", ".join(row) for row in mat_rows) + "]]"
        lines = [
            "import sympy as sp",
            f"M = sp.Matrix({mat_lit})",
            "lam = sp.Symbol('lambda')",
            "det_v = sp.simplify(M.det())",
            "tr_v = sp.simplify(M.trace())",
            "rk = int(M.rank())",
            "cp = sp.expand(M.charpoly(lam).as_expr())",
            "eigs_raw = M.eigenvals()",
            "eigenvalues = []",
            "for val, mult in eigs_raw.items():",
            "    vs = sp.simplify(val)",
            "    eigenvalues.append({",
            "        'value': str(vs),",
            "        'latex': sp.latex(vs),",
            "        'float': round(float(sp.N(vs)), 6) if (vs.is_real is True and vs.is_finite is True) else None,",
            "        'multiplicity': int(mult),",
            "    })",
            "mat_floats = [[round(float(sp.N(M[r, c])), 6) for c in range(M.cols)] for r in range(M.rows)]",
            "out = {",
            "    'domain': 'linear_algebra',",
            "    'matrix': mat_floats,",
            "    'matrix_latex': sp.latex(M),",
            "    'determinant': str(det_v),",
            "    'determinant_float': round(float(sp.N(det_v)), 6),",
            "    'trace': str(tr_v),",
            "    'rank': rk,",
            "    'charpoly': str(cp),",
            "    'charpoly_latex': sp.latex(cp),",
            "    'eigenvalues': eigenvalues,",
            "}",
            f"print({_FACT_PREFIX!r} + repr(out))",
        ]
        return "\n".join(lines)

    if kind == "physics_inclined_plane":
        m_s = repr(str(spec["mass"]))
        mass_explicit = bool(spec.get("mass_explicit", True))
        th_s = repr(str(spec["theta_deg"]))
        g_s = repr(str(spec["g"]))
        len_s = repr(str(spec["length"])) if spec.get("length") is not None else None
        uniform_sliding = bool(spec.get("uniform_sliding"))
        mu_expr = (
            "sp.simplify(sp.tan(theta))"
            if uniform_sliding
            else (spec.get("mu_sympy") or "sp.Integer(0)")
        )
        lines = [
            "import sympy as sp",
            f"m = sp.Rational({m_s})",
            f"mass_explicit = {mass_explicit!r}",
            f"theta_deg = sp.Rational({th_s})",
            "theta = theta_deg * sp.pi / 180",
            f"mu = sp.simplify({mu_expr})",
            f"g = sp.Rational({g_s})",
            f"uniform_sliding = {uniform_sliding!r}",
            "mu_f = float(sp.N(mu)) if (mu.is_real is True and mu.is_finite is True) else -1.0",
            "if mu_f < 0:",
            "    out = None",
            "else:",
            "    acc_raw = sp.simplify(g * (sp.sin(theta) - mu * sp.cos(theta)))",
            "    slides = (not uniform_sliding) and (float(sp.N(acc_raw)) > 1e-9)",
            "    acc = acc_raw if slides else sp.Integer(0)",
            "    if mass_explicit:",
            "        G = sp.simplify(m * g)",
            "        G_par = sp.simplify(G * sp.sin(theta))",
            "        N_force = sp.simplify(G * sp.cos(theta))",
            "        f_max = sp.simplify(mu * N_force)",
            "        F_net = sp.simplify(G_par - f_max) if slides else sp.Integer(0)",
            "        f_actual = f_max if slides else G_par",
            "        gravity_out = {'exact': str(G), 'latex': sp.latex(G), 'float': round(float(sp.N(G)), 4)}",
            "        g_par_out = {'exact': str(G_par), 'latex': sp.latex(G_par), 'float': round(float(sp.N(G_par)), 4)}",
            "        normal_out = {'exact': str(N_force), 'latex': sp.latex(N_force), 'float': round(float(sp.N(N_force)), 4)}",
            "        friction_out = {'exact': str(f_actual), 'latex': sp.latex(f_actual), 'float': round(float(sp.N(f_actual)), 4)}",
            "        net_out = {'exact': str(F_net), 'latex': sp.latex(F_net), 'float': round(float(sp.N(F_net)), 4)}",
            "        mass_out = float(sp.N(m))",
            "    else:",
            "        gravity_out = None",
            "        g_par_out = None",
            "        normal_out = None",
            "        friction_out = None",
            "        net_out = None",
            "        mass_out = None",
            "    v_bottom = None",
            "    t_slide = None",
        ]
        if len_s is not None:
            lines.extend(
                [
                    f"    L = sp.Rational({len_s})",
                    "    if slides:",
                    "        v_b = sp.simplify(sp.sqrt(2 * acc * L))",
                    "        t_s = sp.simplify(sp.sqrt(2 * L / acc))",
                    "        v_bottom = {'exact': str(v_b), 'latex': sp.latex(v_b), 'float': round(float(sp.N(v_b)), 4)}",
                    "        t_slide = {'exact': str(t_s), 'latex': sp.latex(t_s), 'float': round(float(sp.N(t_s)), 4)}",
                ]
            )
        lines.extend(
            [
                "    out = {",
                "        'domain': 'physics_mechanics',",
                "        'mass_explicit': mass_explicit,",
                "        'mass_kg': mass_out,",
                "        'theta_deg': float(sp.N(theta_deg)),",
                "        'mu': round(mu_f, 6),",
                "        'mu_exact': {'exact': str(mu), 'latex': sp.latex(mu), 'float': round(mu_f, 4)},",
                "        'uniform_sliding': uniform_sliding,",
                "        'g': float(sp.N(g)),",
                "        'gravity_N': gravity_out,",
                "        'parallel_component_N': g_par_out,",
                "        'normal_force_N': normal_out,",
                "        'friction_force_N': friction_out,",
                "        'net_force_N': net_out,",
                "        'acceleration_m_s2': {'exact': str(acc), 'latex': sp.latex(acc), 'float': round(float(sp.N(acc)), 4)},",
                "        'slides': slides,",
                "        'v_bottom_m_s': v_bottom,",
                "        't_slide_s': t_slide,",
                "    }",
                f"print({_FACT_PREFIX!r} + repr(out))",
            ]
        )
        return "\n".join(lines)

    if kind == "physics_circuit":
        emf_s = repr(str(spec["emf"]))
        r_int_s = repr(str(spec["r_int"]))
        res_lit = (
            "["
            + ", ".join(
                f"({lbl!r}, sp.Rational({repr(str(val))}))" for lbl, val in spec["resistors"]
            )
            + "]"
        )
        topo = spec["topology"]
        grouped_pair = spec.get("grouped_pair") or []
        lines = [
            "import sympy as sp",
            f"E = sp.Rational({emf_s})",
            f"r_int = sp.Rational({r_int_s})",
            f"resistors = {res_lit}",
            f"topology = {topo!r}",
            f"grouped_pair = {grouped_pair!r}",
            "res_map = dict(resistors)",
            "if topology == 'parallel':",
            "    inv_sum = sp.Integer(0)",
            "    for _lbl, rv in resistors:",
            "        inv_sum = inv_sum + sp.Integer(1) / rv",
            "    R_ext = sp.simplify(sp.Integer(1) / inv_sum)",
            "elif topology == 'parallel_then_series':",
            "    p1, p2 = grouped_pair[0], grouped_pair[1]",
            "    r_par = sp.simplify((res_map[p1] * res_map[p2]) / (res_map[p1] + res_map[p2]))",
            "    rest = sp.Integer(0)",
            "    for lbl, rv in resistors:",
            "        if lbl not in grouped_pair:",
            "            rest = rest + rv",
            "    R_ext = sp.simplify(r_par + rest)",
            "elif topology == 'series_then_parallel':",
            "    s1, s2 = grouped_pair[0], grouped_pair[1]",
            "    r_ser = sp.simplify(res_map[s1] + res_map[s2])",
            "    inv_sum = sp.Integer(1) / r_ser",
            "    for lbl, rv in resistors:",
            "        if lbl not in grouped_pair:",
            "            inv_sum = inv_sum + sp.Integer(1) / rv",
            "    R_ext = sp.simplify(sp.Integer(1) / inv_sum)",
            "else:",
            "    R_ext = sp.Integer(0)",
            "    for _lbl, rv in resistors:",
            "        R_ext = R_ext + rv",
            "    R_ext = sp.simplify(R_ext)",
            "R_total = sp.simplify(R_ext + r_int)",
            "I_total = sp.simplify(E / R_total)",
            "U_ext = sp.simplify(I_total * R_ext)",
            "P_total = sp.simplify(E * I_total)",
            "P_out = sp.simplify(U_ext * I_total)",
            "branches = []",
            "for lbl, rv in resistors:",
            "    if topology == 'parallel':",
            "        u_b = U_ext",
            "        i_b = sp.simplify(U_ext / rv)",
            "    elif topology == 'series':",
            "        i_b = I_total",
            "        u_b = sp.simplify(I_total * rv)",
            "    elif topology == 'parallel_then_series':",
            "        if lbl in grouped_pair:",
            "            r_p = sp.simplify((res_map[grouped_pair[0]] * res_map[grouped_pair[1]]) / (res_map[grouped_pair[0]] + res_map[grouped_pair[1]]))",
            "            u_b = sp.simplify(I_total * r_p)",
            "            i_b = sp.simplify(u_b / rv)",
            "        else:",
            "            i_b = I_total",
            "            u_b = sp.simplify(I_total * rv)",
            "    else:",
            "        if lbl in grouped_pair:",
            "            r_s = sp.simplify(res_map[grouped_pair[0]] + res_map[grouped_pair[1]])",
            "            i_b = sp.simplify(U_ext / r_s)",
            "            u_b = sp.simplify(i_b * rv)",
            "        else:",
            "            u_b = U_ext",
            "            i_b = sp.simplify(U_ext / rv)",
            "    p_b = sp.simplify(u_b * i_b)",
            "    branches.append({",
            "        'label': lbl,",
            "        'resistance_ohm': round(float(sp.N(rv)), 4),",
            "        'voltage_V': {'exact': str(u_b), 'float': round(float(sp.N(u_b)), 4)},",
            "        'current_A': {'exact': str(i_b), 'float': round(float(sp.N(i_b)), 4)},",
            "        'power_W': {'exact': str(p_b), 'float': round(float(sp.N(p_b)), 4)},",
            "    })",
            "out = {",
            "    'domain': 'physics_circuit',",
            "    'topology': topology,",
            "    'emf_V': float(sp.N(E)),",
            "    'r_int_ohm': float(sp.N(r_int)),",
            "    'R_ext_ohm': {'exact': str(R_ext), 'latex': sp.latex(R_ext), 'float': round(float(sp.N(R_ext)), 4)},",
            "    'R_total_ohm': {'exact': str(R_total), 'latex': sp.latex(R_total), 'float': round(float(sp.N(R_total)), 4)},",
            "    'I_total_A': {'exact': str(I_total), 'latex': sp.latex(I_total), 'float': round(float(sp.N(I_total)), 4)},",
            "    'U_ext_V': {'exact': str(U_ext), 'latex': sp.latex(U_ext), 'float': round(float(sp.N(U_ext)), 4)},",
            "    'P_total_W': {'exact': str(P_total), 'latex': sp.latex(P_total), 'float': round(float(sp.N(P_total)), 4)},",
            "    'P_out_W': {'exact': str(P_out), 'latex': sp.latex(P_out), 'float': round(float(sp.N(P_out)), 4)},",
            "    'branches': branches,",
            "}",
            f"print({_FACT_PREFIX!r} + repr(out))",
        ]
        return "\n".join(lines)

    if kind == "chemistry_ph":
        c_s = repr(str(spec["coeff"]))
        e_s = repr(str(spec["exp"]))
        lines = [
            "import sympy as sp",
            f"coeff = sp.Rational({c_s})",
            f"exp_v = sp.Rational({e_s})",
            "conc = coeff * (sp.Integer(10) ** exp_v)",
            "ph = sp.simplify(-sp.log(conc, 10))",
            "out = {",
            "    'domain': 'chemistry_stoichiometry',",
            "    'kind': 'ph',",
            "    'H_plus_mol_L': str(conc),",
            "    'pH': str(ph),",
            "    'pH_float': round(float(sp.N(ph)), 4),",
            "}",
            f"print({_FACT_PREFIX!r} + repr(out))",
        ]
        return "\n".join(lines)

    if kind == "chemistry_molar":
        m_s = repr(str(spec["mass_g"]))
        mm_s = repr(str(spec["molar_mass"]))
        v_s = repr(str(spec["volume_l"])) if spec.get("volume_l") else None
        lines = [
            "import sympy as sp",
            f"m_g = sp.Rational({m_s})",
            f"M = sp.Rational({mm_s})",
            "n_mol = sp.simplify(m_g / M)",
            "c_mol_L = None",
        ]
        if v_s:
            lines.extend(
                [
                    f"V = sp.Rational({v_s})",
                    "c_v = sp.simplify(n_mol / V)",
                    "c_mol_L = {'exact': str(c_v), 'float': round(float(sp.N(c_v)), 4)}",
                ]
            )
        lines.extend(
            [
                "out = {",
                "    'domain': 'chemistry_stoichiometry',",
                "    'kind': 'molar',",
                "    'mass_g': float(sp.N(m_g)),",
                "    'molar_mass_g_mol': float(sp.N(M)),",
                "    'moles_mol': {'exact': str(n_mol), 'float': round(float(sp.N(n_mol)), 4)},",
                "    'concentration_mol_L': c_mol_L,",
                "}",
                f"print({_FACT_PREFIX!r} + repr(out))",
            ]
        )
        return "\n".join(lines)

    return ""


def _parse_fact_stdout(stdout: str) -> dict[str, Any] | None:
    for line in reversed((stdout or "").splitlines()):
        stripped = line.strip()
        if stripped.startswith(_FACT_PREFIX):
            raw = stripped[len(_FACT_PREFIX) :].strip()
            try:
                val = ast.literal_eval(raw)
                return val if isinstance(val, dict) else None
            except Exception:
                return None
    return None


def _summarize_verified_facts(
    spec: dict[str, Any],
    computed: dict[str, Any],
    language: CustomLectureLanguage,
) -> tuple[list[str], list[VerifiedFactCoordinate], str, str, str]:
    """Return ``(expressions, key_coordinates, summary, final_answer_plain, final_answer_latex)``."""
    is_en = language == "en"
    kind = spec["kind"]
    expressions: list[str] = []
    coords: list[VerifiedFactCoordinate] = []
    final_plain = ""
    final_latex = ""

    if kind == "power_limit":
        value = computed["left"]
        summary = (
            f"Left and right limits agree at {value}."
            if is_en
            else f"左右极限均为 {value}，与分子首项给出的结果一致。"
        )
        return [spec["expression"]], [], summary, value, computed["value_latex"]

    if kind == "calculus_function":
        var = spec["var"]
        f_tex = computed.get("expression_latex") or computed.get("expression") or ""
        d1_tex = computed.get("derivative_latex") or computed.get("derivative") or ""
        expressions = [f"f({var}) = {f_tex}", f"f'({var}) = {d1_tex}"]
        crits = computed.get("critical_points") or []
        parts: list[str] = []
        for pt in crits:
            nature = pt.get("nature", "stationary")
            if is_en:
                lbl = (
                    "local min"
                    if nature == "local_min"
                    else ("local max" if nature == "local_max" else "stationary point")
                )
            else:
                lbl = (
                    "极小值点"
                    if nature == "local_min"
                    else ("极大值点" if nature == "local_max" else "驻点")
                )
            coords.append(
                VerifiedFactCoordinate(
                    x=float(pt["x_float"]),
                    y=float(pt["y_float"]),
                    label=f"{lbl} ({pt['x']}, {pt['y']})",
                )
            )
            parts.append(f"{lbl}: {var} = {pt['x']}, f({pt['x']}) = {pt['y']}")
        gmax = computed.get("global_max")
        gmin = computed.get("global_min")
        if gmax and gmin:
            if is_en:
                parts.append(
                    f"interval max = {gmax['y']} (at {var}={gmax['x']}), min = {gmin['y']} (at {var}={gmin['x']})"
                )
            else:
                parts.append(
                    f"区间最大值 {gmax['y']}（{var}={gmax['x']}），最小值 {gmin['y']}（{var}={gmin['x']}）"
                )
        eval_pt = computed.get("eval_point")
        if eval_pt:
            if is_en:
                parts.append(
                    f"at {var}={eval_pt['x']}: f({eval_pt['x']})={eval_pt['y']}, tangent slope f'({eval_pt['x']})={eval_pt['slope']}"
                )
            else:
                parts.append(
                    f"在 {var}={eval_pt['x']} 处：f({eval_pt['x']})={eval_pt['y']}，切线斜率 f'({eval_pt['x']})={eval_pt['slope']}"
                )
        final_plain = "; ".join(parts) if parts else f"f'({var}) = {computed.get('derivative')}"
        final_latex = f"f'({var}) = {d1_tex}"
        if is_en:
            summary = f"SymPy verified: f'({var}) = {computed.get('derivative')}; {final_plain}."
        else:
            summary = (
                f"SymPy 已精确验算：导数 f'({var}) = {computed.get('derivative')}；{final_plain}。"
            )
        return expressions, coords, summary, final_plain, final_latex

    if kind == "calculus_integral":
        var = spec["var"]
        expr_tex = computed.get("expression_latex", "")
        anti_tex = computed.get("antiderivative_latex", "")
        if computed.get("kind") == "definite_integral":
            lo = computed.get("lower", "0")
            hi = computed.get("upper", "1")
            val = computed.get("definite_value", "")
            val_tex = computed.get("definite_value_latex", val)
            expressions = [
                f"\\int_{{{lo}}}^{{{hi}}} ({expr_tex})\\,d{var} = {val_tex}",
                f"F({var}) = {anti_tex}",
            ]
            final_plain = val
            final_latex = val_tex
            summary = (
                f"SymPy verified definite integral = {val} (antiderivative F({var}) = {computed.get('antiderivative')})."
                if is_en
                else f"SymPy 已精确验算：原函数 F({var}) = {computed.get('antiderivative')}，定积分精确值为 {val}。"
            )
        else:
            expressions = [f"\\int ({expr_tex})\\,d{var} = {anti_tex} + C"]
            final_plain = f"{computed.get('antiderivative')} + C"
            final_latex = f"{anti_tex} + C"
            summary = (
                f"SymPy verified antiderivative F({var}) = {final_plain}."
                if is_en
                else f"SymPy 已精确验算：不定积分结果为 {final_plain}。"
            )
        return expressions, coords, summary, final_plain, final_latex

    if kind == "algebra_equation":
        var = computed.get("variable", "x")
        std_tex = computed.get("standard_latex", "")
        fac_tex = computed.get("factored_latex", "")
        expressions = [f"{std_tex} = 0", f"{fac_tex} = 0"]
        roots = computed.get("roots") or []
        for r in roots:
            if r.get("float") is not None:
                coords.append(
                    VerifiedFactCoordinate(
                        x=float(r["float"]),
                        y=0.0,
                        label=f"{'root' if is_en else '根'} {var}={r['exact']}",
                    )
                )
        vtx = computed.get("vertex")
        if vtx:
            coords.append(
                VerifiedFactCoordinate(
                    x=float(vtx["x_float"]),
                    y=float(vtx["y_float"]),
                    label=f"{'vertex' if is_en else '顶点'} ({vtx['x']}, {vtx['y']})",
                )
            )
        root_str = ", ".join(f"{var} = {r['exact']}" for r in roots) or (
            "no solution" if is_en else "无实根"
        )
        root_tex = ",\\; ".join(f"{var} = {r['latex']}" for r in roots)
        disc = computed.get("discriminant")
        disc_part = f" (Δ = {disc})" if disc is not None else ""
        final_plain = root_str
        final_latex = root_tex
        summary = (
            f"SymPy verified equation roots: {root_str}{disc_part}; factored form: {computed.get('factored')} = 0."
            if is_en
            else f"SymPy 已精确求解：{root_str}{disc_part}，因式分解为 {computed.get('factored')} = 0。"
        )
        return expressions, coords, summary, final_plain, final_latex

    if kind == "algebra_system":
        sols = computed.get("solutions") or []
        expressions = [e["raw"] for e in spec["equations"]]
        parts = [f"x = {s['x']}, y = {s['y']}" for s in sols]
        for s in sols:
            if s.get("x_float") is not None and s.get("y_float") is not None:
                coords.append(
                    VerifiedFactCoordinate(
                        x=float(s["x_float"]),
                        y=float(s["y_float"]),
                        label=f"({s['x']}, {s['y']})",
                    )
                )
        final_plain = "; ".join(parts) if parts else ("no solution" if is_en else "无解")
        final_latex = ",\\; ".join(f"(x, y) = ({s['x_latex']}, {s['y_latex']})" for s in sols)
        summary = (
            f"SymPy verified system solution: {final_plain}."
            if is_en
            else f"SymPy 已精确求解方程组：{final_plain}。"
        )
        return expressions, coords, summary, final_plain, final_latex

    if kind == "linear_algebra_matrix":
        eigs = computed.get("eigenvalues") or []
        eig_str = ", ".join(
            f"λ = {e['value']}"
            + (
                f" (重数 {e['multiplicity']})"
                if (not is_en and e["multiplicity"] > 1)
                else (f" (mult {e['multiplicity']})" if e["multiplicity"] > 1 else "")
            )
            for e in eigs
        )
        expressions = [
            f"A = {computed.get('matrix_latex', '')}",
            f"\\det(A) = {computed.get('determinant', '')}",
            f"p(\\lambda) = {computed.get('charpoly_latex', '')}",
        ]
        final_plain = eig_str
        final_latex = ",\\; ".join(f"\\lambda = {e['latex']}" for e in eigs)
        summary = (
            f"SymPy verified matrix: det(A) = {computed.get('determinant')}, tr(A) = {computed.get('trace')}, eigenvalues: {eig_str}."
            if is_en
            else f"SymPy 已精确验算矩阵：det(A) = {computed.get('determinant')}，tr(A) = {computed.get('trace')}，特征值 {eig_str}。"
        )
        return expressions, coords, summary, final_plain, final_latex

    if kind == "physics_inclined_plane":
        acc = computed["acceleration_m_s2"]
        mass_explicit = (
            bool(computed.get("mass_explicit", True))
            and computed.get("parallel_component_N") is not None
        )
        g_par = computed.get("parallel_component_N")
        n_f = computed.get("normal_force_N")
        f_f = computed.get("friction_force_N")
        th_str = _format_number_clean(float(computed["theta_deg"]), 3)
        mu_ex = computed.get("mu_exact") or {
            "exact": str(computed.get("mu", 0)),
            "latex": str(computed.get("mu", 0)),
            "float": float(computed.get("mu", 0)),
        }
        if computed.get("uniform_sliding"):
            if mass_explicit and g_par and n_f:
                expressions = [
                    f"G_\\parallel = mg\\sin({th_str}^\\circ) = {g_par['latex']}\\,\\text{{N}}",
                    f"N = mg\\cos({th_str}^\\circ) = {n_f['latex']}\\,\\text{{N}}",
                    f"\\mu = \\tan({th_str}^\\circ) = {mu_ex['latex']}",
                ]
                summary = (
                    f"SymPy verified uniform sliding on inclined plane: G_parallel = f = {g_par['exact']} N, "
                    f"N = {n_f['exact']} N, μ = tan({th_str}°) = {mu_ex['exact']} (≈ {_format_number_clean(mu_ex['float'], 3)}), a = 0."
                    if is_en
                    else f"SymPy 已精确验算斜面匀速下滑：沿斜面向下分力 G∥ = 摩擦力 f = {g_par['exact']} N，"
                    f"支持力 N = {n_f['exact']} N，动摩擦因数 μ = tan({th_str}°) = {mu_ex['exact']}（≈{_format_number_clean(mu_ex['float'], 3)}），a = 0。"
                )
            else:
                expressions = [
                    f"\\mu = \\tan({th_str}^\\circ) = {mu_ex['latex']}",
                    "a = 0\\,\\text{m/s}^2",
                ]
                summary = (
                    f"SymPy verified uniform sliding (mass cancels out): μ = tan({th_str}°) = {mu_ex['exact']} (≈ {_format_number_clean(mu_ex['float'], 3)}), a = 0."
                    if is_en
                    else f"SymPy 已精确验算斜面匀速下滑（质量 m 消去）：动摩擦因数 μ = tan({th_str}°) = {mu_ex['exact']}（≈{_format_number_clean(mu_ex['float'], 3)}），a = 0。"
                )
            final_plain = (
                f"μ = {mu_ex['exact']} (≈ {_format_number_clean(mu_ex['float'], 3)}), a = 0 m/s^2"
            )
            final_latex = f"\\mu = {mu_ex['latex']}"
            return expressions, coords, summary, final_plain, final_latex

        if mass_explicit and g_par and n_f and f_f:
            expressions = [
                f"G_\\parallel = mg\\sin({th_str}^\\circ) = {g_par['latex']}\\,\\text{{N}}",
                f"N = mg\\cos({th_str}^\\circ) = {n_f['latex']}\\,\\text{{N}}",
                f"f = \\mu N = {f_f['latex']}\\,\\text{{N}}",
                f"a = \\frac{{G_\\parallel - f}}{{m}} = {acc['latex']}\\,\\text{{m/s}}^2",
            ]
            summary = (
                f"SymPy verified inclined plane: G_parallel = {g_par['exact']} N, N = {n_f['exact']} N, "
                f"f = {f_f['exact']} N, a = {acc['exact']} m/s^2 (≈ {_format_number_clean(acc['float'], 3)} m/s^2)."
                if is_en
                else f"SymPy 已精确验算斜面力学：沿斜面向下分力 {g_par['exact']} N（≈{_format_number_clean(g_par['float'], 2)} N），"
                f"支持力 N = {n_f['exact']} N（≈{_format_number_clean(n_f['float'], 2)} N），"
                f"摩擦力 f = {f_f['exact']} N（≈{_format_number_clean(f_f['float'], 2)} N），"
                f"加速度 a = {acc['exact']} m/s²（≈{_format_number_clean(acc['float'], 3)} m/s²）。"
            )
        else:
            acc_formula = (
                f"a = g\\sin({th_str}^\\circ) = {acc['latex']}\\,\\text{{m/s}}^2"
                if float(computed.get("mu", 0)) == 0.0
                else f"a = g(\\sin {th_str}^\\circ - \\mu\\cos {th_str}^\\circ) = {acc['latex']}\\,\\text{{m/s}}^2"
            )
            expressions = [acc_formula]
            summary = (
                f"SymPy verified inclined-plane acceleration (mass cancels out): a = {acc['exact']} m/s^2 (≈ {_format_number_clean(acc['float'], 3)} m/s^2)."
                if is_en
                else f"SymPy 已精确验算斜面加速度（质量 m 消去）：a = {acc['exact']} m/s²（≈{_format_number_clean(acc['float'], 3)} m/s²）。"
            )
        final_plain = f"a = {acc['exact']} m/s^2 (≈ {_format_number_clean(acc['float'], 3)} m/s^2)"
        final_latex = f"a = {acc['latex']}\\,\\text{{m/s}}^2"
        return expressions, coords, summary, final_plain, final_latex

    if kind == "physics_circuit":
        r_ext = computed["R_ext_ohm"]
        r_tot = computed["R_total_ohm"]
        i_tot = computed["I_total_A"]
        u_ext = computed["U_ext_V"]
        p_out = computed["P_out_W"]
        expressions = [
            f"R_{{\\text{{ext}}}} = {r_ext['latex']}\\,\\Omega,\\quad R_{{\\text{{total}}}} = {r_tot['latex']}\\,\\Omega",
            f"I = \\frac{{E}}{{R_{{\\text{{total}}}}}} = {i_tot['latex']}\\,\\text{{A}}",
            f"U_{{\\text{{ext}}}} = I R_{{\\text{{ext}}}} = {u_ext['latex']}\\,\\text{{V}},\\quad P_{{\\text{{out}}}} = {p_out['latex']}\\,\\text{{W}}",
        ]
        final_plain = f"R_ext = {r_ext['exact']} Ω, I = {i_tot['exact']} A, U_ext = {u_ext['exact']} V, P_out = {p_out['exact']} W"
        final_latex = f"I = {i_tot['latex']}\\,\\text{{A}},\\; U_{{\\text{{ext}}}} = {u_ext['latex']}\\,\\text{{V}}"
        if is_en:
            summary = (
                f"SymPy verified circuit: R_ext = {r_ext['exact']} Ω, R_total = {r_tot['exact']} Ω, "
                f"I = {i_tot['exact']} A, U_ext = {u_ext['exact']} V, P_out = {p_out['exact']} W."
            )
        else:
            summary = (
                f"SymPy 已精确验算电路：外电路等效电阻 R_外 = {r_ext['exact']} Ω，总电阻 R_总 = {r_tot['exact']} Ω，"
                f"干路电流 I = {i_tot['exact']} A，路端电压 U = {u_ext['exact']} V，输出功率 P_出 = {p_out['exact']} W。"
            )
        return expressions, coords, summary, final_plain, final_latex

    if kind == "chemistry_ph":
        ph_s = computed["pH"]
        expressions = [f"\\text{{pH}} = -\\lg[\\text{{H}}^+] = {ph_s}"]
        final_plain = f"pH = {ph_s}"
        final_latex = f"\\text{{pH}} = {ph_s}"
        summary = (
            f"SymPy verified pH = {ph_s} (≈ {computed['pH_float']})."
            if is_en
            else f"SymPy 已精确验算：溶液 pH = {ph_s}（≈ {computed['pH_float']}）。"
        )
        return expressions, coords, summary, final_plain, final_latex

    if kind == "chemistry_molar":
        n_m = computed["moles_mol"]
        c_m = computed.get("concentration_mol_L")
        expressions = [f"n = \\frac{{m}}{{M}} = {n_m['exact']}\\,\\text{{mol}}"]
        if c_m:
            expressions.append(f"c = \\frac{{n}}{{V}} = {c_m['exact']}\\,\\text{{mol/L}}")
        final_plain = f"n = {n_m['exact']} mol" + (f", c = {c_m['exact']} mol/L" if c_m else "")
        final_latex = f"n = {n_m['exact']}\\,\\text{{mol}}"
        summary = (
            f"SymPy verified stoichiometry: {final_plain}."
            if is_en
            else f"SymPy 已精确验算化学计量：{final_plain}。"
        )
        return expressions, coords, summary, final_plain, final_latex

    return expressions, coords, "", final_plain, final_latex


async def compute_verified_fact_sheet(
    req: CustomLectureRequest,
    *,
    sandbox_timeout_s: float = _SYMPY_SANDBOX_TIMEOUT_S,
) -> tuple[VerifiedFactSheet, dict[str, Any] | None]:
    """Stage 1: Extract verifiable expressions and compute grounded facts via isolated SymPy."""
    started = time.perf_counter()
    combined = _combine_input_text(req)
    is_en = req.language == "en"

    # Priority-ordered multi-domain extractor (physics & matrix first; avoid calculus hijacking 2-var equation systems)
    has_explicit_calculus_intent = bool(
        re.search(
            r"(?:导数|求导|极值|最值|单调|切线|驻点|拐点|微分|derivative|extrema|maximum|minimum|tangent|critical|[fgh]\s*\(\s*[xt]\s*\)\s*=)",
            combined,
            re.IGNORECASE,
        )
    )
    algebra_spec_probe = _extract_algebra_equation_spec(combined)
    prefer_system = (
        algebra_spec_probe is not None
        and algebra_spec_probe.get("kind") == "algebra_system"
        and not has_explicit_calculus_intent
    )

    # A numerical subexpression inside a limit is not the answer to the
    # enclosing problem. Do not give it an unrelated integral/equation badge.
    is_limit = bool(re.search(r"\\lim(?![a-zA-Z])", combined))
    if is_limit:
        spec = lecture_limits.extract(
            _iter_latex_math_segments(combined), _compile_safe_sympy_expr, combined
        )
    else:
        spec = (
            _extract_physics_inclined_plane_spec(combined, req.subject_hint)
            or _extract_physics_circuit_spec(combined, req.subject_hint)
            or _extract_matrix_spec(combined, req.subject_hint)
            or _extract_calculus_integral_spec(combined)
            or (algebra_spec_probe if prefer_system else None)
            or _extract_calculus_extrema_spec(combined)
            or _extract_chemistry_spec(combined, req.subject_hint)
            or algebra_spec_probe
        )

    if spec is None:
        elapsed = int((time.perf_counter() - started) * 1000)
        if is_limit:
            return VerifiedFactSheet(
                verification_mode="unverified_error",
                verification_summary=(
                    "This limit is outside the supported symbolic checks."
                    if is_en
                    else "当前极限未能完整识别，以下讲解未经符号验算。"
                ),
                elapsed_ms=max(0, elapsed),
            ), None
        return (
            VerifiedFactSheet(
                sympy_verified=False,
                verification_mode="conceptual",
                solver_domain="conceptual",
                expressions=[],
                computed_values={},
                key_coordinates=[],
                verification_summary=(
                    "Conceptual prompt with no explicit numeric/symbolic equation to solve; compiled in conceptual reasoning mode."
                    if is_en
                    else "本题为纯概念理解类问题，无显式数值或方程验算需求，已诚实按概念精讲模式编译。"
                ),
                sandbox_mode="none",
                elapsed_ms=max(0, elapsed),
            ),
            None,
        )

    script = _build_sympy_script(spec)
    check = inspect_pure_math_python(script)
    if not check.is_pure_math:
        logger.warning("CustomLecture Stage-1 SymPy script rejected by AST guard: %s", check.reason)
        elapsed = int((time.perf_counter() - started) * 1000)
        return (
            VerifiedFactSheet(
                sympy_verified=False,
                verification_mode="unverified_error",
                solver_domain="conceptual",
                verification_summary=(
                    "Symbolic expression could not be verified safely; falling back to unverified explanation."
                    if is_en
                    else "当前表达式未通过安全符号沙箱校验，已诚实标记为未验算。"
                ),
                sandbox_mode="rejected",
                elapsed_ms=max(0, elapsed),
            ),
            None,
        )

    try:
        outcome: PureMathExecOutcome = await run_ephemeral_sympy_worker_async(
            script,
            timeout_s=sandbox_timeout_s,
            max_output_chars=24_000,
            memory_limit_mb=_SYMPY_MEMORY_LIMIT_MB,
            allow_inprocess_fallback=True,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("CustomLecture Stage-1 SymPy sandbox raised unexpectedly: %s", exc)
        elapsed = int((time.perf_counter() - started) * 1000)
        return (
            VerifiedFactSheet(
                sympy_verified=False,
                verification_mode="unverified_error",
                solver_domain="conceptual",
                verification_summary=(
                    "Symbolic sandbox encountered an execution error; proceeding honestly as unverified."
                    if is_en
                    else "符号验算沙箱遇到临时异常，已诚实标记为未验算并继续编译。"
                ),
                sandbox_mode="error",
                elapsed_ms=max(0, elapsed),
            ),
            None,
        )
    elapsed = int((time.perf_counter() - started) * 1000)

    if outcome.timed_out:
        return (
            VerifiedFactSheet(
                sympy_verified=False,
                verification_mode="unverified_timeout",
                solver_domain="conceptual",
                verification_summary=(
                    "Symbolic solver timed out; proceeding honestly without a verification badge."
                    if is_en
                    else "符号验算超出安全时限，已诚实标记为未验算并继续编译讲题骨架。"
                ),
                sandbox_mode=outcome.mode,
                elapsed_ms=max(0, elapsed),
            ),
            None,
        )

    computed = _parse_fact_stdout(outcome.stdout) if outcome.exit_code == 0 else None
    if (
        not isinstance(computed, dict)
        or (spec.get("eval_at") and not computed.get("eval_point"))
        or (
            spec.get("interval") and not (computed.get("global_min") and computed.get("global_max"))
        )
    ):
        if not isinstance(computed, dict):
            logger.warning(
                "CustomLecture Stage-1 SymPy worker failed (exit=%s): %s",
                outcome.exit_code,
                (outcome.error or outcome.stderr)[:240],
            )
        return (
            VerifiedFactSheet(
                sympy_verified=False,
                verification_mode="unverified_error",
                solver_domain="conceptual",
                verification_summary=(
                    "Symbolic solver did not converge to a closed-form result; marked honestly as unverified."
                    if is_en
                    else "符号引擎未能收敛到解析结果，已诚实标记为未验算。"
                ),
                sandbox_mode=outcome.mode,
                elapsed_ms=max(0, elapsed),
            ),
            None,
        )

    domain: SolverDomain = computed.get("domain", "conceptual")
    expressions, coords, summary, final_plain, final_latex = _summarize_verified_facts(
        spec, computed, req.language
    )
    computed_enriched = {
        **computed,
        "final_answer": final_plain,
        "final_answer_latex": final_latex,
    }
    return (
        VerifiedFactSheet(
            sympy_verified=True,
            verification_mode="sympy_verified",
            solver_domain=domain,
            expressions=expressions,
            computed_values=computed_enriched,
            key_coordinates=coords,
            verification_summary=summary,
            sandbox_mode=outcome.mode,
            elapsed_ms=max(0, elapsed),
        ),
        spec,
    )


# ---------------------------------------------------------------------------
# SymPy -> Whiteboard MicroChart Builders (Zero Hallucinated Coordinates)
# ---------------------------------------------------------------------------


def _build_sympy_micro_chart(
    facts: VerifiedFactSheet,
    language: CustomLectureLanguage,
    *,
    frame_id: str,
) -> MicroChartBlock | None:
    """Build an authentic SymPy-grounded MicroChartBlock when verified numerical data exists."""
    if not facts.sympy_verified:
        return None
    is_en = language == "en"
    cv = facts.computed_values
    domain = facts.solver_domain

    if domain == "calculus":
        pts = cv.get("curve_points") or []
        if len(pts) >= 4:
            ys = [p[1] for p in pts]
            y_lo = min(ys) - max(1.0, (max(ys) - min(ys)) * 0.15)
            y_hi = max(ys) + max(1.0, (max(ys) - min(ys)) * 0.15)
            x_range = cv.get("x_range") or [pts[0][0], pts[-1][0]]
            annots = [
                FunctionAnnotationItem(x=c.x, y=c.y, text=c.label)
                for c in facts.key_coordinates[:4]
            ]
            shaded = None
            if cv.get("kind") == "definite_integral":
                shaded = FunctionShadedArea(
                    curve_id="f_curve",
                    x0=float(cv.get("lower_float", x_range[0])),
                    x1=float(cv.get("upper_float", x_range[1])),
                    label=f"S = {cv.get('definite_value', '')}",
                )
            title = (
                "SymPy Verified Function & Key Points"
                if is_en
                else "SymPy 核验函数图像与关键极值点"
            )
            var = str(cv.get("variable") or "x")
            # A single polyline would bridge a removable hole or asymptote.
            cuts = [0, *cv.get("curve_breaks", []), len(pts)]
            spec = FunctionMicroElementSpec(
                title_zh=title,
                x_range=[float(x_range[0]), float(x_range[1])],
                y_range=[round(y_lo, 3), round(y_hi, 3)],
                curves=[
                    FunctionCurveItem(
                        id="f_curve" if not start else f"f_curve_{start}",
                        label=f"f({var}) = {cv.get('expression', '')}" if end == len(pts) else "",
                        points=pts[start:end],
                        tone="focal",
                    )
                    for start, end in pairwise(cuts)
                ],
                shaded_area=shaded,
                annotations=annots,
                process_steps=[
                    FunctionProcessStepItem(
                        label="1. 求导" if not is_en else "1. Differentiate",
                        description=f"f'({var}) = {cv.get('derivative', cv.get('antiderivative', ''))}",
                    ),
                    FunctionProcessStepItem(
                        label="2. 核验结论" if not is_en else "2. Verified Result",
                        description=str(cv.get("final_answer", "")),
                    ),
                ],
                x_label=var,
                y_label="y",
            )
            return MicroChartBlock(
                id=f"{frame_id}_sympy_chart",
                chart_type="function_micro_element",
                title_zh=title,
                subtitle_zh=facts.verification_summary,
                normalized_spec=spec,
            )

    if domain == "algebra":
        pts = cv.get("curve_points") or []
        if len(pts) >= 4:
            ys = [p[1] for p in pts]
            y_lo = min(ys + [0.0]) - max(1.0, (max(ys) - min(ys)) * 0.15)
            y_hi = max(ys + [0.0]) + max(1.0, (max(ys) - min(ys)) * 0.15)
            x_range = cv.get("x_range") or [pts[0][0], pts[-1][0]]
            annots = [
                FunctionAnnotationItem(x=c.x, y=c.y, text=c.label)
                for c in facts.key_coordinates[:4]
            ]
            title = "SymPy Verified Roots & Curve" if is_en else "SymPy 核验方程根与函数图像"
            spec = FunctionMicroElementSpec(
                title_zh=title,
                x_range=[float(x_range[0]), float(x_range[1])],
                y_range=[round(y_lo, 3), round(y_hi, 3)],
                curves=[
                    FunctionCurveItem(
                        id="eq_curve",
                        label=f"y = {cv.get('standard_expr', '')}",
                        points=pts,
                        tone="focal",
                    )
                ],
                annotations=annots,
                x_label=str(cv.get("variable", "x")),
                y_label="y",
            )
            return MicroChartBlock(
                id=f"{frame_id}_sympy_chart",
                chart_type="function_micro_element",
                title_zh=title,
                subtitle_zh=facts.verification_summary,
                normalized_spec=spec,
            )

    if (
        domain == "physics_mechanics"
        and cv.get("parallel_component_N") is not None
        and cv.get("gravity_N") is not None
    ):
        g_par = cv["parallel_component_N"]["float"]
        n_val = cv["normal_force_N"]["float"]
        f_val = cv["friction_force_N"]["float"]
        theta = float(cv.get("theta_deg", 30.0))
        th_str = _format_number_clean(theta, 3)
        rad = math.radians(theta)
        cx, cy = 160.0, 120.0
        scale = 64.0 / max(1.0, float(cv["gravity_N"]["float"]))
        # Down-incline direction vector
        dx_par = math.cos(rad)
        dy_par = math.sin(rad)
        # Normal direction (perpendicular up-right)
        dx_n = math.sin(rad)
        dy_n = -math.cos(rad)
        title = "SymPy Verified Force Diagram" if is_en else "SymPy 核验斜面受力分解图"
        vectors = [
            VectorArrowItem(
                x1=cx,
                y1=cy,
                x2=cx,
                y2=cy + float(cv["gravity_N"]["float"]) * scale,
                label=f"G = {_format_number_clean(cv['gravity_N']['float'], 2)} N",
                tone="info",
            ),
            VectorArrowItem(
                x1=cx,
                y1=cy,
                x2=round(cx + dx_par * g_par * scale, 1),
                y2=round(cy + dy_par * g_par * scale, 1),
                label=f"G∥ = {_format_number_clean(g_par, 2)} N",
                tone="focal",
            ),
            VectorArrowItem(
                x1=cx,
                y1=cy,
                x2=round(cx + dx_n * n_val * scale, 1),
                y2=round(cy + dy_n * n_val * scale, 1),
                label=f"N = {_format_number_clean(n_val, 2)} N",
                tone="ok",
            ),
        ]
        if f_val > 1e-6:
            vectors.append(
                VectorArrowItem(
                    x1=cx,
                    y1=cy,
                    x2=round(cx - dx_par * f_val * scale, 1),
                    y2=round(cy - dy_par * f_val * scale, 1),
                    label=f"f = {_format_number_clean(f_val, 2)} N",
                    tone="risk",
                )
            )
        spec = VectorForceDiagramSpec(
            title_zh=title,
            view_box=[320.0, 220.0],
            vectors=vectors,
            angles=[
                VectorAngleItem(
                    cx=cx, cy=cy, r=28.0, start_deg=0.0, end_deg=theta, label=f"θ={th_str}°"
                )
            ],
        )
        return MicroChartBlock(
            id=f"{frame_id}_sympy_chart",
            chart_type="vector_force_diagram",
            title_zh=title,
            subtitle_zh=facts.verification_summary,
            normalized_spec=spec,
        )

    if domain == "physics_circuit":
        branches = cv.get("branches") or []
        bars = [
            KpiBarItem(
                label=f"{b['label']} ({_format_number_clean(b['resistance_ohm'], 2)}Ω)",
                value=float(b["current_A"]["float"]),
                highlight=idx == 0,
                note=f"U={b['voltage_V']['exact']}V, P={b['power_W']['exact']}W",
            )
            for idx, b in enumerate(branches)
        ]
        if bars:
            title = "SymPy Verified Branch Currents" if is_en else "SymPy 核验各支路电流与功率对照"
            spec = KpiComparisonBarSpec(
                title_zh=title,
                subtitle_zh=f"R_ext = {cv['R_ext_ohm']['exact']} Ω, R_total = {cv['R_total_ohm']['exact']} Ω",
                unit="A",
                bars=bars,
                callout=KpiCalloutSpec(
                    label="干路电流 I" if not is_en else "Total Current I",
                    value=f"{cv['I_total_A']['exact']} A",
                    tone="ok",
                ),
            )
            return MicroChartBlock(
                id=f"{frame_id}_sympy_chart",
                chart_type="kpi_comparison_bar",
                title_zh=title,
                subtitle_zh=facts.verification_summary,
                normalized_spec=spec,
            )

    if domain == "linear_algebra":
        mat = cv.get("matrix") or []
        if len(mat) == 2 and all(len(r) == 2 for r in mat):
            title = (
                "SymPy Verified 2×2 Matrix Transform" if is_en else "SymPy 核验二阶矩阵变换与特征值"
            )
            spec = MatrixGridTransformSpec(
                title_zh=title,
                matrix_2x2=[
                    [float(mat[0][0]), float(mat[0][1])],
                    [float(mat[1][0]), float(mat[1][1])],
                ],
                show_unit_square=True,
                basis_labels=["Ae₁", "Ae₂"],
                det_caption=f"det(A) = {cv.get('determinant', '')} · {cv.get('final_answer', '')}",
            )
            return MicroChartBlock(
                id=f"{frame_id}_sympy_chart",
                chart_type="matrix_grid_transform",
                title_zh=title,
                subtitle_zh=facts.verification_summary,
                normalized_spec=spec,
            )

    if facts.expressions:
        title = "SymPy Verified Formula Breakdown" if is_en else "SymPy 核验核心公式拆解"
        spec = FormulaAnatomyCardSpec(
            title_zh=title,
            intuition_one_liner_zh=facts.verification_summary,
            hero_formula_latex=facts.expressions[0],
            symbol_breakdowns=[
                FormulaAnatomySymbolItem(
                    symbol_latex=expr,
                    role_label_zh=f"核验式 {idx}" if not is_en else f"Verified #{idx}",
                    explanation_zh=facts.verification_summary if idx == 1 else "",
                    semantic_tone="focal" if idx == 1 else "info",
                )
                for idx, expr in enumerate(facts.expressions[:3], start=1)
            ],
        )
        return MicroChartBlock(
            id=f"{frame_id}_sympy_chart",
            chart_type="formula_anatomy_card",
            title_zh=title,
            subtitle_zh=facts.verification_summary,
            normalized_spec=spec,
        )
    return None


# ---------------------------------------------------------------------------
# Stage 2: Reasoning Effort Floor, Error Classification & Deterministic Compiler
# ---------------------------------------------------------------------------


def _resolve_custom_lecture_reasoning_effort(client: Any) -> str:
    """Enforce ``reasoning_effort >= medium`` red line (never downgrade to none/minimal/low)."""
    cfg = getattr(client, "config", None)
    raw = str(getattr(cfg, "reasoning_effort", "") or "").strip().lower()
    if raw in _HIGH_EFFORT_LEVELS:
        return raw
    return MIN_CUSTOM_LECTURE_REASONING_EFFORT


def _has_configured_llm_credentials(client: Any) -> bool:
    """Return False when a cloud LLM client has no API key configured (fail-fast no-key check)."""
    if client is None:
        return False
    cfg = getattr(client, "config", None)
    if cfg is None:
        # Custom test doubles / injected clients without a .config object are allowed to run
        return hasattr(client, "complete_messages") or hasattr(client, "complete")
    binding = str(getattr(cfg, "binding", "") or "").strip().lower()
    provider_name = str(getattr(cfg, "provider_name", "") or "").strip().lower()
    local_providers = {
        "ollama",
        "vllm",
        "lmstudio",
        "lm_studio",
        "lemonade",
        "local",
        "llama_cpp",
        "local_llama",
    }
    if binding in local_providers or provider_name in local_providers:
        return True
    if provider_name:
        try:
            from deeptutor.services.provider_registry import find_by_name

            entry = find_by_name(provider_name)
            if entry is not None and getattr(entry, "is_local", False):
                return True
        except Exception:  # noqa: BLE001
            pass
    get_key = getattr(cfg, "get_api_key", None)
    if callable(get_key):
        return bool(str(get_key() or "").strip())
    raw_key = getattr(cfg, "api_key", "")
    if isinstance(raw_key, (list, tuple)):
        return any(bool(str(k or "").strip()) for k in raw_key)
    return bool(str(raw_key or "").strip())


def _classify_llm_exception(exc: BaseException) -> str:
    """Classify an LLM exception into an explicit, deterministic ``degraded_reason``."""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return "llm_timeout"
    status_code = getattr(exc, "status_code", None)
    if status_code == 429:
        return "rate_limited_429"
    if status_code in {401, 403}:
        return "no_llm_configured"
    name = type(exc).__name__.lower()
    msg = str(exc).lower()
    if "ratelimit" in name or "429" in msg or "rate limit" in msg or "too many requests" in msg:
        return "rate_limited_429"
    if "timeout" in name or "timed out" in msg:
        return "llm_timeout"
    if "api_key" in msg or "api key" in msg or "not configured" in msg or "missing key" in msg:
        return "no_llm_configured"
    return "llm_error"


def _short_heading(text: str, limit: int) -> str:
    # Body text can keep a long initial formula intact. In a heading use a
    # shorter topic instead of displaying a clipped or overflowing equation.
    heading = _truncate_preserving_math(text, limit)
    return heading if len(heading) <= limit else ""


def _derive_lecture_title(req: CustomLectureRequest, facts: VerifiedFactSheet) -> str:
    is_en = req.language == "en"
    if facts.computed_values.get("kind") == "power_limit":
        if facts.computed_values["integral"]:
            return "Limits with a variable upper bound" if is_en else "变上限积分的极限"
        return "Limits after cancellation" if is_en else "抵消后怎样判断极限"
    raw_source = (
        req.question_text.strip()
        or (req.pdf_context.title.strip() if req.pdf_context else "")
        or req.image_description.strip()
        or (req.pdf_context.excerpt_text.strip() if req.pdf_context else "")
    )
    first_line = _strip_cot_and_internal_ids(raw_source.splitlines()[0] if raw_source else "")
    if heading := _short_heading(first_line, 28):
        return heading
    domain_titles = {
        "calculus": ("Calculus Extrema & Analysis", "微积分求导与极值精讲"),
        "algebra": ("Equation Solving Walkthrough", "方程求解与根的分析"),
        "linear_algebra": ("Matrix & Eigenvalue Breakdown", "矩阵性质与特征值精讲"),
        "physics_mechanics": ("Inclined Plane Force Analysis", "斜面受力与加速度精讲"),
        "physics_circuit": ("Circuit Analysis Walkthrough", "电路等效与欧姆定律精讲"),
        "chemistry_stoichiometry": ("Chemistry Quantitative Calculation", "化学定量计算精讲"),
        "conceptual": ("Concept Intuition Walkthrough", "核心概念直觉精讲"),
    }
    if req.source_kind == "wrong_question" and facts.solver_domain == "conceptual":
        return "Mistake Review Walkthrough" if is_en else "错题诊断精讲"
    en_t, zh_t = domain_titles.get(
        facts.solver_domain, ("Custom Problem Walkthrough", "定制白板精讲")
    )
    return en_t if is_en else zh_t


def _build_pdf_anchor(
    req: CustomLectureRequest,
    frames: list[WhiteboardLessonFrame],
) -> PdfAnchorSpec | None:
    ctx = req.pdf_context
    if ctx is None:
        return None
    if not (ctx.material_id.strip() or ctx.excerpt_text.strip() or ctx.page_number is not None):
        return None
    base_page = ctx.page_number or (ctx.page_anchors[0] if ctx.page_anchors else 1)
    frame_page_map: dict[str, int] = {}
    anchors = [p for p in ctx.page_anchors if isinstance(p, int) and p >= 1]
    for idx, frame in enumerate(frames):
        if anchors:
            frame_page_map[frame.frame_id] = anchors[min(idx, len(anchors) - 1)]
        else:
            frame_page_map[frame.frame_id] = base_page
    return PdfAnchorSpec(
        material_id=ctx.material_id.strip(),
        page_number=base_page,
        excerpt_text=_strip_cot_and_internal_ids(ctx.excerpt_text.strip()),
        quote_locator=ctx.quote_locator.strip(),
        title=_strip_cot_and_internal_ids(ctx.title.strip())
        or (
            f"Source PDF · p.{base_page}"
            if req.language == "en"
            else f"原书参考 · 第 {base_page} 页"
        ),
        frame_page_map=frame_page_map,
    )


def _build_closure_seed(
    req: CustomLectureRequest,
    facts: VerifiedFactSheet,
    title: str,
) -> ClosureSeedSpec:
    is_en = req.language == "en"
    final_ans = str(facts.computed_values.get("final_answer") or "").strip()
    summary = f"{title} — {final_ans}" if final_ans else (facts.verification_summary or title)
    variant_hint = (
        f"Generate an isomorphic practice variant preserving the {facts.solver_domain} structure with fresh numerical parameters."
        if is_en
        else "保留本题的解题结构与易错拐点，替换具体数值或边界条件生成一道同构巩固变式题。"
    )
    return ClosureSeedSpec(
        wrong_question_capture_ready=True,
        wrong_question_id=req.wrong_question_id,
        capture_title=title,
        capture_summary=_truncate_preserving_math(summary, 180),
        isomorphic_variant_seed={
            "source_kind": req.source_kind,
            "solver_domain": facts.solver_domain,
            "sympy_verified": facts.sympy_verified,
            "original_expressions": list(facts.expressions),
            "verified_anchor_answer": final_ans,
            "variant_prompt_hint": variant_hint,
        },
    )


def _expr_human_variants(expr_str: str) -> list[str]:
    """Generate human-typed math notation equivalents (e.g. ``3*x**2 - 6*x`` -> ``3x^2-6x``, ``3x²-6x``)."""
    raw = str(expr_str or "").strip()
    if not raw:
        return []
    caret = raw.replace("**", "^")
    compact = re.sub(r"\s+", "", caret)
    no_star = re.sub(r"(\d)\*([A-Za-z(])", r"\1\2", compact)
    no_star = re.sub(r"([A-Za-z)])\*\(", r"\1(", no_star)
    sup_23 = no_star.replace("^2", "²").replace("^3", "³")
    out: list[str] = []
    for cand in (raw, raw.replace(" ", ""), caret, compact, no_star, sup_23):
        if cand and cand not in out:
            out.append(cand)
    return out


def _build_quick_check_from_facts(
    facts: VerifiedFactSheet,
    *,
    kc_id: str,
    frame_id: str,
    board_id: str,
    language: CustomLectureLanguage,
    step_role: Literal["inflection", "final"],
) -> WhiteboardQuickCheckSpec | None:
    is_en = language == "en"
    cv = facts.computed_values
    domain = facts.solver_domain

    if facts.sympy_verified and domain == "calculus":
        if cv.get("kind") == "power_limit":
            first = step_role == "inflection"
            answer = str(cv["numerator_order"] if first else cv["final_answer"])
            if first:
                query = (
                    "What is the lowest power in the numerator?"
                    if is_en
                    else "分子首个非零项是几次项？只写次数。"
                )
                hint = (
                    "Find the first nonzero term of the whole numerator."
                    if is_en
                    else "先找整个分子里系数不为零的最低次项。"
                )
            else:
                query = (
                    "What limit does the quotient approach?" if is_en else "整个分式的极限是多少？"
                )
                hint = (
                    "Compare the powers before dividing coefficients."
                    if is_en
                    else "先比次数，再看系数。"
                )
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_limit",
                kc_id=kc_id,
                question_zh=query,
                expected_answer_canonical=answer,
                accepted_variants=_expr_human_variants(answer),
                sympy_expr=answer,
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
                praise_zh="The powers match your calculation."
                if is_en
                else "你抓住了分子和分母的阶数关系。",
                gentle_nudge_zh=hint,
            )
        var = str(cv.get("variable") or "x")
        if step_role == "inflection" and cv.get("derivative"):
            deriv = str(cv["derivative"])
            deriv_fac = str(cv.get("derivative_factored") or "").strip()
            variants = _expr_human_variants(deriv)
            variants.extend(f"f'({var})={v}" for v in list(variants)[:3])
            if deriv_fac and deriv_fac != deriv:
                variants.extend(_expr_human_variants(deriv_fac))
            variants = list(dict.fromkeys(variants))
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_deriv",
                kc_id=kc_id,
                question_zh=(
                    f"10s inflection check: What is the first derivative f'({var})?"
                    if is_en
                    else f"10 秒拐点微测：先别往下看，原函数的一阶导数 f'({var}) 等于什么？"
                ),
                expected_answer_canonical=deriv,
                accepted_variants=variants,
                sympy_expr=deriv,
                praise_zh="导数求得非常准确，接下来直接令导数为 0 即可锁定驻点！"
                if not is_en
                else f"Spot on! Now set f'({var})=0 to pinpoint critical points.",
                gentle_nudge_zh="逐项按幂函数求导法则检查系数与次数变化。"
                if not is_en
                else "Check each term's power rule coefficient and exponent.",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        crits = cv.get("critical_points") or []
        if crits:
            first_c = crits[0]
            ans = str(first_c["y"])
            point_kind = "极值点" if first_c.get("nature") in {"local_min", "local_max"} else "驻点"
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_extrema",
                kc_id=kc_id,
                question_zh=(
                    f"10s check: Substituting critical point {var} = {first_c['x']}, what is f({first_c['x']})?"
                    if is_en
                    else f"10 秒快检：将驻点 {var} = {first_c['x']} 代回原函数，函数值 f({first_c['x']}) 是多少？"
                ),
                expected_answer_canonical=ans,
                accepted_variants=list(
                    dict.fromkeys([ans, _format_number_clean(float(first_c["y_float"]), 4)])
                ),
                sympy_expr=ans,
                praise_zh=f"代回无误，{point_kind}坐标已经牢牢锁住！"
                if not is_en
                else "Exact value confirmed!",
                gentle_nudge_zh=f"把驻点横坐标代回原函数 f({var})（注意不是代回导函数）。"
                if not is_en
                else f"Substitute back into original f({var}), not f'({var}).",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        if cv.get("definite_value"):
            val = str(cv["definite_value"])
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_integral",
                kc_id=kc_id,
                question_zh=(
                    "10s check: Using Newton-Leibniz F(b) - F(a), what is the exact integral value?"
                    if is_en
                    else "10 秒快检：用牛顿-莱布尼茨公式 F(b) - F(a) 计算，定积分最终值是多少？"
                ),
                expected_answer_canonical=val,
                accepted_variants=list(
                    dict.fromkeys(
                        [val, _format_number_clean(float(cv.get("definite_value_float", 0.0)), 4)]
                    )
                ),
                sympy_expr=val,
                praise_zh="上下限代入精准无误！"
                if not is_en
                else "Exact definite integral verified!",
                gentle_nudge_zh="核对上限代入值减去下限代入值的符号。"
                if not is_en
                else "Double-check F(upper) minus F(lower).",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )

    if facts.sympy_verified and domain == "algebra":
        roots = cv.get("roots") or []
        if step_role == "inflection" and cv.get("discriminant") is not None:
            disc = str(cv["discriminant"])
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_disc",
                kc_id=kc_id,
                question_zh=(
                    "10s inflection check: What is the discriminant Δ = b² - 4ac?"
                    if is_en
                    else "10 秒拐点微测：先算判别式 Δ = b² - 4ac 等于多少？"
                ),
                expected_answer_canonical=disc,
                accepted_variants=[disc],
                sympy_expr=disc,
                praise_zh="判别式精确无误，根的个数和形式立刻明朗！"
                if not is_en
                else "Correct discriminant!",
                gentle_nudge_zh="注意常数项 c 和一次项系数 b 的正负号。"
                if not is_en
                else "Watch the signs of b and c.",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        if roots:
            exacts = [str(r["exact"]) for r in roots]
            floats = [
                _format_number_clean(float(r["float"]), 4)
                for r in roots
                if r.get("float") is not None
            ]
            canon = ", ".join(exacts)
            # Every grading variant must name the entire solution set. The
            # labelled form lets the verifier check x₁, x₂ as well as plain values.
            var = cv.get("variable", "x")
            variants = [
                canon,
                "{" + canon + "}",
                ", ".join(f"{var}={x}" for x in exacts),
                ", ".join(str(r.get("latex") or r["exact"]) for r in roots),
            ]
            if len(exacts) == 2:
                variants.append(f"{exacts[1]}, {exacts[0]}")
            if len(floats) == len(exacts) and floats:
                variants.append(", ".join(floats))
                if len(floats) == 2:
                    variants.append(f"{floats[1]}, {floats[0]}")
            variants = list(dict.fromkeys(variants))
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_roots",
                kc_id=kc_id,
                question_zh=(
                    "10s check: What are the exact roots of this equation?"
                    if is_en
                    else "10 秒快检：写出该方程的精确解（多个根用逗号分隔）："
                ),
                expected_answer_canonical=canon,
                accepted_variants=variants,
                praise_zh="解集完整精确！" if not is_en else "All roots match!",
                gentle_nudge_zh="检查因式分解后每个因式等于 0 对应的解。"
                if not is_en
                else "Check each factor set to zero.",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )

    if facts.sympy_verified and domain == "physics_mechanics":
        if step_role == "inflection" and cv.get("parallel_component_N") is not None:
            gp = cv["parallel_component_N"]
            gp_num = _format_number_clean(float(gp["float"]), 3)
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_gpar",
                kc_id=kc_id,
                question_zh=(
                    "10s inflection check: What is the gravity component along the incline (in N)?"
                    if is_en
                    else "10 秒拐点微测：重力沿斜面向下的分力 mg sinθ 是多少牛（N）？"
                ),
                expected_answer_canonical=str(gp["exact"]),
                accepted_variants=list(
                    dict.fromkeys([str(gp["exact"]), gp_num, f"{gp['exact']}N", f"{gp_num}N"])
                ),
                sympy_expr=str(gp["exact"]),
                praise_zh="沿斜面分力分解完全正确！" if not is_en else "Force projection spot on!",
                gentle_nudge_zh="平行斜面用 sinθ，垂直斜面用 cosθ，切勿弄反。"
                if not is_en
                else "Parallel uses sin(θ), normal uses cos(θ).",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        if cv.get("uniform_sliding") and cv.get("mu_exact"):
            mu_ex = cv["mu_exact"]
            mu_num = _format_number_clean(float(mu_ex["float"]), 3)
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_mu",
                kc_id=kc_id,
                question_zh=(
                    "10s check: For uniform sliding down the incline, what is μ = tan(θ)?"
                    if is_en
                    else "10 秒快检：物块沿斜面匀速下滑时，动摩擦因数 μ = tanθ 等于多少？"
                ),
                expected_answer_canonical=str(mu_ex["exact"]),
                accepted_variants=list(
                    dict.fromkeys([*_expr_human_variants(str(mu_ex["exact"])), mu_num])
                ),
                sympy_expr=str(mu_ex["exact"]),
                praise_zh="匀速受力平衡，μ = tanθ 精准无误！"
                if not is_en
                else "Exact equilibrium μ = tan(θ)!",
                gentle_nudge_zh="匀速时合外力为 0：mg sinθ = μ mg cosθ，消去 mg 得 μ = tanθ。"
                if not is_en
                else "At constant velocity, mg sin(θ) = μ mg cos(θ), so μ = tan(θ).",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        acc = cv["acceleration_m_s2"]
        acc_num = _format_number_clean(float(acc["float"]), 3)
        return WhiteboardQuickCheckSpec(
            check_id=f"{frame_id}_qc_acc",
            kc_id=kc_id,
            question_zh=(
                "10s check: What is the block's acceleration a along the incline (m/s²)?"
                if is_en
                else "10 秒快检：物体沿斜面的加速度 a 是多少（单位 m/s²）？"
            ),
            expected_answer_canonical=str(acc["exact"]),
            accepted_variants=list(
                dict.fromkeys(
                    [
                        *_expr_human_variants(str(acc["exact"])),
                        acc_num,
                        f"{acc['exact']}m/s^2",
                        f"{acc_num}m/s^2",
                        f"{acc_num}m/s²",
                    ]
                )
            ),
            sympy_expr=str(acc["exact"]),
            praise_zh="牛顿第二定律列式与数值完全吻合！"
            if not is_en
            else "Verified acceleration confirmed!",
            gentle_nudge_zh="用合外力 F_合 = G∥ - f 除以质量 m 再核对一遍。"
            if not is_en
            else "Compute a = (G_parallel - f) / m.",
            anchor_frame_id=frame_id,
            anchor_block_id=board_id,
        )

    if facts.sympy_verified and domain == "physics_circuit":
        if step_role == "inflection":
            r_ext = cv["R_ext_ohm"]
            r_num = _format_number_clean(float(r_ext["float"]), 3)
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_rext",
                kc_id=kc_id,
                question_zh=(
                    "10s inflection check: What is the equivalent external resistance R_ext (Ω)?"
                    if is_en
                    else "10 秒拐点微测：外电路的等效电阻 R_外 是多少欧（Ω）？"
                ),
                expected_answer_canonical=str(r_ext["exact"]),
                accepted_variants=list(
                    dict.fromkeys([str(r_ext["exact"]), r_num, f"{r_num}Ω", f"{r_num}ohm"])
                ),
                sympy_expr=str(r_ext["exact"]),
                praise_zh="等效电阻一步到位！" if not is_en else "Equivalent resistance exact!",
                gentle_nudge_zh="并联阻值满足 1/R_并 = 1/R1 + 1/R2，串联直接相加。"
                if not is_en
                else "Parallel adds reciprocals; series adds directly.",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        i_tot = cv["I_total_A"]
        i_num = _format_number_clean(float(i_tot["float"]), 4)
        return WhiteboardQuickCheckSpec(
            check_id=f"{frame_id}_qc_curr",
            kc_id=kc_id,
            question_zh=(
                "10s check: What is the total circuit current I (in A)?"
                if is_en
                else "10 秒快检：闭合电路的总电流 I 是多少安（A）？"
            ),
            expected_answer_canonical=str(i_tot["exact"]),
            accepted_variants=list(
                dict.fromkeys([str(i_tot["exact"]), i_num, f"{i_tot['exact']}A", f"{i_num}A"])
            ),
            sympy_expr=str(i_tot["exact"]),
            praise_zh="干路电流计算精准无误！" if not is_en else "Total current exact!",
            gentle_nudge_zh="别漏掉电源内阻 r：I = E / (R_外 + r)。"
            if not is_en
            else "Include internal resistance r: I = E / (R_ext + r).",
            anchor_frame_id=frame_id,
            anchor_block_id=board_id,
        )

    # Offer a criterion for comparing the argument without auto-grading prose.
    return WhiteboardQuickCheckSpec(
        check_id=f"{frame_id}_qc_concept",
        kc_id=kc_id,
        question_zh=(
            "Which condition lets you take this step? What could fail without it?"
            if is_en
            else "这一步用到了题里的哪个条件？少了它，哪一步可能做不下去？"
        ),
        expected_answer_canonical=(
            "Name the condition, the step it justifies and a case where that step would fail."
            if is_en
            else "对照你的答案，找出题中的条件、用到它的那一步，以及条件不满足时的一个反例。"
        ),
        gentle_nudge_zh=(
            "Try crossing out one condition. Look for the first step you can no longer justify."
            if is_en
            else "试着删去一个条件，找到第一处需要补理由的地方。"
        ),
        anchor_frame_id=frame_id,
        anchor_block_id=board_id,
    )


def _format_verified_derivation_markdown(
    facts: VerifiedFactSheet,
    language: CustomLectureLanguage,
    *,
    defer_limit_value: bool = False,
) -> tuple[str, str]:
    """Produce ``(step_derivation_md, pitfall_and_check_md)`` grounded in SymPy facts."""
    is_en = language == "en"
    cv = facts.computed_values
    domain = facts.solver_domain

    if not facts.sympy_verified:
        if is_en:
            step_md = (
                "### Core Reasoning Chain\n"
                "1. **Identify the definition & scope**: Pin down the exact concept and boundary conditions.\n"
                "2. **Trace the mechanism**: Connect the premise directly to the observed outcome.\n"
                "3. **Distinguish near-synonyms**: Separate this mechanism from easily confused concepts."
            )
            pitfall_md = (
                "### Common Misconception & Self-Check\n"
                "- Do not conflate surface phenomena with underlying causal laws.\n"
                "- Verify every precondition before applying the rule to a new scenario."
            )
        else:
            step_md = (
                "### 核心概念拆解\n"
                "1. **界定对象与前提**：先明确题干讨论的核心概念及其适用条件。\n"
                "2. **梳理因果链条**：从本质机制推导出表观现象，而非死记结论。\n"
                "3. **建立反例边界**：明确在什么条件下结论不再成立。"
            )
            pitfall_md = (
                "### 高频易错辨析\n"
                "- 避免把表面伴随现象当成决定性原因。\n"
                "- 迁移到新情境时，务必先核对前提条件是否满足。"
            )
        return step_md, pitfall_md

    if domain == "calculus":
        var = str(cv.get("variable") or "x")
        if cv.get("kind") == "power_limit":
            return lecture_limits.derivation(cv, is_en, defer_value=defer_limit_value)
        if cv.get("kind") in ("definite_integral", "indefinite_integral"):
            expr_tex = cv.get("expression_latex", "")
            anti_tex = cv.get("antiderivative_latex", "")
            if cv.get("kind") == "definite_integral":
                lo, hi, val_tex = cv["lower"], cv["upper"], cv["definite_value_latex"]
                step_md = (
                    f"### Step-by-Step Symbolic Integration\n"
                    f"1. **Antiderivative**: $F({var}) = {anti_tex}$\n"
                    f"2. **Apply limits** $[{lo}, {hi}]$:\n"
                    f"$$\\int_{{{lo}}}^{{{hi}}} ({expr_tex})\\,d{var} = F({hi}) - F({lo}) = {val_tex}$$"
                    if is_en
                    else f"### 分步求积（SymPy 精确核验）\n"
                    f"1. **求原函数**：$F({var}) = {anti_tex}$\n"
                    f"2. **代入上下限** $[{lo}, {hi}]$：\n"
                    f"$$\\int_{{{lo}}}^{{{hi}}} ({expr_tex})\\,d{var} = F({hi}) - F({lo}) = {val_tex}$$"
                )
            else:
                step_md = f"$$\\int ({expr_tex})\\,d{var} = {anti_tex} + C$$"
            pitfall_md = (
                f"### Pitfall Check\n- Verify the derivative $F'({var})$ matches the integrand and check the sign of $F(b)-F(a)$."
                if is_en
                else f"### 易错点与逆向验算\n- 求完原函数后反向求导核对 $F'({var})$ 是否还原被积函数；注意上限减下限的符号。"
            )
            return step_md, pitfall_md

        f_tex = cv.get("expression_latex", "")
        d1_tex = cv.get("derivative_latex", "")
        d1_fac_tex = cv.get("derivative_factored_latex", "")
        d1_display = f"{d1_tex} = {d1_fac_tex}" if (d1_fac_tex and d1_fac_tex != d1_tex) else d1_tex
        d2_tex = cv.get("second_derivative_latex", "")
        crits = cv.get("critical_points") or []
        crit_lines = []
        for p in crits:
            nature = p["nature"]
            tag = (
                (
                    "Local Minimum"
                    if nature == "local_min"
                    else ("Local Maximum" if nature == "local_max" else "Stationary Point")
                )
                if is_en
                else (
                    "极小值点"
                    if nature == "local_min"
                    else ("极大值点" if nature == "local_max" else "驻点")
                )
            )
            colon, comma = (": ", ", ") if is_en else ("：", "，")
            criterion = f"$f''({p['x_latex']}) = {p['d2_at_x']}$"
            if p["d2_at_x"] == "0" and nature in {"local_min", "local_max"}:
                # A zero second derivative alone cannot establish an extremum.
                left, right = ("<", ">") if nature == "local_min" else (">", "<")
                criterion += comma + rf"$f'({var}) {left} 0 \to f'({var}) {right} 0$"
            crit_lines.append(
                f"- ${var} = {p['x_latex']}${colon}$f({p['x_latex']}) = {p['y_latex']}${comma}{criterion} → **{tag}**"
            )
        if crit_lines:
            crit_block = "\n".join(crit_lines)
        elif cv.get("derivative") == "0":
            crit_block = (
                "- The derivative is zero at every interior point of the original domain."
                if is_en
                else "- 原定义域的每个内点都是驻点，导数恒为零。"
            )
        else:
            # An empty root list cannot prove global monotonicity across a
            # pole, a domain gap, or a point where the derivative is undefined.
            crit_block = (
                "- Check the derivative sign separately on each interval of differentiability."
                if is_en
                else "- 按定义域和不可导点分段，分别检查导数符号。"
            )
        extra_calc = ""
        gmax = cv.get("global_max")
        gmin = cv.get("global_min")
        if gmax and gmin:
            extra_calc += (
                f"\n5. **Closed-interval extrema**: max $= {gmax['y']}$ (at ${var} = {gmax['x']}$), min $= {gmin['y']}$ (at ${var} = {gmin['x']}$)"
                if is_en
                else f"\n5. **闭区间最值比较**：最大值 ${gmax['y']}$（${var} = {gmax['x']}$），最小值 ${gmin['y']}$（${var} = {gmin['x']}$）"
            )
        eval_pt = cv.get("eval_point")
        if eval_pt:
            step_num = 6 if (gmax and gmin) else 5
            extra_calc += (
                f"\n{step_num}. **Evaluation / Tangent at ${var} = {eval_pt['x']}$**: $f({eval_pt['x']}) = {eval_pt['y']}$, slope $f'({eval_pt['x']}) = {eval_pt['slope']}$"
                if is_en
                else f"\n{step_num}. **定点与切线斜率（${var} = {eval_pt['x']}$）**：$f({eval_pt['x']}) = {eval_pt['y']}$，切线斜率 $f'({eval_pt['x']}) = {eval_pt['slope']}$"
            )
        if is_en:
            step_md = (
                f"### SymPy Verified Derivative & Critical Points\n"
                f"1. **Original function**: $f({var}) = {f_tex}$\n"
                f"2. **First derivative**: $f'({var}) = {d1_display}$\n"
                f"3. **Second derivative**: $f''({var}) = {d2_tex}$\n"
                f"4. **Solve $f'({var})=0$**:\n{crit_block}{extra_calc}"
            )
            pitfall_md = (
                "### Pitfall Check\n"
                f"- Always substitute critical ${var}$ back into the **original** $f({var})$ (not $f'({var})$) to obtain extrema values.\n"
                "- If a closed interval is given, compare interior extrema against both endpoints."
            )
        else:
            step_md = (
                f"### 导数与极值点精确推导\n"
                f"1. **原函数**：$f({var}) = {f_tex}$\n"
                f"2. **一阶导数**：$f'({var}) = {d1_display}$\n"
                f"3. **二阶导数判别**：$f''({var}) = {d2_tex}$\n"
                f"4. **令 $f'({var}) = 0$ 得驻点与极值**：\n{crit_block}{extra_calc}"
            )
            pitfall_md = (
                "### 高频易错点核查\n"
                f"- **切勿代错式子**：求极值时必须把驻点代回**原函数** $f({var})$，而不是代回导函数 $f'({var})$。\n"
                "- **区间最值别漏端点**：若题目限定闭区间 $[a, b]$，需将极值与端点值 $f(a), f(b)$ 统一比较。"
            )
        return step_md, pitfall_md

    if domain == "algebra":
        if cv.get("kind") == "system":
            sols = cv.get("solutions") or []
            sol_lines = "\n".join(
                f"- $x = {s['x_latex']},\\; y = {s['y_latex']}$" for s in sols
            ) or ("- No solution" if is_en else "- 无解")
            step_md = (
                f"### System Solution (SymPy Verified)\n{sol_lines}"
                if is_en
                else f"### 联立消元精确求解\n{sol_lines}"
            )
            pitfall_md = (
                "### Verification\n- Plug $(x, y)$ back into **both** equations to verify simultaneously."
                if is_en
                else "### 验根核对\n- 务必将求得的 $(x, y)$ 同时代回两个原方程检验，防止移项变号失误。"
            )
            return step_md, pitfall_md

        std_tex = cv.get("standard_latex", "")
        fac_tex = cv.get("factored_latex", "")
        disc = cv.get("discriminant")
        roots = cv.get("roots") or []
        var = cv.get("variable", "x")
        root_tex = ",\\quad ".join(f"{var} = {r['latex']}" for r in roots)
        disc_line = (
            f"\n- **判别式**：$\\Delta = {disc}$"
            if (disc is not None and not is_en)
            else (f"\n- **Discriminant**: $\\Delta = {disc}$" if disc is not None else "")
        )
        if is_en:
            step_md = (
                f"### Algebraic Solution (SymPy Verified)\n"
                f"1. **Standard form**: ${std_tex} = 0${disc_line}\n"
                f"2. **Factored form**: ${fac_tex} = 0$\n"
                f"3. **Exact roots**: $${root_tex}$$"
            )
            pitfall_md = (
                "### Root Verification & Common Traps\n"
                "- Check signs when moving terms across `=` and verify each root in the original equation."
            )
        else:
            step_md = (
                f"### 方程精确求解步骤\n"
                f"1. **移项化标准式**：${std_tex} = 0${disc_line}\n"
                f"2. **因式分解**：${fac_tex} = 0$\n"
                f"3. **精确解集**：$${root_tex}$$"
            )
            pitfall_md = (
                "### 易错陷阱与验根\n"
                "- 移项与去括号时重点检查负号；若原题含分母或根号，必须检验是否产生增根。"
            )
        return step_md, pitfall_md

    if domain == "linear_algebra":
        eigs = cv.get("eigenvalues") or []
        eig_tex = ",\\; ".join(f"\\lambda = {e['latex']}" for e in eigs)
        if is_en:
            step_md = (
                f"### Eigenvalue & Determinant Derivation\n"
                f"1. **Determinant & Trace**: $\\det(A) = {cv['determinant']}$, $\\operatorname{{tr}}(A) = {cv['trace']}$, $\\operatorname{{rank}}(A) = {cv['rank']}$\n"
                f"2. **Characteristic polynomial**: $p(\\lambda) = {cv['charpoly_latex']} = 0$\n"
                f"3. **Eigenvalues**: $${eig_tex}$$"
            )
            pitfall_md = (
                "### Quick Invariant Check\n"
                "- Verify that the sum of eigenvalues equals $\\operatorname{tr}(A)$ and their product equals $\\det(A)$."
            )
        else:
            step_md = (
                f"### 矩阵核心不变量与特征值推导\n"
                f"1. **行列式、迹与秩**：$\\det(A) = {cv['determinant']}$，$\\operatorname{{tr}}(A) = {cv['trace']}$，$\\operatorname{{rank}}(A) = {cv['rank']}$\n"
                f"2. **特征多项式**：$\\det(\\lambda I - A) = {cv['charpoly_latex']} = 0$\n"
                f"3. **特征值精确解**：$${eig_tex}$$"
            )
            pitfall_md = (
                "### 必做自检口诀\n"
                "- 特征值之和必等于矩阵的迹 $\\operatorname{tr}(A)$，特征值之积必等于行列式 $\\det(A)$。"
            )
        return step_md, pitfall_md

    if domain == "physics_mechanics":
        mass_explicit = (
            bool(cv.get("mass_explicit", True)) and cv.get("parallel_component_N") is not None
        )
        g_par = cv.get("parallel_component_N")
        n_f = cv.get("normal_force_N")
        f_f = cv.get("friction_force_N")
        acc = cv["acceleration_m_s2"]
        th = _format_number_clean(float(cv["theta_deg"]), 3)
        extra = ""
        if cv.get("v_bottom_m_s"):
            vb = cv["v_bottom_m_s"]
            ts = cv["t_slide_s"]
            step_idx = 5 if mass_explicit else 3
            extra = (
                f"\n{step_idx}. **Kinematics along incline**: $v = {vb['latex']}\\,\\text{{m/s}}$ ($\\approx {vb['float']}$), $t = {ts['latex']}\\,\\text{{s}}$ ($\\approx {ts['float']}$)"
                if is_en
                else f"\n{step_idx}. **运动学延伸**：底端速度 $v = {vb['latex']}\\,\\text{{m/s}}$（≈ {vb['float']} m/s），下滑时间 $t = {ts['latex']}\\,\\text{{s}}$（≈ {ts['float']} s）"
            )
        if cv.get("uniform_sliding") and cv.get("mu_exact"):
            mu_ex = cv["mu_exact"]
            if mass_explicit and g_par and n_f:
                if is_en:
                    step_md = (
                        f"### Force Equilibrium for Uniform Sliding\n"
                        f"1. **Parallel component**: $G_\\parallel = mg\\sin({th}^\\circ) = {g_par['latex']}\\,\\text{{N}}$ (≈ {g_par['float']} N)\n"
                        f"2. **Normal force**: $N = mg\\cos({th}^\\circ) = {n_f['latex']}\\,\\text{{N}}$ (≈ {n_f['float']} N)\n"
                        f"3. **Constant velocity ($a = 0$)**: $f = \\mu N = G_\\parallel \\Rightarrow \\mu = \\tan({th}^\\circ) = {mu_ex['latex']}$ (≈ {mu_ex['float']})"
                    )
                else:
                    step_md = (
                        f"### 匀速下滑受力平衡推导\n"
                        f"1. **沿斜面向下分力**：$G_\\parallel = mg\\sin({th}^\\circ) = {g_par['latex']}\\,\\text{{N}}$（≈ {g_par['float']} N）\n"
                        f"2. **垂直斜面支持力**：$N = mg\\cos({th}^\\circ) = {n_f['latex']}\\,\\text{{N}}$（≈ {n_f['float']} N）\n"
                        f"3. **匀速平衡（$a = 0$）**：$f = \\mu N = G_\\parallel \\Rightarrow \\mu = \\tan({th}^\\circ) = {mu_ex['latex']}$（≈ {mu_ex['float']}）"
                    )
            else:
                if is_en:
                    step_md = (
                        f"### Force Equilibrium for Uniform Sliding\n"
                        f"1. **Balance along incline ($a = 0$)**: $mg\\sin({th}^\\circ) = \\mu mg\\cos({th}^\\circ)$\n"
                        f"2. **Cancel mass $m$**: $\\mu = \\tan({th}^\\circ) = {mu_ex['latex']}$ (≈ {mu_ex['float']})"
                    )
                else:
                    step_md = (
                        f"### 匀速下滑受力平衡推导\n"
                        f"1. **沿斜面受力平衡（$a = 0$）**：$mg\\sin({th}^\\circ) = \\mu mg\\cos({th}^\\circ)$\n"
                        f"2. **消去质量 $m$**：$\\mu = \\tan({th}^\\circ) = {mu_ex['latex']}$（≈ {mu_ex['float']}）"
                    )
            pitfall_md = (
                "### Classic Physics Traps\n- Uniform velocity means zero net force ($a = 0$), so $mg\\sin\\theta = \\mu mg\\cos\\theta$ and mass $m$ cancels out."
                if is_en
                else "### 物理受力必查易错点\n- 匀速下滑代表合力为 0（$a = 0$），$mg\\sin\\theta = \\mu mg\\cos\\theta$，质量 $m$ 恰好消去，结果仅取决于倾角 $\\theta$。"
            )
            return step_md, pitfall_md
        if not (mass_explicit and g_par and n_f and f_f):
            if is_en:
                step_md = (
                    f"### Force Decomposition & Newton's 2nd Law\n"
                    f"1. **Force balance along incline**: $ma = mg\\sin({th}^\\circ) - \\mu mg\\cos({th}^\\circ)$\n"
                    f"2. **Cancel mass $m$**: $a = g(\\sin {th}^\\circ - \\mu\\cos {th}^\\circ) = {acc['latex']}\\,\\text{{m/s}}^2$ (≈ {acc['float']} m/s²){extra}"
                )
            else:
                step_md = (
                    f"### 正交分解与牛顿第二定律推导\n"
                    f"1. **沿斜面列牛顿第二定律**：$ma = mg\\sin({th}^\\circ) - \\mu mg\\cos({th}^\\circ)$\n"
                    f"2. **消去质量 $m$ 求加速度**：$$a = g(\\sin {th}^\\circ - \\mu\\cos {th}^\\circ) = {acc['latex']}\\,\\text{{m/s}}^2 \\approx {acc['float']}\\,\\text{{m/s}}^2$${extra}"
                )
            pitfall_md = (
                "### Classic Physics Traps\n"
                "- Never swap $\\sin\\theta$ and $\\cos\\theta$: as $\\theta \\to 0$, parallel force must vanish ($\\sin 0 = 0$).\n"
                "- Free-sliding acceleration is independent of mass $m$ because $m$ cancels from every force term."
                if is_en
                else "### 物理受力必查易错点\n"
                "- **极限检验正余弦**：令倾角 $\\theta \\to 0^\\circ$，下滑分力应趋近 0，因此下滑分力必含 $\\sin\\theta$、支持力必含 $\\cos\\theta$。\n"
                "- **质量无关性**：重力与摩擦力均与质量 $m$ 成正比，方程两边消去 $m$ 后加速度仅由 $g, \\theta, \\mu$ 决定。"
            )
            return step_md, pitfall_md
        if is_en:
            step_md = (
                f"### Force Decomposition & Newton's 2nd Law\n"
                f"1. **Parallel to incline**: $G_\\parallel = mg\\sin({th}^\\circ) = {g_par['latex']}\\,\\text{{N}}$ (≈ {g_par['float']} N)\n"
                f"2. **Perpendicular (Normal)**: $N = mg\\cos({th}^\\circ) = {n_f['latex']}\\,\\text{{N}}$ (≈ {n_f['float']} N)\n"
                f"3. **Friction**: $f = \\mu N = {f_f['latex']}\\,\\text{{N}}$ (≈ {f_f['float']} N)\n"
                f"4. **Acceleration**: $a = \\frac{{G_\\parallel - f}}{{m}} = {acc['latex']}\\,\\text{{m/s}}^2$ (≈ {acc['float']} m/s²){extra}"
            )
            pitfall_md = (
                "### Classic Physics Traps\n"
                "- Never swap $\\sin\\theta$ and $\\cos\\theta$: as $\\theta \\to 0$, parallel force must vanish ($\\sin 0 = 0$).\n"
                "- Always check if $G_\\parallel \\le \\mu N$ (static equilibrium means $a = 0$, not negative acceleration)."
            )
        else:
            step_md = (
                f"### 正交分解与牛顿第二定律推导\n"
                f"1. **沿斜面向下分力**：$G_\\parallel = mg\\sin({th}^\\circ) = {g_par['latex']}\\,\\text{{N}}$（≈ {g_par['float']} N）\n"
                f"2. **垂直斜面支持力**：$N = mg\\cos({th}^\\circ) = {n_f['latex']}\\,\\text{{N}}$（≈ {n_f['float']} N）\n"
                f"3. **滑动摩擦力**：$f = \\mu N = {f_f['latex']}\\,\\text{{N}}$（≈ {f_f['float']} N）\n"
                f"4. **加速度求解**：$$a = \\frac{{G_\\parallel - f}}{{m}} = {acc['latex']}\\,\\text{{m/s}}^2 \\approx {acc['float']}\\,\\text{{m/s}}^2$${extra}"
            )
            pitfall_md = (
                "### 物理受力必查易错点\n"
                "- **极限检验正余弦**：令倾角 $\\theta \\to 0^\\circ$，下滑分力应趋近 0，因此下滑分力必含 $\\sin\\theta$、支持力必含 $\\cos\\theta$。\n"
                "- **静摩擦边界**：若算出 $G_\\parallel \\le \\mu N$，物体静止不动，$a = 0$，绝不能得出倒着向上加速的荒谬结果。"
            )
        return step_md, pitfall_md

    if domain == "physics_circuit":
        r_ext = cv["R_ext_ohm"]
        r_tot = cv["R_total_ohm"]
        i_tot = cv["I_total_A"]
        u_ext = cv["U_ext_V"]
        p_out = cv["P_out_W"]
        branches = cv.get("branches") or []
        br_lines = "\n".join(
            f"- **{b['label']}** ({_format_number_clean(b['resistance_ohm'], 2)} Ω): $U = {b['voltage_V']['exact']}\\,\\text{{V}}$, $I = {b['current_A']['exact']}\\,\\text{{A}}$, $P = {b['power_W']['exact']}\\,\\text{{W}}$"
            for b in branches
        )
        if is_en:
            step_md = (
                f"### Equivalent Resistance & Ohm's Law\n"
                f"1. **External resistance**: $R_{{\\text{{ext}}}} = {r_ext['latex']}\\,\\Omega$, Total $R_{{\\text{{total}}}} = {r_tot['latex']}\\,\\Omega$\n"
                f"2. **Main current**: $I = \\frac{{E}}{{R_{{\\text{{total}}}}}} = {i_tot['latex']}\\,\\text{{A}}$\n"
                f"3. **Terminal voltage & output power**: $U_{{\\text{{ext}}}} = {u_ext['latex']}\\,\\text{{V}}$, $P_{{\\text{{out}}}} = {p_out['latex']}\\,\\text{{W}}$\n"
                f"4. **Component breakdown**:\n{br_lines}"
            )
            pitfall_md = (
                "### Circuit Checkpoints\n"
                "- Do not omit internal resistance $r$ when computing total current $I = E / (R_{\\text{ext}} + r)$.\n"
                "- Verify branch currents sum to main current $I$ (KCL)."
            )
        else:
            step_md = (
                f"### 等效电路与闭合电路欧姆定律\n"
                f"1. **外电路等效电阻**：$R_\\text{{外}} = {r_ext['latex']}\\,\\Omega$，总电阻 $R_\\text{{总}} = R_\\text{{外}} + r = {r_tot['latex']}\\,\\Omega$\n"
                f"2. **干路电流**：$I = \\frac{{E}}{{R_\\text{{总}}}} = {i_tot['latex']}\\,\\text{{A}}$\n"
                f"3. **路端电压与输出功率**：$U_\\text{{外}} = I R_\\text{{外}} = {u_ext['latex']}\\,\\text{{V}}$，$P_\\text{{出}} = U_\\text{{外}} I = {p_out['latex']}\\,\\text{{W}}$\n"
                f"4. **各支路分配**：\n{br_lines}"
            )
            pitfall_md = (
                "### 电路易错点核查\n"
                "- **切勿漏算内阻 $r$**：路端电压 $U_\\text{{外}} = E - Ir$，不同于电源电动势 $E$。\n"
                "- **并联反比分配**：并联支路电压相等，支路电流之和必等于干路电流 $I$。"
            )
        return step_md, pitfall_md

    # Chemistry or fallback verified summary
    expr_lines = "\n".join(f"- $${e}$$" for e in facts.expressions)
    step_md = (
        f"### Verified Calculation Steps\n{expr_lines}\n\n{facts.verification_summary}"
        if is_en
        else f"### 精确推导步骤\n{expr_lines}\n\n{facts.verification_summary}"
    )
    pitfall_md = (
        "### Verification Checklist\n- Check units, significant figures, and conservation laws."
        if is_en
        else "### 核验自查清单\n- 检查单位换算（如 mL→L）、化学计量比与守恒关系是否闭合。"
    )
    return step_md, pitfall_md


def _source_context_intro_md(req: CustomLectureRequest) -> str:
    is_en = req.language == "en"
    q_clean = _strip_cot_and_internal_ids(req.question_text.strip())
    img_clean = _strip_cot_and_internal_ids(req.image_description.strip())
    pdf_clean = _strip_cot_and_internal_ids(
        req.pdf_context.excerpt_text.strip() if req.pdf_context else ""
    )
    lines: list[str] = []
    if req.source_kind == "photo_problem":
        lines.append("**Scanned Problem Framing**" if is_en else "**拍题题干与条件提取**")
    elif req.source_kind == "wrong_question":
        lines.append("**Mistake Diagnosis Target**" if is_en else "**错题原题与失分定位**")
    elif req.source_kind == "pdf_excerpt":
        page = req.pdf_context.page_number if req.pdf_context and req.pdf_context.page_number else 1
        lines.append(
            f"**Anchored Textbook Excerpt (p.{page})**"
            if is_en
            else f"**原书选段锚定（第 {page} 页）**"
        )
    else:
        lines.append("**Core Question**" if is_en else "**核心提问拆解**")

    if q_clean:
        lines.append(q_clean)
    if img_clean:
        lines.append(f"\n> Image details: {img_clean}" if is_en else f"\n> 题图信息：{img_clean}")
    if pdf_clean and pdf_clean != q_clean:
        truncated_pdf = _truncate_preserving_math(pdf_clean, 280)
        lines.append(
            f"\n> Source excerpt: {truncated_pdf}" if is_en else f"\n> 原文摘录：{truncated_pdf}"
        )
    return "\n".join(lines)


def _preview_chart(chart: MicroChartBlock, pending: PendingQuickChecks) -> MicroChartBlock:
    """Preserve the plot and givens, deferring annotations that solve the exercise."""
    spec = chart.normalized_spec
    if isinstance(spec, FunctionMicroElementSpec):
        shade = spec.shaded_area
        if shade:
            shade = shade.model_copy(update={"label": pending.visible(shade.label)})
        spec = spec.model_copy(
            update={
                "annotations": [
                    a
                    for a in spec.annotations
                    if not pending.discloses(a.text) and not pending.discloses(str(a.y))
                ],
                "process_steps": [
                    step for step in spec.process_steps if not pending.discloses(step.description)
                ],
                "shaded_area": shade,
            }
        )
    elif isinstance(spec, FormulaAnatomyCardSpec):
        spec = spec.model_copy(
            update={
                "intuition_one_liner_zh": pending.visible(spec.intuition_one_liner_zh),
                "hero_formula_latex": pending.visible(spec.hero_formula_latex),
                "symbol_breakdowns": [
                    item.model_copy(update={"explanation_zh": pending.visible(item.explanation_zh)})
                    for item in spec.symbol_breakdowns
                    if not pending.discloses(item.symbol_latex)
                ],
            }
        )
    elif isinstance(spec, KpiComparisonBarSpec):
        spec = spec.model_copy(
            update={
                "subtitle_zh": pending.visible(spec.subtitle_zh),
                "callout": None
                if spec.callout and pending.discloses(spec.callout.value)
                else spec.callout,
            }
        )
    elif isinstance(spec, VectorForceDiagramSpec):
        spec = spec.model_copy(
            update={
                "vectors": [
                    v.model_copy(update={"label": pending.visible(v.label)}) for v in spec.vectors
                ]
            }
        )
    return chart.model_copy(
        update={"normalized_spec": spec, "subtitle_zh": pending.visible(chart.subtitle_zh)}
    )


def _preview_step(
    frame: WhiteboardLessonFrame, pending: PendingQuickChecks, language: CustomLectureLanguage
) -> WhiteboardLessonFrame:
    keypoint = pending.visible(frame.keypoint_zh) or ("Check" if language == "en" else "核对")
    blocks: list[WhiteboardBlock] = []
    for block in frame.blocks:
        if isinstance(block, ConceptHeadingBlock):
            block = block.model_copy(
                update={"title": keypoint, "subtitle": pending.visible(block.subtitle)}
            )
        elif isinstance(block, BoardMarkdownBlock):
            text = pending.visible(block.markdown)
            if not text and block.id.endswith("_verified_fact_note"):
                continue
            block = block.model_copy(update={"markdown": text or keypoint})
        elif isinstance(block, MicroChartBlock):
            block = _preview_chart(block, pending)
        elif isinstance(block, QuickCheckAnchorBlock):
            continue
        blocks.append(block)
    narration = frame.narration
    if any(
        pending.discloses(s)
        for s in (
            narration.spoken_narration_zh,
            narration.subtitle_zh,
            *(c.text for c in narration.captions),
        )
    ):
        # A stale audio URL or timed cue would still read out the removed result.
        narration = _build_narration(
            pending.visible(narration.subtitle_zh) or keypoint,
            frame_id=frame.frame_id,
            block_id=f"{frame.frame_id}_board",
            raw_duration_ms=narration.duration_ms,
            lang=language,
        )
    return frame.model_copy(
        update={
            "keypoint_zh": keypoint,
            "blocks": blocks,
            "narration": narration,
            "quick_check": None,
        }
    )


_LIMIT_BOUNDARY = re.compile(
    r"\\(?:begin|end)\{[^{}]+\}|\\[{},;]|[{}]|\\\\|(?:&\s*)?[=＝≈，,;；]"
    r"|\\(?:stackrel|overset|underset|sim|approx|equiv|xrightarrow|Rightarrow|longrightarrow|rightarrow|to)\b"
    r"|\\text(?=\s*\{(?:答案|解得|所以|结果|answer|result))"
)


def _limit_check_stem(formula: str) -> str:
    """Keep operations around a limit but stop at the first worked relation."""
    width = 1 if formula.startswith("$") and not formula.startswith("$$") else 2
    body = formula[width:-width].strip()
    body = re.sub(
        r"^\\begin\{(?:aligned|align\*?|gathered|equation\*?)\}|\\end\{(?:aligned|align\*?|gathered|equation\*?)\}$",
        "",
        body,
    ).strip()
    if body.startswith(r"\boxed{"):
        box = read_group(body, len(r"\boxed"))
        if box and r"\lim" in box[0] and "=" in box[0]:
            body = box[0]

    # The arrow in x\to0, conditions in subscripts and cases inside
    # the operand are not steps of the worked solution.
    start = depth = 0
    for token in _LIMIT_BOUNDARY.finditer(body):
        if token[0].startswith(("{", r"\begin")):
            depth += 1
        elif token[0].startswith(("}", r"\end")):
            depth -= 1
        elif not depth and token[0] not in (r"\{", r"\}", r"\,", r"\;"):
            if r"\lim" in body[start : token.start()]:
                body = body[: token.start()]
                break
            if token[0] != r"\text":
                start = token.end()
    stem = re.sub(r"^(?:(?:\\text\{[^{}]*\}|\\q?quad)\s*)+", "", body[start:].strip())
    stem = re.sub(r"(?:\\(?:q?quad|[,;! ])\s*)+$", "", stem)
    if not re.search(r"\\lim(?![a-zA-Z])", stem) or has_incomplete_board_math("$" + stem + "$"):
        return ""
    return stem


def _protect_custom_checks(
    frames: list[WhiteboardLessonFrame],
    facts: VerifiedFactSheet,
    language: CustomLectureLanguage,
    pace_mode: CustomLecturePaceMode,
) -> tuple[list[WhiteboardLessonFrame], PendingQuickChecks]:
    """Expose the question, never a worked board or audio, before a custom check."""
    is_en = language == "en"
    candidates = {i: check for i, f in enumerate(frames) if (check := f.quick_check)}
    slots = list(candidates)
    pause = None
    if pace_mode == "socratic" and slots:
        # Keep the director's inflection and closing exercise on their original
        # boards. If every frame is marked, give the opening example room first.
        # Grading an early check exposes its key. Keep equivalent answers
        # (including a repeated definite integral) for the closing check only.
        closing = PendingQuickChecks([candidates[slots[-1]]])
        early = [
            i
            for i in slots[:-1]
            if not any(
                closing.discloses(key)
                for key in (
                    candidates[i].expected_answer_canonical,
                    *candidates[i].accepted_variants,
                )
            )
        ]
        pause_pattern = re.compile(r"微停顿|拐点|micro[- ]?pause", re.I)
        pause = next(
            (i for i in early if pause_pattern.search(frames[i].keypoint_zh)),
            next((i for i in early if i > 0), early[0] if early else None),
        )
        # A non-blocking inflection frame remains a pause, even if its
        # redundant quiz was removed. Otherwise label the sole active check.
        keep = {slots[-1]}
        if pause is not None:
            keep.add(pause)
        elif not any(pause_pattern.search(f.keypoint_zh) for f in frames[:-1]):
            pause = slots[-1]
    elif pace_mode == "standard":
        keep = {len(frames) - 1}
    else:
        keep = set()
    checks = {i: check for i, check in candidates.items() if i in keep}
    pending = initial = PendingQuickChecks(list(checks.values()))
    protected = []
    for index, frame in enumerate(frames):
        qc = checks.get(index)
        if qc is None:
            protected.append(_preview_step(frame, pending, language))
            continue
        board = "\n\n".join(
            b.markdown
            for b in frame.blocks
            if b.kind == "board_markdown" and b.id == qc.anchor_block_id
        )
        question = pending.visible(qc.question_zh)
        # Older directors put the exercise on the board, then ask only "this limit?".
        # Keep the entire left operand, never the steps to the right of a relation.
        refers_to_limit = re.search(r"极限|\blimit\b", question, re.I) or (
            facts.computed_values.get("kind") == "power_limit"
            and re.search(
                r"原式(?:的值|等于|是|为)|\boriginal (?:expression|quotient)\b", question, re.I
            )
        )
        if r"\lim" not in question and refers_to_limit:
            stem = ""
            for formula in _MATH_SEGMENT_STRIP_RE.findall(board):
                if r"\lim" not in formula:
                    continue
                stem = _limit_check_stem(formula)
                if pending.discloses(stem):
                    stem = ""
                break
            if (
                not stem
                and facts.computed_values.get("kind") == "power_limit"
                and facts.expressions
            ):
                stem = facts.expressions[0]
            if stem:
                question = "$" + stem + "$\n" + question
        label = (
            ("Pause and try" if is_en else "拐点微停顿")
            if index == pause
            else ("Quick check" if is_en else "10 秒快检")
        )
        # Grading unlocks this check only. The review (including a board
        # reused as the solution) must still withhold later answers.
        later = PendingQuickChecks([q for i, q in checks.items() if i > index])
        solution = later.visible(qc.solution_markdown or board) or qc.expected_answer_canonical
        check = qc.model_copy(
            update={
                "question_zh": question,
                "solution_markdown": solution,
                "praise_zh": later.visible(qc.praise_zh),
                "gentle_nudge_zh": pending.visible(qc.gentle_nudge_zh),
            }
        )
        blocks: list[WhiteboardBlock] = [
            BoardMarkdownBlock(id=qc.anchor_block_id, markdown=question),
            QuickCheckAnchorBlock(
                id=f"{frame.frame_id}_qc_anchor", check_id=qc.check_id, prompt=question
            ),
        ]
        narration = _build_narration(
            question,
            frame_id=frame.frame_id,
            block_id=qc.anchor_block_id,
            raw_duration_ms=10_000,
            lang=language,
        )
        protected.append(
            frame.model_copy(
                update={
                    "blocks": blocks,
                    "narration": narration,
                    "keypoint_zh": label,
                    "lesson_phase": "p3_l0_demo"
                    if index == len(frames) - 1
                    else frame.lesson_phase,
                    "quick_check": check,
                }
            )
        )
        pending = later
    return protected, initial


def _compile_deterministic_custom_deck(
    req: CustomLectureRequest,
    facts: VerifiedFactSheet,
    *,
    degraded: bool,
    degraded_reason: str | None,
    reasoning_effort_applied: str,
) -> CustomLectureResponse:
    """Compile a deterministic, 0-crash, SymPy-grounded CustomLectureResponse (3 / 4 / 5 frames)."""
    is_en = req.language == "en"
    is_chem = facts.solver_domain == "chemistry_stoichiometry" or "chem" in req.subject_hint.lower()
    norm_fn = normalize_chem_board_text if is_chem else _normalize_board_katex

    title = _derive_lecture_title(req, facts)
    digest_seed = f"{req.source_kind}|{req.pace_mode}|{req.language}|{_combine_input_text(req)}"
    short_hash = hashlib.sha256(digest_seed.encode("utf-8")).hexdigest()[:12]
    path_id = f"custom:{req.source_kind}"
    kp_id = f"custom:{req.source_kind}:{short_hash}"
    deck_id = f"deck:custom:{short_hash}"

    citation = None
    if req.pdf_context and (req.pdf_context.material_id or req.pdf_context.page_number):
        pg = req.pdf_context.page_number or 1
        citation = CitationAnchor(
            label=req.pdf_context.title or (f"p.{pg}" if is_en else f"原书第 {pg} 页"),
            material_id=req.pdf_context.material_id,
            page=pg,
        )

    intro_md = norm_fn(_source_context_intro_md(req))
    step_md, pitfall_md = _format_verified_derivation_markdown(
        facts, req.language, defer_limit_value=req.pace_mode != "fast_45s"
    )
    step_md = norm_fn(step_md)
    pitfall_md = norm_fn(pitfall_md)

    final_ans = str(facts.computed_values.get("final_answer") or "").strip()
    conclusion_md = norm_fn(
        (
            f"### Final Takeaway & Transfer Rule\n"
            f"- **Verified Conclusion**: {final_ans or facts.verification_summary}\n"
            f"- **Method Pattern**: Extract conditions → set up governing relation → verify boundary/units."
            if is_en
            else f"### 结论定格与迁移口诀\n"
            f"- **精确结论**：{final_ans or facts.verification_summary}\n"
            f"- **通法口诀**：先提取条件与模型，再列核心方程精确求解，最后用边界或反向代入验算。"
        )
    )

    sympy_chart = (
        None
        if req.data_saver_mode
        else _build_sympy_micro_chart(facts, req.language, frame_id="cf2")
    )
    frames: list[WhiteboardLessonFrame] = []

    if req.pace_mode == "fast_45s":
        # Strictly 3 crisp frames (~15s each = 45s)
        frame_specs: list[
            tuple[
                str, LessonPhaseLiteral, str, str, str, bool, Literal["none", "inflection", "final"]
            ]
        ] = [
            (
                "cf1",
                "p1_hook",
                "破题与条件锁定" if not is_en else "Problem Framing",
                intro_md,
                (
                    f"45 秒速通第一幕：先把题干关键条件和目标锁死。{facts.verification_summary}"
                    if not is_en
                    else f"45-second express frame 1: Lock onto the given conditions and target. {facts.verification_summary}"
                ),
                False,
                "none",
            ),
            (
                "cf2",
                "p2_build",
                "核心一步推导" if not is_en else "Core Verified Step",
                step_md,
                (
                    "第二幕直击核心算式：严格按公式代入求解，结果已经过符号引擎逐项核验。"
                    if not is_en
                    else "Frame 2 hits the core derivation directly with exact symbolic verification."
                ),
                True,
                "none",
            ),
            (
                "cf3",
                "p3_l0_demo",
                "结论与避坑速记" if not is_en else "Takeaway & Pitfall",
                f"{conclusion_md}\n\n{pitfall_md}",
                (
                    f"最后一幕收尾定格：{final_ans or '记住条件与结论的对应关系'}，考场遇到同构题直接套用。"
                    if not is_en
                    else f"Final takeaway: {final_ans or 'Keep the governing conditions and pitfalls in mind'}."
                ),
                False,
                "none",
            ),
        ]
    elif req.pace_mode == "standard":
        # 4 complete derivation frames
        frame_specs = [
            (
                "cf1",
                "p1_hook",
                "题意拆解与模型识别" if not is_en else "Problem & Model Identification",
                intro_md,
                (
                    "我们先看题干给出了哪些已知量、要求解什么目标，明确背后的核心模型。"
                    if not is_en
                    else "Let us first extract the givens, identify the target unknown, and select the governing model."
                ),
                False,
                "none",
            ),
            (
                "cf2",
                "p2_build",
                "主干公式与精确求解" if not is_en else "Core Equations & Exact Solving",
                step_md,
                (
                    f"这一步进入主干推导。{facts.verification_summary}"
                    if not is_en
                    else f"Now we carry out the main derivation. {facts.verification_summary}"
                ),
                True,
                "none",
            ),
            (
                "cf3",
                "p2_build",
                "易错点辨析与验算" if not is_en else "Pitfalls & Sanity Verification",
                pitfall_md,
                (
                    "拿到答案别急着收笔，我们用反向代入或极限特例核查最容易丢分的坑点。"
                    if not is_en
                    else "Before finishing, let us check the highest-frequency traps and verify boundary behavior."
                ),
                False,
                "none",
            ),
            (
                "cf4",
                "p3_l0_demo",
                "方法总结与同构迁移" if not is_en else "Synthesis & Transfer",
                conclusion_md,
                (
                    f"最后用一句话把整道题装进口袋：{final_ans or '紧扣条件、模型、验算三步闭环'}。"
                    if not is_en
                    else f"To wrap up: {final_ans or 'Follow the model-solve-verify loop on isomorphic variants'}."
                ),
                False,
                "final",
            ),
        ]
    else:
        # socratic: 5 frames with inflection micro-pauses and 2 x 10s quick checks
        pause_md = norm_fn(
            (
                "### Inflection Micro-Pause (Think 10 Seconds)\n"
                "- Before revealing the full algebraic substitution, ask yourself: **which governing law connects the givens to the target?**\n"
                "- Check the intermediate expression below once you have a mental hypothesis."
                if is_en
                else "### 拐点微停顿（先想 10 秒再继续）\n"
                "- 先别急着看最终答案：想一想**哪一条核心关系能把已知条件和所求目标桥接起来？**\n"
                "- 先在心里写出关键中间量，再用下方 10 秒快检验证直觉。"
            )
        )
        frame_specs = [
            (
                "cf1",
                "p1_hook",
                "苏格拉底破题发问" if not is_en else "Socratic Problem Framing",
                intro_md,
                (
                    "先停两秒观察题干：如果让你给这道题找一个突破口，你会先抓住哪一个条件？"
                    if not is_en
                    else "Pause for a moment: which condition in the stem gives you the cleanest entry point?"
                ),
                False,
                "none",
            ),
            (
                "cf2",
                "p2_build",
                "关键拐点 · 微停顿思考" if not is_en else "Inflection Point · Micro-Pause",
                pause_md,
                (
                    "这里就是整道题的第一个分水岭。请暂停 10 秒，先自己动手试算中间关键量，再核对。"
                    if not is_en
                    else "Here is the first turning point. Take 10 seconds to compute the key intermediate quantity yourself."
                ),
                False,
                "inflection",
            ),
            (
                "cf3",
                "p2_build",
                "精确推导与图像核验" if not is_en else "Exact Derivation & Visual Check",
                step_md,
                (
                    f"揭晓核心推导步骤并对照核验数据：{facts.verification_summary}"
                    if not is_en
                    else f"Now let us walk through the exact verified derivation. {facts.verification_summary}"
                ),
                True,
                "none",
            ),
            (
                "cf4",
                "p2_build",
                "反例辨析与 10 秒快检" if not is_en else "Trap Check & 10s Checkpoint",
                pitfall_md,
                (
                    "最容易踩雷的地方在这里。完成下面这步 10 秒小测，确认你已经彻底跨过这个坑。"
                    if not is_en
                    else "Here is the classic trap. Complete the 10-second checkpoint to confirm mastery."
                ),
                False,
                "final",
            ),
            (
                "cf5",
                "p3_l0_demo",
                "迁移收束与变式预告" if not is_en else "Closure & Isomorphic Transfer",
                conclusion_md,
                (
                    f"做得好！整道题的关键结论是 {final_ans or '由底层机制一步步推得'}，接下来可以直接收编错题或刷同构变式。"
                    if not is_en
                    else f"Well done! Key result: {final_ans or 'grounded in first principles'}. You are ready for an isomorphic variant."
                ),
                False,
                "none",
            ),
        ]

    cv = facts.computed_values
    if facts.sympy_verified and cv.get("kind") == "power_limit":
        p, n = cv["numerator_order"], cv["denominator_power"]
        intro = "What survives?" if is_en else "代入后为什么还不能算？"
        middle = "Compare leading terms" if is_en else "把分子的首项写清楚"
        end = "Check the coefficient" if is_en else "用次数和系数验算"
        first_cue = (
            "Direct substitution gives zero over zero. Which term survives in the numerator?"
            if is_en
            else "代入零得到零比零。先不求商，看看分子最先留下的是哪一项？"
        )
        if cv["integral"]:
            cue = (
                "Integrate the leading term. Divide its coefficient by the new power."
                if is_en
                else "先积首项。次数增加一，原来的系数还要除以新的次数。"
            )
        else:
            cue = (
                "Combine the terms before keeping the first nonzero power."
                if is_en
                else "先合并同次项，把抵消后的第一个非零项留下。"
            )
        if p == n:
            check = (
                "The powers match. Read off the coefficient."
                if is_en
                else "分子、分母同阶，约去同次幂后看系数。"
            )
        else:
            check = (
                f"The remaining factor $x^{{{p - n}}}$ tends to zero."
                if is_en
                else f"约分后还剩因子 $x^{{{p - n}}}$，它趋于零。"
            )
        last = rf"$$\frac{{{cv['numerator_term_latex']}}}{{x^{{{n}}}}} \to {cv['value_latex']}$$"
        if facts.expressions:
            intro_md = "$$" + facts.expressions[0] + "$$"
        frame_specs[0] = ("cf1", "p1_hook", intro, intro_md, first_cue, False, "none")
        step = 2 if req.pace_mode == "socratic" else 1
        frame_specs[step] = (f"cf{step + 1}", "p2_build", middle, step_md, cue, True, "none")
        # Standard mode already devoted the third board to the pitfall.
        # Let the learner finish the quotient and reveal its value on request.
        final_check = req.pace_mode == "standard"
        if final_check:
            last = (
                rf"$$\frac{{{cv['numerator_term_latex']}+o(x^{{{p}}})}}"
                rf"{{x^{{{n}}}}} \to {cv['value_latex']}$$"
            )
        frame_specs[-1] = (
            f"cf{len(frame_specs)}",
            "p3_l0_demo",
            end,
            f"{check}\n\n{last}" if final_check else f"{check}\n\n{last}\n\n{pitfall_md}",
            check,
            False,
            "final" if final_check else "none",
        )

    for idx, (fid, phase, kp_title, md_body, spoken_txt, attach_chart, qc_role) in enumerate(
        frame_specs, start=1
    ):
        board_id = f"{fid}_board"
        blocks: list[WhiteboardBlock] = [
            ConceptHeadingBlock(
                id=f"{fid}_head",
                title=_clean_student_heading(kp_title),
                subtitle="" if idx > 1 else title,
                citation=citation if idx == 1 else None,
            ),
            BoardMarkdownBlock(
                id=board_id,
                markdown=md_body,
                tone="pitfall"
                if "易错" in kp_title or "Pitfall" in kp_title or "Trap" in kp_title
                else "neutral",
            ),
        ]
        if attach_chart and sympy_chart is not None:
            blocks.append(sympy_chart.model_copy(update={"id": f"{fid}_sympy_chart"}))

        qc_spec: WhiteboardQuickCheckSpec | None = None
        if qc_role != "none":
            qc_spec = _build_quick_check_from_facts(
                facts,
                kc_id=kp_id,
                frame_id=fid,
                board_id=board_id,
                language=req.language,
                step_role=qc_role,
            )
            if qc_spec is not None:
                blocks.append(
                    QuickCheckAnchorBlock(
                        id=f"{fid}_qc_anchor",
                        check_id=qc_spec.check_id,
                        prompt=qc_spec.question_zh,
                    )
                )

        target_ms = (
            14_500
            if req.pace_mode == "fast_45s"
            else (18_000 if req.pace_mode == "standard" else 20_000)
        )
        if req.data_saver_mode:
            target_ms = min(target_ms, 12_000)
        narration = _build_narration(
            spoken_txt,
            frame_id=fid,
            block_id=board_id,
            raw_duration_ms=target_ms,
            lang=req.language,
            is_chem=is_chem,
        )
        frames.append(
            WhiteboardLessonFrame(
                frame_id=fid,
                frame_index=idx,
                lesson_phase=phase,
                keypoint_zh=_clean_student_heading(kp_title),
                blocks=blocks,
                narration=narration,
                quick_check=qc_spec,
            )
        )

    frames, pending = _protect_custom_checks(frames, facts, req.language, req.pace_mode)
    total_ms = sum(f.narration.duration_ms for f in frames)
    estimated_minutes = (
        0.8 if req.pace_mode == "fast_45s" else max(1.0, round(total_ms / 60000.0, 1))
    )
    pdf_anchor = _build_pdf_anchor(req, frames)
    closure_seed = _build_closure_seed(req, facts, title)
    suggested_qs = (
        [
            "Why does this governing equation apply here?",
            "What happens if we change one numerical parameter?",
            "Give me an isomorphic practice variant.",
        ]
        if is_en
        else [
            "这一步为什么可以直接套用这个核心公式？",
            "如果题目里的条件变一下，结论会怎么变？",
            "给我出一道同构变式题巩固一下。",
        ]
    )

    return CustomLectureResponse(
        schema_version=1,
        deck_id=deck_id,
        path_id=path_id,
        kp_id=kp_id,
        topic_id=None,
        subject_id=req.subject_hint or None,
        source_mode="offline_compiled",
        total_frames=len(frames),
        frames=frames,
        estimated_minutes=estimated_minutes,
        persistent_visual=_preview_chart(sympy_chart, pending) if sympy_chart else None,
        pinned_lab=None,
        feynman_intuition_zh=pending.visible(facts.verification_summary) or pending.visible(title),
        suggested_questions_zh=suggested_qs,
        custom_meta=CustomLectureMeta(
            source_kind=req.source_kind,
            pace_mode=req.pace_mode,
            language=req.language,
            data_saver_mode=req.data_saver_mode,
            reasoning_effort_applied=reasoning_effort_applied,
            degraded=degraded,
            degraded_reason=degraded_reason,
            verified_facts=facts,
            pdf_anchor=pdf_anchor,
            closure_seed=closure_seed,
        ),
    )


def _build_director_prompts(
    req: CustomLectureRequest,
    facts: VerifiedFactSheet,
) -> tuple[str, str]:
    min_f, default_f, max_f = _PACE_FRAME_BOUNDS[req.pace_mode]
    is_en = req.language == "en"
    lang_directive = (
        "Strictly write ALL student-facing fields in clear academic English."
        if is_en
        else "严格使用自然流畅的简体中文编写全部板书、标题、口播与小测，严禁退化为英文长文；禁止裸露任何内部 ID、枚举值或思维链标签。"
    )
    pace_guide = {
        "fast_45s": (
            f"Exactly {default_f} frames (fast 45-second express walkthrough: framing -> core verified step -> final takeaway). Set quick_check to null in every frame."
            if is_en
            else f"严格输出 {default_f} 幕（45 秒速通：破题锁条件 → 核心一步推导 → 结论与避坑速记），每幕精炼直击重点，quick_check 均为 null。"
        ),
        "standard": (
            f"{min_f}-{max_f} frames (default {default_f}): full derivation covering framing, main steps, pitfall verification, and synthesis. "
            "Use quick_check on the final frame only, for optional transfer. In every earlier frame "
            "set quick_check to null and give the full worked step in both board and narration."
            if is_en
            else f"输出 {min_f}–{max_f} 幕（推荐 {default_f} 幕）：完整推导，涵盖破题建模、主干推导、易错验算与总结迁移。"
            "仅最后一幕可设一道迁移快检。此前各幕的 quick_check 必须为 null，板书和口播都要保留完整推导。"
        ),
        "socratic": (
            f"{min_f}-{max_f} frames (default {default_f}): include an inflection micro-pause frame and one or two 10-second quick_check anchors."
            if is_en
            else f"输出 {min_f}–{max_f} 幕（推荐 {default_f} 幕）：包含至少 1 处拐点微停顿引导与 1–2 个 10 秒 quick_check 小测锚点。"
        ),
    }[req.pace_mode]

    facts_json = facts.model_dump_json(exclude={"sandbox_mode", "elapsed_ms"})
    sys_prompt = (
        f"You are Lucern's master STEM whiteboard lecture director. {lang_directive}\n"
        f"Pace requirement: {pace_guide}\n"
        "Output ONLY valid JSON (double-escape LaTeX backslashes like \\\\frac, \\\\sin) with schema:\n"
        '{"title": "clean concise title", "feynman_intuition": "one-sentence intuition", '
        '"suggested_questions": ["q1", "q2"], "frames": ['
        '{"frame_index": 1, "lesson_phase": "p1_hook|p2_build|p3_l0_demo", '
        '"keypoint": "concise frame title", "board_markdown": "clear step markdown with $...$/$$...$$", '
        '"spoken_narration": "natural teacher voiceover", '
        '"quick_check": null | {"question": "...", "expected_answer": "...", "worked_solution": "...", "praise": "...", "nudge": "..."}}'
        "]}\n"
        "Each quick_check.question must include its entire exercise, including the unsolved expression. "
        "Keep its board_markdown, keypoint, spoken_narration and nudge free of solution steps and answers. "
        "Reserve the worked derivation for quick_check.worked_solution. Ask for a new step or transfer, "
        "not an answer already shown on the previous frame.\n"
        "CRITICAL GROUNDING RULE: Whenever verified_facts.sympy_verified is true, ALL numerical values, "
        "derivatives, roots, coordinates, forces, currents, and final answers MUST match verified_facts EXACTLY. "
        "Never alter or hallucinate numbers. When sympy_verified is false, NEVER claim symbolic calculation verification."
    )
    if facts.computed_values.get("kind") == "power_limit":
        sys_prompt += (
            "\nUse one derivation. Check the form again after differentiating. "
            "For L’Hôpital, verify differentiability and a nonzero denominator derivative in a punctured "
            "neighbourhood. Establish the derivative-ratio limit before concluding. Write the integrand and differential. "
            "Respect derivative_zero_over_zero. Compare the actual powers. For an integral "
            "of a leading term a*t^m over [0,x] divided by x^n, the exponent is m+1-n. "
            "Do not extend to unrequested cases. Use the last frame to check this example."
            if is_en
            else "\n只讲一条推导路线。若用洛必达，先验条件，求导后重新代入验型。"
            "洛必达的条件包括去心邻域内分子与分母可导且分母的导数不为零，写出分母导数并说明它在哪里非零。"
            "写积分时给全被积函数与微分。derivative_zero_over_zero 为真表示求导一次后仍是 0/0 型，先求导数比的极限再回推。"
            "用题中的实际次数和系数验算。若被积函数首项为 a·t^m，积分后除以 x^n 的幂次是 m+1-n。"
            "末幕用原题反查一个具体易错点，省去题目未要求的分段推广。"
        )
    user_prompt = (
        f"Source type: {req.source_kind}\n"
        f"Subject hint: {req.subject_hint or 'STEM'}\n"
        f"Question / Stem:\n{req.question_text or '(see excerpt/image)'}\n"
        + (f"\nImage description:\n{req.image_description}\n" if req.image_description else "")
        + (
            f"\nPDF excerpt (page {req.pdf_context.page_number or 1}):\n{req.pdf_context.excerpt_text}\n"
            if req.pdf_context and req.pdf_context.excerpt_text
            else ""
        )
        + f"\nREAD-ONLY GROUNDED FACT SHEET (Stage 1 SymPy):\n{facts_json}\n"
    )
    return sys_prompt, user_prompt


_DIRECTOR_ECHO = re.compile(
    r"^[ \t>*#-]*(?:"
    r"(?:\[(?:system|developer|user)\]|(?:system|developer|user|系统(?:指令|提示词)?|用户)[ \t]*[:：]).*"
    r"|(?:先别出题|只(?:检查|核对)这一步)(?:[，,].*)?"
    r"|(?:请|你能|能不能)?再?(?:(?:讲|解释)(?:一下|一遍)|给(?:我)?(?:一)?个提示)[吗呗吧]?"
    r"|(?:can you explain (?:this|that) again|just give me a hint)"
    r")[.。！？?! \t\r]*$",
    re.I | re.M,
)


def _director_text(value: object) -> str:
    """Keep authored content separate from request echoes and placeholder markup."""
    if not isinstance(value, str):
        return ""
    text = restore_decoded_commands(value)
    # Truncated reasoning must end at this JSON field, not in a later frame.
    text = re.split(
        r"<(?:think|thought|reasoning|analysis)\b[^>]*>",
        _THINK_TAG_RE.sub("", text),
        maxsplit=1,
        flags=re.I,
    )[0]
    text = _strip_cot_and_internal_ids(_DIRECTOR_ECHO.sub("", text))
    visible = re.sub(r"</?(?:details|summary|br)\b[^>]*>|&nbsp;", "", text, flags=re.I)
    return "" if re.fullmatch(r"[\s#>*_~\x60-]*", visible) else text


def _text_fields(item: Mapping, *keys: str) -> bool:
    return all(item.get(k) is None or isinstance(item[k], str) for k in keys)


def _parse_and_validate_llm_lecture(
    raw_output: str,
    req: CustomLectureRequest,
    facts: VerifiedFactSheet,
    *,
    reasoning_effort_applied: str,
) -> CustomLectureResponse | None:
    """Validate LLM director JSON against pace bounds, Iron Law #6, and SymPy fact integrity."""
    from deeptutor.utils.json_parser import parse_json_response

    raw_str = _THINK_TAG_RE.sub("", str(raw_output or "")).strip()
    parsed = parse_json_response(raw_str, fallback=None)
    if not isinstance(parsed, Mapping) and raw_str:
        repaired = re.sub(
            r'(?<!\\)\\(?!["\\/u]|(?:n|r|t)(?![A-Za-z]))',
            r"\\\\",
            raw_str,
        )
        parsed = parse_json_response(repaired, fallback=None)
    if not isinstance(parsed, Mapping):
        return None

    raw_frames = parsed.get("frames")
    min_f, _default_f, max_f = _PACE_FRAME_BOUNDS[req.pace_mode]
    if not isinstance(raw_frames, list) or not (min_f <= len(raw_frames) <= max_f):
        return None

    is_en = req.language == "en"
    is_chem = facts.solver_domain == "chemistry_stoichiometry" or "chem" in req.subject_hint.lower()
    norm_fn = normalize_chem_board_text if is_chem else _normalize_board_katex

    digest_seed = f"{req.source_kind}|{req.pace_mode}|{req.language}|{_combine_input_text(req)}"
    short_hash = hashlib.sha256(digest_seed.encode("utf-8")).hexdigest()[:12]
    path_id = f"custom:{req.source_kind}"
    kp_id = f"custom:{req.source_kind}:{short_hash}"
    deck_id = f"deck:custom:{short_hash}"

    title_raw = norm_fn(_director_text(parsed.get("title")))
    if has_incomplete_board_math(title_raw):
        title_raw = ""
    title = _short_heading(title_raw, 32) or _short_heading(_derive_lecture_title(req, facts), 32)
    if not is_en and _looks_like_degraded_english_prose(title):
        return None

    citation = None
    if req.pdf_context and (req.pdf_context.material_id or req.pdf_context.page_number):
        pg = req.pdf_context.page_number or 1
        citation = CitationAnchor(
            label=req.pdf_context.title or (f"p.{pg}" if is_en else f"原书第 {pg} 页"),
            material_id=req.pdf_context.material_id,
            page=pg,
        )

    sympy_chart = (
        None
        if req.data_saver_mode
        else _build_sympy_micro_chart(facts, req.language, frame_id="cf2")
    )
    built_frames: list[WhiteboardLessonFrame] = []
    combined_student_text: list[str] = []

    def contradicts_limit(text: str) -> bool:
        return lecture_limits.contradicts(
            text, facts.computed_values, facts.expressions[0] if facts.expressions else ""
        )

    def consistent_text(value: object) -> str:
        text = _director_text(value)
        return "" if contradicts_limit(text) else text

    for idx, item in enumerate(raw_frames, start=1):
        if not isinstance(item, Mapping):
            return None
        fid = f"cf{idx}"
        board_id = f"{fid}_board"
        raw_phase = str(item.get("lesson_phase") or "").strip()
        if raw_phase in ("p1_hook", "p2_build", "p3_l0_demo"):
            phase: LessonPhaseLiteral = raw_phase  # type: ignore[assignment]
        elif idx == 1:
            phase = "p1_hook"
        elif idx == len(raw_frames):
            phase = "p3_l0_demo"
        else:
            phase = "p2_build"

        if not _text_fields(
            item, "keypoint", "keypoint_zh", "spoken_narration", "spoken_narration_zh"
        ):
            return None
        kp_raw = _director_text(item.get("keypoint") or item.get("keypoint_zh"))
        md_raw = _director_text(item.get("board_markdown"))
        spoken_raw = (
            _director_text(item.get("spoken_narration") or item.get("spoken_narration_zh"))
            or kp_raw
        )
        if not kp_raw or not md_raw:
            return None

        combined_student_text.extend([kp_raw, md_raw, spoken_raw])

        # Validate before shortening. A clipped heading or an optional ellipsis
        # must not conceal broken source math from the director fallback.
        kp_math, md_math = norm_fn(kp_raw), norm_fn(md_raw)
        if any(has_incomplete_board_math(s) for s in (kp_math, md_math, norm_fn(spoken_raw))):
            return None
        kp_clean = _short_heading(kp_math, 28) or _short_heading(title, 28)
        md_clean = _truncate_preserving_math(md_math, 2400)
        if not kp_clean or not md_clean:
            return None

        blocks: list[WhiteboardBlock] = [
            ConceptHeadingBlock(
                id=f"{fid}_head",
                title=kp_clean,
                subtitle=title if idx == 1 else "",
                citation=citation if idx == 1 else None,
            ),
            BoardMarkdownBlock(id=board_id, markdown=md_clean, tone="neutral"),
        ]
        if idx == 2 and sympy_chart is not None:
            blocks.append(sympy_chart.model_copy(update={"id": f"{fid}_sympy_chart"}))

        qc_spec: WhiteboardQuickCheckSpec | None = None
        raw_qc = item.get("quick_check")
        if isinstance(raw_qc, Mapping) and _text_fields(
            raw_qc, "question", "worked_solution", "nudge", "praise"
        ):
            q_txt, solution, praise, nudge = (
                norm_fn(consistent_text(raw_qc.get(key)))
                for key in ("question", "worked_solution", "praise", "nudge")
            )
            ans_raw = raw_qc.get("expected_answer")
            if isinstance(ans_raw, int) or (isinstance(ans_raw, float) and math.isfinite(ans_raw)):
                ans_raw = str(ans_raw)
            # A single minus sign is a valid key, not a Markdown bullet.
            answer = restore_decoded_commands(ans_raw).strip() if isinstance(ans_raw, str) else ""
            if (
                q_txt
                and answer
                and not contradicts_limit(answer)
                and not any(
                    has_incomplete_board_math(s)
                    for s in (q_txt, solution, praise, nudge, norm_fn(answer))
                )
            ):
                check_id = f"{fid}_qc"
                qc_spec = WhiteboardQuickCheckSpec(
                    check_id=check_id,
                    kc_id=kp_id,
                    question_zh=q_txt,
                    expected_answer_canonical=answer,
                    solution_markdown=_truncate_preserving_math(solution, 2400) or None,
                    praise_zh=praise or ("回答正确！" if not is_en else "Correct!"),
                    gentle_nudge_zh=nudge
                    or (
                        "结合板书关键式再核对一遍。"
                        if not is_en
                        else "Check the board derivation again."
                    ),
                    anchor_frame_id=fid,
                    anchor_block_id=board_id,
                )
                blocks.append(
                    QuickCheckAnchorBlock(
                        id=f"{fid}_qc_anchor", check_id=check_id, prompt=qc_spec.question_zh
                    )
                )

        narration = _build_narration(
            spoken_raw,
            frame_id=fid,
            block_id=board_id,
            raw_duration_ms=14_500 if req.pace_mode == "fast_45s" else None,
            lang=req.language,
            is_chem=is_chem,
        )
        built_frames.append(
            WhiteboardLessonFrame(
                frame_id=fid,
                frame_index=idx,
                lesson_phase=phase,
                keypoint_zh=kp_clean,
                blocks=blocks,
                narration=narration,
                quick_check=qc_spec,
            )
        )

    if any(contradicts_limit(block) for block in [title, *combined_student_text]):
        logger.warning("CustomLecture rejected an inconsistent limit explanation")
        return None

    # Iron Law #6: Reject LLM output that degraded into long English prose on a Chinese prompt
    if not is_en and _looks_like_degraded_english_prose("\n".join(combined_student_text)):
        logger.warning(
            "CustomLecture rejected LLM output: degraded into English prose on zh prompt"
        )
        return None

    # Ensure socratic mode always carries at least one quick_check anchor
    if req.pace_mode == "socratic" and not any(f.quick_check is not None for f in built_frames):
        target_idx = min(len(built_frames) - 1, 2)
        target_frame = built_frames[target_idx]
        board_id = f"{target_frame.frame_id}_board"
        qc_fallback = _build_quick_check_from_facts(
            facts,
            kc_id=kp_id,
            frame_id=target_frame.frame_id,
            board_id=board_id,
            language=req.language,
            step_role="inflection",
        )
        if qc_fallback is not None:
            new_blocks = list(target_frame.blocks) + [
                QuickCheckAnchorBlock(
                    id=f"{target_frame.frame_id}_qc_anchor",
                    check_id=qc_fallback.check_id,
                    prompt=qc_fallback.question_zh,
                )
            ]
            built_frames[target_idx] = target_frame.model_copy(
                update={"blocks": new_blocks, "quick_check": qc_fallback}
            )

    # Guarantee verified SymPy summary is injected on the solution frame if LLM omitted it
    if facts.sympy_verified and facts.verification_summary:
        final_ans = str(facts.computed_values.get("final_answer") or "").strip()
        full_board = "\n".join(
            b.markdown for f in built_frames for b in f.blocks if b.kind == "board_markdown"
        )
        is_limit = facts.computed_values.get("kind") == "power_limit"
        rendered = is_limit and facts.computed_values["value_latex"] in full_board
        if final_ans and final_ans not in full_board and len(built_frames) >= 2 and not rendered:
            note_index = -1 if is_limit else 1
            sol_frame = built_frames[note_index]
            verified_note = BoardMarkdownBlock(
                id=f"{sol_frame.frame_id}_verified_fact_note",
                markdown=norm_fn(
                    f"**SymPy Verified Anchor**: {facts.verification_summary}"
                    if is_en
                    else f"**验算**：{facts.verification_summary}"
                    if is_limit
                    else f"**SymPy 精确核验锚点**：{facts.verification_summary}"
                ),
                tone="neutral",
            )
            built_frames[note_index] = sol_frame.model_copy(
                update={"blocks": [*sol_frame.blocks, verified_note]}
            )

    def optional_text(value: object) -> str:
        text = consistent_text(value)
        return "" if has_incomplete_board_math(norm_fn(text)) else text

    intuition = (
        optional_text(parsed.get("feynman_intuition")) or facts.verification_summary or title
    )
    raw_sq = parsed.get("suggested_questions")
    suggested = (
        [text for q in raw_sq if (text := optional_text(q))][:3] if isinstance(raw_sq, list) else []
    )
    built_frames, pending = _protect_custom_checks(built_frames, facts, req.language, req.pace_mode)
    for frame in built_frames:
        check = frame.quick_check
        if check and (
            not check.question_zh.strip()
            or lecture_limits.contradicts_check(
                check.question_zh,
                check.expected_answer_canonical,
                facts.computed_values,
                facts.expressions[0] if facts.expressions else "",
            )
        ):
            return None
    total_ms = sum(f.narration.duration_ms for f in built_frames)
    estimated_minutes = (
        0.8 if req.pace_mode == "fast_45s" else max(1.0, round(total_ms / 60000.0, 1))
    )
    pdf_anchor = _build_pdf_anchor(req, built_frames)
    closure_seed = _build_closure_seed(req, facts, title)

    return CustomLectureResponse(
        schema_version=1,
        deck_id=deck_id,
        path_id=path_id,
        kp_id=kp_id,
        topic_id=None,
        subject_id=req.subject_hint or None,
        source_mode="cloud_llm_stream",
        total_frames=len(built_frames),
        frames=built_frames,
        estimated_minutes=estimated_minutes,
        persistent_visual=_preview_chart(sympy_chart, pending) if sympy_chart else None,
        pinned_lab=None,
        feynman_intuition_zh=pending.visible(norm_fn(intuition)) or pending.visible(title),
        suggested_questions_zh=[q for q in suggested if not pending.discloses(q)],
        custom_meta=CustomLectureMeta(
            source_kind=req.source_kind,
            pace_mode=req.pace_mode,
            language=req.language,
            data_saver_mode=req.data_saver_mode,
            reasoning_effort_applied=reasoning_effort_applied,
            degraded=False,
            degraded_reason=None,
            verified_facts=facts,
            pdf_anchor=pdf_anchor,
            closure_seed=closure_seed,
        ),
    )


class CustomLectureCompiler:
    """Two-stage SymPy-first universal whiteboard lecture compiler."""

    def __init__(
        self,
        *,
        llm_client_factory: Any = None,
        sandbox_timeout_s: float = _SYMPY_SANDBOX_TIMEOUT_S,
        llm_timeout_s: float = _DEFAULT_LLM_TIMEOUT_S,
    ) -> None:
        self._llm_client_factory = llm_client_factory
        self._sandbox_timeout_s = max(1.0, float(sandbox_timeout_s))
        self._llm_timeout_s = max(3.0, float(llm_timeout_s))

    def _get_client(self) -> Any:
        if self._llm_client_factory is not None:
            return self._llm_client_factory()
        try:
            from deeptutor.services.llm.client import get_llm_client

            return get_llm_client()
        except Exception as exc:  # noqa: BLE001
            logger.warning("CustomLecture failed to acquire LLM client: %s", exc)
            return None

    async def compile_stage1_facts(self, req: CustomLectureRequest) -> VerifiedFactSheet:
        facts, _spec = await compute_verified_fact_sheet(
            req, sandbox_timeout_s=self._sandbox_timeout_s
        )
        return facts

    async def _compile_stage2_from_facts(
        self,
        req: CustomLectureRequest,
        facts: VerifiedFactSheet,
    ) -> CustomLectureResponse:
        client = self._get_client()
        reasoning_effort = _resolve_custom_lecture_reasoning_effort(client)

        if client is None or not _has_configured_llm_credentials(client):
            return _compile_deterministic_custom_deck(
                req,
                facts,
                degraded=True,
                degraded_reason="no_llm_configured",
                reasoning_effort_applied=reasoning_effort,
            )

        sys_prompt, user_prompt = _build_director_prompts(req, facts)
        # Reasoning models (reasoning_effort >= medium) bill hidden reasoning against
        # max_tokens; live DeepSeek-V4.1 runs used up to ~2.3k reasoning tokens, so a
        # 3k cap truncated the JSON deck (empty / cut-off content -> invalid_llm_output).
        max_tokens = 4000 if req.data_saver_mode or req.pace_mode == "fast_45s" else 7000

        try:
            messages = [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ]
            from deeptutor.services.llm.client import LLMClient

            cfg = getattr(client, "config", None)
            if isinstance(client, LLMClient) and hasattr(cfg, "model_copy"):
                # Real LLMClient.complete_messages delegates to factory.complete_with_config,
                # which forbids reasoning_effort in kwargs; clone LLMConfig cleanly instead.
                effective_cfg = cfg.model_copy(update={"reasoning_effort": reasoning_effort})
                call_res = LLMClient(effective_cfg).complete_messages(
                    messages,
                    temperature=0.3,
                    max_tokens=max_tokens,
                )
            elif hasattr(client, "complete_messages"):
                call_res = client.complete_messages(
                    messages,
                    temperature=0.3,
                    max_tokens=max_tokens,
                    reasoning_effort=reasoning_effort,
                )
            elif hasattr(client, "complete"):
                call_res = client.complete(
                    user_prompt,
                    system_prompt=sys_prompt,
                    temperature=0.3,
                    max_tokens=max_tokens,
                    reasoning_effort=reasoning_effort,
                )
            else:
                return _compile_deterministic_custom_deck(
                    req,
                    facts,
                    degraded=True,
                    degraded_reason="no_llm_configured",
                    reasoning_effort_applied=reasoning_effort,
                )

            raw_out = (
                await asyncio.wait_for(call_res, timeout=self._llm_timeout_s)
                if inspect.isawaitable(call_res)
                else call_res
            )
        except Exception as exc:  # noqa: BLE001
            reason = _classify_llm_exception(exc)
            logger.warning(
                "CustomLecture LLM call degraded (%s / %s): %s",
                reason,
                type(exc).__name__,
                exc,
            )
            return _compile_deterministic_custom_deck(
                req,
                facts,
                degraded=True,
                degraded_reason=reason,
                reasoning_effort_applied=reasoning_effort,
            )

        validated = _parse_and_validate_llm_lecture(
            str(raw_out or ""),
            req,
            facts,
            reasoning_effort_applied=reasoning_effort,
        )
        if validated is None:
            return _compile_deterministic_custom_deck(
                req,
                facts,
                degraded=True,
                degraded_reason="invalid_llm_output",
                reasoning_effort_applied=reasoning_effort,
            )
        return validated

    def build_emergency_fallback(
        self,
        req: CustomLectureRequest,
        *,
        reason: str = "compiler_error",
        facts: VerifiedFactSheet | None = None,
    ) -> CustomLectureResponse:
        """Guarantee a zero-500 deterministic lecture response even on unexpected runtime errors."""
        is_en = req.language == "en"
        safe_facts = facts or VerifiedFactSheet(
            sympy_verified=False,
            verification_mode="unverified_error",
            solver_domain="conceptual",
            verification_summary=(
                "Encountered a transient compilation error; showing a safe local lecture outline."
                if is_en
                else "编译过程遇到临时波动，已安全降级为本地精讲骨架。"
            ),
            sandbox_mode="none",
        )
        return _compile_deterministic_custom_deck(
            req,
            safe_facts,
            degraded=True,
            degraded_reason=reason,
            reasoning_effort_applied=MIN_CUSTOM_LECTURE_REASONING_EFFORT,
        )

    async def compile(self, req: CustomLectureRequest) -> CustomLectureResponse:
        """Run full 2-stage compilation (SymPy first -> director LLM or zero-crash fallback)."""
        facts = await self.compile_stage1_facts(req)
        return await self._compile_stage2_from_facts(req, facts)

    async def stream(
        self,
        req: CustomLectureRequest,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Yield SSE events in strict order: ``verified_facts`` -> [``degraded``] -> ``frame_ready`` (1..N) -> ``done``."""
        facts = await self.compile_stage1_facts(req)
        yield {
            "event": "verified_facts",
            "data": facts.model_dump(),
        }

        response = await self._compile_stage2_from_facts(req, facts)
        if response.custom_meta.degraded:
            is_en = req.language == "en"
            yield {
                "event": "degraded",
                "data": {
                    "reason": response.custom_meta.degraded_reason or "llm_error",
                    "preserved_verified_facts": True,
                    "sympy_verified": facts.sympy_verified,
                    "message": (
                        "Cloud model temporarily unavailable; switched smoothly to verified local lecture board."
                        if is_en
                        else "云端模型暂时受限，已无缝切换为保留验算事实的本地精讲板书。"
                    ),
                },
            }

        total = len(response.frames)
        for idx, frame in enumerate(response.frames, start=1):
            yield {
                "event": "frame_ready",
                "data": {
                    "frame_index": idx,
                    "total_frames": total,
                    "is_first_frame": idx == 1,
                    "frame": frame.model_dump(by_alias=True),
                },
            }
            await asyncio.sleep(0)

        yield {
            "event": "done",
            "data": response.model_dump(by_alias=True),
        }


async def compile_custom_lecture(
    req: CustomLectureRequest,
    *,
    compiler: CustomLectureCompiler | None = None,
) -> CustomLectureResponse:
    """Module-level convenience entrypoint for synchronous JSON compilation."""
    active = compiler or CustomLectureCompiler()
    return await active.compile(req)


async def stream_custom_lecture(
    req: CustomLectureRequest,
    *,
    compiler: CustomLectureCompiler | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """Module-level convenience entrypoint for SSE streaming compilation."""
    active = compiler or CustomLectureCompiler()
    async for event in active.stream(req):
        yield event


__all__ = [
    "ClosureSeedSpec",
    "CustomLectureCompiler",
    "CustomLectureLanguage",
    "CustomLectureMeta",
    "CustomLecturePaceMode",
    "CustomLectureRequest",
    "CustomLectureResponse",
    "CustomLectureSourceKind",
    "MIN_CUSTOM_LECTURE_REASONING_EFFORT",
    "PdfAnchorSpec",
    "PdfContextInput",
    "SolverDomain",
    "VerificationMode",
    "VerifiedFactCoordinate",
    "VerifiedFactSheet",
    "compile_custom_lecture",
    "compute_verified_fact_sheet",
    "stream_custom_lecture",
]
