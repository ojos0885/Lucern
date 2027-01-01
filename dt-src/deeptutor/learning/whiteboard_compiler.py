"""Headless 3-source Whiteboard Lesson Deck compiler & MicroChartDataNormalizer.

Layering contract:
- Pure headless learning module: MUST NOT import ``deeptutor.api``, ``fastapi``, or ``electron``.
- MUST NOT load or fall back to ``default_symbol_bridges.json``.
"""

from __future__ import annotations

import ast
from collections import deque
from fractions import Fraction
import hashlib
import logging
import math
import re
from typing import Annotated, Any, Literal, Mapping, Union

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.models import LearningProgress
from deeptutor.services.asset_path_resolver import resolve_asset_path
from deeptutor.utils.latex.balanced import incomplete_math_body
from deeptutor.utils.latex.compact_commands import expand_compact_commands, restore_decoded_commands
from deeptutor.utils.latex.scanner import scan_spans

wb_logger = logging.getLogger(__name__)

AnatomyTone = Literal["focal", "info", "ok", "risk"]
MicroChartKind = Literal[
    "formula_anatomy_card",
    "kpi_comparison_bar",
    "causal_dependency_tree",
    "function_micro_element",
    "vector_force_diagram",
    "matrix_grid_transform",
    "contrast_pair_card",
]
WhiteboardSourceMode = Literal[
    "offline_s2d_a3",
    "offline_compiled",
    "local_tutor_stream",
    "cloud_llm_stream",
]
LessonPhaseLiteral = Literal["p1_hook", "p2_build", "p3_l0_demo"]

_VALID_TONES = {"focal", "info", "ok", "risk"}
_TONE_ALIAS = {
    "primary": "focal",
    "focal": "focal",
    "accent": "focal",
    "info": "info",
    "neutral": "info",
    "ok": "ok",
    "success": "ok",
    "risk": "risk",
    "danger": "risk",
    "warning": "risk",
}

_RAW_LATEX_SPOKEN_RE = re.compile(r"\$\$?|\\[A-Za-z]+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?;；\n])\s*")
_NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_INTL_CJK_PAREN_RE = re.compile(r"\s*[\(（]\s*\$?[^\n()（）]*[\u4e00-\u9fff][^\n()（）]*[\)）]")
_INTERNAL_RESEARCH_PAREN_RE = re.compile(
    r"[（(]\s*(?:\*\*)?\s*(?:"
    r"(?:0|零)\s*依赖[^（）()]*"
    r"|无前置[^（）()]*"
    r"|必做(?:实验)?(?:\s*[#＃]?[A-Za-z]?\d+[a-z]?|\s+[A-Za-z]\d+[a-z]?|[^（）()]*)?"
    r"|(?:必修|选必|选择性必修)[一二三四五1-5](?:\s*Ch\.\s*\d+)?[^（）()]*"
    r"|[MI]\d+[a-z]?"
    r"|L[0-2]"
    r"|Tier\s*[A-C]"
    r"|科内并行起点(?:\s*[#＃]?\d+)?"
    r")\s*(?:\*\*)?\s*[）)]"
)
_INTERNAL_HEADING_MARKERS_RE = re.compile(
    r"(?:"
    r"【缺口[①-⑩\d]+】"
    r"|\[补缺\]"
    r"|【补缺】"
    r"|\[整章补齐\]"
    r"|\[修正[^\]]*\]"
    r"|（修正[^）]*）"
    r"|(?:（|\()[^）()]*pep_2012[^）()]*(?:）|\))"
    r"|\bpep_2012\b"
    r"|\bM0\s*[:：]"
    r")"
)
_MD_HEADING_LINE_RE = re.compile(r"^(\s{0,3}#{1,6}\s+)(.+)$")

_PERIODIC_ELEMENTS = frozenset(
    {
        "H",
        "He",
        "Li",
        "Be",
        "B",
        "C",
        "N",
        "O",
        "F",
        "Ne",
        "Na",
        "Mg",
        "Al",
        "Si",
        "P",
        "S",
        "Cl",
        "Ar",
        "K",
        "Ca",
        "Sc",
        "Ti",
        "V",
        "Cr",
        "Mn",
        "Fe",
        "Co",
        "Ni",
        "Cu",
        "Zn",
        "Ga",
        "Ge",
        "As",
        "Se",
        "Br",
        "Kr",
        "Rb",
        "Sr",
        "Y",
        "Zr",
        "Nb",
        "Mo",
        "Tc",
        "Ru",
        "Rh",
        "Pd",
        "Ag",
        "Cd",
        "In",
        "Sn",
        "Sb",
        "Te",
        "I",
        "Xe",
        "Cs",
        "Ba",
        "La",
        "Ce",
        "Pr",
        "Nd",
        "Pm",
        "Sm",
        "Eu",
        "Gd",
        "Tb",
        "Dy",
        "Ho",
        "Er",
        "Tm",
        "Yb",
        "Lu",
        "Hf",
        "Ta",
        "W",
        "Re",
        "Os",
        "Ir",
        "Pt",
        "Au",
        "Hg",
        "Tl",
        "Pb",
        "Bi",
        "Po",
        "At",
        "Rn",
        "Fr",
        "Ra",
        "Ac",
        "Th",
        "Pa",
        "U",
        "Np",
        "Pu",
        "Am",
        "Cm",
        "Bk",
        "Cf",
        "Es",
        "Fm",
        "Md",
        "No",
        "Lr",
        "Rf",
        "Db",
        "Sg",
        "Bh",
        "Hs",
        "Mt",
        "Ds",
        "Rg",
        "Cn",
        "Nh",
        "Fl",
        "Mc",
        "Lv",
        "Ts",
        "Og",
    }
)
_DIATOMIC_POLYATOMIC_ELEMENTS = frozenset(
    {"H2", "N2", "O2", "O3", "F2", "Cl2", "Br2", "I2", "P4", "S8", "C60"}
)
_DIGITLESS_CHEM_ALLOWLIST = frozenset(
    {"KOH", "LiOH", "HCN", "KCN", "NaCN", "HBr", "KSCN", "HSCN", "NaSCN", "KOCN", "HOCN"}
)
_CHEM_TOKEN_SEGMENT_RE = re.compile(
    r"(\((?:[A-Z][a-z]?[0-9₀-₉]*)+\)[0-9₀-₉]*|[A-Z][a-z]?[0-9₀-₉]*)"
)
_CHEM_CANDIDATE_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?:[2-9]\d*)?"
    r"(?:"
    r"(?:[A-Z][a-z]?(?:[0-9₀-₉]+)?|\((?:[A-Z][a-z]?[0-9₀-₉]*)+\)[0-9₀-₉]+)+"
    r"(?:[0-9⁰¹²³⁴⁵⁶⁷⁸⁹]*[⁺⁻])?"
    r")"
    r"(?![A-Za-z0-9_₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]|\.\d)"
)
_UNICODE_SUB_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ₊₋", "0123456789aehijklmnoprstuvx+-")
_UNICODE_SUP_MAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ", "0123456789+-ni")
_UNICODE_SUB_RUN_RE = re.compile(r"[₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ₊₋]+")
_UNICODE_SUP_RUN_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ]+")
_ALGEBRAIC_UNICODE_POWER_RE = re.compile(r"((?<![A-Za-z])[a-z]|\))([⁰¹²³⁴⁵⁶⁷⁸⁹ⁿ]+)(?![⁺⁻])")
_MIXED_UNICODE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_$\\])"
    r"([A-Za-z0-9()]+(?:[₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ₊₋]+|[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ]+)+[A-Za-z0-9()₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ₊₋⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ]*)"
    r"(?![A-Za-z0-9_$])"
)
_MASK_DISPLAY_MATH_RE = re.compile(r"(?<!\\)\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]")
_MASK_INLINE_MATH_RE = re.compile(
    r"\\\([^\n]*?\\\)"
    r"|(?<!\\)\$(?![\s$])"
    # Ignore price gaps before a second opener while keeping tuples like "$1, 2$".
    r"(?!\d[\d,.]*(?:[ \t]*[-+–—/到至=<>≤≥≠≈×÷−]+\$"
    r"|[ \t]*(?:[-+–—/到至]|or|and)[ \t]*\\\$\d[\d,.]*(?=[，。；：;.!?]|$)"
    r"|(?:[ \t]+[A-Za-z]{2,})?"
    r"(?:[，。；：]|[.,:;!?][ \t]|/[一-鿿])[^$\n]*\$"
    r"(?=[a-zA-Z0-9{+−\\-]|[ \t]+(?:[a-zA-Z](?![a-zA-Z])|[0-9{+−\\-]|[dt]?frac\d|sqrt\d))))"
    r"(?:\\.|[^\\$\n])+?(?<!\s)\$"
    # A single variable, TeX command or expression can have inner padding
    # on just one side. Do not pair a price gap such as "$5 + $10".
    r"|(?<!\\)\$[ \t]*(?:[a-zA-Z]|[dt]?frac\d\d|sqrt\d|[-+−]?\\[A-Za-z](?:\\.|[^\\$\n])*?"
    r"|\d+(?:\.\d+)?(?=[ \t]*\$(?![a-zA-Z0-9{+−\\-]))"
    r"|(?=[-+−(a-zA-Z0-9])(?=[^$\n]*[=^_<>+\-*/])"
    r"[-+−a-zA-Z0-9\\^_=(){}\[\].<>*/ \t]*[a-zA-Z0-9)}\]])[ \t]*\$"
)
_BOARD_MATH_RE = re.compile(
    _MASK_DISPLAY_MATH_RE.pattern
    + "|"
    + _MASK_INLINE_MATH_RE.pattern
    + r"|(?P<unfinished>(?<!\\)(?:\$\$|\\\[)[\s\S]*\Z)"
)
_OPEN_MATH_RE = re.compile(
    r"(?<!\\)(?:\\\(|\$(?=[-−+]?(?:\\|[a-zA-Z](?![a-zA-Z])"
    r"|[({\[]|(?:[A-Z][a-z]?)+(?=[_^(\d+\\-]|$)"
    r"|\d+(?:\.\d+)?(?:[*^_=\\]|[-+](?!\\?\$)|/\d|[A-Za-z](?![A-Za-z])))))"
    r"[^\n]*"
)
# Markdown labels, paths and identifiers can contain perfectly plausible
# fragments (x_i or dfrac13). Preserve the whole literal before tokenization.
_BOARD_LITERAL_RE = re.compile(
    r"(?<![A-Za-z\\])!?\[[^\]\n]{0,512}\]\((?:[^()\n]|\([^()\n]*\))*\)"
    r"|(?:https?://|www\.)[^\s\u4e00-\u9fff，。！？；：、（）【】《》“”‘’<>\"'\])]+"
    r"|(?<![A-Za-z0-9_\\@={^+*/-])(?:"
    r"(?:[A-Za-z]:[\\/]|\\\\(?=[\w.-]+\\)|\.{1,2}/|[a-z][a-z0-9_.-]{2,128}/(?=[A-Za-z0-9_.-]+/))"
    r"[^\s，。！？；：、（）【】《》“”‘’<>\"'\])$]+"
    r"|[a-zA-Z0-9._+-]{1,64}@[a-zA-Z0-9.-]+\.[A-Za-z][A-Za-z0-9_]+(?:\^\d+)?"
    r"|[A-Za-z0-9_][A-Za-z0-9_{}^./-]{0,128}\.[A-Za-z][a-zA-Z0-9]{1,16}"
    r"|[a-zA-Z]{2,}\.[a-zA-Z]_(?:[A-Za-z0-9_]+|\{[A-Za-z0-9_]+\})"
    r"|[a-z][a-z0-9-]+(?:_(?:[A-Za-z0-9]+|\{[A-Za-z0-9_]+\})){2,}"
    r"|[a-zA-Z]?_[a-zA-Z0-9]_[a-zA-Z0-9_]+"
    r"|[A-Za-z]{3,}_[a-z]{3,}\^\d+"
    r")(?![A-Za-z0-9_^{}=+*/-])"
)
_TEX_CMD_RE = re.compile(r"\\[A-Za-z]+")
_PROSE_WORDS_RE = re.compile(
    r"\b(?:the|this|that|with|from|into|onto|about|above|below|between|which|where|when|while|"
    r"should|would|could|please|note|warning|example|because|therefore|however|is|are|was|were|"
    r"have|has|had|can|will|for|and|not|but|use|using|check|see|given|then|else)\b",
    re.IGNORECASE,
)
_STOP_PROSE_WORDS = frozenset(
    {
        "the",
        "this",
        "that",
        "with",
        "from",
        "into",
        "onto",
        "about",
        "above",
        "below",
        "between",
        "which",
        "where",
        "when",
        "while",
        "should",
        "would",
        "could",
        "please",
        "note",
        "warning",
        "example",
        "because",
        "therefore",
        "however",
        "is",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "can",
        "will",
        "for",
        "and",
        "not",
        "but",
        "use",
        "using",
        "check",
        "see",
        "given",
        "then",
        "else",
        "step",
        "case",
        "let",
        "if",
        "in",
        "on",
        "of",
        "to",
        "by",
        "at",
        "as",
        "or",
        "an",
        "be",
        "it",
        "we",
        "you",
        "find",
        "solve",
        "value",
        "values",
        "true",
        "false",
        "both",
        "each",
        "only",
        "json",
        "katex",
        "latex",
        "html",
        "usd",
        "do",
        "my",
        "go",
    }
)
_MATH_FUNC_WORDS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "arcsin",
        "arccos",
        "arctan",
        "sinh",
        "cosh",
        "tanh",
        "log",
        "ln",
        "lg",
        "exp",
        "lim",
        "max",
        "min",
        "sup",
        "inf",
        "det",
        "dim",
        "gcd",
        "lcm",
        "mod",
        "arg",
        "sqrt",
        "abs",
        "sgn",
        "rank",
        "tr",
        "diag",
        "ker",
        "im",
        "span",
        "iff",
    }
)
_STANDARD_SUBSCRIPT_WORDS = frozenset(
    {"max", "min", "net", "tot", "eff", "ext", "int", "out", "avg", "mid", "rms", "eq"}
)


def _clean_student_heading(raw: Any) -> str:
    """Strip internal curriculum-authoring markers and parenthetical notes from student-facing headings."""
    text = str(raw or "").strip()
    if not text:
        return ""
    cleaned = _INTERNAL_RESEARCH_PAREN_RE.sub("", text)
    cleaned = _INTERNAL_HEADING_MARKERS_RE.sub("", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    # A dash attached to a number, symbol or command is a unary minus.
    cleaned = re.sub(
        r"^(?:(?:[·•:：]|-(?=\s|$)(?!\s*[\d\\(]))\s*)+|(?:[·•:：]|(?<=\s)-)+$",
        "",
        cleaned,
    ).strip()
    if cleaned.endswith("面积恒等"):
        cleaned = f"{cleaned}式"
    return cleaned


def _clean_board_markdown_headings(md: str) -> str:
    """Apply ``_clean_student_heading`` to markdown heading lines without altering prose/code."""
    if not md:
        return ""
    out_lines: list[str] = []
    in_fence = False
    for line in md.splitlines(keepends=True):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if in_fence:
            out_lines.append(line)
            continue
        eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
        body = line[: len(line) - len(eol)] if eol else line
        m = _MD_HEADING_LINE_RE.match(body)
        if m:
            cleaned_title = _clean_student_heading(m.group(2))
            if cleaned_title:
                out_lines.append(f"{m.group(1)}{cleaned_title}{eol}")
            continue
        out_lines.append(line)
    return "".join(out_lines).strip()


def _unicode_scripts_to_latex(text: str) -> str:
    out = re.sub(r"([A-Za-z0-9\u0391-\u03c9])[\u0304\u0305]+", r"\\overline{\1}", text)
    out = _UNICODE_SUB_RUN_RE.sub(
        lambda m: (
            f"_{m.group(0).translate(_UNICODE_SUB_MAP)}"
            if len(m.group(0)) == 1
            else f"_{{{m.group(0).translate(_UNICODE_SUB_MAP)}}}"
        ),
        out,
    )
    out = _UNICODE_SUP_RUN_RE.sub(
        lambda m: (
            f"^{m.group(0).translate(_UNICODE_SUP_MAP)}"
            if len(m.group(0)) == 1
            else f"^{{{m.group(0).translate(_UNICODE_SUP_MAP)}}}"
        ),
        out,
    )
    return out


def _replace_bare_math_ops(expr: str) -> str:
    out = re.sub(r"(?:<=|≤)(?=\S)", r"\\le ", expr)
    out = re.sub(r"(?:<=|≤)", r"\\le", out)
    out = re.sub(r"(?:>=|≥)(?=\S)", r"\\ge ", out)
    out = re.sub(r"(?:>=|≥)", r"\\ge", out)
    out = re.sub(r"(?:!=|≠)(?=\S)", r"\\neq ", out)
    out = re.sub(r"(?:!=|≠)", r"\\neq", out)
    return out


def _normalize_combining_overline(expr: str) -> str:
    return re.sub(r"([A-Za-z0-9\u0391-\u03c9])[\u0304\u0305]+", r"\\overline{\1}", expr)


def _fix_text_equiv(tex: str) -> str:
    if r"\equiv" not in tex:
        return tex

    def _split_text_cmd(m: re.Match[str]) -> str:
        cmd = m.group(1)
        inner = m.group(2)
        if r"\equiv" not in inner:
            return m.group(0)
        parts = inner.split(r"\equiv")
        out: list[str] = []
        for i, part in enumerate(parts):
            if i > 0:
                out.append(r"{\equiv}")
            if part:
                out.append(f"\\{cmd}{{{part}}}")
        return "".join(out)

    return re.sub(r"\\(text|mathrm)\{([^{}]*)\}", _split_text_cmd, tex)


def _fix_bare_sqrt(tex: str) -> str:
    if r"\sqrt" not in tex:
        return tex
    return re.sub(r"(\\sqrt(?:\[[^\]]*\])?)(?!\s*(?:\{|[A-Za-z0-9\\]))", r"\1{\\cdot}", tex)


def _convert_latex_lists_to_markdown(text: str) -> str:
    if r"\begin{enumerate}" not in text and r"\begin{itemize}" not in text:
        return text

    def _rep_enum(m: re.Match[str]) -> str:
        body = m.group(1)
        items = [it.strip() for it in re.split(r"\\item\b", body) if it.strip()]
        return "\n".join(f"{idx}. {it}" for idx, it in enumerate(items, start=1))

    def _rep_item(m: re.Match[str]) -> str:
        body = m.group(1)
        items = [it.strip() for it in re.split(r"\\item\b", body) if it.strip()]
        return "\n".join(f"- {it}" for it in items)

    out = re.sub(
        r"(?<!\\)\$?\s*\\begin\{enumerate\}([\s\S]*?)\\end\{enumerate\}\s*\$?", _rep_enum, text
    )
    out = re.sub(r"(?<!\\)\$?\s*\\begin\{itemize\}([\s\S]*?)\\end\{itemize\}\s*\$?", _rep_item, out)
    return out


def _split_chem_stoich_prefix(token: str) -> tuple[str, str]:
    m = re.match(r"^([2-9]\d*)([A-Z(].*)$", token)
    if m:
        return m.group(1), m.group(2)
    return "", token


def _looks_like_chem_formula(formula: str) -> bool:
    if not formula or formula.startswith("PM"):
        return False
    charge_match = re.search(r"([0-9⁰¹²³⁴⁵⁶⁷⁸⁹]*[⁺⁻])$", formula)
    charge = charge_match.group(1) if charge_match else ""
    body = formula[: len(formula) - len(charge)] if charge else formula
    if not body:
        return False
    body_ascii = body.translate(_UNICODE_SUB_MAP)
    if body_ascii.startswith("PM"):
        return False

    pos = 0
    elements: list[str] = []
    has_two_letter_elem = False
    has_parens = False
    has_digit = bool(re.search(r"[0-9]", body_ascii))
    for seg_m in _CHEM_TOKEN_SEGMENT_RE.finditer(body):
        if seg_m.start() != pos:
            return False
        pos = seg_m.end()
        seg = seg_m.group(1)
        if seg.startswith("("):
            has_parens = True
            inner_m = re.match(r"^\((.+)\)([0-9₀-₉]*)$", seg)
            if not inner_m:
                return False
            inner, outer_cnt = inner_m.group(1), inner_m.group(2).translate(_UNICODE_SUB_MAP)
            if outer_cnt and outer_cnt.startswith("0"):
                return False
            if not outer_cnt and not charge:
                return False
            inner_pos = 0
            for em in re.finditer(r"([A-Z][a-z]?)([0-9₀-₉]*)", inner):
                if em.start() != inner_pos:
                    return False
                inner_pos = em.end()
                sym = em.group(1)
                cnt = em.group(2).translate(_UNICODE_SUB_MAP)
                if sym not in _PERIODIC_ELEMENTS:
                    return False
                if cnt and cnt.startswith("0"):
                    return False
                if len(sym) == 2:
                    has_two_letter_elem = True
                elements.append(sym)
            if inner_pos != len(inner):
                return False
        else:
            em = re.match(r"^([A-Z][a-z]?)([0-9₀-₉]*)$", seg)
            if not em:
                return False
            sym = em.group(1)
            cnt = em.group(2).translate(_UNICODE_SUB_MAP)
            if sym not in _PERIODIC_ELEMENTS:
                return False
            if cnt and cnt.startswith("0"):
                return False
            if len(sym) == 2:
                has_two_letter_elem = True
            elements.append(sym)
    if pos != len(body) or not elements:
        return False

    if len(elements) == 1:
        if charge:
            # Ions like H⁺, Cl⁻, Fe³⁺, Cu²⁺, O₂²⁻
            return (
                len(elements[0]) == 2
                or elements[0] in {"H", "O", "N", "S", "F", "I", "K"}
                or has_digit
            )
        if not has_digit:
            return False
        return body_ascii in _DIATOMIC_POLYATOMIC_ELEMENTS

    if has_digit or has_parens or charge:
        return True

    # Digitless, chargeless multi-element formula: guard against English words/acronyms
    if body_ascii in _DIGITLESS_CHEM_ALLOWLIST:
        return True
    return has_two_letter_elem


def _format_chem_latex(formula: str) -> str:
    charge_match = re.search(r"([0-9⁰¹²³⁴⁵⁶⁷⁸⁹]*[⁺⁻])$", formula)
    charge = charge_match.group(1) if charge_match else ""
    body = formula[: len(formula) - len(charge)] if charge else formula
    body_ascii = body.translate(_UNICODE_SUB_MAP)
    body_tex = re.sub(
        r"([A-Za-z)])(\d+)",
        lambda m: (
            f"{m.group(1)}_{m.group(2)}"
            if len(m.group(2)) == 1
            else f"{m.group(1)}_{{{m.group(2)}}}"
        ),
        body_ascii,
    )
    if charge:
        charge_ascii = charge.translate(_UNICODE_SUP_MAP)
        charge_tex = f"^{charge_ascii}" if len(charge_ascii) == 1 else f"^{{{charge_ascii}}}"
        return f"{body_tex}{charge_tex}"
    return body_tex


def _is_markdown_table_line(stripped: str) -> bool:
    if bool(re.match(r"^\|\s*:?-{2,}", stripped)):
        return True
    if (
        stripped.startswith("|")
        and stripped.endswith("|")
        and "=" not in stripped
        and "\\" not in stripped
        and " | " in stripped
    ):
        return True
    return False


def _is_prose_atom(word: str, *, beside_operator: bool = False) -> bool:
    # A sentence-initial "Compare" is just as much prose as "compare".
    # Keep functions, point names (ABC) and element runs (NaCl) available.
    lower = word.lower()
    if (
        lower in _MATH_FUNC_WORDS
        or word == "mol"
        or re.fullmatch(r"(?:[a-zA-Z]?d[xyztuvrs])+", word)
    ):
        return False
    if lower in _STOP_PROSE_WORDS or word in {"No", "no", "So", "so"}:
        return True
    # A single short lowercase factor (mgh, bcd) may start an equation.
    if beside_operator and len(word) == 3 and word.islower():
        return False
    return bool(
        len(word) >= 3 and word.isascii() and word.isalpha() and re.search("[a-z]{2}", word)
    )


def _is_standalone_bare_math_line(stripped: str) -> bool:
    if not stripped or "@@KM_" in stripped or "$" in stripped or "`" in stripped:
        return False
    if re.match(r"^(?:#{1,6}\s|>|[-*+]\s|\d+[.)、]\s)", stripped):
        return False
    # Exclude markdown table rows ONLY when genuinely a table separator or pipe-delimited table row
    if _is_markdown_table_line(stripped):
        return False
    if stripped[-1] in "。！？；:":
        return False
    if "：" in stripped or ": " in stripped:
        return False

    # Remove \text{...} / \mathrm{...} / \operatorname{...} / \begin{...} / \end{...} before prose checks
    probe = re.sub(r"\\(?:text|mathrm|operatorname|mbox)\{(?:[^{}]|\{[^{}]*\})*\}", " ", stripped)
    probe = re.sub(r"\\(?:begin|end)\{[^{}]*\}(?:\{[^{}]*\})?", " ", probe)
    if re.search(r"[\u4e00-\u9fff]", probe):
        return False
    if _PROSE_WORDS_RE.search(probe):
        return False
    probe_no_cmds = _TEX_CMD_RE.sub(" ", probe)
    for word in re.finditer(r"(?<!\S)[a-zA-Z]{2,}(?=[\s,;.!?]|$)", probe):
        before = probe[max(0, word.start() - 12) : word.start()]
        after = probe[word.end() : word.end() + 12]
        factor = re.search(r"[=+*/-]\s*$", before) or re.match(r"\s*(?:[=*/]|[+-]\s)", after)
        if _is_prose_atom(word[0], beside_operator=bool(factor)):
            return False
    lowercase_words = [w for w in re.findall(r"\b[a-z]{3,}\b", probe_no_cmds) if _is_prose_atom(w)]
    if len(lowercase_words) >= 2:
        return False

    has_tex_cmd = bool(_TEX_CMD_RE.search(stripped))
    has_relation = bool(re.search(r"(?:<=|>=|!=|(?<!-)>|<|=|≤|≥|≠)", probe_no_cmds))
    has_binary_op_and_script = bool(
        re.search(r"[+\-*/]", probe_no_cmds) and re.search(r"[\^_₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹]", probe_no_cmds)
    )
    if not (has_tex_cmd or has_relation or has_binary_op_and_script):
        return False
    # Exclude pure year ranges like 2021-2025 or simple numeric ranges
    if re.fullmatch(r"\d+(?:\.\d+)?\s*[-–—]\s*\d+(?:\.\d+)?", stripped):
        return False
    return True


def _scan_balanced_braces(s: str, pos: int) -> int:
    """Given ``s[pos] == '{'``, advance to index right after the matching ``'}'``."""
    depth = 0
    n = len(s)
    i = pos
    while i < n:
        ch = s[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth <= 0:
                return i + 1
        i += 1
    return n


def _scan_balanced_parens(s: str, pos: int, open_ch: str, close_ch: str) -> int | None:
    """Given ``s[pos] == open_ch``, return index after matching ``close_ch`` if balanced without CJK/masks."""
    depth = 0
    n = len(s)
    i = pos
    while i < n:
        ch = s[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            i = _scan_balanced_braces(s, i)
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
        elif "\u4e00" <= ch <= "\u9fff" or ch in "，。！？；：、（）【】《》“”‘’":
            return None
        i += 1
    return None


def _consume_tex_unit(s: str, pos: int) -> int:
    """Consume a TeX command with optional ``[...]`` / ``{...}`` args and chained ``_``/``^`` scripts."""
    n = len(s)
    if pos >= n or s[pos] != "\\":
        return pos
    m_begin = re.match(r"\\begin\{([A-Za-z*]+)\}", s[pos:])
    if m_begin:
        env = m_begin.group(1)
        end_tag = f"\\end{{{env}}}"
        end_idx = s.find(end_tag, pos + len(m_begin.group(0)))
        if end_idx != -1:
            return end_idx + len(end_tag)
    m_cmd = re.match(r"\\[A-Za-z]+", s[pos:])
    if not m_cmd:
        return min(n, pos + 2)
    i = pos + len(m_cmd.group(0))
    while i < n:
        j = i
        while j < n and s[j] == " ":
            j += 1
        if j < n and s[j] == "{":
            i = _scan_balanced_braces(s, j)
            continue
        if j < n and s[j] == "[" and j + 1 < n:
            end_sq = s.find("]", j + 1)
            if end_sq != -1 and end_sq + 1 < n and s[end_sq + 1] in "{^[":
                i = end_sq + 1
                continue
        if i < n and s[i] in "^_":
            if i + 1 < n and s[i + 1] == "{":
                i = _scan_balanced_braces(s, i + 1)
                continue
            m_sub = re.match(r"[A-Za-z0-9+\-]+", s[i + 1 :])
            if m_sub:
                i = i + 1 + len(m_sub.group(0))
                continue
        break
    return i


def _find_closing_pipe(s: str, pos: int) -> int | None:
    """Find closing ``|`` for inline bare absolute value starting at ``s[pos] == '|'``."""
    n = len(s)
    if pos + 2 >= n or s[pos] != "|" or s[pos + 1] in ("|", " ", "\t"):
        return None
    if pos > 0 and s[pos - 1] == "|":
        return None
    i = pos + 1
    has_math_char = False
    while i < n:
        ch = s[i]
        if ch == "\\":
            i = _consume_tex_unit(s, i)
            has_math_char = True
            continue
        if ch == "{":
            i = _scan_balanced_braces(s, i)
            has_math_char = True
            continue
        if "\u4e00" <= ch <= "\u9fff" or ch in "，。！？；：、（）【】《》“”‘’\r\n":
            return None
        if s[i : i + 5] == "@@KM_":
            return None
        if ch == "|":
            if i + 1 < n and s[i + 1] == "|":
                return None
            if s[i - 1] in (" ", "\t") or not has_math_char:
                return None
            return i + 1
        if ch.isalnum():
            has_math_char = True
        i += 1
    return None


def _normalize_inline_math_in_line(line: str, masks: list[str]) -> str:
    """Pass 1B: wrap inline bare LaTeX, bare abs values, and bare scripts/equations in ``$...$``."""
    stripped = line.strip()
    if not stripped or _is_markdown_table_line(stripped):
        return line
    if not any(ch in line for ch in ("\\", "|", "^", "_", "=", "<", ">", "≤", "≥", "≠")):
        return line

    # Preserve leading markdown structural prefix (# heading, > quote, - list, 1. list)
    prefix_m = re.match(r"^(\s*(?:#{1,6}\s+|>\s*|[-*+]\s+|\d+[.)、]\s+))", line)
    prefix = prefix_m.group(1) if prefix_m else ""
    body = line[len(prefix) :]
    if not body:
        return line

    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", body))
    # Tokenize body preserving brace depth inside TeX/scripts
    tokens: list[tuple[str, str, bool]] = []  # (kind, text, is_seed)
    n = len(body)
    i = 0
    while i < n:
        # 1. Existing mask placeholder
        if body[i : i + 5] == "@@KM_":
            m_km = re.match(r"@@KM_\d+@@", body[i:])
            if m_km:
                tokens.append(("BOUNDARY", m_km.group(0), False))
                i += len(m_km.group(0))
                continue

        # 2. Markdown bold/italic delimiters
        if body[i : i + 2] in ("**", "__"):
            tokens.append(("BOUNDARY", body[i : i + 2], False))
            i += 2
            continue

        # 3. TeX command / env
        if body[i] == "\\":
            if i + 1 < n and (body[i + 1].isalpha() or body[i + 1] in "{}|"):
                end = _consume_tex_unit(body, i)
                tokens.append(("TEX", body[i:end], True))
                i = end
                continue
            if i + 1 < n and body[i + 1] in ",;!\\":
                tokens.append(("TEX_SYM", body[i : i + 2], body[i + 1] == "\\"))
                i += 2
                continue

        # 4. Inline bare absolute value |...|
        if body[i] == "|":
            end_pipe = _find_closing_pipe(body, i)
            if end_pipe is not None:
                tokens.append(("ABS", body[i:end_pipe], True))
                i = end_pipe
                continue
            tokens.append(("BOUNDARY", "|", False))
            i += 1
            continue

        # 5. Bare leading script e.g. ^{18}O or _{...}
        if body[i] in "^_":
            if i + 1 < n and body[i + 1] == "{":
                end_b = _scan_balanced_braces(body, i + 1)
                while end_b < n and body[end_b] in "^_":
                    if end_b + 1 < n and body[end_b + 1] == "{":
                        end_b = _scan_balanced_braces(body, end_b + 1)
                    else:
                        m_s = re.match(r"[A-Za-z0-9+\-]+", body[end_b + 1 :])
                        if m_s:
                            end_b = end_b + 1 + len(m_s.group(0))
                        else:
                            break
                m_tail = re.match(r"[A-Za-z0-9]+", body[end_b:])
                if m_tail:
                    end_b += len(m_tail.group(0))
                tokens.append(("SCRIPT", body[i:end_b], True))
                i = end_b
                continue

        # 6. Whitespace
        if body[i] in " \t":
            j = i + 1
            while j < n and body[j] in " \t":
                j += 1
            tokens.append(("SPACE", body[i:j], False))
            i = j
            continue

        # 7. CJK / Chinese punctuation / ASCII semicolon & colon
        ch = body[i]
        if "\u4e00" <= ch <= "\u9fff" or ch in "，。！？；：、（）【】《》“”‘’·—…;:":
            tokens.append(("BOUNDARY", ch, False))
            i += 1
            continue

        # 8. Comma
        if ch == ",":
            tokens.append(("COMMA", ",", False))
            i += 1
            continue

        # 9. Multi-char / single-char math operators
        m_op = re.match(r"<=|>=|!=|==|≤|≥|≠|[=<>+\-*/±×÷·~≈&−]", body[i:])
        if m_op:
            op = m_op.group(0)
            # Arrow `->` or `<->` is only treated as boundary in Chinese prose unless inside math
            if body[i : i + 2] == "->" or body[i : i + 3] == "<->":
                arrow = "<->" if body[i : i + 3] == "<->" else "->"
                tokens.append(("ARROW", arrow, False))
                i += len(arrow)
                continue
            tokens.append(("OP", op, False))
            i += len(op)
            continue

        # 10. Parentheses / Brackets (may have trailing ^ or _ script like (-2)^4 or (x+1)_n)
        if ch in "([":
            tokens.append(("LPAREN", ch, False))
            i += 1
            continue
        if ch in ")]":
            tokens.append(("RPAREN", ch, False))
            i += 1
            # Check immediate ^ / _ script right after ) or ]
            if i < n and body[i] in "^_":
                sc_start = i
                valid_sc = False
                while i < n and body[i] in "^_":
                    op_sc = body[i]
                    if i + 1 < n and body[i + 1] == "{":
                        i = _scan_balanced_braces(body, i + 1)
                        valid_sc = True
                    elif op_sc == "^" and i + 1 < n and body[i + 1] == "(":
                        end_p = _scan_balanced_parens(body, i + 1, "(", ")")
                        if end_p is not None:
                            i = end_p
                            valid_sc = True
                        else:
                            break
                    else:
                        m_s = re.match(r"[A-Za-z0-9+\-]+", body[i + 1 :])
                        if m_s:
                            i = i + 1 + len(m_s.group(0))
                            valid_sc = True
                        else:
                            break
                if valid_sc:
                    # Also include immediate trailing factor like m in (2^n-1)m
                    m_fac = re.match(r"[A-Za-z](?![a-z])", body[i:])
                    if m_fac:
                        i += len(m_fac.group(0))
                    tokens.append(("SCRIPT", body[sc_start:i], True))
            continue

        # 11. Identifier / number / Unicode Greek (possibly with prime ' or chained _ / ^ scripts like x_0, A^*, F'(ξ), α1)
        m_id = re.match(r"(?:[A-Za-z0-9\u0391-\u03C9]+(?:\.[0-9]+)?|\.[0-9]+|∞)(?:'|′)?", body[i:])
        if m_id:
            base = m_id.group(0)
            j = i + len(base)
            has_script = False
            sc_pos = j
            while sc_pos < n and body[sc_pos] in "^_":
                op_sc = body[sc_pos]
                if sc_pos + 1 < n and body[sc_pos + 1] == "{":
                    sc_pos = _scan_balanced_braces(body, sc_pos + 1)
                    has_script = True
                elif op_sc == "^" and sc_pos + 1 < n and body[sc_pos + 1] == "(":
                    end_p = _scan_balanced_parens(body, sc_pos + 1, "(", ")")
                    if end_p is not None:
                        sc_pos = end_p
                        has_script = True
                    else:
                        break
                else:
                    sub_pat = (
                        r"[A-Za-z0-9+\-*]+"
                        if op_sc == "^"
                        else r"(?:[A-Za-z0-9+\-]+|[\u4e00-\u9fff]{1,2})"
                    )
                    m_sub = re.match(sub_pat, body[sc_pos + 1 :])
                    if op_sc == "_" and not has_script:
                        # Guard against snake_case English words like pep_2012, user_id and Atlas IDs like j_math.u01.t05
                        if not re.fullmatch(r"[A-Z]{1,3}|[A-Za-z0-9\u0391-\u03C9]{1,2}", base):
                            break
                        if m_sub:
                            sub_val = m_sub.group(0)
                            if re.fullmatch(r"[a-z]{3,}", sub_val):
                                after_sub = body[sc_pos + 1 + len(sub_val) :]
                                if (
                                    re.match(r"\.[a-z]\d+", after_sub)
                                    or sub_val not in _STANDARD_SUBSCRIPT_WORDS
                                ):
                                    break
                    if m_sub:
                        sc_pos = sc_pos + 1 + len(m_sub.group(0))
                        has_script = True
                    else:
                        break
            if has_script:
                # Include immediate single-letter factor like m in 2^(n-1)m
                if (
                    sc_pos < n
                    and body[sc_pos].isalpha()
                    and (sc_pos + 1 >= n or not body[sc_pos + 1].isalpha())
                ):
                    sc_pos += 1
                tokens.append(("SCRIPT", body[i:sc_pos], True))
                i = sc_pos
                continue

            # Plain identifier, Greek letter, or number
            base_clean = base.rstrip("'′")
            if _is_prose_atom(base_clean):
                tokens.append(("PROSE_WORD", base, False))
            else:
                tokens.append(("MATH_ATOM", base, False))
            i = j
            continue

        # 12. Anything else (ASCII period, exclamation, etc.) -> boundary
        tokens.append(("BOUNDARY", ch, False))
        i += 1

    # Helper to find non-space neighbor kind
    def _prev_nonspace(idx: int) -> int | None:
        k = idx - 1
        while k >= 0 and tokens[k][0] == "SPACE":
            k -= 1
        return k if k >= 0 else None

    def _next_nonspace(idx: int) -> int | None:
        k = idx + 1
        while k < len(tokens) and tokens[k][0] == "SPACE":
            k += 1
        return k if k < len(tokens) else None

    _COMPAT = frozenset({"TEX", "TEX_SYM", "ABS", "SCRIPT", "MATH_ATOM", "OP", "LPAREN", "RPAREN"})

    # Mark equation/relation OP seeds when CJK is present on the line
    if has_cjk:
        for idx, (kind, txt, is_seed) in enumerate(tokens):
            if kind == "OP" and txt in {"=", "<=", ">=", "!=", "≤", "≥", "≠"}:
                p_idx = _prev_nonspace(idx)
                n_idx = _next_nonspace(idx)
                if p_idx is not None and n_idx is not None:
                    pk, nk = tokens[p_idx][0], tokens[n_idx][0]
                    if pk in _COMPAT and nk in _COMPAT and pk != "OP" and nk != "OP":
                        tokens[idx] = (kind, txt, True)

    if not any(t[2] for t in tokens):
        return line

    # A comma in a complete argument list, coordinate or interval joins
    # operands even if only one side has a math seed. Don't cross prose.
    groups: list[list[int]] = []
    interval_ends: set[int] = set()
    for pos, (kind, _, _) in enumerate(tokens):
        if kind == "LPAREN":
            groups.append([])
        elif kind == "COMMA" and groups:
            groups[-1].append(pos)
        elif kind == "RPAREN" and groups:
            commas = groups.pop()
            if commas:
                interval_ends.add(pos)
                for comma in commas:
                    tokens[comma] = ("MATH_ATOM", ",", False)
        elif kind not in _COMPAT and kind != "SPACE":
            groups.clear()

    # Expand left and right from each seed
    spans: list[tuple[int, int]] = []
    nt = len(tokens)

    def _has_seed_ahead(start_idx: int) -> bool:
        k = start_idx
        while k < nt and tokens[k][0] == "SPACE":
            k += 1
        while k < nt and tokens[k][0] in _COMPAT:
            if tokens[k][2]:
                return True
            k += 1
        return False

    for idx, (_, _, is_seed) in enumerate(tokens):
        if not is_seed:
            continue
        left = idx
        right = idx + 1

        # Expand left
        while left > 0:
            prev_k = left - 1
            pk, pt, _ = tokens[prev_k]
            if pk == "SPACE":
                p2 = _prev_nonspace(prev_k)
                if p2 is not None and tokens[p2][0] in _COMPAT:
                    left = prev_k
                    continue
                break
            if pk == "COMMA":
                p2 = _prev_nonspace(prev_k)
                if p2 is not None and tokens[p2][0] in _COMPAT:
                    # Only cross comma leftward if there's a seed or op on the left
                    k_scan = p2
                    found_math = False
                    while k_scan >= 0 and tokens[k_scan][0] in (_COMPAT | {"SPACE"}):
                        if tokens[k_scan][2] or tokens[k_scan][0] == "OP":
                            found_math = True
                            break
                        k_scan -= 1
                    if found_math:
                        left = prev_k
                        continue
                break
            if pk in _COMPAT:
                left = prev_k
                continue
            break

        # Expand right
        while right < nt:
            nk, nt_txt, _ = tokens[right]
            if nk == "SPACE":
                n2 = _next_nonspace(right)
                if n2 is not None and tokens[n2][0] in _COMPAT:
                    right = right + 1
                    continue
                break
            if nk == "COMMA":
                if _has_seed_ahead(right + 1):
                    right = right + 1
                    continue
                n2 = _next_nonspace(right)
                if n2 is not None and tokens[n2][0] in {"OP", "ABS", "TEX", "SCRIPT"}:
                    right = right + 1
                    continue
                break
            if nk in _COMPAT:
                right = right + 1
                continue
            break

        # Trim leading/trailing SPACE, COMMA, and dangling binary OP / unmatched parens
        while left < right and tokens[left][0] in {"SPACE", "COMMA"}:
            left += 1
        while right > left and tokens[right - 1][0] in {"SPACE", "COMMA"}:
            right -= 1
        # Trim leading binary operator (keep unary `-` or `±`)
        while (
            left < right and tokens[left][0] == "OP" and tokens[left][1] not in {"-", "−", "±", "+"}
        ):
            left += 1
        if left < right and tokens[left][0] == "OP" and tokens[left][1] == "+":
            # Leading `+` at start of math span is usually binary residue like `(浓) + MnO_2`
            left += 1
            while left < right and tokens[left][0] == "SPACE":
                left += 1
        while right > left and tokens[right - 1][0] == "OP":
            right -= 1
            while right > left and tokens[right - 1][0] == "SPACE":
                right -= 1

        # Trim unmatched outer parens/brackets (both leading and trailing)
        def _balance_trim(l_idx: int, r_idx: int) -> tuple[int, int]:
            changed = True
            while changed and l_idx < r_idx:
                changed = False
                stack: list[str] = []
                pair = {"(": ")", "[": "]"}
                unmatched_open: list[int] = []
                for pos_i in range(l_idx, r_idx):
                    tk, tv, _ = tokens[pos_i]
                    if tk == "LPAREN":
                        stack.append(tv)
                        unmatched_open.append(pos_i)
                    elif tk == "RPAREN":
                        # A half-open interval may legitimately close ( with ] or [ with ).
                        if stack and (pair.get(stack[-1]) == tv or pos_i in interval_ends):
                            stack.pop()
                            unmatched_open.pop()
                        elif pos_i == l_idx:
                            l_idx += 1
                            changed = True
                            break
                        elif pos_i == r_idx - 1:
                            r_idx -= 1
                            changed = True
                            break
                if not changed and unmatched_open:
                    if unmatched_open[0] == l_idx:
                        l_idx += 1
                        changed = True
                    elif unmatched_open[-1] == r_idx - 1:
                        r_idx -= 1
                        changed = True
                while l_idx < r_idx and tokens[l_idx][0] in {"SPACE", "COMMA"}:
                    l_idx += 1
                while r_idx > l_idx and tokens[r_idx - 1][0] in {"SPACE", "COMMA"}:
                    r_idx -= 1
                # Also strip any dangling binary operator exposed at the edge after trimming parens
                if l_idx < r_idx and tokens[r_idx - 1][0] == "OP":
                    r_idx -= 1
                    changed = True
                    while r_idx > l_idx and tokens[r_idx - 1][0] in {"SPACE", "COMMA"}:
                        r_idx -= 1
            return l_idx, r_idx

        left, right = _balance_trim(left, right)
        if left < right and any(tokens[k][2] for k in range(left, right)):
            spans.append((left, right))

    if not spans:
        return line

    # Merge overlapping or space-adjacent spans
    spans.sort()
    merged: list[tuple[int, int]] = []
    for s_idx, e_idx in spans:
        if merged:
            prev_s, prev_e = merged[-1]
            if s_idx <= prev_e:
                merged[-1] = (prev_s, max(prev_e, e_idx))
                continue
            if all(tokens[k][0] in {"SPACE", "COMMA"} for k in range(prev_e, s_idx)):
                if all(tokens[k][0] == "SPACE" for k in range(prev_e, s_idx)):
                    merged[-1] = (prev_s, e_idx)
                    continue
        merged.append((s_idx, e_idx))

    # Reconcile split set-builder \{...\} or \left...\right spans when no CJK separates them
    reconciled: list[tuple[int, int]] = []
    mi = 0
    while mi < len(merged):
        cur_s, cur_e = merged[mi]
        span_txt = "".join(tokens[k][1] for k in range(cur_s, cur_e))
        brace_bal = span_txt.count(r"\{") - span_txt.count(r"\}")
        lr_bal = len(re.findall(r"\\left\b", span_txt)) - len(re.findall(r"\\right\b", span_txt))
        while (brace_bal > 0 or lr_bal > 0) and mi + 1 < len(merged):
            nxt_s, nxt_e = merged[mi + 1]
            between = "".join(tokens[k][1] for k in range(cur_e, nxt_s))
            if _CJK_RE.search(between) or "@@KM_" in between:
                break
            cur_e = nxt_e
            mi += 1
            span_txt = "".join(tokens[k][1] for k in range(cur_s, cur_e))
            brace_bal = span_txt.count(r"\{") - span_txt.count(r"\}")
            lr_bal = len(re.findall(r"\\left\b", span_txt)) - len(
                re.findall(r"\\right\b", span_txt)
            )
        reconciled.append((cur_s, cur_e))
        mi += 1
    merged = reconciled

    # Build output replacing merged spans with masked `$...$`
    out_parts: list[str] = [prefix]
    cursor = 0
    for s_idx, e_idx in merged:
        if cursor < s_idx:
            out_parts.append("".join(tokens[k][1] for k in range(cursor, s_idx)))
        inner = "".join(tokens[k][1] for k in range(s_idx, e_idx)).strip()
        if inner:
            inner = re.sub(r"_([\u4e00-\u9fff]{1,2})(?![\u4e00-\u9fff])", r"_{\\text{\1}}", inner)
            inner = _normalize_combining_overline(_replace_bare_math_ops(inner))
            m_idx = len(masks)
            masks.append(f"${inner}$")
            out_parts.append(f"@@KM_{m_idx}@@")
        cursor = e_idx
    if cursor < nt:
        out_parts.append("".join(tokens[k][1] for k in range(cursor, nt)))
    return "".join(out_parts)


def _trim_inline_math(formula: str) -> str:
    if formula.startswith("$") and not formula.startswith("$$"):
        return "$" + formula[1:-1].strip() + "$"
    return formula


def _mask_board_literals(text: str, masks: list[str] | None = None, prefix: str = "") -> str:
    if not any(marker in text for marker in (".", "_", "/", "\\", "](")):
        return text

    def replace(match: re.Match[str]) -> str:
        literal = match[0]
        # The optional index of a radical can look like a Markdown link.
        if literal.startswith("[") and text[
            max(0, match.start() - 96) : match.start()
        ].rstrip().endswith(r"\sqrt"):
            return literal
        if masks is None:
            # Validation and clipping use offsets into the original source.
            return " " * len(literal) if _MATH_DELIMITER.search(literal) else literal
        masks.append(literal)
        return f"@@{prefix}{len(masks) - 1}@@"

    return _BOARD_LITERAL_RE.sub(replace, text)


def _mask_board_code(text: str, masks: list[str] | None = None, prefix: str = "") -> str:
    """Match the Markdown scanner's fence lengths, open fences and inline literals."""
    if not any(marker in text for marker in ("`", "~~~", r"\verb")):
        return text
    parts = []
    for span in scan_spans(text):
        if span.kind == "code" and masks is None:
            # Preserve exact source offsets when checking and clipping a completed step.
            parts.append(" " * (span.end - span.start))
        elif span.kind == "code" and masks is not None:
            parts.append(f"@@{prefix}{len(masks)}@@")
            masks.append(span.body)
        else:
            parts.append(text[span.start : span.end])
    return "".join(parts)


def _normalize_board_katex(text: str) -> str:
    """Normalize standalone bare math lines, inline bare math, and chemical/Unicode formulas to KaTeX.

    Skips existing ``$...$``, ``$$...$$``, ``\\(...\\)``, ``\\[...\\]``, inline `` `...` ``,
    fenced code blocks, and ``http(s)://`` URLs.
    """
    if not text:
        return "" if text is None else str(text)

    masks: list[str] = []

    def _mask(match: re.Match[str]) -> str:
        idx = len(masks)
        masks.append(match.group(0))
        return f"@@KM_{idx}@@"

    def _mask_math(match: re.Match[str]) -> str:
        if match["unfinished"]:
            return _mask(match)
        idx = len(masks)
        formula = expand_compact_commands(_trim_inline_math(match[0]))
        masks.append(_fix_text_equiv(_normalize_combining_overline(formula)))
        return f"@@KM_{idx}@@"

    masked = _mask_board_code(text, masks, "KM_")
    masked = _mask_board_literals(masked, masks, "KM_")
    masked = restore_decoded_commands(masked)
    if r"\begin{enumerate}" in masked or r"\begin{itemize}" in masked:
        masked = _convert_latex_lists_to_markdown(masked)
    if "$" in masked or "\\(" in masked or "\\[" in masked:
        masked = _BOARD_MATH_RE.sub(_mask_math, masked)
    # A partial formula already has a delimiter. Bare-math recovery must
    # not turn its unfinished command into a second, nested span.
    masked = _OPEN_MATH_RE.sub(_mask, masked)
    masked = expand_compact_commands(masked)

    # Convert literal escaped `\n` outside math/code/URLs into real newlines
    # (keep lowercase `\neq`, `\nu`, `\nabla`, `\notin`, etc. intact)
    if "\\n" in masked:
        masked = re.sub(r"\\n(?![a-z])", "\n", masked)

    # Algebraic Unicode powers (a², x³, (x+1)²) -> ASCII ^ so Pass 1B wraps the whole
    # expression; otherwise Pass 3 wraps only the token and splits `2(3a²b+a-b)`.
    # Single lowercase-letter / `)` bases only: keeps units (cm³) and ions (Cu²⁺) intact.
    masked = _ALGEBRAIC_UNICODE_POWER_RE.sub(
        lambda m: f"{m.group(1)}^{m.group(2).translate(_UNICODE_SUP_MAP)}", masked
    )

    # Pass 1: Standalone bare math lines -> $$...$$ (normalizing <=, >=, !=)
    lines_out: list[str] = []
    for line in masked.splitlines(keepends=True):
        eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
        body = line[: len(line) - len(eol)] if eol else line
        stripped = body.strip()
        if _is_standalone_bare_math_line(stripped):
            indent = body[: len(body) - len(body.lstrip())]
            expr = _unicode_scripts_to_latex(stripped)
            expr = _fix_text_equiv(_replace_bare_math_ops(expr))
            idx = len(masks)
            masks.append(f"$${expr}$$")
            lines_out.append(f"{indent}@@KM_{idx}@@{eol}")
        else:
            lines_out.append(line)
    masked = "".join(lines_out)

    # Pass 1B: Inline bare LaTeX, bare exponents/subscripts & inline bare abs in mixed prose
    lines_1b: list[str] = []
    for line in masked.splitlines(keepends=True):
        eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
        body = line[: len(line) - len(eol)] if eol else line
        norm_body = _normalize_inline_math_in_line(body, masks)
        lines_1b.append(f"{norm_body}{eol}")
    masked = "".join(lines_1b)

    # Pass 2: Chemical formulas & ions -> $\mathrm{...}$ (skipping PM2.5 and ordinary English words)
    def _replace_chem(match: re.Match[str]) -> str:
        raw_tok = match.group(0)
        stoich, formula = _split_chem_stoich_prefix(raw_tok)
        if not _looks_like_chem_formula(formula):
            return raw_tok
        idx = len(masks)
        masks.append(f"$\\mathrm{{{_format_chem_latex(formula)}}}$")
        return f"{stoich}@@KM_{idx}@@"

    masked = _CHEM_CANDIDATE_RE.sub(_replace_chem, masked)

    # Pass 3: Remaining mixed Unicode subscript/superscript tokens -> $...$
    def _replace_unicode_token(match: re.Match[str]) -> str:
        tok = match.group(1)
        idx = len(masks)
        masks.append(f"${_unicode_scripts_to_latex(tok)}$")
        return f"@@KM_{idx}@@"

    masked = _MIXED_UNICODE_TOKEN_RE.sub(_replace_unicode_token, masked)

    # Restore masks in reverse order so nested masks resolve cleanly
    for idx in range(len(masks) - 1, -1, -1):
        masked = masked.replace(f"@@KM_{idx}@@", masks[idx])
    return masked


_CHEM_UNAMBIGUOUS_METALS = frozenset(
    {
        "Na",
        "Mg",
        "Al",
        "Si",
        "Cl",
        "Ca",
        "Mn",
        "Fe",
        "Cu",
        "Zn",
        "Br",
        "Ag",
        "Ba",
        "Pt",
        "Au",
        "Hg",
        "Pb",
        "Li",
        "Cr",
        "Ni",
        "Sn",
        "Sb",
        "He",
        "Ne",
        "Ar",
        "Kr",
        "Xe",
        "Be",
        "Sc",
        "Ti",
        "Co",
        "Ga",
        "Ge",
        "Se",
        "Rb",
        "Sr",
        "Zr",
        "Nb",
        "Mo",
        "Pd",
        "Cd",
        "Te",
        "Cs",
        "La",
        "Bi",
    }
)
_CHEM_PROTECTED_WRAPPER_RE = re.compile(
    r"\\(?:ce|pu|mathrm|text|mathbf|operatorname|mathit|xrightarrow|xleftarrow)\s*\{"
)
_ASCII_CHARGE_SUP_MAP = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")
_CHEM_INSIDE_MATH_CONST_RE = re.compile(
    r"(?<![A-Za-z_\\])(K_(?:\{sp\}|sp|w|a|b)|N_\{?A\}?|V_\{?m\}?|pH|pOH)(?![A-Za-z0-9_])"
)
_CHEM_OUTSIDE_COMPOUND_UNIT_RE = re.compile(
    r"(?<![A-Za-z_\\/$])(kJ/mol|g/mol|L/mol|mol/L|mol/kg|g/cm\^3|g/mL)(?![A-Za-z0-9_/])"
)
_CHEM_INSIDE_MATH_UNIT_RE = re.compile(
    r"(?<![A-Za-z_\\])(kJ/mol|g/mol|L/mol|mol/L|mol/kg|g/cm\^3|g/mL|mol|mL|kJ)\b"
)
_CHEM_INSIDE_MATH_TOKEN_RE = re.compile(
    r"(?<![A-Za-z_\\])"
    r"(\d*(?:[A-Z][a-z]?(?:_(?:\{(?:\d+|[nmxy]|[12]?[nm](?:[+-]\d+)?)\}|[0-9nmxy])|[0-9₀-₉]*)"
    r"|\([A-Za-z0-9_{}()₀-₉]+\)(?:_(?:\{(?:\d+|[nmxy]|[12]?[nm](?:[+-]\d+)?)\}|[0-9nmxy])|[0-9₀-₉]*))+)"
    r"(?![a-z])(?:\^(?:\{([0-9]*[+-])\}|([0-9]*[+-])))?"
)
_CHEM_ALG_SUB_RE = re.compile(r"_(?:\{[^}]*[nmxy][^}]*\}|[nmxy])")
_CHEM_TEXT_WRAP_PURE_RE = re.compile(r"^(?:[A-Z][a-z]?(?:[A-Z][a-z]?|\d|\(|\))+|[HBCNOFPSKIVWU])$")


def _chem_charge(match: re.Match[str], masks: list[str]) -> str | None:
    """Return None when an apparent charge is a numeric power and a binary sign."""
    if match[2]:
        return match[2]
    charge = match[3] or ""
    if len(charge) <= 1:
        return charge

    # Resolve the token following an unbraced charge before deciding between
    # Fe^3+ followed by an arrow and PC^2- followed by a radical or number.
    after = match.string[match.end() : match.end() + 128]
    tail = re.sub(r"^(?:\\[,;! ]|\\q?quad\b|[\s~])+", "", after)
    placeholder = re.match(r"@@(?:CM|CL)_(\d{1,8})@@", tail)
    if placeholder and (idx := int(placeholder[1])) < len(masks):
        tail = masks[idx]
    if re.match(
        r"(?:\\mathrm{)?\((?:aq|s|l|g)\)|\\(?:to|[a-z]*arrow[a-z]*|rightleftharpoons|cdot|times|right|text)\b",
        tail,
    ):
        return charge
    # Adjacent cation/anion charges end the species, e.g. Cu^2+SO_4^2-.
    if re.match(r"[A-Z][A-Za-z0-9_{}]*\^(?:\{\d*[+-]\}|\d*[+-](?!\w))", tail):
        return charge
    word = re.match(r"[a-z]+", tail)
    if word and (
        tail == after
        or len(word[0]) == 1
        or word[0] in _MATH_FUNC_WORDS
        or re.fullmatch("[xyztuv]{2,3}", word[0])
    ):
        return None
    if re.match(r"[A-Z0-9({\[\\\u0391-\u03C9∞]|\.\d", tail):
        return None
    return charge


def _format_inside_math_chem_tex(body: str, charge: str) -> str:
    body_ascii = body.translate(_UNICODE_SUB_MAP)
    # Normalize bare element digits (H2O -> H_2O, NH4 -> NH_4, CO12 -> CO_{12})
    # while leaving existing _2 / _{2} untouched.
    out: list[str] = []
    i = 0
    n = len(body_ascii)
    while i < n:
        ch = body_ascii[i]
        if ch == "_":
            if i + 1 < n and body_ascii[i + 1] == "{":
                end_b = _scan_balanced_braces(body_ascii, i + 1)
                out.append(body_ascii[i:end_b])
                i = end_b
            else:
                m_d = re.match(r"_\d+", body_ascii[i:])
                if m_d:
                    out.append(m_d.group(0))
                    i += len(m_d.group(0))
                else:
                    out.append(ch)
                    i += 1
            continue
        if ch.isdigit() and i > 0 and (body_ascii[i - 1].isalpha() or body_ascii[i - 1] == ")"):
            j = i
            while j < n and body_ascii[j].isdigit():
                j += 1
            digs = body_ascii[i:j]
            out.append(f"_{digs}" if len(digs) == 1 else f"_{{{digs}}}")
            i = j
            continue
        out.append(ch)
        i += 1
    body_tex = "".join(out)
    if charge:
        if len(charge) == 1:
            return f"{body_tex}^{charge}"
        return f"{body_tex}^{{{charge}}}"
    return body_tex


def _looks_like_math_chem_token(body: str, charge: str) -> bool:
    # Handle algebraic organic formulas FIRST (C_n has skeleton 'Cn' which would look like [A-Z][a-z]!)
    if _CHEM_ALG_SUB_RE.search(body):
        if body in ("C_n", "C_{n}", "C_m", "C_{m}"):
            return True
        probe_alg = re.sub(r"_(?:\{[^}]+\}|[0-9A-Za-z])", "2", body)
        probe_alg = re.sub(r"X(?=\d|_|$)", "Cl", probe_alg)
        return _looks_like_chem_formula(probe_alg)
    skeleton = body.translate(_UNICODE_SUB_MAP).replace("_", "").replace("{", "").replace("}", "")
    if not skeleton:
        return False
    # Handle single bare two-letter elements (Cu, Fe, Al, Zn, etc.) before _looks_like_chem_formula
    if not charge and not re.search(r"[0-9()]", skeleton) and re.fullmatch(r"[A-Z][a-z]", skeleton):
        return skeleton in _CHEM_UNAMBIGUOUS_METALS
    # Handle organic alkyl R / R_1 / R_2 with functional groups (R_1COOR_2, R_1COONa, R_2OH, RCOOH, ROH, RCHO)
    if re.search(r"R(?:_(?:\{\d+\}|\d+)|\d*)?(?:COO|OH|CHO|NH|SH|X)", body):
        probe_r = re.sub(r"R(?:_(?:\{\d+\}|\d+)|\d*)?", "CH3", skeleton)
        probe_r = re.sub(r"X(?=\d|$)", "Cl", probe_r)
        if _looks_like_chem_formula(probe_r):
            return True
    # Handle halogen wildcard formulas (HX, RX, CH_3CH_2X, C_2H_5X, CX_4)
    if "X" in skeleton and skeleton not in ("Xe",):
        if skeleton in ("HX", "RX"):
            return True
        if len(skeleton) >= 2:
            probe_x = re.sub(r"X(?=\d|$)", "Cl", skeleton)
            if _looks_like_chem_formula(probe_x):
                return True
    charge_uni = charge.translate(_ASCII_CHARGE_SUP_MAP) if charge else ""
    probe = f"{skeleton}{charge_uni}" if charge_uni else skeleton
    if _looks_like_chem_formula(probe):
        return True
    return False


def _format_alg_chem_tex(body: str, charge: str) -> str:
    """Format algebraic-subscript chem formula such as C_nH_{2n+2} -> \\mathrm{C}_n\\mathrm{H}_{2n+2}."""
    parts = re.split(r"(_\{[^}]+\}|_[0-9A-Za-z])", body.translate(_UNICODE_SUB_MAP))
    out: list[str] = []
    for p in parts:
        if not p:
            continue
        if p.startswith("_"):
            out.append(p)
        else:
            out.append(f"\\mathrm{{{_format_inside_math_chem_tex(p, '')}}}")
    res = "".join(out)
    if charge:
        res += f"^{charge}" if len(charge) == 1 else f"^{{{charge}}}"
    return res


def normalize_chem_latex_inside_math(tex: str) -> str:
    """Wrap bare chemical formulas, ions, constants, and units inside KaTeX math in ``\\mathrm{...}``."""
    if not tex:
        return "" if tex is None else str(tex)
    s = str(tex)
    masks: list[str] = []

    # Step 1: mask protected LaTeX upright/chem environments cleanly using balanced braces
    out_buf: list[str] = []
    pos = 0
    for wm in _CHEM_PROTECTED_WRAPPER_RE.finditer(s):
        if wm.start() < pos:
            continue
        out_buf.append(s[pos : wm.start()])
        brace_idx = wm.end() - 1
        end_idx = _scan_balanced_braces(s, brace_idx)
        idx = len(masks)
        cmd_hdr = s[wm.start() : brace_idx].strip()
        if cmd_hdr == "\\text":
            inner = s[brace_idx + 1 : end_idx - 1].strip()
            if (
                inner
                and " " not in inner
                and not re.search(r"[\u4e00-\u9fff]", inner)
                and (
                    _CHEM_TEXT_WRAP_PURE_RE.fullmatch(inner)
                    or _looks_like_math_chem_token(inner, "")
                )
            ):
                masks.append(f"\\mathrm{{{inner}}}")
            else:
                masks.append(s[wm.start() : end_idx])
        else:
            masks.append(s[wm.start() : end_idx])
        out_buf.append(f"@@CL_{idx}@@")
        pos = end_idx
    out_buf.append(s[pos:])
    masked = "".join(out_buf)

    # Step 2: mask remaining TeX control commands (\rightarrow, \frac, \Delta, etc.)
    def _mask_cmd(match: re.Match[str]) -> str:
        idx = len(masks)
        masks.append(match.group(0))
        return f"@@CL_{idx}@@"

    masked = re.sub(r"\\[A-Za-z]+", _mask_cmd, masked)

    # Step 3: chemistry constants (K_w, K_{sp}, N_A, V_m, pH, pOH)
    def _replace_const(match: re.Match[str]) -> str:
        tok = match.group(1)
        idx = len(masks)
        if tok in ("pH", "pOH"):
            masks.append(f"\\mathrm{{{tok}}}")
        elif "_" in tok:
            head, tail = tok.split("_", 1)
            sub = tail.strip("{}")
            masks.append(f"{head}_{{\\mathrm{{{sub}}}}}")
        else:
            masks.append(tok)
        return f"@@CL_{idx}@@"

    masked = _CHEM_INSIDE_MATH_CONST_RE.sub(_replace_const, masked)

    # Step 4: chemistry units (g/mol, L/mol, mol/L, kJ/mol, mol, mL, kJ)
    def _replace_unit(match: re.Match[str]) -> str:
        tok = match.group(1)
        idx = len(masks)
        masks.append(f"\\mathrm{{{tok}}}")
        return f"@@CL_{idx}@@"

    masked = _CHEM_INSIDE_MATH_UNIT_RE.sub(_replace_unit, masked)

    # Step 5: chemical formulas & ions inside math
    def _replace_chem_math(match: re.Match[str]) -> str:
        raw_body = match.group(1)
        charge = _chem_charge(match, masks)
        suffix = ""
        if charge is None:
            charge, suffix = "", "^" + match[3]
        m_stoich = re.match(r"^(\d+)(?=[A-Z(])", raw_body)
        stoich = m_stoich.group(1) if m_stoich else ""
        formula_body = raw_body[len(stoich) :] if stoich else raw_body
        if not formula_body:
            return match.group(0)
        # Never consume trailing lone digit without charge (handled by element/digit syntax)
        if not _looks_like_math_chem_token(formula_body, charge):
            return match.group(0)
        idx = len(masks)
        if _CHEM_ALG_SUB_RE.search(formula_body):
            masks.append(_format_alg_chem_tex(formula_body, charge))
        else:
            tex_chem = _format_inside_math_chem_tex(formula_body, charge)
            masks.append(f"\\mathrm{{{tex_chem}}}")
        return f"{stoich}@@CL_{idx}@@{suffix}"

    masked = _CHEM_INSIDE_MATH_TOKEN_RE.sub(_replace_chem_math, masked)

    # Step 5b: inside chemical reaction equations, wrap bare CO/NO/SO and single-letter elements (C, S, P, K, H, O, N, F, B)
    if re.search(
        r"\\(?:rightarrow|rightleftharpoons|xleftarrow|xrightarrow|longrightarrow|leftrightarrow)|→|⇌",
        s,
    ):
        has_concrete_species = bool(masks) or bool(
            re.search(r"\b(?:CO|NO|SO|HCl|NaOH|Fe|Cu|Zn|Mg|Al)\b|\d", masked)
        )

        def _replace_eq_bare(match: re.Match[str]) -> str:
            stoich = match.group(1)
            sym = match.group(2)
            if sym in ("C", "H", "O", "N", "B", "F") and not has_concrete_species:
                return match.group(0)
            idx = len(masks)
            masks.append(f"\\mathrm{{{sym}}}")
            return f"{stoich}@@CL_{idx}@@"

        masked = re.sub(
            r"(?<![A-Za-z_\\@])(\d*)(CO|NO|SO|[HBCNOFPSK])(?![A-Za-z0-9_@])",
            _replace_eq_bare,
            masked,
        )

    for idx in range(len(masks) - 1, -1, -1):
        masked = masked.replace(f"@@CL_{idx}@@", masks[idx])
    return _fix_text_equiv(masked)


def normalize_chem_board_text(text: str) -> str:
    """Normalize prose + delimited KaTeX math for chemistry subjects (``h_chem``, ``j_chem``)."""
    if not text:
        return "" if text is None else str(text)
    s = str(text)
    pre_masks: list[str] = []

    def _pre_mask(match: re.Match[str]) -> str:
        idx = len(pre_masks)
        pre_masks.append(match.group(0))
        return f"@@CM_{idx}@@"

    # Literal code stays masked through both the general and chemistry passes.
    code_masks: list[str] = []
    masked = _mask_board_code(s, code_masks, "literal")
    masked = _mask_board_literals(masked, code_masks, "literal")
    masked = restore_decoded_commands(masked)
    masked = _BOARD_MATH_RE.sub(_pre_mask, masked)
    masked = _OPEN_MATH_RE.sub(_pre_mask, masked)
    # Bare TeX arguments must reach the math pass as a unit. Adding a
    # delimiter around an inner ion would split the entire outer command.
    parts = []
    cursor = 0
    for command in _TEX_CMD_RE.finditer(masked):
        if command.start() < cursor:
            continue
        end = _consume_tex_unit(masked, command.start())
        if end > command.end():
            parts.append(masked[cursor : command.start()])
            parts.append(f"@@CM_{len(pre_masks)}@@")
            pre_masks.append(masked[command.start() : end])
            cursor = end
    parts.append(masked[cursor:])
    masked = "".join(parts)

    # Convert bare compound units (g/mol, L/mol, mol/L) & bare LaTeX-sub/sup chem tokens (FeCl_3, SO_4^{2-})
    masked = _CHEM_OUTSIDE_COMPOUND_UNIT_RE.sub(
        lambda m: f"$\\mathrm{{{m.group(1)}}}$",
        masked,
    )

    def _wrap_bare_tex_chem(match: re.Match[str]) -> str:
        raw_tok = match.group(0)
        if "_" not in raw_tok and "^" not in raw_tok:
            return raw_tok
        raw_body = match.group(1)
        charge = _chem_charge(match, pre_masks)
        if charge is None:
            return raw_tok
        m_stoich = re.match(r"^(\d+)(?=[A-Z(])", raw_body)
        stoich = m_stoich.group(1) if m_stoich else ""
        formula_body = raw_body[len(stoich) :] if stoich else raw_body
        if not formula_body or not _looks_like_math_chem_token(formula_body, charge):
            return raw_tok
        if _CHEM_ALG_SUB_RE.search(formula_body):
            return f"{stoich}${_format_alg_chem_tex(formula_body, charge)}$"
        tex_chem = _format_inside_math_chem_tex(formula_body, charge)
        return f"{stoich}$\\mathrm{{{tex_chem}}}$"

    masked = _CHEM_INSIDE_MATH_TOKEN_RE.sub(_wrap_bare_tex_chem, masked)
    for idx in range(len(pre_masks) - 1, -1, -1):
        masked = masked.replace(f"@@CM_{idx}@@", pre_masks[idx])

    normalized = _normalize_board_katex(masked)

    def _norm_span(match: re.Match[str]) -> str:
        span = match.group(0)
        if match["unfinished"]:
            return span
        if span.startswith("$$") and span.endswith("$$"):
            return f"$${normalize_chem_latex_inside_math(span[2:-2])}$$"
        if span.startswith("$") and span.endswith("$"):
            return f"${normalize_chem_latex_inside_math(span[1:-1])}$"
        if span.startswith("\\(") and span.endswith("\\)"):
            return f"\\({normalize_chem_latex_inside_math(span[2:-2])}\\)"
        if span.startswith("\\[") and span.endswith("\\]"):
            return f"\\[{normalize_chem_latex_inside_math(span[2:-2])}\\]"
        return span

    normalized = _BOARD_MATH_RE.sub(_norm_span, normalized)
    # A link label can itself contain an earlier inline-code placeholder.
    for idx in range(len(code_masks) - 1, -1, -1):
        normalized = normalized.replace(f"@@literal{idx}@@", code_masks[idx])
    return normalized


def _math_source(text: str) -> str:
    return _mask_board_literals(_mask_board_code(text))


def _truncate_preserving_math(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = max(1, limit - 1)
    for match in _BOARD_MATH_RE.finditer(_math_source(text)):
        if match.start() < cut < match.end():
            cut = match.start() if match.start() >= 4 else match.end()
            break
    if cut >= len(text):
        return text
    return text[:cut].rstrip() + "…"


def _normalize_micro_chart_spec(
    spec: NormalizedMicroChartSpec,
    *,
    is_chem: bool = False,
) -> NormalizedMicroChartSpec:
    norm_fn = normalize_chem_board_text if is_chem else _normalize_board_katex
    if isinstance(spec, FormulaAnatomyCardSpec):
        hero_tex = _fix_bare_sqrt(
            _fix_text_equiv(
                normalize_chem_latex_inside_math(spec.hero_formula_latex)
                if is_chem
                else _normalize_combining_overline(spec.hero_formula_latex)
            )
        )
        return spec.model_copy(
            update={
                "title_zh": norm_fn(_clean_student_heading(spec.title_zh)) or spec.title_zh,
                "intuition_one_liner_zh": norm_fn(spec.intuition_one_liner_zh),
                "problem_it_solves_zh": norm_fn(spec.problem_it_solves_zh),
                "prev_next_bridge_zh": norm_fn(spec.prev_next_bridge_zh),
                "hero_formula_latex": hero_tex,
                "symbol_breakdowns": [
                    s.model_copy(
                        update={
                            "symbol_latex": _fix_bare_sqrt(
                                _fix_text_equiv(
                                    normalize_chem_latex_inside_math(s.symbol_latex)
                                    if is_chem
                                    else _normalize_combining_overline(s.symbol_latex)
                                )
                            ),
                            "role_label_zh": norm_fn(s.role_label_zh),
                            "explanation_zh": norm_fn(s.explanation_zh),
                        }
                    )
                    for s in spec.symbol_breakdowns
                ],
                "top_trap": (
                    spec.top_trap.model_copy(
                        update={
                            "trap_zh": norm_fn(spec.top_trap.trap_zh),
                            "counterexample_zh": norm_fn(spec.top_trap.counterexample_zh),
                        }
                    )
                    if spec.top_trap is not None
                    else None
                ),
            }
        )
    if isinstance(spec, ContrastPairCardSpec):
        return spec.model_copy(
            update={
                "title_zh": norm_fn(_clean_student_heading(spec.title_zh)) or spec.title_zh,
                "left": spec.left.model_copy(
                    update={
                        "heading": norm_fn(_clean_student_heading(spec.left.heading))
                        or spec.left.heading,
                        "bullets": [norm_fn(b) for b in spec.left.bullets],
                    }
                ),
                "right": spec.right.model_copy(
                    update={
                        "heading": norm_fn(_clean_student_heading(spec.right.heading))
                        or spec.right.heading,
                        "bullets": [norm_fn(b) for b in spec.right.bullets],
                    }
                ),
            }
        )
    if isinstance(spec, KpiComparisonBarSpec):
        return spec.model_copy(
            update={
                "title_zh": norm_fn(_clean_student_heading(spec.title_zh)) or spec.title_zh,
                "subtitle_zh": norm_fn(_clean_student_heading(spec.subtitle_zh)),
                "unit": norm_fn(spec.unit),
                "bars": [
                    b.model_copy(
                        update={
                            "label": norm_fn(b.label),
                            "note": norm_fn(b.note),
                        }
                    )
                    for b in spec.bars
                ],
                "labels": [norm_fn(lbl) for lbl in spec.labels],
                "series": [s.model_copy(update={"name": norm_fn(s.name)}) for s in spec.series],
                "callout": (
                    spec.callout.model_copy(
                        update={
                            "label": norm_fn(spec.callout.label),
                            "value": norm_fn(spec.callout.value),
                        }
                    )
                    if spec.callout is not None
                    else None
                ),
            }
        )
    if isinstance(spec, CausalDependencyTreeSpec):

        def _norm_node_sym(sym: str) -> str:
            if not is_chem or not sym:
                return sym
            s0 = sym.strip()
            m_ion = re.fullmatch(r"([A-Z][A-Za-z0-9()_]*?)([0-9]*[+-])", s0)
            if (
                m_ion
                and "^" not in s0
                and _looks_like_math_chem_token(m_ion.group(1), m_ion.group(2))
            ):
                s0 = f"{m_ion.group(1)}^{{{m_ion.group(2)}}}"
            return normalize_chem_latex_inside_math(s0)

        return spec.model_copy(
            update={
                "title_zh": norm_fn(_clean_student_heading(spec.title_zh)) or spec.title_zh,
                "subtitle_zh": norm_fn(_clean_student_heading(spec.subtitle_zh)),
                "nodes": [
                    n.model_copy(
                        update={
                            "symbol_latex": _norm_node_sym(n.symbol_latex),
                            "label_zh": norm_fn(n.label_zh),
                        }
                    )
                    for n in spec.nodes
                ],
                "edges": [
                    e.model_copy(update={"edge_label_zh": norm_fn(e.edge_label_zh)})
                    for e in spec.edges
                ],
            }
        )
    if isinstance(spec, FunctionMicroElementSpec):
        return spec.model_copy(
            update={
                "title_zh": norm_fn(_clean_student_heading(spec.title_zh)) or spec.title_zh,
                "x_label": norm_fn(spec.x_label),
                "y_label": norm_fn(spec.y_label),
                "curves": [c.model_copy(update={"label": norm_fn(c.label)}) for c in spec.curves],
                "shaded_area": (
                    spec.shaded_area.model_copy(update={"label": norm_fn(spec.shaded_area.label)})
                    if spec.shaded_area is not None
                    else None
                ),
                "annotations": [
                    a.model_copy(update={"text": norm_fn(a.text)}) for a in spec.annotations
                ],
                "process_steps": [
                    s.model_copy(
                        update={
                            "label": norm_fn(s.label),
                            "description": norm_fn(s.description),
                        }
                    )
                    for s in spec.process_steps
                ],
            }
        )
    if isinstance(spec, VectorForceDiagramSpec):
        return spec.model_copy(
            update={
                "title_zh": norm_fn(_clean_student_heading(spec.title_zh)) or spec.title_zh,
                "vectors": [v.model_copy(update={"label": norm_fn(v.label)}) for v in spec.vectors],
                "angles": [a.model_copy(update={"label": norm_fn(a.label)}) for a in spec.angles],
            }
        )
    if isinstance(spec, MatrixGridTransformSpec):
        return spec.model_copy(
            update={
                "title_zh": norm_fn(_clean_student_heading(spec.title_zh)) or spec.title_zh,
                "det_caption": norm_fn(spec.det_caption),
                "table_columns": [norm_fn(c) for c in spec.table_columns],
                "table_rows": [[norm_fn(cell) for cell in row] for row in spec.table_rows],
                "display_matrices": [
                    m.model_copy(
                        update={
                            "label": norm_fn(m.label),
                            "cells": [[norm_fn(cell) for cell in row] for row in m.cells],
                        }
                    )
                    for m in spec.display_matrices
                ],
            }
        )
    return spec.model_copy(
        update={
            "title_zh": norm_fn(_clean_student_heading(spec.title_zh)) or spec.title_zh,
        }
    )


def _resolve_feynman_intuition(
    feynman: Mapping[str, Any] | None,
    *,
    fallback: str = "",
    is_intl: bool = False,
    is_chem: bool = False,
    kp_id: str = "",
    topic_name: str = "",
) -> str:
    norm_fn = normalize_chem_board_text if is_chem else _normalize_board_katex
    if isinstance(feynman, Mapping):
        if is_intl:
            raw = feynman.get("intuition_30s_en")
            if not raw or _CJK_RE.search(str(raw)):
                cand = feynman.get("intuition_30s_zh") or feynman.get("why_invent_zh")
                raw = cand if cand and not _CJK_RE.search(str(cand)) else ""
        else:
            raw = feynman.get("intuition_30s_zh") or feynman.get("why_invent_zh")
        if raw and str(raw).strip():
            cleaned = _clean_student_heading(raw)
            if not is_intl:
                cleaned = _sanitize_feynman_pitfall(cleaned, kp_id=kp_id, topic_name=topic_name)
            return norm_fn(cleaned)
    if fallback and str(fallback).strip():
        return norm_fn(_clean_student_heading(fallback))
    return ""


def _build_suggested_questions(
    kp_name: str,
    feynman: Mapping[str, Any] | None = None,
    *,
    is_intl: bool = False,
) -> list[str]:
    # These are sent verbatim, with the frame id. Name the topic once and
    # keep a whole label instead of cutting a formula or its enclosing brackets.
    clean_name = _clean_student_heading(kp_name)
    short = re.match(r"^([\w ·-]{3,26})【", clean_name)
    if short:
        clean_name = short.group(1).strip()
    if not clean_name or len(clean_name) > 96:
        clean_name = "the idea in this step" if is_intl else "这一步的思路"

    if is_intl:
        questions = [
            f"Can you explain {clean_name} with an everyday analogy?",
            "Can you give a counterexample that shows why the assumptions matter?",
            "What common mistake should I look for when I check my work?",
        ]
        return [_normalize_board_katex(q) for q in questions]

    boundary = str((feynman or {}).get("boundary_counterexample_zh") or "").strip()
    pitfalls = [
        str(p.get("tip_zh") or "").strip()
        for p in ((feynman or {}).get("top3_pitfalls_zh") or ())
        if isinstance(p, Mapping) and str(p.get("tip_zh") or "").strip()
    ]
    q1 = f"能举个例子讲清「{clean_name}」吗？"
    if boundary:
        q2 = "少了哪个条件，结论就可能不成立？能给个反例吗？"
    else:
        q2 = "这个结论的适用边界在哪？"
    if pitfalls:
        q3 = "这一步有哪些常见误区？我该怎么检查？"
    else:
        q3 = "解这类题的思路是什么？第一步该做什么？"
    return [_normalize_board_katex(_clean_student_heading(q)) for q in (q1, q2, q3)]


def _strict_cfg() -> ConfigDict:
    return ConfigDict(extra="forbid", populate_by_name=True)


class StrictWhiteboardModel(BaseModel):
    model_config = _strict_cfg()


class FormulaAnatomySymbolItem(StrictWhiteboardModel):
    symbol_latex: str
    role_label_zh: str
    explanation_zh: str
    semantic_tone: AnatomyTone = "info"
    byrne_ref: str = ""


class FormulaAnatomyTopTrap(StrictWhiteboardModel):
    misconception_code: str = ""
    trap_zh: str
    counterexample_zh: str = ""


class FormulaAnatomyCardSpec(StrictWhiteboardModel):
    kind: Literal["formula_anatomy_card"] = "formula_anatomy_card"
    title_zh: str
    intuition_one_liner_zh: str = ""
    problem_it_solves_zh: str = ""
    hero_formula_latex: str = ""
    symbol_breakdowns: list[FormulaAnatomySymbolItem] = Field(default_factory=list)
    top_trap: FormulaAnatomyTopTrap | None = None
    prev_next_bridge_zh: str = ""


class KpiBarItem(StrictWhiteboardModel):
    label: str
    value: float
    highlight: bool = False
    note: str = ""


class KpiSeriesItem(StrictWhiteboardModel):
    name: str
    values: list[float] = Field(default_factory=list)


class KpiCalloutSpec(StrictWhiteboardModel):
    label: str
    value: str
    tone: AnatomyTone = "info"


class KpiComparisonBarSpec(StrictWhiteboardModel):
    kind: Literal["kpi_comparison_bar"] = "kpi_comparison_bar"
    title_zh: str
    subtitle_zh: str = ""
    unit: str = ""
    bars: list[KpiBarItem] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    series: list[KpiSeriesItem] = Field(default_factory=list)
    callout: KpiCalloutSpec | None = None


class CausalNodeItem(StrictWhiteboardModel):
    id: str
    symbol_latex: str
    label_zh: str = ""
    role: Literal["dependent", "intermediate", "independent", "condition"] = "intermediate"
    level: int = Field(default=0, ge=0)


class CausalEdgeItem(StrictWhiteboardModel):
    from_id: str = Field(alias="from")
    to: str
    edge_latex: str = ""
    edge_label_zh: str = ""
    path_group: str = ""
    tone: AnatomyTone = "info"


class CausalDependencyTreeSpec(StrictWhiteboardModel):
    kind: Literal["causal_dependency_tree"] = "causal_dependency_tree"
    title_zh: str
    subtitle_zh: str = ""
    orientation: Literal["top_down", "left_right"] = "top_down"
    nodes: list[CausalNodeItem] = Field(default_factory=list)
    edges: list[CausalEdgeItem] = Field(default_factory=list)
    chain_rule_summary_latex: str = ""


class FunctionCurveItem(StrictWhiteboardModel):
    id: str
    label: str
    points: list[list[float]] = Field(default_factory=list)
    tone: AnatomyTone = "focal"


class FunctionShadedArea(StrictWhiteboardModel):
    curve_id: str
    x0: float
    x1: float
    label: str = ""


class FunctionAnnotationItem(StrictWhiteboardModel):
    x: float
    y: float
    text: str


class FunctionProcessStepItem(StrictWhiteboardModel):
    label: str
    description: str


class FunctionMicroElementSpec(StrictWhiteboardModel):
    kind: Literal["function_micro_element"] = "function_micro_element"
    title_zh: str
    x_range: list[float] = Field(default_factory=lambda: [0.0, 1.0])
    y_range: list[float] = Field(default_factory=lambda: [0.0, 1.0])
    curves: list[FunctionCurveItem] = Field(default_factory=list)
    shaded_area: FunctionShadedArea | None = None
    annotations: list[FunctionAnnotationItem] = Field(default_factory=list)
    process_steps: list[FunctionProcessStepItem] = Field(default_factory=list)
    x_label: str = ""
    y_label: str = ""


class VectorArrowItem(StrictWhiteboardModel):
    x1: float
    y1: float
    x2: float
    y2: float
    label: str
    tone: AnatomyTone = "focal"
    dashed: bool = False


class VectorAngleItem(StrictWhiteboardModel):
    cx: float
    cy: float
    r: float
    start_deg: float
    end_deg: float
    label: str


class VectorForceDiagramSpec(StrictWhiteboardModel):
    kind: Literal["vector_force_diagram"] = "vector_force_diagram"
    title_zh: str
    view_box: list[float] = Field(default_factory=lambda: [320.0, 220.0])
    vectors: list[VectorArrowItem] = Field(default_factory=list)
    angles: list[VectorAngleItem] = Field(default_factory=list)


class DisplayMatrixItem(StrictWhiteboardModel):
    label: str
    cells: list[list[str]] = Field(default_factory=list)


class MatrixGridTransformSpec(StrictWhiteboardModel):
    kind: Literal["matrix_grid_transform"] = "matrix_grid_transform"
    title_zh: str
    matrix_2x2: list[list[float]] = Field(default_factory=lambda: [[1.0, 0.0], [0.0, 1.0]])
    show_unit_square: bool = True
    basis_labels: list[str] = Field(default_factory=lambda: ["e1", "e2"])
    det_caption: str = ""
    table_columns: list[str] = Field(default_factory=list)
    table_rows: list[list[str]] = Field(default_factory=list)
    display_matrices: list[DisplayMatrixItem] = Field(default_factory=list)


class ContrastSideSpec(StrictWhiteboardModel):
    heading: str
    tone: Literal["ok", "info", "risk", "focal"] = "info"
    bullets: list[str] = Field(default_factory=list)
    formula_latex: str = ""


class ContrastPairCardSpec(StrictWhiteboardModel):
    kind: Literal["contrast_pair_card"] = "contrast_pair_card"
    title_zh: str
    left: ContrastSideSpec
    right: ContrastSideSpec


NormalizedMicroChartSpec = Annotated[
    Union[
        FormulaAnatomyCardSpec,
        KpiComparisonBarSpec,
        CausalDependencyTreeSpec,
        FunctionMicroElementSpec,
        VectorForceDiagramSpec,
        MatrixGridTransformSpec,
        ContrastPairCardSpec,
    ],
    Field(discriminator="kind"),
]


class CitationAnchor(StrictWhiteboardModel):
    label: str
    material_id: str = ""
    page: int | None = None


class ConceptHeadingBlock(StrictWhiteboardModel):
    id: str
    kind: Literal["concept_heading"] = "concept_heading"
    title: str
    subtitle: str = ""
    citation: CitationAnchor | None = None


class BoardMarkdownBlock(StrictWhiteboardModel):
    id: str
    kind: Literal["board_markdown"] = "board_markdown"
    markdown: str
    tone: Literal["neutral", "analogy", "pitfall"] = "neutral"


class DiagramSvgBlock(StrictWhiteboardModel):
    id: str
    kind: Literal["diagram_svg"] = "diagram_svg"
    svg: str
    caption: str = ""
    downloadable: Literal[True] = True
    source_id: str = ""


class KitLabBlock(StrictWhiteboardModel):
    id: str
    kind: Literal["kit_lab"] = "kit_lab"
    template_id: str
    scene_id: str = ""
    params: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    step_keyframes: list[dict[str, Any]] = Field(default_factory=list)
    title: str = ""
    html: str = ""


class MicroChartBlock(StrictWhiteboardModel):
    id: str
    kind: Literal["micro_chart"] = "micro_chart"
    chart_type: MicroChartKind
    title_zh: str
    subtitle_zh: str = ""
    normalized_spec: NormalizedMicroChartSpec
    downloadable: Literal[True] = True
    pinnable: Literal[True] = True


class QuickCheckAnchorBlock(StrictWhiteboardModel):
    id: str
    kind: Literal["quick_check_anchor"] = "quick_check_anchor"
    check_id: str
    prompt: str


WhiteboardBlock = Annotated[
    Union[
        ConceptHeadingBlock,
        BoardMarkdownBlock,
        DiagramSvgBlock,
        KitLabBlock,
        MicroChartBlock,
        QuickCheckAnchorBlock,
    ],
    Field(discriminator="kind"),
]


class NarrationCue(StrictWhiteboardModel):
    cue_id: str
    block_id: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    text: str


class WhiteboardNarration(StrictWhiteboardModel):
    audio_url: str | None = None
    tts_fallback_mode: Literal["opus_pack", "local_onnx", "web_speech", "silent_timer"] = (
        "silent_timer"
    )
    spoken_narration_zh: str
    subtitle_zh: str = ""
    duration_ms: int = Field(ge=0)
    captions: list[NarrationCue] = Field(default_factory=list)


class WhiteboardQuickCheckSpec(StrictWhiteboardModel):
    check_id: str
    kc_id: str
    question_zh: str
    expected_answer_canonical: str
    # Only custom lectures transfer the worked board here, for explicit review.
    solution_markdown: str | None = Field(default=None, exclude_if=lambda value: value is None)
    accepted_variants: list[str] = Field(default_factory=list)
    sympy_expr: str | None = None
    praise_zh: str = ""
    gentle_nudge_zh: str = ""
    must_include_any: list[list[str]] = Field(default_factory=list)
    trap_patterns: list[str] = Field(default_factory=list)
    anchor_frame_id: str
    anchor_block_id: str


_SPOKEN_DIGITS = str.maketrans("零〇一二两三四五六七八九", "001223456789")
_SPOKEN_UNITS = {"十": 10, "百": 100, "千": 1000}
_RESULT_UNITS = {
    alias: forms[0]
    for forms in (
        ("kg", "千克", "公斤", "kilogram", "kilograms"),
        ("cm", "厘米", "公分", "centimeters", "centimetres"),
        ("km", "千米", "公里", "kilometers", "kilometres"),
        ("mm", "毫米", "millimeters", "millimetres"),
        ("·m", "米", "meters", "metres"),
        ("km/h", "千米/小时", "公里/小时", "千米每小时", "公里每小时"),
        # Formatting and braces are stripped from TeX unit fractions by _answer_form.
        ("m/s", "·m/s", r"\fracms", "米/秒", "米每秒"),
        ("m/s^2", "m/s2", "·m/s^2", r"\fracms^2", "米/秒^2", "米每秒平方", "米每二次方秒"),
        ("·n", "牛顿", "牛", "newton", "newtons"),
        ("·a", "安培", "安", "ampere", "amperes"),
        ("·v", "伏特", "伏", "volt", "volts"),
        ("ω", r"\omega", "欧姆", "欧", "ohm", "ohms"),
        ("·s", "秒", "second", "seconds"),
        ("·h", "小时", "hour", "hours"),
        ("°", "度"),
    )
    for alias in forms
}
_RESULT_UNIT_RE = "|".join(map(re.escape, sorted(_RESULT_UNITS, key=len, reverse=True)))
_SPOKEN_NUMBER = re.compile(
    r"([负正]的?)?((?:[零〇一二两三四五六七八九十百]|千(?![米克])){1,12})(?:点([零〇一二三四五六七八九]{1,12}))?"
    rf"(?=\s*(?:分之|{_RESULT_UNIT_RE}|[，。！？；：,.!?;:）)$]|$))"
)
_RESULT_CHARS = str.maketrans("０１２３４５６７８９．／－−＝％÷⁄∕＋", "0123456789./--=%///+")


_EN_SMALL_NUMBERS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
_EN_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_SPOKEN_UNIT = re.compile(
    rf"(?i:\b({'|'.join(_EN_SMALL_NUMBERS + _EN_TENS)}|hundred|half))\s+([NAV])(?![A-Za-z])"
)


def _spoken_value_forms(value: Fraction) -> set[str]:
    """Generate English variants from the verified value only."""
    if value.denominator == 2 and abs(value.numerator) == 1:
        prefixes = ("minus", "negative") if value < 0 else ("",)
        return {
            prefix + word
            for prefix in prefixes
            for word in ("half", "ahalf", "onehalf", "one-half")
        }
    if value.denominator != 1 or abs(value) >= 1000:
        return set()
    hundreds, rest = divmod(abs(value.numerator), 100)
    prefixes = ("minus", "negative") if value < 0 else ("",)
    lead = _EN_SMALL_NUMBERS[hundreds] + "hundred" if hundreds else ""
    joins = ("", "and") if hundreds and rest else ("",)
    if rest < 20:
        tails = (_EN_SMALL_NUMBERS[rest] if rest or not hundreds else "",)
    else:
        tens, ones = divmod(rest, 10)
        word = _EN_TENS[tens - 2]
        suffix = _EN_SMALL_NUMBERS[ones]
        tails = (word + suffix, word + "-" + suffix) if ones else (word,)
    return {prefix + lead + join + tail for prefix in prefixes for join in joins for tail in tails}


def _spoken_number(match: re.Match[str]) -> str:
    sign, whole, decimal = match.groups("")
    digits = whole.translate(_SPOKEN_DIGITS)
    if not digits.isdigit():
        total = pending = 0
        for ch in digits:
            if ch in _SPOKEN_UNITS:
                total += (pending or 1) * _SPOKEN_UNITS[ch]
                pending = 0
            else:
                pending = int(ch)
        digits = str(total + pending)
    suffix = "." + decimal.translate(_SPOKEN_DIGITS) if decimal else ""
    return ("-" if sign.startswith("负") else "") + digits + suffix


_DECIMAL_TOKEN = r"[+-]?(?:[0-9]{1,24}(?:\.[0-9]{1,24})?|\.[0-9]{1,24})(?:e[+-]?[0-9]{1,2})?"


def _answer_form(text: str) -> str:
    """Comparable spellings for the board, captions and spoken numbers."""
    s = expand_compact_commands(restore_decoded_commands(text))
    # Preserve the distinction between a unit label and the variable in 2n.
    s = _SPOKEN_UNIT.sub(r"\1·\2", s)
    s = re.sub(
        r"(?<=[\d}½零〇一二两三四五六七八九十百千])(?:\s|~|\\[,;! ])*(?:\\(?:mathrm|text)\{([mshNAV])\}|([NAV]))(?![a-zA-Z])",
        lambda m: "·" + (m[1] or m[2]),
        s,
    ).casefold()
    # SymPy prints signed roots such as "- \sqrt{2}" with a space.
    s = re.sub(r"(?m)^[ \t]*(?:\d+[.)][ \t]+|[-+*][ \t]+(?=[$*]))", "", s)
    s = s.translate(_RESULT_CHARS).replace("除以", "/").replace("等于", "=")
    s = re.sub(r"\\[()[\]]|\\(?:text)?color\s*{[^{}]+}", "", s)
    s = re.sub(r"负的?一半(?=\s*(?:[，。！？；：,.!?;:）)$]|$))", "-1/2", s)
    s = re.sub(r"一半(?=\s*(?:[，。！？；：,.!?;:）)$]|$))", "1/2", s)
    s = _SPOKEN_NUMBER.sub(_spoken_number, s)
    s = s.replace(r"\div", "/").replace(r"\%", "%").replace("½", "1/2")
    # Joining factors turns 2·3 into a spurious 23. Retain numeric products
    # and compare scientific notation using the exact decimal exponent.
    s = re.sub(r"(?<=\d)\s*(?:\\times|\\cdot|×|\*)\s*(?=\d)", "×", s)
    s = re.sub(
        r"([⁰¹²³⁴⁵⁶⁷⁸⁹]+)/([₀-₉]+)",
        lambda m: m[1].translate(_UNICODE_SUP_MAP) + "/" + m[2].translate(_UNICODE_SUB_MAP),
        s,
    )
    s = _UNICODE_SUP_RUN_RE.sub(lambda m: "^" + m[0].translate(_UNICODE_SUP_MAP), s)
    s = re.sub(
        rf"\\[dtc]?frac\s*{{\s*({_DECIMAL_TOKEN})\s*}}\s*{{\s*({_DECIMAL_TOKEN})\s*}}",
        r"\1/\2",
        s,
    )
    s = re.sub(r"(\d+)\s*分之\s*(\d+)", r"\2/\1", s)
    s = re.sub(r"\\lim\s*_\s*{[^{}]*}", r"\\lim", s)
    s = re.sub(
        r"\\(?:boxed|fbox|approx|simeq|therefore|longrightarrow|rightarrow|to)(?![a-z])", "=", s
    )
    s = re.sub(
        r"\\(?:left|right|cdot|times|quad|qquad|displaystyle|textstyle|text|mathrm|mathbf|textbf)\b|\\[,;! ]|~",
        "",
        s,
    )
    s = re.sub(r"(?<=[a-z0-9)])\*\*(?=[\d(])", "^", s)
    s = re.sub(r"[\s{}*]", "", s)
    s = re.sub(
        r"(?:(?:答案|结果|结论)[是为]?|(?:answer|result)(?:is|equals)?)[:：]?\\\$(?=\d)",
        "=",
        s,
    ).replace("$", "")
    return re.sub(r"(?<=\d)×10\^([+-]?\d+)", r"e\1", s)


_RESULT_START = re.compile(
    r"^|=>|[=≈⇒→:：]|"
    # Consume the whole verb: 算得 must not take the first half of 计算得到.
    r"(?:(?:所以|可|因此|由此|从而|化简|整理|算|解)得(?:到|出)?|得[到出]|[解算]出来?)了?|"
    r"(?:答案|结果|结论|所以|为|是|趋于|一共|共计|合计|也即|即|因此|于是|故)[,，]?|"
    r"(?:answer|result|solution|value|limit|total)(?:is|equals|willbe|shouldbe|comesto)?|"
    r"equals|(?:therefore|hence|thus|finally|(?<![a-z])so)[,，]?|"
    r"(?:this|that|it)(?:is|gives|yields)|we(?:get|obtain|have)|yielding"
)
_RESULT_END = re.compile(
    rf"(?:(?P<unit>(?>{_RESULT_UNIT_RE}))(?![力米安每秒时]))?(?:$|[，,。!！?？；;:=：、)）≈⇒→\u4e00-\u9fff]|\.(?!\d))"
    r"|[(（](?:δ|\\delta|discriminant|判别式)="
)
_CHECK_TIMER = re.compile(
    r"\d{1,3}(?:秒(?:快检|拐点微测|微测|小测)|s(?:inflection|quick)?check)(?=[:：，,。!?！？]|$)"
)
_NON_RESULT_PREFIX = re.compile(
    r"(?:是否|能否|没|没有|无法|未必|not|假(?:设|定)(?:待定系数)?|[不未](?:能|可|应|应当|得|恒|会|该|一定|可能)?)$"
)
_GIVEN_ASSIGNMENT = re.compile(
    r"(?:已知|当|设|给定|假定|取|若|令|将驻点|given|when|let|if|consider|criticalpoint)[a-z](?:_?\d+)?!?$"
    r"|(?:令|化为|set)[^=，,。：:；;]{0,30}[-+^'()][^=，,。：:；;]{0,30}$"
)
_SCALAR_ANSWER = re.compile(rf"{_DECIMAL_TOKEN}(?:/{_DECIMAL_TOKEN})?")
_ANSWER_LABEL = re.compile(
    r"^(?:答案|结果|结论|(?:the)?(?:answer|result))(?:[为是]|is|[:：=])[:：]?"
)
_ANSWER_ASSIGNMENT = re.compile(r"^(?:[a-z](?:_?\d+)?|[fgh]'?\([+-]?\d+(?:\.\d+)?\))=")
_POLYNOMIAL_LHS = re.compile(r"[+^()\-][^=,，;；。：:]*$")


def _scalar_result(s: str, start: int = 0) -> tuple[Fraction, int] | None:
    """Read the same bounded numeric token from either a key or visible prose."""
    outside = 1
    if s.startswith(("-(", "-（", "+(", "+（"), start):
        outside = -1 if s[start] == "-" else 1
        start += 1
    wrapped = s.startswith(("(", "（"), start)
    number = _SCALAR_ANSWER.match(s, start + int(wrapped))
    if not number:
        return None
    top, _, bottom = number[0].partition("/")
    denominator = Fraction(bottom) if bottom else 1
    if not denominator:
        return None
    value = Fraction(top) / denominator
    end = number.end()
    if s.startswith("%", end):
        value /= 100
        end += 1
    if wrapped:
        if not s.startswith((")", "）"), end):
            return None
        end += 1
    return outside * value, end


class PendingQuickChecks:
    """Filter explicit results for the checks that are still ahead of the reader."""

    def __init__(self, checks: list[WhiteboardQuickCheckSpec]):
        self._answers = {
            form
            for check in checks
            for value in [check.expected_answer_canonical, *check.accepted_variants]
            if (form := _answer_form(value))
        }
        # A single disclosed root still spoils the exercise, even though the
        # grader must never accept it as a complete solution set.
        roots = [c for c in checks if c.check_id.endswith("_qc_roots")]
        self._checking_roots = bool(roots)
        self._answers.update(
            form
            for check in roots
            for solution in [check.expected_answer_canonical, *check.accepted_variants]
            for root in solution.split(",")
            if (form := _answer_form(root))
        )
        # Older decks copy the prompt or just the key into the review field.
        # Only a distinct worked solution is safe to match as a substring.
        self._solutions = {
            form
            for check in checks
            if (form := _answer_form(check.solution_markdown or ""))
            and form not in self._answers
            and form != _answer_form(check.question_zh)
        }
        self._exact = self._answers.copy()
        self._numbers: dict[Fraction, set[str]] = {}
        self._spoken: dict[str, Fraction] = {}
        for answer in self._answers:
            # Only unpack a single solved assignment, never the right side
            # of a general equation or the first term of a longer result.
            # _answer_form marks a boxed result with "=" in visible text.
            rhs = _ANSWER_LABEL.sub("", answer).removeprefix("=")
            rhs = _ANSWER_ASSIGNMENT.sub("", rhs).removeprefix("=")
            scalar = _scalar_result(rhs)
            if scalar:
                value, end = scalar
                suffix = rhs[end:]
                if not suffix or suffix in _RESULT_UNITS:
                    self._exact.discard(answer)
                    self._numbers.setdefault(value, set()).add(_RESULT_UNITS.get(suffix, ""))
        for number in self._numbers:
            self._spoken.update(dict.fromkeys(_spoken_value_forms(number), number))

    def _matches_number(self, s: str, value: Fraction, end: int) -> bool:
        units = self._numbers.get(value)
        tail = _RESULT_END.match(s, end)
        if not units or not tail:
            return False
        if "" in units:
            return True
        # A narrator may omit the unit or read it aloud. A different label
        # describes another quantity, even when its numeric part is identical.
        if s[end - 1] == "%":
            return False
        if tail["unit"]:
            return _RESULT_UNITS[tail["unit"]] in units
        return not re.match(r"[\u4e00-\u9fff]", s[end : end + 1])

    def discloses(self, text: str) -> bool:
        if not text or not self._answers:
            return False
        s = _answer_form(text)
        if any(solution in s for solution in self._solutions):
            return True
        # Match a complete result. A coefficient, exponent, target of \lim or
        # the prefix of a longer number is not an answer to the pending check.
        for marker in _RESULT_START.finditer(s):
            # A nonzero denominator or a question about it is a condition.
            # Continue scanning for an actual result in the same sentence.
            if _NON_RESULT_PREFIX.search(s, max(0, marker.start() - 8), marker.start()):
                continue
            if marker[0] == "=" and _GIVEN_ASSIGNMENT.search(
                s, max(0, marker.start() - 40), marker.start()
            ):
                continue
            start = marker.end()
            # "10 秒快检" is a time budget even when this exercise evaluates
            # to ten. Keep scanning past the label for a disclosed result.
            if _CHECK_TIMER.match(s, start):
                continue
            # Preserve the standard and factored equations P(x)=0 when zero
            # is itself a root. A later standalone x=0 is a result.
            if (
                self._checking_roots
                and marker[0] == "="
                and s.startswith("0", start)
                and _POLYNOMIAL_LHS.search(s, max(0, start - 120), marker.start())
            ):
                continue
            if any(
                s.startswith(a, start) and _RESULT_END.match(s, start + len(a)) for a in self._exact
            ):
                return True
            if not self._numbers:
                continue
            scalar = _scalar_result(s, start)
            if scalar and self._matches_number(s, *scalar):
                return True
            if any(
                s.startswith(word, start) and self._matches_number(s, value, start + len(word))
                for word, value in self._spoken.items()
            ):
                return True
        return False

    def visible(self, text: str) -> str:
        if not self.discloses(text):
            return text
        cleaned = "\n".join(
            part for part in _split_sentences_preserving_math(text) if not self.discloses(part)
        )
        # A worked solution may span multiple sentences.
        return "" if self.discloses(cleaned) else cleaned


class WhiteboardLessonFrame(StrictWhiteboardModel):
    frame_id: str
    frame_index: int = Field(ge=1)
    lesson_phase: LessonPhaseLiteral
    keypoint_zh: str
    blocks: list[WhiteboardBlock] = Field(default_factory=list)
    narration: WhiteboardNarration
    quick_check: WhiteboardQuickCheckSpec | None = None


class WhiteboardLessonDeck(StrictWhiteboardModel):
    schema_version: Literal[1] = 1
    deck_id: str
    familiar_progress: float = Field(default=0.0, ge=0.0, le=1.0)
    last_frame_id: str | None = None
    path_id: str
    kp_id: str
    topic_id: str | None = None
    subject_id: str | None = None
    source_mode: WhiteboardSourceMode
    total_frames: int = Field(ge=1)
    frames: list[WhiteboardLessonFrame] = Field(default_factory=list)
    estimated_minutes: float = Field(ge=0.5)
    persistent_visual: Union[KitLabBlock, DiagramSvgBlock, MicroChartBlock, None] = None
    pinned_lab: KitLabBlock | None = None
    feynman_intuition_zh: str = ""
    suggested_questions_zh: list[str] = Field(default_factory=list)


def _norm_tone(raw: Any, default: AnatomyTone = "info") -> AnatomyTone:
    s = str(raw or "").strip().lower()
    return _TONE_ALIAS.get(s, default)  # type: ignore[return-value]


def _strip_outer_math(raw: Any) -> str:
    s = str(raw or "").strip()
    if s.startswith("$$") and s.endswith("$$") and len(s) >= 4 and s.count("$$") == 2:
        return s[2:-2].strip()
    if s.startswith("$") and s.endswith("$") and len(s) >= 2 and s.count("$") == 2:
        return s[1:-1].strip()
    return s


_SPOKEN_GREEK_ZH = {
    "alpha": "阿尔法",
    "beta": "贝塔",
    "gamma": "伽马",
    "delta": "德尔塔",
    "Delta": "德尔塔",
    "epsilon": "艾普西隆",
    "varepsilon": "艾普西隆",
    "theta": "西塔",
    "lambda": "拉姆达",
    "mu": "缪",
    "nu": "纽",
    "xi": "克西",
    "pi": "派",
    "rho": "柔",
    "sigma": "西格玛",
    "Sigma": "求和",
    "tau": "陶",
    "phi": "斐",
    "varphi": "斐",
    "chi": "卡方",
    "psi": "普赛",
    "omega": "欧米伽",
    "Omega": "欧米伽",
    "infty": "无穷大",
    "partial": "偏",
    "nabla": "梯度",
}

_SPOKEN_OP_ZH = {
    "cdot": "乘以",
    "times": "乘以",
    "div": "除以",
    "pm": "正负",
    "le": "小于等于",
    "leq": "小于等于",
    "ge": "大于等于",
    "geq": "大于等于",
    "ne": "不等于",
    "neq": "不等于",
    "approx": "约等于",
    "equiv": "恒等于",
    "rightarrow": "推出",
    "to": "趋于",
    "rightleftharpoons": "可逆转化为",
    "Rightarrow": "推出",
    "Leftrightarrow": "等价于",
    "in": "属于",
    "notin": "不属于",
    "cup": "并",
    "cap": "交",
    "int": "积分",
    "iint": "二重积分",
    "iiint": "三重积分",
    "oint": "环路积分",
    "sum": "求和",
    "prod": "连乘",
    "uparrow": "",
    "downarrow": "",
    "quad": " ",
    "qquad": " ",
}

_SPOKEN_KEEP_FUNCS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "arcsin",
        "arccos",
        "arctan",
        "ln",
        "log",
        "lg",
        "exp",
        "lim",
        "max",
        "min",
        "det",
        "dim",
        "rank",
    }
)


def _convert_latex_to_spoken_zh(text: str) -> str:
    """Convert LaTeX math constructs to clean natural spoken Chinese for TTS (zero braces/backslashes/underscores)."""
    s = str(text or "")
    if not s:
        return ""
    s = s.replace("$", "")
    s = re.sub(r"\\(?:left|right|displaystyle|textstyle|scriptstyle|limits|nolimits)\b", "", s)
    s = re.sub(r"\\[,;:!]", " ", s)
    # Convert \frac{num}{den} using balanced braces
    for _ in range(6):
        m = re.search(r"\\[dtc]?frac\s*\{", s)
        if not m:
            break
        b1 = s.find("{", m.start())
        e1 = _scan_balanced_braces(s, b1)
        b2 = e1
        while b2 < len(s) and s[b2] == " ":
            b2 += 1
        if b2 < len(s) and s[b2] == "{":
            e2 = _scan_balanced_braces(s, b2)
            num = _convert_latex_to_spoken_zh(s[b1 + 1 : e1 - 1]).strip()
            den = _convert_latex_to_spoken_zh(s[b2 + 1 : e2 - 1]).strip()
            rep = f" {num} 除以 {den} " if (num and den) else f" {num} {den} "
            s = s[: m.start()] + rep + s[e2:]
        else:
            break
    # Convert \sqrt{x}
    for _ in range(6):
        m = re.search(r"\\sqrt(?:\[([^\]]*)\])?\s*\{", s)
        if not m:
            break
        b1 = s.find("{", m.start())
        e1 = _scan_balanced_braces(s, b1)
        inner = _convert_latex_to_spoken_zh(s[b1 + 1 : e1 - 1]).strip()
        index = _convert_latex_to_spoken_zh(m[1]).strip() if m[1] else ""
        root = f"{inner} 的 {index} 次方根" if index else f"根号下 {inner}"
        s = s[: m.start()] + f" {root} " + s[e1:]
    # Unwrap \text/\mathrm/\mathbf/\overline/\bar/\vec/\hat with balanced braces
    for _ in range(10):
        m = re.search(
            r"\\(?:text|textrm|mathrm|mathbf|mathit|operatorname|boldsymbol|overline|bar|vec|hat|tilde|mathbb)\s*\{",
            s,
        )
        if not m:
            break
        b1 = s.find("{", m.start())
        e1 = _scan_balanced_braces(s, b1)
        inner = s[b1 + 1 : e1 - 1]
        s = s[: m.start()] + inner + s[e1:]

    # Replace known Greek / math operators / keep trig & log function names
    def _rep_cmd(match: re.Match[str]) -> str:
        cmd = match.group(1)
        if cmd in _SPOKEN_KEEP_FUNCS:
            return f" {cmd} "
        if cmd in _SPOKEN_GREEK_ZH:
            return _SPOKEN_GREEK_ZH[cmd]
        if cmd in _SPOKEN_OP_ZH:
            return f" {_SPOKEN_OP_ZH[cmd]} "
        return " "

    s = re.sub(r"\\([A-Za-z]+)", _rep_cmd, s)
    # Clean escaped braces / punctuation
    s = s.replace(r"\{", " ").replace(r"\}", " ").replace(r"\%", "%").replace(r"\|", " ")
    # Convert common exponent/subscript notation cleanly for TTS
    s = re.sub(
        r"\^\{([^{}]*)\}",
        lambda m: (
            " 的平方"
            if m.group(1).strip() == "2"
            else (
                " 的三次方"
                if m.group(1).strip() == "3"
                else ("" if m.group(1).strip() in ("+", "-") else f" 的 {m.group(1).strip()} 次方")
            )
        ),
        s,
    )
    s = re.sub(r"\^2\b", " 的平方", s)
    s = re.sub(r"\^3\b", " 的三次方", s)
    s = re.sub(
        r"\^([A-Za-z0-9+\-]+)",
        lambda m: "" if m.group(1) in ("+", "-") else f" 的 {m.group(1)} 次方",
        s,
    )
    s = re.sub(r"_\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"_([A-Za-z0-9\u4e00-\u9fff]+)", r"\1", s)
    # Remove any stray TeX grouping braces
    s = s.replace("{", " ").replace("}", " ").replace("\\", " ")
    return s


def _clean_spoken_text(raw: Any) -> str:
    s = expand_compact_commands(restore_decoded_commands(str(raw or "")))
    s = s.replace("\t", " ").replace("\r", " ").replace("\b", " ").replace("\f", " ")
    if "\\" in s or "$" in s or "{" in s or "^" in s or "_" in s:
        s = _convert_latex_to_spoken_zh(s)
    s = re.sub(r"\\[A-Za-z]+", " ", s)
    s = s.replace("$", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _split_sentences_preserving_math(text: str) -> list[str]:
    """Split display subtitle text into cue sentences without breaking inside ``$...$`` or ``$$...$$``."""
    s = str(text or "").strip()
    if not s:
        return []
    parts: list[str] = []
    buf: list[str] = []
    in_math = False
    delim_len = 0
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n and s[i + 1] == "$":
            buf.append(ch)
            buf.append("$")
            i += 2
            continue
        if ch == "$":
            is_double = i + 1 < n and s[i + 1] == "$"
            if not in_math:
                in_math = True
                delim_len = 2 if is_double else 1
                buf.append("$$" if is_double else "$")
                i += delim_len
                continue
            if delim_len == 2 and is_double:
                in_math = False
                delim_len = 0
                buf.append("$$")
                i += 2
                continue
            if delim_len == 1:
                in_math = False
                delim_len = 0
                buf.append("$")
                i += 1
                continue
        buf.append(ch)
        if not in_math and ch in "。！？!?;；\n":
            chunk = "".join(buf).strip()
            if chunk:
                parts.append(chunk)
            buf = []
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


_SUBTITLE_MATH_SPAN_RE = re.compile(
    _MASK_DISPLAY_MATH_RE.pattern + "|" + _MASK_INLINE_MATH_RE.pattern
)
_SUBTITLE_TTS_FRAC_RE = re.compile(
    r"([A-Za-z0-9\)\]\u0391-\u03C9](?:[A-Za-z0-9\s\+\-\(\)\[\]\u0391-\u03C9]{0,20}[A-Za-z0-9\)\]\u0391-\u03C9])?)"
    r"\s*分之\s*"
    r"([A-Za-z0-9\(\[\u0391-\u03C9](?:[A-Za-z0-9\s\+\-\(\)\[\]\u0391-\u03C9]{0,24}[A-Za-z0-9\)\]\u0391-\u03C9])?)"
)
_SUBTITLE_TTS_SUBSCRIPT_RE = re.compile(
    r"(?<![A-Za-z0-9_\\])([A-Za-z\u0391-\u03C9\u0394]{1,3})\s*下标\s*([\u4e00-\u9fff]{1,2}|[A-Za-z0-9]{1,3})"
)
_SUBTITLE_TTS_VEC_MAP = {
    "vecp": r"$\vec{p}$",
    "vecI": r"$\vec{I}$",
    "veca": r"$\vec{a}$",
    "vecb": r"$\vec{b}$",
    "vecF": r"$\vec{F}$",
    "vecn": r"$\vec{n}$",
    "veci": r"$\vec{i}$",
    "vecj": r"$\vec{j}$",
    "veck": r"$\vec{k}$",
}
_SUBTITLE_TTS_BAR_RE = re.compile(r"(?<![A-Za-z\\])bar([A-Z])\b")


def _sanitize_subtitle_display_text(raw: Any, *, lang: str = "zh", is_chem: bool = False) -> str:
    """Clean narration text for visual subtitles without leaking oral TTS strings."""
    s = str(raw or "").replace("\t", " ").replace("\r", " ").replace("\b", " ").replace("\f", " ")
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return ""

    # Preserve existing balanced $...$ / $$...$$ spans intact while sanitizing prose outside math.
    preserved: list[str] = []

    def _mask_math(m: re.Match[str]) -> str:
        idx = len(preserved)
        preserved.append(_trim_inline_math(m[0]))
        return f"@@WBSUB_{idx}@@"

    masked = _SUBTITLE_MATH_SPAN_RE.sub(_mask_math, s)
    # Keep literal prices out of the delimiter count, including e.g. \$100 before $x$.
    masked = re.sub(r"(?<!\\)\$(?=\d)", r"\\$", masked)
    masked = re.sub(r"(?<!\\)\$", "", masked)

    if lang != "en":
        # Convert explicit oral TTS leaks (e.g. "b - a分之f(b) - f(a)", "f'(xi)", "Q下标吸", "barX")
        masked = re.sub(r"f'\(\s*xi\s*\)", lambda _m: r"$f'(\xi)$", masked)
        masked = masked.replace("chi的平方", r"$\chi^2$").replace("sigma的平方", r"$\sigma^2$")
        for raw_vec, latex_vec in _SUBTITLE_TTS_VEC_MAP.items():
            masked = re.sub(
                rf"(?<![A-Za-z\\]){re.escape(raw_vec)}\b", lambda _m, rep=latex_vec: rep, masked
            )
        masked = _SUBTITLE_TTS_BAR_RE.sub(lambda m: f"$\\bar{{{m.group(1)}}}$", masked)

        def _fix_tts_frac(m: re.Match[str]) -> str:
            denom = m.group(1).strip()
            numer = m.group(2).strip()
            if not denom or not numer:
                return m.group(0)
            return f"$\\frac{{{numer}}}{{{denom}}}$"

        masked = _SUBTITLE_TTS_FRAC_RE.sub(_fix_tts_frac, masked)

        def _fix_tts_sub(m: re.Match[str]) -> str:
            base, sub = m.group(1), m.group(2)
            if _CJK_RE.search(sub):
                return f"${base}_{{\\text{{{sub}}}}}$"
            return f"${base}_{{{sub}}}$"

        masked = _SUBTITLE_TTS_SUBSCRIPT_RE.sub(_fix_tts_sub, masked)
        # Convert residual ASCII-TeX / bare script leaks in legacy narration strings
        masked = masked.replace("0cdot无穷大", r"$0\cdot\infty$")
        masked = re.sub(r"\[Amid\s+([A-Za-z0-9]+)\]", lambda m: f"$[A \\mid {m.group(1)}]$", masked)
        masked = re.sub(
            r"\[Emid\s+([^\]]+)\]", lambda m: f"$[E \\mid {m.group(1).strip()}]$", masked
        )
        masked = re.sub(
            r"\b([A-Z])\s+cup\s+([A-Z])\b", lambda m: f"${m.group(1)} \\cup {m.group(2)}$", masked
        )
        masked = re.sub(
            r"\b([A-Z])\s+cap\s+([A-Z])\b", lambda m: f"${m.group(1)} \\cap {m.group(2)}$", masked
        )
        masked = re.sub(r"\boverline([A-Z])\b", lambda m: f"$\\overline{{{m.group(1)}}}$", masked)
        masked = re.sub(r"\bnabla\s+([A-Za-z])", lambda m: f"$\\nabla {m.group(1)}$", masked)
        # Normalize bare chemical/math scripts outside math spans (e.g. H_2O_2, Cl_2, Na^+)
        if "_" in masked or "^" in masked:
            norm_sub = normalize_chem_board_text if is_chem else _normalize_board_katex
            masked = norm_sub(masked)

    for idx, original in enumerate(preserved):
        masked = masked.replace(f"@@WBSUB_{idx}@@", original)

    # Final safety guard: ensure balanced unescaped $ delimiters.
    unescaped = re.sub(r"\\\$", "", masked)
    unescaped = re.sub(r"\$\$[^$]*\$\$", "", unescaped)
    if (unescaped.count("$") % 2) != 0:
        masked = re.sub(r"(?<!\\)\$", "", masked)

    return re.sub(r"\s+", " ", masked).strip()


def _sanitize_feynman_pitfall(text: str, *, kp_id: str = "", topic_name: str = "") -> str:
    """Block/correct known audited STEM factual errors injected from offline Feynman cards."""
    clean = str(text or "").strip()
    if not clean:
        return ""
    kp = str(kp_id or "").strip()
    topic = str(topic_name or "").strip()

    # 1. Lagrange MVT (u_calc.u03.t03) must NEVER require f(a)=f(b) or sign change.
    if kp.startswith("u_calc.u03.t03") or ("拉格朗日中值定理" in topic):
        if (
            "端点函数值" in clean
            and "相等" in clean
            and not any(k in clean for k in ("不要求", "不需要", "误把", "无需"))
        ):
            return "拉格朗日中值定理仅要求在闭区间 $[a,b]$ 连续、在开区间 $(a,b)$ 可导，不要求端点函数值 $f(a)=f(b)$（端点等值是罗尔定理的额外前提）。"
        if "区间内是否存在定义点" in clean or "端点函数值符号" in clean:
            return "使用拉格朗日中值定理前需确认区间内无不可导点或间断点，但不要求端点函数值异号或相等。"

    # 2. Closed-interval continuity theorems (u_calc.u01.t13 / t14) do not require differentiability or endpoint equality.
    if (
        kp.startswith(("u_calc.u01.t13", "u_calc.u01.t14"))
        and "开区间可导" in clean
        and "端点等值" in clean
    ):
        return "闭区间连续函数性质（最值定理、介值定理、零点定理）仅要求在闭区间 $[a,b]$ 上连续，不要求开区间可导或端点函数值相等。"

    # 3. Typo "有定义点 / 是否存在定义点 / 确保区间内无定义点" in u_calc.u03 / u_calc.u05 / u_calc.u09
    if "忽略区间内有定义点" in clean:
        clean = clean.replace("忽略区间内有定义点", "忽略区间内无定义点")
    if "区间内是否存在定义点" in clean:
        clean = clean.replace("区间内是否存在定义点", "区间内是否存在无定义点")
    if "确保区间内无定义点" in clean:
        clean = clean.replace("确保区间内无定义点", "确保区间内不存在无定义点")
    if "区间内定义点" in clean and "无定义点" not in clean:
        clean = clean.replace("区间内定义点", "区间内无定义点")

    # 4. Na2O2 electron transfer (h_chem.u02.t02, h_chem.u03.t07, or anywhere): 1 mol Na2O2 transfers 1 mol e-, NOT 2!
    if (
        kp.startswith(("h_chem.u02.t02", "h_chem.u03.t07"))
        or any(k in clean for k in ("过氧化钠", "Na2O2", "Na_2O_2"))
    ) and any(
        bad in clean
        for bad in (
            "不是1，而是2",
            "不是 1，而是 2",
            "转移2个电子",
            "转移 2 个电子",
            "转移2mol",
            "转移 2 mol",
        )
    ):
        return "$\\mathrm{Na}_2\\mathrm{O}_2$ 与 $\\mathrm{H}_2\\mathrm{O}$ 或 $\\mathrm{CO}_2$ 发生歧化反应时，$1\\,\\mathrm{mol}\\,\\mathrm{Na}_2\\mathrm{O}_2$ 仅转移 $1\\,\\mathrm{mol}\\,e^-$（不是 $2\\,\\mathrm{mol}$）。"

    # 4b. Redox definition backwards (h_chem.u01.t09): reductant LOSES electrons, oxidant GAINS electrons!
    if ("还原剂得电子" in clean) or ("氧化剂失电子" in clean):
        return "氧化剂得电子（化合价降低）被还原，还原剂失电子（化合价升高）被氧化，切勿颠倒。"

    # 4c. Carbon monoxide formula misnamed as 二氧化碳（CO）(j_chem.u10.t08)
    if "二氧化碳（CO）" in clean or "二氧化碳(CO)" in clean:
        clean = clean.replace("二氧化碳（CO）", "一氧化碳（$\\mathrm{CO}$）").replace(
            "二氧化碳(CO)", "一氧化碳（$\\mathrm{CO}$）"
        )

    # 5. Cross-topic mismatched pitfalls on sulfuric acid (h_chem.u04.t02) and carboxylic acids (h_chem.u12.t02)
    if kp.startswith("h_chem.u04.t02") and "浓硝酸" in clean and "硫酸" not in clean:
        return "浓硫酸的强氧化性需在浓、加热条件下体现，与金属反应主要还原为 $\\mathrm{SO}_2$ 而非 $\\mathrm{H}_2$；常温下浓硫酸使铁、铝钝化。"
    if (
        kp.startswith("h_chem.u12.t02")
        and "甲醛" in clean
        and "银镜" in clean
        and "羧酸" not in clean
    ):
        return "羧基中的碳氧双键受羟基共轭影响，不能与 $\\mathrm{H}_2$ 发生加成；酯化反应遵循「酸脱羟基、醇脱氢」的断键规律。"

    # 6. Lab safety: solid heating test tube mouth must tilt SLIGHTLY DOWNWARD, NEVER upward!
    if "试管口" in clean and "向上倾斜" in clean:
        return "给固体药品加热时，试管口必须略向下倾斜，防止冷凝水倒流至灼热的试管底部导致炸裂。"

    # 7. Linear algebra: similarity ALWAYS implies equivalence (u_linalg.u09.t02)
    if "相似比等价强" in clean and "不一定等价" in clean:
        return "矩阵相似必等价（且同秩、同行列式、同迹、同特征多项式），但等价矩阵不一定相似。"

    # 8. Probability max/min order statistics (u_prob.u04.t06, both intuition & pitfalls): max is direct product, min is complement product!
    if kp.startswith("u_prob.u04.t06") or (
        "最大值是补集乘积" in clean
        or "最小值是直接乘积" in clean
        or "最小值则是所有分布函数的直接乘积" in clean
    ):
        if (
            "最大值是补集乘积" in clean
            or "最小值是直接乘积" in clean
            or "分布函数的补集乘积" in clean
            or "分布函数的直接乘积" in clean
            or ("\\min" in clean and "\\prod" in clean and "1-" not in clean and "1 -" not in clean)
            or ("min" in clean and "prod F" in clean and "1-" not in clean)
        ):
            return "独立随机变量极值分布：$P(\\max X_i \\le z) = \\prod F_i(z)$（直接乘积），$P(\\min X_i \\le z) = 1 - \\prod(1 - F_i(z))$（补集乘积），切勿颠倒。"

    # 9. Bivariate normal independence vs general uncorrelatedness (u_prob.u04.t08)
    if kp.startswith("u_prob.u04.t08") and "充要条件" in clean and "二维正态" not in clean:
        return "一般分布中相关系数 $\\rho=0$ 仅表示线性不相关，并不等价于独立；但在二维正态分布这一重要特例下，$\\rho=0$ 恰好是 $X$ 与 $Y$ 相互独立的充要条件。"

    return clean


def _to_float(val: Any) -> float | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    if isinstance(val, str):
        s = val.strip().rstrip("%")
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except ValueError:
            m = _NUMBER_RE.search(s)
            if m:
                try:
                    f = float(m.group(0))
                    return f if math.isfinite(f) else None
                except ValueError:
                    return None
    return None


_DROP_METADATA_KEYS = frozenset(
    {
        "color",
        "tone",
        "style",
        "id",
        "order",
        "icon",
        "bg",
        "stroke",
        "fill",
        "backgroundcolor",
        "bordercolor",
        "highlight",
    }
)
_POSITION_ZH_MAP = {
    "right": "数轴右侧",
    "left": "数轴左侧",
    "center": "原点/中心",
    "top": "上方",
    "bottom": "下方",
    "start": "起点",
    "end": "终点",
}
_POSITION_EN_MAP = {
    "right": "right",
    "left": "left",
    "center": "center",
    "top": "top",
    "bottom": "bottom",
    "start": "start",
    "end": "end",
}
_EN_KEY_LABEL_MAP = {
    "x_axis": "X-Axis",
    "y_axis": "Y-Axis",
    "x_axis_label": "X-Axis Label",
    "y_axis_label": "Y-Axis Label",
    "x_values": "X-Values",
    "y_values": "Y-Values",
    "x_label": "X-Label",
    "y_label": "Y-Label",
    "x_range": "X-Range",
    "y_range": "Y-Range",
    "z_range": "Z-Range",
    "matrixa": "Matrix A",
    "matrixb": "Matrix B",
    "matrixat": "Matrix Aᵀ",
    "matrixka": "Matrix kA",
    "cdf": "CDF",
    "pmf": "PMF",
    "pdf": "PDF",
    "ph_values": "pH Values",
    "p_values": "Probability Values",
    "g_x_values": "g(x) Values",
    "e_p_values": "Potential Energy Values",
    "u_2_values": "Secondary Voltage Values",
    "std_dev": "Std Dev",
    "std_dev_values": "Std Dev Values",
}
_EN_KEY_ZH_MAP = {
    "value": "数值",
    "value_zh": "数值",
    "value_latex": "公式",
    "values": "数值",
    "position": "位置",
    "function": "函数",
    "function_latex": "函数",
    "expression": "公式",
    "expression_latex": "公式",
    "formula": "公式",
    "formula_latex": "公式",
    "equation": "公式",
    "derivative": "导数",
    "integral": "积分",
    "type": "类型",
    "shape": "类型",
    "example": "示例",
    "example_zh": "示例",
    "step": "步骤",
    "steps": "步骤",
    "description": "说明",
    "description_zh": "说明",
    "detail": "说明",
    "details": "要点",
    "meaning": "说明",
    "note": "说明",
    "result": "结果",
    "base": "底数",
    "exponent": "指数",
    "angle": "角度",
    "angles": "角度",
    "theta": "角度",
    "slope": "斜率",
    "distance": "距离",
    "speed": "速度",
    "time": "时间",
    "relation": "关系",
    "electrons": "电子数",
    "matrix": "矩阵",
    "hardness": "硬度",
    "melting_point": "熔点",
    "conductivity": "导电性",
    "condition": "条件",
    "conditions": "条件",
    "to": "指向",
    "from": "起点",
    "label": "名称",
    "label_zh": "名称",
    "label_z_": "名称",
    "label_z-": "名称",
    "name": "名称",
    "name_zh": "名称",
    "stage": "阶段",
    "image": "图示",
    "stability": "稳定性",
    "double_bonds": "双键数",
    "triple_bonds": "三键数",
    "dimension": "维数",
    "sum": "两根之和",
    "title": "标题",
    "title_zh": "标题",
    "key": "项目",
    "key_zh": "项目",
    "cause": "原因",
    "effect": "结果",
    "sub_causes": "细分原因",
    "subcauses": "细分原因",
    "next": "下一步",
    "left": "左侧",
    "right": "右侧",
    "points": "坐标点",
    "data_points": "数据点",
    "data": "数据",
    "x_values": "横坐标",
    "y_values": "纵坐标",
    "x_axis": "横轴",
    "y_axis": "纵轴",
    "x_axis_label": "横轴名称",
    "y_axis_label": "纵轴名称",
    "x_label": "横轴",
    "y_label": "纵轴",
    "x_range": "横轴范围",
    "z_range": "变量范围",
    "range": "值域",
    "interval": "区间",
    "unit": "单位",
    "decomposed": "量纲分解",
    "count": "数量",
    "atomic_count": "原子数",
    "valence_electrons": "价电子数",
    "proton": "质子数",
    "neutron": "中子数",
    "atomic_mass": "相对原子质量",
    "acidity": "酸性",
    "non_hydroxy_oxygen": "非羟基氧数",
    "central_electronegativity": "中心电负性",
    "product": "产物",
    "test": "检验方法",
    "anode": "负极/阳极",
    "cathode": "正极/阴极",
    "acidic": "酸性介质",
    "alkaline": "碱性介质",
    "carbonate": "碳酸盐介质",
    "oxide": "氧化物介质",
    "energy_levels": "能级",
    "ph_changes": "pH变化",
    "change": "变化量",
    "use": "用途",
    "physical": "物理性质",
    "chemical": "化学性质",
    "domain": "定义域",
    "monotonicity": "单调性",
    "monotone": "单调区间",
    "symmetry": "对称性",
    "period": "周期",
    "phase": "初相",
    "phi0": "初相",
    "omega": "角频率",
    "amplitude": "振幅",
    "orientation": "开口方向",
    "direction": "方向",
    "length": "长度",
    "width": "宽",
    "height": "高",
    "radius": "半径",
    "density": "密度",
    "volume": "体积",
    "mass": "质量",
    "initial_velocity": "初速度",
    "final_velocity": "末速度",
    "pressure": "压强",
    "pressures": "压强",
    "area": "面积",
    "depths": "深度",
    "start": "起点",
    "end": "终点",
    "sine_value": "正弦值",
    "sine_values": "正弦值",
    "cosine_values": "余弦值",
    "tangent_values": "正切值",
    "sin": "正弦",
    "cos": "余弦",
    "tan": "正切",
    "k_values": "斜率取值",
    "a_values": "系数取值",
    "n_values": "边数",
    "angle_sums": "内角和",
    "r_values": "距离取值",
    "f_values": "力取值",
    "e_p_values": "势能取值",
    "u_2_values": "副线圈电压",
    "ph_values": "pH取值",
    "delta_values": "变化量取值",
    "p_values": "概率分布",
    "prob_values": "概率取值",
    "density_values": "密度取值",
    "g_x_values": "函数取值",
    "mean_values": "均值取值",
    "std_dev_values": "标准差取值",
    "mean": "均值",
    "variance": "方差",
    "std_dev": "标准差",
    "mean_confidence_interval": "均值置信区间",
    "prediction_interval": "预测区间",
    "original": "原式",
    "factorized": "因式分解",
    "simplified": "化简结果",
    "translated": "平移后",
    "vertex": "顶点",
    "general_form": "一般式",
    "vertex_form": "顶点式",
    "expansion": "展开式",
    "approximation": "近似式",
    "substitution": "代换",
    "coefficient": "系数",
    "frequency": "频率",
    "cofactor": "代数余子式",
    "rows": "行数",
    "columns": "列数",
    "inverse": "逆矩阵",
    "original_matrix": "原矩阵",
    "transform_matrix": "变换矩阵",
    "transformed_matrix": "变换后矩阵",
    "invariant_properties": "不变性质",
    "matrixa": "矩阵 A",
    "matrixb": "矩阵 B",
    "matrixat": "转置矩阵 Aᵀ",
    "uniform": "均匀分布",
    "exponential": "指数分布",
    "discrete": "离散型",
    "continuous": "连续型",
    "cdf": "分布函数",
    "integral_variable": "积分变量",
    "integral_range": "积分区间",
    "role": "角色",
    "operations": "集合运算",
    "operation": "运算",
    "transformations": "初等变换",
    "function_elements": "函数要素",
    "groups": "分组",
    "items": "项目",
    "sets": "集合",
    "elements": "元素",
    "objects": "物体",
    "paths": "路径",
    "buckets": "分组",
    "methods": "方法",
    "scores": "评分",
    "basic_units": "基本单位",
    "derived_units": "导出单位",
    "variables": "变量",
    "parameters": "参数",
    "factors": "影响因素",
    "properties": "性质",
    "coordinates": "坐标",
    "labels": "标签",
    "cos_sum": "两角和余弦",
    "cos_diff": "两角差余弦",
    "sin_sum": "两角和正弦",
    "sin_diff": "两角差正弦",
    "quadrant_1": "第一象限",
    "quadrant_2": "第二象限",
    "quadrant_3": "第三象限",
    "quadrant_4": "第四象限",
    "chromosome_counts": "染色体数",
    "chromatid_counts": "染色单体数",
    "dna_counts": "DNA 分子数",
    "crystal": "晶体",
    "non_crystal": "非晶体",
}
_LATEX_VALUE_KEYS = frozenset(
    {
        "formula_latex",
        "expression_latex",
        "function_latex",
        "value_latex",
        "formula",
        "expression",
        "equation",
        "derivative",
        "integral",
        "expansion",
        "approximation",
        "substitution",
        "cdf",
        "inverse",
    }
)


def _translate_meta_key(raw_key: Any, *, lang: str = "zh") -> str:
    k = str(raw_key or "").strip()
    if not k:
        return ""
    if lang == "en":
        lk = k.lower()
        if lk in _EN_KEY_LABEL_MAP:
            return _EN_KEY_LABEL_MAP[lk]
        cleaned = re.sub(r"(?:_latex|_zh|_en|_z_|_z-)$", "", k, flags=re.IGNORECASE)
        cleaned = re.sub(r"([a-z])([A-Z])", r"\1 \2", cleaned)
        words = [w for w in re.split(r"[_\s]+", cleaned) if w]
        if not words:
            return k
        return " ".join(w if w.isupper() else w.capitalize() for w in words)
    mapped = _EN_KEY_ZH_MAP.get(k.lower())
    if mapped:
        return mapped
    return k


def _format_coord_array(val: Any, *, lang: str = "zh") -> str | None:
    sep = ", " if lang == "en" else "、"
    if not isinstance(val, list) or not val:
        return None
    if all(isinstance(pt, (list, tuple)) and len(pt) >= 2 for pt in val):
        coords = [
            f"({_stringify_value(pt[0], lang=lang)}, {_stringify_value(pt[1], lang=lang)})"
            for pt in val[:6]
        ]
        suffix = "…" if len(val) > 6 else ""
        return sep.join(coords) + suffix
    if all(isinstance(pt, Mapping) and "x" in pt and "y" in pt for pt in val):
        coords = []
        for pt in val[:6]:
            sx = _stringify_value(pt.get("x"), lang=lang)
            sy = _stringify_value(pt.get("y"), lang=lang)
            coords.append(f"({sx}, {sy})")
        suffix = "…" if len(val) > 6 else ""
        return sep.join(coords) + suffix
    return None


def _wrap_if_formula_field(key: str, text: str) -> str:
    if not text:
        return ""
    norm = _normalize_board_katex(text)
    if key.lower() in _LATEX_VALUE_KEYS and "$" not in norm and "`" not in norm:
        if any(ch in norm for ch in ("\\", "^", "_", "=", "+", "-", "*", "/")):
            return f"${norm}$"
    return norm


def _stringify_value(val: Any, *, lang: str = "zh") -> str:
    is_en = lang == "en"
    colon = ": " if is_en else "："
    semi = "; " if is_en else "；"
    comma_sep = ", " if is_en else "、"
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, bool):
        return ("Yes" if val else "No") if is_en else ("是" if val else "否")
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, list):
        coord_str = _format_coord_array(val, lang=lang)
        if coord_str is not None:
            return coord_str
        items = [_stringify_value(x, lang=lang) for x in val]
        return semi.join(x for x in items if x)
    if isinstance(val, Mapping):
        clean: dict[str, Any] = {}
        for rk, rv in val.items():
            sk = str(rk).strip()
            if not sk or sk.lower() in _DROP_METADATA_KEYS:
                continue
            if rv is None or (isinstance(rv, str) and not rv.strip()):
                continue
            clean[sk] = rv
        if not clean:
            return ""

        # Paired coordinate arrays inside dict (x_values/y_values or x_axis/y_axis)
        for xk, yk in (("x_values", "y_values"), ("x_axis", "y_axis"), ("x", "y")):
            if isinstance(clean.get(xk), list) and isinstance(clean.get(yk), list):
                xs, ys = clean[xk], clean[yk]
                pairs = [
                    f"({_stringify_value(xs[i], lang=lang)}, {_stringify_value(ys[i], lang=lang)})"
                    for i in range(min(len(xs), len(ys), 6))
                ]
                if pairs:
                    suffix = "…" if min(len(xs), len(ys)) > 6 else ""
                    rest = {k: v for k, v in clean.items() if k not in {xk, yk}}
                    coord_txt = comma_sep.join(pairs) + suffix
                    if not rest:
                        return coord_txt
                    return f"{coord_txt}{semi}{_stringify_value(rest, lang=lang)}"

        # Coordinate point {x, y}
        if "x" in clean and "y" in clean and not isinstance(clean["x"], (list, dict)):
            sx = _normalize_board_katex(_stringify_value(clean["x"], lang=lang))
            sy = _normalize_board_katex(_stringify_value(clean["y"], lang=lang))
            lbl_keys = (
                ("label_en", "label", "name_en", "name", "label_zh", "name_zh")
                if is_en
                else ("label_zh", "label", "name_zh", "name")
            )
            lbl = _stringify_value(
                next((clean[lk] for lk in lbl_keys if clean.get(lk)), ""), lang=lang
            )
            pt_str = f"{lbl}{colon}({sx}, {sy})" if lbl else f"({sx}, {sy})"
            if re.search(r"[\u4e00-\u9fff]", sx) and not re.search(r"^\d", sx):
                pt_str = f"{sx}{colon}{sy}"
            return pt_str

        # {key/key_zh, value/value_zh/value_latex}
        k_val = (
            (clean.get("key_en") or clean.get("key") or clean.get("key_zh"))
            if is_en
            else (clean.get("key_zh") or clean.get("key"))
        )
        val_keys = (
            ("value_en", "value_latex", "value", "value_zh")
            if is_en
            else ("value_zh", "value_latex", "value")
        )
        if k_val is not None and any(vk in clean for vk in val_keys):
            vk = next(vk for vk in val_keys if vk in clean)
            sk_txt = _normalize_board_katex(_stringify_value(k_val, lang=lang))
            sv_txt = _wrap_if_formula_field(vk, _stringify_value(clean[vk], lang=lang))
            if sk_txt and sv_txt:
                return f"{sk_txt}{colon}{sv_txt}"

        # {cause, effect} or {cause, sub_causes/subcauses}
        if "cause" in clean and "effect" in clean:
            return f"{_normalize_board_katex(_stringify_value(clean['cause'], lang=lang))} → {_normalize_board_katex(_stringify_value(clean['effect'], lang=lang))}"
        if "cause" in clean and ("sub_causes" in clean or "subcauses" in clean):
            sub_k = "sub_causes" if "sub_causes" in clean else "subcauses"
            c_txt = _normalize_board_katex(_stringify_value(clean["cause"], lang=lang))
            s_txt = _normalize_board_katex(_stringify_value(clean[sub_k], lang=lang))
            return f"{c_txt} ({s_txt})" if is_en else f"{c_txt}（{s_txt}）"

        # {step, next}
        if "step" in clean and "next" in clean:
            return f"{_normalize_board_katex(_stringify_value(clean['step'], lang=lang))} → {_normalize_board_katex(_stringify_value(clean['next'], lang=lang))}"

        # {from, to, label?}
        if "from" in clean and "to" in clean:
            f_txt = _normalize_board_katex(_stringify_value(clean["from"], lang=lang))
            t_txt = _normalize_board_katex(_stringify_value(clean["to"], lang=lang))
            lbl_raw = (
                (clean.get("label_en") or clean.get("label") or clean.get("label_zh"))
                if is_en
                else (clean.get("label") or clean.get("label_zh"))
            )
            lbl = _normalize_board_katex(_stringify_value(lbl_raw or "", lang=lang))
            return f"{f_txt} —({lbl})→ {t_txt}" if lbl else f"{f_txt} → {t_txt}"

        # {label/name, to}
        lbl_to_keys = (
            ("label_en", "label", "name_en", "name", "label_zh", "name_zh")
            if is_en
            else ("label_zh", "label", "name_zh", "name")
        )
        if "to" in clean and any(lk in clean for lk in lbl_to_keys):
            lk = next(lk for lk in lbl_to_keys if lk in clean)
            return f"{_normalize_board_katex(_stringify_value(clean[lk], lang=lang))} → {_normalize_board_katex(_stringify_value(clean['to'], lang=lang))}"

        # {left, right} or {left_label_zh, right_label_zh, ...} or {item_a, item_b, ...}
        if "left" in clean and "right" in clean:
            return f"{_normalize_board_katex(_stringify_value(clean['left'], lang=lang))} ↔ {_normalize_board_katex(_stringify_value(clean['right'], lang=lang))}"
        if ("left_label_en" in clean and "right_label_en" in clean) or (
            "left_label_zh" in clean and "right_label_zh" in clean
        ):
            la = _stringify_value(
                (clean.get("left_label_en") if is_en else None) or clean.get("left_label_zh") or "",
                lang=lang,
            )
            rb = _stringify_value(
                (clean.get("right_label_en") if is_en else None)
                or clean.get("right_label_zh")
                or "",
                lang=lang,
            )
            da = _stringify_value(
                (clean.get("left_description_en") if is_en else None)
                or clean.get("left_description_zh")
                or "",
                lang=lang,
            )
            db = _stringify_value(
                (clean.get("right_description_en") if is_en else None)
                or clean.get("right_description_zh")
                or "",
                lang=lang,
            )
            l_part = (f"{la} ({da})" if is_en else f"{la}（{da}）") if da else la
            r_part = (f"{rb} ({db})" if is_en else f"{rb}（{db}）") if db else rb
            return f"{l_part} ↔ {r_part}"
        if "item_a" in clean and "item_b" in clean:
            ia = _stringify_value(clean["item_a"], lang=lang)
            ib = _stringify_value(clean["item_b"], lang=lang)
            pa = _stringify_value(clean.get("property_a") or "", lang=lang)
            pb = _stringify_value(clean.get("property_b") or "", lang=lang)
            a_part = (f"{ia} ({pa})" if is_en else f"{ia}（{pa}）") if pa else ia
            b_part = (f"{ib} ({pb})" if is_en else f"{ib}（{pb}）") if pb else ib
            return f"{a_part} ↔ {b_part}"

        # {label/name, value/description/formula...}
        label_keys = (
            (
                "label_en",
                "label",
                "name_en",
                "name",
                "title_en",
                "title",
                "label_zh",
                "name_zh",
                "title_zh",
            )
            if is_en
            else (
                "label_zh",
                "label_z_",
                "label_z-",
                "label",
                "name_zh",
                "name",
                "title_zh",
                "title",
            )
        )
        content_keys = (
            "description_en" if is_en else "description_zh",
            "description",
            "description_zh",
            "meaning_en" if is_en else "meaning",
            "meaning",
            "detail",
            "note",
            "formula_latex",
            "expression_latex",
            "function_latex",
            "value_latex",
            "formula",
            "expression",
            "equation",
            "value_en" if is_en else "value_zh",
            "value",
            "value_zh",
            "relation",
        )
        lk = next((k for k in label_keys if k in clean), None)
        ck = next((k for k in content_keys if k in clean), None)
        if lk and ck:
            p_lbl = _normalize_board_katex(_stringify_value(clean[lk], lang=lang))
            c_val = _wrap_if_formula_field(ck, _stringify_value(clean[ck], lang=lang))
            head = f"{p_lbl}{colon}{c_val}" if p_lbl and c_val else (p_lbl or c_val)
            rest_parts: list[str] = []
            pos_map = _POSITION_EN_MAP if is_en else _POSITION_ZH_MAP
            for rk, rv in clean.items():
                if rk in {lk, ck}:
                    continue
                sv = _stringify_value(rv, lang=lang)
                if not sv:
                    continue
                if rk.lower() == "position":
                    sv = pos_map.get(sv.lower(), sv)
                sv = _wrap_if_formula_field(rk, sv)
                lbl_k = _translate_meta_key(rk, lang=lang)
                rest_parts.append(f"{lbl_k}{colon}{sv}")
            return semi.join([head, *rest_parts]) if head else semi.join(rest_parts)

        # Generic dict formatting with localized key mapping & position humanization
        parts: list[str] = []
        pos_map = _POSITION_EN_MAP if is_en else _POSITION_ZH_MAP
        for k, v in clean.items():
            if k.lower() in {"points", "data_points"}:
                coord_s = _format_coord_array(v, lang=lang)
                if coord_s:
                    parts.append(f"{_translate_meta_key(k, lang=lang)}{colon}{coord_s}")
                    continue
            sv = _stringify_value(v, lang=lang)
            if not sv:
                continue
            if k.lower() == "position":
                sv = pos_map.get(sv.lower(), sv)
            sv = _wrap_if_formula_field(k, sv)
            lbl_k = _translate_meta_key(k, lang=lang)
            if lbl_k in {"说明", "Description", "Note", "Meaning"} and len(clean) == 1:
                parts.append(sv)
            else:
                parts.append(f"{lbl_k}{colon}{sv}")
        return semi.join(parts)
    return str(val)


def _dict_to_bullets(val: Any, *, lang: str = "zh") -> list[str]:
    is_en = lang == "en"
    colon = ": " if is_en else "："
    pos_map = _POSITION_EN_MAP if is_en else _POSITION_ZH_MAP
    if isinstance(val, list):
        out = [_stringify_value(x, lang=lang) for x in val]
        return [x for x in out if x] or ["—"]
    if isinstance(val, Mapping):
        out: list[str] = []
        for k, v in val.items():
            sk = str(k).strip()
            if not sk or sk.lower() in _DROP_METADATA_KEYS:
                continue
            if sk.lower() in {"points", "data_points"}:
                coord_s = _format_coord_array(v, lang=lang)
                if coord_s:
                    out.append(f"{_translate_meta_key(sk, lang=lang)}{colon}{coord_s}")
                    continue
            sv = _stringify_value(v, lang=lang)
            if not sv:
                continue
            if sk.lower() == "position":
                sv = pos_map.get(sv.lower(), sv)
            sv = _wrap_if_formula_field(sk, sv)
            lbl_k = _translate_meta_key(sk, lang=lang)
            if (
                lbl_k in {"说明", "项目", "Description", "Note", "Meaning", "Item", "Key"}
                and len(val) == 1
            ):
                out.append(sv)
            else:
                out.append(f"{lbl_k}{colon}{sv}")
        return out or ["—"]
    s = _stringify_value(val, lang=lang)
    return [s] if s else ["—"]


def _fallback_contrast(title_zh: str, data: Any, *, lang: str = "zh") -> ContrastPairCardSpec:
    is_en = lang == "en"
    colon = ": " if is_en else "："
    default_title = "Structured Comparison" if is_en else "结构化板书对照"
    if isinstance(data, Mapping) and data:
        items = [
            (str(k).strip(), v)
            for k, v in data.items()
            if str(k).strip() and str(k).strip().lower() not in _DROP_METADATA_KEYS
        ]
        if items:
            mid = max(1, len(items) // 2)
            left_bullets = [
                f"{_translate_meta_key(k, lang=lang)}{colon}{_wrap_if_formula_field(k, _stringify_value(v, lang=lang))}"
                for k, v in items[:mid]
                if _stringify_value(v, lang=lang)
            ]
            right_bullets = [
                f"{_translate_meta_key(k, lang=lang)}{colon}{_wrap_if_formula_field(k, _stringify_value(v, lang=lang))}"
                for k, v in items[mid:]
                if _stringify_value(v, lang=lang)
            ]
            return ContrastPairCardSpec(
                title_zh=title_zh or default_title,
                left=ContrastSideSpec(
                    heading="Key Point A" if is_en else "核心要点 A",
                    tone="info",
                    bullets=left_bullets or ["—"],
                ),
                right=ContrastSideSpec(
                    heading="Key Point B" if is_en else "核心要点 B",
                    tone="ok",
                    bullets=right_bullets or left_bullets or ["—"],
                ),
            )
    return ContrastPairCardSpec(
        title_zh=title_zh or default_title,
        left=ContrastSideSpec(
            heading="Key Points" if is_en else "要点说明",
            tone="info",
            bullets=_dict_to_bullets(data, lang=lang),
        ),
        right=ContrastSideSpec(
            heading="Comparison" if is_en else "补充对比",
            tone="ok",
            bullets=[
                "Check boundary conditions and assumptions with examples"
                if is_en
                else "结合例题检查条件与边界"
            ],
        ),
    )


class MicroChartDataNormalizer:
    """Defensive normalizer covering 100% of real 2D-A3 micro-chart payloads."""

    @classmethod
    def normalize(
        cls,
        raw_chart: Mapping[str, Any] | None,
        *,
        title_zh: str = "",
        lang: str = "zh",
    ) -> NormalizedMicroChartSpec:
        if not isinstance(raw_chart, Mapping):
            return _fallback_contrast(title_zh, {}, lang=lang)
        chart_type = str(raw_chart.get("chart_type") or raw_chart.get("kind") or "").strip()
        if lang == "en":
            raw_t = str(raw_chart.get("title_en") or "").strip()
            if not raw_t:
                cand_t = str(raw_chart.get("title_zh") or "").strip()
                if cand_t and not _CJK_RE.search(cand_t):
                    raw_t = cand_t
            default_t = (
                "Core Formula Anatomy" if chart_type == "formula_anatomy_card" else "Core Visual"
            )
            resolved_title = raw_t or title_zh or default_t
        else:
            default_t = "核心公式解剖" if chart_type == "formula_anatomy_card" else "核心图解"
            resolved_title = str(raw_chart.get("title_zh") or title_zh or default_t).strip()
        data = raw_chart.get("data")
        if data is None and chart_type == "formula_anatomy_card":
            data = dict(raw_chart)

        try:
            if chart_type == "formula_anatomy_card":
                return cls._normalize_formula_anatomy(
                    dict(raw_chart)
                    if "hero_formula_latex" in raw_chart
                    else (data if isinstance(data, Mapping) else {}),
                    resolved_title,
                    lang=lang,
                )
            if chart_type == "causal_dependency_tree":
                return cls._normalize_causal_tree(data, resolved_title, raw_chart, lang=lang)
            if chart_type == "contrast_pair_card":
                return cls._normalize_contrast_pair(data, resolved_title, lang=lang)
            if chart_type == "kpi_comparison_bar":
                return cls._normalize_kpi_bar(data, resolved_title, raw_chart, lang=lang)
            if chart_type == "function_micro_element":
                return cls._normalize_function_micro(data, resolved_title, raw_chart, lang=lang)
            if chart_type == "vector_force_diagram":
                return cls._normalize_vector_diagram(data, resolved_title, lang=lang)
            if chart_type == "matrix_grid_transform":
                return cls._normalize_matrix_grid(data, resolved_title, lang=lang)
        except Exception:
            return _fallback_contrast(resolved_title, data, lang=lang)

        return _fallback_contrast(resolved_title, data, lang=lang)

    @staticmethod
    def _normalize_formula_anatomy(
        data: Mapping[str, Any],
        title_zh: str,
        *,
        lang: str = "zh",
    ) -> FormulaAnatomyCardSpec:
        is_en = lang == "en"
        raw_syms = data.get("symbol_breakdowns") or []
        breakdowns: list[FormulaAnatomySymbolItem] = []
        if isinstance(raw_syms, list):
            for item in raw_syms:
                if not isinstance(item, Mapping):
                    continue
                if is_en:
                    cand_role = (
                        item.get("role_label_en")
                        or item.get("role_en")
                        or item.get("role_label_zh")
                        or item.get("role_zh")
                        or ""
                    )
                    cand_role_s = str(cand_role).strip()
                    role_label = (
                        cand_role_s
                        if (
                            cand_role_s
                            and not _CJK_RE.search(cand_role_s)
                            and cand_role_s != "符号"
                        )
                        else "Symbol"
                    )
                    cand_exp = (
                        item.get("explanation_en")
                        or item.get("meaning_en")
                        or item.get("explanation_zh")
                        or item.get("meaning_zh")
                        or ""
                    )
                    exp_s = str(cand_exp).strip()
                    if _CJK_RE.search(exp_s):
                        exp_s = ""
                else:
                    role_label = (
                        item.get("role_label_zh")
                        or item.get("role_label_zz")
                        or item.get("role_label_z_")
                        or item.get("role_label_zx")
                        or item.get("role_zh")
                        or "符号"
                    )
                    exp_s = str(item.get("explanation_zh") or item.get("meaning_zh") or "").strip()
                breakdowns.append(
                    FormulaAnatomySymbolItem(
                        symbol_latex=_strip_outer_math(
                            item.get("symbol_latex") or item.get("symbol") or ""
                        ),
                        role_label_zh=str(role_label).strip(),
                        explanation_zh=exp_s,
                        semantic_tone=_norm_tone(item.get("semantic_tone"), "info"),
                        byrne_ref=str(item.get("byrne_ref") or "").strip(),
                    )
                )
        raw_trap = data.get("top_trap")
        top_trap: FormulaAnatomyTopTrap | None = None
        if isinstance(raw_trap, Mapping):
            trap_txt = str(
                (raw_trap.get("trap_en") or raw_trap.get("trap_zh") or "")
                if is_en
                else (raw_trap.get("trap_zh") or "")
            ).strip()
            ce_txt = str(
                (raw_trap.get("counterexample_en") or raw_trap.get("counterexample_zh") or "")
                if is_en
                else (raw_trap.get("counterexample_zh") or "")
            ).strip()
            if is_en and _CJK_RE.search(trap_txt):
                trap_txt = ""
            if is_en and _CJK_RE.search(ce_txt):
                ce_txt = ""
            if trap_txt:
                top_trap = FormulaAnatomyTopTrap(
                    misconception_code=str(raw_trap.get("misconception_code") or "").strip(),
                    trap_zh=trap_txt,
                    counterexample_zh=ce_txt,
                )
        elif isinstance(raw_trap, str) and raw_trap.strip():
            s_trap = raw_trap.strip()
            if not (is_en and _CJK_RE.search(s_trap)):
                top_trap = FormulaAnatomyTopTrap(trap_zh=s_trap)

        if is_en:
            raw_title = str(data.get("title_en") or "").strip()
            if not raw_title:
                cand_dt = str(data.get("title_zh") or "").strip()
                if cand_dt and not _CJK_RE.search(cand_dt):
                    raw_title = cand_dt
            resolved_title = (
                raw_title
                or (title_zh if not _CJK_RE.search(title_zh) else "")
                or "Core Formula Anatomy"
            )
            intuition = str(
                data.get("intuition_one_liner_en") or data.get("intuition_one_liner_zh") or ""
            ).strip()
            prob_solves = str(
                data.get("problem_it_solves_en") or data.get("problem_it_solves_zh") or ""
            ).strip()
            bridge = str(
                data.get("prev_next_bridge_en") or data.get("prev_next_bridge_zh") or ""
            ).strip()
            if _CJK_RE.search(intuition):
                intuition = ""
            if _CJK_RE.search(prob_solves):
                prob_solves = ""
            if _CJK_RE.search(bridge):
                bridge = ""
        else:
            resolved_title = str(data.get("title_zh") or title_zh or "核心公式解剖").strip()
            intuition = str(data.get("intuition_one_liner_zh") or "").strip()
            prob_solves = str(data.get("problem_it_solves_zh") or "").strip()
            bridge = str(data.get("prev_next_bridge_zh") or "").strip()

        return FormulaAnatomyCardSpec(
            title_zh=resolved_title,
            intuition_one_liner_zh=intuition,
            problem_it_solves_zh=prob_solves,
            hero_formula_latex=_strip_outer_math(data.get("hero_formula_latex") or ""),
            symbol_breakdowns=breakdowns,
            top_trap=top_trap,
            prev_next_bridge_zh=bridge,
        )

    @staticmethod
    def _assign_levels(
        nodes: list[CausalNodeItem], edges: list[CausalEdgeItem]
    ) -> list[CausalNodeItem]:
        if not nodes:
            return nodes
        indeg: dict[str, int] = {n.id: 0 for n in nodes}
        adj: dict[str, list[str]] = {n.id: [] for n in nodes}
        for e in edges:
            if e.from_id in adj and e.to in indeg and e.from_id != e.to:
                adj[e.from_id].append(e.to)
                indeg[e.to] += 1
        q = deque([nid for nid, deg in indeg.items() if deg == 0])
        levels: dict[str, int] = {nid: 0 for nid in q}
        visited: set[str] = set()
        while q:
            cur = q.popleft()
            if cur in visited:
                continue
            visited.add(cur)
            cur_lv = levels.get(cur, 0)
            for nxt in adj.get(cur, ()):
                levels[nxt] = max(levels.get(nxt, 0), cur_lv + 1)
                indeg[nxt] -= 1
                if indeg[nxt] <= 0:
                    q.append(nxt)
        max_lv = max(levels.values(), default=0)
        for n in nodes:
            n.level = levels.get(n.id, n.level)
            if len(nodes) > 1 and n.level == 0:
                n.role = "dependent"
            elif len(nodes) > 1 and max_lv > 0 and n.level == max_lv:
                n.role = "independent"
        return nodes

    @classmethod
    def _normalize_causal_tree(
        cls,
        data: Any,
        title_zh: str,
        raw_chart: Mapping[str, Any],
        *,
        lang: str = "zh",
    ) -> NormalizedMicroChartSpec:
        is_en = lang == "en"
        if not isinstance(data, Mapping):
            return _fallback_contrast(title_zh, data, lang=lang)
        nodes: list[CausalNodeItem] = []
        edges: list[CausalEdgeItem] = []
        node_ids: set[str] = set()

        def _add_node(
            nid: str,
            label: str,
            *,
            symbol: str = "",
            role: Literal["dependent", "intermediate", "independent", "condition"] = "intermediate",
            level: int = 0,
        ) -> str:
            clean_id = str(nid).strip() or f"n{len(nodes) + 1}"
            if clean_id not in node_ids:
                node_ids.add(clean_id)
                clean_lbl = str(label or clean_id).strip()
                nodes.append(
                    CausalNodeItem(
                        id=clean_id,
                        symbol_latex=_strip_outer_math(symbol or clean_lbl),
                        label_zh=clean_lbl,
                        role=role,
                        level=max(0, int(level)),
                    )
                )
            return clean_id

        def _add_edge(src: str, dst: str, label: str = "", tone: AnatomyTone = "info") -> None:
            if src and dst and src != dst:
                edges.append(
                    CausalEdgeItem.model_validate(
                        {
                            "from": src,
                            "to": dst,
                            "edge_label_zh": str(label or "").strip(),
                            "path_group": dst,
                            "tone": tone,
                        }
                    )
                )

        # Case 1: {nodes, edges} or {nodes, links} or {nodes} with inline children
        if isinstance(data.get("nodes"), list) and "root" not in data:
            raw_nodes = data.get("nodes") or []
            raw_edges = data.get("edges") or data.get("links") or []
            for idx, rn in enumerate(raw_nodes):
                if isinstance(rn, Mapping):
                    nid = str(rn.get("id") or f"n{idx + 1}").strip()
                    lbl = str(
                        (rn.get("label_en") if is_en else None)
                        or rn.get("label")
                        or rn.get("node")
                        or rn.get("name")
                        or rn.get("title")
                        or (None if is_en else rn.get("label_zh"))
                        or rn.get("value")
                        or nid
                    ).strip()
                    sym = str(rn.get("symbol_latex") or rn.get("symbol") or lbl).strip()
                    raw_role = str(rn.get("role") or "intermediate")
                    role = (
                        raw_role
                        if raw_role in {"dependent", "intermediate", "independent", "condition"}
                        else "intermediate"
                    )
                    _add_node(nid, lbl, symbol=sym, role=role, level=int(rn.get("level") or 0))
                else:
                    _add_node(f"n{idx + 1}", str(rn))
            for re_item in raw_edges if isinstance(raw_edges, list) else ():
                if isinstance(re_item, Mapping):
                    src = str(
                        re_item.get("from") or re_item.get("source") or re_item.get("从") or ""
                    ).strip()
                    dst = str(re_item.get("to") or re_item.get("target") or "").strip()
                    if src and dst:
                        _add_node(src, src)
                        _add_node(dst, dst)
                        elbl = str(
                            (re_item.get("edge_label_en") if is_en else None)
                            or re_item.get("label")
                            or (None if is_en else re_item.get("edge_label_zh"))
                            or ""
                        ).strip()
                        edges.append(
                            CausalEdgeItem.model_validate(
                                {
                                    "from": src,
                                    "to": dst,
                                    "edge_latex": _strip_outer_math(
                                        re_item.get("edge_latex") or ""
                                    ),
                                    "edge_label_zh": elbl,
                                    "path_group": str(re_item.get("path_group") or dst),
                                    "tone": _norm_tone(re_item.get("tone"), "info"),
                                }
                            )
                        )
            # Inline children[] or parent references inside nodes[]
            if not edges:
                for idx, rn in enumerate(raw_nodes):
                    if isinstance(rn, Mapping) and isinstance(rn.get("children"), list):
                        src = str(rn.get("id") or f"n{idx + 1}").strip()
                        for ch in rn["children"]:
                            if isinstance(ch, Mapping):
                                cid = str(ch.get("id") or f"{src}_{len(nodes) + 1}")
                                _add_node(
                                    cid,
                                    str(
                                        ch.get("label")
                                        or ch.get("node")
                                        or ch.get("name")
                                        or ch.get("title")
                                        or (None if is_en else ch.get("label_zh"))
                                        or ch.get("value")
                                        or cid
                                    ),
                                )
                                _add_edge(src, cid)
                            else:
                                cid = str(ch).strip()
                                if cid:
                                    _add_node(cid, cid)
                                    _add_edge(src, cid)
            if not edges:
                for idx, rn in enumerate(raw_nodes):
                    if isinstance(rn, Mapping):
                        nid = str(rn.get("id") or f"n{idx + 1}").strip()
                        pid = str(rn.get("parent") or "").strip()
                        if pid and pid != nid:
                            _add_node(pid, pid)
                            _add_edge(pid, nid)

        # Case 2: {root, children} or {root: {label, children}} or {root, root2}
        elif "root" in data and ("children" in data or isinstance(data.get("root"), Mapping)):
            counter = 0

            def _walk_tree(node_obj: Any, parent_id: str | None, depth: int) -> None:
                nonlocal counter
                counter += 1
                if isinstance(node_obj, Mapping):
                    lbl = str(
                        (node_obj.get("label_en") if is_en else None)
                        or node_obj.get("label")
                        or node_obj.get("node")
                        or node_obj.get("name")
                        or node_obj.get("title")
                        or (None if is_en else node_obj.get("label_zh"))
                        or node_obj.get("text")
                        or node_obj.get("value")
                        or node_obj.get("root")
                        or (f"Node {counter}" if is_en else f"节点 {counter}")
                    ).strip()
                    nid = str(node_obj.get("id") or f"t{counter}")
                    cur_id = _add_node(nid, lbl, level=depth)
                    if parent_id:
                        elbl = str(
                            (node_obj.get("edge_label_en") if is_en else None)
                            or node_obj.get("edge_label_zh")
                            or ""
                        )
                        _add_edge(parent_id, cur_id, elbl)
                    for ch in node_obj.get("children") or ():
                        _walk_tree(ch, cur_id, depth + 1)
                else:
                    lbl = str(node_obj).strip()
                    if lbl:
                        cur_id = _add_node(f"t{counter}", lbl, level=depth)
                        if parent_id:
                            _add_edge(parent_id, cur_id)

            root_val = data.get("root")
            if isinstance(root_val, Mapping):
                _walk_tree(root_val, None, 0)
            else:
                r_id = _add_node("root", str(root_val or title_zh), role="dependent", level=0)
                for ch in data.get("children") or ():
                    _walk_tree(ch, r_id, 1)
            if "root2" in data:
                r2 = data.get("root2")
                if isinstance(r2, Mapping):
                    _walk_tree(r2, None, 0)
                elif r2:
                    _add_node("root2", str(r2), role="dependent", level=0)

        # Case 3: {root, branches}
        elif "root" in data and isinstance(data.get("branches"), list):
            r_id = _add_node("root", str(data["root"]), role="dependent", level=0)
            for bi, br in enumerate(data["branches"], start=1):
                if isinstance(br, Mapping):
                    cond_lbl = str(br.get("condition") or "").strip()
                    prod_lbl = str(
                        br.get("product") or br.get("result") or br.get("effect") or ""
                    ).strip()
                    if (
                        cond_lbl
                        and prod_lbl
                        and not (
                            br.get("branch")
                            or br.get("label")
                            or br.get("node")
                            or br.get("name")
                            or br.get("title")
                        )
                    ):
                        b_id = _add_node(f"b{bi}", prod_lbl, role="independent", level=1)
                        _add_edge(r_id, b_id, cond_lbl)
                        continue
                    b_lbl = str(
                        br.get("branch")
                        or br.get("label")
                        or br.get("node")
                        or br.get("name")
                        or br.get("title")
                        or (None if is_en else br.get("label_zh"))
                        or cond_lbl
                        or prod_lbl
                        or (f"Branch {bi}" if is_en else f"分支{bi}")
                    ).strip()
                    b_id = _add_node(f"b{bi}", b_lbl, level=1)
                    _add_edge(r_id, b_id)
                    for si, sub in enumerate(
                        br.get("subbranches") or br.get("children") or (), start=1
                    ):
                        s_lbl = str(
                            (
                                sub.get("label")
                                or sub.get("node")
                                or sub.get("name")
                                or sub.get("title")
                                or (None if is_en else sub.get("label_zh"))
                                or sub.get("value")
                                or ""
                            )
                            if isinstance(sub, Mapping)
                            else sub
                        ).strip()
                        if s_lbl:
                            s_id = _add_node(f"b{bi}_s{si}", s_lbl, role="independent", level=2)
                            _add_edge(b_id, s_id)
                elif br:
                    b_id = _add_node(f"b{bi}", str(br), role="independent", level=1)
                    _add_edge(r_id, b_id)

        # Case 4: {root, nodes} (condition / outcome / subnodes)
        elif "root" in data and isinstance(data.get("nodes"), list):
            r_id = _add_node("root", str(data["root"]), role="dependent", level=0)
            for ni, item in enumerate(data["nodes"], start=1):
                if isinstance(item, Mapping):
                    cond = str(item.get("condition") or "").strip()
                    out = str(
                        item.get("outcome")
                        or item.get("label")
                        or item.get("name")
                        or (f"Branch {ni}" if is_en else f"分支{ni}")
                    ).strip()
                    n_id = _add_node(f"c{ni}", out, level=1)
                    _add_edge(r_id, n_id, label=cond)
                    for si, sub in enumerate(item.get("subnodes") or (), start=1):
                        if isinstance(sub, Mapping):
                            s_cond = str(sub.get("condition") or "").strip()
                            s_out = str(sub.get("outcome") or sub.get("label") or "").strip()
                            if s_out:
                                s_id = _add_node(f"c{ni}_s{si}", s_out, role="independent", level=2)
                                _add_edge(n_id, s_id, label=s_cond)
                elif item:
                    n_id = _add_node(f"c{ni}", str(item), role="independent", level=1)
                    _add_edge(r_id, n_id)

        # Case 5: {root, dependencies} or {root, causes, effects?} or {steps}
        elif "root" in data and ("dependencies" in data or "causes" in data):
            r_id = _add_node("root", str(data["root"]), role="dependent", level=0)
            for idx, dep in enumerate(
                data.get("dependencies") or data.get("causes") or (), start=1
            ):
                d_lbl = _stringify_value(dep, lang=lang)
                if d_lbl:
                    d_id = _add_node(f"d{idx}", d_lbl, level=1)
                    _add_edge(r_id, d_id, label="Premise" if is_en else "前提")
            for idx, eff in enumerate(data.get("effects") or (), start=1):
                e_lbl = _stringify_value(eff, lang=lang)
                if e_lbl:
                    e_id = _add_node(f"e{idx}", e_lbl, role="independent", level=2)
                    _add_edge(r_id, e_id, label="Outcome" if is_en else "结果")

        elif isinstance(data.get("steps"), list):
            prev_id: str | None = None
            for idx, st in enumerate(data["steps"], start=1):
                s_lbl = _stringify_value(st, lang=lang)
                if s_lbl:
                    cur_id = _add_node(f"s{idx}", s_lbl, level=idx - 1)
                    if prev_id:
                        _add_edge(prev_id, cur_id)
                    prev_id = cur_id

        if not nodes:
            return _fallback_contrast(title_zh, data, lang=lang)

        cls._assign_levels(nodes, edges)
        sub_txt = str(
            (raw_chart.get("subtitle_en") if is_en else None) or raw_chart.get("subtitle_zh") or ""
        ).strip()
        if is_en and _CJK_RE.search(sub_txt):
            sub_txt = ""
        return CausalDependencyTreeSpec(
            title_zh=title_zh,
            subtitle_zh=sub_txt,
            orientation="top_down",
            nodes=nodes,
            edges=edges,
            chain_rule_summary_latex=_strip_outer_math(data.get("chain_rule_summary_latex") or ""),
        )

    @staticmethod
    def _normalize_contrast_pair(
        data: Any,
        title_zh: str,
        *,
        lang: str = "zh",
    ) -> ContrastPairCardSpec:
        is_en = lang == "en"
        colon = ": " if is_en else "："
        if not isinstance(data, Mapping):
            return _fallback_contrast(title_zh, data, lang=lang)

        # Canonical {left, right}
        if isinstance(data.get("left"), Mapping) and isinstance(data.get("right"), Mapping):
            l_raw = data["left"]
            r_raw = data["right"]
            l_payload = l_raw.get("bullets")
            if l_payload is None:
                l_payload = {
                    k: v
                    for k, v in l_raw.items()
                    if str(k).lower()
                    not in (_DROP_METADATA_KEYS | {"heading", "heading_en", "formula_latex"})
                }
            r_payload = r_raw.get("bullets")
            if r_payload is None:
                r_payload = {
                    k: v
                    for k, v in r_raw.items()
                    if str(k).lower()
                    not in (_DROP_METADATA_KEYS | {"heading", "heading_en", "formula_latex"})
                }
            return ContrastPairCardSpec(
                title_zh=title_zh,
                left=ContrastSideSpec(
                    heading=str(
                        (l_raw.get("heading_en") if is_en else None)
                        or l_raw.get("heading")
                        or ("Positive / Left" if is_en else "正例 / 左侧")
                    ),
                    tone=_norm_tone(l_raw.get("tone"), "ok"),
                    bullets=_dict_to_bullets(l_payload, lang=lang),
                    formula_latex=_strip_outer_math(l_raw.get("formula_latex") or ""),
                ),
                right=ContrastSideSpec(
                    heading=str(
                        (r_raw.get("heading_en") if is_en else None)
                        or r_raw.get("heading")
                        or ("Counterexample / Right" if is_en else "反例 / 右侧")
                    ),
                    tone=_norm_tone(r_raw.get("tone"), "risk"),
                    bullets=_dict_to_bullets(r_payload, lang=lang),
                    formula_latex=_strip_outer_math(r_raw.get("formula_latex") or ""),
                ),
            )

        # {pairs: [...]} or {contrast_pairs: [...]}
        pairs_list = data.get("pairs") or data.get("contrast_pairs")
        if isinstance(pairs_list, list) and pairs_list:
            left_bullets: list[str] = []
            right_bullets: list[str] = []
            left_head = "Concept A" if is_en else "概念 A"
            right_head = "Concept B" if is_en else "概念 B"
            for idx, p in enumerate(pairs_list):
                if not isinstance(p, Mapping):
                    continue
                if "left" in p and "right" in p:
                    l_side = _stringify_value(p.get("left"), lang=lang)
                    r_side = _stringify_value(p.get("right"), lang=lang)
                    if l_side:
                        left_bullets.append(l_side)
                    if r_side:
                        right_bullets.append(r_side)
                    continue
                la = str(
                    (p.get("label_a_en") if is_en else None)
                    or p.get("label_a")
                    or p.get("a_title")
                    or (None if is_en else p.get("label_a_zh"))
                    or ""
                ).strip()
                lb = str(
                    (p.get("label_b_en") if is_en else None)
                    or p.get("label_b")
                    or p.get("b_title")
                    or (None if is_en else p.get("label_b_zh"))
                    or ""
                ).strip()
                da = _stringify_value(
                    (p.get("description_a_en") if is_en else None)
                    or p.get("description_a")
                    or p.get("a")
                    or (None if is_en else p.get("description_a_zh"))
                    or "",
                    lang=lang,
                )
                db = _stringify_value(
                    (p.get("description_b_en") if is_en else None)
                    or p.get("description_b")
                    or p.get("b")
                    or (None if is_en else p.get("description_b_zh"))
                    or "",
                    lang=lang,
                )
                if idx == 0 and len(pairs_list) == 1:
                    if la:
                        left_head = la
                    if lb:
                        right_head = lb
                left_bullets.append(
                    f"{la}{colon}{da}"
                    if (la and da and len(pairs_list) > 1)
                    else (da or la or _stringify_value(p, lang=lang))
                )
                right_bullets.append(
                    f"{lb}{colon}{db}"
                    if (lb and db and len(pairs_list) > 1)
                    else (db or lb or _stringify_value(p, lang=lang))
                )
            return ContrastPairCardSpec(
                title_zh=title_zh,
                left=ContrastSideSpec(
                    heading=left_head, tone="info", bullets=[b for b in left_bullets if b] or ["—"]
                ),
                right=ContrastSideSpec(
                    heading=right_head, tone="ok", bullets=[b for b in right_bullets if b] or ["—"]
                ),
            )

        # {items: [...]} or {pair: [...]}
        seq = data.get("items") or data.get("pair")
        if isinstance(seq, list) and seq:
            if len(seq) >= 2:
                first, second = seq[0], seq[1]
                def_a = "Compare A" if is_en else "对照 A"
                def_b = "Compare B" if is_en else "对照 B"
                h1 = (
                    str(first.get("name") or first.get("label") or def_a)
                    if isinstance(first, Mapping)
                    else def_a
                )
                h2 = (
                    str(second.get("name") or second.get("label") or def_b)
                    if isinstance(second, Mapping)
                    else def_b
                )
                b1 = _dict_to_bullets(
                    first.get("description")
                    if isinstance(first, Mapping) and first.get("description")
                    else first,
                    lang=lang,
                )
                b2 = _dict_to_bullets(
                    second.get("description")
                    if isinstance(second, Mapping) and second.get("description")
                    else second,
                    lang=lang,
                )
                if len(seq) > 2:
                    mid = (len(seq) + 1) // 2
                    b1 = [_stringify_value(x, lang=lang) for x in seq[:mid]]
                    b2 = [_stringify_value(x, lang=lang) for x in seq[mid:]]
                    h1, h2 = ("Group A", "Group B") if is_en else ("要点组 A", "要点组 B")
                return ContrastPairCardSpec(
                    title_zh=title_zh,
                    left=ContrastSideSpec(heading=h1, tone="info", bullets=b1),
                    right=ContrastSideSpec(heading=h2, tone="ok", bullets=b2),
                )

        # Arbitrary 2-key dict
        keys = [k for k in data.keys() if str(k).strip().lower() not in _DROP_METADATA_KEYS]
        if len(keys) == 2:
            k1, k2 = (
                _translate_meta_key(keys[0], lang=lang),
                _translate_meta_key(keys[1], lang=lang),
            )
            return ContrastPairCardSpec(
                title_zh=title_zh,
                left=ContrastSideSpec(
                    heading=k1, tone="info", bullets=_dict_to_bullets(data[keys[0]], lang=lang)
                ),
                right=ContrastSideSpec(
                    heading=k2, tone="ok", bullets=_dict_to_bullets(data[keys[1]], lang=lang)
                ),
            )

        # Single-key list dict (e.g. {"对比": [...]})
        if len(keys) == 1 and isinstance(data[keys[0]], list):
            arr = data[keys[0]]
            mid = max(1, len(arr) // 2)
            hk = _translate_meta_key(keys[0], lang=lang)
            return ContrastPairCardSpec(
                title_zh=title_zh,
                left=ContrastSideSpec(
                    heading=f"{hk} (Part 1)" if is_en else f"{hk}（前组）",
                    tone="info",
                    bullets=[_stringify_value(x, lang=lang) for x in arr[:mid]] or ["—"],
                ),
                right=ContrastSideSpec(
                    heading=f"{hk} (Part 2)" if is_en else f"{hk}（后组）",
                    tone="ok",
                    bullets=[_stringify_value(x, lang=lang) for x in arr[mid:]] or ["—"],
                ),
            )

        return _fallback_contrast(title_zh, data, lang=lang)

    @staticmethod
    def _normalize_kpi_bar(
        data: Any,
        title_zh: str,
        raw_chart: Mapping[str, Any],
        *,
        lang: str = "zh",
    ) -> NormalizedMicroChartSpec:
        is_en = lang == "en"
        item_pfx = "Item " if is_en else "项"
        sub_txt = str(
            (raw_chart.get("subtitle_en") if is_en else None) or raw_chart.get("subtitle_zh") or ""
        )
        if is_en and _CJK_RE.search(sub_txt):
            sub_txt = ""
        if not isinstance(data, Mapping):
            return _fallback_contrast(title_zh, data, lang=lang)

        # Canonical {bars: [...]}
        if isinstance(data.get("bars"), list):
            bars: list[KpiBarItem] = []
            for idx, b in enumerate(data["bars"]):
                if isinstance(b, Mapping):
                    val = _to_float(b.get("value"))
                    bars.append(
                        KpiBarItem(
                            label=str(b.get("label") or f"{item_pfx}{idx + 1}"),
                            value=val if val is not None else 0.0,
                            highlight=bool(b.get("highlight")),
                            note=str(b.get("note") or ""),
                        )
                    )
            if bars:
                return KpiComparisonBarSpec(
                    title_zh=title_zh,
                    subtitle_zh=sub_txt,
                    unit=str(data.get("unit") or ""),
                    bars=bars,
                    labels=[b.label for b in bars],
                )

        # Chart.js {labels, datasets}
        if isinstance(data.get("labels"), list) and isinstance(data.get("datasets"), list):
            labels = [str(x) for x in data["labels"]]
            series: list[KpiSeriesItem] = []
            first_vals: list[float] = []
            for ds_idx, ds in enumerate(data["datasets"]):
                if not isinstance(ds, Mapping):
                    continue
                ds_name = str(
                    ds.get("label")
                    or ds.get("name")
                    or (f"Series {ds_idx + 1}" if is_en else f"系列 {ds_idx + 1}")
                )
                raw_vals = ds.get("data") or ds.get("values") or []
                vals = (
                    [(_to_float(v) or 0.0) for v in raw_vals] if isinstance(raw_vals, list) else []
                )
                series.append(KpiSeriesItem(name=ds_name, values=vals))
                if ds_idx == 0:
                    first_vals = vals
            bars = [
                KpiBarItem(
                    label=labels[i] if i < len(labels) else f"{item_pfx}{i + 1}",
                    value=first_vals[i] if i < len(first_vals) else 0.0,
                    highlight=(i == 0),
                )
                for i in range(max(len(labels), len(first_vals)))
            ]
            if bars:
                return KpiComparisonBarSpec(
                    title_zh=title_zh,
                    subtitle_zh=sub_txt,
                    bars=bars,
                    labels=labels,
                    series=series,
                )

        # Paired array forms: {labels, values}, {periods, percentages}, {x_axis, y_axis}, {steps, progress}, etc.
        label_keys = (
            "labels",
            "periods",
            "x_axis",
            "steps",
            "elements",
            "methods",
            "groups",
            "concentrations",
            "layers",
        )
        val_keys = (
            "values",
            "percentages",
            "y_axis",
            "progress",
            "scores",
            "pH_values",
            "means",
            "weights",
        )
        lbl_arr = next((data[k] for k in label_keys if isinstance(data.get(k), list)), None)
        val_arr = next((data[k] for k in val_keys if isinstance(data.get(k), list)), None)
        if lbl_arr is not None and val_arr is not None:
            parsed_vals = [_to_float(v) for v in val_arr]
            if any(v is not None for v in parsed_vals):
                bars = [
                    KpiBarItem(
                        label=str(lbl_arr[i]) if i < len(lbl_arr) else f"{item_pfx}{i + 1}",
                        value=parsed_vals[i]
                        if (i < len(parsed_vals) and parsed_vals[i] is not None)
                        else 0.0,
                    )
                    for i in range(max(len(lbl_arr), len(parsed_vals)))
                ]
                return KpiComparisonBarSpec(
                    title_zh=title_zh, bars=bars, labels=[b.label for b in bars]
                )

        # Multi-array numeric dict (e.g., {periods, chromosome_counts, chromatid_counts, dna_counts} or {labels, crystal, non_crystal})
        list_keys = [k for k, v in data.items() if isinstance(v, list) and v]
        numeric_series_keys = [
            k for k in list_keys if all(_to_float(x) is not None for x in data[k])
        ]
        str_label_keys = [k for k in list_keys if k not in numeric_series_keys]
        if numeric_series_keys:
            stage_pfx = "Stage " if is_en else "阶段 "
            labels = (
                [str(x) for x in data[str_label_keys[0]]]
                if str_label_keys
                else [f"{stage_pfx}{i + 1}" for i in range(len(data[numeric_series_keys[0]]))]
            )
            series = [
                KpiSeriesItem(
                    name=_translate_meta_key(sk, lang=lang),
                    values=[(_to_float(v) or 0.0) for v in data[sk]],
                )
                for sk in numeric_series_keys
            ]
            first_vals = series[0].values
            bars = [
                KpiBarItem(
                    label=labels[i] if i < len(labels) else f"{item_pfx}{i + 1}",
                    value=first_vals[i] if i < len(first_vals) else 0.0,
                )
                for i in range(max(len(labels), len(first_vals)))
            ]
            return KpiComparisonBarSpec(title_zh=title_zh, bars=bars, labels=labels, series=series)

        # {items: [...]} / {groups: [...]} with numeric values
        seq = data.get("items") or data.get("groups")
        if isinstance(seq, list) and seq:
            bars = []
            for idx, item in enumerate(seq):
                if isinstance(item, Mapping):
                    num = next(
                        (
                            _to_float(item[k])
                            for k in ("value", "score", "count", "pct")
                            if _to_float(item.get(k)) is not None
                        ),
                        None,
                    )
                    if num is not None:
                        bars.append(
                            KpiBarItem(
                                label=str(
                                    item.get("label") or item.get("name") or f"{item_pfx}{idx + 1}"
                                ),
                                value=num,
                            )
                        )
            if bars:
                return KpiComparisonBarSpec(
                    title_zh=title_zh, bars=bars, labels=[b.label for b in bars]
                )

        return _fallback_contrast(title_zh, data, lang=lang)

    @staticmethod
    def _normalize_function_micro(
        data: Any,
        title_zh: str,
        raw_chart: Mapping[str, Any],
        *,
        lang: str = "zh",
    ) -> NormalizedMicroChartSpec:
        is_en = lang == "en"
        semi = "; " if is_en else "；"
        if not isinstance(data, Mapping):
            return _fallback_contrast(title_zh, data, lang=lang)

        def _parse_pts(raw_pts: Any) -> list[list[float]]:
            pts: list[list[float]] = []
            if not isinstance(raw_pts, list):
                return pts
            for pt in raw_pts:
                if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                    xv, yv = _to_float(pt[0]), _to_float(pt[1])
                    if xv is not None and yv is not None:
                        pts.append([xv, yv])
                elif isinstance(pt, Mapping):
                    xv = _to_float(pt.get("x"))
                    yv = _to_float(pt.get("y"))
                    if xv is not None and yv is not None:
                        pts.append([xv, yv])
            return pts

        def _bounds(curves: list[FunctionCurveItem]) -> tuple[list[float], list[float]]:
            xs = [p[0] for c in curves for p in c.points]
            ys = [p[1] for c in curves for p in c.points]
            if not xs or not ys:
                return ([0.0, 1.0], [0.0, 1.0])
            xmin, xmax = min(xs), max(xs)
            ymin, ymax = min(ys), max(ys)
            if xmin == xmax:
                xmin -= 1.0
                xmax += 1.0
            if ymin == ymax:
                ymin -= 1.0
                ymax += 1.0
            return ([xmin, xmax], [ymin, ymax])

        x_lbl = str(
            data.get("x_label")
            or (
                data.get("x_axis")[0]
                if isinstance(data.get("x_axis"), list) and data.get("x_axis")
                else data.get("x_axis") or ""
            )
        )
        y_lbl = str(
            data.get("y_label")
            or (
                data.get("y_axis")[0]
                if isinstance(data.get("y_axis"), list) and data.get("y_axis")
                else data.get("y_axis") or ""
            )
        )

        # Canonical curves[]
        if isinstance(data.get("curves"), list) and data["curves"]:
            curves: list[FunctionCurveItem] = []
            for idx, rc in enumerate(data["curves"]):
                if isinstance(rc, Mapping):
                    pts = _parse_pts(rc.get("points") or rc.get("data"))
                    if pts:
                        curves.append(
                            FunctionCurveItem(
                                id=str(rc.get("id") or f"c{idx + 1}"),
                                label=str(
                                    rc.get("label")
                                    or (f"Curve {idx + 1}" if is_en else f"曲线 {idx + 1}")
                                ),
                                points=pts,
                                tone=_norm_tone(rc.get("tone"), "focal"),
                            )
                        )
            if curves:
                xr, yr = _bounds(curves)
                raw_xr = data.get("x_range")
                raw_yr = data.get("y_range")
                if isinstance(raw_xr, list) and len(raw_xr) == 2:
                    x0, x1 = _to_float(raw_xr[0]), _to_float(raw_xr[1])
                    if x0 is not None and x1 is not None:
                        xr = [x0, x1]
                if isinstance(raw_yr, list) and len(raw_yr) == 2:
                    y0, y1 = _to_float(raw_yr[0]), _to_float(raw_yr[1])
                    if y0 is not None and y1 is not None:
                        yr = [y0, y1]
                return FunctionMicroElementSpec(
                    title_zh=title_zh,
                    x_range=xr,
                    y_range=yr,
                    curves=curves,
                    x_label=x_lbl,
                    y_label=y_lbl,
                )

        # Multi-curve dict keys (e.g. j_curve / s_curve)
        named_curves: list[FunctionCurveItem] = []
        for k, v in data.items():
            if isinstance(v, Mapping) and isinstance(v.get("points"), list):
                pts = _parse_pts(v["points"])
                if pts:
                    named_curves.append(
                        FunctionCurveItem(
                            id=str(k),
                            label=str(v.get("label") or k),
                            points=pts,
                            tone="focal" if not named_curves else "info",
                        )
                    )
        if named_curves:
            xr, yr = _bounds(named_curves)
            return FunctionMicroElementSpec(
                title_zh=title_zh,
                x_range=xr,
                y_range=yr,
                curves=named_curves,
                x_label=x_lbl,
                y_label=y_lbl,
            )

        # {points} or {data_points}
        raw_pts = data.get("points") or data.get("data_points")
        if isinstance(raw_pts, list):
            pts = _parse_pts(raw_pts)
            if pts:
                curve = FunctionCurveItem(id="c1", label=title_zh, points=pts, tone="focal")
                xr, yr = _bounds([curve])
                return FunctionMicroElementSpec(
                    title_zh=title_zh,
                    x_range=xr,
                    y_range=yr,
                    curves=[curve],
                    x_label=x_lbl,
                    y_label=y_lbl,
                )

        # {x, y}, {x_values, y_values}, {x_axis, y_axis}, {labels, values}
        for xk, yk in (
            ("x", "y"),
            ("x_values", "y_values"),
            ("x_axis", "y_axis"),
            ("labels", "values"),
        ):
            if isinstance(data.get(xk), list) and isinstance(data.get(yk), list):
                xs_raw, ys_raw = data[xk], data[yk]
                pts: list[list[float]] = []
                for idx in range(min(len(xs_raw), len(ys_raw))):
                    xv = _to_float(xs_raw[idx])
                    yv = _to_float(ys_raw[idx])
                    if xv is None and yv is not None:
                        xv = float(idx + 1)
                    if xv is not None and yv is not None:
                        pts.append([xv, yv])
                if pts:
                    curve = FunctionCurveItem(id="c1", label=title_zh, points=pts, tone="focal")
                    xr, yr = _bounds([curve])
                    return FunctionMicroElementSpec(
                        title_zh=title_zh,
                        x_range=xr,
                        y_range=yr,
                        curves=[curve],
                        x_label=x_lbl,
                        y_label=y_lbl,
                    )

        # {elements: [...]}, {steps: [...]}, {functions: [...]}, {methods: [...]}, {segments: [...]}
        seq = (
            data.get("elements")
            or data.get("steps")
            or data.get("functions")
            or data.get("methods")
            or data.get("segments")
        )
        if isinstance(seq, list) and seq:
            curves_from_elems: list[FunctionCurveItem] = []
            steps_out: list[FunctionProcessStepItem] = []
            for idx, item in enumerate(seq, start=1):
                if isinstance(item, Mapping):
                    pts = _parse_pts(item.get("data") or item.get("points"))
                    if pts:
                        curves_from_elems.append(
                            FunctionCurveItem(
                                id=f"c{idx}",
                                label=str(
                                    item.get("label")
                                    or item.get("name")
                                    or (f"Curve {idx}" if is_en else f"曲线 {idx}")
                                ),
                                points=pts,
                                tone="focal" if idx == 1 else "info",
                            )
                        )
                    lbl_order = (
                        (
                            "label_en",
                            "label",
                            "name_en",
                            "name",
                            "title_en",
                            "title",
                            "step",
                            "label_zh",
                            "name_zh",
                            "title_zh",
                        )
                        if is_en
                        else (
                            "label_zh",
                            "label_z_",
                            "label_z-",
                            "label",
                            "name_zh",
                            "name",
                            "title_zh",
                            "title",
                            "step",
                        )
                    )
                    lbl = str(
                        next((item.get(lk) for lk in lbl_order if item.get(lk)), None)
                        or (f"Step {idx}" if is_en else f"步骤 {idx}")
                    ).strip()
                    desc = ""
                    desc_keys = (
                        "description_en" if is_en else "description_zh",
                        "description",
                        "description_zh",
                        "detail",
                        "meaning",
                        "formula_latex",
                        "expression_latex",
                        "function_latex",
                        "value_latex",
                        "formula",
                        "expression",
                        "equation",
                        "value_en" if is_en else "value_zh",
                        "value",
                        "value_zh",
                    )
                    for dk in desc_keys:
                        raw_dv = item.get(dk)
                        if raw_dv is not None and str(raw_dv).strip():
                            desc = _wrap_if_formula_field(dk, _stringify_value(raw_dv, lang=lang))
                            break
                    consumed = {
                        "label_en",
                        "label_zh",
                        "label_z_",
                        "label_z-",
                        "label",
                        "name_en",
                        "name_zh",
                        "name",
                        "title_en",
                        "title_zh",
                        "title",
                        "step",
                        "description_en",
                        "description_zh",
                        "description",
                        "detail",
                        "meaning",
                        "formula_latex",
                        "expression_latex",
                        "function_latex",
                        "value_latex",
                        "formula",
                        "expression",
                        "equation",
                        "value_en",
                        "value_zh",
                        "value",
                    }
                    extra = {
                        k: v
                        for k, v in item.items()
                        if k not in consumed and str(k).strip().lower() not in _DROP_METADATA_KEYS
                    }
                    extra_str = _stringify_value(extra, lang=lang) if extra else ""
                    if desc and extra_str:
                        desc = f"{desc}{semi}{extra_str}"
                    elif not desc:
                        desc = extra_str
                    steps_out.append(FunctionProcessStepItem(label=lbl, description=desc or lbl))
                else:
                    s = _stringify_value(item, lang=lang)
                    if s:
                        steps_out.append(
                            FunctionProcessStepItem(
                                label=f"Point {idx}" if is_en else f"要点 {idx}", description=s
                            )
                        )
            if curves_from_elems:
                xr, yr = _bounds(curves_from_elems)
                return FunctionMicroElementSpec(
                    title_zh=title_zh,
                    x_range=xr,
                    y_range=yr,
                    curves=curves_from_elems,
                    process_steps=steps_out,
                    x_label=x_lbl,
                    y_label=y_lbl,
                )
            if steps_out:
                return FunctionMicroElementSpec(
                    title_zh=title_zh,
                    x_range=[0.0, 1.0],
                    y_range=[0.0, 1.0],
                    curves=[],
                    process_steps=steps_out,
                    x_label=x_lbl,
                    y_label=y_lbl,
                )

        return _fallback_contrast(title_zh, data, lang=lang)

    @staticmethod
    def _normalize_vector_diagram(
        data: Any,
        title_zh: str,
        *,
        lang: str = "zh",
    ) -> NormalizedMicroChartSpec:
        if not isinstance(data, Mapping):
            return _fallback_contrast(title_zh, data, lang=lang)

        arrows: list[VectorArrowItem] = []

        def _rescale(
            raw_arrows: list[tuple[float, float, float, float, str, AnatomyTone, bool]],
        ) -> list[VectorArrowItem]:
            if not raw_arrows:
                return []
            xs = [v for a in raw_arrows for v in (a[0], a[2])]
            ys = [v for a in raw_arrows for v in (a[1], a[3])]
            xmin, xmax = min(xs), max(xs)
            ymin, ymax = min(ys), max(ys)
            # If already in canvas pixel coordinates (e.g. 0..320), keep as is; otherwise fit nicely into 320x220.
            if max(abs(xmin), abs(xmax), abs(ymin), abs(ymax)) <= 35.0:
                span = max(xmax - xmin, ymax - ymin, 1e-6)
                scale = 140.0 / span
                cx_src = (xmin + xmax) / 2.0
                cy_src = (ymin + ymax) / 2.0
                return [
                    VectorArrowItem(
                        x1=round(160.0 + (x1 - cx_src) * scale, 2),
                        y1=round(110.0 - (y1 - cy_src) * scale, 2),
                        x2=round(160.0 + (x2 - cx_src) * scale, 2),
                        y2=round(110.0 - (y2 - cy_src) * scale, 2),
                        label=lbl,
                        tone=tone,
                        dashed=dashed,
                    )
                    for x1, y1, x2, y2, lbl, tone, dashed in raw_arrows
                ]
            return [
                VectorArrowItem(x1=x1, y1=y1, x2=x2, y2=y2, label=lbl, tone=tone, dashed=dashed)
                for x1, y1, x2, y2, lbl, tone, dashed in raw_arrows
            ]

        if isinstance(data.get("vectors"), list):
            collected: list[tuple[float, float, float, float, str, AnatomyTone, bool]] = []
            for idx, v in enumerate(data["vectors"]):
                if not isinstance(v, Mapping):
                    continue
                tone = _norm_tone(v.get("tone"), "focal" if idx == 0 else "info")
                dashed = bool(v.get("dashed"))
                lbl = str(v.get("label") or v.get("name") or f"v{idx + 1}")
                if all(k in v for k in ("x1", "y1", "x2", "y2")):
                    x1, y1, x2, y2 = (
                        _to_float(v["x1"]),
                        _to_float(v["y1"]),
                        _to_float(v["x2"]),
                        _to_float(v["y2"]),
                    )
                    if None not in (x1, y1, x2, y2):
                        collected.append((x1, y1, x2, y2, lbl, tone, dashed))  # type: ignore[arg-type]
                        continue
                start = v.get("start") or v.get("from") or v.get("tail")
                end = v.get("end") or v.get("to") or v.get("head")
                if (
                    isinstance(start, (list, tuple))
                    and isinstance(end, (list, tuple))
                    and len(start) >= 2
                    and len(end) >= 2
                ):
                    x1, y1, x2, y2 = (
                        _to_float(start[0]),
                        _to_float(start[1]),
                        _to_float(end[0]),
                        _to_float(end[1]),
                    )
                    if None not in (x1, y1, x2, y2):
                        collected.append((x1, y1, x2, y2, lbl, tone, dashed))  # type: ignore[arg-type]
                        continue
                # {name, direction, length}
                length = _to_float(v.get("length") or v.get("magnitude")) or 60.0
                ang = _to_float(v.get("angle"))
                if ang is None:
                    d_str = str(v.get("direction") or "").lower()
                    ang = {"right": 0.0, "up": 90.0, "left": 180.0, "down": 270.0}.get(
                        d_str, idx * 45.0
                    )
                rad = math.radians(ang)
                collected.append(
                    (0.0, 0.0, length * math.cos(rad), length * math.sin(rad), lbl, tone, dashed)
                )
            arrows = _rescale(collected)

        elif isinstance(data.get("forces"), list):
            collected_f: list[tuple[float, float, float, float, str, AnatomyTone, bool]] = []
            for idx, f in enumerate(data["forces"]):
                if not isinstance(f, Mapping):
                    continue
                lbl = str(f.get("label") or f.get("name") or f"F{idx + 1}")
                mag = _to_float(f.get("magnitude") or f.get("length") or f.get("value")) or 50.0
                ang = _to_float(f.get("angle"))
                if ang is None:
                    d_str = str(f.get("direction") or "").lower()
                    ang = {"right": 0.0, "up": 90.0, "left": 180.0, "down": 270.0}.get(
                        d_str, idx * 45.0
                    )
                rad = math.radians(ang)
                collected_f.append(
                    (
                        0.0,
                        0.0,
                        mag * math.cos(rad),
                        mag * math.sin(rad),
                        lbl,
                        _norm_tone(f.get("tone"), "focal" if idx == 0 else "info"),
                        bool(f.get("dashed")),
                    )
                )
            arrows = _rescale(collected_f)

        if arrows:
            return VectorForceDiagramSpec(
                title_zh=title_zh, view_box=[320.0, 220.0], vectors=arrows
            )

        return _fallback_contrast(title_zh, data, lang=lang)

    @staticmethod
    def _normalize_matrix_grid(
        data: Any,
        title_zh: str,
        *,
        lang: str = "zh",
    ) -> NormalizedMicroChartSpec:
        is_en = lang == "en"
        col_pfx = "Col " if is_en else "列 "
        if not isinstance(data, Mapping):
            return _fallback_contrast(title_zh, data, lang=lang)

        # Canonical 2x2 numeric matrix
        raw_2x2 = data.get("matrix_2x2") or data.get("matrix")
        if (
            isinstance(raw_2x2, list)
            and len(raw_2x2) == 2
            and all(isinstance(r, list) and len(r) == 2 for r in raw_2x2)
        ):
            m_nums = [[_to_float(c) for c in r] for r in raw_2x2]
            if all(c is not None for r in m_nums for c in r):
                basis = data.get("basis_labels")
                b_labels = (
                    [str(basis[0]), str(basis[1])]
                    if isinstance(basis, list) and len(basis) >= 2
                    else ["e1", "e2"]
                )
                return MatrixGridTransformSpec(
                    title_zh=title_zh,
                    matrix_2x2=[
                        [float(m_nums[0][0]), float(m_nums[0][1])],
                        [float(m_nums[1][0]), float(m_nums[1][1])],
                    ],  # type: ignore[arg-type]
                    show_unit_square=bool(data.get("show_unit_square", True)),
                    basis_labels=b_labels,
                    det_caption=str(data.get("det_caption") or ""),
                )

        # Table mode: {columns, rows, cells?} or {rows: [{...}]}
        if isinstance(data.get("rows"), list):
            raw_cols = data.get("columns") or ()
            cols: list[str] = []
            for c in raw_cols:
                if isinstance(c, Mapping):
                    c_lbl = _stringify_value(
                        (c.get("name_en") or c.get("label_en") if is_en else None)
                        or c.get("label")
                        or c.get("name")
                        or (None if is_en else (c.get("name_zh") or c.get("label_zh")))
                        or c,
                        lang=lang,
                    )
                    if c_lbl:
                        cols.append(c_lbl)
                elif str(c).strip().lower() not in _DROP_METADATA_KEYS:
                    cols.append(_translate_meta_key(c, lang=lang))

            raw_cells = data.get("cells")
            if (
                isinstance(raw_cells, list)
                and raw_cells
                and all(isinstance(cell, Mapping) for cell in raw_cells)
            ):
                row_labels = [
                    _stringify_value(
                        (r.get("name_en") or r.get("label_en") if is_en else None)
                        or r.get("label")
                        or r.get("name")
                        or (None if is_en else (r.get("name_zh") or r.get("label_zh")))
                        or r,
                        lang=lang,
                    )
                    if isinstance(r, Mapping)
                    else _stringify_value(r, lang=lang)
                    for r in data["rows"]
                ]
                n_rows = len(row_labels)
                n_cols = (
                    len(cols)
                    if cols
                    else (max((int(c.get("column", 0)) for c in raw_cells), default=0) + 1)
                )
                grid: list[list[str]] = [["" for _ in range(n_cols)] for _ in range(n_rows)]
                for cell in raw_cells:
                    ri = cell.get("row")
                    ci = cell.get("column")
                    if (
                        isinstance(ri, int)
                        and isinstance(ci, int)
                        and 0 <= ri < n_rows
                        and 0 <= ci < n_cols
                    ):
                        c_val = (
                            (cell.get("value_en") if is_en else None)
                            or cell.get("value")
                            or (None if is_en else cell.get("value_zh"))
                            or ""
                        )
                        grid[ri][ci] = _stringify_value(c_val, lang=lang)
                if any(row_labels):
                    table_cols = [
                        "Item" if is_en else "项目",
                        *(cols or [f"{col_pfx}{i + 1}" for i in range(n_cols)]),
                    ]
                    t_rows = [[row_labels[i], *grid[i]] for i in range(n_rows)]
                else:
                    table_cols = cols or [f"{col_pfx}{i + 1}" for i in range(n_cols)]
                    t_rows = grid
                if t_rows:
                    return MatrixGridTransformSpec(
                        title_zh=title_zh,
                        matrix_2x2=[[1.0, 0.0], [0.0, 1.0]],
                        show_unit_square=False,
                        basis_labels=["e1", "e2"],
                        table_columns=table_cols,
                        table_rows=t_rows,
                    )

            raw_keys: list[str] = []
            t_rows = []
            for r in data["rows"]:
                if isinstance(r, list):
                    t_rows.append([_stringify_value(c, lang=lang) for c in r])
                elif isinstance(r, Mapping):
                    if not raw_keys:
                        raw_keys = [
                            str(k)
                            for k in r.keys()
                            if str(k).strip().lower() not in _DROP_METADATA_KEYS
                        ]
                    if not cols:
                        cols = [_translate_meta_key(k, lang=lang) for k in raw_keys]
                    t_rows.append(
                        [_stringify_value(r.get(c, ""), lang=lang) for c in (raw_keys or cols)]
                    )
                else:
                    t_rows.append([_stringify_value(r, lang=lang)])
            if not cols and t_rows:
                cols = [f"{col_pfx}{i + 1}" for i in range(len(t_rows[0]))]
            if t_rows:
                return MatrixGridTransformSpec(
                    title_zh=title_zh,
                    matrix_2x2=[[1.0, 0.0], [0.0, 1.0]],
                    show_unit_square=False,
                    basis_labels=["e1", "e2"],
                    table_columns=cols,
                    table_rows=t_rows,
                )

        # Symbolic / multi-matrix mode ({matrixA, matrixKA, ...}, {original_matrix, rref_matrix}, {A, B, C}, etc.)
        display_mats: list[DisplayMatrixItem] = []
        for k, v in data.items():
            if isinstance(v, list) and v and all(isinstance(r, list) for r in v):
                display_mats.append(
                    DisplayMatrixItem(
                        label=_translate_meta_key(k, lang=lang),
                        cells=[[_stringify_value(c, lang=lang) for c in r] for r in v],
                    )
                )
        if display_mats:
            return MatrixGridTransformSpec(
                title_zh=title_zh,
                matrix_2x2=[[1.0, 0.0], [0.0, 1.0]],
                show_unit_square=False,
                basis_labels=["e1", "e2"],
                det_caption=str(data.get("detA") or data.get("det_caption") or ""),
                display_matrices=display_mats,
            )

        return _fallback_contrast(title_zh, data, lang=lang)


def _build_narration(
    raw_spoken: str,
    *,
    frame_id: str,
    block_id: str,
    raw_subtitle: str = "",
    raw_duration_ms: Any = None,
    lang: str = "zh",
    is_chem: bool = False,
) -> WhiteboardNarration:
    spoken = _clean_spoken_text(raw_spoken)
    if not spoken:
        spoken = (
            "Review the whiteboard notes and visual diagram on the right for this step."
            if lang == "en"
            else "请结合右侧板书与微图梳理这一步的核心关系。"
        )
    # Captions need the original expression, not its lossy speech transcription.
    subtitle_source = raw_subtitle if str(raw_subtitle or "").strip() else raw_spoken
    if subtitle_source:
        norm = normalize_chem_board_text if is_chem else _normalize_board_katex
        subtitle_source = norm(subtitle_source)
    subtitle = _sanitize_subtitle_display_text(subtitle_source, lang=lang, is_chem=is_chem)
    if not subtitle:
        subtitle = spoken
    duration_ms = (
        int(raw_duration_ms)
        if isinstance(raw_duration_ms, (int, float)) and int(raw_duration_ms) >= 1500
        else max(2500, int(len(spoken) / 4.2 * 1000))
    )
    parts = _split_sentences_preserving_math(subtitle)
    if not parts:
        parts = [subtitle]
    total_chars = max(1, sum(len(p) for p in parts))
    cues: list[NarrationCue] = []
    cursor_ms = 0
    for idx, part in enumerate(parts, start=1):
        span_ms = (
            max(400, int(duration_ms * len(part) / total_chars))
            if idx < len(parts)
            else max(400, duration_ms - cursor_ms)
        )
        end_ms = (
            min(duration_ms, cursor_ms + span_ms)
            if idx < len(parts)
            else max(cursor_ms + 200, duration_ms)
        )
        cues.append(
            NarrationCue(
                cue_id=f"{frame_id}_cue_{idx}",
                block_id=block_id,
                start_ms=cursor_ms,
                end_ms=end_ms,
                text=part,
            )
        )
        cursor_ms = end_ms
    return WhiteboardNarration(
        audio_url=None,
        tts_fallback_mode="silent_timer",
        spoken_narration_zh=spoken,
        subtitle_zh=subtitle,
        duration_ms=max(duration_ms, cursor_ms),
        captions=cues,
    )


_W3C_SVG_XMLNS_RE = re.compile(
    r"""xmlns\s*=\s*(?:"http://www\.w3\.org/2000/svg"|'http://www\.w3\.org/2000/svg')""",
    re.IGNORECASE,
)


def _passes_kit_html_guard(html: Any) -> bool:
    return (
        isinstance(html, str)
        and bool(html.strip())
        and "$" not in html
        and not re.search(r"https?://", _W3C_SVG_XMLNS_RE.sub("", html), re.IGNORECASE)
    )


_WB_KIT_ENHANCE_MARKER = "<!--wb-p0b-kit-v1-->"
_WB_KIT_COMPACT_CSS = (
    "<style data-wb-p0b='1'>"
    "html,body{box-sizing:border-box;overflow-x:hidden;scroll-padding-top:16px}"
    "body{margin:0;padding:8px 10px 14px !important}"
    ".kit-card{gap:6px !important;padding-bottom:10px !important}"
    ".kit-head h1{font-size:14px !important;margin-bottom:1px !important}"
    ".kit-sub{font-size:12px !important;line-height:1.35 !important}"
    ".ctrl-bar{padding:6px 8px !important;row-gap:4px !important;column-gap:8px !important}"
    ".lk-kpi-bar,.readout{row-gap:4px !important;column-gap:6px !important}"
    ".kit-card svg{max-height:285px;width:100%;height:auto;display:block;margin:0 auto}"
    "figcaption,.ve-cap{margin-top:4px !important;padding-bottom:6px !important;line-height:1.4 !important}"
    ".wb-sub-run{display:inline}"
    ".wb-sub-run sub,.lk-kpi sub,.pill sub,.lk-pill sub,.lk-badge sub,.readout sub,figcaption sub,.ve-cap sub,.ctrl-bar sub{font-size:0.74em;line-height:1;vertical-align:baseline;position:relative;bottom:-0.24em}"
    ".wb-sub-run sup,.lk-kpi sup,.pill sup,.lk-pill sup,.lk-badge sup,.readout sup,figcaption sup,.ve-cap sup,.ctrl-bar sup{font-size:0.74em;line-height:1;vertical-align:baseline;position:relative;top:-0.36em}"
    "</style>"
)
_WB_KIT_SUBSCRIPT_JS = (
    "<script data-wb-p0b='1'>(function(){"
    "var SEL='.lk-kpi,.pill,.lk-pill,.lk-badge,.readout,figcaption,.ve-cap,.ctrl-bar label,.lk3d-labels';"
    "var RE=/(^|[^A-Za-z0-9_])([A-Za-z\\u0391-\\u03C9\\u0394]+)_(\\{[^}]+\\}|[\\u4e00-\\u9fff]{1,3}|[A-Za-z0-9\\u0391-\\u03C9]{1,3})(?![A-Za-z0-9_])/g;"
    "var SKIP={SUB:1,SUP:1,SCRIPT:1,STYLE:1,CODE:1,PRE:1,TEXTAREA:1,INPUT:1};"
    "var RUN={SUB:1,SUP:1,I:1,EM:1,VAR:1,SMALL:1};"
    "var busy=false;"
    "function isRunNode(n){"
    "if(!n)return false;"
    "if(n.nodeType===3)return true;"
    "if(n.nodeType===1&&(RUN[n.tagName]||(n.tagName==='SPAN'&&n.className==='wb-sub-run')))return true;"
    "return false;"
    "}"
    "function fmtNode(tn){"
    "var s=tn.nodeValue;if(!s||s.indexOf('_')<0)return;"
    "RE.lastIndex=0;var m=RE.exec(s);if(!m)return;"
    "var inRun=tn.parentNode&&tn.parentNode.className==='wb-sub-run';"
    "var wrap=inRun?document.createDocumentFragment():document.createElement('span');"
    "if(!inRun)wrap.className='wb-sub-run';var last=0;"
    "RE.lastIndex=0;"
    "while((m=RE.exec(s))!==null){"
    "var pre=m[1]||'',base=m[2],sub=m[3];"
    "if(sub.charAt(0)==='{'&&sub.charAt(sub.length-1)==='}')sub=sub.slice(1,-1);"
    "var start=m.index+pre.length;"
    "if(start>last)wrap.appendChild(document.createTextNode(s.slice(last,start)));"
    "wrap.appendChild(document.createTextNode(base));"
    "var el=document.createElement('sub');el.textContent=sub;wrap.appendChild(el);"
    "last=m.index+m[0].length;"
    "}"
    "if(last<s.length)wrap.appendChild(document.createTextNode(s.slice(last)));"
    "if(tn.parentNode)tn.parentNode.replaceChild(wrap,tn);"
    "}"
    "function grpInlineSubs(root){"
    "if(!root||!root.childNodes||root.className==='wb-sub-run')return;"
    "var nodes=[];for(var i=0;i<root.childNodes.length;i++)nodes.push(root.childNodes[i]);"
    "var idx=0;"
    "while(idx<nodes.length){"
    "if(!isRunNode(nodes[idx])){idx++;continue;}"
    "var start=idx,hasScript=false;"
    "while(idx<nodes.length&&isRunNode(nodes[idx])){"
    "var cur=nodes[idx];"
    "if(cur.nodeType===1&&(cur.tagName==='SUB'||cur.tagName==='SUP'))hasScript=true;"
    "idx++;"
    "}"
    "if(!hasScript)continue;"
    "var s=start,e=idx;"
    "while(s<e&&nodes[s].nodeType===3&&!/\\S/.test(nodes[s].nodeValue||''))s++;"
    "while(e>s&&nodes[e-1].nodeType===3&&!/\\S/.test(nodes[e-1].nodeValue||''))e--;"
    "if(e<=s)continue;"
    "if(e-s===1&&nodes[s].nodeType===1&&nodes[s].className==='wb-sub-run')continue;"
    "var sp=document.createElement('span');sp.className='wb-sub-run';"
    "root.insertBefore(sp,nodes[s]);"
    "for(var k=s;k<e;k++){var nd=nodes[k];if(nd.nodeType===1&&nd.className==='wb-sub-run'){while(nd.firstChild)sp.appendChild(nd.firstChild);root.removeChild(nd);}else sp.appendChild(nd);}"
    "}"
    "}"
    "function scanEl(root){"
    "if(!root||SKIP[root.tagName])return;"
    "grpInlineSubs(root);"
    "var w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,null);"
    "var list=[],cur;"
    "while((cur=w.nextNode())){if(cur.parentNode&&!SKIP[cur.parentNode.tagName])list.push(cur);}"
    "for(var i=0;i<list.length;i++)fmtNode(list[i]);"
    "}"
    "function run(){if(busy)return;busy=true;try{"
    "var els=document.querySelectorAll(SEL);for(var i=0;i<els.length;i++)scanEl(els[i]);"
    "}finally{busy=false;}}"
    "if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',run);}"
    "run();"
    "if(typeof MutationObserver!=='undefined'&&document.body){"
    "new MutationObserver(function(){if(!busy)run();}).observe(document.body,{childList:true,subtree:true,characterData:true});"
    "}"
    "function pinTop(ev){var t=ev&&ev.target;if(!t||t.tagName!=='INPUT'||t.type!=='range')return;if(document.documentElement.scrollHeight<=window.innerHeight+36){window.scrollTo(0,0);requestAnimationFrame(function(){window.scrollTo(0,0);});}}"
    "document.addEventListener('pointerdown',pinTop,true);document.addEventListener('focusin',pinTop,true);"
    "})();</script>"
)


def _enhance_whiteboard_kit_html(html: str) -> str:
    """Idempotently inject 1440x900 anti-clipping CSS + KPI subscript ``<sub>`` formatter into KitLab HTML."""
    if not isinstance(html, str) or not html.strip() or _WB_KIT_ENHANCE_MARKER in html:
        return html
    enhanced = html
    if "</head>" in enhanced:
        enhanced = enhanced.replace(
            "</head>", f"{_WB_KIT_ENHANCE_MARKER}{_WB_KIT_COMPACT_CSS}</head>", 1
        )
    elif "<body" in enhanced:
        enhanced = f"{_WB_KIT_ENHANCE_MARKER}{_WB_KIT_COMPACT_CSS}{enhanced}"
    else:
        enhanced = f"{_WB_KIT_ENHANCE_MARKER}{_WB_KIT_COMPACT_CSS}{enhanced}"
    if "</body>" in enhanced:
        enhanced = enhanced.replace("</body>", f"{_WB_KIT_SUBSCRIPT_JS}</body>", 1)
    else:
        enhanced = f"{enhanced}{_WB_KIT_SUBSCRIPT_JS}"
    if len(enhanced.encode("utf-8")) < 65_536 and _passes_kit_html_guard(enhanced):
        return enhanced
    return html


def _lookup_counterexample_values(
    *,
    scene_id: str = "",
    template_id: str = "",
) -> dict[str, Any] | None:
    try:
        from deeptutor.learning.atlas.kit_v2.counterexamples import list_counterexample_presets

        for preset in list_counterexample_presets():
            if scene_id and preset.get("scene_id") == scene_id:
                vals = preset.get("values")
                return dict(vals) if isinstance(vals, Mapping) else {}
            if template_id and preset.get("template_id") == template_id:
                vals = preset.get("values")
                return dict(vals) if isinstance(vals, Mapping) else {}
    except Exception:
        return None
    return None


def _build_default_step_keyframes(
    scene: Mapping[str, Any] | None,
    *,
    template_id: str = "",
    scene_id: str = "",
    default_params: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if scene_id == "j_math.u08.t09.s1.zhaoshuang":
        return [
            {"frame_index": 1, "reveal_aux_up_to": 0, "values": {"a": 3.0, "b": 4.0}},
            {"frame_index": 2, "reveal_aux_up_to": 1, "highlight_refs": ["leg_a", "leg_b"]},
            {
                "frame_index": 3,
                "reveal_aux_up_to": 2,
                "highlight_refs": ["hyp_c", "inner_sq"],
                "values": {"a": 3.0, "b": 4.0},
            },
            {
                "frame_index": 4,
                "reveal_aux_up_to": 2,
                "values": {"a": 3.0, "b": 4.0},
                "highlight_refs": [],
            },
        ]
    if scene_id == "h_math.u07.line_plane_parallel":
        return [
            {
                "frame_index": 1,
                "reveal_aux_up_to": 0,
                "values": {"t": 0.5},
                "camera": {"yaw_deg": 35, "pitch_deg": 25},
            },
            {
                "frame_index": 2,
                "reveal_aux_up_to": 1,
                "values": {"t": 0.5},
                "camera": {"yaw_deg": 50, "pitch_deg": 28},
            },
            {
                "frame_index": 3,
                "reveal_aux_up_to": 2,
                "values": {"t": 0.25},
                "camera": {"yaw_deg": 20, "pitch_deg": 32},
            },
            {
                "frame_index": 4,
                "reveal_aux_up_to": 2,
                "values": {"t": 0.5},
                "camera": {"yaw_deg": 35, "pitch_deg": 25},
            },
        ]

    if isinstance(scene, Mapping):
        existing = scene.get("step_keyframes")
        if isinstance(existing, list) and len(existing) == 4:
            return [dict(item) for item in existing if isinstance(item, Mapping)]

        std_values: dict[str, Any] = {}
        for p in scene.get("params") or ():
            if isinstance(p, Mapping) and p.get("name"):
                pname = str(p["name"])
                val = (
                    p.get("witness_init") if p.get("witness_init") is not None else p.get("initial")
                )
                if val is not None:
                    std_values[pname] = val
        if default_params:
            valid_names = {
                str(p.get("name")) for p in (scene.get("params") or ()) if isinstance(p, Mapping)
            }
            for k, v in default_params.items():
                if k in valid_names and v is not None:
                    std_values[k] = v

        n_aux = len(scene.get("auxiliary_steps") or ())
        palette = scene.get("byrne_palette")
        palette_keys = [str(k) for k in palette.keys()] if isinstance(palette, Mapping) else []
        is_3d = str(scene.get("engine") or "") == "spatial3d"
        cam_raw = ((scene.get("viewport") or {}).get("camera") or {}) if is_3d else {}
        base_yaw = float(cam_raw.get("yaw_deg", 35.0) or 35.0)
        base_pitch = float(cam_raw.get("pitch_deg", 25.0) or 25.0)

        cex_values = _lookup_counterexample_values(scene_id=scene_id, template_id=template_id)

        f1: dict[str, Any] = {"frame_index": 1, "reveal_aux_up_to": 0, "values": dict(std_values)}
        f2: dict[str, Any] = {"frame_index": 2, "reveal_aux_up_to": min(1, n_aux) if n_aux else 1}
        f3: dict[str, Any] = {
            "frame_index": 3,
            "reveal_aux_up_to": n_aux if n_aux else 2,
            "values": dict(cex_values) if cex_values else dict(std_values),
        }
        f4: dict[str, Any] = {
            "frame_index": 4,
            "reveal_aux_up_to": n_aux if n_aux else 2,
            "values": dict(std_values),
            "highlight_refs": [],
        }
        if palette_keys:
            f2["highlight_refs"] = [palette_keys[0]]
            f3["highlight_refs"] = palette_keys[1:] or [palette_keys[0]]
        if is_3d:
            f1["camera"] = {"yaw_deg": round(base_yaw, 1), "pitch_deg": round(base_pitch, 1)}
            f2["camera"] = {
                "yaw_deg": round(base_yaw + 15.0, 1),
                "pitch_deg": round(base_pitch + 3.0, 1),
            }
            f3["camera"] = {
                "yaw_deg": round(base_yaw - 15.0, 1),
                "pitch_deg": round(base_pitch + 7.0, 1),
            }
            f4["camera"] = {"yaw_deg": round(base_yaw, 1), "pitch_deg": round(base_pitch, 1)}
        return [f1, f2, f3, f4]

    std_kit_values = {str(k): v for k, v in (default_params or {}).items() if v is not None}
    cex_kit_values = _lookup_counterexample_values(template_id=template_id)
    return [
        {"frame_index": 1, "reveal_aux_up_to": 0, "values": dict(std_kit_values)},
        {"frame_index": 2, "reveal_aux_up_to": 1, "values": dict(std_kit_values)},
        {
            "frame_index": 3,
            "reveal_aux_up_to": 2,
            "values": dict(cex_kit_values) if cex_kit_values else dict(std_kit_values),
        },
        {
            "frame_index": 4,
            "reveal_aux_up_to": 2,
            "values": dict(std_kit_values),
            "highlight_refs": [],
        },
    ]


_SYMBOL_BYRNE_MAP: dict[str, tuple[str, ...]] = {
    "a": ("leg_a",),
    "b": ("leg_b",),
    "c": ("hyp_c",),
    "sn": ("sn_bar",),
    "s_n": ("sn_bar",),
    "an": ("an_bar",),
    "a_n": ("an_bar",),
    "d": ("delta_brick",),
    "p": ("directrix",),
    "af": ("af",),
    "bf": ("bf",),
    "pa": ("seg_pa",),
    "pb": ("seg_pb",),
    "r": ("ap_circ",),
}


def _match_symbol_to_byrne_ref(symbol_latex: str, palette_keys: list[str]) -> str:
    if not symbol_latex or not palette_keys:
        return ""
    palette_set = set(palette_keys)
    raw = str(symbol_latex).strip()
    if raw in palette_set:
        return raw
    tok = re.sub(r"\\(?:text|mathrm|left|right)\s*", "", raw)
    tok = re.sub(r"[{}$|\\ ]", "", tok).lower()
    if not tok:
        return ""
    if tok in palette_set:
        return tok
    for cand in _SYMBOL_BYRNE_MAP.get(tok, ()):
        if cand in palette_set:
            return cand
    for key in palette_keys:
        parts = key.lower().split("_")
        if tok in parts:
            return key
    return ""


def _apply_byrne_refs_to_anatomy(
    anatomy_spec: NormalizedMicroChartSpec | None,
    scene_id: str,
) -> NormalizedMicroChartSpec | None:
    if not isinstance(anatomy_spec, FormulaAnatomyCardSpec) or not scene_id:
        return anatomy_spec
    try:
        from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene

        sc = get_geom_scene(scene_id)
    except Exception:
        sc = None
    if not isinstance(sc, Mapping):
        return anatomy_spec
    palette = sc.get("byrne_palette")
    if not isinstance(palette, Mapping) or not palette:
        return anatomy_spec
    palette_keys = [str(k) for k in palette.keys()]
    updated_items: list[FormulaAnatomySymbolItem] = []
    changed = False
    for item in anatomy_spec.symbol_breakdowns:
        if item.byrne_ref:
            updated_items.append(item)
            continue
        matched = _match_symbol_to_byrne_ref(item.symbol_latex, palette_keys)
        if matched:
            updated_items.append(item.model_copy(update={"byrne_ref": matched}))
            changed = True
        else:
            updated_items.append(item)
    if not changed:
        return anatomy_spec
    return anatomy_spec.model_copy(update={"symbol_breakdowns": updated_items})


def _resolve_pinned_lab(
    persistent_visual: KitLabBlock | DiagramSvgBlock | MicroChartBlock | None,
    frames: list[WhiteboardLessonFrame],
) -> KitLabBlock | None:
    if isinstance(persistent_visual, KitLabBlock):
        if persistent_visual.step_keyframes:
            return persistent_visual.model_copy(deep=True)
        return persistent_visual.model_copy(
            update={
                "step_keyframes": _build_default_step_keyframes(
                    None,
                    template_id=persistent_visual.template_id,
                    scene_id=persistent_visual.scene_id,
                    default_params=persistent_visual.params,
                )
            },
            deep=True,
        )
    for frame in frames:
        for block in frame.blocks:
            if isinstance(block, KitLabBlock):
                kfs = block.step_keyframes or _build_default_step_keyframes(
                    None,
                    template_id=block.template_id,
                    scene_id=block.scene_id,
                    default_params=block.params,
                )
                return block.model_copy(
                    update={"id": "pinned_kit", "step_keyframes": kfs}, deep=True
                )
    return None


def _resolve_kit_lab_block(kp_id: str, block_id: str, title: str) -> KitLabBlock | None:
    """Priority 1: Resolve Atlas ``lucern_geom_v1`` / ``html_kit_v2`` interactive lab block if bound for ``kp_id``."""
    clean_kp = str(kp_id or "").strip()
    if not clean_kp:
        return None
    try:
        from deeptutor.learning.atlas.html_templates import (
            TEMPLATE_BUILDERS,
            has_geom_scene,
            render_geom_scene_by_id,
            render_visualizer_template,
        )
        from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
        from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene
        from deeptutor.learning.atlas.loader import get_atlas_registry

        registry = get_atlas_registry()
        kc = registry.get_kc_or_none(clean_kp)
        if kc is None:
            try:
                kc = registry.get_kc_or_alias(clean_kp)
            except KeyError:
                kc = None
        if kc is None or not isinstance(kc.visualizer_binding, Mapping):
            return None
        engine = str(kc.visualizer_binding.get("engine") or "").strip()
        optional_engine = str(kc.visualizer_binding.get("optional_upgrade_engine") or "").strip()
        template_id = str(kc.visualizer_binding.get("template_id") or "").strip()
        scene_id = str(kc.visualizer_binding.get("scene_id") or "").strip()
        raw_params = kc.visualizer_binding.get("default_params")
        default_params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
        clean_params: dict[str, str | int | float | bool | None] = {
            str(k): v
            for k, v in default_params.items()
            if isinstance(v, (str, int, float, bool)) or v is None
        }

        if (
            (engine == "lucern_geom_v1" or optional_engine == "lucern_geom_v1")
            and scene_id
            and has_geom_scene(scene_id)
        ):
            try:
                scene = get_geom_scene(scene_id)
                if isinstance(scene, dict):
                    scene = dict(scene)
                    if scene.get("engine") == "euclid2d" and not scene.get("sandbox_tools"):
                        scene["sandbox_tools"] = ["segment", "perp", "parallel", "measure"]
                    geom_html = render_geom_scene_html(
                        scene,
                        overrides=default_params or None,
                        kc_id=clean_kp,
                    )
                else:
                    geom_html = render_geom_scene_by_id(
                        scene_id,
                        overrides=default_params or None,
                        kc_id=clean_kp,
                    )
                if _passes_kit_html_guard(geom_html):
                    geom_html = _enhance_whiteboard_kit_html(geom_html)
                    keyframes = _build_default_step_keyframes(
                        scene,
                        template_id=template_id or scene_id,
                        scene_id=scene_id,
                        default_params=clean_params,
                    )
                    return KitLabBlock(
                        id=block_id,
                        template_id=template_id or scene_id,
                        scene_id=scene_id,
                        params=clean_params,
                        step_keyframes=keyframes,
                        title=title or kc.name_zh or clean_kp,
                        html=geom_html,
                    )
            except Exception:
                if engine != "html_kit_v2":
                    return None

        if engine != "html_kit_v2" or not template_id or template_id not in TEMPLATE_BUILDERS:
            return None
        html = render_visualizer_template(template_id, default_params, kc_id=clean_kp)
        if not _passes_kit_html_guard(html):
            return None
        html = _enhance_whiteboard_kit_html(html)
        keyframes = _build_default_step_keyframes(
            None,
            template_id=template_id,
            scene_id="",
            default_params=clean_params,
        )
        return KitLabBlock(
            id=block_id,
            template_id=template_id,
            scene_id="",
            params=clean_params,
            step_keyframes=keyframes,
            title=title or kc.name_zh or clean_kp,
            html=html,
        )
    except Exception:
        return None


def _compile_source_a(
    record: Mapping[str, Any],
    *,
    kp_id: str,
    path_id: str,
    topic_id: str,
    subject_id: str,
) -> WhiteboardLessonDeck:
    raw_frames = [f for f in (record.get("frames") or ()) if isinstance(f, Mapping)]
    resolved_topic_id = str(record.get("topic_id") or topic_id or "").strip() or None
    resolved_subject_id = str(record.get("subject_id") or subject_id or "").strip() or None
    is_chem = (resolved_subject_id in {"h_chem", "j_chem"}) or kp_id.startswith(
        ("h_chem.", "j_chem.")
    )
    board_norm_fn = normalize_chem_board_text if is_chem else _normalize_board_katex
    raw_topic_name = _clean_student_heading(record.get("topic_name_zh") or kp_id) or kp_id
    topic_name = board_norm_fn(raw_topic_name) or raw_topic_name

    anatomy_raw = record.get("formula_anatomy_card")
    anatomy_spec = (
        _normalize_micro_chart_spec(
            MicroChartDataNormalizer.normalize(
                {
                    "chart_type": "formula_anatomy_card",
                    "data": anatomy_raw,
                    "title_zh": _clean_student_heading(anatomy_raw.get("title_zh", "")),
                }
                if isinstance(anatomy_raw, Mapping)
                else None,
                title_zh=f"{topic_name} · 公式解剖",
            ),
            is_chem=is_chem,
        )
        if isinstance(anatomy_raw, Mapping)
        else None
    )

    dmc_raw = record.get("declarative_micro_chart")
    dmc_title = _clean_student_heading(
        (dmc_raw or {}).get("title_zh") if isinstance(dmc_raw, Mapping) else ""
    )
    dmc_spec = (
        _normalize_micro_chart_spec(
            MicroChartDataNormalizer.normalize(
                dmc_raw, title_zh=dmc_title or f"{topic_name} · 微图"
            ),
            is_chem=is_chem,
        )
        if isinstance(dmc_raw, Mapping)
        else None
    )
    dmc_chart_type: MicroChartKind = dmc_spec.kind if dmc_spec is not None else "contrast_pair_card"

    # Three-Tier Visual Priority:
    # Priority 1: Atlas html_kit_v2 interactive lab (suppresses DiagramSvgBlock!)
    kit_block = _resolve_kit_lab_block(kp_id, "f1_kit", raw_topic_name)
    if kit_block is not None:
        kit_block = kit_block.model_copy(
            update={
                "title": board_norm_fn(_clean_student_heading(kit_block.title)) or raw_topic_name
            }
        )
        if anatomy_spec is not None and kit_block.scene_id:
            anatomy_spec = _apply_byrne_refs_to_anatomy(anatomy_spec, kit_block.scene_id)
    diag_rec: dict[str, Any] | None = None
    diag_svg = ""
    diag_caption = topic_name
    if kit_block is None:
        # Priority 2: diagrams_v2 only when visual quality gate passes.
        # Skip generic Layer-B clipart blueprints ("semantic_blueprint", e.g., LHS/RHS balance scale)
        # in Whiteboard lessons whenever structured KaTeX micro-charts are available.
        diag_rec = offline_tutor_store.get_diagram_v2(kp_id, require_visual_quality=True)
        if (
            diag_rec
            and str(diag_rec.get("visual_tier") or "").strip().lower() == "semantic_blueprint"
            and (dmc_spec is not None or anatomy_spec is not None)
        ):
            diag_rec = None
        diag_svg = str((diag_rec or {}).get("rendered_svg") or "").strip()
        clean_diag = (
            _clean_student_heading((diag_rec or {}).get("name_zh") or raw_topic_name)
            or raw_topic_name
        )
        diag_caption = board_norm_fn(clean_diag) or clean_diag
        # Reject mismatched IVT/continuity boilerplate diagrams stamped onto
        # unrelated topics (e.g., 函数四性 / 分段函数) when an accurate chart/anatomy exists.
        if (
            diag_svg
            and (dmc_spec is not None or anatomy_spec is not None)
            and any(marker in diag_svg for marker in ("连续介值", "闭区间连续", "零点 ξ"))
            and not any(
                kw in f"{raw_topic_name} {clean_diag}"
                for kw in ("连续", "介值", "零点", "闭区间", "间断")
            )
        ):
            diag_svg = ""

    feynman_card = offline_tutor_store.get_feynman_card(kp_id) or {}
    sub_kc_feynman_cards: list[dict[str, Any]] = []
    for sid in record.get("sub_kc_ids") or ():
        sid_str = str(sid or "").strip()
        if not sid_str:
            continue
        sub_fc = offline_tutor_store.get_feynman_card(sid_str)
        if isinstance(sub_fc, Mapping) and sub_fc and str(sub_fc.get("name_zh") or "").strip():
            sub_kc_feynman_cards.append(dict(sub_fc))
    if not feynman_card and sub_kc_feynman_cards:
        feynman_card = sub_kc_feynman_cards[0]

    frames_out: list[WhiteboardLessonFrame] = []
    total = len(raw_frames)
    chart_target_idx = 2 if total >= 2 else 1

    def _match_sub_kc_feynman(heading_text: str, board_text: str) -> dict[str, Any]:
        """Match a frame ONLY to a sub-KC Feynman card whose concept explicitly fits this frame.

        Avoids cross-frame bleed when a topic lacks per-sub-KC cards or when a card
        describes an unrelated sub-concept.
        """
        if not sub_kc_feynman_cards:
            return {}
        query_text = f"{heading_text or ''} {board_text or ''}"
        raw_tokens = re.findall(r"[\u4e00-\u9fff]{2,}", query_text)
        tokens: list[str] = []
        stop_words = {
            "引入",
            "展开",
            "核对",
            "收尾",
            "总结",
            "概念",
            "基础",
            "应用",
            "公式",
            "规则",
            "处理",
            "输入",
            "输出",
            "经过",
            "自己",
            "每段",
        }
        for tok in raw_tokens:
            if tok not in stop_words and tok not in tokens:
                tokens.append(tok)
            if len(tok) >= 4:
                for k in range(0, len(tok) - 1, 2):
                    sub = tok[k : k + 2]
                    if len(sub) == 2 and sub not in stop_words and sub not in tokens:
                        tokens.append(sub)
        best_card: dict[str, Any] | None = None
        best_score = 0
        for fc in sub_kc_feynman_cards:
            name_zh = str(fc.get("name_zh") or "")
            intuition_zh = str(fc.get("intuition_30s_zh") or "")
            score = 0
            for tok in tokens:
                if tok in name_zh:
                    score += 3
                elif tok in intuition_zh:
                    score += 1
            if score > best_score:
                best_score = score
                best_card = fc
        return best_card if (best_card is not None and best_score >= 2) else {}

    def _extract_pitfall_text(raw_pitfalls: Any) -> str:
        if not isinstance(raw_pitfalls, list):
            return ""
        for item in raw_pitfalls:
            if isinstance(item, Mapping):
                txt = str(
                    item.get("pitfall_zh")
                    or item.get("tip_zh")
                    or item.get("trap_zh")
                    or item.get("text")
                    or ""
                ).strip()
            else:
                txt = str(item or "").strip()
            cleaned = _sanitize_feynman_pitfall(
                _clean_student_heading(txt),
                kp_id=kp_id,
                topic_name=raw_topic_name,
            )
            if cleaned:
                return cleaned
        return ""

    def _enrich_thin_board_md(
        clean_base: str,
        *,
        frame_idx: int,
        matched_fc: Mapping[str, Any],
    ) -> tuple[str, str]:
        if not matched_fc:
            return clean_base, ""
        if (
            len(clean_base) >= 90
            or "\n-" in clean_base
            or "\n•" in clean_base
            or clean_base.lstrip().startswith("#")
        ):
            return clean_base, ""
        sections: list[str] = []
        if clean_base:
            sections.append(f"**核心结论**：{clean_base}")
        narration_extra = ""

        intuition_txt = _sanitize_feynman_pitfall(
            _clean_student_heading(str(matched_fc.get("intuition_30s_zh") or "").strip()),
            kp_id=kp_id,
            topic_name=raw_topic_name,
        )
        why_txt = _sanitize_feynman_pitfall(
            _clean_student_heading(str(matched_fc.get("why_invent_zh") or "").strip()),
            kp_id=kp_id,
            topic_name=raw_topic_name,
        )
        boundary_txt = _sanitize_feynman_pitfall(
            _clean_student_heading(str(matched_fc.get("boundary_counterexample_zh") or "").strip()),
            kp_id=kp_id,
            topic_name=raw_topic_name,
        )
        pitfall_txt = _extract_pitfall_text(matched_fc.get("top3_pitfalls_zh"))

        if intuition_txt and intuition_txt not in clean_base:
            label = (
                "直觉理解" if frame_idx == 1 else ("结构要点" if frame_idx == total else "拆解思路")
            )
            sections.append(f"- **{label}**：{intuition_txt}")
            narration_extra = intuition_txt
        if frame_idx == 1 and why_txt and why_txt not in intuition_txt:
            sections.append(f"- **为什么要学**：{why_txt}")
        elif boundary_txt:
            sections.append(f"- **边界与反例**：{boundary_txt}")
        elif why_txt and why_txt not in intuition_txt:
            sections.append(f"- **方法背景**：{why_txt}")
        if pitfall_txt:
            sections.append(f"- **高频易错**：{pitfall_txt}")

        enriched = "\n\n".join(sections) if len(sections) > 1 else clean_base
        return enriched, narration_extra

    def _sanitize_offline_quick_check(
        q_text: str,
        expected_text: str,
        board_text: str,
    ) -> str | None:
        q = q_text.strip()
        if not q:
            return None
        # Detect underspecified prompts like "求 $f(g(x))$ 的定义域。" that ask to
        # compute a concrete value for abstract undefined symbols f, g, h.
        asks_compute = bool(re.match(r"^(?:求|计算|解|化简)\s*", q))
        uses_abstract_fn = bool(re.search(r"\b[fgh]\s*\(", q))
        defines_concrete_in_q = "=" in q
        if asks_compute and uses_abstract_fn and not defines_concrete_in_q:
            conceptual_markers = (
                "定义域",
                "值域",
                "交集",
                "条件",
                "满足",
                "法则",
                "性质",
                "对称",
                "单调",
                "连续",
                "可导",
                "原函数",
                "反函数",
            )
            if any(marker in expected_text for marker in conceptual_markers):
                stem = q.rstrip("。？?！!")
                return f"一般而言，{stem}需要满足什么条件？"
            if not re.search(r"[fgh]\s*\([^)]*\)\s*=", board_text):
                return None
        return q

    for idx, rf in enumerate(raw_frames, start=1):
        frame_id = str(rf.get("frame_id") or f"f{idx}").strip()
        raw_phase = str(rf.get("lesson_phase") or "").strip()
        if raw_phase in {"p1_hook", "p2_build", "p3_l0_demo"}:
            phase: LessonPhaseLiteral = raw_phase  # type: ignore[assignment]
        elif idx == 1:
            phase = "p1_hook"
        elif idx == total:
            phase = "p3_l0_demo"
        else:
            phase = "p2_build"

        raw_heading = (
            _clean_student_heading(rf.get("heading_zh") or rf.get("title_zh") or raw_topic_name)
            or raw_topic_name
        )
        heading_title = board_norm_fn(raw_heading) or raw_heading
        raw_kp_zh = (
            _clean_student_heading(rf.get("keypoint_zh") or raw_heading or raw_topic_name)
            or raw_heading
        )
        raw_kp_zh = _truncate_preserving_math(raw_kp_zh, 24)
        keypoint_zh = board_norm_fn(raw_kp_zh) or raw_kp_zh
        subtitle_zh = board_norm_fn(_clean_student_heading(rf.get("subtitle_zh") or ""))

        blocks: list[WhiteboardBlock] = [
            ConceptHeadingBlock(
                id=f"{frame_id}_head",
                title=heading_title,
                subtitle=subtitle_zh,
            )
        ]

        if idx == 1 and anatomy_spec is not None:
            blocks.append(
                MicroChartBlock(
                    id=f"{frame_id}_anatomy",
                    chart_type="formula_anatomy_card",
                    title_zh=anatomy_spec.title_zh,
                    normalized_spec=anatomy_spec,
                )
            )

        board_md = (
            str(rf.get("board_markdown_zh") or "").strip()
            or str(rf.get("board_markdown") or "").strip()
            or str(rf.get("content_markdown") or "").strip()
            or str(rf.get("summary_zh") or "").strip()
            or raw_kp_zh
        )
        board_md = _clean_board_markdown_headings(board_md)
        frame_focus_label = _clean_student_heading(
            str(rf.get("keypoint_zh") or rf.get("heading_zh") or rf.get("title_zh") or "")
        )
        matched_fc = _match_sub_kc_feynman(frame_focus_label, board_md)
        board_md, narration_extra = _enrich_thin_board_md(
            board_md,
            frame_idx=idx,
            matched_fc=matched_fc,
        )
        board_md = board_norm_fn(board_md)
        board_id = f"{frame_id}_board"
        blocks.append(BoardMarkdownBlock(id=board_id, markdown=board_md, tone="neutral"))

        if idx == chart_target_idx and dmc_spec is not None:
            blocks.append(
                MicroChartBlock(
                    id=f"{frame_id}_chart",
                    chart_type=dmc_chart_type,
                    title_zh=dmc_spec.title_zh,
                    subtitle_zh=board_norm_fn(
                        _clean_student_heading((dmc_raw or {}).get("subtitle_zh") or "")
                    ),
                    normalized_spec=dmc_spec,
                )
            )

        if idx == 1 and kit_block is not None:
            blocks.append(
                KitLabBlock(
                    id=f"{frame_id}_kit",
                    template_id=kit_block.template_id,
                    scene_id=kit_block.scene_id,
                    params=kit_block.params,
                    step_keyframes=list(kit_block.step_keyframes),
                    title=kit_block.title,
                    html=kit_block.html,
                )
            )
        elif idx == 1 and diag_svg:
            blocks.append(
                DiagramSvgBlock(
                    id=f"{frame_id}_diag",
                    svg=diag_svg,
                    caption=diag_caption,
                    source_id=str((diag_rec or {}).get("problem_id") or kp_id),
                )
            )

        qc_spec: WhiteboardQuickCheckSpec | None = None
        raw_qc = rf.get("quick_check")
        if isinstance(raw_qc, Mapping) and str(raw_qc.get("question_zh") or "").strip():
            check_id = str(raw_qc.get("check_id") or f"{kp_id}:{frame_id}:qc").strip()
            answer = raw_qc.get("expected_answer_canonical")
            expected_canon = str(answer).strip() if answer is not None else ""
            q_zh_raw = board_norm_fn(_clean_student_heading(raw_qc.get("question_zh") or ""))
            q_zh = _sanitize_offline_quick_check(q_zh_raw, expected_canon, board_md)
            if q_zh:
                blocks.append(
                    QuickCheckAnchorBlock(
                        id=f"{frame_id}_qc_anchor", check_id=check_id, prompt=q_zh
                    )
                )
                qc_spec = WhiteboardQuickCheckSpec(
                    check_id=check_id,
                    kc_id=kp_id,
                    question_zh=q_zh,
                    expected_answer_canonical=expected_canon,
                    accepted_variants=[
                        str(v).strip()
                        for v in (raw_qc.get("accepted_variants") or ())
                        if str(v).strip()
                    ],
                    sympy_expr=(
                        str(raw_qc["sympy_expr"]).strip() if raw_qc.get("sympy_expr") else None
                    ),
                    praise_zh=board_norm_fn(
                        str(
                            raw_qc.get("praise_zh") or raw_qc.get("praise_z_") or "思路准确！"
                        ).strip()
                    ),
                    gentle_nudge_zh=board_norm_fn(str(raw_qc.get("gentle_nudge_zh") or "").strip()),
                    anchor_frame_id=frame_id,
                    anchor_block_id=board_id,
                )

        raw_spoken = str(rf.get("spoken_narration_zh") or raw_heading).strip()
        raw_sub = str(rf.get("narration_subtitle_zh") or "").strip()
        if len(raw_spoken) < 42 and narration_extra:
            base_sub = (
                raw_sub if raw_sub else _sanitize_subtitle_display_text(raw_spoken, is_chem=is_chem)
            )
            raw_sub = f"{base_sub.rstrip('。')}。{board_norm_fn(narration_extra)}"
            raw_spoken = f"{raw_spoken.rstrip('。')}。{_clean_spoken_text(narration_extra)}"
        narration = _build_narration(
            raw_spoken,
            raw_subtitle=raw_sub,
            frame_id=frame_id,
            block_id=board_id,
            raw_duration_ms=rf.get("duration_ms"),
            is_chem=is_chem,
        )
        frames_out.append(
            WhiteboardLessonFrame(
                frame_id=frame_id,
                frame_index=idx,
                lesson_phase=phase,
                keypoint_zh=keypoint_zh,
                blocks=blocks,
                narration=narration,
                quick_check=qc_spec,
            )
        )

    persistent_visual: KitLabBlock | DiagramSvgBlock | MicroChartBlock | None = None
    if kit_block is not None:
        persistent_visual = kit_block.model_copy(update={"id": "persistent_kit"})
    elif diag_svg:
        persistent_visual = DiagramSvgBlock(
            id="persistent_diag",
            svg=diag_svg,
            caption=diag_caption,
            source_id=str((diag_rec or {}).get("problem_id") or kp_id),
        )
    elif anatomy_spec is not None:
        persistent_visual = MicroChartBlock(
            id="persistent_anatomy",
            chart_type="formula_anatomy_card",
            title_zh=anatomy_spec.title_zh,
            normalized_spec=anatomy_spec,
        )
    elif dmc_spec is not None:
        persistent_visual = MicroChartBlock(
            id="persistent_chart",
            chart_type=dmc_chart_type,
            title_zh=dmc_spec.title_zh,
            subtitle_zh=board_norm_fn(
                _clean_student_heading((dmc_raw or {}).get("subtitle_zh") or "")
            ),
            normalized_spec=dmc_spec,
        )

    intuition_fallback = (
        anatomy_spec.intuition_one_liner_zh
        if isinstance(anatomy_spec, FormulaAnatomyCardSpec) and anatomy_spec.intuition_one_liner_zh
        else str(record.get("feynman_intuition_zh") or "")
    )
    feynman_intuition_zh = _resolve_feynman_intuition(
        feynman_card,
        fallback=intuition_fallback,
        is_chem=is_chem,
        kp_id=kp_id,
        topic_name=raw_topic_name,
    )
    suggested_questions_zh = _build_suggested_questions(raw_topic_name, feynman_card)

    pinned_lab = _resolve_pinned_lab(persistent_visual, frames_out)
    total_ms = sum(f.narration.duration_ms for f in frames_out)
    return WhiteboardLessonDeck(
        deck_id=f"deck:{path_id or 'offline'}:{kp_id}",
        path_id=path_id,
        kp_id=kp_id,
        topic_id=resolved_topic_id,
        subject_id=resolved_subject_id,
        source_mode="offline_s2d_a3",
        total_frames=len(frames_out),
        frames=frames_out,
        estimated_minutes=max(1.0, round(total_ms / 60000.0, 1)),
        persistent_visual=persistent_visual,
        pinned_lab=pinned_lab,
        feynman_intuition_zh=feynman_intuition_zh,
        suggested_questions_zh=suggested_questions_zh,
    )


def _compile_source_b(
    *,
    kp_id: str,
    path_id: str,
    topic_id: str,
    subject_id: str,
    progress: LearningProgress | None,
) -> WhiteboardLessonDeck:
    feynman = offline_tutor_store.get_feynman_card(kp_id) or {}
    tree = offline_tutor_store.get_tutor_tree(kp_id) or {}
    raw_kp_name = _clean_student_heading(feynman.get("name_zh") or "")
    kp_desc = ""
    if progress is not None:
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                if kp.id == kp_id or kp.atlas_kc_id == kp_id:
                    raw_kp_name = raw_kp_name or _clean_student_heading(kp.name)
                    kp_desc = str(getattr(kp, "description", "") or mod.objective or "")
                    break
    if not raw_kp_name:
        raw_kp_name = kp_id
    is_chem = (subject_id in {"h_chem", "j_chem"}) or kp_id.startswith(("h_chem.", "j_chem."))
    board_norm_fn = normalize_chem_board_text if is_chem else _normalize_board_katex
    kp_name = board_norm_fn(raw_kp_name) or raw_kp_name

    kit_block = _resolve_kit_lab_block(kp_id, "f1_kit", raw_kp_name)
    if kit_block is not None:
        kit_block = kit_block.model_copy(
            update={"title": board_norm_fn(_clean_student_heading(kit_block.title)) or kp_name}
        )
    diag_rec = (
        offline_tutor_store.get_diagram_v2(kp_id, require_visual_quality=True)
        if kit_block is None
        else None
    )
    if diag_rec and str(diag_rec.get("visual_tier") or "").strip().lower() == "semantic_blueprint":
        # Source B always renders a structured KaTeX ContrastPairCardSpec; skip generic clipart.
        diag_rec = None

    intuition = board_norm_fn(
        _sanitize_feynman_pitfall(
            str(
                feynman.get("intuition_30s_zh")
                or kp_desc
                or f"围绕「{kp_name}」建立直观物理/几何图像。"
            ).strip(),
            kp_id=kp_id,
            topic_name=raw_kp_name,
        )
    )
    why_invent = board_norm_fn(
        _sanitize_feynman_pitfall(
            str(feynman.get("why_invent_zh") or "为了把复杂条件转化为可计算的结构关系。").strip(),
            kp_id=kp_id,
            topic_name=raw_kp_name,
        )
    )
    boundary = board_norm_fn(
        _sanitize_feynman_pitfall(
            str(
                feynman.get("boundary_counterexample_zh")
                or "注意前提假设与定义域边界，切勿无条件套用结论。"
            ).strip(),
            kp_id=kp_id,
            topic_name=raw_kp_name,
        )
    )
    pitfalls = [
        board_norm_fn(
            _sanitize_feynman_pitfall(
                str(p.get("tip_zh") or "").strip(),
                kp_id=kp_id,
                topic_name=raw_kp_name,
            )
        )
        for p in (feynman.get("top3_pitfalls_zh") or ())
        if isinstance(p, Mapping) and str(p.get("tip_zh") or "").strip()
    ] or ["先检查公式适用前提，再代值化简。"]

    branches = [b for b in (tree.get("step_branches") or ()) if isinstance(b, Mapping)]
    step_md_lines = [
        f"- **{b.get('step_id') or '步骤'}**：{b.get('why_this_step_zh') or b.get('everyday_analogy_zh') or ''}"
        for b in branches[:3]
        if (b.get("why_this_step_zh") or b.get("everyday_analogy_zh"))
    ]
    step_md = board_norm_fn(
        "\n".join(step_md_lines)
        if step_md_lines
        else f"1. 识别已知条件与目标量\n2. 套用「{kp_name}」核心关系并验证边界"
    )

    contrast_spec = _normalize_micro_chart_spec(
        ContrastPairCardSpec(
            title_zh=f"{kp_name} · 正误对照",
            left=ContrastSideSpec(heading="正确直觉", tone="ok", bullets=[intuition, why_invent]),
            right=ContrastSideSpec(
                heading="高频易错", tone="risk", bullets=[boundary, *pitfalls[:2]]
            ),
        ),
        is_chem=is_chem,
    )

    f1_blocks: list[WhiteboardBlock] = [
        ConceptHeadingBlock(id="f1_head", title=kp_name, subtitle="核心直觉与引入动机"),
        BoardMarkdownBlock(
            id="f1_board",
            markdown=board_norm_fn(f"{intuition}\n\n**为什么需要它**：{why_invent}"),
            tone="analogy",
        ),
    ]
    diag_block: DiagramSvgBlock | None = None
    if kit_block is not None:
        f1_blocks.append(kit_block)
    elif diag_rec and str(diag_rec.get("rendered_svg") or "").strip():
        diag_cap = (
            board_norm_fn(_clean_student_heading(diag_rec.get("name_zh") or raw_kp_name)) or kp_name
        )
        diag_block = DiagramSvgBlock(
            id="f1_diag",
            svg=str(diag_rec["rendered_svg"]),
            caption=diag_cap,
            source_id=str(diag_rec.get("problem_id") or kp_id),
        )
        f1_blocks.append(diag_block)

    f2_blocks: list[WhiteboardBlock] = [
        ConceptHeadingBlock(id="f2_head", title=f"{kp_name} · 推导主线", subtitle="分步拆解"),
        BoardMarkdownBlock(id="f2_board", markdown=step_md, tone="neutral"),
    ]

    f3_blocks: list[WhiteboardBlock] = [
        ConceptHeadingBlock(id="f3_head", title=f"{kp_name} · 边界与易错点", subtitle="条件核验"),
        BoardMarkdownBlock(
            id="f3_board",
            markdown=board_norm_fn(
                f"**失效边界**：{boundary}\n\n" + "\n".join(f"- {p}" for p in pitfalls)
            ),
            tone="pitfall",
        ),
        MicroChartBlock(
            id="f3_chart",
            chart_type="contrast_pair_card",
            title_zh=contrast_spec.title_zh,
            normalized_spec=contrast_spec,
        ),
    ]

    qc_id = f"{kp_id}:f4:qc"
    qc_prompt = board_norm_fn(f"用一句话说明「{kp_name}」最关键的成立前提或易错边界是什么？")
    f4_blocks: list[WhiteboardBlock] = [
        ConceptHeadingBlock(id="f4_head", title=f"{kp_name} · 边界核验与自检", subtitle=""),
        BoardMarkdownBlock(
            id="f4_board",
            markdown=board_norm_fn(f"- **成立边界**：{boundary}\n- **高频避坑**：{pitfalls[0]}"),
            tone="neutral",
        ),
        QuickCheckAnchorBlock(id="f4_qc_anchor", check_id=qc_id, prompt=qc_prompt),
    ]
    qc_spec = WhiteboardQuickCheckSpec(
        check_id=qc_id,
        kc_id=kp_id,
        question_zh=qc_prompt,
        expected_answer_canonical=pitfalls[0],
        accepted_variants=[pitfalls[0], boundary, intuition],
        sympy_expr=None,
        praise_zh=board_norm_fn("抓住了核心前提，可以进入全屏闯关练习了。"),
        gentle_nudge_zh=board_norm_fn("提示：回忆一下这个知识点在什么条件下容易失效？"),
        must_include_any=[[w for w in ("边界", "条件", "前提", "定义域", "守恒")]]
        if not pitfalls
        else [],
        anchor_frame_id="f4",
        anchor_block_id="f4_board",
    )

    frames = [
        WhiteboardLessonFrame(
            frame_id="f1",
            frame_index=1,
            lesson_phase="p1_hook",
            keypoint_zh="直觉与引入动机",
            blocks=f1_blocks,
            narration=_build_narration(
                f"我们先看 {raw_kp_name} 的直觉。{intuition}",
                raw_subtitle=f"我们先看 {kp_name} 的直觉。{intuition}",
                frame_id="f1",
                block_id="f1_board",
                is_chem=is_chem,
            ),
        ),
        WhiteboardLessonFrame(
            frame_id="f2",
            frame_index=2,
            lesson_phase="p2_build",
            keypoint_zh="关键推导步骤",
            blocks=f2_blocks,
            narration=_build_narration(
                "接下来看核心推导步骤，理清每一步为什么要这样做。",
                frame_id="f2",
                block_id="f2_board",
                is_chem=is_chem,
            ),
        ),
        WhiteboardLessonFrame(
            frame_id="f3",
            frame_index=3,
            lesson_phase="p2_build",
            keypoint_zh="边界与防踩坑",
            blocks=f3_blocks,
            narration=_build_narration(
                f"做题最容易忽略的是边界条件。{boundary}",
                raw_subtitle=f"做题最容易忽略的是边界条件。{boundary}",
                frame_id="f3",
                block_id="f3_board",
                is_chem=is_chem,
            ),
        ),
        WhiteboardLessonFrame(
            frame_id="f4",
            frame_index=4,
            lesson_phase="p3_l0_demo",
            keypoint_zh="快速自检收尾",
            blocks=f4_blocks,
            narration=_build_narration(
                "完成下面这个小检查，就能自信进入全屏闯关。", frame_id="f4", block_id="f4_board"
            ),
            quick_check=qc_spec,
        ),
    ]

    persistent_visual: KitLabBlock | DiagramSvgBlock | MicroChartBlock | None = None
    if kit_block is not None:
        persistent_visual = kit_block.model_copy(update={"id": "persistent_kit"})
    elif diag_block is not None:
        persistent_visual = diag_block.model_copy(update={"id": "persistent_diag"})
    else:
        persistent_visual = MicroChartBlock(
            id="persistent_chart",
            chart_type="contrast_pair_card",
            title_zh=contrast_spec.title_zh,
            normalized_spec=contrast_spec,
        )

    pinned_lab = _resolve_pinned_lab(persistent_visual, frames)
    return WhiteboardLessonDeck(
        deck_id=f"deck:{path_id or 'offline'}:{kp_id}",
        path_id=path_id,
        kp_id=kp_id,
        topic_id=topic_id or str(feynman.get("topic_id") or "") or None,
        subject_id=subject_id or str(feynman.get("subject_id") or "") or None,
        source_mode="offline_compiled",
        total_frames=len(frames),
        frames=frames,
        estimated_minutes=max(
            1.0, round(sum(f.narration.duration_ms for f in frames) / 60000.0, 1)
        ),
        persistent_visual=persistent_visual,
        pinned_lab=pinned_lab,
        feynman_intuition_zh=_resolve_feynman_intuition(feynman, fallback=intuition),
        suggested_questions_zh=_build_suggested_questions(raw_kp_name, feynman),
    )


def _compile_source_c(
    *,
    kp_id: str,
    path_id: str,
    progress: LearningProgress,
    source_mode: Literal["local_tutor_stream", "cloud_llm_stream"] = "local_tutor_stream",
) -> WhiteboardLessonDeck:
    target_mod = None
    target_kp = None
    for mod in progress.modules:
        for kp in mod.knowledge_points:
            if kp.id == kp_id or kp.atlas_kc_id == kp_id:
                target_mod = mod
                target_kp = kp
                break
        if target_kp is not None:
            break

    raw_kp_title = (
        _clean_student_heading(target_kp.name if target_kp is not None else kp_id) or kp_id
    )
    kp_title = _normalize_board_katex(raw_kp_title) or raw_kp_title
    kp_desc = _normalize_board_katex(
        str(getattr(target_kp, "description", "") or "")
        or (target_mod.objective if target_mod is not None else "")
        or raw_kp_title
    )
    slices = list(getattr(target_mod, "source_slices", ()) or ()) if target_mod is not None else []
    first_slice = slices[0] if slices else None
    page_no = int(getattr(first_slice, "locator_from", 1) or 1) if first_slice is not None else 1
    mat_id = str(getattr(first_slice, "material_id", "") or "") if first_slice is not None else ""
    citation = CitationAnchor(label=f"[p.{page_no}]", material_id=mat_id, page=page_no)

    contrast_spec = _normalize_micro_chart_spec(
        ContrastPairCardSpec(
            title_zh=f"{kp_title} · 原书重点对照",
            left=ContrastSideSpec(
                heading=f"原书核心要点 [p.{page_no}]", tone="info", bullets=[kp_desc]
            ),
            right=ContrastSideSpec(
                heading="自检抓手",
                tone="ok",
                bullets=["能用自己的话复述定义与适用条件", "能独立完成 1 道对应例题"],
            ),
        )
    )
    qc_id = f"{kp_id}:f3:qc"
    qc_prompt = _normalize_board_katex(
        f"结合原书 [p.{page_no}]，概括「{kp_title}」的核心结论或适用条件。"
    )

    frames = [
        WhiteboardLessonFrame(
            frame_id="f1",
            frame_index=1,
            lesson_phase="p1_hook",
            keypoint_zh="原书核心定位",
            blocks=[
                ConceptHeadingBlock(
                    id="f1_head",
                    title=kp_title,
                    subtitle=f"对应教材片段 [p.{page_no}]",
                    citation=citation,
                ),
                BoardMarkdownBlock(
                    id="f1_board",
                    markdown=_normalize_board_katex(f"**核心目标**：{kp_desc}"),
                    tone="analogy",
                ),
            ],
            narration=_build_narration(
                f"这一节我们学习 {raw_kp_title}，对应原书第 {page_no} 页。",
                frame_id="f1",
                block_id="f1_board",
            ),
        ),
        WhiteboardLessonFrame(
            frame_id="f2",
            frame_index=2,
            lesson_phase="p2_build",
            keypoint_zh="重点结构对照",
            blocks=[
                ConceptHeadingBlock(
                    id="f2_head", title=f"{kp_title} · 结构化拆解", citation=citation
                ),
                BoardMarkdownBlock(id="f2_board", markdown=kp_desc, tone="neutral"),
                MicroChartBlock(
                    id="f2_chart",
                    chart_type="contrast_pair_card",
                    title_zh=contrast_spec.title_zh,
                    normalized_spec=contrast_spec,
                ),
            ],
            narration=_build_narration(
                f"把原书第 {page_no} 页的叙述拆成概念要点和自检抓手两部分。",
                frame_id="f2",
                block_id="f2_board",
            ),
        ),
        WhiteboardLessonFrame(
            frame_id="f3",
            frame_index=3,
            lesson_phase="p3_l0_demo",
            keypoint_zh="课中轻测收尾",
            blocks=[
                ConceptHeadingBlock(
                    id="f3_head", title=f"{kp_title} · 15 秒自检", citation=citation
                ),
                BoardMarkdownBlock(
                    id="f3_board",
                    markdown=f"回忆第 {page_no} 页的核心条件后，尝试完成下方轻测。",
                    tone="neutral",
                ),
                QuickCheckAnchorBlock(id="f3_qc_anchor", check_id=qc_id, prompt=qc_prompt),
            ],
            narration=_build_narration(
                "试着用自己的话回答下面的小问题，然后进入练习。", frame_id="f3", block_id="f3_board"
            ),
            quick_check=WhiteboardQuickCheckSpec(
                check_id=qc_id,
                kc_id=kp_id,
                question_zh=qc_prompt,
                expected_answer_canonical=kp_desc,
                accepted_variants=[kp_title, kp_desc],
                praise_zh=_normalize_board_katex("梳理得很清晰！"),
                gentle_nudge_zh=_normalize_board_katex(
                    f"可以再看一眼原书第 {page_no} 页的关键定义。"
                ),
                anchor_frame_id="f3",
                anchor_block_id="f3_board",
            ),
        ),
    ]
    return WhiteboardLessonDeck(
        deck_id=f"deck:{path_id}:{kp_id}",
        path_id=path_id,
        kp_id=kp_id,
        topic_id=target_mod.id if target_mod is not None else None,
        subject_id=progress.atlas_subject_id or "general",
        source_mode=source_mode,
        total_frames=len(frames),
        frames=frames,
        estimated_minutes=max(
            1.0, round(sum(f.narration.duration_ms for f in frames) / 60000.0, 1)
        ),
        persistent_visual=MicroChartBlock(
            id="persistent_chart",
            chart_type="contrast_pair_card",
            title_zh=contrast_spec.title_zh,
            normalized_spec=contrast_spec,
        ),
        feynman_intuition_zh=kp_desc,
        suggested_questions_zh=_build_suggested_questions(raw_kp_title),
    )


def enrich_whiteboard_deck_audio(deck: WhiteboardLessonDeck) -> WhiteboardLessonDeck:
    """Attach local ``.opus`` clip URLs from ``whiteboard-audio-1212`` when resolved on disk."""
    base_probe = resolve_asset_path(
        "whiteboard-audio-1212",
        forge_relpath="s2e_multimodal_v3_and_classroom/whiteboard_audio_1212",
        install_dir_rel="model_cache/whiteboard_audio/v1",
    )
    if not base_probe.get("resolved"):
        return deck

    from deeptutor.services.voice.local_packs import resolve_audio_clip_candidates

    subj = str(deck.subject_id or "").strip()
    is_intl = subj.startswith("intl_") or str(deck.kp_id or "").startswith("intl_")
    lang = "en" if is_intl else "zh"

    for frame in deck.frames:
        candidates = resolve_audio_clip_candidates(
            subject_id=subj,
            topic_id=str(deck.topic_id or "").strip(),
            course_id=subj if is_intl else "",
            kc_id=deck.kp_id,
            frame_index=frame.frame_index,
            lang=lang,
        )
        for cand in candidates:
            hit = resolve_asset_path(
                "whiteboard-audio-1212",
                forge_relpath="s2e_multimodal_v3_and_classroom/whiteboard_audio_1212",
                install_dir_rel="model_cache/whiteboard_audio/v1",
                relpath=cand,
            )
            if hit.get("resolved") and hit.get("path") is not None:
                parts = [p for p in cand.split("/") if p]
                if len(parts) >= 2 and parts[0] == "intl" and len(parts) >= 3:
                    rel_subject, rel_filename = parts[1], parts[-1]
                elif len(parts) >= 2:
                    rel_subject, rel_filename = parts[0], parts[-1]
                else:
                    rel_subject = subj or ("intl_en" if is_intl else "general")
                    rel_filename = parts[0]
                frame.narration.audio_url = (
                    f"/api/mastery-paths/whiteboard-audio/{rel_subject}/{rel_filename}"
                )
                frame.narration.tts_fallback_mode = "opus_pack"
                break
    return deck


_INTL_TEXT_ELEM_RE = re.compile(r"(<text\b[^>]*>)([\s\S]*?)(</text>)", re.IGNORECASE)
_INTL_TEXT_ARITH_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(\d+(?:\.\d+)?(?:\s*[+\-*/]\s*\d+(?:\.\d+)?)+)"
    r"(?![A-Za-z0-9_.])"
)


def _resolve_intl_diagram_params(param_spec: Mapping[str, Any] | None) -> dict[str, int | float]:
    """Select constraint-safe positive defaults from ``problem_spec.param_spec``.

    Prefers ``max`` (respecting ``exclude``) so dimension differences such as
    ``a - r`` / ``b - r`` stay non-negative (e.g. ``intl_mit_linalg.u02.k06``).
    """
    resolved: dict[str, int | float] = {}
    if not isinstance(param_spec, Mapping):
        return resolved
    for raw_key, raw_spec in param_spec.items():
        key = str(raw_key or "").strip()
        if not key or not isinstance(raw_spec, Mapping):
            continue
        raw_excl = raw_spec.get("exclude")
        excl = set(raw_excl) if isinstance(raw_excl, (list, tuple, set)) else set()
        lo = raw_spec.get("min")
        hi = raw_spec.get("max")
        picked: int | float | None = None
        for cand in (hi, lo):
            if (
                isinstance(cand, (int, float))
                and not isinstance(cand, bool)
                and math.isfinite(float(cand))
                and cand not in excl
            ):
                picked = cand
                break
        if (
            picked is None
            and isinstance(lo, (int, float))
            and isinstance(hi, (int, float))
            and not isinstance(lo, bool)
            and not isinstance(hi, bool)
        ):
            if isinstance(lo, int) and isinstance(hi, int):
                for step in range(hi, lo - 1, -1):
                    if step not in excl:
                        picked = step
                        break
            if picked is None:
                mid = (float(lo) + float(hi)) / 2.0
                if math.isfinite(mid) and mid not in excl:
                    picked = mid
        if picked is not None:
            if (
                isinstance(picked, float)
                and picked.is_integer()
                and isinstance(lo, int)
                and isinstance(hi, int)
            ):
                resolved[key] = int(picked)
            elif isinstance(picked, float):
                resolved[key] = round(picked, 4)
            else:
                resolved[key] = picked
    return resolved


def _safe_eval_arith_ast(node: ast.AST, depth: int = 0) -> float:
    """Evaluate a restricted numeric AST (+, -, *, /, unary +/-) without ``eval()``."""
    if depth > 12:
        raise ValueError("AST depth limit exceeded")
    if isinstance(node, ast.Expression):
        return _safe_eval_arith_ast(node.body, depth + 1)
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    ):
        val = float(node.value)
        if not math.isfinite(val):
            raise ValueError("Non-finite constant")
        return val
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        operand = _safe_eval_arith_ast(node.operand, depth + 1)
        return operand if isinstance(node.op, ast.UAdd) else -operand
    if isinstance(node, ast.BinOp):
        left = _safe_eval_arith_ast(node.left, depth + 1)
        right = _safe_eval_arith_ast(node.right, depth + 1)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if abs(right) < 1e-12:
                raise ValueError("Division by zero")
            return left / right
    raise ValueError("Unsupported AST node")


def _eval_svg_text_arithmetic(text_inner: str) -> str:
    """Safely simplify constant numeric arithmetic inside SVG ``<text>`` nodes."""

    def _replace(match: re.Match[str]) -> str:
        expr = match.group(1).strip()
        try:
            tree = ast.parse(expr, mode="eval")
            val = _safe_eval_arith_ast(tree)
        except Exception:  # noqa: BLE001
            return match.group(0)
        if not math.isfinite(val) or abs(val) >= 1e9:
            return match.group(0)
        if abs(val - round(val)) < 1e-9:
            return str(int(round(val)))
        return f"{val:.4g}"

    return _INTL_TEXT_ARITH_RE.sub(_replace, text_inner)


def _instantiate_intl_diagram_svg(raw_diag: str, param_spec: Mapping[str, Any] | None) -> str:
    """Instantiate an international ``diagram_svg`` safely and run L1 visual quality gate."""
    if not raw_diag:
        return ""
    params = _resolve_intl_diagram_params(param_spec)
    prepared = raw_diag
    if params:
        # Turn implicit coefficient multiplication like `2{a}` into `2*{a}` before substitution
        for key in params:
            prepared = re.sub(
                rf"(?<=\d)\{{{re.escape(key)}\}}",
                f"*{{{key}}}",
                prepared,
            )
    try:
        rendered = offline_tutor_store.instantiate_diagram_v2_svg(
            prepared,
            params=params or None,
        )
    except ValueError:
        return ""
    if not rendered:
        return ""
    rendered = _INTL_TEXT_ELEM_RE.sub(
        lambda m: f"{m.group(1)}{_eval_svg_text_arithmetic(m.group(2))}{m.group(3)}",
        rendered,
    )
    ok, _ = offline_tutor_store.validate_diagram_v2_visual_quality(rendered)
    return rendered if ok else ""


def _resolve_intl_kit_lab_block(
    vb: Mapping[str, Any] | None,
    *,
    kc_id: str,
    block_id: str,
    title: str,
) -> KitLabBlock | None:
    """Compile an English-localized ``KitLabBlock`` (< 65,536 B) from an international binding."""
    if not isinstance(vb, Mapping):
        return None
    engine = str(vb.get("engine") or "").strip()
    template_id = str(vb.get("template_id") or "").strip()
    scene_id = str(vb.get("scene_id") or "").strip()
    raw_params = (
        vb.get("param_overrides") if engine == "lucern_geom_v1" else vb.get("default_params")
    )
    if not isinstance(raw_params, Mapping):
        raw_params = vb.get("default_params")
    default_params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
    clean_params: dict[str, str | int | float | bool | None] = {
        str(k): v
        for k, v in default_params.items()
        if isinstance(v, (str, int, float, bool)) or v is None
    }
    try:
        from deeptutor.learning.atlas.html_templates import (
            TEMPLATE_BUILDERS,
            render_visualizer_template,
        )
        from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
        from deeptutor.learning.atlas.kit_v2.i18n_en import localize_geom_scene, localize_kit_html
        from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene

        if engine == "lucern_geom_v1" and scene_id:
            scene = get_geom_scene(scene_id)
            if scene is None:
                return None
            loc_scene = localize_geom_scene(scene)
            if loc_scene.get("engine") == "euclid2d" and not loc_scene.get("sandbox_tools"):
                loc_scene["sandbox_tools"] = ["segment", "perp", "parallel", "measure"]
            geom_html = render_geom_scene_html(
                loc_scene,
                overrides=clean_params or None,
                kc_id=kc_id,
                lang="en",
            )
            if len(geom_html.encode("utf-8")) >= 65_536 or not _passes_kit_html_guard(geom_html):
                return None
            geom_html = _enhance_whiteboard_kit_html(geom_html)
            keyframes = _build_default_step_keyframes(
                loc_scene,
                template_id=template_id or scene_id,
                scene_id=scene_id,
                default_params=clean_params,
            )
            return KitLabBlock(
                id=block_id,
                template_id=template_id or scene_id,
                scene_id=scene_id,
                params=clean_params,
                step_keyframes=keyframes,
                title=title or kc_id,
                html=geom_html,
            )

        if engine == "html_kit_v2" and template_id and template_id in TEMPLATE_BUILDERS:
            html = render_visualizer_template(
                template_id,
                default_params,
                kc_id=kc_id,
                lang="en",
            )
            html = localize_kit_html(html, template_id)
            if len(html.encode("utf-8")) >= 65_536 or not _passes_kit_html_guard(html):
                return None
            html = _enhance_whiteboard_kit_html(html)
            keyframes = _build_default_step_keyframes(
                None,
                template_id=template_id,
                scene_id="",
                default_params=clean_params,
            )
            return KitLabBlock(
                id=block_id,
                template_id=template_id,
                scene_id="",
                params=clean_params,
                step_keyframes=keyframes,
                title=title or kc_id,
                html=html,
            )
    except Exception:
        return None
    return None


def compile_international_whiteboard_deck(kc_id: str) -> WhiteboardLessonDeck | None:
    """Compile a bilingual ``WhiteboardLessonDeck`` from ``international_bilingual/``."""
    clean_kc = str(kc_id or "").strip()
    if not clean_kc:
        return None
    record = offline_tutor_store.get_international_whiteboard(clean_kc)
    if not isinstance(record, Mapping):
        return None

    course_id = str(record.get("course_id") or "").strip()
    unit_id = str(record.get("unit_id") or "").strip() or None
    kc_en = str(record.get("kc_en") or clean_kc).strip()
    course_en = str(record.get("course_en") or "").strip()
    unit_en = str(record.get("unit_en") or "").strip()
    en_topic_label = kc_en
    en_subtitle_raw = (
        f"{course_en} · {unit_en}" if (course_en and unit_en) else (course_en or unit_en)
    )
    en_subtitle = (
        _normalize_board_katex(_clean_student_heading(en_subtitle_raw)) if en_subtitle_raw else ""
    )

    anatomy_raw = record.get("formula_anatomy_card")
    anatomy_title_hint = (
        str(anatomy_raw.get("title_en") or "").strip() if isinstance(anatomy_raw, Mapping) else ""
    )
    if not anatomy_title_hint and isinstance(anatomy_raw, Mapping):
        cand_a_t = str(anatomy_raw.get("title_zh") or "").strip()
        if cand_a_t and not _CJK_RE.search(cand_a_t):
            anatomy_title_hint = cand_a_t
    anatomy_spec = (
        _normalize_micro_chart_spec(
            MicroChartDataNormalizer.normalize(
                {
                    "chart_type": "formula_anatomy_card",
                    "data": anatomy_raw,
                    "title_en": anatomy_title_hint,
                },
                title_zh=f"{en_topic_label} · Formula Anatomy",
                lang="en",
            )
        )
        if isinstance(anatomy_raw, Mapping)
        else None
    )
    dmc_raw = record.get("declarative_micro_chart")
    dmc_title_hint = ""
    if isinstance(dmc_raw, Mapping):
        dmc_title_hint = str(dmc_raw.get("title_en") or "").strip()
        if not dmc_title_hint:
            cand_d_t = str(dmc_raw.get("title_zh") or "").strip()
            if cand_d_t and not _CJK_RE.search(cand_d_t):
                dmc_title_hint = cand_d_t
    dmc_spec = (
        _normalize_micro_chart_spec(
            MicroChartDataNormalizer.normalize(
                dmc_raw,
                title_zh=dmc_title_hint or f"{en_topic_label} · Micro Chart",
                lang="en",
            )
        )
        if isinstance(dmc_raw, Mapping)
        else None
    )
    dmc_chart_type: MicroChartKind = dmc_spec.kind if dmc_spec is not None else "contrast_pair_card"

    raw_diag = str(record.get("diagram_svg") or "").strip()
    raw_problem_spec = record.get("problem_spec")
    param_spec = (
        raw_problem_spec.get("param_spec") if isinstance(raw_problem_spec, Mapping) else None
    )
    diag_svg = _instantiate_intl_diagram_svg(raw_diag, param_spec)
    raw_vb = record.get("visualizer_binding")
    kit_block = _resolve_intl_kit_lab_block(
        raw_vb if isinstance(raw_vb, Mapping) else None,
        kc_id=clean_kc,
        block_id="f1_kit",
        title=_normalize_board_katex(_clean_student_heading(kc_en)) or kc_en,
    )
    if kit_block is not None and kit_block.scene_id and anatomy_spec is not None:
        anatomy_spec = _apply_byrne_refs_to_anatomy(anatomy_spec, kit_block.scene_id)

    raw_frames = [f for f in (record.get("frames") or ()) if isinstance(f, Mapping)]
    feynman = record.get("feynman_card") if isinstance(record.get("feynman_card"), Mapping) else {}
    if not raw_frames:
        raw_int = str(feynman.get("intuition_30s_en") or "").strip()
        if not raw_int:
            cand_int = str(feynman.get("intuition_30s_zh") or "").strip()
            if cand_int and not _CJK_RE.search(cand_int):
                raw_int = cand_int
        intuition = raw_int or kc_en
        raw_frames = [
            {
                "frame_index": 1,
                "keypoint_en": en_topic_label,
                "board_markdown_en": f"### {en_topic_label}\n\n{intuition}",
                "spoken_narration_en": intuition,
            }
        ]

    frames_out: list[WhiteboardLessonFrame] = []
    total = len(raw_frames)
    chart_target_idx = 2 if total >= 2 else 1

    for idx, rf in enumerate(raw_frames, start=1):
        frame_id = str(rf.get("frame_id") or f"f{idx}").strip()
        if idx == 1:
            phase: LessonPhaseLiteral = "p1_hook"
        elif idx == total:
            phase = "p3_l0_demo"
        else:
            phase = "p2_build"

        raw_kp = str(rf.get("keypoint_en") or "").strip()
        if not raw_kp:
            cand_kp = str(rf.get("heading_zh") or "").strip()
            raw_kp = cand_kp if (cand_kp and not _CJK_RE.search(cand_kp)) else en_topic_label
        heading_title = _normalize_board_katex(_clean_student_heading(raw_kp) or en_topic_label)
        keypoint_zh = (
            heading_title
            if len(heading_title) <= 48
            else _truncate_preserving_math(heading_title, 48)
        )
        raw_bm = str(
            rf.get("board_markdown_en") or rf.get("board_markdown") or heading_title
        ).strip()
        if _CJK_RE.search(raw_bm):
            raw_bm = _INTL_CJK_PAREN_RE.sub("", raw_bm).strip()
        raw_bm = _convert_latex_lists_to_markdown(raw_bm)
        board_md = _normalize_board_katex(_clean_board_markdown_headings(raw_bm))
        board_id = f"{frame_id}_board"

        blocks: list[WhiteboardBlock] = [
            ConceptHeadingBlock(
                id=f"{frame_id}_head",
                title=heading_title,
                subtitle=en_subtitle,
            ),
        ]
        if idx == 1 and anatomy_spec is not None:
            blocks.append(
                MicroChartBlock(
                    id=f"{frame_id}_anatomy",
                    chart_type="formula_anatomy_card",
                    title_zh=anatomy_spec.title_zh,
                    normalized_spec=anatomy_spec,
                )
            )
        blocks.append(BoardMarkdownBlock(id=board_id, markdown=board_md, tone="neutral"))
        if idx == chart_target_idx and dmc_spec is not None:
            blocks.append(
                MicroChartBlock(
                    id=f"{frame_id}_chart",
                    chart_type=dmc_chart_type,
                    title_zh=dmc_spec.title_zh,
                    normalized_spec=dmc_spec,
                )
            )
        if idx == 1 and kit_block is not None:
            blocks.append(
                KitLabBlock(
                    id=f"{frame_id}_kit",
                    template_id=kit_block.template_id,
                    scene_id=kit_block.scene_id,
                    params=kit_block.params,
                    step_keyframes=list(kit_block.step_keyframes),
                    title=kit_block.title,
                    html=kit_block.html,
                )
            )
        if idx == 1 and diag_svg:
            blocks.append(
                DiagramSvgBlock(
                    id=f"{frame_id}_diag",
                    svg=diag_svg,
                    caption=en_topic_label,
                    source_id=clean_kc,
                )
            )

        qc_spec: WhiteboardQuickCheckSpec | None = None
        raw_qc = rf.get("quick_check")
        if isinstance(raw_qc, Mapping):
            raw_q = str(raw_qc.get("question_en") or "").strip()
            if not raw_q:
                cand_q = str(raw_qc.get("question_zh") or "").strip()
                raw_q = cand_q if not _CJK_RE.search(cand_q) else ""
            q_text = _normalize_board_katex(raw_q)
            if q_text:
                check_id = str(raw_qc.get("check_id") or f"{clean_kc}:{frame_id}:qc").strip()
                raw_sympy = raw_qc.get("sympy_expr")
                sympy_str = (
                    str(raw_sympy).strip()
                    if raw_sympy is not None and str(raw_sympy).strip() not in {"", "None", "null"}
                    else None
                )
                blocks.append(
                    QuickCheckAnchorBlock(
                        id=f"{frame_id}_qc_anchor",
                        check_id=check_id,
                        prompt=q_text,
                    )
                )
                raw_praise = str(raw_qc.get("praise_en") or "").strip()
                if not raw_praise:
                    cand_p = str(raw_qc.get("praise_zh") or "").strip()
                    raw_praise = cand_p if (cand_p and not _CJK_RE.search(cand_p)) else "Great job!"
                raw_nudge = str(raw_qc.get("gentle_nudge_en") or "").strip()
                if not raw_nudge:
                    cand_n = str(raw_qc.get("gentle_nudge_zh") or "").strip()
                    raw_nudge = cand_n if not _CJK_RE.search(cand_n) else ""
                qc_spec = WhiteboardQuickCheckSpec(
                    check_id=check_id,
                    kc_id=clean_kc,
                    question_zh=q_text,
                    expected_answer_canonical=str(
                        raw_qc.get("expected_answer_canonical") or ""
                    ).strip(),
                    accepted_variants=[
                        str(v).strip()
                        for v in (raw_qc.get("accepted_variants") or ())
                        if str(v).strip()
                    ],
                    sympy_expr=sympy_str,
                    praise_zh=_normalize_board_katex(raw_praise),
                    gentle_nudge_zh=_normalize_board_katex(raw_nudge),
                    anchor_frame_id=frame_id,
                    anchor_block_id=board_id,
                )

        raw_nar = str(rf.get("spoken_narration_en") or "").strip()
        if not raw_nar:
            cand_nar = str(rf.get("spoken_narration_zh") or "").strip()
            raw_nar = cand_nar if not _CJK_RE.search(cand_nar) else ""
        narration = _build_narration(
            raw_nar or heading_title,
            frame_id=frame_id,
            block_id=board_id,
            raw_duration_ms=rf.get("duration_ms"),
            lang="en",
        )
        frames_out.append(
            WhiteboardLessonFrame(
                frame_id=frame_id,
                frame_index=idx,
                lesson_phase=phase,
                keypoint_zh=keypoint_zh,
                blocks=blocks,
                narration=narration,
                quick_check=qc_spec,
            )
        )

    persistent_visual: KitLabBlock | DiagramSvgBlock | MicroChartBlock | None = None
    if kit_block is not None:
        persistent_visual = kit_block.model_copy(update={"id": "persistent_kit"})
    elif diag_svg:
        persistent_visual = DiagramSvgBlock(
            id="persistent_diag",
            svg=diag_svg,
            caption=en_topic_label,
            source_id=clean_kc,
        )
    elif anatomy_spec is not None:
        persistent_visual = MicroChartBlock(
            id="persistent_anatomy",
            chart_type="formula_anatomy_card",
            title_zh=anatomy_spec.title_zh,
            normalized_spec=anatomy_spec,
        )
    elif dmc_spec is not None:
        persistent_visual = MicroChartBlock(
            id="persistent_chart",
            chart_type=dmc_chart_type,
            title_zh=dmc_spec.title_zh,
            normalized_spec=dmc_spec,
        )

    pinned_lab = _resolve_pinned_lab(persistent_visual, frames_out)
    total_ms = sum(f.narration.duration_ms for f in frames_out)
    deck = WhiteboardLessonDeck(
        deck_id=f"deck:international:{clean_kc}",
        path_id="international",
        kp_id=clean_kc,
        topic_id=unit_id,
        subject_id=course_id or None,
        source_mode="offline_s2d_a3",
        total_frames=len(frames_out),
        frames=frames_out,
        estimated_minutes=max(1.0, round(total_ms / 60000.0, 1)),
        persistent_visual=persistent_visual,
        pinned_lab=pinned_lab,
        feynman_intuition_zh=_resolve_feynman_intuition(feynman, fallback=kc_en, is_intl=True),
        suggested_questions_zh=_build_suggested_questions(kc_en, feynman, is_intl=True),
    )
    _log_whiteboard_svg_conflicts(deck, language="en")
    return enrich_whiteboard_deck_audio(deck)


def restore_whiteboard_progress(
    deck: WhiteboardLessonDeck, progress: LearningProgress | None
) -> WhiteboardLessonDeck:
    familiar, last = 0.0, None
    if progress is not None and progress.book_id == deck.path_id:
        familiar = min(1.0, max(0.0, progress.familiar_progress.get(deck.kp_id, 0.0)))
        version = progress.whiteboard_deck_ids.get(deck.kp_id)
        candidate = progress.whiteboard_last_frame.get(deck.kp_id)
        if version in (None, deck.deck_id) and any(f.frame_id == candidate for f in deck.frames):
            last = candidate
    return deck.model_copy(update={"familiar_progress": familiar, "last_frame_id": last})


def _log_whiteboard_svg_conflicts(
    deck: WhiteboardLessonDeck,
    *,
    language: str = "zh",
) -> None:
    """Log deterministic 2D SVG layout conflicts when a compiled deck contains diagram_svg blocks."""
    has_svg_blocks = (
        deck.persistent_visual is not None
        and getattr(deck.persistent_visual, "kind", "") == "diagram_svg"
    ) or any(
        getattr(block, "kind", "") == "diagram_svg"
        for frame in deck.frames
        for block in frame.blocks
    )
    if not has_svg_blocks:
        return
    audit = audit_whiteboard_deck_layout_conflicts(deck, language=language)
    if audit["conflict_count"] > 0:
        wb_logger.info(
            "Whiteboard 2D SVG layout conflicts for kp=%s (%d conflicts across %d blocks)",
            deck.kp_id,
            audit["conflict_count"],
            len(audit["by_block"]),
        )


def _versioned_deck(
    deck: WhiteboardLessonDeck, progress: LearningProgress | None
) -> WhiteboardLessonDeck:
    _log_whiteboard_svg_conflicts(deck, language="zh")
    # No per-user resume data or machine-dependent audio URLs in the content identity.
    content = deck.model_dump_json(
        exclude={
            "deck_id": True,
            "last_frame_id": True,
            "familiar_progress": True,
            "frames": {"__all__": {"narration": {"audio_url", "tts_fallback_mode"}}},
        }
    )
    digest = hashlib.sha256(content.encode()).hexdigest()[:32]
    deck = deck.model_copy(update={"deck_id": f"deck:{digest}"})
    return restore_whiteboard_progress(deck, progress)


def compile_whiteboard_deck(
    kp_id: str,
    *,
    path_id: str = "",
    progress: LearningProgress | None = None,
    topic_id: str = "",
    subject_id: str = "",
    stream_mode: Literal["local_tutor_stream", "cloud_llm_stream"] = "local_tutor_stream",
) -> WhiteboardLessonDeck:
    """Compile a unified 3-source WhiteboardLessonDeck for ``kp_id`` (0 exceptions)."""
    clean_kp = str(kp_id or "").strip()
    clean_topic = str(topic_id or "").strip()
    clean_subj = str(
        subject_id or (progress.atlas_subject_id if progress is not None else "") or ""
    ).strip()

    # Source A: hydrated Stage 2D-A3 pre-baked frames (0-API)
    prebaked = offline_tutor_store.get_whiteboard_frames(clean_kp)
    if prebaked is None and clean_topic:
        prebaked = offline_tutor_store.get_whiteboard_frames(clean_topic)
    if isinstance(prebaked, Mapping) and prebaked.get("frames"):
        deck = _compile_source_a(
            prebaked,
            kp_id=clean_kp,
            path_id=path_id,
            topic_id=clean_topic,
            subject_id=clean_subj,
        )
        from deeptutor.learning.whiteboard_lab_scope import scope_pinned_lab

        # Initial visibility is a layout preference. It must not invalidate
        # saved offline progress or change the experiment's parameter values.
        return scope_pinned_lab(
            _versioned_deck(enrich_whiteboard_deck_audio(deck), progress), prebaked
        )

    # Source C: custom PDF path (no Atlas subject)
    if progress is not None and (
        not progress.atlas_subject_id or progress.atlas_subject_id == "general"
    ):
        deck = _compile_source_c(
            kp_id=clean_kp,
            path_id=path_id,
            progress=progress,
            source_mode=stream_mode,
        )
        return _versioned_deck(enrich_whiteboard_deck_audio(deck), progress)

    # Source B: 0-API deterministic compilation from Feynman + TutorTree + DiagramV2
    deck = _compile_source_b(
        kp_id=clean_kp,
        path_id=path_id,
        topic_id=clean_topic,
        subject_id=clean_subj,
        progress=progress,
    )
    return _versioned_deck(enrich_whiteboard_deck_audio(deck), progress)


_AI_PHASES: tuple[LessonPhaseLiteral, ...] = ("p1_hook", "p2_build", "p2_build", "p3_l0_demo")
_MATH_DELIMITER = re.compile(r"(?<!\\)(?:\$|\\[()[\]])")
_BOARD_PRICE = re.compile(
    r"(?<!\\)\$[+-]?\d+(?:,\d{3})*(?:\.\d+)?"
    r"(?=$|[\s，。；：！？、)）:;!?元到至]|[,.](?!\d)|[-+–—=<>≤≥≠≈×÷−]+\\?\$|/(?!\d))"
)


def has_incomplete_board_math(text: str) -> bool:
    """Check finished output with the same code, URL and math spans as the renderer."""
    if not _MATH_DELIMITER.search(text):
        return False
    text = _math_source(text)
    cursor = 0

    def stray_delimiter(end: int) -> bool:
        # A comparison may touch the next formula. Keep its opening dollar
        # available for price lookahead without treating it as part of the gap.
        return any(
            not _BOARD_PRICE.match(text, marker.start())
            for marker in _MATH_DELIMITER.finditer(text, cursor, end)
        )

    for match in _BOARD_MATH_RE.finditer(text):
        if match["unfinished"] or stray_delimiter(match.start()):
            return True
        formula = match[0]
        width = 1 if formula.startswith("$") and not formula.startswith("$$") else 2
        body = formula[width:-width]
        if not body.strip() or _MATH_DELIMITER.search(body) or incomplete_math_body(body):
            return True
        cursor = match.end()
    return stray_delimiter(len(text))


def _checked_board_text(text: str) -> str:
    """Reject stray, nested or mismatched delimiters before normalization/truncation."""
    if has_incomplete_board_math(text):
        raise ValueError("unbalanced formula")
    return text


def _ai_text(item: Mapping[str, Any], key: str, default: str = "") -> str:
    value = item.get(key)
    if value is None:
        value = item.get(f"{key}_zh")
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError(f"invalid {key}")
    return _checked_board_text(restore_decoded_commands(value).strip())


async def compile_ai_whiteboard_deck(
    kp_id: str,
    *,
    path_id: str = "",
    progress: LearningProgress | None = None,
    topic_id: str = "",
    subject_id: str = "",
    language: str = "zh",
    timeout_sec: float = 95.0,
) -> WhiteboardLessonDeck:
    """Upgrade a WhiteboardLessonDeck with a live LLM-authored 4-frame deep lecture.

    Always preserves any interactive KitLab / FormulaAnatomy / MicroChart visuals from
    the compiled baseline deck, and fails open to the enriched offline deck whenever no
    LLM is configured or generation fails.
    """
    import asyncio
    import inspect

    base_deck = await asyncio.to_thread(
        compile_whiteboard_deck,
        kp_id,
        path_id=path_id,
        progress=progress,
        topic_id=topic_id,
        subject_id=subject_id,
    )
    try:
        from deeptutor.services.llm.client import get_llm_client

        client = get_llm_client()
    except Exception as exc:  # noqa: BLE001
        wb_logger.warning("Whiteboard AI deep lecture skipped: failed to get LLM client: %s", exc)
        return base_deck
    if client is None:
        return base_deck

    is_chem = (base_deck.subject_id or subject_id) in {"h_chem", "j_chem"} or kp_id.startswith(
        ("h_chem.", "j_chem.")
    )
    board_norm_fn = normalize_chem_board_text if is_chem else _normalize_board_katex
    outline_lines = [f"帧{f.frame_index}：{f.keypoint_zh}" for f in base_deck.frames[:4]]
    base_intuition = base_deck.feynman_intuition_zh or ""
    lang_label = "English" if str(language).lower().startswith("en") else "简体中文"

    sys_prompt = (
        f"请用{lang_label}为学生编写一堂 4 帧白板课。语气自然平实，像在同桌讨论具体问题。"
        "严格输出合法 JSON（不要 markdown 代码块外多余文字；JSON 字符串内的 LaTeX 反斜杠必须双写如 \\\\frac、\\\\times），格式为："
        '{"feynman_intuition": "一句话直觉总纲", "frames": ['
        '{"frame_index": 1, "lesson_phase": "p1_hook", "keypoint": "本帧标题(<=14字)", "board_markdown": "只写本帧要解决的问题和判断依据。Markdown 板书，公式使用 $...$ 或 $$...$$", '
        '"spoken_narration": "自然口语讲解(60-120字)", '
        '"quick_check": {"question": "条件完备、可直接作答的 15 秒小测(可为null)", "expected_answer": "标准答案", "praise": "答对鼓励语", "nudge": "答错温和提示"}}'
        "]}"
    )
    user_prompt = (
        f"知识点 ID：{kp_id}\n"
        f"学科：{base_deck.subject_id or subject_id or 'STEM'}\n"
        f"已有大纲：{' / '.join(outline_lines)}\n"
        f"费曼直觉参考：{base_intuition}\n"
        "要求：\n"
        "1. 恰好 4 帧，frame_index 从 1 到 4，lesson_phase 依次为 p1_hook、p2_build、p2_build、p3_l0_demo：按给定大纲的顺序与主题逐帧讲解，保证与各页原有图示对应。\n"
        "2. 第 1 帧从具体现象或矛盾切入，第 2 帧用例子说明关键操作及依据，第 3 帧分析一个容易出错的判断，第 4 帧换情境检验理解。"
        "板书和口述互补，口述解释为什么，不逐字照读板书。不套用相同小标题，不用口号代替解释。\n"
        "3. 全课只在合适的一帧给一道可独立作答的 quick_check，其余帧该字段填 null。"
        "换一个没有在板书中直接解过的例子，给全前提和必要数据，答案应简短、唯一、可核验，nudge 只指出检查方向。"
    )

    try:
        if hasattr(client, "complete_messages"):
            call_res = client.complete_messages(
                [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.35,
                max_tokens=2800,
            )
        elif hasattr(client, "complete"):
            call_res = client.complete(
                user_prompt,
                system_prompt=sys_prompt,
                temperature=0.35,
                max_tokens=2800,
            )
        else:
            return base_deck
        raw_out = (
            await asyncio.wait_for(call_res, timeout=max(5.0, float(timeout_sec)))
            if inspect.isawaitable(call_res)
            else call_res
        )
        from deeptutor.utils.json_parser import parse_json_response

        raw_str = str(raw_out or "")
        parsed = parse_json_response(raw_str, fallback=None)
        if not isinstance(parsed, Mapping) and raw_str:
            # Repair single-escaped LaTeX commands inside JSON strings (e.g. \frac, \times, \alpha)
            repaired = re.sub(
                r'(?<!\\)\\(?!["\\/u]|(?:n|r|t)(?![A-Za-z]))',
                r"\\\\",
                raw_str,
            )
            parsed = parse_json_response(repaired, fallback=None)
        if not isinstance(parsed, Mapping):
            wb_logger.warning(
                "Whiteboard AI deep lecture JSON parse failed for kp=%s (len=%d)",
                kp_id,
                len(raw_str),
            )
            return base_deck
        ai_frames_raw = parsed.get("frames")
        if not isinstance(ai_frames_raw, list) or len(ai_frames_raw) != len(_AI_PHASES):
            wb_logger.warning(
                "Whiteboard AI deep lecture returned invalid frame count for kp=%s",
                kp_id,
            )
            return base_deck
    except Exception as exc:  # noqa: BLE001
        wb_logger.warning(
            "Whiteboard AI deep lecture call failed for kp=%s (%s): %s",
            kp_id,
            type(exc).__name__,
            exc,
        )
        return base_deck

    # Carry forward high-value interactive visuals from base_deck frames
    preserved_visuals: dict[int, list[WhiteboardBlock]] = {}
    for bf in base_deck.frames:
        for visual in bf.blocks:
            if visual.kind not in {"kit_lab", "micro_chart", "diagram_svg"}:
                continue
            slot = bf.frame_index
            # A topic-wide card is often stored on the first frame. Bind it
            # before the model paraphrases headings, using only unique matches.
            if (
                slot == 1
                and isinstance(visual, MicroChartBlock)
                and visual.chart_type == "formula_anatomy_card"
                and visual.title_zh.strip()
            ):
                matches = [
                    f
                    for f in base_deck.frames[:4]
                    if f.keypoint_zh.strip() == visual.title_zh.strip()
                    or any(
                        isinstance(b, ConceptHeadingBlock)
                        and b.title.strip() == visual.title_zh.strip()
                        for b in f.blocks
                    )
                ]
                if len(matches) == 1 and not any(
                    isinstance(b, MicroChartBlock) and b.chart_type == "formula_anatomy_card"
                    for b in matches[0].blocks
                ):
                    slot = matches[0].frame_index
            preserved_visuals.setdefault(slot, []).append(visual)

    built_frames: list[WhiteboardLessonFrame] = []
    if not all(isinstance(item, Mapping) for item in ai_frames_raw):
        return base_deck
    # Legacy replies omit slot metadata throughout. A partially labelled sequence
    # cannot identify the missing slot safely.
    for key in ("frame_index", "index", "lesson_phase", "phase", "frame_id"):
        if sum(key in item for item in ai_frames_raw) not in (0, len(_AI_PHASES)):
            return base_deck
    try:
        for idx, (phase, item) in enumerate(zip(_AI_PHASES, ai_frames_raw, strict=True), start=1):
            frame_id = f"ai_f{idx}"
            # Older model replies carry only list order. Never compact or reorder slots.
            for key in ("frame_index", "index"):
                if key in item and (type(item[key]) is not int or item[key] != idx):
                    return base_deck
            if any(item.get(key, phase) != phase for key in ("phase", "lesson_phase")):
                return base_deck
            if item.get("frame_id", frame_id) not in (frame_id, f"f{idx}"):
                return base_deck
            title = board_norm_fn(_clean_student_heading(_ai_text(item, "keypoint")))
            board = board_norm_fn(_clean_board_markdown_headings(_ai_text(item, "board_markdown")))
            if not title.strip() or not board.strip():
                return base_deck
            kp_txt = _truncate_preserving_math(_checked_board_text(title), 24)
            md_clean = _truncate_preserving_math(_checked_board_text(board), 2000)
            board_id = f"{frame_id}_board"
            blocks: list[WhiteboardBlock] = [
                ConceptHeadingBlock(id=f"{frame_id}_head", title=kp_txt, subtitle=""),
                BoardMarkdownBlock(id=board_id, markdown=md_clean, tone="neutral"),
                *preserved_visuals.get(idx, ()),
            ]
            qc_spec = None
            raw_qc = item.get("quick_check")
            if raw_qc is not None:
                if not isinstance(raw_qc, Mapping):
                    return base_deck
                question = board_norm_fn(_clean_student_heading(_ai_text(raw_qc, "question")))
                answer = raw_qc.get("expected_answer")
                if answer is None:
                    answer = raw_qc.get("expected_answer_canonical")
                if type(answer) not in (int, float, str) or not question or not str(answer).strip():
                    return base_deck
                if isinstance(answer, float) and not math.isfinite(answer):
                    return base_deck
                check_id = f"{kp_id}:{frame_id}:qc"
                blocks.append(
                    QuickCheckAnchorBlock(
                        id=f"{frame_id}_qc_anchor",
                        check_id=check_id,
                        prompt=question,
                    )
                )
                qc_spec = WhiteboardQuickCheckSpec(
                    check_id=check_id,
                    kc_id=kp_id,
                    question_zh=question,
                    expected_answer_canonical=_checked_board_text(str(answer).strip()),
                    praise_zh=board_norm_fn(_ai_text(raw_qc, "praise", "思路清晰，完全正确！")),
                    gentle_nudge_zh=board_norm_fn(
                        _ai_text(raw_qc, "nudge", "再结合板书中的例题步骤检查一下关键条件。")
                    ),
                    anchor_frame_id=frame_id,
                    anchor_block_id=board_id,
                )
            spoken = _ai_text(item, "spoken_narration", kp_txt)
            built_frames.append(
                WhiteboardLessonFrame(
                    frame_id=frame_id,
                    frame_index=idx,
                    lesson_phase=phase,
                    keypoint_zh=kp_txt,
                    blocks=blocks,
                    narration=_build_narration(spoken, frame_id=frame_id, block_id=board_id),
                    quick_check=qc_spec,
                )
            )
        ai_intuition = (
            board_norm_fn(_clean_student_heading(_ai_text(parsed, "feynman_intuition")))
            or base_deck.feynman_intuition_zh
        )
    except (ValueError, TypeError) as exc:
        wb_logger.warning("Rejected invalid whiteboard lesson for kp=%s: %s", kp_id, exc)
        return base_deck

    total_ms = sum(f.narration.duration_ms for f in built_frames)
    upgraded = base_deck.model_copy(
        update={
            "source_mode": "cloud_llm_stream",
            "total_frames": len(built_frames),
            "frames": built_frames,
            "estimated_minutes": max(1.0, round(total_ms / 60000.0, 1)),
            "feynman_intuition_zh": ai_intuition,
        }
    )
    # Offline clips describe the base lesson, never the newly authored narration.
    return _versioned_deck(upgraded, progress)


def audit_whiteboard_deck_layout_conflicts(
    deck: WhiteboardLessonDeck,
    *,
    language: str = "zh",
) -> dict[str, Any]:
    """Run deterministic 2D SVG layout conflict checks across a compiled whiteboard deck."""
    from deeptutor.learning.whiteboard_conflicts import (
        build_whiteboard_conflicts_summary,
        detect_svg_layout_conflicts,
    )

    all_conflicts = []
    by_block: dict[str, list[str]] = {}
    blocks_to_check: list[tuple[str, str]] = []

    if (
        deck.persistent_visual is not None
        and getattr(deck.persistent_visual, "kind", "") == "diagram_svg"
    ):
        blocks_to_check.append(
            (str(deck.persistent_visual.id), str(deck.persistent_visual.svg or ""))
        )
    for frame in deck.frames:
        for block in frame.blocks:
            if getattr(block, "kind", "") == "diagram_svg":
                blocks_to_check.append((str(block.id), str(block.svg or "")))

    for block_id, svg_xml in blocks_to_check:
        report = detect_svg_layout_conflicts(svg_xml, language=language)
        if report.has_conflicts:
            by_block[block_id] = [c.message for c in report.conflicts]
            all_conflicts.extend(report.conflicts)

    return {
        "conflict_count": len(all_conflicts),
        "by_block": by_block,
        "summary": build_whiteboard_conflicts_summary(all_conflicts, language=language),
    }


def deck_to_sse_events(deck: WhiteboardLessonDeck) -> list[dict[str, Any]]:
    """Serialize a WhiteboardLessonDeck into isomorphic SSE frame_delta / frame_commit events."""
    events: list[dict[str, Any]] = []
    for frame in deck.frames:
        events.append({"event": "frame_delta", "data": frame.model_dump(by_alias=True)})
    events.append(
        {
            "event": "frame_commit",
            "data": {
                "schema_version": deck.schema_version,
                "deck_id": deck.deck_id,
                "path_id": deck.path_id,
                "kp_id": deck.kp_id,
                "source_mode": deck.source_mode,
                "total_frames": deck.total_frames,
                "estimated_minutes": deck.estimated_minutes,
            },
        }
    )
    return events


__all__ = [
    "KitLabBlock",
    "MicroChartDataNormalizer",
    "WhiteboardLessonDeck",
    "WhiteboardLessonFrame",
    "WhiteboardQuickCheckSpec",
    "_clean_student_heading",
    "_normalize_board_katex",
    "audit_whiteboard_deck_layout_conflicts",
    "compile_ai_whiteboard_deck",
    "compile_international_whiteboard_deck",
    "compile_whiteboard_deck",
    "deck_to_sse_events",
    "enrich_whiteboard_deck_audio",
    "normalize_chem_board_text",
    "normalize_chem_latex_inside_math",
]
