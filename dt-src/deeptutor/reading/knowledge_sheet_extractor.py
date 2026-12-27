"""2-stage low-Token Map-Reduce Knowledge Sheet Extractor + Stage 3 Four Hard Gates."""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import hashlib
import inspect
import json
import logging
from pathlib import Path
import re
import subprocess
import time
from typing import Any, Awaitable, Callable, Mapping, Sequence

from deeptutor.reading.concept_map import _collect_page_learning_telemetry, _parse_exam_target
from deeptutor.reading.formula_repair import (
    _has_unclosed_latex_env,
    repair_type1_math_text,
    sniff_formula_anomalies,
)
from deeptutor.reading.knowledge_sheet import strip_fsrs_metrics
from deeptutor.reading.models import ReadingError
from deeptutor.reading.sheet_budgeter import (
    DEFAULT_ASPECT_TARGET,
    budget_and_split_pages,
    estimate_node_self_height,
    estimate_page_metrics,
    get_aspect_spec,
)
from deeptutor.reading.store import ReadingStore
from deeptutor.utils.json_parser import strip_thinking_blocks
from deeptutor.utils.latex.json_escape import sanitize_latex_json_escapes

logger = logging.getLogger(__name__)

# Hard per-stage timeouts (never downgrade LLM reasoning effort; instead bound
# each stage cleanly with reasoning-aware headroom or recoverable partial save).
STAGE0_PRECHECK_TIMEOUT_SECONDS = 15.0
ARCHITECT_STAGE_TIMEOUT_SECONDS = 90.0
BRANCH_STAGE_TIMEOUT_SECONDS = 150.0
MICRO_RETRY_TIMEOUT_SECONDS = 45.0
FIGURES_STAGE_TIMEOUT_SECONDS = 25.0
BBOX_GROUNDING_BUDGET_SECONDS = 8.0
CONSECUTIVE_BRANCH_TIMEOUT_LIMIT = 3
BRANCH_CONCURRENCY_LIMIT = 5
LARGE_MATERIAL_EAGER_PAGE_LIMIT = 24
LARGE_TEXTBOOK_FOCUS_THRESHOLD = 30
FALLBACK_MAX_BRANCHES = 25
FALLBACK_NO_OUTLINE_MAX_BRANCHES = 20

_SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "knowledge_sheet.schema.json"
_REPO_ROOT = Path(__file__).resolve().parents[2]
_KATEX_DIR = _REPO_ROOT / "web" / "node_modules" / "katex"
_KATEX_MHCHEM_PATH = _KATEX_DIR / "dist" / "contrib" / "mhchem.js"
_LATEX_SPEC_PATH = _REPO_ROOT / "shared" / "academic-latex-spec.json"

VALID_ARCHETYPES = (
    "brace_taxonomy",
    "axiom_derivation",
    "contrast_matrix",
    "decision_router",
    "pathway_web",
    "chrono_causal_lane",
)
VALID_EDGE_KINDS: frozenset[str] = frozenset(
    {
        "brace_child",
        "derives_up",
        "derives_down",
        "decision_yes",
        "decision_no",
        "decision_branch",
        "transforms",
        "contrasts",
        "causal_next",
        "cross_link",
    }
)
VALID_TIERS = {
    "root",
    "pillar",
    "concept",
    "axiom",
    "law",
    "corollary",
    "decision",
    "species",
    "milestone",
    "example",
    "redline",
}

_THINK_CLOSED_RE = re.compile(
    r"(?:<\s*(think(?:ing)?|thought|reasoning)\b[^>]*>.*?<\s*/\s*\1\s*>|<\|begin_of_thought\|>.*?<\|end_of_thought\|>)",
    flags=re.DOTALL | re.IGNORECASE,
)

# Level-1 ASCII control character corruption recovery (SPEC-02 §2.5)
_CTRL_RECOVERY_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\x0c(rac|box|lat|orall|ootnote|rown)(?![A-Za-z])"), r"\\\\f\1"),
    (
        re.compile(
            r"\x09(an|anh|ext|extrm|extbf|extit|extsf|exttt|extnormal|extstyle|frac|heta|au|herefore|ilde|op|ag|imes|riangle|riangleq|riangleleft|riangleright|iny|binom)(?![A-Za-z])"
        ),
        r"\\\\t\1",
    ),
    (
        re.compile(
            r"\x08(eta|egin|ar|oldsymbol|f|inom|ig|igl|igr|igg|iggl|iggr|ox|oxed|mod|ot|owtie|reve|ackslash|lacktriangle|ullet|igcap|igcup|igoplus|igotimes|igvee|igwedge)(?![A-Za-z])"
        ),
        r"\\\\b\1",
    ),
    (re.compile(r"\x08(m)(?=\s*\{)"), r"\\\\b\1"),
    (
        re.compile(
            r"\x0d(ho|ight|ightarrow|ightleftharpoons|angle|brace|ceil|floor|m|oman|ef|enewcommand|ule|aisebox)(?![A-Za-z])"
        ),
        r"\\\\r\1",
    ),
)

_UNICODE_MATH_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("≠", r"\neq "),
    ("⊥", r"\perp "),
    ("∥", r"\parallel "),
    ("×", r"\times "),
    ("÷", r"\div "),
    ("±", r"\pm "),
    ("≤", r"\le "),
    ("≥", r"\ge "),
    ("（", "("),
    ("）", ")"),
    ("，", ","),
    ("＝", "="),
    ("＋", "+"),
    ("－", "-"),
)

_NORM_STRIP_RE = re.compile(
    r"[\s\u3000,，。.;；:：!！?？'\"`“”‘’()（）\[\]【】{}<>《》\-—_·•|\\/$]+"
)


# ---------------------------------------------------------------------------
# Deterministic Semantic IDs & Hashing
# ---------------------------------------------------------------------------


def _safe_slug(raw: str, *, max_len: int = 16, fallback: str = "node") -> str:
    ascii_only = re.sub(r"[^A-Za-z0-9]+", "_", str(raw or "")).strip("_").lower()
    if not ascii_only:
        ascii_only = hashlib.sha1(
            str(raw or fallback).encode("utf-8"), usedforsecurity=False
        ).hexdigest()[:6]
    return ascii_only[:max_len] or fallback


def make_node_id(
    page_slug: str,
    tier: str,
    parent_slug: str,
    title: str,
    primary_locator: int | None,
) -> str:
    """Deterministic semantic anchor ID: ks_{page_slug}_{tier[0]}_{sha1(...)[:8]}."""
    p_slug = _safe_slug(page_slug, max_len=12, fallback="pg")
    t_ch = (str(tier or "c").strip()[:1] or "c").lower()
    if not t_ch.isalnum():
        t_ch = "c"
    norm_title = re.sub(r"\s+", " ", str(title or "").strip()).lower()
    loc_str = str(primary_locator if primary_locator is not None else 0)
    digest = hashlib.sha1(
        f"{parent_slug}|{norm_title}|{loc_str}".encode("utf-8"), usedforsecurity=False
    ).hexdigest()[:8]
    raw_id = f"ks_{p_slug}_{t_ch}_{digest}"
    return raw_id[:64]


def make_deck_id(material_id: str, scope_hash: str) -> str:
    digest = hashlib.sha1(
        f"{material_id}|{scope_hash}|{time.time_ns()}".encode("utf-8"), usedforsecurity=False
    ).hexdigest()[:12]
    return f"ksd_{digest}"


def compute_scope_hash(
    scope: Mapping[str, Any] | None,
    *,
    aspect_target: str = DEFAULT_ASPECT_TARGET,
    preferred_archetype: str = "auto",
    language: str = "zh",
    extra_sources: Sequence[Mapping[str, Any]] = (),
) -> str:
    payload = {
        "scope": dict(scope or {"mode": "full"}),
        "aspect_target": aspect_target,
        "preferred_archetype": preferred_archetype,
        "language": language,
        "extra_sources": [dict(s) for s in extra_sources],
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Stage 0: Zero-Token Pre-Check (< 50ms)
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Stage0Context:
    material_id: str
    title: str
    subject_id: str
    language: str
    unit_count: int
    material_revision: int
    source_sha256: str
    outline: list[dict[str, Any]]
    target_locators: list[int]
    unit_texts: dict[int, str]
    compressed_pages: dict[int, str]
    anomalies: dict[int, dict[str, Any]]
    is_pdf: bool
    raw_path: Path | None
    extra_sources: list[dict[str, Any]] = field(default_factory=list)
    source_sizes: dict[str, int] = field(default_factory=dict)
    pages_loaded: set[int] = field(default_factory=set)
    include_front_matter: bool = False
    skipped_front_matter_count: int = 0
    resolved_scope: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Deterministic Front-Matter Classifier & Sentence-Safe Text Truncation
# ---------------------------------------------------------------------------

_EXPLICIT_BODY_CHAPTER_RE = re.compile(
    r"^(?:第\s*(?:[1-9]\d*|[一二三四五六七八九十百千]+)\s*[章篇讲单元课回节]"
    r"|(?:chapter|unit|part|lecture|lesson|module)\s+(?:[1-9]\d*|[ivx]+)(?:\b|[.:：])"
    r"|[1-9]\d*(?:\.\d+)*\s+)",
    re.IGNORECASE,
)

_ZERO_CHAPTER_PREFIX_RE = re.compile(
    r"^(?:第\s*0\s*[章篇讲单元课回节]|(?:chapter|unit|part|lecture|lesson|module)\s+0(?:\b|[.:：]))[\s:：·\-—]*",
    re.IGNORECASE,
)

_TRAILING_PAREN_NOTE_RE = re.compile(r"(?:\s*[（(][^()（）]{1,24}[）)]|\s+\d+\s*/\s*\d+)+$")
_LEADING_DECOR_RE = re.compile(r"^[\s·•\-—_*#0-9.、]+")

_ZH_FRONT_MATTER_EXACT_RE = re.compile(
    r"^(?:第[一二三四五六七八九十\d]+版|再版|新版|中文版|原版|译者|作者|编者|出版|本书|名家推荐|专家推荐|推荐|编辑|总|自|代)?"
    r"(?:前言|序言|序|自序|译者序|再版序|编者按|致谢|鸣谢|谢辞|献辞|凡例)"
    r"(?:[一二三四五六七八九十\d]+|[：:·\-—\s].*)?$"
)
_ZH_TOC_EXACT_RE = re.compile(r"^(?:总|简明|详细|全书)?目录$")
_ZH_FRONT_MATTER_PHRASE_RE = re.compile(
    r"(?:使用说明|使用指南|阅读指南|阅读说明|阅读路线|阅读建议|复习路线|备考指南|卷种说明|"
    r"致读者|写给读者|给读者的话|出版者的话|编辑推荐|"
    r"体例说明|编写说明|出版说明|版权页|版权声明|图书在版编目|作者简介|内容简介|内容提要|"
    r"符号表|符号说明|常用符号|符号约定|符号与记号|记号表|记号说明|记号约定|记号与符号|"
    r"缩略语|缩写表|封面|扉页|勘误表)"
)

_EN_FRONT_MATTER_EXACT_RE = re.compile(
    r"^(?:(?:[ivxlcdm]+|0(?:\.\d+)*)\.?\s+)?"
    r"(?:(?:(?:author'?s|translator'?s|editor'?s|publisher'?s|first|second|third|fourth|fifth|\d+(?:st|nd|rd|th)|new|revised)\s+(?:edition\s+)?)?"
    r"(?:preface(?:\b.*)?|foreword(?:\b.*)?|prologue(?:\b.*)?)|"
    r"acknowledg?ments?(?:\b.*)?|"
    r"(?:brief\s+|detailed\s+|short\s+)?table\s+of\s+contents|(?:brief\s+|detailed\s+)?contents|"
    r"(?:list\s+of\s+|common\s+|mathematical\s+|summary\s+of\s+|glossary\s+of\s+|table\s+of\s+)?(?:notations?|symbols|abbreviations|nomenclature)"
    r"(?:\s+(?:and|&)\s+(?:notations?|symbols|abbreviations|conventions))?|"
    r"list\s+of\s+(?:figures|tables)(?:\s+(?:and|&)\s+(?:figures|tables))?|"
    r"copyright(?:\s+page|\s+notice)?|title\s+page|cover(?:\s+page)?|dedication|"
    r"about\s+the\s+authors?|how\s+to\s+(?:use|read)\s+this\s+(?:book|guide|manual)(?:\b.*)?|"
    r"reading\s+(?:guide|roadmap|plan)(?:\b.*)?|study\s+guide|conventions|"
    r"front\s*matter|errata)$",
    re.IGNORECASE,
)

_FRONT_MATTER_SEP_RE = re.compile(
    r"\s*(?:[·•:：—–|]|\s+/\s*|\s*/\s+|\s+-\s*|\s*-\s+|(?<![A-Za-z])-(?![A-Za-z]))\s*"
)
_FRONT_MATTER_CONJ_RE = re.compile(
    r"\s*(?:,\s*(?:(?:and|&)\s+)?|\s+(?:and|&)\s+|\s*&\s*|(?<!\d)/(?!\d)|与|和|及|、)\s*",
    re.IGNORECASE,
)


def _is_front_matter_atom(seg: str) -> bool:
    cleaned = _TRAILING_PAREN_NOTE_RE.sub("", seg).strip().strip("·•-*# \t")
    if not cleaned:
        return False
    if _EXPLICIT_BODY_CHAPTER_RE.match(cleaned):
        return False
    # Unwrap "第0章 ..." / "Chapter 0: ..." so "第0章 前言" is caught while "第0章 预备知识" stays body.
    candidate_en = _ZERO_CHAPTER_PREFIX_RE.sub("", cleaned).strip() or cleaned
    # Collapse spaces between CJK characters (e.g. "目 录" -> "目录", "前 言" -> "前言")
    compact = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", candidate_en)
    compact_no_num = (
        _LEADING_DECOR_RE.sub("", compact) if re.match(r"^0(?:\.\d+)*\b", compact) else compact
    )
    if (
        _ZH_FRONT_MATTER_EXACT_RE.match(compact)
        or _ZH_FRONT_MATTER_EXACT_RE.match(compact_no_num)
        or _ZH_TOC_EXACT_RE.match(compact)
        or _ZH_TOC_EXACT_RE.match(compact_no_num)
        or _ZH_FRONT_MATTER_PHRASE_RE.search(compact)
    ):
        return True
    return bool(_EN_FRONT_MATTER_EXACT_RE.match(candidate_en))


def _is_front_matter_segment(seg: str) -> bool:
    if _is_front_matter_atom(seg):
        return True
    parts = [p.strip() for p in _FRONT_MATTER_CONJ_RE.split(seg) if p.strip()]
    return len(parts) >= 2 and all(_is_front_matter_atom(p) for p in parts)


def is_front_matter_title(title: str) -> bool:
    """Deterministically classify non-body front-matter headings (preface, TOC, notation, etc.)."""
    raw = str(title or "").strip()
    if not raw:
        return False
    # Strip trailing edition/split tags such as "(第2版)", "(1/2)", or "1/2"
    cleaned = _TRAILING_PAREN_NOTE_RE.sub("", raw).strip()
    cleaned = cleaned.strip("·•-*# \t")
    if not cleaned:
        return False
    # Explicit numbered body chapters (第1章 / Chapter 1 / 1.1 ...) are body content.
    if _EXPLICIT_BODY_CHAPTER_RE.match(cleaned):
        return False
    segments = [s.strip() for s in _FRONT_MATTER_SEP_RE.split(cleaned) if s.strip()]
    if any(_EXPLICIT_BODY_CHAPTER_RE.match(seg) for seg in segments):
        return False
    if _is_front_matter_segment(cleaned):
        return True
    if len(segments) >= 2 and any(_is_front_matter_segment(seg) for seg in segments[1:]):
        return True
    return False


def classify_outline_entries(
    raw_outline: Sequence[Any],
    unit_count: int,
) -> list[dict[str, Any]]:
    """Normalize outline entries with sibling-aware end_locator and front-matter propagation."""
    u_max = max(1, int(unit_count or 1))
    entries: list[dict[str, Any]] = []
    fm_ancestor_level: int | None = None

    for idx, entry in enumerate(raw_outline):
        if isinstance(entry, Mapping):
            raw_title = entry.get("title")
            raw_level = entry.get("level")
            raw_loc = entry.get("locator")
            raw_node_id = entry.get("node_id") or entry.get("id")
        else:
            raw_title = getattr(entry, "title", "")
            raw_level = getattr(entry, "level", 1)
            raw_loc = getattr(entry, "locator", 1)
            raw_node_id = getattr(entry, "node_id", "")

        title = (
            safe_truncate_text(str(raw_title or f"Section {idx + 1}"), 120) or f"Section {idx + 1}"
        )
        level = max(1, min(4, int(raw_level or 1)))
        loc = max(1, min(u_max, int(raw_loc or 1)))
        node_id = str(raw_node_id or f"toc_{idx + 1}").strip()

        if fm_ancestor_level is not None and level > fm_ancestor_level:
            is_fm = True
        else:
            fm_ancestor_level = None
            is_fm = is_front_matter_title(title)
            if is_fm:
                fm_ancestor_level = level

        entries.append(
            {
                "index": idx,
                "node_id": node_id,
                "title": title,
                "level": level,
                "locator": loc,
                "end_locator": u_max,
                "is_front_matter": is_fm,
            }
        )

    # Compute sibling-aware end_locator (scan forward to first entry at level <= current level)
    n = len(entries)
    for i in range(n):
        cur_level = entries[i]["level"]
        cur_loc = entries[i]["locator"]
        end_loc = u_max
        for j in range(i + 1, n):
            if entries[j]["level"] <= cur_level:
                nxt_loc = entries[j]["locator"]
                end_loc = max(cur_loc, min(u_max, nxt_loc - 1 if nxt_loc > cur_loc else cur_loc))
                break
        entries[i]["end_locator"] = end_loc
    return entries


_UNIT_QUANTITY_RE = re.compile(
    r"^-?\d+(?:\.\d+)?\s+(?:"
    r"nm|μm|um|mm|cm|dm|km|m|kg|g|mg|μg|ug|s|ms|μs|us|ns|h|hr|min|"
    r"K|℃|°C|°F|°|N|J|kJ|MJ|cal|kcal|W|kW|MW|V|mV|kV|A|mA|μA|"
    r"Pa|hPa|kPa|MPa|GPa|atm|bar|mmHg|Hz|kHz|MHz|GHz|mol|mmol|L|mL|μL|"
    r"eV|keV|MeV|GeV|Ω|kΩ|MΩ|bp|kb|Mb|Gb|Da|kDa|dB|rpm|rad|sr|"
    r"T|Wb|H|F|C|S|B|KB|MB|GB|TB|ATP"
    r")$",
)
_UNIT_QUANTITY_CI_RE = re.compile(
    r"^-?\d+(?:\.\d+)?\s+(?:cm|mm|km|kg|mg|ms|min|hr|kPa|MPa|GPa|hPa|Hz|kHz|MHz|GHz|mol|mmol|mL|bp|nm|um|μm|eV|keV|MeV|GeV|kJ|kcal|cal|atm|bar|mmHg|kWh|rpm|dB|rad)$",
    re.IGNORECASE,
)
_CURRENCY_PREFIX_NUM_RE = re.compile(
    r"^\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:[万亿千百]|美元|美金|元|[kKmMbBtT](?![A-Za-z]))|/(?:[A-Za-z]{1,6}|[\u4e00-\u9fff]{1,2}))?(?=\s|[.,;:!?\)\]\-–—~～]|[，。、；：！？）】\u4e00-\u9fff]|$)"
)
_STANDALONE_CURRENCY_MATH_CONT_RE = re.compile(
    r"^\d+(?:\.\d+)?(?:\s*(?:[+\-*=<>^_]|\\[A-Za-z]+)|\s+/\s*\S|/\s*[\d(\\-])"
)


def _looks_like_currency_span(inner: str, next_ch: str = "") -> bool:
    """Distinguish currency prose ('$10-$20', '$15/hr涨到$20/hr', '$10,000 to $15,000') from numeric math."""
    trimmed = inner.strip()
    if not trimmed or not trimmed[0].isdigit():
        return False
    # Real LaTeX commands or scripts (`$2 \pi$`, `$10^{-3}$`, `$2 x_1$`) are always math
    if re.search(r"[\\^_{}]", trimmed):
        return False
    # Scientific quantities (`$500 nm$`, `$2.48 eV$`, `$25 ℃$`, `$200 atm$`, `$100 kJ$`) are math
    if not next_ch.isdigit() and (
        _UNIT_QUANTITY_RE.match(trimmed) or _UNIT_QUANTITY_CI_RE.match(trimmed)
    ):
        return False
    if re.match(r"^\d+(?:\.\d+)?(?:\s*:\s*\d+(?:\.\d+)?)+$", trimmed):
        return False
    if re.match(r"^\d+(?:\.\d+)?\s*%$", trimmed):
        return False
    # Explicit two-currency sequence `$<num>...$<num>` (e.g. `$10-$20`, `$10–$20`, `($10,$20)`, `$15/hr涨到$20/hr`, `$15/件，涨至 $20/件`)
    if next_ch.isdigit():
        if _CURRENCY_PREFIX_NUM_RE.match(trimmed) and (
            not re.fullmatch(r"\d+(?:\.\d+)?", trimmed) or inner != trimmed
        ):
            return True
    # Single-letter implicit multiplication (`$2 x$`, `$3 y$`) is math, not currency
    if re.fullmatch(r"\d+(?:\.\d+)?\s+[A-Za-z]", trimmed):
        return False
    if re.search(r"[\u4e00-\u9fff]", trimmed) and _CURRENCY_PREFIX_NUM_RE.match(trimmed):
        return True
    if re.search(r"[=<>|\[\]±×÷·+\-*/]", trimmed):
        if inner.endswith((" ", "\t")) and _CURRENCY_PREFIX_NUM_RE.match(trimmed):
            return True
        return False
    return bool(re.search(r"\s|[\u4e00-\u9fff]", trimmed))


def _is_unescaped_dollar(text: str, idx: int) -> bool:
    if idx < 0 or idx >= len(text) or text[idx] != "$":
        return False
    bs = 0
    k = idx - 1
    while k >= 0 and text[k] == "\\":
        bs += 1
        k -= 1
    return bs % 2 == 0


def _find_closing_inline_dollar(text: str, open_idx: int) -> int:
    """Find next unescaped single '$' on the same line after *open_idx*, or -1."""
    n = len(text)
    j = open_idx + 1
    while j < n and text[j] != "\n":
        if _is_unescaped_dollar(text, j):
            # Skip `$$` display delimiters while scanning for single-dollar closure
            if j + 1 < n and text[j + 1] == "$":
                j += 2
                continue
            return j
        j += 1
    return -1


def _find_math_spans(text: str) -> tuple[list[tuple[int, int]], int | None]:
    """Return closed ``$...$`` / ``$$...$$`` intervals ``[start, end)`` and any unclosed math offset.

    Currency literals such as ``$15``, ``$15/hr``, ``$80/桶``, ``$10-$20``, or
    ``$10,000 to $15,000`` are ignored rather than treated as LaTeX math spans or unclosed delimiters.
    """
    spans: list[tuple[int, int]] = []
    n = len(text)
    i = 0
    open_start: int | None = None
    open_delim = ""
    while i < n:
        if text[i] == "$" and _is_unescaped_dollar(text, i):
            is_double = i + 1 < n and text[i + 1] == "$"
            if open_start is None:
                if is_double:
                    open_start = i
                    open_delim = "$$"
                    i += 2
                    continue
                close_idx = _find_closing_inline_dollar(text, i)
                if close_idx != -1:
                    inner = text[i + 1 : close_idx]
                    next_ch = text[close_idx + 1] if close_idx + 1 < n else ""
                    if _looks_like_currency_span(inner, next_ch):
                        i += 1
                        continue
                    spans.append((i, close_idx + 1))
                    i = close_idx + 1
                    continue
                # No closing '$' on this line: skip standalone currency amounts like "$15", "$15/hr", "$80/桶", "$0.15/kWh"
                rem = text[i + 1 :]
                if _CURRENCY_PREFIX_NUM_RE.match(
                    rem
                ) and not _STANDALONE_CURRENCY_MATH_CONT_RE.match(rem):
                    i += 1
                    continue
                open_start = i
                open_delim = "$"
                i += 1
                continue
            if open_delim == "$$":
                if is_double:
                    spans.append((open_start, i + 2))
                    open_start = None
                    open_delim = ""
                    i += 2
                    continue
                i += 1
                continue
            spans.append((open_start, i + 1))
            open_start = None
            open_delim = ""
            i += 1
            continue
        i += 1
    return spans, open_start


_PAIRED_DELIMITERS: tuple[tuple[str, str], ...] = (
    ("(", ")"),
    ("（", "）"),
    ("[", "]"),
    ("【", "】"),
    ("《", "》"),
    ("“", "”"),
    ("‘", "’"),
    ("「", "」"),
    ("『", "』"),
)
_ABBREV_BEFORE_DOT_RE = re.compile(
    r"(?:^|[^A-Za-z])(?:e\.g|i\.e|vs|etc|eq|fig|thm|def|prop|cor|sec|ch|no|dr|prof|mr|mrs|ms|st|p|pp)$",
    re.IGNORECASE,
)
_ENUM_NUM_BEFORE_DOT_RE = re.compile(r"(?:^|[\s(（注例图式题])\d{1,2}$")
_DANGLING_TRIM_CHARS = '，、：,:;；—– \t([（【《“‘「『"\\'


def _has_unclosed_delimiters(prefix: str) -> bool:
    return any(prefix.count(op) > prefix.count(cl) for op, cl in _PAIRED_DELIMITERS)


def safe_truncate_text(text: str, max_len: int) -> str:
    """Truncate text cleanly at sentence/clause boundaries without breaking Chinese phrases or $...$/$$...$$ math."""
    s = re.sub(r"[ \t]+", " ", str(text or "").strip())
    if not s or max_len <= 0:
        return ""
    if len(s) <= max_len:
        return s

    cand = s[:max_len]
    trimmed_math = False
    # 1. Never cut inside an unclosed inline $...$ or display $$...$$ LaTeX span
    math_spans, unclosed_at = _find_math_spans(cand)
    if unclosed_at is not None:
        if unclosed_at > 0:
            cand = cand[:unclosed_at].rstrip(_DANGLING_TRIM_CHARS)
            math_spans, _ = _find_math_spans(cand)
            trimmed_math = True
        else:
            # The text starts with a math span longer than max_len; strip raw delimiters so no stray '$' leaks
            plain = cand.replace("$$", "").replace("$", "").strip()
            return plain or cand.strip()

    if not cand:
        plain = s[:max_len].replace("$$", "").replace("$", "").strip()
        return plain

    def _splits_math(cut_end: int) -> bool:
        return any(a < cut_end < b for a, b in math_spans)

    eff_len = len(cand) if trimmed_math else max_len

    # 2. Prefer cutting at a complete sentence boundary within [42%, 100%] of effective window
    min_sent = max(8 if trimmed_math else 16, int(eff_len * 0.42))
    best_sent = -1
    for i in range(len(cand) - 1, min_sent - 1, -1):
        ch = cand[i]
        keep_end = i + 1 if ch in "。！？.!?" else i
        if _splits_math(keep_end) or _has_unclosed_delimiters(cand[:keep_end]):
            continue
        if ch in "。！？；\n":
            best_sent = i
            break
        if ch in ".!?;":
            # Avoid decimals (3.14), section numbers (C.1), ellipsis (...), abbreviations (e.g., p.7), or numbered notes (注 2.)
            nxt = s[i + 1] if i + 1 < len(s) else ""
            prv = cand[i - 1] if i > 0 else ""
            if ch == "." and (
                nxt.isalnum()
                or prv == "."
                or nxt == "."
                or _ABBREV_BEFORE_DOT_RE.search(cand[:i])
                or _ENUM_NUM_BEFORE_DOT_RE.search(cand[:i])
            ):
                continue
            best_sent = i
            break
    if best_sent >= min_sent:
        keep_end = best_sent + 1 if cand[best_sent] in "。！？.!?" else best_sent
        out = cand[:keep_end].strip()
        if out:
            return out

    # 3a. Fallback to clause punctuation boundary (comma/colon/semicolon/dash) strictly before whitespace
    min_clause = max(6, int(eff_len * 0.35))
    best_clause = -1
    for i in range(len(cand) - 1, min_clause - 1, -1):
        ch = cand[i]
        if ch in "，、：,:;；—–":
            if _splits_math(i):
                continue
            if (
                ch in ",:"
                and i > 0
                and i + 1 < len(s)
                and cand[i - 1].isdigit()
                and s[i + 1].isdigit()
            ):
                continue
            if ch in ",，、" and cand[:i].rstrip().endswith(("...", "…")):
                continue
            if _has_unclosed_delimiters(cand[:i]):
                continue
            best_clause = i
            break
    if best_clause >= min_clause:
        out = cand[:best_clause].rstrip(_DANGLING_TRIM_CHARS)
        if out and _find_math_spans(out)[1] is None:
            return out

    # 3b. Only if no clause punctuation exists in the window, fall back to whitespace boundary outside math spans
    min_space = max(12, int(max_len * 0.35))
    if (
        len(cand) == max_len
        and len(cand) < len(s)
        and s[len(cand)] in " \t\n"
        and not _splits_math(len(cand))
        and not _has_unclosed_delimiters(cand)
    ):
        out = cand.rstrip(_DANGLING_TRIM_CHARS)
        if out and _find_math_spans(out)[1] is None:
            return out
    best_space = -1
    for i in range(len(cand) - 1, min_space - 1, -1):
        ch = cand[i]
        if ch in " \t":
            if _splits_math(i) or _has_unclosed_delimiters(cand[:i]):
                continue
            best_space = i
            break
    if best_space >= min_space:
        out = cand[:best_space].rstrip(_DANGLING_TRIM_CHARS)
        if out and _find_math_spans(out)[1] is None:
            return out

    # 4. Avoid cutting mid-ASCII word/identifier (outside math spans) or dangling trailing punctuation
    if (
        len(cand) < len(s)
        and cand[-1].isascii()
        and cand[-1].isalnum()
        and s[len(cand)].isascii()
        and s[len(cand)].isalnum()
        and not _splits_math(len(cand))
    ):
        trimmed = re.sub(r"[A-Za-z0-9_]+$", "", cand).rstrip(' \t([（【《“‘「『"\\')
        if len(trimmed) >= max(8, int(eff_len * 0.4)) and _find_math_spans(trimmed)[1] is None:
            return trimmed
    cleaned_out = cand.rstrip(_DANGLING_TRIM_CHARS)
    if cleaned_out and _find_math_spans(cleaned_out)[1] is None:
        return cleaned_out
    return cand.strip()


def _select_top_outline_entries(
    entries: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Pick top-level outline entries dynamically by min level, promoting a lone parent when >=2 children exist."""
    cur: list[dict[str, Any]] = [dict(e) for e in entries]
    while cur:
        min_level = min(int(e.get("level") or 1) for e in cur)
        top = [e for e in cur if int(e.get("level") or 1) == min_level]
        if len(top) != 1:
            return top
        deeper = [e for e in cur if int(e.get("level") or 1) > min_level]
        if not deeper:
            return top
        next_level = min(int(e.get("level") or 1) for e in deeper)
        children = [e for e in deeper if int(e.get("level") or 1) == next_level]
        if len(children) >= 2:
            return children
        further = [e for e in deeper if int(e.get("level") or 1) > next_level]
        if len(further) >= 2:
            cur = deeper
            continue
        return top
    return []


def _select_fast_preload_locators(
    target_locs: Sequence[int],
    outline_dicts: Sequence[Mapping[str, Any]],
) -> list[int]:
    """Select <= ~21 representative pages for fast <50ms skeleton + architect summaries."""
    if not target_locs:
        return []
    if len(target_locs) <= LARGE_MATERIAL_EAGER_PAGE_LIMIT:
        return list(target_locs)
    chosen: set[int] = {target_locs[0], target_locs[-1]}
    # Sample up to 16 evenly spaced pages matching run_stage1_architect's summary sampling
    step = len(target_locs) / 16.0
    for i in range(16):
        chosen.add(target_locs[int(i * step)])
    # Also include first 5 top-level outline start pages for skeleton pillars
    top_outline = _select_top_outline_entries(outline_dicts) or list(outline_dicts)
    for entry in top_outline[:5]:
        loc = int(entry.get("locator") or target_locs[0])
        if target_locs[0] <= loc <= target_locs[-1]:
            chosen.add(loc)
    return sorted(chosen)


def _read_store_unit_text(store: ReadingStore, material_id: str, revision: int, loc: int) -> str:
    try:
        return store.revision_unit_text(material_id, revision, loc)
    except Exception:
        try:
            return store.unit_text(material_id, loc)
        except Exception:
            return ""


_SAFE_TYPE1_MASK_RE = re.compile(
    # Tight currency (¥100, £200, 人民币¥100万亿, 2024¥100, GDP¥100, Plan A ¥50)
    r"[¥£]\d+(?:,\d{3})*(?:\.\d+)?"
    # Spaced currency preceded by non-math context (价格 ¥ 100, 成本 £ 200), never `t ¥ 2`
    r"|(?<![A-Za-z0-9)\]])(?<![A-Za-z0-9)\]]\s)[¥£]\s+\d+(?:,\d{3})*(?:\.\d+)?"
    # Era tags (A D 476, B C 221)
    r"|(?<![A-Za-z])(?:A\s+D|B\s+C)\s+\d{1,4}(?!\d)"
    # Unix dotfiles / filenames with slash (.git/, .env/, a.out/, config.d/)
    r"|(?<![A-Za-z0-9])(?:[A-Za-z0-9_-]*\.[A-Za-z][A-Za-z0-9_-]{1,15})/+(?![A-Za-z0-9])"
    # Bibliographic / page references (p. 12/, pp. 10-12/)
    r"|(?<![A-Za-z])(?:p|pp|ch|sec|fig|vol|no)\.\s*\d+(?:\s*[-–]\s*\d+)?/"
    # Spatial dimensions (2 D 3D)
    r"|(?<![A-Za-z0-9])\d+\s+D\s+\d+[A-Za-z]\b"
)


def _safe_repair_type1_math_text(text: str) -> tuple[str, int]:
    """Repair Computer Modern Type1 shifts while shielding currency (¥100, £200) and era tags (A D 476, B C 221)."""
    raw = str(text or "")
    if not raw.strip():
        return raw, 0
    saved: list[str] = []

    def _mask(match: re.Match[str]) -> str:
        idx = len(saved)
        saved.append(match.group(0))
        return f"\x02KSKEEP{idx}\x03"

    masked = _SAFE_TYPE1_MASK_RE.sub(_mask, raw)
    repaired, count = repair_type1_math_text(masked)
    if saved:
        for idx, orig in enumerate(saved):
            repaired = repaired.replace(f"\x02KSKEEP{idx}\x03", orig)
    return repaired, count


def ensure_stage0_page(
    stage0: Stage0Context,
    store: ReadingStore | None,
    loc: int,
) -> tuple[str, str]:
    """Lazily read, Type1-repair, and compress one page into Stage0Context on demand."""
    if loc in stage0.compressed_pages or loc in stage0.unit_texts:
        return stage0.unit_texts.get(loc, ""), stage0.compressed_pages.get(loc, "")
    if store is None or loc < 1 or loc > stage0.unit_count:
        return "", ""
    raw_txt = _read_store_unit_text(store, stage0.material_id, stage0.material_revision, loc)
    repaired_txt, _ = _safe_repair_type1_math_text(raw_txt or "")
    stage0.unit_texts[loc] = repaired_txt
    rep = sniff_formula_anomalies(repaired_txt)
    if rep.corrupted:
        stage0.anomalies[loc] = rep.to_dict()
    compressed = _compress_page_context(repaired_txt)
    stage0.compressed_pages[loc] = compressed
    stage0.pages_loaded.add(loc)
    return repaired_txt, compressed


def _unwrap_document_root_outline(entries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Iteratively unwrap a lone non-numbered document-root/container bookmark wrapping >=2 child sections."""
    cur = list(entries)
    while len(cur) >= 3:
        min_level = min(int(e["level"]) for e in cur)
        top_all = [e for e in cur if int(e["level"]) == min_level]
        if (
            len(top_all) == 1
            and not top_all[0].get("is_front_matter")
            and not _EXPLICIT_BODY_CHAPTER_RE.match(str(top_all[0].get("title") or "").strip())
        ):
            deeper = [e for e in cur if int(e["level"]) > min_level]
            if len(deeper) >= 2:
                cur = deeper
                continue
        break
    return cur


def _sample_outline_preserving_top(
    entries: Sequence[dict[str, Any]],
    cap: int,
) -> list[dict[str, Any]]:
    """Sample outline entries down to *cap* while preserving top-level chapter headings before deeper sections."""
    if len(entries) <= cap:
        return list(entries)
    levels = sorted({int(e.get("level") or 1) for e in entries})
    chosen_set: set[int] = set()
    for lvl in levels:
        remaining = cap - len(chosen_set)
        if remaining <= 0:
            break
        lvl_indices = [i for i, e in enumerate(entries) if int(e.get("level") or 1) == lvl]
        if len(lvl_indices) <= remaining:
            chosen_set.update(lvl_indices)
        else:
            step = len(lvl_indices) / float(remaining)
            for k in range(remaining):
                chosen_set.add(lvl_indices[int(k * step)])
    return [entries[i] for i in sorted(chosen_set)]


def resolve_effective_scope(
    unit_count: int,
    outline: Sequence[Any],
    scope: Mapping[str, Any] | None,
    *,
    current_locator: int | None = None,
    explicit_scope: bool = False,
) -> tuple[list[int], dict[str, Any], list[dict[str, Any]], int]:
    """Resolve target page locators, canonical scope metadata, classified outline, and skipped front-matter count."""
    u_max = max(1, int(unit_count or 1))
    entries = classify_outline_entries(outline, u_max)
    effective_entries = _unwrap_document_root_outline(entries)
    body_entries = _unwrap_document_root_outline(
        [e for e in effective_entries if not e["is_front_matter"]]
    )
    front_matter_entries = [e for e in effective_entries if e["is_front_matter"]]

    min_body_level = min((e["level"] for e in body_entries), default=1)
    top_body_entries = [e for e in body_entries if e["level"] == min_body_level]
    has_leading_fm = bool(body_entries) and any(
        e["locator"] < body_entries[0]["locator"] for e in front_matter_entries
    )
    first_body_locator = body_entries[0]["locator"] if has_leading_fm else 1

    sc = dict(scope or {})
    mode = str(sc.get("mode") or "full").strip()
    include_fm = bool(sc.get("include_front_matter", False))
    subject_id = sc.get("subject_id")

    raw_cur_loc = (
        sc.get("current_locator") if sc.get("current_locator") is not None else current_locator
    )
    cur_loc: int | None = None
    if raw_cur_loc is not None and not isinstance(raw_cur_loc, bool):
        try:
            cur_loc = max(1, min(u_max, int(raw_cur_loc)))
        except (TypeError, ValueError):
            cur_loc = None

    # Large textbooks (> 30 pages) without an explicit scope but with reader current_locator
    # automatically focus on the reader's current top-level body chapter (or first body chapter,
    # never front-matter) so high-quality single-chapter sheets finish cleanly within ~30s.
    if (
        not explicit_scope
        and u_max > LARGE_TEXTBOOK_FOCUS_THRESHOLD
        and cur_loc is not None
        and mode == "full"
    ):
        mode = "current_chapter"

    resolved: dict[str, Any] = {"mode": mode}
    if subject_id:
        resolved["subject_id"] = subject_id

    if (
        mode == "pages"
        and isinstance(sc.get("page_range"), (list, tuple))
        and len(sc["page_range"]) == 2
    ):
        try:
            start = max(1, min(u_max, int(sc["page_range"][0])))
            end = max(start, min(u_max, int(sc["page_range"][1])))
            resolved["page_range"] = [start, end]
            resolved["include_front_matter"] = True
            return list(range(start, end + 1)), resolved, entries, 0
        except (TypeError, ValueError):
            pass

    if mode == "chapters" and isinstance(sc.get("toc_node_ids"), list) and sc["toc_node_ids"]:
        wanted = {str(x).strip() for x in sc["toc_node_ids"] if str(x).strip()}
        ranges: list[int] = []
        matched_ids: list[str] = []
        selected_any_fm = False
        for entry in entries:
            eid = entry["node_id"]
            title = entry["title"]
            idx_str = str(entry["index"] + 1)
            if eid in wanted or title in wanted or idx_str in wanted:
                ranges.extend(range(entry["locator"], entry["end_locator"] + 1))
                if eid not in matched_ids:
                    matched_ids.append(eid)
                if entry["is_front_matter"]:
                    selected_any_fm = True
        if ranges:
            effective_fm = include_fm or selected_any_fm
            resolved["toc_node_ids"] = matched_ids
            resolved["include_front_matter"] = effective_fm
            skipped = 0 if effective_fm else len(front_matter_entries)
            return sorted(set(ranges)), resolved, entries, skipped

    if mode == "current_chapter":
        if top_body_entries:
            chosen = top_body_entries[0]
            if cur_loc is not None and cur_loc >= first_body_locator:
                for ch in top_body_entries:
                    if ch["locator"] <= cur_loc <= ch["end_locator"]:
                        chosen = ch
                        break
                    if ch["locator"] <= cur_loc:
                        chosen = ch
            resolved = {
                "mode": "chapters",
                "toc_node_ids": [chosen["node_id"]],
                "resolved_from": "current_chapter",
                "resolved_title": chosen["title"],
                "page_range": [chosen["locator"], chosen["end_locator"]],
                "include_front_matter": False,
            }
            if subject_id:
                resolved["subject_id"] = subject_id
            return (
                list(range(chosen["locator"], chosen["end_locator"] + 1)),
                resolved,
                entries,
                len(front_matter_entries),
            )
        # No outline chapters available on a large book: focus a clean ~20-page window around current page
        anchor = cur_loc or 1
        win_start = max(1, anchor - 3)
        win_end = min(u_max, win_start + 19)
        if win_end - win_start < 19 and win_start > 1:
            win_start = max(1, win_end - 19)
        resolved = {
            "mode": "pages",
            "page_range": [win_start, win_end],
            "resolved_from": "current_chapter",
            "include_front_matter": include_fm,
        }
        if subject_id:
            resolved["subject_id"] = subject_id
        return list(range(win_start, win_end + 1)), resolved, entries, 0

    # mode == "full" (default skips front-matter unless explicitly requested)
    resolved["mode"] = "full"
    resolved["include_front_matter"] = include_fm
    if include_fm or not front_matter_entries or not body_entries:
        return list(range(1, u_max + 1)), resolved, entries, 0

    body_locs = list(range(first_body_locator, u_max + 1))
    if not body_locs:
        return list(range(1, u_max + 1)), resolved, entries, 0
    return body_locs, resolved, entries, len(front_matter_entries)


def _resolve_scope_locators(
    unit_count: int,
    outline: Sequence[Any],
    scope: Mapping[str, Any] | None,
    *,
    current_locator: int | None = None,
    explicit_scope: bool = False,
) -> list[int]:
    locs, _, _, _ = resolve_effective_scope(
        unit_count,
        outline,
        scope,
        current_locator=current_locator,
        explicit_scope=explicit_scope,
    )
    return locs


def _compress_page_context(
    repaired_text: str,
    *,
    layout_blocks: Sequence[Mapping[str, Any]] | None = None,
    max_chars: int = 680,
) -> str:
    """Rank headings & equation-dense lines and compress page context to ~450-700 chars."""
    if layout_blocks:
        ranked: list[tuple[int, str]] = []
        for blk in layout_blocks:
            btype = str(blk.get("block_type") or "")
            txt = str(blk.get("text") or "").strip()
            if not txt:
                continue
            prio = (
                3
                if btype == "title"
                else (2 if "equation" in btype or "$" in txt or "=" in txt else 1)
            )
            ranked.append((prio, txt))
        if ranked:
            ranked.sort(key=lambda item: -item[0])
            chosen: list[str] = []
            total = 0
            for _, chunk in ranked:
                if total + len(chunk) + 1 > max_chars:
                    if total < 450:
                        trimmed = safe_truncate_text(chunk, max_chars - total)
                        if trimmed:
                            chosen.append(trimmed)
                    break
                chosen.append(chunk)
                total += len(chunk) + 1
            if chosen:
                return "\n".join(chosen).strip()

    lines = [ln.strip() for ln in str(repaired_text or "").splitlines() if ln.strip()]
    if not lines:
        return ""

    # Prioritize definition/theorem/equation/redline lines
    scored_lines: list[tuple[int, int, str]] = []
    kw_re = re.compile(
        r"(定义|定理|公理|推论|定律|公式|注意|易错|条件|Theorem|Definition|Law|\$|=)"
    )
    for idx, ln in enumerate(lines):
        if len(ln) <= 3 and ln.isdigit():
            continue  # skip bare page numbers
        score = 2 if kw_re.search(ln) else (1 if idx < 3 else 0)
        scored_lines.append((score, idx, ln))

    scored_lines.sort(key=lambda item: (-item[0], item[1]))
    kept_indices: list[int] = []
    acc = 0
    for _, idx, ln in scored_lines:
        if acc + len(ln) + 1 > max_chars:
            if acc < 420:
                kept_indices.append(idx)
            break
        kept_indices.append(idx)
        acc += len(ln) + 1
    kept_indices.sort()
    result = "\n".join(lines[i] for i in kept_indices)
    return safe_truncate_text(result, max_chars)


_SUBJECT_TERMS = {
    "h_phys": (
        "物理",
        "运动学",
        "牛顿",
        "动量",
        "加速度",
        "电路",
        "力学",
        "电磁学",
        "热力学",
        "光学",
        "量子",
        "physics",
        "kinematics",
        "one dimensional motion",
        "mechanics",
        "electromagnetism",
        "thermodynamics",
        "optics",
    ),
    "u_calc": (
        "微积分",
        "导数",
        "极限",
        "积分",
        "微分",
        "级数",
        "calculus",
        "derivatives",
        "integrals",
        "differential equations",
    ),
    "u_linalg": (
        "线性代数",
        "特征值",
        "矩阵",
        "向量空间",
        "行列式",
        "linear algebra",
        "eigenvalues",
        "matrices",
    ),
    "u_prob": (
        "概率",
        "随机变量",
        "正态分布",
        "数理统计",
        "贝叶斯",
        "马尔可夫",
        "probability",
        "statistics",
        "stochastic",
        "bayes",
    ),
    "h_math": ("函数", "几何", "数学", "math", "mathematics", "algebra"),
    "h_chem": (
        "化学",
        "摩尔",
        "无机化学",
        "有机化学",
        "氧化还原",
        "化学平衡",
        "元素周期",
        "chemistry",
        "organic chemistry",
        "inorganic chemistry",
        "stoichiometry",
        "electrochemistry",
    ),
    "h_bio": (
        "生物学",
        "细胞",
        "遗传",
        "分子生物学",
        "生理学",
        "生态学",
        "基因",
        "代谢",
        "光合作用",
        "细胞呼吸",
        "biology",
        "genetics",
        "molecular biology",
        "physiology",
        "biochemistry",
    ),
    "cs": (
        "算法",
        "数据结构",
        "计算机",
        "编程",
        "操作系统",
        "计算机网络",
        "数据库",
        "编译原理",
        "分布式",
        "computer science",
        "python",
        "programming",
        "algorithms",
        "operating systems",
        "databases",
        "networking",
        "data structures",
    ),
    "econ": (
        "经济学",
        "宏观经济学",
        "微观经济学",
        "金融学",
        "财政",
        "货币政策",
        "计量经济学",
        "economics",
        "microeconomics",
        "macroeconomics",
        "finance",
        "econometrics",
        "monetary policy",
    ),
    "history": (
        "历史",
        "世界史",
        "中国史",
        "近代史",
        "古代史",
        "文明史",
        "history",
        "world history",
        "ancient history",
        "modern history",
        "historiography",
    ),
    "law": (
        "法学",
        "法律",
        "民法",
        "刑法",
        "宪法",
        "行政法",
        "商法",
        "诉讼法",
        "法理",
        "law",
        "constitutional law",
        "civil law",
        "criminal law",
        "jurisprudence",
        "contract law",
    ),
    "med": (
        "医学",
        "临床医学",
        "药理学",
        "病理学",
        "解剖学",
        "免疫学",
        "内科学",
        "medicine",
        "anatomy",
        "pharmacology",
        "pathology",
        "immunology",
        "clinical medicine",
    ),
    "general": (
        "伦理学",
        "心理学",
        "文学",
        "语言学",
        "哲学",
        "社会学",
        "政治学",
        "ethics",
        "psychology",
        "philosophy",
        "literature",
        "linguistics",
        "sociology",
        "political science",
    ),
}


def _infer_subject_id(
    title: str, sample_text: str, *, outline: str = "", selected: str = ""
) -> str:
    if selected in {*_SUBJECT_TERMS, "j_math", "j_phys", "j_chem"}:
        return selected

    def score(text: str, words: tuple[str, ...]) -> int:
        normalized = re.sub(r"[-_]+", " ", text.lower())
        return sum(
            bool(re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", normalized))
            if word.isascii()
            else word in normalized
            for word in words
        )

    ranked = sorted(
        (
            (
                8 * min(2, score(title, terms))
                + 3 * min(2, score(outline, terms))
                + min(3, score(sample_text, terms)),
                subject,
            )
            for subject, terms in _SUBJECT_TERMS.items()
        ),
        reverse=True,
    )
    best, runner = ranked[:2]
    return best[1] if best[0] >= 2 and best[0] > runner[0] else "general"


def run_stage0_precheck(
    store: ReadingStore,
    material_id: str,
    *,
    scope: Mapping[str, Any] | None = None,
    language: str = "zh",
    extra_sources: Sequence[Mapping[str, Any]] = (),
    enable_pdfium_layout: bool = True,
    eager_all_pages: bool = True,
    current_locator: int | None = None,
    explicit_scope: bool = False,
) -> Stage0Context:
    """Zero-token local pre-check (< 50ms).

    When ``eager_all_pages=False`` on large materials (>24 pages), only the
    outline and <=21 representative sample pages are read upfront so the
    Skeleton-First frame can stream immediately; remaining pages hydrate lazily
    per branch without blocking the event loop.
    """
    mid = store._validate_id(material_id)
    from deeptutor.multi_user.learning_access import assert_learning_material

    assert_learning_material(mid)
    manifest = store.manifest(mid)
    unit_count = max(1, int(manifest.unit_count or 1))
    raw_outline = store.outline(mid)
    target_locs, resolved_scope, classified_outline, skipped_fm = resolve_effective_scope(
        unit_count,
        raw_outline,
        scope,
        current_locator=current_locator,
        explicit_scope=explicit_scope,
    )
    include_fm = bool(resolved_scope.get("include_front_matter", False))
    target_loc_set = set(target_locs)

    # Unwrap any document-root / single-container wrapper before sampling so chapter headings stay top-level
    filtered_outline: list[dict[str, Any]] = []
    for entry in _unwrap_document_root_outline(classified_outline):
        if not include_fm and entry["is_front_matter"]:
            continue
        loc = entry["locator"]
        if target_loc_set and loc not in target_loc_set:
            continue
        filtered_outline.append(entry)
    filtered_outline = _unwrap_document_root_outline(filtered_outline)

    if len(filtered_outline) > 60:
        sampled_outline = _sample_outline_preserving_top(filtered_outline, 120)
    else:
        sampled_outline = filtered_outline[:60]

    outline_dicts: list[dict[str, Any]] = [
        {
            "index": entry["index"],
            "node_id": entry["node_id"],
            "title": entry["title"],
            "level": entry["level"],
            "locator": entry["locator"],
            "end_locator": entry["end_locator"],
            "is_front_matter": entry["is_front_matter"],
        }
        for entry in sampled_outline
    ]

    raw_pdf: Path | None = None
    try:
        raw_pdf = store.render_path(mid)
    except Exception:
        raw_pdf = None
    is_pdf = bool(manifest.render_mode == "pdf" and raw_pdf is not None and raw_pdf.is_file())

    unit_texts: dict[int, str] = {}
    compressed_pages: dict[int, str] = {}
    anomalies: dict[int, dict[str, Any]] = {}
    pages_loaded: set[int] = set()

    preload_locs = (
        target_locs
        if eager_all_pages or len(target_locs) <= LARGE_MATERIAL_EAGER_PAGE_LIMIT
        else _select_fast_preload_locators(target_locs, outline_dicts)
    )

    # Keep Stage 0 strictly fast (< 50ms): only invoke PDFium layout blocks on modest ranges
    use_pdfium = enable_pdfium_layout and is_pdf and len(target_locs) <= 16
    pdfium_fn = None
    if use_pdfium:
        try:
            from deeptutor.services.pdf_backend.pdfium_engine import extract_pdfium_layout_blocks

            pdfium_fn = extract_pdfium_layout_blocks
        except Exception:
            pdfium_fn = None

    started = time.perf_counter()
    for loc in preload_locs:
        raw_txt = _read_store_unit_text(store, mid, manifest.revision, loc)
        repaired_txt, _ = _safe_repair_type1_math_text(raw_txt or "")
        unit_texts[loc] = repaired_txt
        pages_loaded.add(loc)
        rep = sniff_formula_anomalies(repaired_txt)
        if rep.corrupted:
            anomalies[loc] = rep.to_dict()

        blocks = None
        if (
            pdfium_fn is not None
            and raw_pdf is not None
            and (time.perf_counter() - started) < 0.035
        ):
            try:
                layout_res = pdfium_fn(raw_pdf, loc)
                if isinstance(layout_res, dict):
                    blocks = layout_res.get("blocks")
            except Exception:
                blocks = None
        compressed_pages[loc] = _compress_page_context(repaired_txt, layout_blocks=blocks)

    title = safe_truncate_text(manifest.title or manifest.filename or mid, 160) or mid
    sample_body = " ".join(compressed_pages.get(loc, "") for loc in preload_locs[:3])
    subject_id = _infer_subject_id(
        title,
        sample_body,
        outline=" ".join(item["title"] for item in outline_dicts),
        selected=str((scope or {}).get("subject_id") or getattr(manifest, "subject_id", "") or ""),
    )

    sha = str(getattr(manifest, "source_hash", "") or "")
    if not re.fullmatch(r"[0-9a-f]{16,64}", sha):
        sha = hashlib.sha256(mid.encode("utf-8")).hexdigest()[:16]

    source_sizes = {mid: unit_count}
    for item in extra_sources:
        other = str(item.get("material_id") or item.get("materialId") or "").strip()
        if other and other not in source_sizes:
            assert_learning_material(other)
            source_sizes[other] = int(store.manifest(other).unit_count)
    return Stage0Context(
        material_id=mid,
        title=title,
        subject_id=subject_id,
        language=language or "zh",
        unit_count=unit_count,
        material_revision=max(1, int(manifest.revision or 1)),
        source_sha256=sha,
        outline=outline_dicts,
        target_locators=target_locs,
        unit_texts=unit_texts,
        compressed_pages=compressed_pages,
        anomalies=anomalies,
        is_pdf=is_pdf,
        raw_path=raw_pdf,
        extra_sources=[dict(s) for s in extra_sources],
        source_sizes=source_sizes,
        pages_loaded=pages_loaded,
        include_front_matter=include_fm,
        skipped_front_matter_count=skipped_fm,
        resolved_scope=resolved_scope,
    )


# ---------------------------------------------------------------------------
# Skeleton-First Builder (< 300ms, 0 LLM Tokens)
# ---------------------------------------------------------------------------


def build_skeleton_payload(
    stage0: Stage0Context,
    *,
    deck_id: str,
    db_path: Path | None,
    preferred_archetype: str = "auto",
    aspect_target: str = DEFAULT_ASPECT_TARGET,
    exam_date: str | None = None,
) -> dict[str, Any]:
    """Build valid L1 KnowledgeSheetPage skeleton + live FSRS heatmap in < 300ms (0 LLM tokens)."""
    exam_parsed = _parse_exam_target(exam_date)
    exam_ts = exam_parsed[2] if exam_parsed else None
    telemetry = _collect_page_learning_telemetry(
        db_path, stage0.material_id, exam_ts=exam_ts, restrict_scope=True
    )

    page_id = "pg_skeleton_1"
    root_id = make_node_id(page_id, "root", "root", stage0.title, stage0.target_locators[0])

    # Choose 2..5 L1 pillars from outline or evenly sampled target_locators.
    # Dynamically resolve top outline level (handles document-root wrapped PDFs where top level is L2+)
    # and promote subsections when scoped to a single parent chapter.
    l1_entries: list[tuple[str, int]] = []
    pool_outline = [
        e
        for e in stage0.outline
        if stage0.include_front_matter
        or not (e.get("is_front_matter") or is_front_matter_title(str(e.get("title") or "")))
    ]
    top_outline = _select_top_outline_entries(pool_outline)
    if top_outline:
        for entry in top_outline[:5]:
            l1_entries.append((str(entry["title"]), int(entry["locator"])))
    else:
        locs = stage0.target_locators
        step = max(1, len(locs) // min(4, len(locs)))
        sampled = locs[::step][:4]
        zh = stage0.language.lower().startswith("zh")
        for loc in sampled:
            txt = (stage0.compressed_pages.get(loc) or "").splitlines()
            fallback_heading = f"第 {loc} 页要点" if zh else f"Page {loc}"
            heading = (safe_truncate_text(txt[0], 36) if txt else "") or fallback_heading
            l1_entries.append((heading, loc))

    root_title = safe_truncate_text(stage0.title, 140) or stage0.title[:140]
    page_title = safe_truncate_text(stage0.title, 120) or stage0.title[:120]
    nodes: list[dict[str, Any]] = [
        {
            "id": root_id,
            "parentId": None,
            "orderIndex": 0,
            "tier": "root",
            "zoomLevel": "L1",
            "title": root_title,
        }
    ]
    edges: list[dict[str, Any]] = []

    from deeptutor.reading.knowledge_sheet import _compute_metrics_for_pages, summarize_deck_heatmap

    for idx, (ptitle, loc) in enumerate(l1_entries):
        safe_ptitle = safe_truncate_text(ptitle, 140) or ptitle[:140]
        safe_quote = safe_truncate_text(ptitle, 160) or ptitle[:160]
        pid = make_node_id(page_id, "pillar", root_id, ptitle, loc)
        fsrs = _compute_metrics_for_pages([loc], telemetry, exam_active=exam_ts is not None)
        nodes.append(
            {
                "id": pid,
                "parentId": root_id,
                "orderIndex": idx,
                "tier": "pillar",
                "zoomLevel": "L1",
                "title": safe_ptitle,
                "sourceAnchors": [
                    {
                        "materialId": stage0.material_id,
                        "locator": loc,
                        "quote": safe_quote,
                        "groundingType": "verbatim_source",
                        "matchScore": 0.9,
                    }
                ],
                "fsrsMetrics": fsrs,
            }
        )
        edges.append(
            {
                "id": f"e_skel_{idx}",
                "source": root_id,
                "target": pid,
                "kind": "brace_child",
            }
        )

    archetype = preferred_archetype if preferred_archetype in VALID_ARCHETYPES else "brace_taxonomy"
    if archetype == "decision_router":
        edges = []
        for idx, n in enumerate(nodes[1:]):
            n["tier"] = "decision"
            n["conditionBadge"] = {"lines": [f"判别条件 {idx + 1}"], "clozeable": True}
            if idx == 0:
                edges.append(
                    {
                        "id": f"e_skel_{idx}",
                        "source": root_id,
                        "target": n["id"],
                        "kind": "brace_child",
                    }
                )
            else:
                edges.append(
                    {
                        "id": f"e_skel_{idx}",
                        "source": nodes[1]["id"],
                        "target": n["id"],
                        "kind": "decision_yes" if idx == 1 else "decision_branch",
                        "conditionLabel": "满足条件" if idx == 1 else f"分支 {idx}",
                    }
                )
    elif archetype == "pathway_web":
        edges = []
        for idx, n in enumerate(nodes[1:]):
            n["tier"] = "species"
            if idx == 0:
                edges.append(
                    {
                        "id": f"e_skel_{idx}",
                        "source": root_id,
                        "target": n["id"],
                        "kind": "brace_child",
                    }
                )
            else:
                edges.append(
                    {
                        "id": f"e_skel_{idx}",
                        "source": nodes[idx]["id"],
                        "target": n["id"],
                        "kind": "transforms",
                        "conditionLabel": "转化条件",
                    }
                )
    elif archetype == "chrono_causal_lane":
        edges = []
        for idx, n in enumerate(nodes[1:]):
            n["tier"] = "milestone"
            n["laneId"] = "lane_1"
            if idx == 0:
                edges.append(
                    {
                        "id": f"e_skel_{idx}",
                        "source": root_id,
                        "target": n["id"],
                        "kind": "brace_child",
                    }
                )
            else:
                edges.append(
                    {
                        "id": f"e_skel_{idx}",
                        "source": nodes[idx]["id"],
                        "target": n["id"],
                        "kind": "causal_next",
                        "conditionLabel": "演进推进",
                    }
                )

    page: dict[str, Any] = {
        "pageId": page_id,
        "pageOrder": 0,
        "title": page_title,
        "primaryArchetype": archetype,
        "aspectTarget": aspect_target
        if aspect_target in {"a4_landscape", "a3_poster", "infinite_canvas"}
        else DEFAULT_ASPECT_TARGET,
        "pageSpan": [stage0.target_locators[0], stage0.target_locators[-1]],
        "nodes": nodes,
        "edges": edges,
    }
    if archetype == "axiom_derivation":
        center_id = nodes[1]["id"] if len(nodes) > 1 else root_id
        page["layoutConfig"] = {
            "direction": "BIDIRECTIONAL_Y",
            "centerAxiomNodeId": center_id,
            "upwardAxisLabel": "前置推导",
            "downwardAxisLabel": "推论延伸",
        }
    elif archetype == "contrast_matrix":
        cm_entries = list(l1_entries[:2]) if l1_entries else [(stage0.title, 1)]
        while len(cm_entries) < 2:
            cm_entries.append((f"补充要点 {len(cm_entries) + 1}", cm_entries[0][1]))
        page["contrastMatrix"] = {
            "groups": [
                {
                    "groupId": "grp_skel",
                    "title": page_title,
                    "columns": [
                        {"key": "cond", "label": "核心条件"},
                        {"key": "note", "label": "要点"},
                    ],
                    "rows": [
                        {
                            "rowId": f"r_skel_{idx}",
                            "itemLabel": safe_truncate_text(ptitle, 96) or ptitle[:96],
                            "cells": {"cond": "待提炼", "note": f"p.{loc}"},
                            "sourceLocator": loc,
                        }
                        for idx, (ptitle, loc) in enumerate(cm_entries)
                    ],
                }
            ]
        }
    elif archetype == "decision_router":
        page["layoutConfig"] = {
            "direction": "TB",
            "maxDepth": 4,
        }
    elif archetype == "pathway_web":
        page["layoutConfig"] = {
            "direction": "LR",
            "elkAlgorithm": "layered",
        }
    elif archetype == "chrono_causal_lane":
        page["layoutConfig"] = {
            "direction": "LR",
            "lanes": [
                {
                    "laneId": "lane_1",
                    "label": "阶段演进",
                    "timeMarker": "主线",
                }
            ],
        }
    else:
        page["layoutConfig"] = {
            "direction": "LR",
            "rootOrientation": "vertical_rl",
            "maxDepth": 3,
        }

    page["budgetMetrics"] = estimate_page_metrics(page)
    heatmap = summarize_deck_heatmap({"pages": [page]})
    return {
        "deck_id": deck_id,
        "revision": 1,
        "pages": [page],
        "fsrs_heatmap": heatmap,
    }


# ---------------------------------------------------------------------------
# Stage 1: Architect (<= 1,200 output tokens)
# ---------------------------------------------------------------------------


def _scope_plan_budget(target_page_count: int) -> tuple[int, int, int]:
    """Return (max_pages, target_max_branches, hard_max_total_branches) proportional to scope size."""
    n = max(1, int(target_page_count or 1))
    if n <= 2:
        return 1, 2, 2
    if n <= 6:
        return 1, 4, 5
    if n <= 20:
        return 2, 5, 6
    return 23, 25, 115


def _architect_system_prompt(
    unit_count: int,
    *,
    scope_min: int = 1,
    scope_max: int | None = None,
    include_front_matter: bool = False,
    target_page_count: int | None = None,
) -> str:
    s_max = unit_count if scope_max is None else max(scope_min, min(unit_count, scope_max))
    scope_pages = (
        max(1, int(target_page_count))
        if target_page_count is not None
        else max(1, s_max - scope_min + 1)
    )
    max_pages, target_max_branches, _ = _scope_plan_budget(scope_pages)
    if scope_pages <= 2:
        granularity_rule = (
            f"3. 【小范围紧凑规划】当前范围仅 {scope_pages} 页：必须输出单页（atlasSplit=false，pages 长度=1），"
            f"合并规划 1~{target_max_branches} 个高内聚分支（严禁把 {scope_pages} 页拆成多张专题页或 4 个以上细碎空枝）。\n"
        )
    elif scope_pages <= 6:
        granularity_rule = (
            f"3. 【小范围紧凑规划】当前范围仅 {scope_pages} 页：输出单页（atlasSplit=false，pages 长度=1），"
            f"规划 2~{target_max_branches} 个核心分支，避免过度拆分。\n"
        )
    elif scope_pages <= 20:
        granularity_rule = (
            f"3. 【单章适中粒度】当前范围为单章 {scope_pages} 页：规划 1~{max_pages} 张专题页、"
            f"总分支数严格控制在 3~{target_max_branches} 个（将相邻小节或章末速查自然归并，每支覆盖 2~4 页核心内容，避免过多细碎分支）。\n"
        )
    else:
        granularity_rule = "3. 【防面条化分图】单页预计叶节点槽位上限为 26；超出时（或长书多章）拆成多张专题页（每页 ≤ 5 个分支，总专题页 ≤ 23 页）。\n"
    fm_rule = (
        ""
        if include_front_matter
        else (
            "5. 【跳过前置非正文】严禁为「前言/序/致谢/目录/使用说明/阅读路线/符号表/缩略语/版权页/"
            "Preface/Acknowledgments/Table of Contents/Notation/Foreword」等非正文前置页分配专题页或分支，仅规划学科正文核心知识。\n"
        )
    )
    last_num = "6" if fm_rule else "5"
    return (
        "你是 Lucern 知识架构师（Architect）。你的任务是将教材/讲义目录与每节摘要规划为出版级知识图集（Atlas Deck）骨架。\n"
        "硬性规则：\n"
        "1. 【Cowan 4±1 铁律】任意一级分支的子节点数严格控制在 2~5 个；若某节并列概念超过 5 个，必须归纳抽象为 2~4 个上位支柱（pillar）。\n"
        "2. 【版式路由】为每一页选择最贴合学科认知结构的 primaryArchetype（6 选 1）：\n"
        "   - brace_taxonomy：概念树/运动或力的性质分类/公式派生体系\n"
        "   - axiom_derivation：围绕 1~2 条中心公理向不同维度（如时间/位移）推导的定律网\n"
        "   - contrast_matrix：≥3 组易混方法/实验电路/定理适用条件的横向多维对照\n"
        '   - decision_router：解题审题决策树/临床鉴别或电路故障诊断路由（tier="decision" + decision_yes/decision_no/decision_branch 边）\n'
        '   - pathway_web：化学反应网/代谢通路/状态转化有向网络（tier="species" + transforms/cross_link 边 + elkAlgorithm）\n'
        '   - chrono_causal_lane：历史演进/实验发展史/论文论证脉络泳道（tier="milestone" + layoutConfig.lanes[] + node.laneId + causal_next 边）\n'
        f"{granularity_rule}"
        f"4. 【页码忠实】pageSpan 必须严格落在输入提供的页码范围内 [{scope_min}, {s_max}]，严禁编造页码。\n"
        f"{fm_rule}"
        f"{last_num}. 仅输出合法 JSON，不输出任何解释或 Markdown 围栏以外文本。"
    )


def _fallback_architect_plan(
    stage0: Stage0Context,
    *,
    preferred_archetype: str = "auto",
) -> dict[str, Any]:
    locs = stage0.target_locators or [1]
    start_loc, end_loc = locs[0], locs[-1]
    archetype = preferred_archetype if preferred_archetype in VALID_ARCHETYPES else "brace_taxonomy"

    pool_outline = [
        e
        for e in stage0.outline
        if stage0.include_front_matter
        or not (e.get("is_front_matter") or is_front_matter_title(str(e.get("title") or "")))
    ]
    # Dynamically select top-level outline entries (supporting document-root wrapped PDFs where top level is L2+)
    # and promote subsections in single-chapter scope without mixing chapter headers with their children.
    entries = _select_top_outline_entries(pool_outline)

    resolved_chapter_title = str(stage0.resolved_scope.get("resolved_title") or "").strip()
    page_base_title = (
        resolved_chapter_title
        if resolved_chapter_title and resolved_chapter_title not in stage0.title
        else stage0.title
    )

    branches: list[dict[str, Any]] = []
    if entries:
        if len(entries) > FALLBACK_MAX_BRANCHES:
            # Group dense flat outlines (e.g. 60+ L1 sections in a 300-page textbook)
            # into <= FALLBACK_MAX_BRANCHES thematic chapter groups so Stage 2 completes
            # reliably within budget instead of firing 60+ serial/queued LLM calls.
            group_size = (len(entries) + FALLBACK_MAX_BRANCHES - 1) // FALLBACK_MAX_BRANCHES
            for g_idx, start_i in enumerate(range(0, len(entries), group_size)):
                grp = entries[start_i : start_i + group_size]
                b_start = max(start_loc, min(end_loc, int(grp[0]["locator"])))
                b_end = end_loc
                nxt_i = start_i + group_size
                if nxt_i < len(entries):
                    nxt = int(entries[nxt_i]["locator"])
                    b_end = max(b_start, min(end_loc, nxt - 1))
                sub_concepts = [safe_truncate_text(str(item["title"]), 80) for item in grp[:4]]
                b_title = safe_truncate_text(str(grp[0]["title"]), 80)
                branches.append(
                    {
                        "branchId": f"b_{g_idx + 1}",
                        "title": b_title,
                        "pageSpan": [b_start, b_end],
                        "subConcepts": sub_concepts or [b_title],
                    }
                )
        else:
            for idx, entry in enumerate(entries):
                entry_level = int(entry.get("level") or 1)
                b_start = max(start_loc, min(end_loc, int(entry["locator"])))
                b_end = min(end_loc, int(entry.get("end_locator") or end_loc))
                if idx + 1 < len(entries):
                    nxt = int(entries[idx + 1]["locator"])
                    if nxt > b_start:
                        b_end = min(b_end, nxt - 1)
                b_end = max(b_start, min(end_loc, b_end))
                sub_concepts = [
                    safe_truncate_text(str(sub["title"]), 80)
                    for sub in pool_outline
                    if int(sub.get("level") or 1) > entry_level
                    and b_start <= int(sub["locator"]) <= b_end
                ][:4]
                b_title = safe_truncate_text(str(entry["title"]), 80)
                if not sub_concepts:
                    sub_concepts = [b_title]
                branches.append(
                    {
                        "branchId": f"b_{idx + 1}",
                        "title": b_title,
                        "pageSpan": [b_start, b_end],
                        "subConcepts": sub_concepts,
                    }
                )
    else:
        # Partition target_locators into contiguous branches capped at <=20 for 200-500p books
        chunk = (
            max(1, min(10, len(locs) // 4))
            if len(locs) <= 40
            else max(
                5,
                (len(locs) + FALLBACK_NO_OUTLINE_MAX_BRANCHES - 1)
                // FALLBACK_NO_OUTLINE_MAX_BRANCHES,
            )
        )
        for idx in range(0, len(locs), chunk):
            sub_locs = locs[idx : idx + chunk]
            if not sub_locs:
                continue
            first_line = (stage0.compressed_pages.get(sub_locs[0]) or "").splitlines()
            b_title = (
                safe_truncate_text(first_line[0], 36) if first_line else f"专题 {len(branches) + 1}"
            )
            branches.append(
                {
                    "branchId": f"b_{len(branches) + 1}",
                    "title": b_title,
                    "pageSpan": [sub_locs[0], sub_locs[-1]],
                    "subConcepts": [b_title],
                }
            )

    # Multi-page partition for >5 branches (<= 5 branches/page, <= 23 pages; pack 3..5/page cleanly)
    if len(branches) > 5:
        max_pages = 23
        per_page = max(3, min(5, (len(branches) + max_pages - 1) // max_pages))
        if len(branches) > max_pages * 5:
            per_page = 5
        pages_out: list[dict[str, Any]] = []
        for p_idx, start_i in enumerate(range(0, len(branches), per_page)):
            if len(pages_out) >= max_pages:
                # Fold remaining branches into last page capped at 5 or keep covered span
                last_p = pages_out[-1]
                last_span = last_p["pageSpan"]
                last_span[1] = max(last_span[1], branches[-1]["pageSpan"][1])
                last_p["branches"][-1]["pageSpan"][1] = last_span[1]
                break
            chunk_b = branches[start_i : start_i + per_page]
            p_start = chunk_b[0]["pageSpan"][0]
            p_end = chunk_b[-1]["pageSpan"][1]
            p_title = (
                f"{safe_truncate_text(page_base_title, 64)} · {safe_truncate_text(chunk_b[0]['title'], 44)}"
                if len(branches) > per_page
                else safe_truncate_text(page_base_title, 120)
            )
            pages_out.append(
                {
                    "pageId": f"pg_{p_idx + 1}",
                    "title": safe_truncate_text(p_title, 120),
                    "coreThesis": safe_truncate_text(
                        f"{chunk_b[0]['title']} 核心知识体系与判据约束", 200
                    ),
                    "primaryArchetype": archetype,
                    "pageSpan": [p_start, p_end],
                    "footerKind": "method_summary",
                    "branches": chunk_b,
                }
            )
        if pages_out:
            return {
                "atlasSplit": len(pages_out) > 1,
                "pages": pages_out,
            }

    return {
        "atlasSplit": False,
        "pages": [
            {
                "pageId": "pg_main",
                "title": safe_truncate_text(page_base_title, 120),
                "coreThesis": safe_truncate_text(f"{page_base_title} 核心知识体系与判据约束", 200),
                "primaryArchetype": archetype,
                "pageSpan": [start_loc, end_loc],
                "footerKind": "method_summary",
                "branches": branches[:5],
            }
        ],
    }


def _normalize_architect_plan(
    raw_plan: Any,
    stage0: Stage0Context,
    *,
    preferred_archetype: str = "auto",
) -> dict[str, Any]:
    if (
        not isinstance(raw_plan, Mapping)
        or not isinstance(raw_plan.get("pages"), list)
        or not raw_plan["pages"]
    ):
        return _fallback_architect_plan(stage0, preferred_archetype=preferred_archetype)

    u_min = max(1, stage0.target_locators[0]) if stage0.target_locators else 1
    u_max = (
        min(stage0.unit_count, stage0.target_locators[-1])
        if stage0.target_locators
        else stage0.unit_count
    )

    def _clamp_span(span: Any) -> list[int]:
        if isinstance(span, (list, tuple)) and len(span) >= 2:
            try:
                s = max(u_min, min(u_max, int(span[0])))
                e = max(s, min(u_max, int(span[1])))
                return [s, e]
            except (TypeError, ValueError):
                pass
        return [u_min, u_max]

    norm_pages: list[dict[str, Any]] = []
    for p_idx, rp in enumerate(raw_plan["pages"][:23]):
        if not isinstance(rp, Mapping):
            continue
        p_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(rp.get("pageId") or f"pg_{p_idx + 1}"))[:48]
        if len(p_id) < 2:
            p_id = f"pg_{p_idx + 1}"
        p_title = safe_truncate_text(
            str(rp.get("title") or stage0.title), 120
        ) or safe_truncate_text(stage0.title, 120)
        if not stage0.include_front_matter and is_front_matter_title(p_title):
            continue
        arch = str(rp.get("primaryArchetype") or "brace_taxonomy").strip()
        if preferred_archetype in VALID_ARCHETYPES:
            arch = preferred_archetype
        elif arch not in VALID_ARCHETYPES:
            arch = "brace_taxonomy"
        p_span = _clamp_span(rp.get("pageSpan"))

        raw_branches = rp.get("branches") if isinstance(rp.get("branches"), list) else []
        norm_branches: list[dict[str, Any]] = []
        for b_idx, rb in enumerate(raw_branches[:5]):
            if not isinstance(rb, Mapping):
                continue
            b_title = safe_truncate_text(str(rb.get("title") or ""), 80)
            if not b_title:
                continue
            if not stage0.include_front_matter and is_front_matter_title(b_title):
                continue
            b_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(rb.get("branchId") or f"b_{p_idx}_{b_idx}"))[
                :32
            ]
            b_span = _clamp_span(rb.get("pageSpan") or p_span)
            sub_c = [
                safe_truncate_text(str(x), 80)
                for x in (rb.get("subConcepts") or [])
                if str(x or "").strip()
                and (stage0.include_front_matter or not is_front_matter_title(str(x)))
            ][:5]
            if not sub_c:
                sub_c = [b_title]
            norm_branches.append(
                {
                    "branchId": b_id,
                    "title": b_title,
                    "pageSpan": b_span,
                    "subConcepts": sub_c,
                }
            )
        if not norm_branches:
            continue
        norm_pages.append(
            {
                "pageId": p_id,
                "title": p_title,
                "coreThesis": safe_truncate_text(str(rp.get("coreThesis") or ""), 200),
                "primaryArchetype": arch,
                "pageSpan": p_span,
                "footerKind": str(rp.get("footerKind") or "method_summary"),
                "branches": norm_branches,
            }
        )

    if not norm_pages:
        return _fallback_architect_plan(stage0, preferred_archetype=preferred_archetype)

    # Guardrail: prevent LLM Architect from over-fragmenting small page slices or single chapters
    # into excessive pages/branches (e.g. turning a 2-page slice into 2 pages x 4 = 8 tiny branches).
    scope_pages = len(stage0.target_locators) or max(1, u_max - u_min + 1)
    max_pages_allowed, _, hard_max_branches = _scope_plan_budget(scope_pages)

    def _consolidate_branches(branches: list[dict[str, Any]], cap: int) -> list[dict[str, Any]]:
        if len(branches) <= cap:
            return branches
        # Partition sequentially into `cap` balanced cohesive groups preserving page order.
        grouped: list[dict[str, Any]] = []
        n_b = len(branches)
        for g_idx in range(cap):
            start_i = (g_idx * n_b) // cap
            end_i = ((g_idx + 1) * n_b) // cap
            chunk = branches[start_i:end_i]
            if not chunk:
                continue
            g_start = min(int(b["pageSpan"][0]) for b in chunk)
            g_end = max(int(b["pageSpan"][1]) for b in chunk)
            if len(chunk) == 1:
                grouped.append({**chunk[0], "branchId": f"b_{g_idx + 1}"})
                continue
            titles = [str(b["title"]).strip() for b in chunk if str(b.get("title") or "").strip()]
            merged_title = safe_truncate_text(" / ".join(titles[:2]), 80) or titles[0]
            seen_sc: set[str] = set()
            merged_sc: list[str] = []
            for b in chunk:
                for sc in b.get("subConcepts") or [b["title"]]:
                    sc_clean = safe_truncate_text(str(sc), 80)
                    sc_key = _normalize_for_grounding(sc_clean)
                    if sc_clean and sc_key and sc_key not in seen_sc:
                        seen_sc.add(sc_key)
                        merged_sc.append(sc_clean)
                    if len(merged_sc) >= 5:
                        break
                if len(merged_sc) >= 5:
                    break
            grouped.append(
                {
                    "branchId": f"b_{g_idx + 1}",
                    "title": merged_title,
                    "pageSpan": [g_start, g_end],
                    "subConcepts": merged_sc or [merged_title],
                }
            )
        return grouped

    total_norm_branches = sum(len(p["branches"]) for p in norm_pages)
    distinct_archetypes = {p["primaryArchetype"] for p in norm_pages}
    # Never collapse intentionally multi-archetype pages (e.g. 3 pages with 3 distinct archetypes & <= cap branches)
    same_archetype_oversplit = len(norm_pages) > max_pages_allowed and len(distinct_archetypes) == 1
    if scope_pages <= 6 and (total_norm_branches > hard_max_branches or same_archetype_oversplit):
        all_branches: list[dict[str, Any]] = []
        for p in norm_pages:
            all_branches.extend(p["branches"])
        target_cap = min(
            hard_max_branches,
            2 if scope_pages <= 2 and len(all_branches) > 3 else hard_max_branches,
        )
        consolidated = _consolidate_branches(all_branches, target_cap)
        p0 = norm_pages[0]
        comb_span = [
            min(int(p["pageSpan"][0]) for p in norm_pages),
            max(int(p["pageSpan"][1]) for p in norm_pages),
        ]
        # Prefer chapter/scope title when merging multiple per-page sheets back into 1 page
        resolved_title = str(stage0.resolved_scope.get("resolved_title") or "").strip()
        merged_page_title = (
            safe_truncate_text(resolved_title, 120)
            if len(norm_pages) > 1 and resolved_title
            else p0["title"]
        )
        norm_pages = [
            {
                **p0,
                "title": merged_page_title,
                "pageSpan": comb_span,
                "branches": consolidated,
            }
        ]
    elif 7 <= scope_pages <= 20 and (
        total_norm_branches > hard_max_branches or same_archetype_oversplit
    ):
        if len(norm_pages) > max_pages_allowed:
            all_branches = [b for p in norm_pages for b in p["branches"]]
            consolidated = _consolidate_branches(all_branches, hard_max_branches)
            per_page = (len(consolidated) + max_pages_allowed - 1) // max_pages_allowed
            rebuilt_pages: list[dict[str, Any]] = []
            for p_idx in range(0, len(consolidated), per_page):
                sub_b = consolidated[p_idx : p_idx + per_page]
                template = norm_pages[min(len(rebuilt_pages), len(norm_pages) - 1)]
                rebuilt_pages.append(
                    {
                        **template,
                        "pageId": f"pg_{len(rebuilt_pages) + 1}",
                        "pageSpan": [
                            min(int(b["pageSpan"][0]) for b in sub_b),
                            max(int(b["pageSpan"][1]) for b in sub_b),
                        ],
                        "branches": sub_b,
                    }
                )
            norm_pages = rebuilt_pages
        else:
            # Keep <= 2 pages, cap branches proportionally to hard_max_branches
            remaining_cap = hard_max_branches
            for p_idx, pg in enumerate(norm_pages):
                pages_left = len(norm_pages) - p_idx
                share = max(1, (remaining_cap + pages_left - 1) // pages_left)
                pg["branches"] = _consolidate_branches(pg["branches"], min(5, share))
                remaining_cap = max(1, remaining_cap - len(pg["branches"]))

    return {
        "atlasSplit": bool(len(norm_pages) > 1),
        "pages": norm_pages,
    }


@dataclass
class GenerationBudget:
    """One shared monotonic deadline and call allowance, including gap repair."""

    max_calls: int = 48
    seconds: float = 360.0
    calls: int = 0
    failures: int = 0
    exhausted: int = 0
    halted: bool = False
    consecutive_timeouts: int = 0
    stage_timeouts: int = 0
    deadline: float = field(init=False)

    def __post_init__(self) -> None:
        self.deadline = asyncio.get_running_loop().time() + self.seconds

    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline - asyncio.get_running_loop().time())

    def is_overall_expired(self) -> bool:
        return asyncio.get_running_loop().time() >= self.deadline

    def reserve(self) -> float:
        if (
            self.halted
            or self.calls >= self.max_calls
            or asyncio.get_running_loop().time() >= self.deadline
        ):
            raise TimeoutError("Knowledge sheet generation budget exhausted")
        self.calls += 1
        return self.deadline

    def stage_deadline(self, stage_seconds: float) -> tuple[float, bool]:
        overall = self.reserve()
        stage_dl = asyncio.get_running_loop().time() + max(0.01, float(stage_seconds))
        if stage_dl >= overall - 0.005:
            return overall, True
        return stage_dl, False

    def record_success(self) -> None:
        self.consecutive_timeouts = 0

    def record_stage_timeout(
        self,
        *,
        max_consecutive: int | None = None,
        halt_on_limit: bool = True,
        count_as_failure: bool = True,
    ) -> None:
        if self.halted or self.is_overall_expired() or self.calls >= self.max_calls:
            self.failed(TimeoutError("Knowledge sheet generation budget exhausted"))
            return
        limit = CONSECUTIVE_BRANCH_TIMEOUT_LIMIT if max_consecutive is None else max_consecutive
        if count_as_failure:
            self.failures += 1
        self.stage_timeouts += 1
        self.consecutive_timeouts += 1
        if halt_on_limit and self.consecutive_timeouts >= limit:
            self.halted = True
            self.exhausted += 1

    def failed(self, exc: Exception) -> None:
        if isinstance(exc, TimeoutError):
            self.halted = True
            self.exhausted += 1
            return
        self.failures += 1
        status = getattr(exc, "status_code", None)
        if status in {400, 401, 402, 403, 429} or re.search(
            r"\b(400|401|402|403|429)\b|quota", str(exc), re.I
        ):
            self.halted = True
            if status in {402, 429} or re.search(r"\b(402|429)\b|quota", str(exc), re.I):
                self.exhausted += 1


async def _await_with_cancel(
    coro: Awaitable[Any],
    *,
    deadline: float,
    cancel_event: asyncio.Event | None = None,
) -> Any:
    """Await *coro* up to *deadline*, cancelling immediately if *cancel_event* fires."""
    if cancel_event is not None and cancel_event.is_set():
        close = getattr(coro, "close", None)
        if callable(close):
            close()
        raise asyncio.CancelledError()

    task: asyncio.Task[Any] = asyncio.ensure_future(coro)
    cancel_task = asyncio.create_task(cancel_event.wait()) if cancel_event is not None else None
    try:
        async with asyncio.timeout_at(deadline):
            if cancel_task is None:
                return await task
            done, _ = await asyncio.wait(
                {task, cancel_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if task in done:
                return task.result()
            task.cancel()
            try:
                await task
            except BaseException:
                pass
            raise asyncio.CancelledError()
    except BaseException:
        if not task.done():
            task.cancel()
            try:
                await task
            except BaseException:
                pass
        raise
    finally:
        if cancel_task is not None and not cancel_task.done():
            cancel_task.cancel()
            try:
                await cancel_task
            except BaseException:
                pass


async def run_stage1_architect(
    stage0: Stage0Context,
    *,
    preferred_archetype: str = "auto",
    budget: GenerationBudget | None = None,
    llm_complete: Callable[..., Awaitable[str]] | None = None,
    cancel_event: asyncio.Event | None = None,
    stage_timeout_seconds: float | None = None,
) -> tuple[dict[str, Any], dict[str, int]]:
    """Run Stage 1 Architect with hard per-stage timeout, cancel propagation, and outline fallback."""
    import deeptutor.services.llm as llm_pkg
    from deeptutor.services.llm import factory as llm_factory

    default_complete = llm_pkg.complete
    default_stream = llm_pkg.stream
    use_stream_transport = (
        llm_complete is None
        and default_complete is llm_factory.complete
        and default_stream is llm_factory.stream
    )
    caller = llm_complete or default_complete
    sampled_out = _sample_outline_preserving_top(stage0.outline, 60)
    outline_lines = "\n".join(
        f"- [p.{e['locator']}] (L{e['level']}) {e['title']}" for e in sampled_out
    )
    locs = stage0.target_locators
    if len(locs) > 16:
        step_l = len(locs) / 16.0
        sampled_locs = [locs[int(i * step_l)] for i in range(16)]
    else:
        sampled_locs = locs
    summary_lines = "\n".join(
        f"[p.{loc}] {stage0.compressed_pages.get(loc, '')[:280]}" for loc in sampled_locs
    )
    arch_hint = (
        f"Prefer primaryArchetype='{preferred_archetype}'."
        if preferred_archetype in VALID_ARCHETYPES
        else "Choose optimal primaryArchetype per page."
    )
    prompt = (
        f"Material Title: {stage0.title}\n"
        f"Language: {stage0.language}\n"
        f"Unit Range: [1, {stage0.unit_count}] (scope: {stage0.target_locators[0]}..{stage0.target_locators[-1]})\n"
        f"{arch_hint}\n\n"
        f"Outline:\n{outline_lines or '(none)'}\n\n"
        f"Page Summaries:\n{summary_lines or '(none)'}\n\n"
        'Output ONLY valid JSON: {"atlasSplit": false, "pages": [{"pageId": "pg_1", "title": "...", '
        '"coreThesis": "...", "primaryArchetype": "brace_taxonomy|axiom_derivation|contrast_matrix|decision_router|pathway_web|chrono_causal_lane", '
        '"pageSpan": [1, N], "footerKind": "method_summary", '
        '"branches": [{"branchId": "b_1", "title": "...", "pageSpan": [1, N], "subConcepts": ["..."]}]}]}'
    )
    tokens_used = {"prompt_chars": len(prompt), "completion_chars": 0}
    # Keep generous headroom for full reasoning + JSON output without weakening thinking policy.
    architect_max_tokens = 8192
    arch_sys_prompt = _architect_system_prompt(
        stage0.unit_count,
        scope_min=stage0.target_locators[0] if stage0.target_locators else 1,
        scope_max=stage0.target_locators[-1] if stage0.target_locators else stage0.unit_count,
        include_front_matter=stage0.include_front_matter,
        target_page_count=len(stage0.target_locators) or 1,
    )
    stage_timeout = (
        ARCHITECT_STAGE_TIMEOUT_SECONDS
        if stage_timeout_seconds is None
        else float(stage_timeout_seconds)
    )
    capped_by_overall = False
    try:
        budget = budget or GenerationBudget()
        deadline, capped_by_overall = budget.stage_deadline(stage_timeout)

        async def _invoke_architect() -> str:
            if use_stream_transport:
                # Stream over SSE on real reasoning providers so proxy/gateway idle timeouts
                # (~50-60s HTTP 502) never kill long chain-of-thought planning turns.
                chunks: list[str] = []
                gen = default_stream(
                    prompt,
                    system_prompt=arch_sys_prompt,
                    max_tokens=architect_max_tokens,
                    temperature=0.2,
                    max_retries=0,
                )
                async for chunk in gen:
                    if cancel_event is not None and cancel_event.is_set():
                        raise asyncio.CancelledError()
                    if chunk:
                        chunks.append(str(chunk))
                return "".join(chunks)
            return str(
                await caller(
                    prompt,
                    system_prompt=arch_sys_prompt,
                    max_tokens=architect_max_tokens,
                    temperature=0.2,
                    max_retries=0,
                )
                or ""
            )

        raw = await _await_with_cancel(
            _invoke_architect(),
            deadline=deadline,
            cancel_event=cancel_event,
        )
        tokens_used["completion_chars"] = len(str(raw or ""))
        cleaned = level1_clean_json_text(str(raw or ""))
        parsed = _closed_json(cleaned)
        if not isinstance(parsed, dict) or not parsed.get("pages"):
            tokens_used["plan_fallback"] = 1
        plan = _normalize_architect_plan(parsed, stage0, preferred_archetype=preferred_archetype)
        budget.record_success()
        return plan, tokens_used
    except asyncio.CancelledError:
        raise
    except TimeoutError as exc:
        if budget:
            if (
                capped_by_overall
                or budget.halted
                or budget.is_overall_expired()
                or budget.calls >= budget.max_calls
            ):
                budget.failed(exc)
            else:
                # Per-stage architect timeout: degrade cleanly to outline plan without halting Stage 2
                budget.record_stage_timeout(halt_on_limit=False)
        tokens_used["plan_fallback"] = 1
        tokens_used["architect_timeout"] = 1
        logger.warning("Architect stage timed out; falling back to outline plan")
        return _fallback_architect_plan(
            stage0, preferred_archetype=preferred_archetype
        ), tokens_used
    except Exception as exc:  # noqa: BLE001
        if budget:
            budget.failed(exc)
        tokens_used["plan_fallback"] = 1
        logger.warning("Architect unavailable (%s)", type(exc).__name__)
        return _fallback_architect_plan(
            stage0, preferred_archetype=preferred_archetype
        ), tokens_used


# ---------------------------------------------------------------------------
# Stage 2: 4-Level Resilient Streaming Parser + Branch Curator
# ---------------------------------------------------------------------------


def recover_ascii_control_chars(text: str) -> str:
    """Level 1: Restore real ASCII control bytes eaten from single-backslash TeX commands."""
    out = str(text or "")
    for pat, repl in _CTRL_RECOVERY_RULES:
        out = pat.sub(repl, out)
    return out


def level1_clean_json_text(text: str) -> str:
    """Level 1 pipeline: strip thinking blocks, recover control chars, sanitize LaTeX escapes."""
    cleaned, _ = strip_thinking_blocks(str(text or ""))
    if not cleaned:
        return ""
    cleaned = recover_ascii_control_chars(cleaned)
    cleaned = sanitize_latex_json_escapes(cleaned)
    return cleaned


_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", flags=re.DOTALL | re.I)

_EDGE_KIND_ALIASES: dict[str, str] = {
    "derives": "derives_down",
    "derive": "derives_down",
    "derived_from": "derives_up",
    "supports": "cross_link",
    "relates": "cross_link",
    "related": "cross_link",
    "next": "causal_next",
    "causes": "causal_next",
    "leads_to": "causal_next",
    "yes": "decision_yes",
    "no": "decision_no",
    "branch": "decision_branch",
    "child": "brace_child",
    "contrast": "contrasts",
    "compare": "contrasts",
    "transform": "transforms",
}

_SLOT_KEYS: tuple[str, ...] = ("features", "laws", "corollaries", "specialCases", "applications")


def _extract_balanced_json_object(text: str) -> str | None:
    """Return the first balanced JSON object slice in *text* without inventing missing closing braces."""
    start = text.find("{")
    if start < 0:
        return None
    in_str = False
    esc = False
    depth = 0
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]
    return None


def _closed_json(text: str) -> Any:
    # A repair parser may invent the closing braces of an unfinished model turn;
    # only parse strictly closed JSON objects/arrays.
    stripped = str(text or "").strip()
    if not stripped:
        return None
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", stripped, flags=re.I)
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        pass
    fenced = _FENCED_JSON_RE.search(stripped)
    if fenced:
        try:
            return json.loads(fenced.group(1))
        except (TypeError, ValueError):
            pass
    balanced = _extract_balanced_json_object(stripped)
    if balanced:
        try:
            return json.loads(balanced)
        except (TypeError, ValueError):
            pass
    return None


def _valid_model_node(obj: Any) -> bool:
    if not isinstance(obj, dict) or not all(
        isinstance(obj.get(key), str) and obj[key].strip() for key in ("id", "title")
    ):
        return False
    raw_forms = obj.get("formulas")
    forms = [] if raw_forms is None else raw_forms
    raw_anchors = obj.get("sourceAnchors")
    anchors = [] if raw_anchors is None else raw_anchors
    raw_slots = obj.get("slots")
    slots = {} if raw_slots is None else raw_slots
    if not isinstance(slots, dict) or any(
        values is not None
        and (not isinstance(values, list) or not all(isinstance(value, str) for value in values))
        for values in slots.values()
    ):
        return False
    for skey in _SLOT_KEYS:
        if skey in obj and obj[skey] is not None:
            top_val = obj[skey]
            if not (isinstance(top_val, list) and all(isinstance(v, str) for v in top_val)):
                return False
    return (
        isinstance(forms, list)
        and len(forms) <= 12
        and all(
            isinstance(f, dict)
            and isinstance(f.get("latex"), str)
            and 0 < len(f["latex"].strip()) <= 480
            for f in forms
        )
        and isinstance(anchors, list)
        and len(anchors) <= 8
        and all(
            isinstance(a, dict)
            and (
                "materialId" not in a or a["materialId"] is None or isinstance(a["materialId"], str)
            )
            and ("quote" not in a or a["quote"] is None or isinstance(a["quote"], str))
            and (
                a.get("locator") is None
                or type(a["locator"]) is int
                or isinstance(a["locator"], str)
                and re.fullmatch(r"[0-9]{1,9}", a["locator"].strip())
            )
            for a in anchors
        )
        and (
            "tier" not in obj
            or obj["tier"] is None
            or isinstance(obj["tier"], str)
            and obj["tier"] in VALID_TIERS
        )
        and (
            "zoomLevel" not in obj
            or obj["zoomLevel"] is None
            or obj["zoomLevel"] in ("L1", "L2", "L3")
        )
    )


class IncrementalNodeHarvester:
    """Level 2: Streaming brace-depth scanner harvesting complete SheetNode objects from `"nodes": [...]`."""

    def __init__(self) -> None:
        self._buf = ""
        self._nodes_array_start: int | None = None
        self._scan_pos = 0
        self._in_array = False
        self._in_string = False
        self._escape = False
        self._obj_depth = 0
        self._obj_start: int | None = None
        self._seen_keys: set[str] = set()

    def feed(self, chunk: str) -> list[dict[str, Any]]:
        if not chunk:
            return []
        self._buf += chunk
        # Strip closed think blocks on the fly so thinking prose never interferes
        lower = self._buf.lower()
        if any(
            tag in lower
            for tag in (
                "</think>",
                "</thinking>",
                "</thought>",
                "</reasoning>",
                "<|end_of_thought|>",
            )
        ):
            stripped = _THINK_CLOSED_RE.sub("", self._buf)
            if len(stripped) != len(self._buf):
                self._buf = stripped
                # Reset scan pointers safely when think prefix was removed
                self._nodes_array_start = None
                self._scan_pos = 0
                self._in_array = False
                self._in_string = False
                self._escape = False
                self._obj_depth = 0
                self._obj_start = None
                lower = self._buf.lower()

        # Wait if currently inside an unclosed <think>/<thought>/<reasoning> tag without close tag yet
        if (
            ("<think" in lower and "</think" not in lower)
            or ("<thought" in lower and "</thought" not in lower)
            or ("<reasoning" in lower and "</reasoning" not in lower)
            or ("<|begin_of_thought|>" in lower and "<|end_of_thought|>" not in lower)
        ):
            return []

        if self._nodes_array_start is None:
            m = re.search(r'"nodes"\s*:\s*\[', self._buf)
            if not m:
                return []
            self._nodes_array_start = m.end()
            self._scan_pos = m.end()
            self._in_array = True

        harvested: list[dict[str, Any]] = []
        n = len(self._buf)
        while self._scan_pos < n and self._in_array:
            ch = self._buf[self._scan_pos]
            if self._in_string:
                if self._escape:
                    self._escape = False
                elif ch == "\\":
                    self._escape = True
                elif ch == '"':
                    self._in_string = False
                self._scan_pos += 1
                continue

            if ch == '"':
                self._in_string = True
            elif ch == "{":
                if self._obj_depth == 0:
                    self._obj_start = self._scan_pos
                self._obj_depth += 1
            elif ch == "}":
                if self._obj_depth > 0:
                    self._obj_depth -= 1
                    if self._obj_depth == 0 and self._obj_start is not None:
                        raw_obj = self._buf[self._obj_start : self._scan_pos + 1]
                        self._obj_start = None
                        node = self._try_parse_node(raw_obj)
                        if node is not None:
                            dedup = str(node.get("id") or node.get("title") or "")
                            if dedup and dedup not in self._seen_keys:
                                self._seen_keys.add(dedup)
                                harvested.append(node)
            elif ch == "]" and self._obj_depth == 0:
                self._in_array = False
            self._scan_pos += 1

        return harvested

    @staticmethod
    def _try_parse_node(raw_obj: str) -> dict[str, Any] | None:
        cleaned = sanitize_latex_json_escapes(recover_ascii_control_chars(raw_obj))
        obj = _closed_json(cleaned)
        return obj if _valid_model_node(obj) else None


def _normalize_raw_edge(edge: Any) -> dict[str, Any] | None:
    if not isinstance(edge, dict):
        return None
    src = edge.get("source") or edge.get("from")
    tgt = edge.get("target") or edge.get("to")
    if not (isinstance(src, str) and src.strip() and isinstance(tgt, str) and tgt.strip()):
        return None
    raw_kind = str(edge.get("kind") or edge.get("type") or "brace_child").strip()
    kind = (
        raw_kind
        if raw_kind in VALID_EDGE_KINDS
        else _EDGE_KIND_ALIASES.get(raw_kind.lower(), "brace_child")
    )
    out = dict(edge)
    out["source"] = src.strip()
    out["target"] = tgt.strip()
    out["kind"] = kind
    return out


def parse_branch_response_level3(
    raw_text: str,
    *,
    already_harvested: Sequence[dict[str, Any]] = (),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Recover only individually complete, field-checked objects, even on cancellation."""
    cleaned = level1_clean_json_text(raw_text)
    parsed = _closed_json(cleaned)
    if isinstance(parsed, dict):
        candidates = parsed.get("nodes")
        edges = parsed.get("edges")
    else:
        candidates = IncrementalNodeHarvester().feed(cleaned)
        edges = []
    by_id: dict[str, dict[str, Any]] = {}
    for node in [*(candidates if isinstance(candidates, list) else []), *already_harvested]:
        if _valid_model_node(node):
            by_id.setdefault(node["id"], node)
    norm_edges: list[dict[str, Any]] = []
    for e in edges if isinstance(edges, list) else []:
        ne = _normalize_raw_edge(e)
        if ne is not None:
            norm_edges.append(ne)
    return list(by_id.values()), norm_edges


def _branch_curator_system_prompt(branch_title: str, archetype: str = "brace_taxonomy") -> str:
    arch_hint = ""
    if archetype == "decision_router":
        arch_hint = (
            '7. 【决策路由原型】判别分支节点设 tier="decision" 并填写 conditionBadge；'
            '边 kind 优先使用 "decision_yes" / "decision_no" / "decision_branch" 并填写 conditionLabel。\n'
        )
    elif archetype == "pathway_web":
        arch_hint = (
            '7. 【反应/转化网络原型】物质或状态节点设 tier="species"；'
            '边 kind 优先使用 "transforms" / "cross_link"，条件/催化剂/触发事件填 conditionLabel。'
            "严禁在单向反应或已存在反向边（target→source）时设 bidirectional=true；"
            "仅在同一条件下真正可逆平衡（如 ⇌）且无独立反向边时才设 bidirectional=true。\n"
        )
    elif archetype == "chrono_causal_lane":
        arch_hint = (
            '7. 【时序因果泳道原型】里程碑节点设 tier="milestone" 并填写 laneId（如 "lane_1"）；'
            '因果推进边设 kind="causal_next"，跨泳道联动设 "cross_link"；历史纪年须准确标注公元前/公元（BCE/CE）。\n'
        )
    elif archetype == "axiom_derivation":
        arch_hint = "7. 【双向推导原型】若原文存在明确中心公理向前置/推论双向派生，才填写 axisPosition（center/up_1/up_2/down_1/down_2），否则省略。\n"
    return (
        f"你是 Lucern 学科精炼引擎（Branch Curator）。只针对当前分支「{branch_title}」从下方带 [p.X] 标注的原文中提炼出版级高密度知识节点。\n"
        "必须遵守铁律：\n"
        "1. 【高密度、无空凑】每条要点限 28 字内；将要点填入嵌套对象 slots（键限于 features/laws/corollaries/specialCases/applications），仅填写原文确实包含的键，不强行凑齐 5 键。\n"
        '2. 【核心判据与前提红线】conditionBadge 为对象 {"lines":["简短判据"]}；redline 为对象 {"label":"前提红线","text":"最易丢分条件"}。\n'
        '3. 【全学科科学准确与符号安全】严守学科事实准确（化学配平与电荷/价态守恒、物理量纲与矢量方向、生物机理、算法复杂度、经济货币与弹性、历史纪年、法条编号与要件）；无公式的文史/法政/语言学科 formulas 必须为空 []，严禁编造。formulas 中 latex 使用纯 KaTeX 语法（不含外层 $ 符，化学可用 \\\\ce{...}），JSON 内反斜杠双写（如 "\\\\frac{1}{2}at^2"、"\\\\det(tI-A)=0"、"\\\\neq"）。\n'
        "4. 【母公式克制】仅对本支最核心的 1~2 条底层规律标记 isCoreLaw: true，其余标记 false。\n"
        '5. 【严格溯源】sourceAnchors 中 locator 为原文真实整数页码，quote 为该页真实短摘录，groundingType 为 "verbatim_source"；若属归纳补充，设 groundingType="ai_synthesis" 且 locator=null，绝不编造页码。\n'
        "6. 【紧凑合法 JSON】仅输出 1 个紧凑 JSON 对象（总节点数 2~5 个），严格遵循以下字段形状：\n"
        '{"nodes":[{"id":"n1","tier":"concept","title":"概念标题","conditionBadge":{"lines":["适用判据"]},"slots":{"features":["要点"],"laws":["核心规律"],"applications":["应用"]},"formulas":[{"id":"f1","latex":"x^2","isCoreLaw":true}],"redline":{"label":"前提红线","text":"易错前提"},"sourceAnchors":[{"locator":1,"quote":"原文短摘录","groundingType":"verbatim_source"}]}],"edges":[{"source":"n1","target":"n2","kind":"brace_child"}]}\n'
        f"{arch_hint}"
    ).strip()


def _normalize_sheet_node(
    raw: Mapping[str, Any],
    *,
    page_slug: str,
    default_parent_id: str,
    material_id: str,
    default_locator: int,
    order_index: int,
    unit_count: int,
    archetype: str,
    source_sizes: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    title = (
        safe_truncate_text(str(raw.get("title") or f"Concept {order_index + 1}"), 140)
        or f"Concept {order_index + 1}"
    )
    tier = str(raw.get("tier") or "concept").strip().lower()
    if tier not in VALID_TIERS or tier == "root":
        tier = "concept"
    zoom = str(raw.get("zoomLevel") or "L1").strip().upper()
    if zoom not in {"L1", "L2", "L3"}:
        zoom = "L1"

    parent_id = str(raw.get("parentId") or "").strip() or default_parent_id
    if not re.fullmatch(r"^[A-Za-z0-9_-]{2,64}$", parent_id):
        parent_id = default_parent_id

    # Extract primary locator for deterministic ID
    anchors_in = raw.get("sourceAnchors") if isinstance(raw.get("sourceAnchors"), list) else []
    primary_loc: int | None = default_locator
    anchors_out: list[dict[str, Any]] = []
    for a in anchors_in[:8]:
        if not isinstance(a, Mapping):
            continue
        gtype = str(a.get("groundingType") or "verbatim_source").strip()
        if gtype not in {"verbatim_source", "ai_synthesis", "user_note", "mistake_record"}:
            gtype = "verbatim_source"
        source_mid = str(a.get("materialId") or material_id).strip()[:80]
        # Standalone callers may defer secondary-book bounds to Gate 2.
        limit = (
            unit_count
            if source_mid == material_id
            else (source_sizes.get(source_mid, 0) if source_sizes is not None else None)
        )
        loc_raw = a.get("locator")
        if isinstance(loc_raw, str) and re.fullmatch(r"[0-9]{1,9}", loc_raw.strip()):
            loc_raw = int(loc_raw.strip())
        loc_val = None
        if (
            gtype != "ai_synthesis"
            and type(loc_raw) is int
            and loc_raw >= 1
            and (limit is None or loc_raw <= limit)
        ):
            loc_val = loc_raw
        else:
            gtype = "ai_synthesis"
        anchor_obj: dict[str, Any] = {
            "materialId": source_mid if limit != 0 else material_id,
            "locator": loc_val,
            "groundingType": gtype,
        }
        quote = safe_truncate_text(str(a.get("quote") or ""), 160)
        if quote:
            anchor_obj["quote"] = quote
        if isinstance(a.get("matchScore"), (int, float)):
            anchor_obj["matchScore"] = max(0.0, min(1.0, float(a["matchScore"])))
        anchors_out.append(anchor_obj)
        if loc_val is not None and primary_loc == default_locator:
            primary_loc = loc_val

    if not anchors_out:
        anchors_out.append(
            {
                "materialId": material_id,
                "locator": default_locator,
                "quote": safe_truncate_text(title, 160) or title[:160],
                "groundingType": "verbatim_source",
            }
        )

    node_id = make_node_id(page_slug, tier, parent_id, title, primary_loc)

    node: dict[str, Any] = {
        "id": node_id,
        "parentId": parent_id,
        "orderIndex": max(
            0, int(raw.get("orderIndex") if isinstance(raw.get("orderIndex"), int) else order_index)
        ),
        "tier": tier,
        "zoomLevel": zoom,
        "title": title,
        "sourceAnchors": anchors_out,
    }

    raw_sub = raw.get("subtitle") or raw.get("description")
    if raw_sub:
        sub = safe_truncate_text(str(raw_sub), 140)
        if sub:
            node["subtitle"] = sub

    if archetype == "axiom_derivation":
        ax = str(raw.get("axisPosition") or "").strip()
        if ax in {"center", "up_1", "up_2", "down_1", "down_2", "side_left", "side_right"}:
            node["axisPosition"] = ax
    elif archetype == "chrono_causal_lane":
        lane_id = str(raw.get("laneId") or "").strip()[:32]
        if lane_id:
            node["laneId"] = lane_id

    cb = raw.get("conditionBadge")
    if isinstance(cb, str) and cb.strip():
        cb_line = safe_truncate_text(cb, 80)
        if cb_line:
            node["conditionBadge"] = {"lines": [cb_line], "clozeable": True}
    elif isinstance(cb, Mapping):
        lines = [
            safe_truncate_text(str(x), 80) for x in (cb.get("lines") or []) if str(x or "").strip()
        ][:4]
        lines = [ln for ln in lines if ln]
        latex = str(cb.get("latex") or "").strip()[:240]
        if lines or latex:
            cb_obj: dict[str, Any] = {"clozeable": bool(cb.get("clozeable", True))}
            if lines:
                cb_obj["lines"] = lines
            if latex:
                cb_obj["latex"] = latex
            node["conditionBadge"] = cb_obj

    slots_raw = raw.get("slots")
    merged_slots_in: dict[str, Any] = dict(slots_raw) if isinstance(slots_raw, Mapping) else {}
    # Lift top-level slot keys emitted by models that flatten slots onto the node object
    for skey in _SLOT_KEYS:
        if skey not in merged_slots_in and raw.get(skey):
            top_val = raw.get(skey)
            if isinstance(top_val, list):
                merged_slots_in[skey] = top_val
            elif isinstance(top_val, str) and top_val.strip():
                merged_slots_in[skey] = [top_val.strip()]
    if merged_slots_in:
        slots_obj: dict[str, list[str]] = {}
        limits = {
            "features": (6, 260),
            "laws": (8, 320),
            "corollaries": (8, 320),
            "specialCases": (6, 320),
            "applications": (6, 280),
        }
        for skey, (max_items, max_len) in limits.items():
            vals = merged_slots_in.get(skey)
            if isinstance(vals, list):
                cleaned_vals = [
                    safe_truncate_text(str(v), max_len) for v in vals if str(v or "").strip()
                ][:max_items]
                cleaned_vals = [c for c in cleaned_vals if c]
                if cleaned_vals:
                    slots_obj[skey] = cleaned_vals
        if slots_obj:
            node["slots"] = slots_obj

    forms_raw = raw.get("formulas")
    if isinstance(forms_raw, list):
        forms_out: list[dict[str, Any]] = []
        for f_idx, rf in enumerate(forms_raw[:12]):
            if not isinstance(rf, Mapping):
                continue
            flatex = str(rf.get("latex") or "").strip()[:480]
            if not flatex:
                continue
            fid = re.sub(r"[^A-Za-z0-9_-]", "_", str(rf.get("id") or f"{node_id}_f{f_idx}"))[:48]
            f_obj: dict[str, Any] = {
                "id": fid or f"f_{f_idx}",
                "latex": flatex,
                "isCoreLaw": bool(rf.get("isCoreLaw", False)),
                "hasTallFraction": bool(rf.get("hasTallFraction") or "\\frac" in flatex),
                "clozeable": bool(rf.get("clozeable", True)),
                "katexVerified": bool(rf.get("katexVerified", False)),
            }
            if rf.get("label"):
                f_lbl = safe_truncate_text(str(rf["label"]), 64)
                if f_lbl:
                    f_obj["label"] = f_lbl
            if rf.get("clozeMaskLatex"):
                f_obj["clozeMaskLatex"] = str(rf["clozeMaskLatex"]).strip()[:480]
            if rf.get("note"):
                f_obj["note"] = safe_truncate_text(str(rf["note"]), 180)
            forms_out.append(f_obj)
        if forms_out:
            node["formulas"] = forms_out

    rl = raw.get("redline")
    if isinstance(rl, str) and rl.strip():
        rl_text = safe_truncate_text(rl, 280)
        if rl_text:
            node["redline"] = {"label": "前提红线", "text": rl_text, "clozeable": True}
    elif isinstance(rl, Mapping) and str(rl.get("text") or "").strip():
        rl_obj: dict[str, Any] = {
            "label": safe_truncate_text(str(rl.get("label") or "前提红线"), 32) or "前提红线",
            "text": safe_truncate_text(str(rl["text"]), 280),
            "clozeable": bool(rl.get("clozeable", True)),
        }
        if rl.get("latex"):
            rl_obj["latex"] = str(rl["latex"]).strip()[:240]
        node["redline"] = rl_obj

    ex = raw.get("microExample")
    if isinstance(ex, Mapping) and str(ex.get("stem") or "").strip():
        steps = [
            safe_truncate_text(str(s), 320)
            for s in (ex.get("solutionSteps") or [])
            if str(s or "").strip()
        ][:6]
        steps = [s for s in steps if s]
        if not steps:
            steps = ["结合核心要点逐步推导"]
        ex_obj: dict[str, Any] = {
            "stem": safe_truncate_text(str(ex["stem"]), 480),
            "solutionSteps": steps,
            "sympyVerified": "not_applicable",
        }
        if ex.get("title"):
            ex_obj["title"] = safe_truncate_text(str(ex["title"]), 96)
        if ex.get("keyResultLatex"):
            ex_obj["keyResultLatex"] = str(ex["keyResultLatex"]).strip()[:240]
        node["microExample"] = ex_obj

    if isinstance(raw.get("examTags"), list):
        valid_tags = {
            "high_freq",
            "classroom_emphasis",
            "pitfall",
            "critical_boundary",
            "multi_process",
        }
        tags = [str(t) for t in raw["examTags"] if str(t) in valid_tags][:6]
        if tags:
            node["examTags"] = tags

    return node


def _build_branch_context(
    stage0: Stage0Context,
    page_span: Sequence[int],
    max_chars: int = 4800,
    *,
    store: ReadingStore | None = None,
) -> str:
    s = max(1, int(page_span[0]))
    e = max(s, min(stage0.unit_count, int(page_span[1])))
    span_len = e - s + 1
    if span_len > 12:
        # Sample across wide chapters (opening pages + evenly spaced interior + closing page)
        sampled = sorted(
            {s, s + 1, s + 2, e} | {s + int(i * (span_len - 1) / 9.0) for i in range(10)}
        )
        candidate_locs = [loc for loc in sampled if s <= loc <= e]
    else:
        candidate_locs = list(range(s, e + 1))

    chunks: list[str] = []
    acc = 0
    for loc in candidate_locs:
        if (
            loc not in stage0.compressed_pages
            and loc not in stage0.unit_texts
            and store is not None
        ):
            ensure_stage0_page(stage0, store, loc)
        txt = stage0.compressed_pages.get(loc) or stage0.unit_texts.get(loc, "")[:680]
        piece = f"[p.{loc}] {txt}"
        if acc + len(piece) + 2 > max_chars:
            rem = max_chars - acc
            if rem > 40:
                chunks.append(piece[:rem])
            break
        chunks.append(piece)
        acc += len(piece) + 2
    return "\n\n".join(chunks)[:max_chars]


async def _stream_branch_llm(
    prompt: str,
    system_prompt: str,
    *,
    llm_stream: Callable[..., Any] | None = None,
    llm_complete: Callable[..., Awaitable[str]] | None = None,
    max_tokens: int = 1800,
    outcome: Any | None = None,
):
    from deeptutor.services.llm import stream as default_stream

    streamer = llm_stream or default_stream
    if llm_complete is not None and llm_stream is None:
        res = await llm_complete(
            prompt,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            temperature=0.2,
            max_retries=0,
        )
        yield str(res or "")
        return

    call_kwargs: dict[str, Any] = {
        "system_prompt": system_prompt,
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "max_retries": 0,
    }
    if outcome is not None:
        try:
            sig = inspect.signature(streamer)
            if "outcome" in sig.parameters or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            ):
                call_kwargs["outcome"] = outcome
        except (TypeError, ValueError):
            pass

    gen = streamer(prompt, **call_kwargs)
    if inspect.isawaitable(gen) and not hasattr(gen, "__aiter__"):
        res = await gen
        yield str(res or "")
        return
    async for chunk in gen:
        if chunk:
            yield str(chunk)


_FALLBACK_GARBLED_GLYPH_RE = re.compile(r"[\ufffd\ue000-\uf8ff\x00-\x08\x0b\x0c\x0e-\x1f□]+")
# Computer Modern / Latin Modern PDF extraction renders ≠ as standalone "6=" or U+2044 "⁄=".
# Guard against multi-letter words ("Article 6 = ..."), digits ("16 = 21"), and chemical/circuit tokens ("C6=O", "R6=10Ω").
_FALLBACK_CM_NEQ_SPACED_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-zλμνξαβγθ]|\)|\])\s+6\s*\n?\s*=\s*([A-Za-z0-9λμνξαβγθ\(\[\-+])"
)
_FALLBACK_CM_NEQ_TIGHT_RE = re.compile(r"([λμνξαβγθ\)\]])6=\s*([A-Za-z0-9λμνξαβγθ\(\[\-+])")
_FALLBACK_FRAC_NEQ_RE = re.compile(r"\u2044\s*=")
# Match Computer Modern ∑_i artifacts (e.g., "Pi aii", "P i λi", "P k a_k") without corrupting
# cross-discipline English prose ("Pn junction", "Pi is", "Pk value", "Pm concentration", "Pi bond").
_FALLBACK_CM_SUM_RE = re.compile(
    r"(?<![A-Za-z])P\s*([ijkmn])\s+"
    r"(?!(?:in|on|an|un|am|em|im|om|ok|is|it|if|of|or|to|by|at|as|be|do|go|no|so|up|we|us|he|me|my|"
    r"the|and|for|not|but|are|was|has|can|all|one|two)\b)"
    r"([λμνξαβγθσρϕφψω][A-Za-z0-9_]*|[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+|[A-Za-z]{1,2}(?:\1|[0-9])(?![A-Za-z])|\([^()\n]{2,}[+\-*/=^_])"
)
_FALLBACK_LM_BIGSUM_RE = re.compile(
    r"(?<![A-Za-z])X\s+([ijk])\s+([λμν]|[a-z][ijk0-9]|\((?=[^()\n]{2,}[+\-*/=^_]))"
)
_FALLBACK_LM_BIGPROD_RE = re.compile(
    r"(?<![A-Za-z])Y\s+([ijk])\s+([λμν]|[a-z][ijk0-9]|\((?=[^()\n]{2,}[+\-*/=^_]))"
)
# Only convert Unicode minus U+2212 uppercase operator/λ inverses (A−1, A− 1, P −1AP, λ−1) —
# never ASCII hyphen "-1" (C-1, H-1 NMR, L-1 cache, O(N-1), G-1 phase, T-1 MRI, M-1) or quantity counts ("N−1 个").
_FALLBACK_INV_POW_RE = re.compile(
    r"(?<![A-Za-z0-9{])([A-Zλ])(?:−\s*1|\s+−1)(?![0-9}]|\s*(?:[个项次步条组位页年天]|(?:trials?|steps?|items?|nodes?|elements?)\b))"
)
# Split on Chinese full-width sentence terminators even without trailing space; ASCII .!? still require whitespace.
_FALLBACK_SENT_SPLIT_RE = re.compile(r"(?<=[。！？])\s*|(?<=[.!?])\s+|\n{2,}")


def _sanitize_pdf_excerpt_for_display(text: str) -> str:
    """Clean PDF extraction math artifacts and control/PUA glyphs before fallback rendering."""
    raw = str(text or "")
    if not raw.strip():
        return ""
    repaired, _ = _safe_repair_type1_math_text(raw)
    cleaned = _FALLBACK_GARBLED_GLYPH_RE.sub(" ", repaired)
    cleaned = _FALLBACK_FRAC_NEQ_RE.sub(" ≠ ", cleaned)
    cleaned = _FALLBACK_CM_NEQ_SPACED_RE.sub(r"\1 ≠ \2", cleaned)
    cleaned = _FALLBACK_CM_NEQ_TIGHT_RE.sub(r"\1 ≠ \2", cleaned)
    cleaned = _FALLBACK_CM_SUM_RE.sub(r"∑_\1 \2", cleaned)
    cleaned = _FALLBACK_LM_BIGSUM_RE.sub(r"∑_\1 \2", cleaned)
    cleaned = _FALLBACK_LM_BIGPROD_RE.sub(r"∏_\1 \2", cleaned)
    cleaned = _FALLBACK_INV_POW_RE.sub(r"\1⁻¹", cleaned)
    # Collapse single-line PDF wraps into readable prose while keeping paragraph breaks
    cleaned = re.sub(r"[ \t]*\r?\n[ \t]*", " ", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned


def _excerpt_fingerprint(text: str) -> str:
    return _normalize_for_grounding(text)


def _is_duplicate_excerpt(candidate: str, used_fingerprints: Sequence[str]) -> bool:
    fp = _excerpt_fingerprint(candidate)
    if not fp:
        return True
    for prev in used_fingerprints:
        if not prev:
            continue
        if fp == prev or (len(fp) >= 14 and (fp in prev or prev in fp)):
            return True
        if (
            min(len(fp), len(prev)) >= 14
            and SequenceMatcher(None, fp[:180], prev[:180]).ratio() >= 0.68
        ):
            return True
    return False


def _build_deduplicated_fallback_nodes(
    stage0: Stage0Context,
    *,
    b_title: str,
    b_span: Sequence[int],
    sub_concepts: Sequence[str],
    default_loc: int,
) -> list[dict[str, Any]]:
    """Build sanitized, sentence-bounded, strictly deduplicated fallback nodes for a failed branch."""
    zh = str(stage0.language or "zh").lower().startswith("zh")
    s_loc = max(1, min(stage0.unit_count, int(b_span[0]) if b_span else default_loc))
    e_loc = max(s_loc, min(stage0.unit_count, int(b_span[1]) if len(b_span) > 1 else s_loc))
    candidate_locs = list(range(s_loc, min(e_loc, s_loc + 5) + 1))
    if default_loc not in candidate_locs:
        candidate_locs.insert(0, default_loc)

    # Collect clean candidate sentences across the branch page span
    sentences: list[tuple[int, str]] = []
    seen_pool: list[str] = []
    for loc in candidate_locs:
        raw_page = stage0.unit_texts.get(loc) or stage0.compressed_pages.get(loc) or ""
        if not raw_page.strip():
            continue
        cleaned_page = _sanitize_pdf_excerpt_for_display(raw_page)
        if not cleaned_page:
            continue
        for seg in _FALLBACK_SENT_SPLIT_RE.split(cleaned_page):
            seg = seg.strip()
            if len(seg) < 10:
                continue
            if _is_duplicate_excerpt(seg, seen_pool):
                continue
            seen_pool.append(_excerpt_fingerprint(seg))
            sentences.append((loc, seg))

    # Deduplicate subConcept titles themselves (strip only garbled glyphs; never mangle valid math titles like t^{n-1})
    unique_titles: list[str] = []
    seen_title_fps: set[str] = set()
    for raw_t in sub_concepts or [b_title]:
        stripped_t = re.sub(r"\s+", " ", _FALLBACK_GARBLED_GLYPH_RE.sub(" ", str(raw_t))).strip()
        clean_t = safe_truncate_text(stripped_t, 100) or stripped_t[:100]
        tfp = _excerpt_fingerprint(clean_t)
        if clean_t and tfp and tfp not in seen_title_fps:
            seen_title_fps.add(tfp)
            unique_titles.append(clean_t)
    if not unique_titles:
        unique_titles = [safe_truncate_text(b_title, 100) or b_title[:100]]

    used_fingerprints: list[str] = []
    nodes_out: list[dict[str, Any]] = []
    for sc_title in unique_titles[:6]:
        title_fp = _excerpt_fingerprint(sc_title)
        title_grams = (
            {title_fp[i : i + 2] for i in range(max(1, len(title_fp) - 1))} if title_fp else set()
        )

        best_idx = -1
        best_score = -1.0
        for idx, (loc, sent) in enumerate(sentences):
            if _is_duplicate_excerpt(sent, used_fingerprints):
                continue
            sfp = _excerpt_fingerprint(sent)
            s_grams = {sfp[i : i + 2] for i in range(max(1, len(sfp) - 1))} if sfp else set()
            overlap = (
                (len(title_grams & s_grams) / max(1, len(title_grams))) if title_grams else 0.0
            )
            # Prefer clean complete sentences that match this concept and sit near default_loc
            complete_bonus = 0.25 if sent[-1] in "。！？.!?" else 0.0
            loc_bonus = 0.05 if loc == default_loc else 0.0
            score = overlap + complete_bonus + loc_bonus
            if score > best_score:
                best_score = score
                best_idx = idx

        chosen_loc = default_loc
        excerpt = ""
        if best_idx >= 0:
            chosen_loc, raw_sent = sentences[best_idx]
            excerpt = safe_truncate_text(raw_sent, 180)
            if excerpt and not _is_duplicate_excerpt(excerpt, used_fingerprints):
                used_fingerprints.append(_excerpt_fingerprint(excerpt))
            else:
                excerpt = ""

        if not excerpt:
            excerpt = (
                f"详见 p.{chosen_loc}（待补全「{safe_truncate_text(sc_title, 32)}」）"
                if zh
                else f"See p.{chosen_loc} (pending: {safe_truncate_text(sc_title, 48)})"
            )

        nodes_out.append(
            {
                "title": sc_title,
                "tier": "concept",
                "zoomLevel": "L1",
                "slots": {"features": [excerpt]},
                "sourceAnchors": [
                    {
                        "materialId": stage0.material_id,
                        "locator": chosen_loc,
                        "quote": safe_truncate_text(excerpt, 120) or sc_title,
                        "groundingType": "verbatim_source",
                    }
                ],
            }
        )
    return nodes_out


async def curate_single_branch(
    stage0: Stage0Context,
    *,
    page_id: str,
    root_id: str,
    branch_plan: Mapping[str, Any],
    branch_index: int,
    archetype: str,
    semaphore: asyncio.Semaphore,
    budget: GenerationBudget | None = None,
    llm_stream: Callable[..., Any] | None = None,
    llm_complete: Callable[..., Awaitable[str]] | None = None,
    on_streaming_node: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    store: ReadingStore | None = None,
    cancel_event: asyncio.Event | None = None,
    branch_timeout_seconds: float | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    """Curate one L1 branch with bounded concurrency, <=4800 input chars, and 4-level parser."""
    b_title = str(branch_plan.get("title") or f"分支 {branch_index + 1}")
    b_span = branch_plan.get("pageSpan") or [1, stage0.unit_count]
    default_loc = max(1, min(stage0.unit_count, int(b_span[0])))
    sub_concepts = [str(s) for s in (branch_plan.get("subConcepts") or []) if str(s).strip()]

    pillar_id = make_node_id(page_id, "pillar", root_id, b_title, default_loc)
    safe_b_title = safe_truncate_text(b_title, 140) or b_title[:140]
    pillar_node: dict[str, Any] = {
        "id": pillar_id,
        "parentId": root_id,
        "orderIndex": branch_index,
        "tier": "pillar",
        "zoomLevel": "L1",
        "title": safe_b_title,
        "sourceAnchors": [
            {
                "materialId": stage0.material_id,
                "locator": default_loc,
                "quote": safe_truncate_text(b_title, 160) or b_title[:160],
                "groundingType": "verbatim_source",
            }
        ],
    }

    budget = budget or GenerationBudget()
    if budget.halted or budget.calls >= budget.max_calls or budget.is_overall_expired():
        budget.halted = True
        if not budget.exhausted:
            budget.exhausted += 1
        fallback_nodes = _build_deduplicated_fallback_nodes(
            stage0,
            b_title=b_title,
            b_span=b_span,
            sub_concepts=sub_concepts,
            default_loc=default_loc,
        )
        normalized_children: list[dict[str, Any]] = []
        edges_out: list[dict[str, Any]] = []
        for idx, raw_n in enumerate(fallback_nodes[:6]):
            norm = _normalize_sheet_node(
                raw_n,
                page_slug=page_id,
                default_parent_id=pillar_id,
                material_id=stage0.material_id,
                default_locator=default_loc,
                order_index=idx,
                unit_count=stage0.unit_count,
                archetype=archetype,
                source_sizes=stage0.source_sizes,
            )
            normalized_children.append(norm)
            edges_out.append(
                {
                    "id": f"e_{pillar_id}_{norm['id']}"[:64],
                    "source": norm["parentId"] or pillar_id,
                    "target": norm["id"],
                    "kind": "brace_child",
                }
            )
        return (
            pillar_node,
            normalized_children,
            edges_out,
            {"prompt_chars": 0, "completion_chars": 0, "empty": 1, "model_nodes": 0, "failed": 1},
        )

    if store is not None:
        context_text = await asyncio.to_thread(
            _build_branch_context, stage0, b_span, 4800, store=store
        )
    else:
        context_text = _build_branch_context(stage0, b_span, max_chars=4800)
    prompt = (
        f"Page Archetype: {archetype}\n"
        f"Branch: {b_title} (p.{b_span[0]}..p.{b_span[1]})\n"
        f"Planned subConcepts: {json.dumps(sub_concepts, ensure_ascii=False)}\n"
        f"Language: {stage0.language}\n\n"
        f"Source Excerpts:\n{context_text}\n\n"
        'Return compact JSON: {"nodes": [...], "edges": [...]}'
    )[:5200]

    harvester = IncrementalNodeHarvester()
    harvested_raw: list[dict[str, Any]] = []
    full_buffer: list[str] = []
    token_stats = {"prompt_chars": len(prompt), "completion_chars": 0}

    failed = False
    branch_timeout = (
        BRANCH_STAGE_TIMEOUT_SECONDS
        if branch_timeout_seconds is None
        else float(branch_timeout_seconds)
    )
    async with semaphore:
        if cancel_event is not None and cancel_event.is_set():
            raise asyncio.CancelledError()
        from deeptutor.services.llm.types import StreamOutcome

        stream_outcome = StreamOutcome()
        capped_by_overall = False
        try:
            branch_deadline, capped_by_overall = budget.stage_deadline(branch_timeout)
            async with asyncio.timeout_at(branch_deadline):
                async for chunk in _stream_branch_llm(
                    prompt,
                    _branch_curator_system_prompt(b_title, archetype=archetype),
                    llm_stream=llm_stream,
                    llm_complete=llm_complete,
                    max_tokens=12288,
                    outcome=stream_outcome,
                ):
                    if cancel_event is not None and cancel_event.is_set():
                        raise asyncio.CancelledError()
                    full_buffer.append(chunk)
                    token_stats["completion_chars"] += len(chunk)
                    newly = harvester.feed(chunk)
                    for raw_n in newly:
                        harvested_raw.append(raw_n)
                        if on_streaming_node is not None:
                            norm = _normalize_sheet_node(
                                raw_n,
                                page_slug=page_id,
                                default_parent_id=pillar_id,
                                material_id=stage0.material_id,
                                default_locator=default_loc,
                                order_index=len(harvested_raw) - 1,
                                unit_count=stage0.unit_count,
                                archetype=archetype,
                                source_sizes=stage0.source_sizes,
                            )
                            await on_streaming_node(norm)
        except asyncio.CancelledError:
            raise
        except TimeoutError as exc:
            failed = True
            if (
                capped_by_overall
                or budget.halted
                or budget.is_overall_expired()
                or budget.calls >= budget.max_calls
            ):
                budget.failed(exc)
            else:
                budget.record_stage_timeout(halt_on_limit=True)
            logger.warning("Branch '%s' timed out (%s)", b_title, type(exc).__name__)
        except Exception as exc:  # noqa: BLE001
            failed = True
            budget.failed(exc)
            logger.warning("Branch provider unavailable (%s)", type(exc).__name__)

        raw_joined = "".join(full_buffer)
        l3_nodes, l3_edges = parse_branch_response_level3(
            raw_joined, already_harvested=harvested_raw
        )

        # Single focused recovery retry when a reasoning model exhausted its output ceiling
        # inside <think> leaving 0 JSON nodes (never downgrades reasoning effort).
        reasoning_exhausted = (
            not l3_nodes
            and not failed
            and not budget.halted
            and budget.calls < budget.max_calls
            and budget.remaining_seconds() > 25.0
            and (
                stream_outcome.finish_reason == "length"
                or ("<think>" in raw_joined and not level1_clean_json_text(raw_joined).strip())
            )
        )
        if reasoning_exhausted:
            logger.warning(
                "Branch '%s' hit output ceiling inside reasoning (finish_reason=%s); retrying once with focused excerpt",
                b_title,
                stream_outcome.finish_reason,
            )
            retry_prompt = (
                f"Page Archetype: {archetype}\n"
                f"Branch: {b_title} (p.{b_span[0]}..p.{b_span[1]})\n"
                f"Planned subConcepts: {json.dumps(sub_concepts[:4], ensure_ascii=False)}\n"
                f"Language: {stage0.language}\n\n"
                f"Source Excerpts (focused):\n{context_text[:2800]}\n\n"
                'Return compact JSON with 2~4 core nodes directly: {"nodes": [...], "edges": [...]}'
            )
            retry_buf: list[str] = []
            retry_harvester = IncrementalNodeHarvester()
            retry_harvested: list[dict[str, Any]] = []
            try:
                retry_deadline, retry_capped = budget.stage_deadline(branch_timeout)
                async with asyncio.timeout_at(retry_deadline):
                    async for chunk in _stream_branch_llm(
                        retry_prompt,
                        _branch_curator_system_prompt(b_title, archetype=archetype),
                        llm_stream=llm_stream,
                        llm_complete=llm_complete,
                        max_tokens=12288,
                    ):
                        if cancel_event is not None and cancel_event.is_set():
                            raise asyncio.CancelledError()
                        retry_buf.append(chunk)
                        token_stats["completion_chars"] += len(chunk)
                        for raw_n in retry_harvester.feed(chunk):
                            retry_harvested.append(raw_n)
                            if on_streaming_node is not None:
                                norm = _normalize_sheet_node(
                                    raw_n,
                                    page_slug=page_id,
                                    default_parent_id=pillar_id,
                                    material_id=stage0.material_id,
                                    default_locator=default_loc,
                                    order_index=len(retry_harvested) - 1,
                                    unit_count=stage0.unit_count,
                                    archetype=archetype,
                                    source_sizes=stage0.source_sizes,
                                )
                                await on_streaming_node(norm)
                l3_nodes, l3_edges = parse_branch_response_level3(
                    "".join(retry_buf), already_harvested=retry_harvested
                )
            except asyncio.CancelledError:
                raise
            except TimeoutError as exc:
                failed = True
                if (
                    retry_capped
                    or budget.halted
                    or budget.is_overall_expired()
                    or budget.calls >= budget.max_calls
                ):
                    budget.failed(exc)
                else:
                    budget.record_stage_timeout(halt_on_limit=True)
            except Exception as exc:  # noqa: BLE001
                failed = True
                budget.failed(exc)

        if l3_nodes:
            budget.record_success()

        # Level 4: Missing subConcept single micro-retry (max_tokens=700).
        # Trigger only on severe under-extraction (fewer than 2 nodes returned despite >=2
        # planned subConcepts) so branches that already delivered 2-5 rich nodes don't burn
        # an extra reasoning roundtrip solely over reworded Chinese titles.
        if (
            sub_concepts
            and l3_nodes
            and len(l3_nodes) < min(2, len(sub_concepts))
            and not failed
            and budget.stage_timeouts == 0
            and len(stage0.target_locators) <= 80
            and budget.remaining_seconds() > 4.0
        ):
            present_titles = " ".join(str(n.get("title") or "").lower() for n in l3_nodes)
            missing = [
                sc
                for sc in sub_concepts
                if sc.lower() not in present_titles
                and not any(
                    SequenceMatcher(None, sc.lower(), str(n.get("title") or "").lower()).ratio()
                    >= 0.96
                    for n in l3_nodes
                )
            ]
            if missing and (llm_complete is not None or llm_stream is None):
                from deeptutor.services.llm import complete as default_complete

                completer = llm_complete or default_complete
                for miss_title in missing[:1]:
                    micro_prompt = (
                        f"为分支「{b_title}」补全缺失的子概念「{miss_title}」，"
                        f"仅返回 1 个完整 SheetNode JSON 对象（含 title, slots, formulas, redline, sourceAnchors）。\n"
                        f"参考原文：\n{context_text[:2000]}"
                    )
                    micro_capped = False
                    try:
                        micro_deadline, micro_capped = budget.stage_deadline(
                            MICRO_RETRY_TIMEOUT_SECONDS
                        )
                        micro_raw = await _await_with_cancel(
                            completer(
                                micro_prompt,
                                system_prompt=_branch_curator_system_prompt(
                                    b_title, archetype=archetype
                                ),
                                max_tokens=700,
                                temperature=0.2,
                                max_retries=0,
                            ),
                            deadline=micro_deadline,
                            cancel_event=cancel_event,
                        )
                        token_stats["completion_chars"] += len(str(micro_raw or ""))
                        micro_clean = level1_clean_json_text(str(micro_raw or ""))
                        micro_parsed = _closed_json(micro_clean)
                        if isinstance(micro_parsed, dict):
                            cand_list = (
                                micro_parsed["nodes"]
                                if isinstance(micro_parsed.get("nodes"), list)
                                else ([micro_parsed] if micro_parsed.get("title") else [])
                            )
                            for c in cand_list:
                                if (
                                    _valid_model_node(c)
                                    and c["title"] == miss_title
                                    and not any(n["id"] == c["id"] for n in l3_nodes)
                                ):
                                    l3_nodes.append(c)
                                    break
                    except asyncio.CancelledError:
                        raise
                    except TimeoutError as exc:
                        if (
                            micro_capped
                            or budget.halted
                            or budget.is_overall_expired()
                            or budget.calls >= budget.max_calls
                        ):
                            budget.failed(exc)
                        else:
                            # Optional micro-retry timeout must not poison a completed branch into status="partial"
                            budget.record_stage_timeout(halt_on_limit=False, count_as_failure=False)
                    except Exception as exc:  # noqa: BLE001
                        status_code = getattr(exc, "status_code", None)
                        if status_code in {400, 401, 402, 403, 429} or re.search(
                            r"\b(400|401|402|403|429)\b|quota", str(exc), re.I
                        ):
                            budget.failed(exc)
                        else:
                            logger.warning(
                                "Optional micro-retry skipped for '%s' (%s)",
                                miss_title,
                                type(exc).__name__,
                            )

    token_stats["empty"] = int(not l3_nodes)
    token_stats["model_nodes"] = len(l3_nodes)
    token_stats["failed"] = int(failed)
    # Fallback synthesis if LLM returned nothing usable (e.g. offline/mock error)
    if not l3_nodes:
        l3_nodes = _build_deduplicated_fallback_nodes(
            stage0,
            b_title=b_title,
            b_span=b_span,
            sub_concepts=sub_concepts,
            default_loc=default_loc,
        )

    # Normalize nodes & build deterministic IDs + remap parentId / edges
    id_remap: dict[str, str] = {}
    normalized_children: list[dict[str, Any]] = []
    for idx, raw_n in enumerate(l3_nodes):
        raw_id = str(raw_n.get("id") or "").strip()
        norm_n = _normalize_sheet_node(
            raw_n,
            page_slug=page_id,
            default_parent_id=pillar_id,
            material_id=stage0.material_id,
            default_locator=default_loc,
            order_index=idx,
            unit_count=stage0.unit_count,
            archetype=archetype,
            source_sizes=stage0.source_sizes,
        )
        if raw_id:
            id_remap[raw_id] = norm_n["id"]
        normalized_children.append(norm_n)

    valid_ids = {pillar_id} | {n["id"] for n in normalized_children}
    for n in normalized_children:
        pid = n.get("parentId")
        if pid in id_remap and id_remap[pid] != n["id"]:
            n["parentId"] = id_remap[pid]
        elif pid not in valid_ids:
            n["parentId"] = pillar_id

    # Resolve semantic LLM edges FIRST so they take precedence over synthetic brace_child edges
    edges_out: list[dict[str, Any]] = []
    covered_pairs: set[tuple[str, str]] = set()
    for e_idx, re_edge in enumerate(l3_edges):
        src = id_remap.get(str(re_edge.get("source") or ""), str(re_edge.get("source") or ""))
        tgt = id_remap.get(str(re_edge.get("target") or ""), str(re_edge.get("target") or ""))
        kind = str(re_edge.get("kind") or "brace_child").strip()
        if src in valid_ids and tgt in valid_ids and src != tgt and kind in VALID_EDGE_KINDS:
            if (src, tgt) not in covered_pairs:
                edge_obj: dict[str, Any] = {
                    "id": f"e_b_{branch_index}_{e_idx}_{src[:8]}"[:64],
                    "source": src,
                    "target": tgt,
                    "kind": kind,
                }
                if re_edge.get("conditionLabel"):
                    cond_lbl = safe_truncate_text(str(re_edge["conditionLabel"]), 120)
                    if cond_lbl:
                        edge_obj["conditionLabel"] = cond_lbl
                if re_edge.get("conditionLatex"):
                    edge_obj["conditionLatex"] = str(re_edge["conditionLatex"])[:180]
                if "bidirectional" in re_edge:
                    edge_obj["bidirectional"] = bool(re_edge["bidirectional"])
                if "clozeable" in re_edge:
                    edge_obj["clozeable"] = bool(re_edge["clozeable"])
                edges_out.append(edge_obj)
                covered_pairs.add((src, tgt))

    for n in normalized_children:
        pair = (n["parentId"], n["id"])
        if pair not in covered_pairs:
            edges_out.append(
                {
                    "id": f"e_{pillar_id}_{n['id']}"[:64],
                    "source": n["parentId"],
                    "target": n["id"],
                    "kind": "brace_child",
                }
            )
            covered_pairs.add(pair)

    return pillar_node, normalized_children, edges_out, token_stats


# ---------------------------------------------------------------------------
# Stage 3: Four Hard Gates
# ---------------------------------------------------------------------------


def micro_fix_latex(expr: str) -> tuple[str, bool]:
    """Deterministic whitelist repairs for KaTeX expressions."""
    raw = str(expr or "").strip()
    if not raw:
        return "", False

    fixed = raw
    # Strip accidental outer math delimiters
    if fixed.startswith("$$") and fixed.endswith("$$") and len(fixed) > 4:
        fixed = fixed[2:-2].strip()
    elif fixed.startswith("$") and fixed.endswith("$") and len(fixed) > 2:
        fixed = fixed[1:-1].strip()
    elif fixed.startswith(r"\[") and fixed.endswith(r"\]") and len(fixed) > 4:
        fixed = fixed[2:-2].strip()
    elif fixed.startswith(r"\(") and fixed.endswith(r"\)") and len(fixed) > 4:
        fixed = fixed[2:-2].strip()

    # Whitelist macro normalization
    fixed = re.sub(r"\\tg(?![A-Za-z])", r"\\tan", fixed)
    fixed = re.sub(r"\\ctg(?![A-Za-z])", r"\\cot", fixed)
    fixed = re.sub(r"\\arctg(?![A-Za-z])", r"\\arctan", fixed)
    fixed = re.sub(r"\\sh(?![A-Za-z])", r"\\sinh", fixed)
    fixed = re.sub(r"\\ch(?![A-Za-z])", r"\\cosh", fixed)

    for src, dst in _UNICODE_MATH_REPLACEMENTS:
        if src in fixed:
            fixed = fixed.replace(src, dst)

    fixed = re.sub(r"[ \t]{2,}", " ", fixed).strip()
    return fixed, (fixed != raw)


def _has_balanced_braces(expr: str) -> bool:
    depth = 0
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def _has_valid_frac_args(expr: str) -> bool:
    """Verify every \\frac / \\dfrac / \\tfrac has two balanced {...} arguments (or 2 single-char tokens)."""
    i = 0
    n = len(expr)
    for m in re.finditer(r"\\(?:d|t)?frac(?![A-Za-z])", expr):
        pos = m.end()
        for _arg in range(2):
            while pos < n and expr[pos].isspace():
                pos += 1
            if pos >= n:
                return False
            if expr[pos] == "{":
                depth = 0
                while pos < n:
                    if expr[pos] == "\\":
                        pos += 2
                        continue
                    if expr[pos] == "{":
                        depth += 1
                    elif expr[pos] == "}":
                        depth -= 1
                        if depth == 0:
                            pos += 1
                            break
                    pos += 1
                else:
                    return False
                if depth != 0:
                    return False
            else:
                # Single token like \frac12
                pos += 1
    return True


def _structural_katex_check(expr: str) -> bool:
    if not expr or not expr.strip():
        return False
    if _has_unclosed_latex_env(expr):
        return False
    if not _has_balanced_braces(expr):
        return False
    if not _has_valid_frac_args(expr):
        return False
    return True


def validate_katex_batch(expressions: Sequence[str]) -> list[bool] | None:
    """Validate expressions via Node + web/node_modules/katex (with mhchem + academic macros) if available."""
    if not expressions or not _KATEX_DIR.is_dir():
        return None
    script = (
        "const fs = require('fs');\n"
        "const katex = require(process.argv[1]);\n"
        "if (process.argv[2] && fs.existsSync(process.argv[2])) {\n"
        "  require(process.argv[2]);\n"
        "}\n"
        "let baseMacros = {};\n"
        "if (process.argv[3] && fs.existsSync(process.argv[3])) {\n"
        "  try {\n"
        "    const spec = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));\n"
        "    if (spec && spec.katex_macros && typeof spec.katex_macros === 'object') {\n"
        "      baseMacros = spec.katex_macros;\n"
        "    }\n"
        "  } catch (_) {}\n"
        "}\n"
        "const input = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
        "const out = input.map(expr => {\n"
        "  try {\n"
        "    katex.renderToString(String(expr), {\n"
        "      throwOnError: true,\n"
        "      strict: 'ignore',\n"
        "      macros: { ...baseMacros },\n"
        "    });\n"
        "    return true;\n"
        "  } catch (e) {\n"
        "    return false;\n"
        "  }\n"
        "});\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    try:
        proc = subprocess.run(
            [
                "node",
                "-e",
                script,
                str(_KATEX_DIR),
                str(_KATEX_MHCHEM_PATH),
                str(_LATEX_SPEC_PATH),
            ],
            input=json.dumps(list(expressions), ensure_ascii=False),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, list) and len(parsed) == len(expressions):
                return [bool(v) for v in parsed]
    except Exception as exc:  # noqa: BLE001
        logger.debug("Node KaTeX validator unavailable, falling back to structural check: %s", exc)
    return None


def apply_gate1_katex(deck: dict[str, Any], *, use_node_katex: bool = True) -> dict[str, Any]:
    """Stage 3 Gate 1: KaTeX syntax check & deterministic micro-fix across all math fields."""
    auto_fixed_count = 0
    expr_refs: list[tuple[str, str, Callable[[bool], None]]] = []

    def _fix_inline_text(text: str) -> str:
        nonlocal auto_fixed_count
        if "$" not in text:
            return text
        spans, unclosed = _find_math_spans(text)
        if unclosed is not None:
            # Strip ONLY the genuine stray unclosed math delimiter (never currency like "$15").
            delim_len = 2 if text[unclosed : unclosed + 2] == "$$" else 1
            text = text[:unclosed] + text[unclosed + delim_len :]
            auto_fixed_count += 1
            spans, _ = _find_math_spans(text)
        if not spans:
            return text

        out_parts: list[str] = []
        cursor = 0
        for s, e in spans:
            out_parts.append(text[cursor:s])
            seg = text[s:e]
            delim = "$$" if seg.startswith("$$") and seg.endswith("$$") and len(seg) >= 4 else "$"
            dlen = len(delim)
            inner_raw = seg[dlen:-dlen]
            inner_fixed, changed = micro_fix_latex(inner_raw)
            if changed:
                auto_fixed_count += 1
            out_parts.append(f"{delim}{inner_fixed}{delim}")
            cursor = e
        out_parts.append(text[cursor:])
        return "".join(out_parts)

    for page in deck.get("pages") or []:
        for node in page.get("nodes") or []:
            cb = node.get("conditionBadge")
            if isinstance(cb, dict) and cb.get("latex"):
                fixed, changed = micro_fix_latex(cb["latex"])
                if changed:
                    cb["latex"] = fixed
                    auto_fixed_count += 1

            rl = node.get("redline")
            if isinstance(rl, dict):
                if rl.get("text"):
                    rl["text"] = _fix_inline_text(rl["text"])
                if rl.get("latex"):
                    fixed, changed = micro_fix_latex(rl["latex"])
                    if changed:
                        rl["latex"] = fixed
                        auto_fixed_count += 1

            ex = node.get("microExample")
            if isinstance(ex, dict) and ex.get("keyResultLatex"):
                fixed, changed = micro_fix_latex(ex["keyResultLatex"])
                if changed:
                    ex["keyResultLatex"] = fixed
                    auto_fixed_count += 1

            slots = node.get("slots")
            if isinstance(slots, dict):
                for skey in ("features", "laws", "corollaries", "specialCases", "applications"):
                    if isinstance(slots.get(skey), list):
                        slots[skey] = [_fix_inline_text(str(item)) for item in slots[skey]]

            for f in node.get("formulas") or []:
                if not isinstance(f, dict):
                    continue
                fixed, changed = micro_fix_latex(str(f.get("latex") or ""))
                if changed:
                    auto_fixed_count += 1
                f["latex"] = fixed or "x"
                if f.get("clozeMaskLatex"):
                    mf, mchanged = micro_fix_latex(str(f["clozeMaskLatex"]))
                    if mchanged:
                        auto_fixed_count += 1
                    f["clozeMaskLatex"] = mf

                def _setter(ok: bool, item: dict[str, Any] = f) -> None:
                    item["katexVerified"] = bool(ok)

                expr_refs.append((str(f.get("id") or "f"), f["latex"], _setter))

        for edge in page.get("edges") or []:
            if isinstance(edge, dict) and edge.get("conditionLatex"):
                fixed, changed = micro_fix_latex(edge["conditionLatex"])
                if changed:
                    edge["conditionLatex"] = fixed
                    auto_fixed_count += 1

        cm = page.get("contrastMatrix")
        if isinstance(cm, dict):
            for grp in cm.get("groups") or []:
                for row in grp.get("rows") or []:
                    cells = row.get("cells")
                    if isinstance(cells, dict):
                        for ck, cv in list(cells.items()):
                            cells[ck] = _fix_inline_text(str(cv))

        fm = page.get("footerModule")
        if isinstance(fm, dict):
            for item in fm.get("items") or []:
                if isinstance(item, dict) and item.get("text"):
                    item["text"] = _fix_inline_text(str(item["text"]))

    expressions = [e for _, e, _ in expr_refs]
    node_results = validate_katex_batch(expressions) if (use_node_katex and expressions) else None

    passed = 0
    failed_ids: list[str] = []
    for idx, (fid, expr, setter) in enumerate(expr_refs):
        struct_ok = _structural_katex_check(expr)
        node_ok = True if node_results is None else bool(node_results[idx])
        ok = struct_ok and node_ok
        setter(ok)
        if ok:
            passed += 1
        else:
            failed_ids.append(fid)

    return {
        "totalFormulas": len(expr_refs),
        "katexPassed": passed,
        "katexAutoFixed": auto_fixed_count,
        "katexFailedIds": failed_ids,
    }


def _normalize_for_grounding(text: str) -> str:
    return _NORM_STRIP_RE.sub("", str(text or "")).lower()


def compute_quote_match_score(quote: str, page_text: str) -> float:
    """Compute normalized substring / SequenceMatcher + bigram coverage score in [0.0, 1.0]."""
    nq = _normalize_for_grounding(quote)
    np = _normalize_for_grounding(page_text)
    if not nq or not np:
        return 0.0
    if nq in np:
        return 1.0

    # Sliding window SequenceMatcher across page text
    q_len = len(nq)
    best_seq = 0.0
    if len(np) <= q_len * 2:
        best_seq = SequenceMatcher(None, nq, np).ratio()
    else:
        step = max(4, q_len // 3)
        win = min(len(np), max(q_len + 12, int(q_len * 1.4)))
        for i in range(0, max(1, len(np) - win + 1), step):
            r = SequenceMatcher(None, nq, np[i : i + win]).ratio()
            if r > best_seq:
                best_seq = r
                if best_seq >= 0.85:
                    break

    # 2-gram / token coverage
    q_grams = {nq[i : i + 2] for i in range(max(1, len(nq) - 1))}
    p_grams = {np[i : i + 2] for i in range(max(1, len(np) - 1))}
    gram_cov = (len(q_grams & p_grams) / max(1, len(q_grams))) if q_grams else 0.0

    return round(max(best_seq, 0.9 * gram_cov), 4)


_SYMPY_CLAUSE_SPLIT_RE = re.compile(r"(?:⇒|=>|→|\\Rightarrow|\\implies|[;；\n])")
_SYMPY_BARE_IDENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_SYMPY_NUM_LITERAL_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


def _collect_micro_example_clauses(ex: Mapping[str, Any]) -> list[str]:
    from deeptutor.reading.sheet_sympy_check import _split_top_level_commas

    texts: list[str] = []
    if ex.get("stem"):
        texts.append(str(ex["stem"]))
    for step in ex.get("solutionSteps") or ():
        if step:
            texts.append(str(step))
    if ex.get("keyResultLatex"):
        texts.append(str(ex["keyResultLatex"]))

    clauses: list[str] = []
    for text in texts:
        cleaned = re.sub(r"\\[,;:! ]", " ", text).replace(r"\approx", "≈")
        for raw_clause in _SYMPY_CLAUSE_SPLIT_RE.split(cleaned):
            for sub in _split_top_level_commas(raw_clause):
                s = sub.strip()
                if s:
                    clauses.append(s)
    return clauses


def _detect_reassigned_state_vars(clauses: Sequence[str]) -> set[str]:
    """Detect variables reassigned across before/after states (Econ P=10->12, Phys v=0->20, Chem c=1->0.6, CS i=0, i=i+1)."""
    from deeptutor.reading.sheet_sympy_check import (
        _INEQUALITY_RE,
        _strip_clause_prose,
        normalize_latex_to_python_math,
    )

    numeric_vals: dict[str, set[str]] = {}
    self_updates: set[str] = set()
    for sub in clauses:
        clause = _strip_clause_prose(sub)
        if not clause or _INEQUALITY_RE.search(clause):
            continue
        parts = re.split(r"([=≈])", clause.replace("==", "="))
        if len(parts) < 3:
            continue
        raw = parts[::2]
        values = [normalize_latex_to_python_math(v) for v in raw]
        if not all(values):
            continue
        lhs = values[0]
        if not _SYMPY_BARE_IDENT_RE.fullmatch(lhs) or lhs == "pi":
            continue
        rhs_tail = values[-1]
        if _SYMPY_NUM_LITERAL_RE.fullmatch(rhs_tail):
            numeric_vals.setdefault(lhs, set()).add(str(float(rhs_tail)))
        elif len(values) == 2 and re.search(rf"\b{re.escape(lhs)}\b", values[1]):
            self_updates.add(lhs)

    reassigned = {var for var, vals in numeric_vals.items() if len(vals) >= 2}
    reassigned.update(var for var in self_updates if var in numeric_vals)
    return reassigned


def check_deck_sympy_safe(deck: dict[str, Any]) -> dict[str, Any]:
    """Run ``check_deck_sympy`` while preventing cross-step state-variable reassignment false positives.

    When a flagged ``microExample`` legitimately updates a state variable across steps
    (e.g., Economics ``P = 10 -> P = 12``, Chemistry ``c = 1.0 -> c = 0.6``,
    Physics ``v = 0 -> v = 20``, Medicine ``SBP = 160 -> SBP = 130``, CS ``i = 0, i = i + 1``),
    each clause is re-verified independently so stale bindings never fabricate contradictions
    while genuine arithmetic/algebraic errors in any step remain ``"flagged"``.
    """
    from deeptutor.reading.sheet_sympy_check import (
        check_deck_sympy,
        extract_equations_from_text,
        run_sympy_batch,
    )

    summary = check_deck_sympy(deck)
    flagged_ids = list(summary.get("sympyFlaggedIds") or [])
    if not flagged_ids:
        return summary

    flagged_set = set(flagged_ids)
    candidates: list[tuple[str, dict[str, Any], list[tuple[str, str]]]] = []
    flat_pairs: list[tuple[str, str]] = []
    pair_slices: list[tuple[int, int]] = []

    for page in deck.get("pages") or []:
        if not isinstance(page, dict):
            continue
        for node in page.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            nid = str(node.get("id") or "")
            ex = node.get("microExample")
            if not isinstance(ex, dict) or ex.get("sympyVerified") != "flagged":
                continue
            if nid and nid not in flagged_set:
                continue
            clauses = _collect_micro_example_clauses(ex)
            reassigned_vars = _detect_reassigned_state_vars(clauses)
            if not reassigned_vars:
                continue
            recheck_pairs: list[tuple[str, str]] = []
            seen: set[tuple[str, str]] = set()
            for cl in clauses:
                for lhs, rhs in extract_equations_from_text(cl):
                    rhs_clean = rhs.removeprefix("≈")
                    if lhs in reassigned_vars and re.search(rf"\b{re.escape(lhs)}\b", rhs_clean):
                        # Imperative state update like `i = i + 1` in CS loops
                        continue
                    pair = (lhs, rhs)
                    if pair not in seen:
                        seen.add(pair)
                        recheck_pairs.append(pair)
            start = len(flat_pairs)
            flat_pairs.extend(recheck_pairs)
            end = len(flat_pairs)
            candidates.append((nid, ex, recheck_pairs))
            pair_slices.append((start, end))

    if not candidates:
        return summary

    pair_statuses = run_sympy_batch(flat_pairs) if flat_pairs else []
    checked_count = int(summary.get("sympyCheckedCount") or 0)

    for (nid, ex, _pairs), (start, end) in zip(candidates, pair_slices):
        slice_st = pair_statuses[start:end]
        if "flagged" in slice_st:
            # Real arithmetic/algebraic error inside an individual step — keep flagged!
            continue
        if nid in flagged_ids:
            flagged_ids.remove(nid)
        if "verified" in slice_st:
            ex["sympyVerified"] = "verified"
            # checked_count already counted this node when it was flagged
        elif "skipped" in slice_st:
            ex["sympyVerified"] = "skipped"
            checked_count = max(0, checked_count - 1)
        else:
            ex["sympyVerified"] = "not_applicable"
            checked_count = max(0, checked_count - 1)

    vsum = deck.get("verificationSummary")
    if isinstance(vsum, dict):
        vsum["sympyCheckedCount"] = checked_count
        vsum["sympyFlaggedIds"] = flagged_ids

    return {
        "sympyCheckedCount": checked_count,
        "sympyFlaggedIds": flagged_ids,
    }


def apply_gate2_provenance(
    deck: dict[str, Any],
    stage0: Stage0Context,
    store: ReadingStore,
) -> dict[str, int]:
    """Stage 3 Gate 2: Provenance Grounding with +-1 adjacent check and ai_synthesis downgrade."""
    verbatim_count = 0
    downgraded_count = 0

    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading.sheet_multisource import _fetch_sqlite_mistakes, _scoped_annotations
    from deeptutor.services.path_service import get_path_service

    allowed = {stage0.material_id}
    notes = set()
    for item in [*stage0.extra_sources, *deck.get("sources", [])]:
        source = str(item.get("materialId") or item.get("material_id") or "").removeprefix(
            "mistakes:"
        )
        if source:
            allowed.add(source)
            if item.get("role") == "notes":
                notes.add(source)
    for mid in allowed:
        assert_learning_material(mid)

    unit_count_cache = {stage0.material_id: stage0.unit_count}
    pdf_paths = {stage0.material_id: stage0.raw_path if stage0.is_pdf else None}
    private_notes: dict[str, set[tuple[int, str]]] = {}
    mistakes: set[tuple[int, str, int, str]] | None = None

    def _source_unit_count(mid: str) -> int:
        if mid not in allowed:
            return 0
        if mid not in unit_count_cache:
            try:
                unit_count_cache[mid] = int(store.manifest(mid).unit_count)
            except Exception:
                return 0
        return unit_count_cache[mid]

    def _verified_private_anchor(kind: str, mid: str, loc: int, quote: str, node: dict) -> bool:
        nonlocal mistakes
        if not quote:
            return False
        if kind == "user_note":
            if mid not in private_notes:
                private_notes[mid] = {
                    (a.locator, (str(a.note or "").strip() or str(a.quote or "").strip())[:160])
                    for a in _scoped_annotations(store, mid)
                }
            return (loc, quote) in private_notes[mid] or (
                mid in notes and quote in _unit_text(mid, loc)
            )
        if mistakes is None:
            rows = _fetch_sqlite_mistakes(get_path_service().get_chat_history_db(), sorted(allowed))
            mistakes = {
                (
                    e["entry_id"],
                    e["material_id"],
                    e["locator"],
                    (e["question"] or e["section_title"] or "错题记录")[:160],
                )
                for e in rows
            }
        ids = [
            *(node.get("pinnedMistakeIds") or []),
            (node.get("microExample") or {}).get("fromMistakeEntryId"),
        ]
        return any(type(eid) is int and (eid, mid, loc, quote) in mistakes for eid in ids)

    def _unit_text(mid: str, loc: int) -> str:
        if mid == stage0.material_id:
            if loc in stage0.unit_texts:
                return stage0.unit_texts[loc]
            txt, _ = ensure_stage0_page(stage0, store, loc)
            return txt
        try:
            return store.unit_text(mid, loc)
        except Exception:
            return ""

    bbox_started = time.perf_counter()

    for page in deck.get("pages") or []:
        for node in page.get("nodes") or []:
            for anchor in node.get("sourceAnchors") or []:
                if not isinstance(anchor, dict):
                    continue
                gtype = str(anchor.get("groundingType") or "verbatim_source")
                if gtype == "ai_synthesis":
                    anchor["locator"] = None
                    anchor.pop("bboxNorm", None)
                    continue

                anchor_mid = str(anchor.get("materialId") or stage0.material_id)
                source_unit_count = _source_unit_count(anchor_mid)
                loc = anchor.get("locator")
                valid = type(loc) is int and 1 <= loc <= source_unit_count
                if valid and gtype in {"user_note", "mistake_record"}:
                    if _verified_private_anchor(
                        gtype, anchor_mid, loc, str(anchor.get("quote") or "").strip(), node
                    ):
                        continue
                    valid = False
                if not valid:
                    if anchor_mid not in allowed:
                        anchor["materialId"] = stage0.material_id
                    anchor["groundingType"] = "ai_synthesis"
                    anchor["locator"] = None
                    anchor.pop("bboxNorm", None)
                    anchor["matchScore"] = 0.0
                    downgraded_count += 1
                    continue

                quote = str(anchor.get("quote") or "").strip()
                if not quote:
                    # Fallback to node title if quote omitted
                    quote = str(node.get("title") or "").strip()

                page_txt = _unit_text(anchor_mid, loc)
                score = compute_quote_match_score(quote, page_txt)
                chosen_loc = loc

                if score < 0.55:
                    for adj in (loc - 1, loc + 1):
                        if 1 <= adj <= source_unit_count:
                            adj_txt = _unit_text(anchor_mid, adj)
                            adj_score = compute_quote_match_score(quote, adj_txt)
                            if adj_score >= 0.55:
                                chosen_loc = adj
                                score = adj_score
                                break

                if score >= 0.55:
                    anchor["groundingType"] = "verbatim_source"
                    anchor["locator"] = chosen_loc
                    anchor["matchScore"] = round(score, 3)
                    verbatim_count += 1
                    anchor.pop("bboxNorm", None)
                    if (
                        quote
                        and (time.perf_counter() - bbox_started) < BBOX_GROUNDING_BUDGET_SECONDS
                    ):
                        try:
                            if anchor_mid not in pdf_paths:
                                raw = store.render_path(anchor_mid)
                                pdf_paths[anchor_mid] = (
                                    raw if raw and raw.suffix.lower() == ".pdf" else None
                                )
                            path = pdf_paths[anchor_mid]
                            if path is not None:
                                from deeptutor.services.pdf_backend.pdfium_engine import (
                                    resolve_quote_bbox_norm,
                                )

                                bbox = resolve_quote_bbox_norm(path, chosen_loc, quote)
                                if bbox is not None:
                                    anchor["bboxNorm"] = [round(float(v), 4) for v in bbox]
                        except Exception:
                            pass
                else:
                    anchor["groundingType"] = "ai_synthesis"
                    anchor["locator"] = None
                    anchor.pop("bboxNorm", None)
                    anchor["matchScore"] = round(score, 3)
                    downgraded_count += 1

    return {
        "verbatimAnchorCount": verbatim_count,
        "downgradedToSynthesisCount": downgraded_count,
    }


def apply_gate3_visual_weight(deck: dict[str, Any]) -> None:
    """Stage 3 Gate 3: Global Visual Weight Normalizer (isCoreLaw <= 8/page, max 1 redline/L2 concept)."""
    for page in deck.get("pages") or []:
        nodes = [n for n in (page.get("nodes") or []) if isinstance(n, dict)]
        by_id = {str(n.get("id") or ""): n for n in nodes if n.get("id")}

        def _l2_concept_ancestor(node: Mapping[str, Any]) -> str:
            cur: Mapping[str, Any] | None = node
            seen: set[str] = set()
            while cur is not None:
                cid = str(cur.get("id") or "")
                if cid in seen:
                    break
                seen.add(cid)
                if cur.get("tier") in {"concept", "axiom"}:
                    return cid
                pid = str(cur.get("parentId") or "")
                cur = by_id.get(pid)
            return str(node.get("id") or "")

        # 1. Cap isCoreLaw <= 8 per page
        candidates: list[tuple[tuple[int, int, int, int, int], str, dict[str, Any]]] = []
        for n_idx, node in enumerate(nodes):
            tier_prio = 0 if node.get("tier") in {"axiom", "law", "concept"} else 1
            tags = set(node.get("examTags") or [])
            freq_prio = 0 if "high_freq" in tags else 1
            l2_key = _l2_concept_ancestor(node)
            for f_idx, formula in enumerate(node.get("formulas") or []):
                if isinstance(formula, dict) and formula.get("isCoreLaw"):
                    eq_prio = 0 if "=" in str(formula.get("latex") or "") else 1
                    candidates.append(
                        ((tier_prio, eq_prio, freq_prio, n_idx, f_idx), l2_key, formula)
                    )

        if len(candidates) > 8:
            candidates.sort(key=lambda item: item[0])
            kept_per_l2: dict[str, int] = {}
            kept_formulas: set[int] = set()
            # First pass: up to 2 per L2 concept
            for _, l2_key, formula in candidates:
                if len(kept_formulas) >= 8:
                    break
                if kept_per_l2.get(l2_key, 0) < 2:
                    kept_per_l2[l2_key] = kept_per_l2.get(l2_key, 0) + 1
                    kept_formulas.add(id(formula))
            # Second pass: fill remaining slots up to 8
            for _, _, formula in candidates:
                if len(kept_formulas) >= 8:
                    break
                if id(formula) not in kept_formulas:
                    kept_formulas.add(id(formula))
            # Downgrade excess
            for _, _, formula in candidates:
                if id(formula) not in kept_formulas:
                    formula["isCoreLaw"] = False

        # 2. Cap max 1 redline per L2 concept
        seen_redline_l2: set[str] = set()
        for node in nodes:
            if not node.get("redline"):
                continue
            l2_key = _l2_concept_ancestor(node)
            if l2_key in seen_redline_l2:
                node.pop("redline", None)
            else:
                seen_redline_l2.add(l2_key)


def _finalize_archetype_page_fields(
    page: dict[str, Any],
    *,
    stage0: Stage0Context,
) -> None:
    arch = str(page.get("primaryArchetype") or "brace_taxonomy")
    nodes = [n for n in (page.get("nodes") or []) if isinstance(n, dict)]
    edges = [e for e in (page.get("edges") or []) if isinstance(e, dict)]

    def taxonomy(_reason: str) -> None:
        page.update(
            primaryArchetype="brace_taxonomy", layoutConfig={"direction": "LR", "maxDepth": 4}
        )
        raw_title = str(page.get("title") or "").strip()
        cleaned_title = (
            re.sub(
                r"\s*[·•]\s*(?:缺少双向推导依据|缺少可比较字段|缺少完整双向关系)[，,、\s]*按分类树展示\s*$",
                "",
                raw_title,
            ).strip()
            or raw_title
        )
        page["title"] = safe_truncate_text(cleaned_title, 120) or cleaned_title[:120]
        page.pop("contrastMatrix", None)

    if arch == "axiom_derivation":
        centers = [
            n for n in nodes if n.get("axisPosition") == "center" or n.get("tier") == "axiom"
        ]
        positions = {n.get("axisPosition") for n in nodes}
        if (
            len(centers) != 1
            or not positions.intersection({"up_1", "up_2"})
            or not positions.intersection({"down_1", "down_2"})
        ):
            taxonomy("缺少双向推导依据，按分类树展示")
        else:
            centers[0]["axisPosition"] = "center"
            page["layoutConfig"] = {
                "direction": "BIDIRECTIONAL_Y",
                "centerAxiomNodeId": centers[0]["id"],
                "upwardAxisLabel": "前置关系",
                "downwardAxisLabel": "推论",
            }
    elif arch == "contrast_matrix":
        if not (page.get("contrastMatrix") or {}).get("groups"):
            labels = {
                "cond": "适用条件",
                "features": "特征",
                "laws": "规律",
                "applications": "应用",
                "corollaries": "推论",
                "specialCases": "特例",
                "formula": "公式",
                "redline": "注意事项",
            }
            rows = []
            for idx, n in enumerate(nodes):
                if n.get("tier") == "root":
                    continue
                slots = n.get("slots") or {}
                values = {key: "；".join(slots.get(key) or []) for key in labels}
                values.update(
                    cond="；".join((n.get("conditionBadge") or {}).get("lines") or []),
                    formula=" ".join(f"${f['latex']}$" for f in n.get("formulas") or []),
                    redline=(n.get("redline") or {}).get("text", ""),
                )
                cells = {k: v for k, v in values.items() if v}
                if not cells and n.get("tier") == "pillar" and not n.get("formulas"):
                    continue
                if not cells or any(len(v) > 360 for v in cells.values()):
                    break
                item_label = safe_truncate_text(str(n["title"]), 96) or str(n["title"])[:96]
                row = {
                    "rowId": f"row_{idx}",
                    "nodeId": n["id"],
                    "itemLabel": item_label,
                    "zoomLevel": n.get("zoomLevel", "L1"),
                    "cells": cells,
                }
                loc = next(
                    (
                        a["locator"]
                        for a in n.get("sourceAnchors") or []
                        if isinstance(a.get("locator"), int)
                    ),
                    None,
                )
                if loc:
                    row["sourceLocator"] = loc
                rows.append(row)
            else:
                if len(rows) >= 2:
                    count = (len(rows) + 4) // 5
                    groups = []
                    for i in range(count):
                        part = rows[i * len(rows) // count : (i + 1) * len(rows) // count]
                        keys = {key for row in part for key in row["cells"]}
                        if len(keys) < 2:
                            break
                        grp_title = (
                            safe_truncate_text(str(page["title"]), 100) or str(page["title"])[:100]
                        )
                        groups.append(
                            {
                                "groupId": f"grp_{i}",
                                "title": f"{grp_title} ({i+1}/{count})",
                                "columns": [
                                    {
                                        "key": key,
                                        "label": label,
                                        "isClozeTarget": True,
                                        "isRedlineColumn": key == "redline",
                                    }
                                    for key, label in labels.items()
                                    if key in keys
                                ],
                                "rows": part,
                            }
                        )
                    if len(groups) == count:
                        page["contrastMatrix"] = {"groups": groups}
            if not page.get("contrastMatrix"):
                taxonomy("缺少可比较字段，按分类树展示")
    elif arch == "decision_router":
        page["layoutConfig"] = {"direction": "TB", "maxDepth": 4}
        non_root = [n for n in nodes if n.get("tier") != "root"]
        decision_ids = {str(n.get("id") or "") for n in non_root if n.get("tier") == "decision"}
        if not decision_ids and non_root:
            non_root[0]["tier"] = "decision"
            if not non_root[0].get("conditionBadge"):
                non_root[0]["conditionBadge"] = {"lines": ["核心判别条件"], "clozeable": True}
            decision_ids.add(str(non_root[0].get("id") or ""))

        # Upgrade synthetic brace_child edges originating from decision nodes into decision_* edges
        out_counter: dict[str, int] = {}
        for e in edges:
            src = str(e.get("source") or "")
            if src in decision_ids and e.get("kind") == "brace_child":
                cnt = out_counter.get(src, 0)
                out_counter[src] = cnt + 1
                e["kind"] = (
                    "decision_yes"
                    if cnt == 0
                    else ("decision_no" if cnt == 1 else "decision_branch")
                )
                if not e.get("conditionLabel"):
                    e["conditionLabel"] = (
                        "满足" if cnt == 0 else ("不满足" if cnt == 1 else f"分支 {cnt + 1}")
                    )

        has_decision_edge = any(
            e.get("kind") in {"decision_yes", "decision_no", "decision_branch"} for e in edges
        )
        if not has_decision_edge and decision_ids and len(non_root) >= 2:
            d_id = next(iter(decision_ids))
            targets = [n for n in non_root if str(n.get("id") or "") != d_id]
            for t_idx, tgt in enumerate(targets[:4]):
                kind = (
                    "decision_yes"
                    if t_idx == 0
                    else ("decision_no" if t_idx == 1 else "decision_branch")
                )
                lbl = (
                    "满足条件" if t_idx == 0 else ("不满足" if t_idx == 1 else f"分支 {t_idx + 1}")
                )
                edges.append(
                    {
                        "id": f"e_dec_{d_id[:8]}_{t_idx}"[:64],
                        "source": d_id,
                        "target": str(tgt["id"]),
                        "kind": kind,
                        "conditionLabel": lbl,
                    }
                )
    elif arch == "pathway_web":
        existing_lc = page.get("layoutConfig") if isinstance(page.get("layoutConfig"), dict) else {}
        page_algo = str(existing_lc.get("elkAlgorithm") or "layered").strip()
        if page_algo not in {"layered", "stress"}:
            page_algo = "layered"
        page["layoutConfig"] = {
            "direction": "LR",
            "elkAlgorithm": page_algo,
        }
        species_nodes = [n for n in nodes if n.get("tier") != "root"]
        for n in species_nodes:
            if n.get("tier") in {"concept", "pillar"}:
                n["tier"] = "species"
        species_ids = {str(n.get("id") or "") for n in species_nodes}
        for e in edges:
            if (
                e.get("kind") == "brace_child"
                and str(e.get("source") or "") in species_ids
                and str(e.get("target") or "") in species_ids
            ):
                e["kind"] = "transforms"
        # Prevent scientifically contradictory double-headed arrows when an explicit reverse edge (target -> source) exists.
        directed_pairs = {
            (str(e.get("source") or ""), str(e.get("target") or ""))
            for e in edges
            if e.get("kind") in {"transforms", "cross_link"}
            and str(e.get("source") or "") != str(e.get("target") or "")
        }
        for e in edges:
            src = str(e.get("source") or "")
            tgt = str(e.get("target") or "")
            if e.get("bidirectional") is True and src != tgt and (tgt, src) in directed_pairs:
                e["bidirectional"] = False
        if (
            not any(e.get("kind") in {"transforms", "cross_link"} for e in edges)
            and len(species_nodes) >= 2
        ):
            fallback_edge_label = (
                "反应转化" if stage0.subject_id in {"j_chem", "h_chem"} else "状态转化"
            )
            for idx in range(len(species_nodes) - 1):
                edges.append(
                    {
                        "id": f"e_pw_{idx}"[:64],
                        "source": str(species_nodes[idx]["id"]),
                        "target": str(species_nodes[idx + 1]["id"]),
                        "kind": "transforms",
                        "conditionLabel": fallback_edge_label,
                    }
                )
    elif arch == "chrono_causal_lane":
        existing_lc = page.get("layoutConfig") if isinstance(page.get("layoutConfig"), dict) else {}
        raw_lanes = existing_lc.get("lanes") if isinstance(existing_lc.get("lanes"), list) else []
        clean_lanes: list[dict[str, Any]] = []
        seen_lane_ids: set[str] = set()
        for idx, ln in enumerate(raw_lanes[:6]):
            if not isinstance(ln, Mapping):
                continue
            lid = str(ln.get("laneId") or f"lane_{idx + 1}").strip()[:32]
            lbl = safe_truncate_text(str(ln.get("label") or f"演进阶段 {idx + 1}"), 64)
            if not lid or not lbl or lid in seen_lane_ids:
                continue
            seen_lane_ids.add(lid)
            lane_obj: dict[str, Any] = {"laneId": lid, "label": lbl}
            if ln.get("timeMarker"):
                tm = safe_truncate_text(str(ln["timeMarker"]), 48)
                if tm:
                    lane_obj["timeMarker"] = tm
            clean_lanes.append(lane_obj)

        non_root = [n for n in nodes if n.get("tier") != "root"]
        if not clean_lanes:
            # Synthesize lanes from explicit node laneIds or L1 pillars (max 6)
            for n in non_root:
                nlid = str(n.get("laneId") or "").strip()[:32]
                if nlid and nlid not in seen_lane_ids and len(clean_lanes) < 6:
                    seen_lane_ids.add(nlid)
                    clean_lanes.append({"laneId": nlid, "label": nlid})
        if not clean_lanes:
            pillars = [n for n in non_root if n.get("tier") == "pillar"]
            p_span = page.get("pageSpan") or [1, stage0.unit_count]
            if pillars:
                for idx, p in enumerate(pillars[:4]):
                    lid = f"lane_{idx + 1}"
                    seen_lane_ids.add(lid)
                    clean_lanes.append(
                        {
                            "laneId": lid,
                            "label": safe_truncate_text(
                                str(p.get("title") or f"脉络 {idx + 1}"), 64
                            )
                            or f"脉络 {idx + 1}",
                            "timeMarker": f"阶段 {idx + 1}",
                        }
                    )
                    p["laneId"] = lid
            else:
                clean_lanes.append(
                    {
                        "laneId": "lane_1",
                        "label": safe_truncate_text(str(page.get("title") or "演进主线"), 64)
                        or "演进主线",
                        "timeMarker": f"p.{p_span[0]}-{p_span[1]}"[:48],
                    }
                )

        valid_lids = {ln["laneId"] for ln in clean_lanes}
        default_lid = clean_lanes[0]["laneId"]
        by_id = {str(n.get("id") or ""): n for n in nodes if n.get("id")}
        for n in non_root:
            if n.get("tier") in {"concept", "pillar"}:
                n["tier"] = "milestone"
            nlid = str(n.get("laneId") or "").strip()[:32]
            if nlid not in valid_lids:
                parent = by_id.get(str(n.get("parentId") or ""))
                parent_lid = str(parent.get("laneId") or "").strip()[:32] if parent else ""
                n["laneId"] = parent_lid if parent_lid in valid_lids else default_lid

        page["layoutConfig"] = {
            "direction": "LR",
            "lanes": clean_lanes,
        }
        milestone_ids = {str(n.get("id") or "") for n in non_root}
        for e in edges:
            if (
                e.get("kind") == "brace_child"
                and str(e.get("source") or "") in milestone_ids
                and str(e.get("target") or "") in milestone_ids
            ):
                e["kind"] = "causal_next"
        if not any(e.get("kind") == "causal_next" for e in edges):
            # Chain milestones sequentially within each lane
            by_lane: dict[str, list[dict[str, Any]]] = {}
            for n in non_root:
                by_lane.setdefault(str(n.get("laneId") or default_lid), []).append(n)
            for lid, ln_nodes in by_lane.items():
                ln_nodes.sort(key=lambda x: int(x.get("orderIndex") or 0))
                for idx in range(len(ln_nodes) - 1):
                    edges.append(
                        {
                            "id": f"e_cau_{lid[:8]}_{idx}"[:64],
                            "source": str(ln_nodes[idx]["id"]),
                            "target": str(ln_nodes[idx + 1]["id"]),
                            "kind": "causal_next",
                            "conditionLabel": "因果推进",
                        }
                    )
    else:
        page.setdefault(
            "layoutConfig",
            {"direction": "LR", "rootOrientation": "vertical_rl", "maxDepth": 4},
        )
    page["edges"] = edges


def validate_deck_schema(deck: Mapping[str, Any]) -> None:
    from jsonschema import Draft202012Validator

    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors = list(validator.iter_errors(deck))
    if errors:
        first = errors[0]
        path = ".".join(str(p) for p in first.absolute_path)
        raise ReadingError(
            f"Generated KnowledgeSheetDeck failed schema check at '{path}': {first.message}"
        )


def _try_budget_pages_single(pages: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]] | None:
    try:
        split_pages, _ov, _trig = budget_and_split_pages(pages, synthesize_overview=False)
        return split_pages
    except ValueError:
        return None


def _flatten_deep_tree_nodes(page: Mapping[str, Any]) -> dict[str, Any]:
    """Promote depth >= 3 descendants directly under their L1 pillar so DP splitting can partition them cleanly."""
    cand = copy.deepcopy(dict(page))
    nodes = [n for n in (cand.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    if len(nodes) <= 2:
        return cand
    root = next(
        (n for n in nodes if n.get("tier") == "root" or n.get("parentId") is None), nodes[0]
    )
    root_id = str(root["id"])
    by_id = {str(n["id"]): n for n in nodes}

    pillar_ids = {
        str(n["id"])
        for n in nodes
        if str(n["id"]) != root_id and str(n.get("parentId") or "") == root_id
    }
    if not pillar_ids:
        for n in nodes:
            if str(n["id"]) != root_id:
                n["parentId"] = root_id
                pillar_ids.add(str(n["id"]))
                break

    first_pillar_id = next(iter(pillar_ids), root_id)
    reparented: dict[str, str] = {}
    for n in nodes:
        nid = str(n["id"])
        if nid == root_id or nid in pillar_ids:
            continue
        cur = str(n.get("parentId") or "")
        if cur in pillar_ids:
            continue
        seen = {nid}
        found_pillar = ""
        while cur and cur not in seen and cur in by_id:
            if cur in pillar_ids:
                found_pillar = cur
                break
            seen.add(cur)
            cur = str(by_id[cur].get("parentId") or "")
        target_parent = found_pillar or first_pillar_id
        n["parentId"] = target_parent
        reparented[nid] = target_parent

    # Re-index sibling orderIndex deterministically per parent
    per_parent_idx: dict[str, int] = {}
    for n in nodes:
        nid = str(n["id"])
        if nid == root_id:
            n["orderIndex"] = 0
            continue
        pid = str(n.get("parentId") or root_id)
        idx = per_parent_idx.get(pid, 0)
        n["orderIndex"] = idx
        per_parent_idx[pid] = idx + 1

    cleaned_edges: list[dict[str, Any]] = []
    seen_edge_keys: set[tuple[str, str, str]] = set()
    for e in cand.get("edges") or []:
        if not isinstance(e, dict):
            continue
        src = str(e.get("source") or "")
        tgt = str(e.get("target") or "")
        kind = str(e.get("kind") or "brace_child")
        if kind == "brace_child" and tgt in reparented:
            src = reparented[tgt]
        if src not in by_id or tgt not in by_id or src == tgt:
            continue
        ek = (src, tgt, kind)
        if ek in seen_edge_keys:
            continue
        seen_edge_keys.add(ek)
        e_copy = copy.deepcopy(e)
        e_copy["source"] = src
        e_copy["target"] = tgt
        cleaned_edges.append(e_copy)

    for n in nodes:
        nid = str(n["id"])
        if nid == root_id:
            continue
        pid = str(n.get("parentId") or root_id)
        if (
            pid in by_id
            and (pid, nid, "brace_child") not in seen_edge_keys
            and len(cleaned_edges) < 200
        ):
            seen_edge_keys.add((pid, nid, "brace_child"))
            cleaned_edges.append(
                {
                    "id": f"e_fl_{pid[:12]}_{nid[:12]}"[:64],
                    "source": pid,
                    "target": nid,
                    "kind": "brace_child",
                }
            )

    cand["nodes"] = nodes
    cand["edges"] = cleaned_edges[:200]
    return cand


def _as_brace_taxonomy_page(page: Mapping[str, Any]) -> dict[str, Any]:
    """Convert an overflowing non-brace page cleanly to brace_taxonomy without dropping nodes or formulas."""
    cand = copy.deepcopy(dict(page))
    cand["primaryArchetype"] = "brace_taxonomy"
    cand["layoutConfig"] = {
        "direction": "LR",
        "rootOrientation": "vertical_rl",
        "maxDepth": 3,
    }
    cand.pop("contrastMatrix", None)
    nodes = [n for n in (cand.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    if nodes:
        root = next(
            (n for n in nodes if n.get("tier") == "root" or n.get("parentId") is None), nodes[0]
        )
        root_id = str(root["id"])
        root["tier"] = "root"
        root["parentId"] = None
        for n in nodes:
            n.pop("laneId", None)
            n.pop("axisPosition", None)
            nid = str(n["id"])
            if nid == root_id:
                continue
            if str(n.get("parentId") or "") == root_id:
                n["tier"] = "pillar"
            elif n.get("tier") == "root":
                n["tier"] = "concept"
    cand["nodes"] = nodes
    return _flatten_deep_tree_nodes(cand)


def _compact_oversized_node_for_budget(
    node: dict[str, Any], *, max_height: float, level: int
) -> None:
    """Progressively tighten verbose bullet slots on a single oversized card while preserving formulas & anchors."""
    if estimate_node_self_height(node) <= max_height:
        return
    slot_keys = ("laws", "features", "corollaries", "specialCases", "applications")
    slots = node.get("slots")
    if isinstance(slots, dict):
        max_per_key = 3 if level == 1 else (2 if level == 2 else 1)
        max_chars = 100 if level == 1 else (72 if level == 2 else 56)
        new_slots: dict[str, list[str]] = {}
        total_kept = 0
        max_total = 10 if level == 1 else (5 if level == 2 else 2)
        for k in slot_keys:
            items = slots.get(k)
            if not isinstance(items, list) or not items:
                continue
            kept: list[str] = []
            for raw in items:
                if len(kept) >= max_per_key or total_kept >= max_total:
                    break
                txt = safe_truncate_text(str(raw or "").strip(), max_chars)
                if txt:
                    kept.append(txt)
                    total_kept += 1
            if kept:
                new_slots[k] = kept
        if new_slots:
            node["slots"] = new_slots
        else:
            node.pop("slots", None)

    if estimate_node_self_height(node) <= max_height:
        return
    ex = node.get("microExample")
    if isinstance(ex, dict):
        if level >= 3:
            node.pop("microExample", None)
        else:
            steps = ex.get("solutionSteps")
            if isinstance(steps, list) and len(steps) > 3:
                ex["solutionSteps"] = [
                    safe_truncate_text(str(s), 90) for s in steps[:3] if str(s).strip()
                ]


def _split_formula_heavy_nodes(page: dict[str, Any], *, max_formulas_per_node: int = 6) -> None:
    """Split nodes carrying > max_formulas_per_node formulas into sibling continuation nodes (zero formula loss)."""
    nodes = [n for n in (page.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    edges = [e for e in (page.get("edges") or []) if isinstance(e, dict)]
    used_ids = {str(n["id"]) for n in nodes}
    extra_nodes: list[dict[str, Any]] = []
    extra_edges: list[dict[str, Any]] = []
    for n in nodes:
        if n.get("tier") == "root":
            continue
        forms = n.get("formulas")
        if not isinstance(forms, list) or len(forms) <= max_formulas_per_node:
            continue
        keep_first = forms[:max_formulas_per_node]
        rest = forms[max_formulas_per_node:]
        n["formulas"] = keep_first
        chunk_idx = 1
        while rest and len(nodes) + len(extra_nodes) < 118:
            batch = rest[:max_formulas_per_node]
            rest = rest[max_formulas_per_node:]
            base_nid = str(n["id"])[:52]
            cid = f"{base_nid}_f{chunk_idx}"
            while cid in used_ids:
                chunk_idx += 1
                cid = f"{base_nid}_f{chunk_idx}"
            used_ids.add(cid)
            cont: dict[str, Any] = {
                "id": cid[:64],
                "parentId": n.get("parentId"),
                "orderIndex": int(n.get("orderIndex") or 0) + chunk_idx,
                "tier": "concept" if n.get("tier") == "pillar" else str(n.get("tier") or "concept"),
                "zoomLevel": str(n.get("zoomLevel") or "L2"),
                "title": safe_truncate_text(f"{n.get('title', '核心公式')}（续 {chunk_idx}）", 140),
                "formulas": batch,
            }
            if n.get("sourceAnchors"):
                cont["sourceAnchors"] = copy.deepcopy(n["sourceAnchors"])
            extra_nodes.append(cont)
            if cont.get("parentId") and len(edges) + len(extra_edges) < 200:
                extra_edges.append(
                    {
                        "id": f"e_fc_{cid[:48]}"[:64],
                        "source": str(cont["parentId"]),
                        "target": cont["id"],
                        "kind": "brace_child",
                    }
                )
            chunk_idx += 1
    if extra_nodes:
        page["nodes"] = [*nodes, *extra_nodes]
        page["edges"] = [*edges, *extra_edges][:200]


def _rebalance_page_for_budget(page: dict[str, Any]) -> list[dict[str, Any]]:
    """Progressively rebalance a single overflowing page so Gate 4 passes verify_budget with zero branch loss."""
    if _try_budget_pages_single([page]) is not None:
        return [page]

    # Pass 1: lossless structural flattening of depth >= 3 chains (preserves original archetype)
    flat = _flatten_deep_tree_nodes(page)
    if (res := _try_budget_pages_single([flat])) is not None:
        return res

    # Pass 2: if non-brace archetype still overflows, convert ONLY this page to brace_taxonomy
    as_brace = (
        _as_brace_taxonomy_page(flat)
        if str(flat.get("primaryArchetype") or "") != "brace_taxonomy"
        else copy.deepcopy(flat)
    )
    if str(flat.get("primaryArchetype") or "") != "brace_taxonomy":
        if (res := _try_budget_pages_single([as_brace])) is not None:
            return res

    # Pass 3: split formula-heavy cards & gently compact oversized leaf cards, then partition cleanly
    spec = get_aspect_spec(as_brace.get("aspectTarget"))
    safe_body_cap = max(
        480.0,
        min(
            float(spec.height_budget) * 0.90, (spec.paper_safe_height / 0.65) - 44.0 - 28.0 - 110.0
        ),
    )
    _split_formula_heavy_nodes(as_brace, max_formulas_per_node=6)
    for n in as_brace.get("nodes") or []:
        if isinstance(n, dict) and n.get("tier") != "root":
            _compact_oversized_node_for_budget(n, max_height=safe_body_cap * 0.85, level=1)
    if (res := _try_budget_pages_single([as_brace])) is not None:
        return res

    # Pass 4: explicit pillar/child sub-page partitioning accounting for footerModule height
    nodes = [n for n in (as_brace.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    edges = [e for e in (as_brace.get("edges") or []) if isinstance(e, dict)]
    if not nodes:
        return [as_brace]
    root = next(
        (n for n in nodes if n.get("tier") == "root" or n.get("parentId") is None), nodes[0]
    )
    root_id = str(root["id"])
    pillars = [
        n for n in nodes if str(n["id"]) != root_id and str(n.get("parentId") or "") == root_id
    ]
    by_pillar: dict[str, list[dict[str, Any]]] = {str(p["id"]): [] for p in pillars}
    for n in nodes:
        nid = str(n["id"])
        pid = str(n.get("parentId") or "")
        if nid != root_id and pid in by_pillar:
            by_pillar[pid].append(n)

    units: list[tuple[dict[str, Any], list[dict[str, Any]], str]] = []
    for p in pillars:
        pid = str(p["id"])
        children = sorted(by_pillar.get(pid, []), key=lambda x: int(x.get("orderIndex") or 0))
        if not children:
            units.append((p, [], ""))
            continue
        chunks: list[list[dict[str, Any]]] = []
        cur_chunk: list[dict[str, Any]] = []
        cur_h = 0.0
        for ch in children:
            ch_h = estimate_node_self_height(ch)
            if ch_h > safe_body_cap * 0.88:
                _compact_oversized_node_for_budget(ch, max_height=safe_body_cap * 0.82, level=2)
                ch_h = estimate_node_self_height(ch)
            next_h = cur_h + (10.0 if cur_chunk else 0.0) + ch_h
            if cur_chunk and (len(cur_chunk) >= 4 or next_h > safe_body_cap):
                chunks.append(cur_chunk)
                cur_chunk = [ch]
                cur_h = ch_h
            else:
                cur_chunk.append(ch)
                cur_h = next_h
        if cur_chunk:
            chunks.append(cur_chunk)
        for c_idx, ch_list in enumerate(chunks):
            suffix = f" ({c_idx + 1}/{len(chunks)})" if len(chunks) > 1 else ""
            units.append((p, ch_list, suffix))

    if not units:
        return [as_brace]

    base_pid = re.sub(r"[^A-Za-z0-9_-]", "_", str(as_brace.get("pageId") or "pg"))[:36] or "pg"
    base_title = str(as_brace.get("title") or "专题")
    orig_footer = (
        copy.deepcopy(as_brace.get("footerModule")) if as_brace.get("footerModule") else None
    )

    sub_pages: list[dict[str, Any]] = []
    for u_idx, (pillar, ch_list, suffix) in enumerate(units):
        sub_pid = f"{base_pid}_r{u_idx + 1}"[:48]
        p_title = str(pillar.get("title") or "")
        sub_title = (
            f"{base_title} · {p_title}{suffix}"[:120]
            if p_title
            else f"{base_title} ({u_idx + 1}/{len(units)})"[:120]
        )
        root_copy = copy.deepcopy(root)
        root_copy["title"] = sub_title[:140]
        pil_copy = copy.deepcopy(pillar)
        pil_copy["orderIndex"] = 0
        ch_copies = [copy.deepcopy(c) for c in ch_list]
        for idx, cc in enumerate(ch_copies):
            cc["orderIndex"] = idx
        kept_nodes = [root_copy, pil_copy, *ch_copies]
        kept_ids = {str(n["id"]) for n in kept_nodes}
        kept_edges = [
            copy.deepcopy(e)
            for e in edges
            if str(e.get("source") or "") in kept_ids and str(e.get("target") or "") in kept_ids
        ][:200]
        locs = [
            int(a["locator"])
            for n in kept_nodes
            for a in (n.get("sourceAnchors") or [])
            if isinstance(a, Mapping) and isinstance(a.get("locator"), int)
        ]
        sub_page: dict[str, Any] = {
            "pageId": sub_pid,
            "pageOrder": u_idx,
            "title": sub_title,
            "primaryArchetype": "brace_taxonomy",
            "aspectTarget": str(as_brace.get("aspectTarget") or DEFAULT_ASPECT_TARGET),
            "layoutConfig": {
                "direction": "LR",
                "rootOrientation": "vertical_rl",
                "maxDepth": 3,
            },
            "nodes": kept_nodes,
            "edges": kept_edges,
        }
        if locs:
            sub_page["pageSpan"] = [min(locs), max(locs)]
        elif as_brace.get("pageSpan"):
            sub_page["pageSpan"] = copy.deepcopy(as_brace["pageSpan"])
        if as_brace.get("coreThesis") and u_idx == 0:
            sub_page["coreThesis"] = as_brace["coreThesis"]
        if orig_footer and u_idx == len(units) - 1:
            sub_page["footerModule"] = copy.deepcopy(orig_footer)
            if _try_budget_pages_single([sub_page]) is None:
                items = list(orig_footer.get("items") or [])
                if len(items) > 3:
                    sub_page["footerModule"] = {**copy.deepcopy(orig_footer), "items": items[:3]}
                if _try_budget_pages_single([sub_page]) is None:
                    sub_page.pop("footerModule", None)

        # Final single-subpage safeguard: compact overflowing cards if still above print zoom floor
        for lvl in (2, 3):
            if _try_budget_pages_single([sub_page]) is not None:
                break
            for n in sub_page["nodes"]:
                if n.get("tier") != "root":
                    _compact_oversized_node_for_budget(
                        n, max_height=safe_body_cap * 0.72, level=lvl
                    )

        verified = _try_budget_pages_single([sub_page])
        sub_pages.extend(verified if verified is not None else [sub_page])

    return sub_pages


# ---------------------------------------------------------------------------
# End-to-End Orchestration
# ---------------------------------------------------------------------------


def _is_fallback_stub_node(node: Mapping[str, Any], stage0: Stage0Context) -> bool:
    """Detect deterministic timeout/error fallback stub nodes vs real model-curated nodes."""
    if (
        node.get("formulas")
        or node.get("redline")
        or node.get("microExample")
        or node.get("conditionBadge")
        or node.get("subtitle")
    ):
        return False
    slots = node.get("slots")
    if not isinstance(slots, Mapping) or not slots:
        return False
    non_empty_keys = [k for k, v in slots.items() if isinstance(v, list) and v]
    if non_empty_keys != ["features"]:
        return False
    feats = slots.get("features") or []
    if len(feats) != 1:
        return False
    feat = str(feats[0] or "").strip()
    if (
        not feat
        or re.fullmatch(r"详见\s*p\.\d+(?:（待补全「[^」]*」）)?", feat)
        or re.fullmatch(r"See\s*p\.\d+(?:\s*\(pending:[^)]*\))?", feat, flags=re.I)
    ):
        return True
    loc = next(
        (
            int(a["locator"])
            for a in (node.get("sourceAnchors") or [])
            if isinstance(a, Mapping) and isinstance(a.get("locator"), int)
        ),
        None,
    )
    if loc is not None:
        raw_excerpt = stage0.compressed_pages.get(loc) or stage0.unit_texts.get(loc, "")
        if raw_excerpt:
            expected_stub = safe_truncate_text(raw_excerpt, 220)
            sanitized_page = _sanitize_pdf_excerpt_for_display(
                stage0.unit_texts.get(loc) or raw_excerpt
            )
            if feat == expected_stub or (
                len(feat) >= 12 and (feat in raw_excerpt or feat in sanitized_page)
            ):
                return True
    return False


def build_legacy_resume_state(
    existing_deck: Mapping[str, Any],
    stage0: Stage0Context,
    *,
    preferred_archetype: str = "auto",
) -> dict[str, Any] | None:
    """Synthesize a best-effort resume plan for pre-v1.2.7 partial decks lacking partial_state.json."""
    overview_id = str(existing_deck.get("atlasOverviewPageId") or "")
    existing_pages = [
        p
        for p in (existing_deck.get("pages") or [])
        if isinstance(p, Mapping) and str(p.get("pageId") or "") != overview_id
    ]
    if not existing_pages:
        return None

    completed_keys: list[str] = []
    completed_branches: dict[str, dict[str, Any]] = {}
    plan_pages: list[dict[str, Any]] = []
    covered_pages: set[int] = set()

    for p_idx, page in enumerate(existing_pages):
        p_id = str(page.get("pageId") or f"pg_prev_{p_idx + 1}")
        p_title = safe_truncate_text(
            str(page.get("title") or stage0.title), 120
        ) or safe_truncate_text(stage0.title, 120)
        p_arch = str(page.get("primaryArchetype") or "brace_taxonomy")
        span = page.get("pageSpan")
        p_span = (
            [int(span[0]), int(span[1])]
            if isinstance(span, list) and len(span) == 2
            else [stage0.target_locators[0], stage0.target_locators[-1]]
        )
        p_span = [
            max(1, min(stage0.unit_count, p_span[0])),
            max(1, min(stage0.unit_count, p_span[1])),
        ]
        if p_span[1] < p_span[0]:
            p_span[1] = p_span[0]
        nodes = [copy.deepcopy(n) for n in (page.get("nodes") or []) if isinstance(n, Mapping)]
        edges = [copy.deepcopy(e) for e in (page.get("edges") or []) if isinstance(e, Mapping)]
        root = next((n for n in nodes if n.get("tier") == "root"), None)
        root_id = str(root.get("id") or "") if root else ""
        pillars = [
            n
            for n in nodes
            if n.get("tier") == "pillar" or (root_id and n.get("parentId") == root_id)
        ]
        if not pillars:
            continue

        # Partition descendants under each pillar
        by_parent: dict[str, list[dict[str, Any]]] = {}
        for n in nodes:
            if n.get("tier") == "root":
                continue
            by_parent.setdefault(str(n.get("parentId") or ""), []).append(n)

        pillar_locs = [
            next(
                (
                    int(a["locator"])
                    for a in (pl.get("sourceAnchors") or [])
                    if isinstance(a, Mapping) and isinstance(a.get("locator"), int)
                ),
                p_span[0],
            )
            for pl in pillars[:5]
        ]

        p_branches: list[dict[str, Any]] = []
        for b_idx, pillar in enumerate(pillars[:5]):
            b_id = f"b_{b_idx + 1}"
            # Collect subtree under pillar
            descendants: list[dict[str, Any]] = []
            stack = list(by_parent.get(str(pillar.get("id") or ""), []))
            seen_ids = {str(pillar.get("id") or "")}
            while stack:
                cur = stack.pop(0)
                cid = str(cur.get("id") or "")
                if not cid or cid in seen_ids:
                    continue
                seen_ids.add(cid)
                descendants.append(cur)
                stack.extend(by_parent.get(cid, []))

            b_edges = [
                e
                for e in edges
                if str(e.get("source") or "") in seen_ids and str(e.get("target") or "") in seen_ids
            ]
            # Detect whether this branch has real content vs empty fallback stub
            has_real_content = bool(descendants) and any(
                not _is_fallback_stub_node(n, stage0) for n in descendants
            )
            b_title = (
                safe_truncate_text(str(pillar.get("title") or f"分支 {b_idx + 1}"), 80)
                or f"分支 {b_idx + 1}"
            )
            b_start = max(p_span[0], min(p_span[1], pillar_locs[b_idx]))
            b_end = p_span[1]
            if b_idx + 1 < len(pillar_locs) and pillar_locs[b_idx + 1] > b_start:
                b_end = max(b_start, min(p_span[1], pillar_locs[b_idx + 1] - 1))
            b_span = [b_start, b_end]
            sub_concepts = [
                s
                for s in (
                    safe_truncate_text(str(n.get("title") or ""), 80)
                    for n in descendants[:4]
                    if n.get("title")
                )
                if s
            ] or [b_title]
            p_branches.append(
                {
                    "branchId": b_id,
                    "title": b_title,
                    "pageSpan": b_span,
                    "subConcepts": sub_concepts,
                }
            )
            key = f"{p_id}:{b_id}"
            if has_real_content:
                completed_keys.append(key)
                completed_branches[key] = {
                    "pillar": pillar,
                    "children": descendants,
                    "edges": b_edges,
                }

        if p_branches:
            covered_pages.update(range(p_span[0], p_span[1] + 1))
            plan_pages.append(
                {
                    "pageId": p_id,
                    "title": p_title,
                    "coreThesis": str(page.get("coreThesis") or ""),
                    "primaryArchetype": p_arch,
                    "pageSpan": p_span,
                    "footerKind": "method_summary",
                    "branches": p_branches,
                }
            )

    # Also append any uncovered body chapters from Stage 0 fallback plan
    fb_plan = _fallback_architect_plan(stage0, preferred_archetype=preferred_archetype)
    existing_ids = {p["pageId"] for p in plan_pages}
    for fb_idx, fb_page in enumerate(fb_plan.get("pages") or []):
        uncovered_branches = [
            b
            for b in (fb_page.get("branches") or [])
            if not set(range(int(b["pageSpan"][0]), int(b["pageSpan"][1]) + 1)).issubset(
                covered_pages
            )
        ]
        if uncovered_branches:
            new_pid = f"pg_resume_{fb_idx + 1}"
            while new_pid in existing_ids:
                new_pid += "x"
            existing_ids.add(new_pid)
            plan_pages.append(
                {
                    **fb_page,
                    "pageId": new_pid,
                    "branches": uncovered_branches[:5],
                }
            )

    if not plan_pages:
        return None
    return {
        "version": 1,
        "plan": {"atlasSplit": len(plan_pages) > 1, "pages": plan_pages[:23]},
        "completed_keys": completed_keys,
        "completed_branches": completed_branches,
        "scope": stage0.resolved_scope,
    }


async def extract_knowledge_sheet_deck(
    store: ReadingStore,
    material_id: str,
    *,
    deck_id: str,
    db_path: Path | None = None,
    scope: Mapping[str, Any] | None = None,
    extra_sources: Sequence[Mapping[str, Any]] = (),
    aspect_target: str = DEFAULT_ASPECT_TARGET,
    preferred_archetype: str = "auto",
    language: str = "zh",
    exam_date: str | None = None,
    enable_figures: bool = True,
    ai_base_rev: int = 1,
    llm_complete: Callable[..., Awaitable[str]] | None = None,
    llm_stream: Callable[..., Any] | None = None,
    on_event: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
    cancel_event: asyncio.Event | None = None,
    generation_budget: GenerationBudget | None = None,
    use_node_katex: bool = True,
    current_locator: int | None = None,
    explicit_scope: bool = False,
    resume_state: Mapping[str, Any] | None = None,
    partial_state_out: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any], dict[str, Any], str]:
    """Run full Stage 0 -> Skeleton -> Stage 1 -> Stage 2 -> Stage 3 extraction pipeline.

    When ``resume_state`` is provided, reuses the saved Architect plan and previously
    completed branches (0 LLM tokens for finished branches) and only executes pending
    branches before merging and re-validating Stage 3 gates.

    Returns ``(deck_or_none_if_aborted_under_50pct, verification_report, token_usage, status)``.
    """
    mid = store._validate_id(material_id)
    zh = str(language or "zh").lower().startswith("zh")

    has_resume_plan = (
        isinstance(resume_state, Mapping)
        and isinstance(resume_state.get("plan"), Mapping)
        and isinstance(resume_state["plan"].get("pages"), list)
        and len(resume_state["plan"]["pages"]) > 0
    )
    effective_scope_input = (
        resume_state.get("scope")
        if has_resume_plan and isinstance(resume_state.get("scope"), Mapping)
        else scope
    )
    effective_explicit = explicit_scope or has_resume_plan
    effective_extra_sources = (
        resume_state.get("extra_sources")
        if has_resume_plan
        and not extra_sources
        and isinstance(resume_state.get("extra_sources"), list)
        else extra_sources
    )
    effective_archetype = (
        str(resume_state.get("preferred_archetype"))
        if has_resume_plan
        and preferred_archetype == "auto"
        and str(resume_state.get("preferred_archetype") or "") in VALID_ARCHETYPES
        else preferred_archetype
    )
    effective_aspect_target = (
        str(resume_state.get("aspect_target"))
        if has_resume_plan
        and str(resume_state.get("aspect_target") or "")
        in {"a4_landscape", "a3_poster", "infinite_canvas"}
        else aspect_target
    )

    async with asyncio.timeout(STAGE0_PRECHECK_TIMEOUT_SECONDS):
        stage0 = await asyncio.to_thread(
            run_stage0_precheck,
            store,
            mid,
            scope=effective_scope_input,
            language=language,
            extra_sources=effective_extra_sources,
            eager_all_pages=False,
            current_locator=current_locator,
            explicit_scope=effective_explicit,
        )

    async def _emit(event_name: str, payload: dict[str, Any]) -> None:
        if on_event is not None:
            await on_event(event_name, payload)

    # 1. Skeleton-First (< 300ms, 0 LLM tokens — outline + sampled pages only)
    async with asyncio.timeout(STAGE0_PRECHECK_TIMEOUT_SECONDS):
        skeleton_payload = await asyncio.to_thread(
            build_skeleton_payload,
            stage0,
            deck_id=deck_id,
            db_path=db_path,
            preferred_archetype=effective_archetype,
            aspect_target=effective_aspect_target,
            exam_date=exam_date,
        )
    await _emit("skeleton", skeleton_payload)

    if cancel_event is not None and cancel_event.is_set():
        return (
            None,
            {},
            {"estimated_prompt_tokens": 0, "estimated_completion_tokens": 0},
            "cancelled",
        )

    budget = generation_budget or GenerationBudget()
    empty_branches = model_nodes = 0
    prior_completed_keys: set[str] = set()
    prior_completed_branches: dict[str, dict[str, Any]] = {}

    # 2. Stage 1 Architect (skipped cleanly when resuming a saved partial plan!)
    if has_resume_plan and resume_state is not None:
        plan = copy.deepcopy(dict(resume_state["plan"]))
        prior_completed_keys = {
            str(k) for k in (resume_state.get("completed_keys") or []) if str(k)
        }
        raw_saved = resume_state.get("completed_branches")
        if isinstance(raw_saved, Mapping):
            for k, v in raw_saved.items():
                if isinstance(v, Mapping) and isinstance(v.get("pillar"), Mapping):
                    prior_completed_branches[str(k)] = copy.deepcopy(dict(v))
        prior_completed_keys &= set(prior_completed_branches.keys())
        arch_tokens = {"prompt_chars": 0, "completion_chars": 0, "plan_fallback": 0}
        pending_initial = sum(
            1
            for p in plan["pages"]
            for b in p["branches"]
            if f"{p['pageId']}:{b['branchId']}" not in prior_completed_keys
        )
        await _emit(
            "stage",
            {
                "stage": "planning",
                "label": (
                    f"已复用原规划，跳过 {len(prior_completed_keys)} 个已完成分支，准备续补 {pending_initial} 个缺失分支…"
                    if zh
                    else f"Reusing plan: skipping {len(prior_completed_keys)} completed branch(es), resuming {pending_initial} pending…"
                ),
                "unit_count": stage0.unit_count,
            },
        )
    else:
        resolved_title = str(stage0.resolved_scope.get("resolved_title") or "").strip()
        if resolved_title:
            plan_label = (
                f"已定位「{resolved_title}」(p.{stage0.target_locators[0]}–{stage0.target_locators[-1]})，正在规划分页…"
                if zh
                else f"Focused on '{resolved_title}' (p.{stage0.target_locators[0]}–{stage0.target_locators[-1]}), planning layout…"
            )
        elif stage0.skipped_front_matter_count > 0:
            plan_label = (
                f"已提取目录结构（共 {stage0.unit_count} 页，已跳过 {stage0.skipped_front_matter_count} 项前置页），正在规划分页…"
                if zh
                else f"Outline extracted ({stage0.unit_count} pages, skipped {stage0.skipped_front_matter_count} front-matter entries), planning layout…"
            )
        else:
            plan_label = (
                f"已提取目录结构（共 {stage0.unit_count} 页），正在规划分页…"
                if zh
                else f"Outline extracted ({stage0.unit_count} pages), planning layout…"
            )
        await _emit(
            "stage",
            {
                "stage": "planning",
                "label": plan_label,
                "unit_count": stage0.unit_count,
            },
        )
        try:
            plan, arch_tokens = await run_stage1_architect(
                stage0,
                preferred_archetype=preferred_archetype,
                budget=budget,
                llm_complete=llm_complete,
                cancel_event=cancel_event,
            )
        except asyncio.CancelledError:
            return (
                None,
                {},
                {"estimated_prompt_tokens": 0, "estimated_completion_tokens": 0},
                "cancelled",
            )

    budget_plan_pages = []
    total_branches = 0
    for p in plan["pages"]:
        total_branches += len(p["branches"])
        p_span = p.get("pageSpan") or [1, stage0.unit_count]
        p_first_loc = max(1, min(stage0.unit_count, int(p_span[0])))
        p_root_id = make_node_id(p["pageId"], "root", "root", p["title"], p_first_loc)
        budget_plan_pages.append(
            {
                "page_id": p["pageId"],
                "root_id": p_root_id,
                "title": p["title"],
                "primaryArchetype": p["primaryArchetype"],
                "page_span": p["pageSpan"],
                "branch_plan": p["branches"],
            }
        )
    await _emit(
        "budget_plan",
        {
            "pages": budget_plan_pages,
            "split_reason": "resume_partial"
            if has_resume_plan
            else ("atlas_multi_page" if len(plan["pages"]) > 1 else "single_page"),
        },
    )
    await _emit(
        "stage",
        {
            "stage": "generating",
            "label": (
                f"已规划 {len(plan['pages'])} 页 · 正在生成各页内容 ({len(prior_completed_keys)}/{max(1, total_branches)})…"
                if zh
                else f"Planned {len(plan['pages'])} page(s) · Generating branches ({len(prior_completed_keys)}/{max(1, total_branches)})…"
            ),
            "page_count": len(plan["pages"]),
            "done_branches": len(prior_completed_keys),
            "total_branches": max(1, total_branches),
        },
    )

    if cancel_event is not None and cancel_event.is_set():
        return (
            None,
            {},
            {"estimated_prompt_tokens": 0, "estimated_completion_tokens": 0},
            "cancelled",
        )

    # 3. Stage 2 Branch Curator (Semaphore(5)) with incremental resume merge
    sem = asyncio.Semaphore(BRANCH_CONCURRENCY_LIMIT)
    done_branches = 0
    total_branches = max(1, total_branches)
    branch_token_stats = {
        "prompt_chars": arch_tokens["prompt_chars"],
        "completion_chars": arch_tokens["completion_chars"],
    }

    assembled_pages: list[dict[str, Any]] = []
    partial_aborted = False
    completed_keys: set[str] = set(prior_completed_keys)
    saved_branch_outputs: dict[str, dict[str, Any]] = dict(prior_completed_branches)

    async def _run_branch_for_page(
        p_id: str,
        root_id: str,
        p_arch: str,
        b_idx: int,
        b_plan: dict[str, Any],
        target_results: dict[
            int, tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]
        ],
    ):
        nonlocal done_branches, empty_branches, model_nodes
        b_id = b_plan["branchId"]
        b_key = f"{p_id}:{b_id}"

        async def _on_stream_node(node: dict[str, Any]) -> None:
            await _emit(
                "branch_delta",
                {
                    "page_id": p_id,
                    "branch_id": b_id,
                    "nodes": [node],
                    "edges": [],
                    "status": "streaming",
                    "progress": {"done": done_branches, "total": total_branches},
                },
            )

        pillar_n, child_ns, b_edges, t_stats = await curate_single_branch(
            stage0,
            page_id=p_id,
            root_id=root_id,
            branch_plan=b_plan,
            branch_index=b_idx,
            archetype=p_arch,
            semaphore=sem,
            budget=budget,
            llm_stream=llm_stream,
            llm_complete=llm_complete,
            on_streaming_node=_on_stream_node,
            store=store,
            cancel_event=cancel_event,
        )
        empty_branches += t_stats["empty"]
        model_nodes += t_stats["model_nodes"]
        branch_token_stats["prompt_chars"] += t_stats["prompt_chars"]
        branch_token_stats["completion_chars"] += t_stats["completion_chars"]
        done_branches += 1
        target_results[b_idx] = (pillar_n, child_ns, b_edges)
        if not t_stats["empty"]:
            completed_keys.add(b_key)
            saved_branch_outputs[b_key] = {
                "pillar": copy.deepcopy(pillar_n),
                "children": copy.deepcopy(child_ns),
                "edges": copy.deepcopy(b_edges),
            }
        await _emit(
            "branch_delta",
            {
                "page_id": p_id,
                "branch_id": b_id,
                "nodes": [pillar_n, *child_ns],
                "edges": b_edges,
                "status": "fallback" if t_stats["empty"] else "complete",
                "progress": {"done": done_branches, "total": total_branches},
            },
        )
        return pillar_n, child_ns, b_edges

    async def _gather_branch_tasks(tasks: list[asyncio.Task[Any]]) -> None:
        nonlocal partial_aborted
        if not tasks:
            return

        async def _watch_cancel() -> None:
            if cancel_event is None:
                return
            await cancel_event.wait()
            for t in tasks:
                if not t.done():
                    t.cancel()

        cancel_watcher = asyncio.create_task(_watch_cancel()) if cancel_event is not None else None
        try:
            await asyncio.gather(*tasks, return_exceptions=False)
        except asyncio.CancelledError:
            partial_aborted = True
            for t in tasks:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            if cancel_watcher is not None and not cancel_watcher.done():
                cancel_watcher.cancel()
                try:
                    await cancel_watcher
                except asyncio.CancelledError:
                    pass

    def _assemble_page_dict(
        p_idx: int,
        p_plan: dict[str, Any],
        root_node: dict[str, Any],
        completed_results: dict[
            int, tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]
        ],
    ) -> dict[str, Any]:
        p_id = p_plan["pageId"]
        p_title = p_plan["title"]
        p_arch = p_plan["primaryArchetype"]
        p_span = p_plan["pageSpan"]
        root_id = str(root_node["id"])
        page_nodes: list[dict[str, Any]] = [root_node]
        page_edges: list[dict[str, Any]] = []
        for b_idx in sorted(completed_results):
            pillar_n, child_ns, b_edges = completed_results[b_idx]
            page_nodes.append(pillar_n)
            page_nodes.extend(child_ns)
            if not any(
                str(e.get("source") or "") == root_id
                and str(e.get("target") or "") == pillar_n["id"]
                for e in b_edges
            ):
                page_edges.append(
                    {
                        "id": f"e_root_{pillar_n['id']}"[:64],
                        "source": root_id,
                        "target": pillar_n["id"],
                        "kind": "brace_child",
                    }
                )
            page_edges.extend(b_edges)

        page_dict: dict[str, Any] = {
            "pageId": p_id,
            "pageOrder": p_idx,
            "title": p_title,
            "primaryArchetype": p_arch,
            "aspectTarget": effective_aspect_target
            if effective_aspect_target in {"a4_landscape", "a3_poster", "infinite_canvas"}
            else DEFAULT_ASPECT_TARGET,
            "pageSpan": p_span,
            "nodes": page_nodes,
            "edges": page_edges,
        }
        if p_plan.get("coreThesis"):
            page_dict["coreThesis"] = p_plan["coreThesis"]
        _finalize_archetype_page_fields(page_dict, stage0=stage0)
        return page_dict

    total_pending_all = sum(
        1
        for p_plan in plan["pages"]
        for b_plan in p_plan["branches"]
        if f"{p_plan['pageId']}:{b_plan['branchId']}" not in prior_completed_keys
    )
    run_cross_page_parallel = (
        len(stage0.target_locators) <= LARGE_MATERIAL_EAGER_PAGE_LIMIT
        and len(plan["pages"]) > 1
        and 0 < total_pending_all <= BRANCH_CONCURRENCY_LIMIT
        and not (budget.halted or budget.is_overall_expired() or budget.calls >= budget.max_calls)
    )

    if run_cross_page_parallel:
        parallel_page_ctxs: list[
            tuple[
                int,
                dict[str, Any],
                dict[str, Any],
                dict[int, tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]],
            ]
        ] = []
        all_tasks: list[asyncio.Task[Any]] = []
        for p_idx, p_plan in enumerate(plan["pages"]):
            p_id = p_plan["pageId"]
            p_title = p_plan["title"]
            p_arch = p_plan["primaryArchetype"]
            p_span = p_plan["pageSpan"]
            first_loc = max(1, min(stage0.unit_count, int(p_span[0])))
            root_id = make_node_id(p_id, "root", "root", p_title, first_loc)
            root_node: dict[str, Any] = {
                "id": root_id,
                "parentId": None,
                "orderIndex": 0,
                "tier": "root",
                "zoomLevel": "L1",
                "title": safe_truncate_text(p_title, 140) or p_title[:140],
            }
            completed_results: dict[
                int, tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]
            ] = {}
            parallel_page_ctxs.append((p_idx, p_plan, root_node, completed_results))
            for b_idx, b_plan in enumerate(p_plan["branches"]):
                b_id = b_plan["branchId"]
                b_key = f"{p_id}:{b_id}"
                if b_key in prior_completed_keys and b_key in saved_branch_outputs:
                    cached_b = saved_branch_outputs[b_key]
                    pillar_n = copy.deepcopy(cached_b["pillar"])
                    pillar_n["parentId"] = root_id
                    pillar_n["orderIndex"] = b_idx
                    child_ns = copy.deepcopy(list(cached_b.get("children") or []))
                    b_edges = copy.deepcopy(list(cached_b.get("edges") or []))
                    completed_results[b_idx] = (pillar_n, child_ns, b_edges)
                    model_nodes += max(1, len(child_ns))
                    done_branches += 1
                    await _emit(
                        "branch_delta",
                        {
                            "page_id": p_id,
                            "branch_id": b_id,
                            "nodes": [pillar_n, *child_ns],
                            "edges": b_edges,
                            "status": "complete",
                            "progress": {"done": done_branches, "total": total_branches},
                        },
                    )
                else:
                    all_tasks.append(
                        asyncio.create_task(
                            _run_branch_for_page(
                                p_id, root_id, p_arch, b_idx, b_plan, completed_results
                            )
                        )
                    )

        await _gather_branch_tasks(all_tasks)
        for p_idx, p_plan, root_node, completed_results in parallel_page_ctxs:
            if completed_results:
                assembled_pages.append(
                    _assemble_page_dict(p_idx, p_plan, root_node, completed_results)
                )
    else:
        for p_idx, p_plan in enumerate(plan["pages"]):
            if cancel_event is not None and cancel_event.is_set():
                partial_aborted = True
                break

            p_id = p_plan["pageId"]
            p_title = p_plan["title"]
            p_arch = p_plan["primaryArchetype"]
            p_span = p_plan["pageSpan"]
            first_loc = max(1, min(stage0.unit_count, int(p_span[0])))
            root_id = make_node_id(p_id, "root", "root", p_title, first_loc)
            root_node = {
                "id": root_id,
                "parentId": None,
                "orderIndex": 0,
                "tier": "root",
                "zoomLevel": "L1",
                "title": safe_truncate_text(p_title, 140) or p_title[:140],
            }

            completed_results = {}
            pending_for_page: list[tuple[int, dict[str, Any]]] = []

            # Restore previously completed branches on this page with 0 LLM tokens
            for b_idx, b_plan in enumerate(p_plan["branches"]):
                b_id = b_plan["branchId"]
                b_key = f"{p_id}:{b_id}"
                if b_key in prior_completed_keys and b_key in saved_branch_outputs:
                    cached_b = saved_branch_outputs[b_key]
                    pillar_n = copy.deepcopy(cached_b["pillar"])
                    pillar_n["parentId"] = root_id
                    pillar_n["orderIndex"] = b_idx
                    child_ns = copy.deepcopy(list(cached_b.get("children") or []))
                    b_edges = copy.deepcopy(list(cached_b.get("edges") or []))
                    completed_results[b_idx] = (pillar_n, child_ns, b_edges)
                    model_nodes += max(1, len(child_ns))
                    done_branches += 1
                    await _emit(
                        "branch_delta",
                        {
                            "page_id": p_id,
                            "branch_id": b_id,
                            "nodes": [pillar_n, *child_ns],
                            "edges": b_edges,
                            "status": "complete",
                            "progress": {"done": done_branches, "total": total_branches},
                        },
                    )
                else:
                    pending_for_page.append((b_idx, b_plan))

            budget_blocked = (
                budget.halted or budget.is_overall_expired() or budget.calls >= budget.max_calls
            )
            if pending_for_page and budget_blocked:
                if (
                    budget.is_overall_expired() or budget.calls >= budget.max_calls
                ) and not budget.exhausted:
                    budget.failed(TimeoutError("Knowledge sheet generation budget exhausted"))
                empty_branches += len(pending_for_page)
                if not completed_results:
                    # Non-resume or untouched page after budget halt: skip remaining unstarted pages cleanly
                    if not prior_completed_keys:
                        remaining_branches = sum(
                            len(rem["branches"]) for rem in plan["pages"][p_idx + 1 :]
                        )
                        empty_branches += remaining_branches
                        break
                    continue
            elif pending_for_page:
                tasks = [
                    asyncio.create_task(
                        _run_branch_for_page(
                            p_id, root_id, p_arch, b_idx, b_plan, completed_results
                        )
                    )
                    for b_idx, b_plan in pending_for_page
                ]
                await _gather_branch_tasks(tasks)

            if completed_results:
                assembled_pages.append(
                    _assemble_page_dict(p_idx, p_plan, root_node, completed_results)
                )

            if partial_aborted:
                break

    if partial_aborted and (done_branches * 2 < total_branches or not assembled_pages):
        return (
            None,
            {},
            {
                "estimated_prompt_tokens": max(1, branch_token_stats["prompt_chars"] // 4),
                "estimated_completion_tokens": max(0, branch_token_stats["completion_chars"] // 4),
            },
            "cancelled",
        )

    pending_branch_list = [
        {
            "page_id": p["pageId"],
            "branch_id": b["branchId"],
            "title": b["title"],
            "page_span": b["pageSpan"],
        }
        for p in plan["pages"]
        for b in p["branches"]
        if f"{p['pageId']}:{b['branchId']}" not in completed_keys
    ]

    generation = {
        "provider_calls": budget.calls,
        "provider_failures": budget.failures,
        "budget_exhausted": budget.exhausted,
        "stage_timeouts": budget.stage_timeouts,
        "empty_branches": empty_branches,
        "fallback_branches": empty_branches,
        "pending_branches": len(pending_branch_list),
        "completed_branches": len(completed_keys),
        "model_nodes": model_nodes,
        "plan_fallback": arch_tokens.get("plan_fallback", 0),
    }
    if not model_nodes:
        await _emit("verification_report", generation)
        return None, generation, branch_token_stats, "error"

    if not partial_aborted:
        await _emit(
            "stage",
            {
                "stage": "verifying",
                "label": (
                    "正在校验公式、溯源与排版预算…"
                    if zh
                    else "Verifying formulas, citations & print layout…"
                ),
                "done_branches": done_branches,
                "total_branches": total_branches,
            },
        )

    # 4. Stage 3 Four Hard Gates
    sources_desc: list[dict[str, Any]] = [
        {
            "materialId": mid,
            "title": stage0.title,
            "role": "textbook",
            "authorityWeight": 1.0,
            "sourceSha256": stage0.source_sha256,
            "unitCount": stage0.unit_count,
        }
    ]
    for ex in stage0.extra_sources:
        emid = str(ex.get("material_id") or "").strip()
        if emid and emid != mid:
            erole = str(ex.get("role") or "notes")
            weight_map = {
                "textbook": 1.0,
                "past_exam": 0.9,
                "slides": 0.8,
                "mistakes": 0.75,
                "notes": 0.6,
            }
            sources_desc.append(
                {
                    "materialId": emid,
                    "role": erole if erole in weight_map else "notes",
                    "authorityWeight": weight_map.get(erole, 0.6),
                }
            )

    deck: dict[str, Any] = {
        "schemaVersion": "1.0.0",
        "deckId": deck_id,
        "title": stage0.title,
        "subjectId": stage0.subject_id,
        "language": stage0.language,
        "aiBaseRev": ai_base_rev,
        "materialRevision": stage0.material_revision,
        "sources": sources_desc,
        "atlasOverviewPageId": None,
        "pages": assembled_pages,
        "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
    }

    # Multi-source authority fusion BEFORE Gates 1-4 so injected formulas/anchors/examples are verified
    from deeptutor.reading.sheet_multisource import fuse_multisource_deck

    await asyncio.to_thread(
        fuse_multisource_deck,
        store,
        mid,
        deck,
        db_path=db_path,
        extra_sources=stage0.extra_sources,
        language=stage0.language,
    )

    # Gate 1: KaTeX syntax & micro-fix
    katex_summary = await asyncio.to_thread(apply_gate1_katex, deck, use_node_katex=use_node_katex)

    # Gate 2: Provenance grounding
    prov_summary = await asyncio.to_thread(apply_gate2_provenance, deck, stage0, store)

    # Gate 3: Global Visual Weight Normalizer
    apply_gate3_visual_weight(deck)

    # Gate 4: Page Budgeter & Cowan 4+-1 DP + Schema validation
    budget_trimmed = False
    original_candidates = [copy.deepcopy(pg) for pg in deck["pages"]]
    candidate_pages = list(deck["pages"])
    try:
        final_pages, overview_id, _split_triggered = budget_and_split_pages(
            candidate_pages, synthesize_overview=True
        )
    except ValueError:
        # Tier 2: try lossless rebalancing on the original aspectTarget first
        # (fixes single-chapter structural overflows without changing paper size).
        rebalanced_orig: list[dict[str, Any]] = []
        for pg in candidate_pages:
            rebalanced_orig.extend(_rebalance_page_for_budget(pg))
        try:
            final_pages, overview_id, _split_triggered = budget_and_split_pages(
                rebalanced_orig, synthesize_overview=True
            )
        except ValueError:
            # Tier 3: for dense multi-chapter full-book decks that exceed 24 A4 pages,
            # auto-upgrade a4_landscape -> a3_poster BEFORE ever dropping chapters.
            has_a4 = any(
                str(pg.get("aspectTarget") or DEFAULT_ASPECT_TARGET) == "a4_landscape"
                for pg in original_candidates
            )
            a3_candidates = (
                [
                    {**copy.deepcopy(pg), "aspectTarget": "a3_poster"}
                    if str(pg.get("aspectTarget") or DEFAULT_ASPECT_TARGET) == "a4_landscape"
                    else copy.deepcopy(pg)
                    for pg in original_candidates
                ]
                if has_a4
                else []
            )
            try:
                if not a3_candidates:
                    raise ValueError("non-a4 deck")
                final_pages, overview_id, _split_triggered = budget_and_split_pages(
                    a3_candidates, synthesize_overview=True
                )
            except ValueError:
                # Tier 3b: rebalance upgraded A3 pages (or original pages if already A3)
                # before last-resort trimming.
                rebalance_source = a3_candidates if a3_candidates else rebalanced_orig
                fallback_pages: list[dict[str, Any]] = []
                if a3_candidates:
                    for pg in rebalance_source:
                        fallback_pages.extend(_rebalance_page_for_budget(pg))
                else:
                    fallback_pages = rebalance_source
                while True:
                    try:
                        final_pages, overview_id, _split_triggered = budget_and_split_pages(
                            fallback_pages, synthesize_overview=True
                        )
                        break
                    except ValueError:
                        if len(fallback_pages) <= 1:
                            raise
                        fallback_pages.pop()
                        budget_trimmed = True
    deck["pages"] = final_pages
    deck["atlasOverviewPageId"] = overview_id

    if (
        enable_figures
        and stage0.is_pdf
        and not partial_aborted
        and not (cancel_event is not None and cancel_event.is_set())
        and budget.remaining_seconds() > 4.0
    ):
        try:
            from deeptutor.reading.figure_locator import attach_figures_to_deck
            from deeptutor.reading.knowledge_sheet import _deck_dir

            async def _emit_fig_page(pid: str, attachments: list[dict[str, Any]]) -> None:
                await _emit("figure_candidates", {"page_id": pid, "attachments": attachments})

            fig_deadline = asyncio.get_running_loop().time() + min(
                FIGURES_STAGE_TIMEOUT_SECONDS,
                max(4.0, budget.remaining_seconds()),
            )
            await _await_with_cancel(
                attach_figures_to_deck(
                    store,
                    mid,
                    deck,
                    deck_dir=_deck_dir(store, mid, deck_id),
                    enable_vlm=True,
                    on_page_candidates=_emit_fig_page,
                ),
                deadline=fig_deadline,
                cancel_event=cancel_event,
            )
        except asyncio.CancelledError:
            if cancel_event is not None and cancel_event.is_set():
                partial_aborted = True
            else:
                logger.warning("Figure locator cancelled/timed out for %s (%s)", mid, deck_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Figure locator failed or timed out for %s (%s): %s", mid, deck_id, exc)

    deck["verificationSummary"] = {
        **katex_summary,
        **prov_summary,
        "sympyCheckedCount": 0,
        "sympyFlaggedIds": [],
    }
    sympy_summary = await asyncio.to_thread(check_deck_sympy_safe, deck)
    deck = strip_fsrs_metrics(deck)
    from .sheet_budgeter import verify_budget

    verify_budget(deck["pages"])
    validate_deck_schema(deck)

    whitespace_avg = round(
        sum(
            float((p.get("budgetMetrics") or {}).get("whitespaceRatio") or 0.25)
            for p in final_pages
        )
        / max(1, len(final_pages)),
        3,
    )
    verification_report = {
        **generation,
        "budget_trimmed": bool(budget_trimmed),
        "katex_fixed_count": katex_summary["katexAutoFixed"],
        "katex_failed_ids": katex_summary["katexFailedIds"],
        "downgraded_anchors": prov_summary["downgradedToSynthesisCount"],
        "sympy_verified_count": int(sympy_summary.get("sympyCheckedCount") or 0),
        "whitespace_ratio": whitespace_avg,
    }
    if not partial_aborted:
        await _emit("verification_report", verification_report)

    token_usage = {
        "estimated_prompt_tokens": max(1, branch_token_stats["prompt_chars"] // 4),
        "estimated_completion_tokens": max(0, branch_token_stats["completion_chars"] // 4),
    }
    # Only mark status="partial" when there are genuinely incomplete/unresumed branches
    # or an actual abort/failure — never trap a 100%-completed deck (pending=0, empty=0)
    # in an un-resumable "continue unfinished branches" loop purely due to page-cap trimming.
    incomplete = (
        partial_aborted
        or bool(empty_branches)
        or bool(pending_branch_list)
        or bool(budget.failures)
        or bool(budget.exhausted)
    )
    status = "partial" if incomplete else "ready"
    if partial_state_out is not None and status == "partial":
        partial_state_out.clear()
        partial_state_out.update(
            {
                "version": 1,
                "material_revision": stage0.material_revision,
                "plan": plan,
                "completed_keys": sorted(completed_keys),
                "completed_branches": {
                    k: saved_branch_outputs[k]
                    for k in sorted(completed_keys)
                    if k in saved_branch_outputs
                },
                "pending_branches": pending_branch_list,
                "scope": stage0.resolved_scope,
                "preferred_archetype": effective_archetype,
                "aspect_target": effective_aspect_target,
                "language": language,
                "extra_sources": list(stage0.extra_sources),
            }
        )
    return deck, verification_report, token_usage, status
