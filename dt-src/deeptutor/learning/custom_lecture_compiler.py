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
    normalize_chem_board_text,
)
from deeptutor.services.practice.math_verifier import latex_to_python_expr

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

_THINK_TAG_RE = re.compile(r"<(?:think|thought|reasoning|analysis)>[\s\S]*?</(?:think|thought|reasoning|analysis)>", re.IGNORECASE)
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
_MATH_SEGMENT_STRIP_RE = re.compile(r"\$\$[\s\S]*?\$\$|\$[^$\n]+\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]")
_MATH_TOKEN_ALLOW_EN = frozenset(
    {
        "sin", "cos", "tan", "cot", "sec", "csc", "exp", "log", "sqrt", "abs", "lim", "max", "min",
        "det", "rank", "sympy", "pdf", "katex", "ohm", "emf", "mol", "ph", "net", "ext", "tot",
        "true", "false", "null", "var", "const",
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
        w.lower()
        for w in _LATIN_WORD_RE.findall(stripped)
        if w.lower() not in _MATH_TOKEN_ALLOW_EN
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


def _normalize_stem_text(text: str) -> str:
    """Normalize fullwidth symbols & Unicode math punctuation for extraction."""
    s = str(text or "")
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
        "²": "^2",
        "³": "^3",
        "⁴": "^4",
        "⁰": "^0",
        "¹": "^1",
        "⁻": "^-",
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
    """Convert common algebraic notation like ``3x^2`` or ``2(x+1)`` into valid Python syntax."""
    s = expr.strip()
    s = s.replace("^", "**")
    # Protect function names before splitting implicit multiplication
    fn_alt = "|".join(sorted(_SAFE_MATH_FUNCS.keys(), key=len, reverse=True))
    # 3x -> 3*x, 2sin(x) -> 2*sin(x), 2(x+1) -> 2*(x+1)
    s = re.sub(r"(\d)\s*([A-Za-z(])", r"\1*\2", s)
    # )( -> )*(, )x -> )*x
    s = re.sub(r"\)\s*([A-Za-z0-9(])", r")*\1", s)
    # x(x+1) -> x*(x+1), but NOT sin(x) / cos(x) / sqrt(x)
    s = re.sub(rf"\b(?!{fn_alt}\b)([A-Za-z])\s*\(", r"\1*(", s)
    return s


def _compile_safe_sympy_expr(raw_expr: str, allowed_vars: set[str]) -> str | None:
    """Convert a math/LaTeX string into an AST-verified SymPy Python expression string.

    NEVER uses ``sympify`` or ``eval``. Returns ``None`` if any token or AST node
    falls outside the strict mathematical whitelist.
    """
    raw = str(raw_expr or "").strip()
    if not raw or len(raw) > 220:
        return None
    raw = raw.strip("$").strip()
    # Convert LaTeX commands via existing pure-Python converter
    converted = latex_to_python_expr(raw) if ("\\" in raw or "{" in raw) else _normalize_stem_text(raw)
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
                return f"({left} / {right})"
            if isinstance(node.op, ast.Pow):
                if isinstance(node.right, ast.Constant) and isinstance(node.right.value, (int, float)):
                    if abs(float(node.right.value)) > _MAX_EXPR_EXPONENT:
                        return None
                return f"({left} ** {right})"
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
            return f"{fn}({', '.join(compiled_args)})"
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
        kw in lower
        for kw in ("斜面", "倾角", "inclined plane", "incline", "slope", "滑块", "下滑")
    )
    if not is_incline and "phys" not in subject_hint.lower():
        return None
    if not is_incline:
        return None

    m_match = re.search(
        r"(?:质量\s*(?:为|是)?\s*m?\s*=?\s*|(?<![A-Za-z])m\s*=\s*)(\d+(?:\.\d+)?)\s*(?:kg|千克)?",
        norm,
        re.IGNORECASE,
    )
    if m_match is None:
        m_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|千克)", norm, re.IGNORECASE)
    angle_match = re.search(
        r"(?:倾角\s*(?:为|是)?\s*(?:theta)?\s*=?\s*|theta\s*=\s*|angle\s*(?:of)?\s*)(\d+(?:\.\d+)?)\s*(?:deg|度)?",
        norm,
        re.IGNORECASE,
    )
    if angle_match is None:
        angle_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:deg|度)", norm, re.IGNORECASE)
    if angle_match is None:
        return None

    mu_match = re.search(
        r"(?:动摩擦因数\s*(?:为|是)?\s*(?:mu)?\s*=?\s*|摩擦系数\s*(?:为|是)?\s*(?:mu)?\s*=?\s*|mu\s*=\s*|friction\s*(?:coefficient)?\s*(?:of|=)?\s*)(\d+(?:\.\d+)?)",
        norm,
        re.IGNORECASE,
    )
    is_smooth = any(kw in lower for kw in ("光滑", "frictionless", "smooth"))
    mu_val = 0.0 if (is_smooth and mu_match is None) else (float(mu_match.group(1)) if mu_match else 0.0)

    g_match = re.search(r"(?<![A-Za-z])g\s*=\s*(\d+(?:\.\d+)?)", norm)
    g_val = float(g_match.group(1)) if g_match else (10.0 if ("10" in norm and "m/s" in lower) else 10.0)

    length_match = re.search(
        r"(?:斜面长\s*(?:为|度)?\s*L?\s*=?\s*|(?<![A-Za-z])[Ll]\s*=\s*)(\d+(?:\.\d+)?)\s*(?:m|米)?",
        norm,
    )
    mass_val = float(m_match.group(1)) if m_match else 1.0
    theta_deg = float(angle_match.group(1))
    if not (0.0 < theta_deg < 90.0) or mass_val <= 0 or g_val <= 0 or mu_val < 0:
        return None

    return {
        "kind": "physics_inclined_plane",
        "mass": mass_val,
        "mass_explicit": m_match is not None,
        "theta_deg": theta_deg,
        "mu": mu_val,
        "g": g_val,
        "length": float(length_match.group(1)) if length_match else None,
    }


def _extract_physics_circuit_spec(text: str, subject_hint: str) -> dict[str, Any] | None:
    norm = _normalize_stem_text(text)
    lower = norm.lower()
    is_circuit = any(
        kw in lower
        for kw in (
            "电路", "电阻", "电动势", "内阻", "串联", "并联", "欧姆定律",
            "circuit", "resistor", "series", "parallel", "emf", "ohm",
        )
    )
    if not is_circuit:
        return None

    # Voltage / EMF extraction
    emf_match = re.search(
        r"(?:电动势\s*(?:为|是)?\s*E?\s*=?\s*|电源电压\s*(?:为|是)?\s*U?\s*=?\s*|电压\s*(?:为|是)?\s*U?\s*=?\s*|(?<![A-Za-z])[EUV]\s*=\s*)(\d+(?:\.\d+)?)\s*(?:V|伏)?",
        norm,
    )
    if emf_match is None:
        emf_match = re.search(r"(\d+(?:\.\d+)?)\s*V(?![A-Za-z])", norm)

    # Internal resistance r
    r_int_match = re.search(
        r"(?:内阻\s*(?:为|是)?\s*r?\s*=?\s*|(?<![A-Za-z])r\s*=\s*)(\d+(?:\.\d+)?)\s*(?:ohm|欧)?",
        norm,
    )
    r_int = float(r_int_match.group(1)) if r_int_match else 0.0

    # Named resistors R1, R2, R3... or R_1, R_2...
    resistors: list[tuple[str, float]] = []
    for m in re.finditer(
        r"(?<![A-Za-z])R_?\{?(\d+)\}?\s*=\s*(\d+(?:\.\d+)?)\s*(?:ohm|欧)?",
        norm,
    ):
        label = f"R{m.group(1)}"
        val = float(m.group(2))
        if val > 0 and all(existing[0] != label for existing in resistors):
            resistors.append((label, val))

    if not resistors:
        single_r = re.search(
            r"(?:电阻\s*(?:为|是)?\s*R?\s*=?\s*|(?<![A-Za-z])R\s*=\s*)(\d+(?:\.\d+)?)\s*(?:ohm|欧)?",
            norm,
        )
        if single_r:
            val = float(single_r.group(1))
            if val > 0:
                resistors.append(("R1", val))

    if emf_match is None or not resistors:
        return None

    emf_val = float(emf_match.group(1))
    if emf_val <= 0:
        return None

    has_parallel = any(kw in lower for kw in ("并联", "parallel"))
    has_series = any(kw in lower for kw in ("串联", "series"))
    if has_parallel and has_series and len(resistors) >= 3:
        topology = "parallel_then_series"
    elif has_parallel and len(resistors) >= 2:
        topology = "parallel"
    else:
        topology = "series"

    return {
        "kind": "physics_circuit",
        "emf": emf_val,
        "r_int": r_int,
        "resistors": resistors,
        "topology": topology,
    }


def _extract_matrix_spec(text: str, subject_hint: str) -> dict[str, Any] | None:
    norm = _normalize_stem_text(text)
    rows: list[list[float]] | None = None

    # Format 1: [[a, b], [c, d]]
    m_py = re.search(
        r"\[\s*\[\s*([-+]?\d+(?:\.\d+)?(?:\s*,\s*[-+]?\d+(?:\.\d+)?)+)\s*\]"
        r"(?:\s*,\s*\[\s*[-+]?\d+(?:\.\d+)?(?:\s*,\s*[-+]?\d+(?:\.\d+)?)+\s*\])+\s*\]",
        norm,
    )
    if m_py:
        try:
            parsed = ast.literal_eval(m_py.group(0))
            if (
                isinstance(parsed, list)
                and 2 <= len(parsed) <= 3
                and all(isinstance(r, list) and len(r) == len(parsed) for r in parsed)
                and all(isinstance(x, (int, float)) for r in parsed for x in r)
            ):
                rows = [[float(x) for x in r] for r in parsed]
        except Exception:
            rows = None

    # Format 2: \begin{pmatrix} a & b \\ c & d \end{pmatrix} or bmatrix
    if rows is None:
        m_tex = re.search(
            r"\\begin\{[pbvB]?matrix\}([\s\S]*?)\\end\{[pbvB]?matrix\}",
            text,
        )
        if m_tex:
            raw_rows = [r.strip() for r in re.split(r"\\\\", m_tex.group(1)) if r.strip()]
            parsed_rows: list[list[float]] = []
            for rr in raw_rows:
                cols = [c.strip() for c in rr.split("&") if c.strip()]
                try:
                    parsed_rows.append([float(c) for c in cols])
                except ValueError:
                    parsed_rows = []
                    break
            if (
                2 <= len(parsed_rows) <= 3
                and all(len(r) == len(parsed_rows) for r in parsed_rows)
            ):
                rows = parsed_rows

    if rows is None:
        return None
    return {"kind": "linear_algebra_matrix", "matrix": rows}


def _extract_calculus_integral_spec(text: str) -> dict[str, Any] | None:
    # Definite LaTeX integral: \int_{a}^{b} expr dx or \int_a^b expr dx
    m_def = re.search(
        r"\\int\s*_\s*(?:\{([^{}]+)\}|([-+]?\d+(?:\.\d+)?))\s*\^\s*(?:\{([^{}]+)\}|([-+]?\d+(?:\.\d+)?))\s*"
        r"(.+?)\s*(?:\\,)?\s*d([a-zA-Z])",
        text,
    )
    if m_def:
        low_raw = (m_def.group(1) or m_def.group(2) or "").strip()
        high_raw = (m_def.group(3) or m_def.group(4) or "").strip()
        integrand_raw = m_def.group(5).strip().strip("()")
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
    m_indef = re.search(r"\\int\s+(.+?)\s*(?:\\,)?\s*d([a-zA-Z])", text)
    if m_indef:
        integrand_raw = m_indef.group(1).strip()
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
    # Find f(x) = ... or y = ...
    # Prefer math-delimited or explicit function definition
    candidates: list[tuple[str, str]] = []
    # Match f(x) = expr (stopping before Chinese prose, punctuation, or newline)
    for m in re.finditer(
        r"(?<![A-Za-z])(?:[fgh]\s*\(\s*([xt])\s*\)|y)\s*=\s*([^\n，。！？；;？,]+)",
        norm,
    ):
        var = m.group(1) or "x"
        rhs = m.group(2).strip().strip("$").strip()
        # Trim trailing Chinese/English prose words after the math expression
        rhs = re.split(r"(?:[\u4e00-\u9fff]|(?:\s+(?:on|in|for|at|where|find|求|的|在)\b))", rhs, maxsplit=1)[0].strip()
        rhs = rhs.rstrip(".,;:?)") if rhs.count("(") < rhs.count(")") else rhs.rstrip(".,;:?")
        if rhs and var in rhs:
            candidates.append((var, rhs))

    # Also inspect raw LaTeX inside $...$ so \frac{1}{3}x^3 works accurately
    for m_math in re.finditer(r"\$\$?([^$]+?)\$\$?", text):
        inner = m_math.group(1).strip()
        m_fn = re.match(r"^(?:[fgh]\s*\(\s*([xt])\s*\)|y)\s*=\s*(.+)$", inner)
        if m_fn:
            var = m_fn.group(1) or "x"
            rhs = m_fn.group(2).strip()
            if rhs and var in rhs:
                candidates.insert(0, (var, rhs))

    if not candidates:
        return None

    for var, raw_rhs in candidates:
        compiled = _compile_safe_sympy_expr(raw_rhs, {var})
        if not compiled:
            continue
        # Detect optional closed interval [a, b]
        interval: tuple[str, str] | None = None
        m_int = re.search(
            r"\[\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*\]",
            norm,
        )
        if m_int:
            lo = _compile_safe_sympy_expr(m_int.group(1), set())
            hi = _compile_safe_sympy_expr(m_int.group(2), set())
            if lo and hi and float(m_int.group(1)) < float(m_int.group(2)):
                interval = (lo, hi)

        # Detect optional evaluation point x = x0 (for tangent / value at point)
        eval_at: str | None = None
        m_pt = re.search(rf"(?:在|at)\s*{var}\s*=\s*([-+]?\d+(?:\.\d+)?)", norm, re.IGNORECASE)
        if m_pt:
            eval_at = _compile_safe_sympy_expr(m_pt.group(1), set())

        return {
            "kind": "calculus_function",
            "var": var,
            "raw_expr": raw_rhs,
            "sympy_expr": compiled,
            "interval": interval,
            "eval_at": eval_at,
        }
    return None


def _extract_algebra_equation_spec(text: str) -> dict[str, Any] | None:
    # Collect equation strings from $...$ first, then raw normalized text
    raw_eqs: list[str] = []
    for m_math in re.finditer(r"\$\$?([^$]+?)\$\$?", text):
        inner = m_math.group(1).strip()
        if "=" in inner and not re.match(r"^[fgh]\s*\([xt]\)\s*=", inner):
            raw_eqs.append(inner)

    norm = _normalize_stem_text(text)
    # Match algebraic equations like 2x^2 - 5x - 3 = 0 or 2x + y = 7
    for m in re.finditer(
        r"([A-Za-z0-9()+\-*/^.\s]{2,80}?)\s*=\s*([A-Za-z0-9()+\-*/^.\s]{1,60})",
        norm,
    ):
        lhs = m.group(1).strip()
        rhs = m.group(2).strip()
        # Strip leading/trailing English prose words
        lhs = re.sub(r"^(?:solve|equation|given|if|let|find|roots|of|the)\s+", "", lhs, flags=re.IGNORECASE).strip()
        rhs = re.split(r"\s+(?:find|solve|where|for|and|then|求|的)\b", rhs, maxsplit=1, flags=re.IGNORECASE)[0].strip()
        if lhs and rhs:
            raw_eqs.append(f"{lhs} = {rhs}")

    # Filter & compile valid equations in 1 or 2 variables
    compiled_eqs: list[tuple[str, str, str, set[str]]] = []
    candidate_vars = {"x", "y", "t", "z"}
    seen_raw: set[str] = set()
    for eq in raw_eqs:
        if eq.count("=") != 1:
            continue
        lhs_raw, rhs_raw = [p.strip() for p in eq.split("=", 1)]
        if not lhs_raw or not rhs_raw:
            continue
        # Reject physics unit assignments like "m = 2 kg" or "g = 10"
        if re.fullmatch(r"[mMgGrREUIVLht]", lhs_raw) and re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:\s*[A-Za-z/]+)?", rhs_raw):
            continue
        lhs_sp = _compile_safe_sympy_expr(lhs_raw, candidate_vars)
        rhs_sp = _compile_safe_sympy_expr(rhs_raw, candidate_vars)
        if not lhs_sp or not rhs_sp:
            continue
        used_vars = {
            v
            for v in candidate_vars
            if re.search(rf"\b{v}\b", lhs_sp) or re.search(rf"\b{v}\b", rhs_sp)
        }
        if not used_vars:
            continue
        key = f"{lhs_sp}=={rhs_sp}"
        if key in seen_raw:
            continue
        seen_raw.add(key)
        compiled_eqs.append((f"{lhs_raw} = {rhs_raw}", lhs_sp, rhs_sp, used_vars))

    if not compiled_eqs:
        return None

    # 2-equation system in {x, y}
    two_var_eqs = [e for e in compiled_eqs if e[3].issubset({"x", "y"})]
    if len(two_var_eqs) >= 2 and (two_var_eqs[0][3] | two_var_eqs[1][3]) == {"x", "y"}:
        return {
            "kind": "algebra_system",
            "vars": ["x", "y"],
            "equations": [
                {"raw": two_var_eqs[0][0], "lhs": two_var_eqs[0][1], "rhs": two_var_eqs[0][2]},
                {"raw": two_var_eqs[1][0], "lhs": two_var_eqs[1][1], "rhs": two_var_eqs[1][2]},
            ],
        }

    # Single-variable equation
    for raw, lhs_sp, rhs_sp, used_vars in compiled_eqs:
        if len(used_vars) == 1:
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
    lower = norm.lower()
    is_chem = any(kw in lower for kw in ("ph", "物质的量", "摩尔", "mol", "溶液", "浓度", "h+")) or "chem" in subject_hint.lower()
    if not is_chem:
        return None

    # pH from c(H+) = a * 10^-b or 10^-b
    m_ph = re.search(
        r"(?:c\s*\(\s*H\s*\+\s*\)|\[H\s*\+\s*\])\s*=\s*(?:(\d+(?:\.\d+)?)\s*\*\s*)?10\s*\^\s*\(?(-?\d+(?:\.\d+)?)\)?",
        norm,
        re.IGNORECASE,
    )
    if m_ph:
        coeff = float(m_ph.group(1)) if m_ph.group(1) else 1.0
        exp = float(m_ph.group(2))
        if coeff > 0:
            return {"kind": "chemistry_ph", "coeff": coeff, "exp": exp}

    # Molar calculation n = m / M (and optional c = n / V)
    m_mass = re.search(r"(?:质量\s*(?:为)?\s*m?\s*=?\s*|(?<![A-Za-z])m\s*=\s*)(\d+(?:\.\d+)?)\s*g(?![A-Za-z/])", norm)
    m_molar = re.search(
        r"(?:摩尔质量\s*(?:为)?\s*M?\s*=?\s*|(?<![A-Za-z])M\s*=\s*)(\d+(?:\.\d+)?)\s*(?:g/mol)?",
        norm,
    )
    if m_mass and m_molar:
        mass_g = float(m_mass.group(1))
        molar_m = float(m_molar.group(1))
        m_vol = re.search(r"(?:体积\s*(?:为)?\s*V?\s*=?\s*|(?<![A-Za-z])V\s*=\s*)(\d+(?:\.\d+)?)\s*(mL|ml|L)", norm)
        vol_l = None
        if m_vol:
            v_val = float(m_vol.group(1))
            vol_l = v_val / 1000.0 if m_vol.group(2).lower() == "ml" else v_val
        if mass_g > 0 and molar_m > 0:
            return {"kind": "chemistry_molar", "mass_g": mass_g, "molar_mass": molar_m, "volume_l": vol_l}
    return None


def _build_sympy_script(spec: dict[str, Any]) -> str:
    """Build a fail-closed, AST-whitelisted SymPy script (no try/except, no json, no sympify)."""
    kind = spec["kind"]

    if kind == "calculus_function":
        var = spec["var"]
        expr_code = spec["sympy_expr"]
        interval = spec.get("interval")
        eval_at = spec.get("eval_at")
        lines = [
            "import sympy as sp",
            f"{var} = sp.Symbol({var!r}, real=True)",
            f"expr = sp.simplify({expr_code})",
            f"d1_raw = sp.diff(expr, {var})",
            f"d1 = sp.expand(d1_raw) if expr.is_polynomial({var}) else sp.simplify(d1_raw)",
            f"d1_fac = sp.factor(d1) if expr.is_polynomial({var}) else d1",
            f"d2 = sp.expand(sp.diff(d1, {var})) if expr.is_polynomial({var}) else sp.simplify(sp.diff(d1, {var}))",
            f"raw_crit = sp.solve(sp.Eq(d1, 0), {var})",
            "crit_pts = []",
            "for r in raw_crit:",
            "    if r.is_real is True:",
            "        y_val = sp.simplify(expr.subs(" + var + ", r))",
            "        d2_val = sp.simplify(d2.subs(" + var + ", r))",
            "        d2_num = float(sp.N(d2_val))",
            "        nature = 'local_min' if d2_num > 1e-9 else ('local_max' if d2_num < -1e-9 else 'stationary')",
            "        crit_pts.append({",
            "            'x': str(r),",
            "            'x_latex': sp.latex(r),",
            "            'x_float': round(float(sp.N(r)), 6),",
            "            'y': str(y_val),",
            "            'y_latex': sp.latex(y_val),",
            "            'y_float': round(float(sp.N(y_val)), 6),",
            "            'd2_at_x': str(d2_val),",
            "            'nature': nature,",
            "        })",
            "crit_pts.sort(key=lambda item: item['x_float'])",
            "xs = [p['x_float'] for p in crit_pts]",
            "x_min = (min(xs) - 2.0) if xs else -3.0",
            "x_max = (max(xs) + 2.0) if xs else 3.0",
        ]
        if interval:
            lo_code, hi_code = interval
            lines.extend(
                [
                    f"lo_v = {lo_code}",
                    f"hi_v = {hi_code}",
                    "lo_f = float(sp.N(lo_v))",
                    "hi_f = float(sp.N(hi_v))",
                    "x_min = min(x_min, lo_f)",
                    "x_max = max(x_max, hi_f)",
                    f"y_lo = sp.simplify(expr.subs({var}, lo_v))",
                    f"y_hi = sp.simplify(expr.subs({var}, hi_v))",
                    "interval_candidates = [",
                    "    {'x': str(lo_v), 'x_float': round(lo_f, 6), 'y': str(y_lo), 'y_float': round(float(sp.N(y_lo)), 6), 'source': 'endpoint'},",
                    "    {'x': str(hi_v), 'x_float': round(hi_f, 6), 'y': str(y_hi), 'y_float': round(float(sp.N(y_hi)), 6), 'source': 'endpoint'},",
                    "]",
                    "for p in crit_pts:",
                    "    if lo_f - 1e-9 <= p['x_float'] <= hi_f + 1e-9:",
                    "        interval_candidates.append({'x': p['x'], 'x_float': p['x_float'], 'y': p['y'], 'y_float': p['y_float'], 'source': p['nature']})",
                    "global_max = max(interval_candidates, key=lambda c: c['y_float'])",
                    "global_min = min(interval_candidates, key=lambda c: c['y_float'])",
                ]
            )
        else:
            lines.extend(["global_max = None", "global_min = None"])

        if eval_at:
            lines.extend(
                [
                    f"pt_x = {eval_at}",
                    f"pt_y = sp.simplify(expr.subs({var}, pt_x))",
                    f"pt_slope = sp.simplify(d1.subs({var}, pt_x))",
                    "eval_point = {'x': str(pt_x), 'y': str(pt_y), 'slope': str(pt_slope)}",
                ]
            )
        else:
            lines.append("eval_point = None")

        lines.extend(
            [
                "span = max(2.0, x_max - x_min)",
                "steps = 24",
                "curve_pts = []",
                "for idx in range(steps + 1):",
                "    xv = x_min + span * idx / steps",
                f"    yv_raw = sp.N(expr.subs({var}, sp.Float(xv)))",
                "    if yv_raw.is_real is True:",
                "        yv = float(yv_raw)",
                "        if abs(yv) < 1e6:",
                "            curve_pts.append([round(xv, 4), round(yv, 4)])",
                "out = {",
                "    'domain': 'calculus',",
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
                "    'x_range': [round(x_min, 3), round(x_max, 3)],",
                "}",
                f"print({_FACT_PREFIX!r} + repr(out))",
            ]
        )
        return "\n".join(lines)

    if kind == "calculus_integral":
        var = spec["var"]
        expr_code = spec["sympy_expr"]
        lines = [
            "import sympy as sp",
            f"{var} = sp.Symbol({var!r}, real=True)",
            f"expr = sp.simplify({expr_code})",
            f"antideriv = sp.simplify(sp.integrate(expr, {var}))",
        ]
        if spec["definite"]:
            lines.extend(
                [
                    f"lo_v = {spec['low_sympy']}",
                    f"hi_v = {spec['high_sympy']}",
                    f"def_val = sp.simplify(sp.integrate(expr, ({var}, lo_v, hi_v)))",
                    "lo_f = float(sp.N(lo_v))",
                    "hi_f = float(sp.N(hi_v))",
                    "x_min = min(lo_f, hi_f) - 0.5",
                    "x_max = max(lo_f, hi_f) + 0.5",
                    "curve_pts = []",
                    "for idx in range(25):",
                    "    xv = x_min + (x_max - x_min) * idx / 24",
                    f"    yv_raw = sp.N(expr.subs({var}, sp.Float(xv)))",
                    "    if yv_raw.is_real is True:",
                    "        curve_pts.append([round(xv, 4), round(float(yv_raw), 4)])",
                    "out = {",
                    "    'domain': 'calculus',",
                    "    'kind': 'definite_integral',",
                    "    'expression': str(expr),",
                    "    'expression_latex': sp.latex(expr),",
                    "    'antiderivative': str(antideriv),",
                    "    'antiderivative_latex': sp.latex(antideriv),",
                    "    'lower': str(lo_v),",
                    "    'upper': str(hi_v),",
                    "    'lower_float': round(lo_f, 6),",
                    "    'upper_float': round(hi_f, 6),",
                    "    'definite_value': str(def_val),",
                    "    'definite_value_latex': sp.latex(def_val),",
                    "    'definite_value_float': round(float(sp.N(def_val)), 6),",
                    "    'curve_points': curve_pts,",
                    "    'x_range': [round(x_min, 3), round(x_max, 3)],",
                    "}",
                ]
            )
        else:
            lines.extend(
                [
                    "out = {",
                    "    'domain': 'calculus',",
                    "    'kind': 'indefinite_integral',",
                    "    'expression': str(expr),",
                    "    'expression_latex': sp.latex(expr),",
                    "    'antiderivative': str(antideriv),",
                    "    'antiderivative_latex': sp.latex(antideriv),",
                    "}",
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
            "    xv = sp.simplify(s[x])",
            "    yv = sp.simplify(s[y])",
            "    sol_list.append({",
            "        'x': str(xv), 'x_latex': sp.latex(xv),",
            "        'x_float': round(float(sp.N(xv)), 6) if xv.is_real is True else None,",
            "        'y': str(yv), 'y_latex': sp.latex(yv),",
            "        'y_float': round(float(sp.N(yv)), 6) if yv.is_real is True else None,",
            "    })",
            "out = {'domain': 'algebra', 'kind': 'system', 'solutions': sol_list}",
            f"print({_FACT_PREFIX!r} + repr(out))",
        ]
        return "\n".join(lines)

    if kind == "linear_algebra_matrix":
        mat_rows = spec["matrix"]
        mat_lit = "[[" + "], [".join(
            ", ".join(f"sp.Rational({repr(str(v))})" for v in row) for row in mat_rows
        ) + "]]"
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
            "        'float': round(float(sp.N(vs)), 6) if vs.is_real is True else None,",
            "        'multiplicity': int(mult),",
            "    })",
            "out = {",
            "    'domain': 'linear_algebra',",
            f"    'matrix': {mat_rows!r},",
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
        th_s = repr(str(spec["theta_deg"]))
        mu_s = repr(str(spec["mu"]))
        g_s = repr(str(spec["g"]))
        len_s = repr(str(spec["length"])) if spec.get("length") is not None else None
        lines = [
            "import sympy as sp",
            f"m = sp.Rational({m_s})",
            f"theta_deg = sp.Rational({th_s})",
            "theta = theta_deg * sp.pi / 180",
            f"mu = sp.Rational({mu_s})",
            f"g = sp.Rational({g_s})",
            "G = sp.simplify(m * g)",
            "G_par = sp.simplify(G * sp.sin(theta))",
            "N_force = sp.simplify(G * sp.cos(theta))",
            "f_max = sp.simplify(mu * N_force)",
            "net_raw = sp.simplify(G_par - f_max)",
            "slides = float(sp.N(net_raw)) > 1e-9",
            "F_net = net_raw if slides else sp.Integer(0)",
            "f_actual = f_max if slides else G_par",
            "acc = sp.simplify(F_net / m)",
            "v_bottom = None",
            "t_slide = None",
        ]
        if len_s is not None:
            lines.extend(
                [
                    f"L = sp.Rational({len_s})",
                    "if slides:",
                    "    v_b = sp.simplify(sp.sqrt(2 * acc * L))",
                    "    t_s = sp.simplify(sp.sqrt(2 * L / acc))",
                    "    v_bottom = {'exact': str(v_b), 'latex': sp.latex(v_b), 'float': round(float(sp.N(v_b)), 4)}",
                    "    t_slide = {'exact': str(t_s), 'latex': sp.latex(t_s), 'float': round(float(sp.N(t_s)), 4)}",
                ]
            )
        lines.extend(
            [
                "out = {",
                "    'domain': 'physics_mechanics',",
                "    'mass_kg': float(sp.N(m)),",
                "    'theta_deg': float(sp.N(theta_deg)),",
                "    'mu': float(sp.N(mu)),",
                "    'g': float(sp.N(g)),",
                "    'gravity_N': {'exact': str(G), 'latex': sp.latex(G), 'float': round(float(sp.N(G)), 4)},",
                "    'parallel_component_N': {'exact': str(G_par), 'latex': sp.latex(G_par), 'float': round(float(sp.N(G_par)), 4)},",
                "    'normal_force_N': {'exact': str(N_force), 'latex': sp.latex(N_force), 'float': round(float(sp.N(N_force)), 4)},",
                "    'friction_force_N': {'exact': str(f_actual), 'latex': sp.latex(f_actual), 'float': round(float(sp.N(f_actual)), 4)},",
                "    'net_force_N': {'exact': str(F_net), 'latex': sp.latex(F_net), 'float': round(float(sp.N(F_net)), 4)},",
                "    'acceleration_m_s2': {'exact': str(acc), 'latex': sp.latex(acc), 'float': round(float(sp.N(acc)), 4)},",
                "    'slides': slides,",
                "    'v_bottom_m_s': v_bottom,",
                "    't_slide_s': t_slide,",
                "}",
                f"print({_FACT_PREFIX!r} + repr(out))",
            ]
        )
        return "\n".join(lines)

    if kind == "physics_circuit":
        emf_s = repr(str(spec["emf"]))
        r_int_s = repr(str(spec["r_int"]))
        res_lit = "[" + ", ".join(
            f"({lbl!r}, sp.Rational({repr(str(val))}))" for lbl, val in spec["resistors"]
        ) + "]"
        topo = spec["topology"]
        lines = [
            "import sympy as sp",
            f"E = sp.Rational({emf_s})",
            f"r_int = sp.Rational({r_int_s})",
            f"resistors = {res_lit}",
            f"topology = {topo!r}",
            "if topology == 'parallel':",
            "    inv_sum = sp.Integer(0)",
            "    for _lbl, rv in resistors:",
            "        inv_sum = inv_sum + sp.Integer(1) / rv",
            "    R_ext = sp.simplify(sp.Integer(1) / inv_sum)",
            "elif topology == 'parallel_then_series':",
            "    r1 = resistors[0][1]",
            "    r2 = resistors[1][1]",
            "    r_par = sp.simplify((r1 * r2) / (r1 + r2))",
            "    rest = sp.Integer(0)",
            "    for _lbl, rv in resistors[2:]:",
            "        rest = rest + rv",
            "    R_ext = sp.simplify(r_par + rest)",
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
            "    else:",
            "        if lbl in (resistors[0][0], resistors[1][0]):",
            "            r_p = sp.simplify((resistors[0][1] * resistors[1][1]) / (resistors[0][1] + resistors[1][1]))",
            "            u_b = sp.simplify(I_total * r_p)",
            "            i_b = sp.simplify(u_b / rv)",
            "        else:",
            "            i_b = I_total",
            "            u_b = sp.simplify(I_total * rv)",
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
                lbl = "local min" if nature == "local_min" else ("local max" if nature == "local_max" else "stationary point")
            else:
                lbl = "极小值点" if nature == "local_min" else ("极大值点" if nature == "local_max" else "驻点")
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
                parts.append(f"interval max = {gmax['y']} (at {var}={gmax['x']}), min = {gmin['y']} (at {var}={gmin['x']})")
            else:
                parts.append(f"区间最大值 {gmax['y']}（{var}={gmax['x']}），最小值 {gmin['y']}（{var}={gmin['x']}）")
        final_plain = "; ".join(parts) if parts else f"f'({var}) = {computed.get('derivative')}"
        final_latex = f"f'({var}) = {d1_tex}"
        if is_en:
            summary = f"SymPy verified: f'({var}) = {computed.get('derivative')}; {final_plain}."
        else:
            summary = f"SymPy 已精确验算：导数 f'({var}) = {computed.get('derivative')}；{final_plain}。"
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
        root_str = ", ".join(f"{var} = {r['exact']}" for r in roots) or ("no solution" if is_en else "无实根")
        root_tex = ",\\; ".join(f"{var} = {r['latex']}" for r in roots)
        disc = computed.get("discriminant")
        disc_part = (f" (Δ = {disc})" if disc is not None else "")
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
            f"λ = {e['value']}" + (f" (重数 {e['multiplicity']})" if (not is_en and e["multiplicity"] > 1) else (f" (mult {e['multiplicity']})" if e["multiplicity"] > 1 else ""))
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
        g_par = computed["parallel_component_N"]
        n_f = computed["normal_force_N"]
        f_f = computed["friction_force_N"]
        expressions = [
            f"G_\\parallel = mg\\sin({int(computed['theta_deg'])}^\\circ) = {g_par['latex']}\\,\\text{{N}}",
            f"N = mg\\cos({int(computed['theta_deg'])}^\\circ) = {n_f['latex']}\\,\\text{{N}}",
            f"f = \\mu N = {f_f['latex']}\\,\\text{{N}}",
            f"a = \\frac{{G_\\parallel - f}}{{m}} = {acc['latex']}\\,\\text{{m/s}}^2",
        ]
        final_plain = f"a = {acc['exact']} m/s^2 (≈ {_format_number_clean(acc['float'], 3)} m/s^2)"
        final_latex = f"a = {acc['latex']}\\,\\text{{m/s}}^2"
        if is_en:
            summary = (
                f"SymPy verified inclined plane: G_parallel = {g_par['exact']} N, N = {n_f['exact']} N, "
                f"f = {f_f['exact']} N, a = {acc['exact']} m/s^2 (≈ {_format_number_clean(acc['float'], 3)} m/s^2)."
            )
        else:
            summary = (
                f"SymPy 已精确验算斜面力学：沿斜面向下分力 {g_par['exact']} N（≈{_format_number_clean(g_par['float'], 2)} N），"
                f"支持力 N = {n_f['exact']} N（≈{_format_number_clean(n_f['float'], 2)} N），"
                f"摩擦力 f = {f_f['exact']} N（≈{_format_number_clean(f_f['float'], 2)} N），"
                f"加速度 a = {acc['exact']} m/s²（≈{_format_number_clean(acc['float'], 3)} m/s²）。"
            )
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

    # Priority-ordered multi-domain extractor (physics & matrix before generic equations)
    spec: dict[str, Any] | None = (
        _extract_physics_inclined_plane_spec(combined, req.subject_hint)
        or _extract_physics_circuit_spec(combined, req.subject_hint)
        or _extract_matrix_spec(combined, req.subject_hint)
        or _extract_calculus_integral_spec(combined)
        or _extract_calculus_extrema_spec(combined)
        or _extract_chemistry_spec(combined, req.subject_hint)
        or _extract_algebra_equation_spec(combined)
    )

    if spec is None:
        elapsed = int((time.perf_counter() - started) * 1000)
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

    outcome: PureMathExecOutcome = await run_ephemeral_sympy_worker_async(
        script,
        timeout_s=sandbox_timeout_s,
        max_output_chars=24_000,
        memory_limit_mb=_SYMPY_MEMORY_LIMIT_MB,
        allow_inprocess_fallback=True,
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
            spec = FunctionMicroElementSpec(
                title_zh=title,
                x_range=[float(x_range[0]), float(x_range[1])],
                y_range=[round(y_lo, 3), round(y_hi, 3)],
                curves=[
                    FunctionCurveItem(
                        id="f_curve",
                        label=f"f(x) = {cv.get('expression', '')}",
                        points=pts,
                        tone="focal",
                    )
                ],
                shaded_area=shaded,
                annotations=annots,
                process_steps=[
                    FunctionProcessStepItem(
                        label="1. 求导" if not is_en else "1. Differentiate",
                        description=f"f'(x) = {cv.get('derivative', cv.get('antiderivative', ''))}",
                    ),
                    FunctionProcessStepItem(
                        label="2. 核验结论" if not is_en else "2. Verified Result",
                        description=str(cv.get("final_answer", "")),
                    ),
                ],
                x_label="x",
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

    if domain == "physics_mechanics":
        g_par = cv["parallel_component_N"]["float"]
        n_val = cv["normal_force_N"]["float"]
        f_val = cv["friction_force_N"]["float"]
        theta = float(cv.get("theta_deg", 30.0))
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
                x1=cx, y1=cy, x2=cx, y2=cy + float(cv["gravity_N"]["float"]) * scale,
                label=f"G = {_format_number_clean(cv['gravity_N']['float'], 2)} N",
                tone="info",
            ),
            VectorArrowItem(
                x1=cx, y1=cy, x2=round(cx + dx_par * g_par * scale, 1), y2=round(cy + dy_par * g_par * scale, 1),
                label=f"G∥ = {_format_number_clean(g_par, 2)} N",
                tone="focal",
            ),
            VectorArrowItem(
                x1=cx, y1=cy, x2=round(cx + dx_n * n_val * scale, 1), y2=round(cy + dy_n * n_val * scale, 1),
                label=f"N = {_format_number_clean(n_val, 2)} N",
                tone="ok",
            ),
        ]
        if f_val > 1e-6:
            vectors.append(
                VectorArrowItem(
                    x1=cx, y1=cy, x2=round(cx - dx_par * f_val * scale, 1), y2=round(cy - dy_par * f_val * scale, 1),
                    label=f"f = {_format_number_clean(f_val, 2)} N",
                    tone="risk",
                )
            )
        spec = VectorForceDiagramSpec(
            title_zh=title,
            view_box=[320.0, 220.0],
            vectors=vectors,
            angles=[
                VectorAngleItem(cx=cx, cy=cy, r=28.0, start_deg=0.0, end_deg=theta, label=f"θ={int(theta)}°")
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
            title = "SymPy Verified 2×2 Matrix Transform" if is_en else "SymPy 核验二阶矩阵变换与特征值"
            spec = MatrixGridTransformSpec(
                title_zh=title,
                matrix_2x2=[[float(mat[0][0]), float(mat[0][1])], [float(mat[1][0]), float(mat[1][1])]],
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
    api_key = str(getattr(cfg, "api_key", "") or "").strip()
    if binding in {"ollama", "vllm", "lmstudio", "local", "llama_cpp", "local_llama"}:
        return True
    return bool(api_key)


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


def _derive_lecture_title(req: CustomLectureRequest, facts: VerifiedFactSheet) -> str:
    is_en = req.language == "en"
    raw_source = (
        req.question_text.strip()
        or (req.pdf_context.title.strip() if req.pdf_context else "")
        or req.image_description.strip()
        or (req.pdf_context.excerpt_text.strip() if req.pdf_context else "")
    )
    first_line = _strip_cot_and_internal_ids(raw_source.splitlines()[0] if raw_source else "")
    if first_line:
        return _truncate_preserving_math(first_line, 28)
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
    en_t, zh_t = domain_titles.get(facts.solver_domain, ("Custom Problem Walkthrough", "定制白板精讲"))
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
        title=_strip_cot_and_internal_ids(ctx.title.strip()) or (
            f"Source PDF · p.{base_page}" if req.language == "en" else f"原书参考 · 第 {base_page} 页"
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
    summary = (
        f"{title} — {final_ans}"
        if final_ans
        else (facts.verification_summary or title)
    )
    variant_hint = (
        f"Generate an isomorphic practice variant preserving the {facts.solver_domain} structure with fresh numerical parameters."
        if is_en
        else f"保留本题的解题结构与易错拐点，替换具体数值或边界条件生成一道同构巩固变式题。"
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
        if step_role == "inflection" and cv.get("derivative"):
            deriv = str(cv["derivative"])
            deriv_fac = str(cv.get("derivative_factored") or "").strip()
            variants = [deriv.replace(" ", ""), f"f'(x)={deriv}"]
            if deriv_fac and deriv_fac != deriv:
                variants.extend([deriv_fac, deriv_fac.replace(" ", "")])
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_deriv",
                kc_id=kc_id,
                question_zh=(
                    "10s inflection check: What is the first derivative f'(x)?"
                    if is_en
                    else "10 秒拐点微测：先别往下看，原函数的一阶导数 f'(x) 等于什么？"
                ),
                expected_answer_canonical=deriv,
                accepted_variants=variants,
                sympy_expr=deriv,
                praise_zh="导数求得非常准确，接下来直接令导数为 0 即可锁定驻点！" if not is_en else "Spot on! Now set f'(x)=0 to pinpoint critical points.",
                gentle_nudge_zh="逐项按幂函数求导法则检查系数与次数变化。" if not is_en else "Check each term's power rule coefficient and exponent.",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        crits = cv.get("critical_points") or []
        if crits:
            first_c = crits[0]
            ans = str(first_c["y"])
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_extrema",
                kc_id=kc_id,
                question_zh=(
                    f"10s check: Substituting critical point x = {first_c['x']}, what is f({first_c['x']})?"
                    if is_en
                    else f"10 秒快检：将驻点 x = {first_c['x']} 代回原函数，函数值 f({first_c['x']}) 是多少？"
                ),
                expected_answer_canonical=ans,
                accepted_variants=[ans, _format_number_clean(float(first_c["y_float"]), 4)],
                sympy_expr=ans,
                praise_zh="代回无误，极值点坐标已经牢牢锁住！" if not is_en else "Exact value confirmed!",
                gentle_nudge_zh="把驻点横坐标代回原函数 f(x)（注意不是代回导函数）。" if not is_en else "Substitute back into original f(x), not f'(x).",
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
                accepted_variants=[val, _format_number_clean(float(cv.get("definite_value_float", 0.0)), 4)],
                sympy_expr=val,
                praise_zh="上下限代入精准无误！" if not is_en else "Exact definite integral verified!",
                gentle_nudge_zh="核对上限代入值减去下限代入值的符号。" if not is_en else "Double-check F(upper) minus F(lower).",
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
                praise_zh="判别式精确无误，根的个数和形式立刻明朗！" if not is_en else "Correct discriminant!",
                gentle_nudge_zh="注意常数项 c 和一次项系数 b 的正负号。" if not is_en else "Watch the signs of b and c.",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        if roots:
            canon = ", ".join(str(r["exact"]) for r in roots)
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_roots",
                kc_id=kc_id,
                question_zh=(
                    "10s check: What are the exact roots of this equation?"
                    if is_en
                    else "10 秒快检：写出该方程的精确解（多个根用逗号分隔）："
                ),
                expected_answer_canonical=canon,
                accepted_variants=[canon, *(str(r["exact"]) for r in roots)],
                praise_zh="解集完整精确！" if not is_en else "All roots match!",
                gentle_nudge_zh="检查因式分解后每个因式等于 0 对应的解。" if not is_en else "Check each factor set to zero.",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )

    if facts.sympy_verified and domain == "physics_mechanics":
        if step_role == "inflection":
            gp = cv["parallel_component_N"]
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_gpar",
                kc_id=kc_id,
                question_zh=(
                    "10s inflection check: What is the gravity component along the incline (in N)?"
                    if is_en
                    else "10 秒拐点微测：重力沿斜面向下的分力 mg sinθ 是多少牛（N）？"
                ),
                expected_answer_canonical=str(gp["exact"]),
                accepted_variants=[str(gp["exact"]), _format_number_clean(float(gp["float"]), 3)],
                sympy_expr=str(gp["exact"]),
                praise_zh="沿斜面分力分解完全正确！" if not is_en else "Force projection spot on!",
                gentle_nudge_zh="平行斜面用 sinθ，垂直斜面用 cosθ，切勿弄反。" if not is_en else "Parallel uses sin(θ), normal uses cos(θ).",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        acc = cv["acceleration_m_s2"]
        return WhiteboardQuickCheckSpec(
            check_id=f"{frame_id}_qc_acc",
            kc_id=kc_id,
            question_zh=(
                "10s check: What is the block's acceleration a along the incline (m/s²)?"
                if is_en
                else "10 秒快检：物体沿斜面的加速度 a 是多少（单位 m/s²）？"
            ),
            expected_answer_canonical=str(acc["exact"]),
            accepted_variants=[str(acc["exact"]), _format_number_clean(float(acc["float"]), 3)],
            sympy_expr=str(acc["exact"]),
            praise_zh="牛顿第二定律列式与数值完全吻合！" if not is_en else "Verified acceleration confirmed!",
            gentle_nudge_zh="用合外力 F_合 = G∥ - f 除以质量 m 再核对一遍。" if not is_en else "Compute a = (G_parallel - f) / m.",
            anchor_frame_id=frame_id,
            anchor_block_id=board_id,
        )

    if facts.sympy_verified and domain == "physics_circuit":
        if step_role == "inflection":
            r_ext = cv["R_ext_ohm"]
            return WhiteboardQuickCheckSpec(
                check_id=f"{frame_id}_qc_rext",
                kc_id=kc_id,
                question_zh=(
                    "10s inflection check: What is the equivalent external resistance R_ext (Ω)?"
                    if is_en
                    else "10 秒拐点微测：外电路的等效电阻 R_外 是多少欧（Ω）？"
                ),
                expected_answer_canonical=str(r_ext["exact"]),
                accepted_variants=[str(r_ext["exact"]), _format_number_clean(float(r_ext["float"]), 3)],
                sympy_expr=str(r_ext["exact"]),
                praise_zh="等效电阻一步到位！" if not is_en else "Equivalent resistance exact!",
                gentle_nudge_zh="并联阻值满足 1/R_并 = 1/R1 + 1/R2，串联直接相加。" if not is_en else "Parallel adds reciprocals; series adds directly.",
                anchor_frame_id=frame_id,
                anchor_block_id=board_id,
            )
        i_tot = cv["I_total_A"]
        return WhiteboardQuickCheckSpec(
            check_id=f"{frame_id}_qc_curr",
            kc_id=kc_id,
            question_zh=(
                "10s check: What is the total circuit current I (in A)?"
                if is_en
                else "10 秒快检：闭合电路的总电流 I 是多少安（A）？"
            ),
            expected_answer_canonical=str(i_tot["exact"]),
            accepted_variants=[str(i_tot["exact"]), _format_number_clean(float(i_tot["float"]), 3)],
            sympy_expr=str(i_tot["exact"]),
            praise_zh="干路电流计算精准无误！" if not is_en else "Total current exact!",
            gentle_nudge_zh="别漏掉电源内阻 r：I = E / (R_外 + r)。" if not is_en else "Include internal resistance r: I = E / (R_ext + r).",
            anchor_frame_id=frame_id,
            anchor_block_id=board_id,
        )

    # Conceptual Socratic quick check
    return WhiteboardQuickCheckSpec(
        check_id=f"{frame_id}_qc_concept",
        kc_id=kc_id,
        question_zh=(
            "10s reflection: In one phrase, what is the key condition or causal link in this step?"
            if is_en
            else "10 秒概念快检：用一句话说出这一步最关键的成立条件或因果关系："
        ),
        expected_answer_canonical="核心条件与因果机制" if not is_en else "key condition and causal mechanism",
        accepted_variants=[],
        praise_zh="抓住了概念的本质脉络！" if not is_en else "You captured the core mechanism!",
        gentle_nudge_zh="回顾板书中加粗的前提条件，再对比反例。" if not is_en else "Re-read the highlighted precondition on the board.",
        anchor_frame_id=frame_id,
        anchor_block_id=board_id,
    )


def _format_verified_derivation_markdown(
    facts: VerifiedFactSheet,
    language: CustomLectureLanguage,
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
        if cv.get("kind") in ("definite_integral", "indefinite_integral"):
            expr_tex = cv.get("expression_latex", "")
            anti_tex = cv.get("antiderivative_latex", "")
            if cv.get("kind") == "definite_integral":
                lo, hi, val_tex = cv["lower"], cv["upper"], cv["definite_value_latex"]
                step_md = (
                    f"### Step-by-Step Symbolic Integration\n"
                    f"1. **Antiderivative**: $F(x) = {anti_tex}$\n"
                    f"2. **Apply limits** $[{lo}, {hi}]$:\n"
                    f"$$\\int_{{{lo}}}^{{{hi}}} ({expr_tex})\\,dx = F({hi}) - F({lo}) = {val_tex}$$"
                    if is_en
                    else f"### 分步求积（SymPy 精确核验）\n"
                    f"1. **求原函数**：$F(x) = {anti_tex}$\n"
                    f"2. **代入上下限** $[{lo}, {hi}]$：\n"
                    f"$$\\int_{{{lo}}}^{{{hi}}} ({expr_tex})\\,dx = F({hi}) - F({lo}) = {val_tex}$$"
                )
            else:
                step_md = (
                    f"$$\\int ({expr_tex})\\,dx = {anti_tex} + C$$"
                )
            pitfall_md = (
                "### Pitfall Check\n- Verify the derivative $F'(x)$ matches the integrand and check the sign of $F(b)-F(a)$."
                if is_en
                else "### 易错点与逆向验算\n- 求完原函数后反向求导核对 $F'(x)$ 是否还原被积函数；注意上限减下限的符号。"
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
                ("Local Minimum" if nature == "local_min" else ("Local Maximum" if nature == "local_max" else "Stationary Point"))
                if is_en
                else ("极小值点" if nature == "local_min" else ("极大值点" if nature == "local_max" else "驻点"))
            )
            crit_lines.append(
                f"- $x = {p['x_latex']}$：$f({p['x_latex']}) = {p['y_latex']}$，$f''({p['x_latex']}) = {p['d2_at_x']}$ → **{tag}**"
            )
        crit_block = "\n".join(crit_lines) if crit_lines else ("- No real stationary points." if is_en else "- 无实数驻点，函数全局单调。")
        if is_en:
            step_md = (
                f"### SymPy Verified Derivative & Critical Points\n"
                f"1. **Original function**: $f(x) = {f_tex}$\n"
                f"2. **First derivative**: $f'(x) = {d1_display}$\n"
                f"3. **Second derivative**: $f''(x) = {d2_tex}$\n"
                f"4. **Solve $f'(x)=0$**:\n{crit_block}"
            )
            pitfall_md = (
                "### Pitfall Check\n"
                "- Always substitute critical $x$ back into the **original** $f(x)$ (not $f'(x)$) to obtain extrema values.\n"
                "- If a closed interval is given, compare interior extrema against both endpoints."
            )
        else:
            step_md = (
                f"### 导数与极值点精确推导\n"
                f"1. **原函数**：$f(x) = {f_tex}$\n"
                f"2. **一阶导数**：$f'(x) = {d1_display}$\n"
                f"3. **二阶导数判别**：$f''(x) = {d2_tex}$\n"
                f"4. **令 $f'(x) = 0$ 得驻点与极值**：\n{crit_block}"
            )
            pitfall_md = (
                "### 高频易错点核查\n"
                "- **切勿代错式子**：求极值时必须把驻点代回**原函数** $f(x)$，而不是代回导函数 $f'(x)$。\n"
                "- **区间最值别漏端点**：若题目限定闭区间 $[a, b]$，需将极值与端点值 $f(a), f(b)$ 统一比较。"
            )
        return step_md, pitfall_md

    if domain == "algebra":
        if cv.get("kind") == "system":
            sols = cv.get("solutions") or []
            sol_lines = "\n".join(f"- $x = {s['x_latex']},\\; y = {s['y_latex']}$" for s in sols) or "- 无解"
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
        disc_line = (f"\n- **判别式**：$\\Delta = {disc}$" if (disc is not None and not is_en) else (f"\n- **Discriminant**: $\\Delta = {disc}$" if disc is not None else ""))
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
        g_par = cv["parallel_component_N"]
        n_f = cv["normal_force_N"]
        f_f = cv["friction_force_N"]
        acc = cv["acceleration_m_s2"]
        th = int(cv["theta_deg"])
        extra = ""
        if cv.get("v_bottom_m_s"):
            vb = cv["v_bottom_m_s"]
            ts = cv["t_slide_s"]
            extra = (
                f"\n5. **Kinematics along incline**: $v = {vb['latex']}\\,\\text{{m/s}}$ ($\approx {vb['float']}$), $t = {ts['latex']}\\,\\text{{s}}$ ($\approx {ts['float']}$)"
                if is_en
                else f"\n5. **运动学延伸**：底端速度 $v = {vb['latex']}\\,\\text{{m/s}}$（≈ {vb['float']} m/s），下滑时间 $t = {ts['latex']}\\,\\text{{s}}$（≈ {ts['float']} s）"
            )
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
        lines.append(f"\n> {'Image details' if is_en else '题图信息'}：{img_clean}")
    if pdf_clean and pdf_clean != q_clean:
        lines.append(f"\n> {'Source excerpt' if is_en else '原文摘录'}：{_truncate_preserving_math(pdf_clean, 280)}")
    return "\n".join(lines)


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
    step_md, pitfall_md = _format_verified_derivation_markdown(facts, req.language)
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

    sympy_chart = None if req.data_saver_mode else _build_sympy_micro_chart(facts, req.language, frame_id="cf2")
    frames: list[WhiteboardLessonFrame] = []

    if req.pace_mode == "fast_45s":
        # Strictly 3 crisp frames (~15s each = 45s)
        frame_specs: list[tuple[str, LessonPhaseLiteral, str, str, str, bool, Literal["none", "inflection", "final"]]] = [
            (
                "cf1", "p1_hook",
                "破题与条件锁定" if not is_en else "Problem Framing",
                intro_md,
                (
                    f"45 秒速通第一幕：先把题干关键条件和目标锁死。{facts.verification_summary}"
                    if not is_en
                    else f"45-second express frame 1: Lock onto the given conditions and target. {facts.verification_summary}"
                ),
                False, "none",
            ),
            (
                "cf2", "p2_build",
                "核心一步推导" if not is_en else "Core Verified Step",
                step_md,
                (
                    f"第二幕直击核心算式：严格按公式代入求解，结果已经过符号引擎逐项核验。"
                    if not is_en
                    else "Frame 2 hits the core derivation directly with exact symbolic verification."
                ),
                True, "none",
            ),
            (
                "cf3", "p3_l0_demo",
                "结论与避坑速记" if not is_en else "Takeaway & Pitfall",
                f"{conclusion_md}\n\n{pitfall_md}",
                (
                    f"最后一幕收尾定格：{final_ans or '记住条件与结论的对应关系'}，考场遇到同构题直接套用。"
                    if not is_en
                    else f"Final takeaway: {final_ans or 'Keep the governing conditions and pitfalls in mind'}."
                ),
                False, "none",
            ),
        ]
    elif req.pace_mode == "standard":
        # 4 complete derivation frames
        frame_specs = [
            (
                "cf1", "p1_hook",
                "题意拆解与模型识别" if not is_en else "Problem & Model Identification",
                intro_md,
                (
                    f"我们先看题干给出了哪些已知量、要求解什么目标，明确背后的核心模型。"
                    if not is_en
                    else "Let us first extract the givens, identify the target unknown, and select the governing model."
                ),
                False, "none",
            ),
            (
                "cf2", "p2_build",
                "主干公式与精确求解" if not is_en else "Core Equations & Exact Solving",
                step_md,
                (
                    f"这一步进入主干推导。{facts.verification_summary}"
                    if not is_en
                    else f"Now we carry out the main derivation. {facts.verification_summary}"
                ),
                True, "none",
            ),
            (
                "cf3", "p2_build",
                "易错点辨析与验算" if not is_en else "Pitfalls & Sanity Verification",
                pitfall_md,
                (
                    "拿到答案别急着收笔，我们用反向代入或极限特例核查最容易丢分的坑点。"
                    if not is_en
                    else "Before finishing, let us check the highest-frequency traps and verify boundary behavior."
                ),
                False, "final",
            ),
            (
                "cf4", "p3_l0_demo",
                "方法总结与同构迁移" if not is_en else "Synthesis & Transfer",
                conclusion_md,
                (
                    f"最后用一句话把整道题装进口袋：{final_ans or '紧扣条件、模型、验算三步闭环'}。"
                    if not is_en
                    else f"To wrap up: {final_ans or 'Follow the model-solve-verify loop on isomorphic variants'}."
                ),
                False, "none",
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
                "cf1", "p1_hook",
                "苏格拉底破题发问" if not is_en else "Socratic Problem Framing",
                intro_md,
                (
                    "先停两秒观察题干：如果让你给这道题找一个突破口，你会先抓住哪一个条件？"
                    if not is_en
                    else "Pause for a moment: which condition in the stem gives you the cleanest entry point?"
                ),
                False, "none",
            ),
            (
                "cf2", "p2_build",
                "关键拐点 · 微停顿思考" if not is_en else "Inflection Point · Micro-Pause",
                pause_md,
                (
                    "这里就是整道题的第一个分水岭。请暂停 10 秒，先自己动手试算中间关键量，再核对。"
                    if not is_en
                    else "Here is the first turning point. Take 10 seconds to compute the key intermediate quantity yourself."
                ),
                False, "inflection",
            ),
            (
                "cf3", "p2_build",
                "精确推导与图像核验" if not is_en else "Exact Derivation & Visual Check",
                step_md,
                (
                    f"揭晓核心推导步骤并对照核验数据：{facts.verification_summary}"
                    if not is_en
                    else f"Now let us walk through the exact verified derivation. {facts.verification_summary}"
                ),
                True, "none",
            ),
            (
                "cf4", "p2_build",
                "反例辨析与 10 秒快检" if not is_en else "Trap Check & 10s Checkpoint",
                pitfall_md,
                (
                    "最容易踩雷的地方在这里。完成下面这步 10 秒小测，确认你已经彻底跨过这个坑。"
                    if not is_en
                    else "Here is the classic trap. Complete the 10-second checkpoint to confirm mastery."
                ),
                False, "final",
            ),
            (
                "cf5", "p3_l0_demo",
                "迁移收束与变式预告" if not is_en else "Closure & Isomorphic Transfer",
                conclusion_md,
                (
                    f"做得好！整道题的关键结论是 {final_ans or '由底层机制一步步推得'}，接下来可以直接收编错题或刷同构变式。"
                    if not is_en
                    else f"Well done! Key result: {final_ans or 'grounded in first principles'}. You are ready for an isomorphic variant."
                ),
                False, "none",
            ),
        ]

    for idx, (fid, phase, kp_title, md_body, spoken_txt, attach_chart, qc_role) in enumerate(frame_specs, start=1):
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
                tone="pitfall" if "易错" in kp_title or "Pitfall" in kp_title or "Trap" in kp_title else "neutral",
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

        target_ms = 14_500 if req.pace_mode == "fast_45s" else (18_000 if req.pace_mode == "standard" else 20_000)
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

    total_ms = sum(f.narration.duration_ms for f in frames)
    estimated_minutes = 0.8 if req.pace_mode == "fast_45s" else max(1.0, round(total_ms / 60000.0, 1))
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
        persistent_visual=None if req.data_saver_mode else sympy_chart,
        pinned_lab=None,
        feynman_intuition_zh=facts.verification_summary or title,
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
            f"Exactly {default_f} frames (fast 45-second express walkthrough: framing -> core verified step -> final takeaway)."
            if is_en
            else f"严格输出 {default_f} 幕（45 秒速通：破题锁条件 → 核心一步推导 → 结论与避坑速记），每幕精炼直击重点。"
        ),
        "standard": (
            f"{min_f}-{max_f} frames (default {default_f}): full derivation covering framing, main steps, pitfall verification, and synthesis."
            if is_en
            else f"输出 {min_f}–{max_f} 幕（推荐 {default_f} 幕）：完整推导，涵盖破题建模、主干推导、易错验算与总结迁移。"
        ),
        "socratic": (
            f"{min_f}-{max_f} frames (default {default_f}): include an inflection micro-pause frame and at least one 10-second quick_check anchor."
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
        '"quick_check": null | {"question": "...", "expected_answer": "...", "praise": "...", "nudge": "..."}}'
        "]}\n"
        "CRITICAL GROUNDING RULE: Whenever verified_facts.sympy_verified is true, ALL numerical values, "
        "derivatives, roots, coordinates, forces, currents, and final answers MUST match verified_facts EXACTLY. "
        "Never alter or hallucinate numbers. When sympy_verified is false, NEVER claim symbolic calculation verification."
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

    title_raw = _strip_cot_and_internal_ids(str(parsed.get("title") or ""))
    title = _truncate_preserving_math(title_raw, 32) if title_raw else _derive_lecture_title(req, facts)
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

    sympy_chart = None if req.data_saver_mode else _build_sympy_micro_chart(facts, req.language, frame_id="cf2")
    built_frames: list[WhiteboardLessonFrame] = []
    combined_student_text: list[str] = []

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

        kp_raw = _strip_cot_and_internal_ids(str(item.get("keypoint") or item.get("keypoint_zh") or ""))
        md_raw = _strip_cot_and_internal_ids(str(item.get("board_markdown") or ""))
        spoken_raw = _strip_cot_and_internal_ids(str(item.get("spoken_narration") or item.get("spoken_narration_zh") or kp_raw))
        if not kp_raw or not md_raw:
            return None

        combined_student_text.extend([kp_raw, md_raw, spoken_raw])

        kp_clean = _truncate_preserving_math(norm_fn(kp_raw), 28)
        md_clean = _truncate_preserving_math(norm_fn(md_raw), 2400)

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
        if isinstance(raw_qc, Mapping):
            q_txt = _strip_cot_and_internal_ids(str(raw_qc.get("question") or ""))
            ans_raw = raw_qc.get("expected_answer")
            if q_txt and ans_raw is not None and str(ans_raw).strip():
                check_id = f"{fid}_qc"
                qc_spec = WhiteboardQuickCheckSpec(
                    check_id=check_id,
                    kc_id=kp_id,
                    question_zh=norm_fn(q_txt),
                    expected_answer_canonical=str(ans_raw).strip(),
                    praise_zh=norm_fn(
                        _strip_cot_and_internal_ids(str(raw_qc.get("praise") or ("回答正确！" if not is_en else "Correct!")))
                    ),
                    gentle_nudge_zh=norm_fn(
                        _strip_cot_and_internal_ids(
                            str(raw_qc.get("nudge") or ("结合板书关键式再核对一遍。" if not is_en else "Check the board derivation again."))
                        )
                    ),
                    anchor_frame_id=fid,
                    anchor_block_id=board_id,
                )
                blocks.append(QuickCheckAnchorBlock(id=f"{fid}_qc_anchor", check_id=check_id, prompt=qc_spec.question_zh))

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

    # Iron Law #6: Reject LLM output that degraded into long English prose on a Chinese prompt
    if not is_en and _looks_like_degraded_english_prose("\n".join(combined_student_text)):
        logger.warning("CustomLecture rejected LLM output: degraded into English prose on zh prompt")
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
        if final_ans and final_ans not in full_board and len(built_frames) >= 2:
            sol_frame = built_frames[1]
            verified_note = BoardMarkdownBlock(
                id=f"{sol_frame.frame_id}_verified_fact_note",
                markdown=norm_fn(f"**{'SymPy Verified Anchor' if is_en else 'SymPy 精确核验锚点'}**：{facts.verification_summary}"),
                tone="neutral",
            )
            built_frames[1] = sol_frame.model_copy(
                update={"blocks": [*sol_frame.blocks, verified_note]}
            )

    intuition = _strip_cot_and_internal_ids(str(parsed.get("feynman_intuition") or "")) or facts.verification_summary or title
    raw_sq = parsed.get("suggested_questions")
    suggested = (
        [_strip_cot_and_internal_ids(str(q)) for q in raw_sq if str(q).strip()][:3]
        if isinstance(raw_sq, list)
        else []
    )
    total_ms = sum(f.narration.duration_ms for f in built_frames)
    estimated_minutes = 0.8 if req.pace_mode == "fast_45s" else max(1.0, round(total_ms / 60000.0, 1))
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
        persistent_visual=None if req.data_saver_mode else sympy_chart,
        pinned_lab=None,
        feynman_intuition_zh=norm_fn(intuition),
        suggested_questions_zh=suggested,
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
        max_tokens = 1800 if req.data_saver_mode or req.pace_mode == "fast_45s" else 3000

        try:
            if hasattr(client, "complete_messages"):
                call_res = client.complete_messages(
                    [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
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
