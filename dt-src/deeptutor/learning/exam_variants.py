"""Deterministic 3-variant examiner-shell preview generator for mastered STEM items.

Pure, zero-LLM, zero-I/O structured generator producing 3 non-duplicate exam
variant previews (change point / opening move / common trap + difficulty &
question-type tags) across Math, Physics, Chemistry, and Biology in ZH/EN with
safe KaTeX validation.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.learning.lesson_phase import discipline_from_subject
from deeptutor.learning.models import DisciplineFamily

VariantDifficulty = Literal["foundation", "standard", "challenge"]
VariantQuestionType = Literal[
    "calculation",
    "parameter_range",
    "inverse_design",
    "proof_boundary",
    "graph_experiment",
]

_DIFFICULTY_LABELS: dict[Literal["zh", "en"], dict[VariantDifficulty, str]] = {
    "zh": {
        "foundation": "基础变式",
        "standard": "高频考法",
        "challenge": "压轴拉分",
    },
    "en": {
        "foundation": "Core Variant",
        "standard": "High-Yield Exam",
        "challenge": "Stretch Variant",
    },
}

_QUESTION_TYPE_LABELS: dict[Literal["zh", "en"], dict[VariantQuestionType, str]] = {
    "zh": {
        "calculation": "计算求解",
        "parameter_range": "含参临界",
        "inverse_design": "逆向设问",
        "proof_boundary": "边界辨析",
        "graph_experiment": "图像与实验",
    },
    "en": {
        "calculation": "Computation",
        "parameter_range": "Parameter Bounds",
        "inverse_design": "Inverse Setup",
        "proof_boundary": "Boundary & Proof",
        "graph_experiment": "Graph & Lab",
    },
}

_SCRIPT_STYLE_BLOCK_RE = re.compile(
    r"<\s*(script|style)\b[^>]*>[\s\S]*?<\s*/\s*\1\s*>",
    re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(
    r"</?(?:script|style|iframe|object|embed|svg|math|img|video|audio|br|hr|div|span|strong|em|code|pre|table|tr|td|th|ul|ol|li|h[1-6]|form|input|button|textarea|select|link|meta|body|html|head)\b(?:\s+[^<>$]*)?/?>"
    r"|</?(?:a|b|i|u|s|p)\b(?:\s+[a-zA-Z_:][-a-zA-Z0-9_:.]*\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s<>\"'$]+))*\s*/?>"
    r"|</?[a-zA-Z][a-zA-Z0-9-]{1,15}(?:\s+[a-zA-Z_:][-a-zA-Z0-9_:.]*\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s<>\"'$]+))+\s*/?>",
    re.IGNORECASE,
)
_DANGEROUS_SCHEME_RE = re.compile(r"(?i)\b(?:javascript|vbscript|data)\s*:")
_FENCED_BLOCK_RE = re.compile(
    r"(```|~~~)\s*([A-Za-z0-9_+-]*)\s*\r?\n?([\s\S]*?)(?:\1|$)",
    re.IGNORECASE,
)
_DROP_FENCE_LANGS = frozenset(
    {
        "json",
        "jsonc",
        "json5",
        "yaml",
        "yml",
        "xml",
        "html",
        "js",
        "javascript",
        "ts",
        "typescript",
        "py",
        "python",
        "sql",
        "sh",
        "bash",
        "csv",
    }
)
_RAW_FENCE_MARKER_RE = re.compile(r"```[A-Za-z0-9_+-]*|~~~[A-Za-z0-9_+-]*")
_MD_HEADING_PREFIX_RE = re.compile(r"(?m)^\s*#{1,6}\s+")
_MD_BLOCKQUOTE_BULLET_RE = re.compile(r"(?m)^\s*(?:>+\s+|[-*+]\s+)")
_MD_BOLD_RE = re.compile(r"\*\*([^*\n]+?)\*\*|__([^_\n]+?)__")
_MD_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_MD_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((?:[^()\n]|\([^()\n]*\))+\)")
_CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_RAW_JSON_KV_RE = re.compile(
    r"""['"](?:variant_id|variant_index|title|change_point|opening_move|common_trap|difficulty|question_type|preview_prompt|variants|exam_variants|first_step|pitfall|sample_shell|prompt|cards|items)['"]\s*:""",
    re.IGNORECASE,
)
_RAW_JSON_OBJECT_RE = re.compile(
    r"""\{\s*['"][A-Za-z0-9_ -]{1,40}['"]\s*:\s*[\s\S]*?\}"""
    r"""|\[\s*\{\s*['"][A-Za-z0-9_ -]{1,40}['"]\s*:[\s\S]*?\]""",
)
_LATEX_BEGIN_END_RE = re.compile(r"\\(begin|end)\s*\{([A-Za-z*]+)\}")
_LATEX_CTRL_CMD_RE = re.compile(
    r"^(?:frac|fbox|forall|flat|frown"
    r"|tfrac|to|theta|tanh|tan|textbf|textit|textrm|textsf|texttt|text|therefore|thickapprox|times|tilde|tiny|triangleleft|triangleright|triangle|tau|top"
    r"|beta|begin|bar|binom|boldsymbol|bold|boxed|big|Big|bigg|Bigg|bot|bullet"
    r"|nabla|neq|newline|nu|notin|not|ni|natural"
    r"|rho|right|rangle|rceil|rfloor|rightarrow|Rightarrow|rightharpoonup|rm)\b"
)
_UNPACK_WRAPPER_KEYS: tuple[str, ...] = (
    "variants",
    "exam_variants",
    "items",
    "cards",
    "data",
    "results",
    "result",
)
_INTERNAL_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:(?:diag|ldr)\.)?(?:j_math|h_math|u_calc|u_linalg|u_prob|j_phys|h_phys|j_chem|h_chem|h_bio)"
    r"(?:\.[a-z0-9_]+)*"
    r"|(?<![A-Za-z0-9_])(?:p1_hook|p2_build|p3_l0_demo|p4_l1_scaffold|p5_l2_transfer|m0_patch|paused_qna)(?![A-Za-z0-9_])"
    r"|(?<![A-Za-z0-9_])(?:L0|L1|L2|KST|BKT|FSRS|ZPD|OATutor)(?![A-Za-z0-9_])"
    r"|(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_STEM_KEYWORDS = frozenset({"monoton", "eigen", "u_calc.u01", "u_calc.u02", "u_linalg", "u_prob", "j_math", "h_math"})
_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_NORM_RE = re.compile(r"[\s,.;:!?，。；：！？、·\-—_()（）\[\]【】\"'`]+")


class ExamVariantItem(BaseModel):
    """One concise examiner-shell variant preview card."""

    model_config = ConfigDict(extra="forbid")

    variant_id: str = Field(min_length=1, max_length=64)
    variant_index: Literal[1, 2, 3]
    title: str = Field(min_length=2, max_length=120)
    change_point: str = Field(min_length=4, max_length=280)
    opening_move: str = Field(min_length=4, max_length=280)
    common_trap: str = Field(min_length=4, max_length=280)
    difficulty: VariantDifficulty
    question_type: VariantQuestionType
    difficulty_label: str = Field(min_length=1, max_length=40)
    question_type_label: str = Field(min_length=1, max_length=48)
    preview_prompt: str = Field(default="", max_length=320)


class ExamVariantPreviewDeck(BaseModel):
    """Structured 3-variant preview deck generated deterministically for a STEM topic."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=1, max_length=160)
    subject_id: str = Field(default="", max_length=64)
    discipline_family: DisciplineFamily = "math"
    language: Literal["zh", "en"] = "zh"
    source_kc_id: str = Field(default="", max_length=96)
    variants: list[ExamVariantItem] = Field(min_length=3, max_length=3)
    dedup_verified: bool = True


def _count_math_delimiters(text: str) -> tuple[int, int]:
    """Return ``(unescaped_double_dollar_count, unescaped_single_dollar_count)``."""
    double_count = 0
    single_count = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\":
            i += 2 if i + 1 < n else 1
            continue
        if text[i] == "$":
            if i + 1 < n and text[i + 1] == "$":
                double_count += 1
                i += 2
            else:
                single_count += 1
                i += 1
            continue
        i += 1
    return double_count, single_count


def _math_spans_have_balanced_braces(text: str) -> bool:
    """Verify every ``$...$`` or ``$$...$$`` math span has balanced curly braces."""
    i = 0
    n = len(text)
    in_math = False
    delim_len = 0
    brace_depth = 0
    while i < n:
        if text[i] == "\\":
            i += 2 if i + 1 < n else 1
            continue
        if text[i] == "$":
            is_double = i + 1 < n and text[i + 1] == "$"
            token_len = 2 if is_double else 1
            if not in_math:
                in_math = True
                delim_len = token_len
                brace_depth = 0
                i += token_len
                continue
            if token_len == delim_len:
                if brace_depth != 0:
                    return False
                in_math = False
                delim_len = 0
                i += token_len
                continue
        if in_math:
            if text[i] == "{":
                brace_depth += 1
            elif text[i] == "}":
                brace_depth -= 1
                if brace_depth < 0:
                    return False
        i += 1
    return not in_math and brace_depth == 0


def _has_balanced_bracket_math_and_envs(text: str) -> bool:
    """Verify ``\\(...\\)``, ``\\[...\\]``, and ``\\begin{...}...\\end{...}`` pair cleanly."""
    i = 0
    n = len(text)
    in_paren = False
    in_bracket = False
    while i < n:
        if text[i] == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt == "\\":
                i += 2
                continue
            if nxt == "(":
                if in_paren or in_bracket:
                    return False
                in_paren = True
                i += 2
                continue
            if nxt == ")":
                if not in_paren:
                    return False
                in_paren = False
                i += 2
                continue
            if nxt == "[":
                if in_paren or in_bracket:
                    return False
                in_bracket = True
                i += 2
                continue
            if nxt == "]":
                if not in_bracket:
                    return False
                in_bracket = False
                i += 2
                continue
        i += 1
    if in_paren or in_bracket:
        return False

    env_stack: list[str] = []
    for match in _LATEX_BEGIN_END_RE.finditer(text):
        kind, env_name = match.group(1), match.group(2)
        if kind == "begin":
            env_stack.append(env_name)
        else:
            if not env_stack or env_stack[-1] != env_name:
                return False
            env_stack.pop()
    return not env_stack


def has_balanced_latex(text: str) -> bool:
    """Return True when unescaped ``$``/``$$``, ``\\(\\)``/``\\[\\]``, math braces, and envs are balanced."""
    s = str(text or "")
    dbl, sgl = _count_math_delimiters(s)
    if dbl % 2 != 0 or sgl % 2 != 0:
        return False
    return _math_spans_have_balanced_braces(s) and _has_balanced_bracket_math_and_envs(s)


def _find_unclosed_math_start(text: str) -> int | None:
    """Return index of an unclosed ``$``/``$$`` opener, or None when delimiters pair cleanly."""
    i = 0
    n = len(text)
    in_math = False
    delim_len = 0
    open_pos: int | None = None
    while i < n:
        if text[i] == "\\":
            i += 2 if i + 1 < n else 1
            continue
        if text[i] == "$":
            is_double = i + 1 < n and text[i + 1] == "$"
            token_len = 2 if is_double else 1
            if not in_math:
                in_math = True
                delim_len = token_len
                open_pos = i
                i += token_len
                continue
            if token_len == delim_len:
                in_math = False
                delim_len = 0
                open_pos = None
                i += token_len
                continue
        i += 1
    return open_pos if in_math else None


def _looks_like_json_payload(text: str) -> bool:
    stripped = str(text or "").strip()
    if not stripped:
        return False
    if _RAW_JSON_KV_RE.search(stripped):
        return True
    if (
        stripped.startswith(("{", "["))
        and ":" in stripped
        and ('"' in stripped or "'" in stripped)
    ):
        return True
    return False


def _strip_embedded_json_blobs(text: str) -> str:
    """Strip balanced or truncated JSON / single-quoted dict objects or arrays."""
    n = len(text)
    out: list[str] = []
    i = 0
    while i < n:
        ch = text[i]
        if ch in "{[" and re.match(
            r"""[\[{]\s*(?:\{\s*)?['"][A-Za-z0-9_ -]{1,48}['"]\s*:""",
            text[i : i + 80],
        ):
            depth = 0
            quote_char = ""
            j = i
            while j < n:
                c = text[j]
                if quote_char:
                    if c == "\\":
                        j += 2
                        continue
                    if c == quote_char:
                        quote_char = ""
                else:
                    if c in ('"', "'"):
                        quote_char = c
                    elif c in "{[":
                        depth += 1
                    elif c in "}]":
                        depth -= 1
                        if depth == 0:
                            j += 1
                            break
                j += 1
            out.append(" ")
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _strip_markdown_inline_outside_math(text: str) -> str:
    parts = re.split(r"(\$\$[^$]+\$\$|\$[^$\n]+\$)", text)
    cleaned_parts: list[str] = []
    for part in parts:
        if part.startswith("$") and part.endswith("$") and len(part) >= 2:
            cleaned_parts.append(part)
        else:
            p = _MD_LINK_RE.sub(r"\1", part)
            p = _MD_INLINE_CODE_RE.sub(r"\1", p)
            p = p.replace("`", "")
            p = _MD_BOLD_RE.sub(lambda m: m.group(1) or m.group(2) or "", p)
            cleaned_parts.append(p)
    return "".join(cleaned_parts)


def _strip_markdown_and_json_artifacts(text: str) -> str:
    """Remove raw Markdown/JSON code fences, Markdown wrappers, and JSON envelope leakage."""
    raw = str(text or "")
    if not raw:
        return ""

    def _replace_fence(match: re.Match[str]) -> str:
        lang_tag = (match.group(2) or "").strip().lower()
        body = (match.group(3) or "").strip()
        if lang_tag in _DROP_FENCE_LANGS or _looks_like_json_payload(body):
            return " "
        return f" {body} "

    cleaned = _FENCED_BLOCK_RE.sub(_replace_fence, raw)
    cleaned = _RAW_FENCE_MARKER_RE.sub(" ", cleaned)
    cleaned = _MD_HEADING_PREFIX_RE.sub("", cleaned)
    cleaned = _MD_BLOCKQUOTE_BULLET_RE.sub("", cleaned)
    cleaned = _strip_markdown_inline_outside_math(cleaned)
    cleaned = _strip_embedded_json_blobs(cleaned)
    cleaned = _RAW_JSON_OBJECT_RE.sub(" ", cleaned)
    if _looks_like_json_payload(cleaned):
        return ""
    return cleaned


def ensure_safe_latex(text: Any, *, max_len: int = 280) -> str:
    """Sanitize untrusted text into clean, KaTeX-safe prose without raw HTML, fences, JSON, or broken ``$``."""
    if text is None or isinstance(text, (dict, list, tuple, set)):
        return ""
    raw = _CTRL_CHAR_RE.sub("", str(text))
    raw = _strip_markdown_and_json_artifacts(raw)
    raw = _SCRIPT_STYLE_BLOCK_RE.sub("", raw)
    raw = _HTML_TAG_RE.sub("", raw)
    raw = _DANGEROUS_SCHEME_RE.sub("", raw)
    cleaned = _WHITESPACE_RE.sub(" ", raw).strip()
    if not cleaned or _looks_like_json_payload(cleaned):
        return ""

    if len(cleaned) > max_len:
        # Trim cleanly without bisecting `$...$` or `$$...$$`.
        end = max_len
        if (
            end > 0
            and cleaned[end - 1] == "$"
            and end < len(cleaned)
            and cleaned[end] == "$"
        ):
            end -= 1
        cut = cleaned[:end]
        unclosed = _find_unclosed_math_start(cut)
        if unclosed is not None:
            cut = cut[:unclosed]
        cleaned = cut.rstrip()

    if not has_balanced_latex(cleaned):
        unclosed = _find_unclosed_math_start(cleaned)
        if unclosed is not None and has_balanced_latex(cleaned[:unclosed]):
            tail = cleaned[unclosed:].replace("$$", "").replace("$", "")
            cleaned = (cleaned[:unclosed] + tail).strip()
        if not has_balanced_latex(cleaned):
            # Neutralize stray math delimiters & broken LaTeX envs so KaTeX never errors.
            cleaned = cleaned.replace("$$", "").replace("$", "")
            cleaned = cleaned.replace("\\(", "").replace("\\)", "").replace("\\[", "").replace("\\]", "")
            cleaned = _LATEX_BEGIN_END_RE.sub("", cleaned)
            cleaned = _WHITESPACE_RE.sub(" ", cleaned)
    return cleaned.strip()


def _strip_internal_codes_outside_math(text: str) -> str:
    parts = re.split(r"(\$\$[^$]+\$\$|\$[^$\n]+\$)", text)
    sanitized_parts: list[str] = []
    for part in parts:
        if part.startswith("$") and part.endswith("$"):
            sanitized_parts.append(part)
        else:
            sanitized_parts.append(_INTERNAL_CODE_RE.sub("", part))
    return _WHITESPACE_RE.sub(" ", "".join(sanitized_parts)).strip()


def _sanitize_topic_label(topic: str, language: Literal["zh", "en"]) -> str:
    raw = ensure_safe_latex(topic, max_len=96)
    cleaned = _strip_internal_codes_outside_math(raw).strip(" -·:：，,.;；")
    if cleaned:
        return cleaned
    return "核心考点" if language == "zh" else "Core Concept"


def _fingerprint(text: str) -> str:
    return _PUNCT_NORM_RE.sub("", str(text or "").casefold())


@dataclass(frozen=True)
class _VariantTemplate:
    slug: str
    difficulty: VariantDifficulty
    question_type: VariantQuestionType
    title_zh: str
    change_point_zh: str
    opening_move_zh: str
    common_trap_zh: str
    preview_prompt_zh: str
    title_en: str
    change_point_en: str
    opening_move_en: str
    common_trap_en: str
    preview_prompt_en: str


@dataclass(frozen=True)
class _TopicVariantPack:
    pack_id: str
    discipline: DisciplineFamily
    keywords: tuple[str, ...]
    variants: tuple[_VariantTemplate, _VariantTemplate, _VariantTemplate]


_TOPIC_PACKS: tuple[_TopicVariantPack, ...] = (
    # ── Math: Limits & Indeterminate Forms ──
    _TopicVariantPack(
        pack_id="math_limits",
        discipline="math",
        keywords=(
            "极限",
            "洛必达",
            "等价无穷小",
            "不定型",
            "limit",
            "l'hopital",
            "lhopital",
            "infinitesimal",
            "u_calc.u01",
        ),
        variants=(
            _VariantTemplate(
                slug="limit_param_inv",
                difficulty="standard",
                question_type="parameter_range",
                title_zh="已知极限反求参数",
                change_point_zh="不再直接求极限值，而是给定极限等于非零常数，反推分子/分母中的未知参数 $a, b$。",
                opening_move_zh="先用「分母趋于 $0$ 且极限存在 $\\Rightarrow$ 分子必趋于 $0$」列第一个方程，再用泰勒展开对齐主部系数。",
                common_trap_zh="直接套等价无穷小替换加减项中的局部因子，导致高阶项抵消信息丢失。",
                preview_prompt_zh="已知 $\\lim_{x\\to 0}\\frac{e^{ax}-1-bx}{x^2}=2$，求参数 $a, b$。",
                title_en="Inverse Parameter from Limit",
                change_point_en="Instead of evaluating a limit directly, the finite limit is given and you solve for unknown parameters $a, b$.",
                opening_move_en="Use zero-denominator cancellation first to get one equation, then match lowest-order Taylor terms.",
                common_trap_en="Substituting equivalent infinitesimals inside a sum/difference where leading terms cancel.",
                preview_prompt_en="Given $\\lim_{x\\to 0}\\frac{e^{ax}-1-bx}{x^2}=2$, determine $a$ and $b$.",
            ),
            _VariantTemplate(
                slug="limit_one_sided_piecewise",
                difficulty="standard",
                question_type="proof_boundary",
                title_zh="分段/绝对值左右极限辨析",
                change_point_zh="在极限点引入 $|x-x_0|$ 或 $e^{1/x}$ 分段结构，考查左右极限是否同时存在且相等。",
                opening_move_zh="把 $x\\to x_0^+$ 与 $x\\to x_0^-$ 拆开分别化简符号，再比较两侧极限值。",
                common_trap_zh="忽略单侧趋近方向直接消去绝对值或对 $e^{1/x}$ 统一按 $\\infty$ 处理。",
                preview_prompt_zh="讨论 $\\lim_{x\\to 0}\\frac{e^{1/x}-1}{e^{1/x}+1}$ 与 $\\lim_{x\\to 0}\\frac{|x|}{x}$ 是否存在。",
                title_en="One-Sided & Piecewise Boundary",
                change_point_en="Introduces $|x-x_0|$ or $e^{1/x}$ so left and right limits may diverge or disagree.",
                opening_move_en="Split explicitly into $x\\to x_0^+$ and $x\\to x_0^-$, simplify signs, and compare both sides.",
                common_trap_en="Dropping absolute value bars or treating $e^{1/x}$ identically from both sides.",
                preview_prompt_en="Determine whether $\\lim_{x\\to 0}\\frac{e^{1/x}-1}{e^{1/x}+1}$ exists.",
            ),
            _VariantTemplate(
                slug="limit_power_exp_transform",
                difficulty="challenge",
                question_type="calculation",
                title_zh="$1^\\infty$ 幂指型综合转化",
                change_point_zh="把普通分式极限包装成底数趋于 $1$、指数趋于无穷的幂指函数 $[1+u(x)]^{v(x)}$。",
                opening_move_zh="先改写为 $\\exp\\{\\lim v(x)\\ln[1+u(x)]\\}$，转化为乘积型极限再提取主部。",
                common_trap_zh="先把底数单独取极限当成 $1$，误把 $1^\\infty$ 直接写成 $1$。",
                preview_prompt_zh="计算 $\\lim_{x\\to 0}(\\cos x + a\\sin x)^{1/x^2}$ 在何种 $a$ 下收敛。",
                title_en="Exponential $1^\\infty$ Indeterminate Form",
                change_point_en="Wraps the limit in an exponential form $[1+u(x)]^{v(x)}$ where base $\\to 1$ and exponent $\\to \\infty$.",
                opening_move_en="Rewrite as $\\exp\\{\\lim v(x)\\ln[1+u(x)]\\}$ and expand $\\ln(1+u)$ carefully.",
                common_trap_en="Taking the limit of the base alone first and wrongly concluding $1^\\infty = 1$.",
                preview_prompt_en="Find $a$ so $\\lim_{x\\to 0}(\\cos x + a\\sin x)^{1/x^2}$ is finite and compute it.",
            ),
        ),
    ),
    # ── Math: Derivatives / Monotonicity / Mean Value Theorem ──
    _TopicVariantPack(
        pack_id="math_derivatives",
        discipline="math",
        keywords=(
            "导数",
            "极值",
            "单调",
            "中值定理",
            "拉格朗日",
            "罗尔",
            "切线",
            "derivative",
            "monoton",
            "extrema",
            "mean value",
            "tangent",
            "u_calc.u02",
        ),
        variants=(
            _VariantTemplate(
                slug="deriv_param_monotone",
                difficulty="standard",
                question_type="parameter_range",
                title_zh="含参单调性与极值点个数",
                change_point_zh="给原函数加入参数 $a$，要求分类讨论 $f'(x)=0$ 根的位置及单调区间变化。",
                opening_move_zh="先写定义域，再因式分解 $f'(x)$，按临界参数值分段画符号表。",
                common_trap_zh="忘记把根与定义域边界（如 $x>0$）比较，或漏检验驻点两侧导数是否变号。",
                preview_prompt_zh="讨论 $f(x)=x\\ln x - ax$ 在 $(0,+\\infty)$ 上的极值点个数。",
                title_en="Parametric Monotonicity & Extrema",
                change_point_en="Adds a parameter $a$ so the sign changes of $f'(x)$ depend on parameter thresholds.",
                opening_move_en="State the domain first, factor $f'(x)$, and build sign intervals per parameter regime.",
                common_trap_en="Forgetting domain constraints (e.g. $x>0$) or assuming $f'(x_0)=0$ guarantees an extremum.",
                preview_prompt_en="Classify the extrema of $f(x)=x\\ln x - ax$ on $(0,+\\infty)$ as $a$ varies.",
            ),
            _VariantTemplate(
                slug="deriv_aux_mvt",
                difficulty="challenge",
                question_type="proof_boundary",
                title_zh="构造辅助函数证中值等式",
                change_point_zh="题干把结论隐藏成含 $f(\\xi), f'(\\xi)$ 的混合等式，需要逆推原函数形态。",
                opening_move_zh="把 $\\xi$ 换回 $x$ 凑积分因子（如乘 $e^{kx}$ 或 $x^n$），构造 $F(x)$ 后验证端点条件。",
                common_trap_zh="只验证 $F(a)=F(b)$ 却未交代闭区间连续、开区间可导的前提条件。",
                preview_prompt_zh="已知 $f$ 在 $[a,b]$ 连续、$(a,b)$ 可导，构造辅助函数证明存在 $\\xi$ 使 $f'(\\xi)+f(\\xi)=0$。",
                title_en="Auxiliary Function & MVT Proof",
                change_point_en="Hides Rolle/Lagrange structure inside a mixed identity involving $f(\\xi)$ and $f'(\\xi)$.",
                opening_move_en="Replace $\\xi$ by $x$, find an integrating factor (such as $e^{kx}$), and verify endpoint equalities.",
                common_trap_en="Skipping explicit verification of continuity on $[a,b]$ and differentiability on $(a,b)$.",
                preview_prompt_en="Construct $F(x)$ to prove $f'(\\xi)+f(\\xi)=0$ for some $\\xi\\in(a,b)$.",
            ),
            _VariantTemplate(
                slug="deriv_tangent_external",
                difficulty="foundation",
                question_type="inverse_design",
                title_zh="过曲线外一点求切线条数",
                change_point_zh="把「在点 $P$ 处的切线」偷换成「过点 $P$ 的切线」，点 $P$ 未必是切点。",
                opening_move_zh="设切点为 $(x_0, f(x_0))$，写出切线方程后代入已知点坐标，转为方程根的个数问题。",
                common_trap_zh="直接把已知点横坐标代进 $f'(x)$ 当斜率，漏掉切点未知这一关键前提。",
                preview_prompt_zh="过点 $(0, -2)$ 向曲线 $y=x^3-3x$ 可作几条切线？",
                title_en="Tangents Through an External Point",
                change_point_en="Shifts from tangent 'at point $P$' to tangents 'passing through $P$', where $P$ may not lie on the curve.",
                opening_move_en="Let $(x_0, f(x_0))$ be the unknown tangency point, plug $P$ into the tangent line, and count roots in $x_0$.",
                common_trap_en="Plugging $P$'s $x$-coordinate directly into $f'(x)$ as if $P$ were the point of tangency.",
                preview_prompt_en="How many tangent lines to $y=x^3-3x$ pass through $(0,-2)$?",
            ),
        ),
    ),
    # ── Math: Integrals ──
    _TopicVariantPack(
        pack_id="math_integrals",
        discipline="math",
        keywords=("积分", "换元", "分部", "牛顿-莱布尼茨", "定积分", "integral", "antiderivative", "substitution"),
        variants=(
            _VariantTemplate(
                slug="int_symmetry_interval",
                difficulty="foundation",
                question_type="calculation",
                title_zh="对称区间奇偶性与周期化简",
                change_point_zh="被积函数形式复杂，但积分上下限关于 $0$ 或 $\\pi/2$ 对称，暗藏抵消结构。",
                opening_move_zh="先拆分奇偶项或作区间再现换元 $t = a+b-x$，把原积分与换元式相加消元。",
                common_trap_zh="一上来硬做分部积分，或者忘了在定积分换元时同步改写上下限。",
                preview_prompt_zh="利用区间对称性计算 $\\int_{-1}^{1} \\frac{x^3 + \\cos x}{1+x^2}\\,dx$。",
                title_en="Symmetry & King's Property Shortcut",
                change_point_en="Complicates the integrand while giving symmetric bounds where odd parts vanish or pair up.",
                opening_move_en="Split odd/even terms or substitute $t=a+b-x$ and add the two copies before integrating.",
                common_trap_en="Forcing raw integration by parts or forgetting to transform the definite bounds.",
                preview_prompt_en="Evaluate $\\int_{-1}^{1}\\frac{x^3+\\cos x}{1+x^2}\\,dx$ using interval symmetry.",
            ),
            _VariantTemplate(
                slug="int_upper_limit_deriv",
                difficulty="standard",
                question_type="inverse_design",
                title_zh="变上限积分求导与反解函数",
                change_point_zh="把积分嵌在方程或极限中，积分上下限本身含 $x$ 或复合函数 $g(x)$。",
                opening_move_zh="先把被积函数里与积分变量无关的 $x$ 提到积分号外，再用链式法则对上下限分别求导。",
                common_trap_zh="直接对含 $x$ 的被积函数求导却没先分离 $x$，或漏乘上限导数 $g'(x)$。",
                preview_prompt_zh="设 $F(x)=\\int_{0}^{x^2} (x-t)f(t)\\,dt$，求 $F'(x)$。",
                title_en="Variable-Limit Integral Differentiation",
                change_point_en="Embeds $x$ both in the integration limit $g(x)$ and inside the integrand.",
                opening_move_en="Pull $x$-only factors outside the integral first, then differentiate with the chain rule on bounds.",
                common_trap_en="Differentiating straight into the integrand without separating $x$ or dropping $g'(x)$.",
                preview_prompt_en="Compute $F'(x)$ for $F(x)=\\int_{0}^{x^2}(x-t)f(t)\\,dt$.",
            ),
            _VariantTemplate(
                slug="int_improper_convergence",
                difficulty="challenge",
                question_type="proof_boundary",
                title_zh="瑕点/无穷限反常积分敛散性",
                change_point_zh="积分区间内部暗藏无界瑕点，考查是否能直接套牛顿-莱布尼茨公式。",
                opening_move_zh="先扫描区间内所有分母为零的点拆分瑕积分，再用 $p$-积分比较法判别敛散。",
                common_trap_zh="忽略区间内部瑕点直接代入上下限求差，算出看似有限的错误数值。",
                preview_prompt_zh="判断 $\\int_{-1}^{1} \\frac{1}{x^2}\\,dx$ 与 $\\int_{0}^{1}\\frac{1}{x^p}\\,dx$ 的敛散性。",
                title_en="Hidden Singularity & Improper Convergence",
                change_point_en="Hides an interior singularity inside $[a,b]$ so naive Fundamental Theorem evaluation fails.",
                opening_move_en="Scan for interior discontinuities, split at each singularity, and test via $p$-integral comparison.",
                common_trap_en="Blindly applying $F(b)-F(a)$ across a blow-up point and getting a bogus finite value.",
                preview_prompt_en="Test convergence of $\\int_{-1}^{1}\\frac{1}{x^2}\\,dx$ and $\\int_{0}^{1}x^{-p}\\,dx$.",
            ),
        ),
    ),
    # ── Math: Linear Algebra ──
    _TopicVariantPack(
        pack_id="math_linalg",
        discipline="math",
        keywords=("矩阵", "秩", "特征值", "线性无关", "行列式", "向量组", "matrix", "rank", "eigen", "determinant", "u_linalg"),
        variants=(
            _VariantTemplate(
                slug="la_param_solution_struct",
                difficulty="standard",
                question_type="parameter_range",
                title_zh="含参线性方程组解的结构讨论",
                change_point_zh="在增广矩阵中放入参数 $\\lambda$，同时考查无解、唯一解、无穷多解三类分界。",
                opening_move_zh="只做初等行变换化为行阶梯形，对比系数矩阵秩 $r(A)$ 与增广矩阵秩 $r(A|\\mathbf{b})$。",
                common_trap_zh="解方程组时误做列变换改变未知数顺序，或漏检验令主元为零的临界 $\\lambda$。",
                preview_prompt_zh="讨论参数 $\\lambda$ 取何值时方程组 $A(\\lambda)\\mathbf{x}=\\mathbf{b}$ 无解或有无穷多解。",
                title_en="Parametric Linear System Solution Regimes",
                change_point_en="Embeds a parameter $\\lambda$ so no-solution, unique, and infinite-solution regimes all occur.",
                opening_move_en="Use row operations only to reach echelon form, then compare $\\operatorname{rank}(A)$ vs $\\operatorname{rank}(A|\\mathbf{b})$.",
                common_trap_en="Using column operations on an augmented system or skipping values of $\\lambda$ that zero a pivot.",
                preview_prompt_en="Determine all $\\lambda$ for which $A(\\lambda)\\mathbf{x}=\\mathbf{b}$ is inconsistent or underdetermined.",
            ),
            _VariantTemplate(
                slug="la_eigen_diagonalize",
                difficulty="challenge",
                question_type="proof_boundary",
                title_zh="重特征值下的可对角化判别",
                change_point_zh="特征多项式出现重根，不能直接下结论可对角化，必须比较代数重数与几何重数。",
                opening_move_zh="先求特征值及重数，再对重特征值 $\\lambda_0$ 计算 $n - r(\\lambda_0 E - A)$ 看线性无关特征向量个数。",
                common_trap_zh="误把「存在重特征值」当成「一定不可对角化」，忽略实对称矩阵等例外。",
                preview_prompt_zh="已知矩阵 $A$ 有二重特征值 $\\lambda=2$，求参数 $k$ 使 $A$ 可相似对角化。",
                title_en="Diagonalizability with Repeated Eigenvalues",
                change_point_en="Introduces a repeated eigenvalue where algebraic multiplicity alone cannot settle diagonalizability.",
                opening_move_en="Compare geometric multiplicity $n - \\operatorname{rank}(\\lambda_0 I - A)$ against algebraic multiplicity.",
                common_trap_en="Assuming a repeated eigenvalue automatically makes a matrix non-diagonalizable.",
                preview_prompt_en="Find $k$ so that matrix $A$ with repeated eigenvalue $\\lambda=2$ is diagonalizable.",
            ),
            _VariantTemplate(
                slug="la_block_rank_identity",
                difficulty="standard",
                question_type="inverse_design",
                title_zh="抽象矩阵秩与逆矩阵构造",
                change_point_zh="不给具体数字元素，只给矩阵多项式方程（如 $A^2-3A+2E=O$），反求逆矩阵或特征值。",
                opening_move_zh="把矩阵多项式配凑出 $(A-cE)B = kE$ 的乘积形态，立刻读出逆矩阵与秩不等式。",
                common_trap_zh="把实数乘法性质套到矩阵上，误由 $AB=O$ 推出 $A=O$ 或 $B=O$。",
                preview_prompt_zh="已知 $A^2-2A-3E=O$，证明 $A+2E$ 可逆并写出其逆矩阵表达式。",
                title_en="Abstract Matrix Polynomial Inversion",
                change_point_en="Hides matrix entries and gives only a polynomial identity such as $A^2-2A-3I=0$.",
                opening_move_en="Factor into $(A-cI)B = kI$ to read off the inverse directly without entries.",
                common_trap_en="Canceling matrices like scalars or inferring $A=0$ or $B=0$ from $AB=0$.",
                preview_prompt_en="Given $A^2-2A-3I=0$, prove $A+2I$ is invertible and express $(A+2I)^{-1}$.",
            ),
        ),
    ),
    # ── Math: Probability & Bayes ──
    _TopicVariantPack(
        pack_id="math_prob",
        discipline="math",
        keywords=("概率", "贝叶斯", "条件概率", "独立", "期望", "方差", "正态", "bayes", "probability", "conditional", "u_prob"),
        variants=(
            _VariantTemplate(
                slug="prob_bayes_reverse",
                difficulty="standard",
                question_type="inverse_design",
                title_zh="观测结果反推原因（贝叶斯逆概率）",
                change_point_zh="题干给出「已观测到阳性/次品结果」，要求反推来自某一渠道的后验概率。",
                opening_move_zh="先列出完备事件组画概率树，用全概率公式算分母 $P(B)$，再把目标分支放分子。",
                common_trap_zh="把 $P(A|B)$ 与 $P(B|A)$ 写反，或遗漏低基础率（先验概率）权重。",
                preview_prompt_zh="已知检测灵敏度 $95\\%$、假阳性率 $2\\%$，若某人检出阳性，求真实患病概率。",
                title_en="Posterior Reversal via Bayes' Rule",
                change_point_en="Flips causality: given an observed test result $B$, compute the posterior probability of cause $A$.",
                opening_move_en="Partition the sample space with a probability tree, sum total probability $P(B)$, then divide.",
                common_trap_en="Confusing $P(A|B)$ with $P(B|A)$ or neglecting the base-rate prior $P(A)$.",
                preview_prompt_en="Given $95\\%$ sensitivity and $2\\%$ false-positive rate, find $P(\\text{disease}\\mid +)$.",
            ),
            _VariantTemplate(
                slug="prob_indep_vs_disjoint",
                difficulty="foundation",
                question_type="proof_boundary",
                title_zh="独立性与互斥性概念辨析",
                change_point_zh="把「互斥」与「独立」混放进同一条件判断，考查 $P(AB)$ 与 $P(A\\cup B)$ 的关系。",
                opening_move_zh="立刻写出两个硬判据：互斥是 $P(AB)=0$，独立是 $P(AB)=P(A)P(B)$，代入检验。",
                common_trap_zh="直觉把「互不影响（独立）」和「不能同时发生（互斥）」画等号。",
                preview_prompt_zh="若 $P(A)>0, P(B)>0$，判断 $A, B$ 能否同时既互斥又相互独立。",
                title_en="Independence vs Mutual Exclusivity",
                change_point_en="Tests whether events with nonzero probability can be both mutually exclusive and independent.",
                opening_move_en="Write both definitions side by side: disjoint means $P(AB)=0$, independent means $P(AB)=P(A)P(B)$.",
                common_trap_en="Equating 'no overlap' (disjoint) with 'no statistical influence' (independent).",
                preview_prompt_en="If $P(A)>0$ and $P(B)>0$, can $A$ and $B$ be both disjoint and independent?",
            ),
            _VariantTemplate(
                slug="prob_linear_expectation_var",
                difficulty="challenge",
                question_type="calculation",
                title_zh="非独立随机变量之和的期望与方差",
                change_point_zh="去掉「相互独立」条件，要求计算 $E(aX+bY)$ 与 $D(aX-bY)$。",
                opening_move_zh="期望线性性始终成立；算方差前先检查协方差 $\\operatorname{Cov}(X,Y)$ 是否为零，再用 $D(aX-bY)=a^2D(X)+b^2D(Y)-2ab\\operatorname{Cov}(X,Y)$。",
                common_trap_zh="把 $D(X-Y)$ 误写成 $D(X)-D(Y)$，或非独立时漏掉 $-2ab\\operatorname{Cov}(X,Y)$ 交叉项。",
                preview_prompt_zh="已知 $D(X)=4, D(Y)=9, \\rho_{XY}=0.5$，求 $D(2X-Y)$。",
                title_en="Variance of Correlated Linear Combinations",
                change_point_en="Drops independence between $X$ and $Y$ when asking for $\\operatorname{Var}(aX-bY)$.",
                opening_move_en="Keep expectation linear, then include $-2ab\\operatorname{Cov}(X,Y)$ in the variance expansion.",
                common_trap_en="Subtracting variances in $\\operatorname{Var}(X-Y)$ or dropping the covariance cross-term.",
                preview_prompt_en="Given $\\operatorname{Var}(X)=4, \\operatorname{Var}(Y)=9, \\rho_{XY}=0.5$, find $\\operatorname{Var}(2X-Y)$.",
            ),
        ),
    ),
    # ── Math: Quadratic / Absolute Value / Inequalities ──
    _TopicVariantPack(
        pack_id="math_algebra",
        discipline="math",
        keywords=("二次", "绝对值", "不等式", "韦达", "函数", "方程", "quadratic", "absolute", "inequality", "j_math", "h_math"),
        variants=(
            _VariantTemplate(
                slug="alg_leading_coeff_zero",
                difficulty="standard",
                question_type="parameter_range",
                title_zh="最高次系数含参的退化讨论",
                change_point_zh="二次项系数变成 $a-1$，原式在 $a=1$ 时退化为一次函数/一次不等式。",
                opening_move_zh="先单独检验最高次系数为零的情形，再对非零情形结合开口方向与判别式 $\\Delta$ 讨论。",
                common_trap_zh="上来直接算 $\\Delta \\le 0$，漏掉退化为一次恒成立或无解的边界点。",
                preview_prompt_zh="若 $(a-1)x^2 + 2(a-1)x - 4 < 0$ 对一切实数 $x$ 恒成立，求 $a$ 的范围。",
                title_en="Degenerate Leading-Coefficient Case",
                change_point_en="Places a parameter on the $x^2$ term so the quadratic degenerates to a linear expression at one value.",
                opening_move_en="Test the zero leading-coefficient boundary first, then apply opening direction and $\\Delta$ sign.",
                common_trap_en="Jumping straight to $\\Delta < 0$ and missing the valid linear-degenerate boundary case.",
                preview_prompt_en="Find all $a$ such that $(a-1)x^2 + 2(a-1)x - 4 < 0$ holds for all real $x$.",
            ),
            _VariantTemplate(
                slug="alg_interval_axis_shift",
                difficulty="standard",
                question_type="graph_experiment",
                title_zh="定区间动轴（或动区间定轴）最值",
                change_point_zh="把实数集上的最值收缩到闭区间 $[m, n]$，对称轴位置相对区间左右移动。",
                opening_move_zh="写出对称轴 $x = -\\frac{b}{2a}$，按对称轴在区间左侧、内部、右侧三类画出简图取端点或顶点。",
                common_trap_zh="直接拿顶点纵坐标当区间最值，忽略顶点根本不在闭区间内。",
                preview_prompt_zh="求 $f(x)=x^2-2ax+1$ 在闭区间 $[0, 2]$ 上的最小值表达式。",
                title_en="Moving Axis on a Closed Interval",
                change_point_en="Restricts optimization to $[m,n]$ while the symmetry axis shifts across the interval.",
                opening_move_en="Locate $x=-\\frac{b}{2a}$ and split into left, interior, and right cases relative to $[m,n]$.",
                common_trap_en="Returning the global vertex value even when the vertex lies outside $[m,n]$.",
                preview_prompt_en="Find the minimum of $f(x)=x^2-2ax+1$ on $[0,2]$ as a piecewise function of $a$.",
            ),
            _VariantTemplate(
                slug="alg_abs_geometry_inverse",
                difficulty="challenge",
                question_type="inverse_design",
                title_zh="绝对值几何意义反推参数范围",
                change_point_zh="由「求最小值」转为「存在解 / 恒成立」求参数边界，并把系数改成不等权重。",
                opening_move_zh="先用数轴距离或零点分段法画出折线拐点，把「存在解」转成 $m \\ge f_{\\min}$、「恒成立」转成 $m \\le f_{\\min}$。",
                common_trap_zh="混淆「存在解」与「恒成立」对应的不等号方向，或漏验证端点等号能否取到。",
                preview_prompt_zh="若不等式 $|x+2|+|x-4| \\le m$ 有实数解，求实数 $m$ 的取值范围。",
                title_en="Existence vs Universal Bound with $|x-c|$",
                change_point_en="Converts minimum-finding into an existence or 'for all $x$' parameter threshold question.",
                opening_move_en="Find the piecewise-linear vertex minimum on the number line, then match existence ($m\\ge f_{\\min}$) vs all-$x$ bounds.",
                common_trap_en="Reversing the inequality direction between 'there exists $x$' and 'for all $x$', or mishandling equality.",
                preview_prompt_en="Find all $m$ for which $|x+2|+|x-4|\\le m$ admits at least one real solution.",
            ),
        ),
    ),
    # ── Physics: Mechanics / Newton / Friction ──
    _TopicVariantPack(
        pack_id="phys_mechanics",
        discipline="physics",
        keywords=("牛顿", "受力", "斜面", "摩擦", "加速度", "力学", "连接体", "newton", "friction", "incline", "force"),
        variants=(
            _VariantTemplate(
                slug="phys_friction_reversal",
                difficulty="standard",
                question_type="proof_boundary",
                title_zh="静摩擦临界转向与滑动判别",
                change_point_zh="外力或斜面倾角连续变化，静摩擦力方向由沿斜面向上翻转为向下，甚至突破最大静摩擦。",
                opening_move_zh="先假设两物体相对静止求共同加速度，再反算所需静摩擦力并与 $\\mu N$ 比较判别是否打滑。",
                common_trap_zh="默认把静摩擦力直接按 $\\mu N$ 代入，或忽略摩擦力方向可随趋势反向。",
                preview_prompt_zh="斜面倾角 $\\theta$ 增大过程中，分析物块所受静摩擦力大小与方向的临界变化。",
                title_en="Static Friction Threshold & Reversal",
                change_point_en="Varies driving force or angle so static friction reverses sign or hits the $\\mu N$ slip threshold.",
                opening_move_en="Assume no-slip first to solve the required friction force, then compare its magnitude with $\\mu N$.",
                common_trap_en="Plugging $f=\\mu N$ blindly for static friction or locking its direction before checking tendency.",
                preview_prompt_en="Determine the critical angle $\\theta$ where static friction reverses and where slipping begins.",
            ),
            _VariantTemplate(
                slug="phys_connected_whole_isolate",
                difficulty="standard",
                question_type="calculation",
                title_zh="连接体「整体法+隔离法」内力求解",
                change_point_zh="由单物体改为两物块叠放/绳连体系，增问绳张力或接触面压力。",
                opening_move_zh="先对整体列牛顿第二定律求加速度 $a$，再隔离受力最少的单物体求内力。",
                common_trap_zh="对两物体加速度不等的分离瞬间仍硬套整体法，或遗漏牛顿第三定律的反作用力。",
                preview_prompt_zh="质量为 $m_1, m_2$ 的两物块在推力 $F$ 下共同加速，求两物块间的相互作用力。",
                title_en="Coupled Blocks: Whole-System + Isolation",
                change_point_en="Expands a single block into a coupled pair and asks for the internal tension or contact force.",
                opening_move_en="Apply $F_{\\text{net}}=(m_1+m_2)a$ to the whole system first, then isolate the simpler block for internal force.",
                common_trap_en="Applying whole-system acceleration when blocks have different accelerations or missing action-reaction pairs.",
                preview_prompt_en="Two blocks $m_1, m_2$ accelerate together under push $F$; find the contact force between them.",
            ),
            _VariantTemplate(
                slug="phys_v_t_graph_incline",
                difficulty="challenge",
                question_type="graph_experiment",
                title_zh="分段 $v\\text{-}t$ 图像反推受力与动摩擦因数",
                change_point_zh="隐去斜面角度或摩擦系数，只给上滑与下滑两段不同斜率的 $v\\text{-}t$ 图像。",
                opening_move_zh="从图像两段斜率分别读出 $a_上 = g\\sin\\theta + \\mu g\\cos\\theta$ 与 $a_下 = g\\sin\\theta - \\mu g\\cos\\theta$，两式相加减消元。",
                common_trap_zh="把速度为零的最高点误当成加速度为零，或漏掉速度反向后滑动摩擦力同步反向。",
                preview_prompt_zh="根据物块冲上斜面再滑回的 $v\\text{-}t$ 图像两段斜率，反求动摩擦因数 $\\mu$。",
                title_en="Inferring $\\mu$ from Piecewise $v\\text{-}t$ Slopes",
                change_point_en="Replaces explicit parameters with a two-segment $v\\text{-}t$ graph for sliding up and back down.",
                opening_move_en="Read $a_{\\text{up}}$ and $a_{\\text{down}}$ from the slopes and add/subtract the two Newton equations.",
                common_trap_en="Assuming acceleration is zero at the turnaround point or keeping friction direction unchanged on descent.",
                preview_prompt_en="From the upward and downward $v\\text{-}t$ slopes on an incline, solve for $\\mu$.",
            ),
        ),
    ),
    # ── Physics: Work-Energy & Momentum ──
    _TopicVariantPack(
        pack_id="phys_energy_momentum",
        discipline="physics",
        keywords=("动能", "机械能", "动量", "碰撞", "做功", "能量", "energy", "momentum", "collision", "work"),
        variants=(
            _VariantTemplate(
                slug="phys_collision_bounds",
                difficulty="standard",
                question_type="parameter_range",
                title_zh="弹性/完全非弹性碰撞的能量边界",
                change_point_zh="不指定碰撞类型，只问碰后速度或损失机械能的可能取值区间。",
                opening_move_zh="用动量守恒联立两个极端：机械能守恒（弹性）与共速（完全非弹性），夹出合法区间。",
                common_trap_zh="忘记检验「碰后不发生二次穿模」的速度顺序条件，或忽略动量的矢量正负号。",
                preview_prompt_zh="质量 $m$ 以 $v_0$ 撞击静止的 $2m$，求碰后两球速度及系统损失动能的可能范围。",
                title_en="Elastic vs Inelastic Collision Bounds",
                change_point_en="Leaves collision elasticity unspecified and asks for the admissible velocity or energy-loss range.",
                opening_move_en="Bracket the outcome using momentum conservation with elastic (zero loss) and sticking (max loss) limits.",
                common_trap_en="Forgetting non-penetration velocity order after impact or dropping vector signs in momentum.",
                preview_prompt_en="Mass $m$ at $v_0$ strikes stationary $2m$; bound the post-collision velocities and energy loss.",
            ),
            _VariantTemplate(
                slug="phys_work_energy_nonconservative",
                difficulty="standard",
                question_type="calculation",
                title_zh="含变力/摩擦路径的全程动能定理",
                change_point_zh="加入曲面轨道或变摩擦力，使牛顿定律分段求解极难，逼迫改用全程功能关系。",
                opening_move_zh="选定始末状态直接列 $W_{\\text{合}} = \\Delta E_k$，把重力做功按高度差算、摩擦力做功按路程或水平投影算。",
                common_trap_zh="把重力功和重力势能变化重复计入两次，或把滑动摩擦力的位移与路程混淆。",
                preview_prompt_zh="滑块沿粗糙圆弧滑下并压缩弹簧，用动能定理求弹簧最大弹性势能。",
                title_en="Full-Path Work-Energy with Friction",
                change_point_en="Introduces curved rough tracks where force integration is messy, favoring global work-energy.",
                opening_move_en="Pick clean initial/final states and write $W_{\\text{net}}=\\Delta E_k$, tracking path length for friction.",
                common_trap_en="Double-counting gravity work alongside $\\Delta U_g$, or using displacement instead of path length for friction.",
                preview_prompt_en="A block slides down a rough arc into a spring; find maximum stored spring energy.",
            ),
            _VariantTemplate(
                slug="phys_vertical_circle_critical",
                difficulty="challenge",
                question_type="proof_boundary",
                title_zh="竖直圆轨道「轻绳 vs 轻杆」临界切换",
                change_point_zh="把竖直圆周运动的轻绳模型换成轻杆或双轨约束，最高点最小速度阈值发生质变。",
                opening_move_zh="先判断轨道能否提供向上支持力：轻绳/单轨临界为 $v_{\\min}=\\sqrt{gR}$，轻杆/双轨临界为 $v_{\\min}=0$。",
                common_trap_zh="背诵单一结论，把 $\\sqrt{gR}$ 误套到轻杆或内外双轨情境中。",
                preview_prompt_zh="对比轻绳与轻杆拉小球通过竖直圆轨道最高点时，最低点所需最小初速度。",
                title_en="Vertical Circle: String vs Rigid Rod",
                change_point_en="Swaps a string/inner-track constraint for a rigid rod, changing the top-point speed threshold.",
                opening_move_en="Check whether upward normal force is possible: $v_{\\min}=\\sqrt{gR}$ for string vs $v_{\\min}=0$ for rod.",
                common_trap_en="Memorizing $\\sqrt{gR}$ and applying it blindly to a rigid rod or two-sided track.",
                preview_prompt_en="Compare minimum bottom speed to clear the top of a vertical circle for a string vs a rigid rod.",
            ),
        ),
    ),
    # ── Physics: Circuits & Electromagnetism ──
    _TopicVariantPack(
        pack_id="phys_em",
        discipline="physics",
        keywords=("电路", "欧姆", "电阻", "磁场", "洛伦兹", "电磁", "感应", "circuit", "ohm", "magnetic", "lorentz", "induction"),
        variants=(
            _VariantTemplate(
                slug="em_dynamic_circuit_internal_r",
                difficulty="standard",
                question_type="calculation",
                title_zh="含电源内阻的动态电路「串反并同」",
                change_point_zh="不再把电源当理想恒压源，加入内阻 $r$，滑动变阻器变化会联动路端电压。",
                opening_move_zh="按「局部电阻变化 $\\to$ 总电阻 $\\to$ 总电流 $I$ $\\to$ 路端电压 $U=E-Ir$ $\\to$ 支路」链条逐步推导。",
                common_trap_zh="忽略内阻分压导致误判路端电压不变，或把 $|\\Delta U/\\Delta I|$ 错认成外电阻而非内阻 $r$。",
                preview_prompt_zh="闭合电路中滑动变阻器阻值增大时，比较各电表示数变化量 $|\\Delta U/\\Delta I|$。",
                title_en="Dynamic Circuit with Internal Resistance",
                change_point_en="Adds non-zero internal resistance $r$, coupling terminal voltage $U=E-Ir$ to load changes.",
                opening_move_en="Trace strictly: branch $R \\to R_{\\text{tot}} \\to I_{\\text{tot}} \\to U=E-Ir \\to$ branch currents.",
                common_trap_en="Treating terminal voltage as constant or mistaking $|\\Delta U/\\Delta I|$ for external $R$ instead of $r$.",
                preview_prompt_en="As a rheostat increases in a real battery circuit, determine $|\\Delta U/\\Delta I|$ across meters.",
            ),
            _VariantTemplate(
                slug="em_bounded_lorentz_geometry",
                difficulty="challenge",
                question_type="graph_experiment",
                title_zh="有界磁场偏转角与临界相切半径",
                change_point_zh="把无限大匀强磁场截断成矩形或圆形有界区域，考查刚好不出界/刚好相切的几何临界。",
                opening_move_zh="先由 $qvB=m\\frac{v^2}{R}$ 写半径，再用「速度垂线交点定圆心 + 几何相切条件」画出临界轨迹。",
                common_trap_zh="把速度偏向角和圆心角弄混，或忘记检验带电粒子正负号对左手定则方向的影响。",
                preview_prompt_zh="带电粒子垂直射入宽为 $d$ 的匀强磁场，求粒子刚好不从右边界穿出的最大速度。",
                title_en="Bounded Magnetic Field Tangent Threshold",
                change_point_en="Truncates a uniform field into a strip or disk, creating a grazing-tangent escape criterion.",
                opening_move_en="Write $R=\\frac{mv}{qB}$, locate the orbit center via perpendiculars to $\\mathbf{v}$, and apply tangency geometry.",
                common_trap_en="Confusing deflection angle with chord angle or forgetting sign flip for negative charges.",
                preview_prompt_en="Find the maximum speed for a particle entering a field strip of width $d$ to exit on the same side.",
            ),
            _VariantTemplate(
                slug="em_induction_flux_energy",
                difficulty="standard",
                question_type="inverse_design",
                title_zh="导体棒切割磁感线的电荷量与焦耳热",
                change_point_zh="运动过程是非匀变速，无法直接用 $v=v_0+at$，改为考查总电荷量 $q$ 与回路总焦耳热 $Q$。",
                opening_move_zh="求电荷量优先用 $q=\\frac{\\Delta\\Phi}{R_{\\text{总}}}$（与过程细节无关），求总热量优先用能量守恒或动量定理。",
                common_trap_zh="用初速度瞬时电流乘时间算电荷量，或把单个电阻热量当成整个回路总热量。",
                preview_prompt_zh="导体棒在导轨上减速停下，求通过电阻的电荷量 $q$ 及指定电阻上产生的焦耳热。",
                title_en="Induced Charge $q$ & Joule Heat Split",
                change_point_en="Makes the bar motion non-uniform so kinematics fail, focusing on total charge $q$ and heat $Q$.",
                opening_move_en="Use $q=\\frac{\\Delta\\Phi}{R_{\\text{tot}}}$ for charge and energy conservation + resistance ratio for heat.",
                common_trap_en="Multiplying initial current by time or forgetting to split total heat across series/parallel resistors.",
                preview_prompt_en="A sliding rod decelerates to rest in a magnetic field; find total charge $q$ and resistor heat.",
            ),
        ),
    ),
    # ── Chemistry: Equations / Redox / Conservation ──
    _TopicVariantPack(
        pack_id="chem_equations",
        discipline="chemistry",
        keywords=("配平", "方程式", "氧化还原", "守恒", "离子方程", "化学式", "redox", "equation", "stoichiometry", "balancing"),
        variants=(
            _VariantTemplate(
                slug="chem_excess_limiting_ionic",
                difficulty="standard",
                question_type="parameter_range",
                title_zh="「少量 vs 过量」离子方程式切换",
                change_point_zh="反应物种类不变，只把「过量」改为「少量」，产物酸式盐/正盐或络合形态立刻改变。",
                opening_move_zh="按「以少定多」原则，先把少量反应物的系数定为 $1$，再按足量反应物配齐所有可反应离子。",
                common_trap_zh="忽略酸式盐中可继续反应的离子比例，或把难溶物、弱电解质错误拆成离子。",
                preview_prompt_zh="对比向 $\\text{Ca(HCO}_3)_2$ 溶液中滴加少量与过量 $\\text{NaOH}$ 溶液的离子方程式。",
                title_en="Limiting vs Excess Ionic Equation Shift",
                change_point_en="Keeps the same reactants but flips limiting vs excess amounts, changing product stoichiometry.",
                opening_move_en="Fix the limiting reactant coefficient at $1$ first, then react every eligible ion with the excess species.",
                common_trap_en="Splitting weak electrolytes/precipitates into ions or mis-scaling acidic-salt protons.",
                preview_prompt_en="Contrast the net ionic equations for limited vs excess $\\text{NaOH}$ added to $\\text{Ca(HCO}_3)_2$.",
            ),
            _VariantTemplate(
                slug="chem_redox_medium_balance",
                difficulty="challenge",
                question_type="calculation",
                title_zh="酸/碱性介质下的缺项氧化还原配平",
                change_point_zh="方程式故意隐去参与反应的 $\\text{H}^+ / \\text{OH}^-$ 和 $\\text{H}_2\\text{O}$，要求结合溶液酸碱性补齐。",
                opening_move_zh="先用化合价升降法配平氧化剂与还原剂，再用电荷守恒补 $\\text{H}^+$（酸性）或 $\\text{OH}^-$（碱性），最后用原子守恒配水。",
                common_trap_zh="在碱性介质中误写 $\\text{H}^+$，或漏算多元素同时变价时的总电子转移数。",
                preview_prompt_zh="在酸性介质中配平 $\\text{MnO}_4^- + \\text{Fe}^{2+} + \\square \\to \\text{Mn}^{2+} + \\text{Fe}^{3+} + \\square$。",
                title_en="Missing-Species Redox Balancing by Medium",
                change_point_en="Omits $\\text{H}^+$, $\\text{OH}^-$, and $\\text{H}_2\\text{O}$ so medium pH dictates how charge is balanced.",
                opening_move_en="Balance oxidation-number change first, restore charge with $\\text{H}^+$ (acidic) or $\\text{OH}^-$ (basic), then balance $\\text{H}_2\\text{O}$.",
                common_trap_en="Writing $\\text{H}^+$ in basic solution or miscounting total electrons when multiple atoms change state.",
                preview_prompt_en="Balance $\\text{MnO}_4^- + \\text{Fe}^{2+} \\to \\text{Mn}^{2+} + \\text{Fe}^{3+}$ in acidic solution.",
            ),
            _VariantTemplate(
                slug="chem_conservation_shortcut",
                difficulty="foundation",
                question_type="inverse_design",
                title_zh="多步串联反应的「守恒关系式」速解",
                change_point_zh="把单步反应拉长成 2–3 步工业转化流程，直接逐步算量极易出错。",
                opening_move_zh="锁定核心元素原子守恒或电子得失守恒，建立始态与终态的一步比例关系式。",
                common_trap_zh="忽略中途逸出气体、过滤损耗或副反应，误把非守恒原子当成全额转化。",
                preview_prompt_zh="由 $\\text{FeS}_2$ 经多步焙烧制 $\\text{H}_2\\text{SO}_4$，用硫原子守恒写出定量关系式。",
                title_en="Multi-Step Conservation Ratio Shortcut",
                change_point_en="Chains 2–3 industrial steps together where step-by-step stoichiometry invites arithmetic drift.",
                opening_move_en="Track one conserved element or net electron transfer from initial input straight to final product.",
                common_trap_en="Applying conservation across a step where side products or escaped gas carry away part of the atom.",
                preview_prompt_en="Write the sulfur-conservation ratio converting $\\text{FeS}_2$ through roasting into $\\text{H}_2\\text{SO}_4$.",
            ),
        ),
    ),
    # ── Chemistry: Equilibrium / pH / Hydrolysis ──
    _TopicVariantPack(
        pack_id="chem_equilibrium",
        discipline="chemistry",
        keywords=("平衡", "电离", "水解", "勒夏特列", "转化率", "pH", "equilibrium", "hydrolysis", "le chatelier"),
        variants=(
            _VariantTemplate(
                slug="chem_eq_const_v_vs_p",
                difficulty="standard",
                question_type="proof_boundary",
                title_zh="「恒容 vs 恒压」充入惰性气体的平衡移动",
                change_point_zh="同样是充入惰性气体，只改变容器条件为恒容或恒压，平衡移动方向截然不同。",
                opening_move_zh="用浓度商 $Q$ 判别而非凭直觉看总压：恒容充惰气各组分浓度不变（不移动），恒压充惰气等价减压。",
                common_trap_zh="看到「压强增大」就条件反射套勒夏特列原理，忽略分压与浓度是否真变了。",
                preview_prompt_zh="比较恒温恒容与恒温恒压下向 $\\text{N}_2+3\\text{H}_2\\rightleftharpoons 2\\text{NH}_3$ 充入 $\\text{Ar}$ 对平衡的影响。",
                title_en="Inert Gas: Constant Volume vs Constant Pressure",
                change_point_en="Adds an inert gas under constant $V$ vs constant $P$, giving opposite equilibrium responses.",
                opening_move_en="Evaluate reaction quotient $Q$ via partial concentrations: constant $V$ leaves $Q$ unchanged; constant $P$ dilutes.",
                common_trap_en="Equating higher total pressure with higher reactant partial pressure under constant volume.",
                preview_prompt_en="Compare adding $\\text{Ar}$ at constant $V$ vs constant $P$ to $\\text{N}_2+3\\text{H}_2\\rightleftharpoons 2\\text{NH}_3$.",
            ),
            _VariantTemplate(
                slug="chem_eq_k_graph_curve",
                difficulty="challenge",
                question_type="graph_experiment",
                title_zh="「先拐先平」速率-平衡双曲线判读",
                change_point_zh="把温度、压强和反应热 $\\Delta H$ 隐藏在「转化率-时间」或「百分含量-温度」折线图中。",
                opening_move_zh="先用「先拐先平数值大」锁定更高温度/压强，再看平台高度变化反推 $\\Delta H$ 正负与气体计量数差。",
                common_trap_zh="把未达平衡的动力学上升段误当成平衡状态来比较转化率。",
                preview_prompt_zh="根据不同温度下的产物百分含量-时间曲线，判断该反应 $\\Delta H$ 的正负号。",
                title_en="Kinetic vs Equilibrium Curve Reading",
                change_point_en="Encodes $\\Delta H$ and gas stoichiometry inside conversion-vs-time curves at two temperatures/pressures.",
                opening_move_en="Identify the faster-plateauing curve as higher $T$ or $P$, then compare equilibrium plateau heights.",
                common_trap_en="Reading the pre-equilibrium kinetic slope as if the system had already reached equilibrium.",
                preview_prompt_en="From two temperature curves of product yield vs time, determine the sign of $\\Delta H$.",
            ),
            _VariantTemplate(
                slug="chem_ion_charge_mass_balance",
                difficulty="standard",
                question_type="calculation",
                title_zh="混合溶液三大守恒（电荷/物料/质子）联立",
                change_point_zh="由单一盐溶液升级为酸碱恰好中和或半中和混合液，考查微粒浓度大小排序。",
                opening_move_zh="先判断溶质组成与酸碱性主导（电离强于水解还是水解强于电离），再写电荷守恒与物料守恒消元。",
                common_trap_zh="写电荷守恒时漏乘高价离子（如 $\\text{CO}_3^{2-}$）前的电荷系数 $2$。",
                preview_prompt_zh="写出等浓度 $\\text{Na}_2\\text{CO}_3$ 溶液中的电荷守恒与物料守恒关系式。",
                title_en="Charge & Mass Balance in Salt Solutions",
                change_point_en="Moves from a pure acid/base to a hydrolyzed salt or half-neutralized buffer mixture.",
                opening_move_en="Identify the dominant dissociation vs hydrolysis direction, then write charge and mass balances cleanly.",
                common_trap_en="Dropping the factor of $2$ in front of divalent ions such as $2[\\text{CO}_3^{2-}]$ in charge balance.",
                preview_prompt_en="Write both the charge balance and mass balance equations for aqueous $\\text{Na}_2\\text{CO}_3$.",
            ),
        ),
    ),
    # ── Biology: Genetics & Pedigree ──
    _TopicVariantPack(
        pack_id="bio_genetics",
        discipline="biology",
        keywords=("遗传", "系谱", "孟德尔", "基因", "自由组合", "伴性", "pedigree", "genetics", "allele", "mendel"),
        variants=(
            _VariantTemplate(
                slug="bio_pedigree_mode_ruleout",
                difficulty="standard",
                question_type="proof_boundary",
                title_zh="遗传系谱图「无中生有/有中生无」与伴性排除",
                change_point_zh="系谱图隐藏具体遗传方式，且故意给出看似符合伴 X 的局部家系干扰项。",
                opening_move_zh="先用「无中生有为隐性、有中生无为显性」定显隐，再用「隐性看女病父子、显性看男病母女」排伴 X。",
                common_trap_zh="只凭男性患者偏多就直接判伴 X 隐性，未验证关键父女/母子反例。",
                preview_prompt_zh="给定三代遗传系谱图，结合正常父母生出患病女儿判断遗传方式。",
                title_en="Pedigree Mode & X-Linkage Elimination",
                change_point_en="Hides inheritance mode and includes male-skewed counts that tempt a hasty X-linked guess.",
                opening_move_en="Establish dominance from affected/unaffected parent-offspring trios first, then test X-linked father-daughter rules.",
                common_trap_en="Declaring X-linked recessive solely from more affected males without checking father-daughter contradictions.",
                preview_prompt_en="Given unaffected parents with an affected daughter, deduce the exact inheritance mode.",
            ),
            _VariantTemplate(
                slug="bio_9331_epistasis_ratio",
                difficulty="challenge",
                question_type="inverse_design",
                title_zh="$9:3:3:1$ 变形比例反推基因互作",
                change_point_zh="把标准两对性状 $9:3:3:1$ 合并成 $9:6:1$、$9:7$ 或 $12:3:1$，反问测交后代比例。",
                opening_move_zh="先确认各比例之和为 $16$（符合自由组合），把合并项拆回 $9(A\\_B\\_)$、$3(A\\_bb)$、$3(aaB\\_)$、$1(aabb)$，再写测交映射。",
                common_trap_zh="看到表型只有两种或三种就误判为一对等位基因控制，忘了检查 $F_2$ 总份数是否为 $16$。",
                preview_prompt_zh="若 $F_2$ 性状分离比为 $9:7$，求 $F_1$ 测交后代的表现型比例。",
                title_en="Modified $9:3:3:1$ Epistasis & Testcross",
                change_point_en="Collapses $9:3:3:1$ into $9:7$, $9:6:1$, or $12:3:1$ and asks for the $F_1$ testcross ratio.",
                opening_move_en="Verify the sum equals $16$, map each phenotype back to the four genotype classes, then apply $1:1:1:1$ testcross.",
                common_trap_en="Assuming two phenotypes imply a single gene instead of checking the 16-part dihybrid sum.",
                preview_prompt_en="If an $F_2$ generation yields a $9:7$ ratio, predict the $F_1$ testcross phenotype ratio.",
            ),
            _VariantTemplate(
                slug="bio_lethal_conditional_prob",
                difficulty="standard",
                question_type="calculation",
                title_zh="显性纯合致死与条件概率重归一化",
                change_point_zh="加入 $AA$ 胚胎致死条件，导致存活个体中杂合子占比由 $2/3$ 或 $1/2$ 发生改变。",
                opening_move_zh="先划掉致死基因型重新归一化存活分母，再用配子法（而非盲套整套比例）算下一代。",
                common_trap_zh="计算随机交配下一代时忘了先把亲本中致死个体剔除，分母仍按 $4$ 算。",
                preview_prompt_zh="已知 $AA$ 纯合致死，求 $Aa$ 自交所得存活后代自由交配产生的 $aa$ 比例。",
                title_en="Homozygous Lethality & Renormalization",
                change_point_en="Adds $AA$ embryonic lethality so surviving genotype fractions must be renormalized before mating.",
                opening_move_en="Remove lethal genotypes, rescale surviving ratios to sum to $1$, and compute allele frequencies for random mating.",
                common_trap_en="Keeping the original denominator of $4$ or treating random mating as selfing.",
                preview_prompt_en="With $AA$ lethal, find the $aa$ fraction after surviving $Aa\\times Aa$ progeny mate randomly.",
            ),
        ),
    ),
    # ── Biology: Photosynthesis / Respiration / Curves ──
    _TopicVariantPack(
        pack_id="bio_metabolism",
        discipline="biology",
        keywords=("光合", "呼吸", "叶绿体", "线粒体", "光补偿点", "光饱和点", "曲线", "photosynthesis", "respiration", "metabolism"),
        variants=(
            _VariantTemplate(
                slug="bio_net_vs_gross_curve",
                difficulty="standard",
                question_type="graph_experiment",
                title_zh="净光合速率与总光合速率曲线切换",
                change_point_zh="纵轴标签由「$\\text{CO}_2$ 吸收速率（净光合）」暗换成「$\\text{CO}_2$ 固定速率（总光合）」。",
                opening_move_zh="先看光照强度为 $0$ 时的纵轴截距：负截距为净光合，零起点为总光合，再套「总光合 = 净光合 + 呼吸」。",
                common_trap_zh="把纵轴读数直接当有机物总合成量，忘了加上黑暗呼吸消耗值。",
                preview_prompt_zh="根据光照下 $\\text{CO}_2$ 吸收速率与黑暗下释放速率曲线，求真正光合速率最大值。",
                title_en="Net vs Gross Photosynthesis Axis Swap",
                change_point_en="Switches the y-axis between net $\\text{CO}_2$ uptake and gross $\\text{CO}_2$ fixation.",
                opening_move_en="Check the y-intercept at zero light (negative = net, zero = gross) and apply $\\text{Gross} = \\text{Net} + \\text{Resp}$.",
                common_trap_en="Reading net uptake directly as total organic synthesis without adding dark respiration.",
                preview_prompt_en="Compute peak gross photosynthetic rate from net $\\text{CO}_2$ uptake and dark release curves.",
            ),
            _VariantTemplate(
                slug="bio_compensation_shift",
                difficulty="standard",
                question_type="parameter_range",
                title_zh="缺镁/升高 $\\text{CO}_2$ 时的补偿点与饱和点平移",
                change_point_zh="改变单一环境因子（缺 $\\text{Mg}^{2+}$、降温、增 $\\text{CO}_2$），考查光补偿点与光饱和点左右上下移动。",
                opening_move_zh="先判断该因子影响光反应、暗反应还是呼吸速率，再逐点推导截距、补偿点（净光合 $=0$）与饱和点位移。",
                common_trap_zh="凭印象死记「左移/右移」，未区分光合能力下降与呼吸增强的叠加方向。",
                preview_prompt_zh="植物缺 $\\text{Mg}^{2+}$ 时，光照强度-净光合速率曲线的补偿点与饱和点如何移动？",
                title_en="Compensation & Saturation Point Shifts",
                change_point_en="Perturbs one factor ($\\text{Mg}^{2+}$ deficiency, $\\text{CO}_2$, temperature) and asks how key points shift.",
                opening_move_en="Trace whether light reactions, Calvin cycle, or respiration change, then shift intercept, compensation, and saturation points.",
                common_trap_en="Memorizing 'shift left/right' without checking how net $= 0$ balance responds.",
                preview_prompt_en="How do light compensation and saturation points shift under $\\text{Mg}^{2+}$ deficiency?",
            ),
            _VariantTemplate(
                slug="bio_c3_c5_transient",
                difficulty="challenge",
                question_type="inverse_design",
                title_zh="骤停光照 / 骤降 $\\text{CO}_2$ 的 $\\text{C}_3, \\text{C}_5$ 瞬时变化",
                change_point_zh="改为考查环境突变后「短时间内」$\\text{C}_3, \\text{C}_5, \\text{ATP}$ 的瞬时升降方向。",
                opening_move_zh="围绕「来源与去路」两句话判定：停光切断 $\\text{C}_3$ 还原去路（$\\text{C}_3\\uparrow, \\text{C}_5\\downarrow$），降 $\\text{CO}_2$ 切断 $\\text{C}_3$ 固定来源（$\\text{C}_3\\downarrow, \\text{C}_5\\uparrow$）。",
                common_trap_zh="把长期重新达到稳态后的结果与突变瞬间的短期变化混为一谈。",
                preview_prompt_zh="光照不变而突然降低环境 $\\text{CO}_2$ 浓度，短时间内叶绿体中 $\\text{C}_3$ 与 $\\text{C}_5$ 含量如何变化？",
                title_en="Transient $\\text{C}_3 / \\text{C}_5$ Shift on Sudden Perturbation",
                change_point_en="Asks for immediate short-term changes in $\\text{C}_3$, $\\text{C}_5$, and $\\text{ATP}$ after sudden light or $\\text{CO}_2$ drop.",
                opening_move_en="Track inflow vs outflow: cutting light blocks $\\text{C}_3$ reduction ($\\text{C}_3\\uparrow, \\text{C}_5\\downarrow$); cutting $\\text{CO}_2$ blocks fixation ($\\text{C}_3\\downarrow, \\text{C}_5\\uparrow$).",
                common_trap_en="Confusing immediate transient spikes with long-term steady-state concentrations.",
                preview_prompt_en="When $\\text{CO}_2$ suddenly drops under constant light, how do $\\text{C}_3$ and $\\text{C}_5$ change immediately?",
            ),
        ),
    ),
)


_DISCIPLINE_FALLBACK_PACKS: dict[DisciplineFamily, tuple[_VariantTemplate, ...]] = {
    "math": (
        _VariantTemplate(
            slug="math_fb_param",
            difficulty="standard",
            question_type="parameter_range",
            title_zh="含参临界与分类讨论",
            change_point_zh="在「{topic}」核心关系中引入未知参数 $a$，由单值求解转为求参数取值范围。",
            opening_move_zh="先列全定义域与成立前提，再找使结构发生退化或变号的临界参数值分段讨论。",
            common_trap_zh="忽略参数等于临界端点（如系数为零或区间端点重合）时的单独验证。",
            preview_prompt_zh="在「{topic}」情境中加入参数 $a$，求结论在指定区间恒成立的参数范围。",
            title_en="Parametric Threshold Discussion",
            change_point_en="Introduces a parameter $a$ into '{topic}', turning a single-value evaluation into a range problem.",
            opening_move_en="Record domain and validity preconditions first, then partition by critical values where structure changes.",
            common_trap_en="Skipping boundary checks when $a$ hits a degenerate or endpoint threshold.",
            preview_prompt_en="Add parameter $a$ to '{topic}' and determine all values where the condition holds.",
        ),
        _VariantTemplate(
            slug="math_fb_inverse",
            difficulty="standard",
            question_type="inverse_design",
            title_zh="已知结论逆推条件",
            change_point_zh="把「{topic}」原本的正向推导倒置：给出最终结果，反求原始条件或待定系数。",
            opening_move_zh="先设出待定对象并列出正向成立的等价方程，利用充分必要性双向校验解集。",
            common_trap_zh="只检验必要条件推出候选值，忘了代回原题验证充分性与定义域。",
            preview_prompt_zh="已知「{topic}」的最终结果成立，反推满足该结果的参数或初始条件。",
            title_en="Inverse Condition Reconstruction",
            change_point_en="Reverses '{topic}': gives the final outcome and asks you to reconstruct the required condition.",
            opening_move_en="Write the forward equivalence in terms of the unknown, solve, and check sufficiency back in the original statement.",
            common_trap_en="Keeping extraneous candidates derived from necessary-only steps without verifying sufficiency.",
            preview_prompt_en="Given the final result for '{topic}', recover the exact input condition or coefficient.",
        ),
        _VariantTemplate(
            slug="math_fb_boundary",
            difficulty="challenge",
            question_type="proof_boundary",
            title_zh="条件删减与临界反例辨析",
            change_point_zh="故意弱化「{topic}」中的一条前提条件（如闭区间改开区间或去掉非零限制），考查结论是否仍成立。",
            opening_move_zh="逐条核对定理成立的充分条件清单，对被削弱的那一条优先尝试构造最简反例。",
            common_trap_zh="凭熟练记忆套用结论，未察觉关键前提已在题干中被悄悄撤掉。",
            preview_prompt_zh="若去掉「{topic}」的一条关键前提，判断原结论是否依然成立并给出理由或反例。",
            title_en="Weakened Precondition & Counterexample",
            change_point_en="Quietly drops one precondition of '{topic}' (e.g. closedness or non-zero bound) to test robustness.",
            opening_move_en="Check each theorem hypothesis explicitly and test the weakened assumption with a minimal counterexample.",
            common_trap_en="Applying a familiar formula by habit without noticing a missing hypothesis.",
            preview_prompt_en="Remove one precondition of '{topic}' and prove whether the conclusion survives or provide a counterexample.",
        ),
        _VariantTemplate(
            slug="math_fb_graph",
            difficulty="foundation",
            question_type="graph_experiment",
            title_zh="数形结合图像转译",
            change_point_zh="把「{topic}」的纯代数条件换成函数图像或几何交点个数来设问。",
            opening_move_zh="把方程/不等式拆成左右两条易画曲线，定位切点与端点交点来读解。",
            common_trap_zh="草图未标清渐近线、单调拐点或开闭端点，导致错数交点个数。",
            preview_prompt_zh="用图像交点视角重新刻画「{topic}」的解的个数变化。",
            title_en="Graphical Intersection Reformulation",
            change_point_en="Reframes '{topic}' from pure algebra into curve intersections and geometric bounds.",
            opening_move_en="Split the relation into two sketchable curves and track tangent and endpoint intersections.",
            common_trap_en="Missing asymptotes or open/closed endpoints on the sketch and miscounting intersections.",
            preview_prompt_en="Translate '{topic}' into a curve-intersection count as a threshold shifts.",
        ),
    ),
    "physics": (
        _VariantTemplate(
            slug="phys_fb_critical",
            difficulty="standard",
            question_type="parameter_range",
            title_zh="临界状态与过程分段切换",
            change_point_zh="在「{topic}」中增加临界分离、打滑或转向节点，把单一过程拆成受力不同的两段。",
            opening_move_zh="先写出临界判据（如 $N=0$、$f=\\mu N$ 或 $v=0$），再对前后两段分别画受力图列方程。",
            common_trap_zh="把前一段的加速度直接沿用到临界点之后，或漏判临界前是否已停止。",
            preview_prompt_zh="在「{topic}」中增大驱动参数，求系统发生状态切换的临界值及后续运动。",
            title_en="Critical Threshold & Two-Stage Split",
            change_point_en="Inserts a separation, slip, or reversal threshold into '{topic}', splitting motion into two distinct stages.",
            opening_move_en="Write the critical condition ($N=0$, $f=\\mu N$, or $v=0$) first, then draw separate free-body diagrams per stage.",
            common_trap_en="Carrying stage-1 acceleration past the threshold or missing an early stop.",
            preview_prompt_en="Find the critical parameter where '{topic}' transitions regimes and solve the second stage.",
        ),
        _VariantTemplate(
            slug="phys_fb_graph",
            difficulty="standard",
            question_type="graph_experiment",
            title_zh="图像斜率/面积与实验误差反演",
            change_point_zh="不直接给物理量数值，改由实验图像（斜率、截距或围成面积）反推「{topic}」中的未知量。",
            opening_move_zh="先把物理定律整理成 $y = kx + b$ 线性形式，核对纵横轴单位与斜率/截距的物理含义。",
            common_trap_zh="忽视坐标轴起点非零或单位换算，把图线视觉倾角直接当成斜率数值。",
            preview_prompt_zh="根据「{topic}」对应实验图像的斜率与截距，反求未知物理量并分析系统误差。",
            title_en="Graph Slope/Area & Error Analysis",
            change_point_en="Replaces explicit inputs in '{topic}' with experimental graph slopes, intercepts, or areas.",
            opening_move_en="Rearrange the governing law into $y=kx+b$, checking axis units, non-zero origins, and slope dimensions.",
            common_trap_en="Reading visual angle instead of unit-scaled slope or overlooking a non-zero axis origin.",
            preview_prompt_en="Extract the unknown physical constant in '{topic}' from graph slope/intercept and sign the systematic error.",
        ),
        _VariantTemplate(
            slug="phys_fb_inverse",
            difficulty="challenge",
            question_type="inverse_design",
            title_zh="目标状态反推初条件与量纲校验",
            change_point_zh="给定「{topic}」末态约束（如刚好到达某点或能量损耗上限），反求初速度或装置参数。",
            opening_move_zh="从末态守恒/临界方程倒推初态表达式，最后做量纲与极端情况（$m\\to 0$ 或 $\\mu\\to 0$）自检。",
            common_trap_zh="正负号参考方向前后不统一，或忘记检验过程中间是否已先触发约束失效。",
            preview_prompt_zh="要求「{topic}」恰好满足给定末态目标，反推所需的最小初条件并做量纲校验。",
            title_en="Inverse Initial Condition & Limiting Check",
            change_point_en="Fixes the final target state in '{topic}' and asks for the required initial condition or setup parameter.",
            opening_move_en="Work backward from the target constraint using conservation laws, then sanity-check dimensions and limits.",
            common_trap_en="Flipping sign conventions mid-derivation or ignoring an intermediate constraint failure.",
            preview_prompt_en="Solve for the minimum initial condition in '{topic}' to hit the target state, verifying units.",
        ),
        _VariantTemplate(
            slug="phys_fb_model",
            difficulty="foundation",
            question_type="proof_boundary",
            title_zh="理想模型近似边界辨析",
            change_point_zh="撤掉「{topic}」中的理想化假设（如轻质、光滑或内阻忽略），考查定性变化方向。",
            opening_move_zh="先定位被恢复的非理想项在原始方程中的位置，再判断它对分母/分子造成的单调偏移。",
            common_trap_zh="把理想情形下的守恒结论原样照搬到存在耗散或附加惯性的真实模型中。",
            preview_prompt_zh="若考虑「{topic}」中的真实阻力或附加质量，比较结果相对理想模型的偏大或偏小。",
            title_en="Non-Ideal Model Boundary Comparison",
            change_point_en="Relaxes an ideal assumption (frictionless, massless, or zero internal resistance) in '{topic}'.",
            opening_move_en="Insert the real-world term into the governing equation and trace the monotonic shift in the target quantity.",
            common_trap_en="Carrying ideal conservation shortcuts into a dissipative or coupled real model.",
            preview_prompt_en="Determine whether restoring real dissipation makes the outcome in '{topic}' larger or smaller.",
        ),
    ),
    "chemistry": (
        _VariantTemplate(
            slug="chem_fb_condition",
            difficulty="standard",
            question_type="parameter_range",
            title_zh="过量/反应条件切换变式",
            change_point_zh="在「{topic}」中改变用量（少量/过量）或温度/浓度条件，触发副反应或产物形态变化。",
            opening_move_zh="先核对反应物相对用量与条件标签（标况、加热、酸碱性），再锁定主产物与计量关系。",
            common_trap_zh="漏看「过量」「稀/浓」或非标况气体条件，仍按默认产物与 $22.4\\,\\text{L/mol}$ 计算。",
            preview_prompt_zh="将「{topic}」中的反应物用量或酸碱条件切换后，写出新的产物与定量关系。",
            title_en="Excess Reagent & Condition Shift",
            change_point_en="Changes limiting/excess ratios or temperature/concentration in '{topic}', altering the dominant product.",
            opening_move_en="Check stoichiometry, concentration (dilute vs concentrated), and STP/pH flags before writing the equation.",
            common_trap_en="Overlooking excess-reagent secondary reactions or applying $22.4\\,\\text{L/mol}$ outside STP.",
            preview_prompt_en="Rewrite the products and stoichiometry of '{topic}' after switching the reagent ratio or pH.",
        ),
        _VariantTemplate(
            slug="chem_fb_flow",
            difficulty="standard",
            question_type="graph_experiment",
            title_zh="陌生实验/工艺流程壳子迁移",
            change_point_zh="把「{topic}」嵌入除杂、滴定或工业浸出流程中，考查操作目的与试剂选择顺序。",
            opening_move_zh="顺着流程图圈出每一步的「加入物质—目标杂质—滤液/滤渣去向」，把陌生壳子还原为核心反应。",
            common_trap_zh="除杂时引入难以除去的新杂质，或弄反试剂加入顺序导致无法彻底沉淀。",
            preview_prompt_zh="结合含「{topic}」的实验除杂流程，说明关键试剂的作用及操作先后顺序。",
            title_en="Lab & Industrial Process Shell",
            change_point_en="Embeds '{topic}' inside a purification, titration, or industrial extraction flowchart.",
            opening_move_en="Track inputs, target impurities, filtrate, and residue at each block to expose the underlying reaction.",
            common_trap_en="Introducing an unremovable new impurity or reversing reagent addition order.",
            preview_prompt_en="Explain the reagent choice and step order in a purification flow built around '{topic}'.",
        ),
        _VariantTemplate(
            slug="chem_fb_conservation",
            difficulty="challenge",
            question_type="calculation",
            title_zh="守恒法综合定量与检验",
            change_point_zh="把「{topic}」升级为混合物或两步转化定量计算，要求兼顾原子、电荷与电子守恒。",
            opening_move_zh="先设关键物质的量列守恒方程（优先电子守恒与元素守恒），避开繁琐中间过程。",
            common_trap_zh="漏算结晶水质量、离子电荷系数，或忽略部分物质未完全反应。",
            preview_prompt_zh="在「{topic}」对应的混合体系中，联立守恒关系求目标组分的质量分数或浓度。",
            title_en="Conservation-Driven Mixture Quantification",
            change_point_en="Upgrades '{topic}' to a mixture or two-stage quantitative problem requiring coupled conservation laws.",
            opening_move_en="Assign molar unknowns and balance atoms, charge, and electrons directly between initial and final states.",
            common_trap_en="Forgetting waters of hydration, ion charge multipliers, or incomplete conversion.",
            preview_prompt_en="Use coupled conservation relations to determine component concentration in a '{topic}' mixture.",
        ),
        _VariantTemplate(
            slug="chem_fb_boundary",
            difficulty="foundation",
            question_type="proof_boundary",
            title_zh="反常特例与干扰离子排除",
            change_point_zh="针对「{topic}」加入共存干扰离子或特例物质，考查鉴别方案是否严谨。",
            opening_move_zh="先列所有可能产生相同现象的干扰离子，再选「先酸化/先除干扰再检验」的唯一判据。",
            common_trap_zh="未排除 $\\text{CO}_3^{2-}$、$\\text{SO}_3^{2-}$ 或 $\\text{Ag}^+$ 等干扰就直接凭沉淀/气体下结论。",
            preview_prompt_zh="设计排除干扰离子的检验步骤，严谨验证「{topic}」中的目标微粒存在。",
            title_en="Interfering-Ion & Exception Check",
            change_point_en="Adds interfering ions or classic exceptions to test whether an identification protocol for '{topic}' is rigorous.",
            opening_move_en="List every species giving the same visual cue, then acidify or mask interferences before confirming.",
            common_trap_en="Concluding from a single precipitate or gas without ruling out $\\text{CO}_3^{2-}$ or $\\text{SO}_3^{2-}$.",
            preview_prompt_en="Design an interference-free verification protocol for the target species in '{topic}'.",
        ),
    ),
    "biology": (
        _VariantTemplate(
            slug="bio_fb_control",
            difficulty="standard",
            question_type="graph_experiment",
            title_zh="对照实验单变量改设与预测",
            change_point_zh="把「{topic}」改成实验设计题，要求补全空白对照、明确自变量/因变量或预测异常组结果。",
            opening_move_zh="先框出「自变量、因变量、无关变量」三栏，再按单一变量与平行重复原则设计对照组。",
            common_trap_zh="同时改动两个变量导致无法归因，或混淆实验现象描述与最终结论。",
            preview_prompt_zh="围绕「{topic}」设计对照实验，指出自变量、对照处理及支持假设的预期结果。",
            title_en="Controlled-Variable Experiment Swap",
            change_point_en="Reframes '{topic}' as an experimental design task requiring a clean control and outcome prediction.",
            opening_move_en="Identify independent, dependent, and controlled variables first, ensuring only one factor varies per comparison.",
            common_trap_en="Changing two variables at once or mixing raw observations with mechanistic conclusions.",
            preview_prompt_en="Design a controlled test for '{topic}', naming the control group and expected observations.",
        ),
        _VariantTemplate(
            slug="bio_fb_curve",
            difficulty="standard",
            question_type="parameter_range",
            title_zh="曲线拐点与限制因子切换",
            change_point_zh="用多曲线坐标图呈现「{topic}」，考查上升段与平台期的主导限制因子差异。",
            opening_move_zh="先读横纵轴含义，上升段限制因子看横轴变量，平台期限制因子看横轴以外的环境或内因变量。",
            common_trap_zh="在平台期仍把横轴因素当限制因子，或忽视不同曲线间的对照基准。",
            preview_prompt_zh="分析「{topic}」对应的双因素曲线图，说明拐点前后主导限制因子的变化。",
            title_en="Curve Inflection & Limiting-Factor Shift",
            change_point_en="Presents '{topic}' as a multi-curve graph where the limiting factor changes past the plateau knee.",
            opening_move_en="Read axis labels first: the x-axis limits the rising segment, while another factor limits the plateau.",
            common_trap_en="Treating the x-axis variable as still limiting along the flat plateau.",
            preview_prompt_en="Identify the limiting factor before and after the inflection point in the '{topic}' curve.",
        ),
        _VariantTemplate(
            slug="bio_fb_causal_reverse",
            difficulty="challenge",
            question_type="inverse_design",
            title_zh="阻断关键节点反推因果链",
            change_point_zh="在「{topic}」的生理调节或代谢路径中敲除/抑制某一环节，反推上下游指标变化。",
            opening_move_zh="先把完整因果链按箭头写全，再从被阻断点向后看「产物减少」、向前看「反馈补偿或底物堆积」。",
            common_trap_zh="忘记负反馈调节回路，只按单向直线推演导致上游激素/底物方向判反。",
            preview_prompt_zh="若特异性阻断「{topic}」中的关键受体或酶，分析上下游物质浓度的变化方向。",
            title_en="Pathway Blockade & Feedback Reversal",
            change_point_en="Knocks out or inhibits one node in '{topic}' and asks how upstream and downstream markers respond.",
            opening_move_en="Sketch the full causal chain including feedback loops, then trace downstream drops and upstream accumulation/feedback.",
            common_trap_en="Ignoring negative feedback loops so upstream regulator direction is predicted backwards.",
            preview_prompt_en="Predict upstream and downstream changes when a key receptor or enzyme in '{topic}' is blocked.",
        ),
        _VariantTemplate(
            slug="bio_fb_boundary",
            difficulty="foundation",
            question_type="proof_boundary",
            title_zh="易混概念正误辨析",
            change_point_zh="将「{topic}」中的核心过程与相近结构/机制混写，考查表述精准度与适用范围。",
            opening_move_zh="抓住「场所、条件、物质流向、能量变化」四要素逐字比对，定位偷换概念处。",
            common_trap_zh="被「一定、全部、直接」等绝对化词误导，忽略特殊细胞或无氧/原核例外。",
            preview_prompt_zh="辨析关于「{topic}」的常见绝对化说法，指出反例并改为严谨表述。",
            title_en="Precision Distinction & Counterexample",
            change_point_en="Blends '{topic}' with a neighboring mechanism or absolute phrasing to test precision.",
            opening_move_en="Check location, conditions, substrate flow, and exceptions (prokaryotes, special cells) word by word.",
            common_trap_en="Accepting 'always/all/directly' claims while overlooking biological exceptions.",
            preview_prompt_en="Identify the exception that refutes an over-generalized claim about '{topic}'.",
        ),
    ),
}


def _keyword_matches(keyword: str, haystack: str) -> bool:
    kw = keyword.casefold()
    if not kw:
        return False
    if kw.isascii():
        if kw in _STEM_KEYWORDS:
            return re.search(rf"(?<![a-z0-9]){re.escape(kw)}", haystack) is not None
        return re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?:s|es)?(?![a-z0-9])", haystack) is not None
    return kw in haystack


def _match_topic_pack(
    *,
    topic: str,
    subject_id: str,
    kc_id: str,
    problem_stem: str,
    misconception_note: str,
    discipline: DisciplineFamily,
    pin_discipline: bool = False,
) -> _TopicVariantPack | None:
    haystack = " ".join(
        [topic, subject_id, kc_id, problem_stem, misconception_note]
    ).casefold()
    best_pack: _TopicVariantPack | None = None
    best_score = 0
    for pack in _TOPIC_PACKS:
        if pin_discipline and pack.discipline != discipline:
            continue
        score = sum(2 if _keyword_matches(kw, haystack) else 0 for kw in pack.keywords)
        if score > 0 and pack.discipline == discipline:
            score += 1
        if score > best_score:
            best_score = score
            best_pack = pack
    return best_pack if best_score >= 2 else None


def _render_template(
    tpl: _VariantTemplate,
    *,
    variant_index: Literal[1, 2, 3],
    topic_label: str,
    language: Literal["zh", "en"],
    seed_prefix: str,
    misconception_suffix: str = "",
) -> ExamVariantItem:
    is_zh = language == "zh"
    title = ensure_safe_latex(
        (tpl.title_zh if is_zh else tpl.title_en).replace("{topic}", topic_label),
        max_len=120,
    )
    change_point = ensure_safe_latex(
        (tpl.change_point_zh if is_zh else tpl.change_point_en).replace("{topic}", topic_label),
        max_len=280,
    )
    opening_move = ensure_safe_latex(
        (tpl.opening_move_zh if is_zh else tpl.opening_move_en).replace("{topic}", topic_label),
        max_len=280,
    )
    base_trap = (tpl.common_trap_zh if is_zh else tpl.common_trap_en).replace(
        "{topic}", topic_label
    )
    if misconception_suffix and variant_index == 1:
        joiner = "（结合你刚踩过的坑：" if is_zh else " (Watch your recent slip: "
        closer = "）" if is_zh else ")"
        budget = 280 - len(base_trap) - len(joiner) - len(closer)
        if budget >= 4:
            bounded_misc = ensure_safe_latex(misconception_suffix, max_len=budget)
            if bounded_misc:
                base_trap = f"{base_trap}{joiner}{bounded_misc}{closer}"
    common_trap = ensure_safe_latex(base_trap, max_len=280)
    preview_prompt = ensure_safe_latex(
        (tpl.preview_prompt_zh if is_zh else tpl.preview_prompt_en).replace(
            "{topic}", topic_label
        ),
        max_len=320,
    )
    digest = hashlib.sha256(
        f"{seed_prefix}:{tpl.slug}:{language}:{variant_index}".encode("utf-8")
    ).hexdigest()[:8]
    return ExamVariantItem(
        variant_id=f"var_{tpl.slug}_{digest}",
        variant_index=variant_index,
        title=title,
        change_point=change_point,
        opening_move=opening_move,
        common_trap=common_trap,
        difficulty=tpl.difficulty,
        question_type=tpl.question_type,
        difficulty_label=_DIFFICULTY_LABELS[language][tpl.difficulty],
        question_type_label=_QUESTION_TYPE_LABELS[language][tpl.question_type],
        preview_prompt=preview_prompt,
    )


def _coerce_plain_str(value: Any) -> str:
    if value is None or isinstance(value, (bool, dict, list, tuple, set)):
        return ""
    if isinstance(value, float) and not math.isfinite(value):
        return ""
    return str(value)


def _normalize_difficulty(value: Any, default: VariantDifficulty = "standard") -> VariantDifficulty:
    raw = _coerce_plain_str(value).strip().lower()
    if raw in {"foundation", "core", "basic", "easy", "基础", "基础变式"}:
        return "foundation"
    if raw in {"standard", "medium", "normal", "high_yield", "高频", "高频考法"}:
        return "standard"
    if raw in {"challenge", "hard", "stretch", "advanced", "压轴", "压轴拉分"}:
        return "challenge"
    return default


def _normalize_question_type(
    value: Any,
    default: VariantQuestionType = "calculation",
) -> VariantQuestionType:
    raw = _coerce_plain_str(value).strip().lower()
    if raw in {
        "calculation",
        "parameter_range",
        "inverse_design",
        "proof_boundary",
        "graph_experiment",
    }:
        return raw  # type: ignore[return-value]
    if "param" in raw or "参" in raw or "range" in raw or "bound" in raw:
        return "parameter_range"
    if "inv" in raw or "reverse" in raw or "逆" in raw:
        return "inverse_design"
    if "proof" in raw or "boundary" in raw or "证" in raw or "辨析" in raw:
        return "proof_boundary"
    if "graph" in raw or "lab" in raw or "exp" in raw or "图" in raw or "实验" in raw:
        return "graph_experiment"
    return default


def _repair_weak_model_json(snippet: str) -> str:
    """Repair unescaped LaTeX backslashes inside JSON strings and trailing commas before ``]``/``}``."""
    out: list[str] = []
    n = len(snippet)
    in_str = False
    i = 0
    while i < n:
        ch = snippet[i]
        if in_str:
            if ch == "\\":
                if i + 1 >= n:
                    out.append("\\\\")
                    i += 1
                    continue
                nxt = snippet[i + 1]
                if nxt in ('"', "\\", "/"):
                    out.append(ch)
                    out.append(nxt)
                    i += 2
                    continue
                if nxt == "u" and i + 5 < n and all(
                    c in "0123456789abcdefABCDEF" for c in snippet[i + 2 : i + 6]
                ):
                    out.append(snippet[i : i + 6])
                    i += 6
                    continue
                if nxt in ("f", "t", "b", "n", "r"):
                    # Preserve real JSON \n/\r/\t unless the backslash starts a LaTeX command
                    # like \frac, \to, \theta, \text, \beta, \begin, \nabla, \rho, \right.
                    if _LATEX_CTRL_CMD_RE.match(snippet[i + 1 : i + 20]):
                        out.append("\\\\")
                        out.append(nxt)
                        i += 2
                        continue
                    out.append(ch)
                    out.append(nxt)
                    i += 2
                    continue
                # Any other backslash escape (\sin, \lim, \alpha, \le, \mu, \{, \,) is invalid JSON -> escape it.
                out.append("\\\\")
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_str = False
            out.append(ch)
            i += 1
            continue

        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == ",":
            # Drop trailing commas right before closing ] or }
            k = i + 1
            while k < n and snippet[k] in " \t\r\n":
                k += 1
            if k < n and snippet[k] in "}]":
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _try_parse_weak_model_json(raw_text: str) -> Any:
    """Best-effort JSON extraction from fenced or prose-wrapped weak-model output."""
    text = str(raw_text or "").strip()
    if not text:
        return None
    candidates: list[str] = []
    for match in _FENCED_BLOCK_RE.finditer(text):
        body = (match.group(3) or "").strip()
        if body:
            candidates.append(body)
    candidates.append(text)
    for opener, closer in (("[", "]"), ("{", "}")):
        start = text.find(opener)
        end = text.rfind(closer)
        if 0 <= start < end:
            candidates.append(text[start : end + 1])
    for snippet in candidates:
        repaired = _repair_weak_model_json(snippet)
        for attempt in (repaired, snippet):
            try:
                return json.loads(attempt)
            except (ValueError, TypeError):
                continue
    return None


def _coerce_single_candidate(
    raw_cand: Any,
    *,
    language: Literal["zh", "en"],
    fallback_item: ExamVariantItem | None,
    seed_prefix: str,
    slot_idx: int,
) -> ExamVariantItem | None:
    """Coerce an ExamVariantItem or partial weak-model dict into a safe, complete variant."""
    if isinstance(raw_cand, ExamVariantItem):
        return _sanitize_custom_candidate(
            raw_cand,
            language=language,
            fallback_item=fallback_item,
        )
    if not isinstance(raw_cand, Mapping):
        return None

    def _pick(*keys: str) -> str:
        for k in keys:
            val = raw_cand.get(k)
            text = _coerce_plain_str(val).strip()
            if text:
                return text
        return ""

    title = _strip_internal_codes_outside_math(
        ensure_safe_latex(_pick("title", "name", "heading"), max_len=120)
    )
    change_point = _strip_internal_codes_outside_math(
        ensure_safe_latex(_pick("change_point", "change", "twist", "modification"), max_len=280)
    )
    if len(title) < 2 or len(change_point) < 4:
        return None

    opening_move = _strip_internal_codes_outside_math(
        ensure_safe_latex(_pick("opening_move", "first_step", "strategy", "approach", "hint"), max_len=280)
    )
    if len(opening_move) < 4:
        if fallback_item is not None:
            opening_move = fallback_item.opening_move
        else:
            return None

    common_trap = _strip_internal_codes_outside_math(
        ensure_safe_latex(_pick("common_trap", "trap", "pitfall", "mistake"), max_len=280)
    )
    if len(common_trap) < 4:
        if fallback_item is not None:
            common_trap = fallback_item.common_trap
        else:
            return None

    preview_prompt = _strip_internal_codes_outside_math(
        ensure_safe_latex(_pick("preview_prompt", "prompt", "sample_shell", "example"), max_len=320)
    )
    if not preview_prompt and fallback_item is not None:
        preview_prompt = fallback_item.preview_prompt

    default_diff: VariantDifficulty = (
        fallback_item.difficulty if fallback_item is not None else "standard"
    )
    default_qtype: VariantQuestionType = (
        fallback_item.question_type if fallback_item is not None else "calculation"
    )
    difficulty = _normalize_difficulty(raw_cand.get("difficulty"), default=default_diff)
    question_type = _normalize_question_type(raw_cand.get("question_type"), default=default_qtype)

    diff_label = (
        _strip_internal_codes_outside_math(
            ensure_safe_latex(_pick("difficulty_label"), max_len=40)
        )
        or _DIFFICULTY_LABELS[language][difficulty]
    )
    type_label = (
        _strip_internal_codes_outside_math(
            ensure_safe_latex(_pick("question_type_label"), max_len=48)
        )
        or _QUESTION_TYPE_LABELS[language][question_type]
    )

    raw_vid = re.sub(r"[^A-Za-z0-9_.:-]", "", _pick("variant_id", "id"))[:64]
    if not raw_vid:
        digest = hashlib.sha256(
            f"{seed_prefix}:custom:{slot_idx}:{title}".encode("utf-8")
        ).hexdigest()[:8]
        raw_vid = f"var_custom_{digest}"

    v_idx: Literal[1, 2, 3] = min(3, max(1, slot_idx))  # type: ignore[assignment]
    return ExamVariantItem(
        variant_id=raw_vid,
        variant_index=v_idx,
        title=title,
        change_point=change_point,
        opening_move=opening_move,
        common_trap=common_trap,
        difficulty=difficulty,
        question_type=question_type,
        difficulty_label=diff_label,
        question_type_label=type_label,
        preview_prompt=preview_prompt,
    )


def _unpack_raw_candidates(raw_candidates: Any) -> list[Any]:
    """Flatten raw weak-model inputs (None, fenced JSON str, deck dict, or sequence)."""
    if raw_candidates is None:
        return []
    if isinstance(raw_candidates, ExamVariantItem):
        return [raw_candidates]
    if isinstance(raw_candidates, str):
        parsed = _try_parse_weak_model_json(raw_candidates)
        return _unpack_raw_candidates(parsed)
    if isinstance(raw_candidates, Mapping):
        for key in _UNPACK_WRAPPER_KEYS:
            if key in raw_candidates:
                return _unpack_raw_candidates(raw_candidates.get(key))
        return [raw_candidates]
    if isinstance(raw_candidates, Sequence) and not isinstance(raw_candidates, (bytes, bytearray)):
        out: list[Any] = []
        for entry in raw_candidates:
            if isinstance(entry, str):
                out.extend(_unpack_raw_candidates(entry))
            else:
                out.append(entry)
        return out
    return []


def _sanitize_custom_candidate(
    item: ExamVariantItem,
    *,
    language: Literal["zh", "en"],
    fallback_item: ExamVariantItem | None = None,
) -> ExamVariantItem | None:
    """Sanitize externally supplied custom variant candidates for HTML, fences, JSON, LaTeX, and code safety."""
    title = _strip_internal_codes_outside_math(ensure_safe_latex(item.title, max_len=120))
    change_point = _strip_internal_codes_outside_math(
        ensure_safe_latex(item.change_point, max_len=280)
    )
    opening_move = _strip_internal_codes_outside_math(
        ensure_safe_latex(item.opening_move, max_len=280)
    )
    common_trap = _strip_internal_codes_outside_math(
        ensure_safe_latex(item.common_trap, max_len=280)
    )
    preview_prompt = (
        _strip_internal_codes_outside_math(
            ensure_safe_latex(item.preview_prompt, max_len=320)
        )
        if item.preview_prompt
        else ""
    )
    if len(title) < 2 or len(change_point) < 4:
        return None
    if len(opening_move) < 4:
        if fallback_item is not None:
            opening_move = fallback_item.opening_move
        else:
            return None
    if len(common_trap) < 4:
        if fallback_item is not None:
            common_trap = fallback_item.common_trap
        else:
            return None
    diff_label = (
        _strip_internal_codes_outside_math(ensure_safe_latex(item.difficulty_label, max_len=40))
        or _DIFFICULTY_LABELS[language][item.difficulty]
    )
    type_label = (
        _strip_internal_codes_outside_math(ensure_safe_latex(item.question_type_label, max_len=48))
        or _QUESTION_TYPE_LABELS[language][item.question_type]
    )
    return item.model_copy(
        update={
            "title": title,
            "change_point": change_point,
            "opening_move": opening_move,
            "common_trap": common_trap,
            "preview_prompt": preview_prompt,
            "difficulty_label": diff_label,
            "question_type_label": type_label,
        }
    )


def deduplicate_exam_variants(
    candidates: Sequence[ExamVariantItem],
    *,
    fallback_pool: Sequence[ExamVariantItem] = (),
) -> list[ExamVariantItem]:
    """Deduplicate variants by normalized title/change_point/move+trap and backfill to 3 unique cards."""
    selected: list[ExamVariantItem] = []
    seen_ids: set[str] = set()
    seen_titles: set[str] = set()
    seen_changes: set[str] = set()
    seen_move_traps: set[tuple[str, str]] = set()

    def _try_add(item: ExamVariantItem) -> None:
        if len(selected) >= 3:
            return
        fp_title = _fingerprint(item.title)
        fp_change = _fingerprint(item.change_point)
        fp_move_trap = (_fingerprint(item.opening_move), _fingerprint(item.common_trap))
        if (
            item.variant_id in seen_ids
            or fp_title in seen_titles
            or fp_change in seen_changes
            or fp_move_trap in seen_move_traps
        ):
            return
        idx: Literal[1, 2, 3] = len(selected) + 1  # type: ignore[assignment]
        seen_ids.add(item.variant_id)
        seen_titles.add(fp_title)
        seen_changes.add(fp_change)
        seen_move_traps.add(fp_move_trap)
        selected.append(item.model_copy(update={"variant_index": idx}))

    for item in candidates:
        _try_add(item)
    for backup in fallback_pool:
        _try_add(backup)
    return selected


def validate_exam_variant_deck(deck: ExamVariantPreviewDeck) -> list[str]:
    """Return a list of invariant violations for *deck* (empty list means valid)."""
    issues: list[str] = []
    if len(deck.variants) != 3:
        issues.append(f"expected exactly 3 variants, got {len(deck.variants)}")
    expected_indices = [1, 2, 3]
    if [v.variant_index for v in deck.variants] != expected_indices:
        issues.append("variant_index must be strictly [1, 2, 3]")

    ids = [v.variant_id for v in deck.variants]
    titles = [_fingerprint(v.title) for v in deck.variants]
    changes = [_fingerprint(v.change_point) for v in deck.variants]
    if len(set(ids)) != len(ids):
        issues.append("duplicate variant_id detected")
    if len(set(titles)) != len(titles):
        issues.append("duplicate variant title detected")
    if len(set(changes)) != len(changes):
        issues.append("duplicate change_point detected")

    for v in deck.variants:
        for field_name in (
            "title",
            "change_point",
            "opening_move",
            "common_trap",
            "preview_prompt",
        ):
            val = getattr(v, field_name)
            if not has_balanced_latex(val):
                issues.append(f"unbalanced LaTeX in variant {v.variant_index}.{field_name}")
            if _HTML_TAG_RE.search(val):
                issues.append(f"raw HTML tag in variant {v.variant_index}.{field_name}")
            if _RAW_FENCE_MARKER_RE.search(val):
                issues.append(f"raw code fence in variant {v.variant_index}.{field_name}")
            if _looks_like_json_payload(val):
                issues.append(f"raw JSON leaked in variant {v.variant_index}.{field_name}")
            # Verify no leaked internal tokens outside math spans
            plain = re.sub(r"\$\$[^$]+\$\$|\$[^$\n]+\$", " ", val)
            if _INTERNAL_CODE_RE.search(plain):
                issues.append(f"internal token leaked in variant {v.variant_index}.{field_name}")

    return issues


def generate_exam_variants(
    *,
    topic: Any = "",
    subject_id: Any = "",
    kc_id: Any = "",
    problem_stem: Any = "",
    misconception_note: Any = "",
    language: Any = "zh",
    custom_candidates: Any = (),
) -> ExamVariantPreviewDeck:
    """Deterministically generate a deduplicated, KaTeX-safe 3-variant exam preview deck.

    Weak-model resilient: tolerates ``None``/partial/corrupted inputs, missing structured
    fields, and raw Markdown/JSON code fences by smoothly backfilling from deterministic
    STEM templates without ever raising or leaking raw fences/JSON.
    """
    lang: Literal["zh", "en"] = (
        "en" if _coerce_plain_str(language).strip().lower().startswith("en") else "zh"
    )
    clean_topic = _coerce_plain_str(topic)
    clean_kc_id = _coerce_plain_str(kc_id).strip()
    clean_stem = _coerce_plain_str(problem_stem)
    clean_misc_raw = _coerce_plain_str(misconception_note)

    resolved_subject = _coerce_plain_str(subject_id).strip()
    if not resolved_subject and "." in clean_kc_id:
        resolved_subject = clean_kc_id.split(".", 1)[0].strip()

    discipline = discipline_from_subject(resolved_subject or clean_topic)
    pack = _match_topic_pack(
        topic=clean_topic,
        subject_id=resolved_subject,
        kc_id=clean_kc_id,
        problem_stem=clean_stem,
        misconception_note=clean_misc_raw,
        discipline=discipline,
        pin_discipline=bool(resolved_subject),
    )
    if pack is not None and not resolved_subject:
        discipline = pack.discipline

    topic_label = _sanitize_topic_label(clean_topic or clean_stem, lang)
    clean_misc = (
        _sanitize_topic_label(clean_misc_raw, lang)
        if clean_misc_raw.strip()
        else ""
    )
    if clean_misc in {"核心考点", "Core Concept"}:
        clean_misc = ""

    seed_prefix = f"{resolved_subject}|{clean_kc_id}|{topic_label}"

    primary_templates: Sequence[_VariantTemplate] = (
        pack.variants if pack is not None else _DISCIPLINE_FALLBACK_PACKS[discipline][:3]
    )
    fallback_templates = _DISCIPLINE_FALLBACK_PACKS[discipline]

    fallback_items = [
        _render_template(
            tpl,
            variant_index=min(3, idx),  # type: ignore[arg-type]
            topic_label=topic_label,
            language=lang,
            seed_prefix=f"{seed_prefix}:fb",
        )
        for idx, tpl in enumerate(fallback_templates, start=1)
    ]

    primary_items: list[ExamVariantItem] = []
    unpacked_custom = _unpack_raw_candidates(custom_candidates)
    for slot_idx, raw_cand in enumerate(unpacked_custom, start=1):
        fb_slot = fallback_items[(slot_idx - 1) % len(fallback_items)] if fallback_items else None
        sanitized = _coerce_single_candidate(
            raw_cand,
            language=lang,
            fallback_item=fb_slot,
            seed_prefix=seed_prefix,
            slot_idx=slot_idx,
        )
        if sanitized is not None:
            primary_items.append(sanitized)
    for idx, tpl in enumerate(primary_templates, start=1):
        slot: Literal[1, 2, 3] = min(3, idx)  # type: ignore[assignment]
        primary_items.append(
            _render_template(
                tpl,
                variant_index=slot,
                topic_label=topic_label,
                language=lang,
                seed_prefix=seed_prefix,
                misconception_suffix=clean_misc,
            )
        )

    deduped = deduplicate_exam_variants(primary_items, fallback_pool=fallback_items)
    deck = ExamVariantPreviewDeck(
        topic=topic_label,
        subject_id=resolved_subject[:64],
        discipline_family=discipline,
        language=lang,
        source_kc_id=clean_kc_id[:96],
        variants=deduped,
        dedup_verified=len(deduped) == 3,
    )
    return deck


__all__ = [
    "ExamVariantItem",
    "ExamVariantPreviewDeck",
    "VariantDifficulty",
    "VariantQuestionType",
    "deduplicate_exam_variants",
    "ensure_safe_latex",
    "generate_exam_variants",
    "has_balanced_latex",
    "validate_exam_variant_deck",
]
