"""Persistent in-place drill-down follow-up tree & bidirectional Markdown export service.

Manages local SQLite persistence for hierarchical /btw follow-up trees under
ReadingCompanion's FastAskThread, strict root->parent ancestor-chain context
assembly with budget guards, zero-LLM + metadata prerequisite concept extraction,
math-safe zero-bare-dollar streaming, and Obsidian/Logseq bidirectional Markdown
export with one-click Lucern Notebook saving.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Literal
import uuid

from deeptutor.services.llm import LLMConfigError, stream
from deeptutor.services.notebook.service import RecordType, get_notebook_manager
from deeptutor.services.path_service import get_path_service
from deeptutor.services.session import btw_service
from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)

# Depth & context budget guards (prevent token explosion & cache misses on deep drills)
DEPTH_ADVISORY_THRESHOLD = 3
MAX_DRILL_DEPTH = 6
DEFAULT_ANCESTOR_BUDGET_CHARS = 1400
DEFAULT_PER_ANCESTOR_CHARS = 260
MIN_PREREQ_COUNT = 2
MAX_PREREQ_COUNT = 4

_DRILL_STREAM_MAX_TOKENS = 420
_DRILL_STREAM_TIMEOUT_SEC = 14.5
_DRILL_REASONING_MAX_TOKENS = 4096
_DRILL_REASONING_TIMEOUT_SEC = 45.0
_DRILL_TEMPERATURE = 0.35
_DRILL_COALESCE_CHARS = 1
_DRILL_COALESCE_SEC = 0.0
_HIGH_OR_MED_EFFORTS = frozenset({"medium", "high", "xhigh", "max", "adaptive"})
_HYBRID_FAST_TOGGLE_MODEL_RE = re.compile(
    r"(?:deepseek-v4(?:\.\d+)?-flash|qwen3(?![-_]?embedding)(?!.*think))",
    re.IGNORECASE,
)

_ORIGINAL_STREAM = stream
_PROVISIONAL_SESSION_PREFIX = "reading-drill:"
_SCHEMA_INIT_LOCK = threading.Lock()
_INITIALIZED_DB_KEYS: set[tuple[str, int]] = set()

ActionKind = Literal[
    "root",
    "prereq",
    "drill",
    "counterexample",
    "plain",
    "formula_step",
    "custom",
]

NodeStatus = Literal["streaming", "ok", "no_llm_configured", "error"]
NodeSource = Literal["llm", "prebaked_offline", "fallback", "synced"]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def default_drill_tree_db_path() -> Path:
    """Return the default per-user SQLite path for persisted drill-tree nodes."""
    user_root = get_path_service().get_user_root()
    user_root.mkdir(parents=True, exist_ok=True)
    return user_root / "btw_drill_tree.sqlite3"


def _resolve_db_path(db_path: Path | str | None) -> Path:
    if db_path is not None:
        resolved = Path(db_path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved
    return default_drill_tree_db_path()


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DrillPrereqConcept:
    id: str
    label: str
    question: str

    def to_dict(self) -> dict[str, str]:
        return {"id": self.id, "label": self.label, "question": self.question}


@dataclass(frozen=True)
class DrillTreeNode:
    node_id: str
    parent_id: str | None
    session_id: str
    workspace_id: str
    material_id: str
    anchor_quote: str
    page_number: int | None
    question: str
    answer_markdown: str
    depth: int
    created_at: str
    updated_at: str
    action_kind: ActionKind = "drill"
    prereq_concepts: tuple[DrillPrereqConcept, ...] = ()
    status: NodeStatus = "ok"
    source: NodeSource = "llm"
    client_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "parent_id": self.parent_id,
            "session_id": self.session_id,
            "workspace_id": self.workspace_id,
            "material_id": self.material_id,
            "anchor_quote": self.anchor_quote,
            "page_number": self.page_number,
            "question": self.question,
            "answer_markdown": self.answer_markdown,
            "depth": self.depth,
            "action_kind": self.action_kind,
            "prereq_concepts": [c.to_dict() for c in self.prereq_concepts],
            "status": self.status,
            "source": self.source,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class AncestorContextResult:
    context_text: str
    depth: int
    ancestor_ids: tuple[str, ...]
    ancestor_count: int
    omitted_ancestors: int
    total_chars: int
    max_total_chars: int
    depth_advisory_triggered: bool
    depth_advisory_note: str
    ancestor_questions: tuple[str, ...] = ()

    def to_budget_dict(self) -> dict[str, Any]:
        return {
            "depth": self.depth,
            "ancestor_count": self.ancestor_count,
            "omitted_ancestors": self.omitted_ancestors,
            "total_chars": self.total_chars,
            "max_total_chars": self.max_total_chars,
            "depth_advisory_triggered": self.depth_advisory_triggered,
            "depth_advisory_note": self.depth_advisory_note,
            "max_depth": MAX_DRILL_DEPTH,
        }


@dataclass(frozen=True)
class DrillExportResult:
    filename: str
    markdown: str
    node_count: int
    max_depth: int
    concepts: tuple[str, ...]
    notebook_save: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Math Delimiter Balance & Zero-Bare-Dollar Streaming Guard
# ---------------------------------------------------------------------------

_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")


def _strip_code_for_math_scan(text: str) -> str:
    masked = _FENCED_CODE_RE.sub(" ", text)
    return _INLINE_CODE_RE.sub(" ", masked)


def _has_odd_backslashes_before(text: str, idx: int) -> bool:
    count = 0
    j = idx - 1
    while j >= 0 and text[j] == "\\":
        count += 1
        j -= 1
    return (count % 2) == 1


_CURRENCY_PROSE_WORDS = frozenset(
    {
        "and",
        "or",
        "to",
        "for",
        "of",
        "in",
        "on",
        "at",
        "by",
        "from",
        "with",
        "per",
        "each",
        "is",
        "are",
        "was",
        "were",
        "the",
        "if",
        "when",
        "then",
        "while",
        "but",
        "as",
        "than",
        "over",
        "under",
        "between",
        "about",
        "around",
        "into",
        "out",
        "up",
        "down",
        "only",
        "just",
        "now",
        "today",
        "more",
        "less",
    }
)


def _classify_currency_dollar(
    text: str,
    idx: int,
    *,
    streaming: bool = False,
) -> Literal["yes", "no", "pending"]:
    """Classify a '$' at ``idx`` as currency ('yes'), math ('no'), or mid-stream ambiguous ('pending')."""
    after = text[idx + 1 :]
    if not after:
        return "pending" if streaming else "no"
    m = re.match(r"(\d[\d,]*(?:\.\d+)?)", after)
    if not m:
        return "no"
    tail = after[m.end() :]
    # Immediately closed (or space-padded) numeric token like `$0$`, `$1$`, `$3.14$`, `$0 $` is inline math.
    if re.match(r"^\s*\$", tail):
        return "no"
    # While streaming, if digits (and optional trailing digits/dots/commas/spaces, or a short unit token
    # like ` mph` / `k` / `/month` / `/hr`) reach end of chunk, hold back so `$0$`, `$1, 2$`, `$30 mph$`,
    # and `$15/month$` are never prematurely emitted as bare currency before a closing `$` arrives.
    if streaming and (
        not tail
        or re.fullmatch(r"[\d,.\s]+", tail)
        or re.fullmatch(r"\s+[A-Za-z]{1,6}", tail)
        or re.fullmatch(r"[A-Za-z]{1,8}", tail)
        or re.fullmatch(r"/[A-Za-z]{1,12}", tail)
        or re.fullmatch(r"\s*[+\-*/]\s*", tail)
    ):
        return "pending"
    # Obvious currency patterns immediately following digits:
    # - ranges like `$10-$20` or `$10 - $20`
    # - rates like `$50/month`, `$10/hr` (multi-letter unit not immediately closed by `$`)
    # - plus thresholds like `$50+ for ...`, `$100+,`
    # - magnitude/currency suffixes like `$50k `, `$10M.`, `$100USD `
    if re.match(r"^\s*-\s*\$", tail):
        return "yes"
    if re.match(r"^/[A-Za-z]{2,}(?![A-Za-z]*\$)", tail):
        return "yes"
    if re.match(r"^[+-](?:[\s,.;:!?)\]\u4e00-\u9fff，。；：！？]|$)", tail):
        return "yes"
    if re.match(r"^(?:[kKmMbBtT]|[A-Za-z]{2,4})(?:[\s,.;:!?)\]\u4e00-\u9fff，。；：！？]|$)", tail):
        return "yes"
    # Digit immediately followed by a math variable/operator (e.g. `$2x$`, `$10^2$`, `$3+1$`) is math.
    # Closing `)` / `]` are deliberately excluded so parenthesized currency `($100)` / `[$50]` stays currency.
    if tail and re.match(r"^[A-Za-z\\^_{}=<>±×÷·+\-*/(\[]", tail):
        return "no"
    # Whitespace followed by a math operator while streaming (e.g. `$100` + ` + `) -> wait unless followed by another currency `$200`.
    if streaming and tail and re.match(r"^\s+[\\^_{}=<>±×÷·+\-*/]", tail):
        if re.match(r"^\s+[+\-*/]\s*\$", tail):
            return "yes"
        if re.fullmatch(r"\s+[+\-*/]\s*", tail):
            return "pending"
        return "no"
    # If there is another closing $ on the same line:
    # - math operators inside -> math (unless clearly currency arithmetic like `$100 + $200`)
    # - compact ASCII/numeric span (e.g. `$30 mph$`, `$1, 2$`) without trailing whitespace or prose
    #   connector words whose closing $ is at a real closing boundary -> math
    line_end = tail.find("\n")
    same_line = tail if line_end == -1 else tail[:line_end]
    next_dollar = same_line.find("$")
    if next_dollar >= 0:
        inner = m.group(1) + same_line[:next_dollar]
        after_close = same_line[next_dollar + 1 :]
        if re.search(r"[\\^_{}=<>±×÷·+\-*/]", inner):
            # `$100 + $200` or `$10 - $20`: trailing operator before `$` followed by digits is currency.
            if (
                re.search(r"[+\-*/]\s*$", inner)
                and after_close
                and after_close[0].isdigit()
            ):
                return "yes"
            return "no"
        if (
            len(inner) <= 24
            and not inner[-1:].isspace()
            and re.fullmatch(r"[\dA-Za-z,.\s;:]+", inner)
        ):
            words = [w.lower() for w in re.findall(r"[A-Za-z]+", inner)]
            if not any(w in _CURRENCY_PROSE_WORDS for w in words):
                if streaming and not after_close:
                    return "pending"
                if not after_close or re.match(r"^[\s\u4e00-\u9fff.,;:!?，。；：！？)）\]】」》]", after_close):
                    return "no"
    return "yes"


def _is_currency_dollar(text: str, idx: int) -> bool:
    """Detect obvious currency like '$100 ' or '$9.99,' that is not math."""
    return _classify_currency_dollar(text, idx, streaming=False) == "yes"


def count_unclosed_math_delimiters(text: str) -> int:
    """Count unclosed $, $$, \\(, or \\[ math delimiters outside code blocks."""
    cleaned = _strip_code_for_math_scan(str(text or ""))
    in_single = False
    in_double = False
    in_paren = False
    in_bracket = False
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if ch == "\\" and i + 1 < n and not _has_odd_backslashes_before(cleaned, i):
            nxt = cleaned[i + 1]
            if not in_single and not in_double and not in_bracket and nxt == "(" and not in_paren:
                in_paren = True
                i += 2
                continue
            if in_paren and nxt == ")":
                in_paren = False
                i += 2
                continue
            if not in_single and not in_double and not in_paren and nxt == "[" and not in_bracket:
                in_bracket = True
                i += 2
                continue
            if in_bracket and nxt == "]":
                in_bracket = False
                i += 2
                continue
            i += 2
            continue
        if ch == "$" and not _has_odd_backslashes_before(cleaned, i):
            if not in_single and not in_paren and not in_bracket and i + 1 < n and cleaned[i + 1] == "$":
                in_double = not in_double
                i += 2
                continue
            if not in_double and not in_paren and not in_bracket:
                if not in_single and _is_currency_dollar(cleaned, i):
                    i += 1
                    continue
                in_single = not in_single
                i += 1
                continue
        i += 1
    return int(in_single) + int(in_double) + int(in_paren) + int(in_bracket)


def balance_math_delimiters(text: str) -> str:
    """Normalize \\(...\\)/\\[...\\] and guarantee zero unclosed bare '$' delimiters."""
    raw = str(text or "")
    if not raw:
        return ""
    # Protect code spans while normalizing math delimiters
    code_slots: list[str] = []

    def _mask_code(m: re.Match[str]) -> str:
        idx = len(code_slots)
        code_slots.append(m.group(0))
        return f"\uE010CODE{idx}\uE011"

    masked = _FENCED_CODE_RE.sub(_mask_code, raw)
    masked = _INLINE_CODE_RE.sub(_mask_code, masked)

    # Stateful left-to-right scan: handles $...$, $$...$$, \(...\), \[...\] atomically
    # (consuming `\\` pairs so matrix linebreaks like `\( (a \\) + b \)` never split early),
    # tightens spaces ONLY inside genuine (open, close) math pairs so spaces between adjacent
    # formulas are never corrupted, and guarantees zero unclosed $, $$, \(, or \[ delimiters.
    out_parts: list[str] = []
    mode: Literal["text", "single", "double", "paren", "bracket"] = "text"
    math_buf: list[str] = []
    i = 0
    n = len(masked)
    while i < n:
        ch = masked[i]
        if ch == "\\" and i + 1 < n and not _has_odd_backslashes_before(masked, i):
            nxt = masked[i + 1]
            if mode == "text" and nxt == "(":
                mode = "paren"
                math_buf = []
                i += 2
                continue
            if mode == "paren" and nxt == ")":
                inner = "".join(math_buf).strip()
                if inner:
                    out_parts.append(f"${inner}$")
                mode = "text"
                math_buf = []
                i += 2
                continue
            if mode == "text" and nxt == "[":
                mode = "bracket"
                math_buf = []
                i += 2
                continue
            if mode == "bracket" and nxt == "]":
                inner = "".join(math_buf).strip()
                if inner:
                    out_parts.append(f"$${inner}$$")
                mode = "text"
                math_buf = []
                i += 2
                continue
            pair = ch + nxt
            if mode != "text":
                math_buf.append(pair)
            else:
                out_parts.append(pair)
            i += 2
            continue

        if ch == "$" and not _has_odd_backslashes_before(masked, i):
            if mode in ("text", "double") and i + 1 < n and masked[i + 1] == "$":
                if mode == "text":
                    mode = "double"
                    math_buf = []
                else:
                    inner = "".join(math_buf).strip()
                    if inner:
                        out_parts.append(f"$${inner}$$")
                    mode = "text"
                    math_buf = []
                i += 2
                continue
            if mode in ("text", "single"):
                if mode == "text":
                    if _is_currency_dollar(masked, i):
                        out_parts.append(ch)
                        i += 1
                        continue
                    mode = "single"
                    math_buf = []
                else:
                    inner = "".join(math_buf).strip()
                    if inner:
                        out_parts.append(f"${inner}$")
                    mode = "text"
                    math_buf = []
                i += 1
                continue

        if ch == "\n" and mode == "single":
            # Inline math shouldn't cross line breaks unclosed: drop orphan opening $
            out_parts.append("".join(math_buf))
            out_parts.append("\n")
            mode = "text"
            math_buf = []
            i += 1
            continue

        if mode != "text":
            math_buf.append(ch)
        else:
            out_parts.append(ch)
        i += 1

    if mode in ("single", "paren"):
        tail_expr = "".join(math_buf).strip()
        if tail_expr and re.search(r"[\\^_{}=()A-Za-z0-9]", tail_expr) and len(tail_expr) <= 120:
            out_parts.append(f"${tail_expr}$")
        elif tail_expr:
            out_parts.append(tail_expr)
    elif mode in ("double", "bracket"):
        tail_expr = "".join(math_buf).strip()
        if tail_expr and re.search(r"[\\^_{}=()A-Za-z0-9]", tail_expr) and len(tail_expr) <= 240:
            out_parts.append(f"$${tail_expr}$$")
        elif tail_expr:
            out_parts.append(tail_expr)

    result = "".join(out_parts)
    if code_slots:
        result = re.sub(
            r"\uE010CODE(\d+)\uE011",
            lambda m: code_slots[int(m.group(1))],
            result,
        )
    return result


class MathSafeStreamBuffer:
    """Streaming filter wrapping _FastStreamSplitter to guarantee 0 bare '$' flicker.

    Holds characters inside an active math span ($...$, $$...$$, \\(...\\), \\[...\\])
    or ambiguous numeric currency/math boundary ($0) until disambiguated, then emits the
    complete formula atomically. Preserves fenced & inline code spans verbatim.
    """

    _MAX_INLINE_HOLD = 360
    _MAX_DISPLAY_HOLD = 600

    def __init__(self) -> None:
        self._splitter = btw_service._FastStreamSplitter()
        self._mode: Literal["text", "single", "double", "paren", "bracket"] = "text"
        self._buf: str = ""
        self._in_fence: Literal["```", "~~~"] | None = None
        self._in_inline_code: bool = False

    @property
    def prereq_raw(self) -> str:
        return self._splitter.prereq_raw

    def _process(self, text: str, *, final: bool) -> str:
        s = self._buf + text
        self._buf = ""
        out: list[str] = []
        i = 0
        n = len(s)

        while i < n:
            if self._mode == "text":
                ch = s[i]

                # Fenced code block passthrough (never strip '$' inside code blocks)
                if self._in_fence is not None:
                    fence = self._in_fence
                    if ch == fence[0]:
                        rem = n - i
                        if rem < 3 and not final:
                            self._buf = s[i:]
                            break
                        if s.startswith(fence, i):
                            out.append(fence)
                            self._in_fence = None
                            i += 3
                            continue
                    out.append(ch)
                    i += 1
                    continue

                # Inline backtick code span passthrough
                if self._in_inline_code:
                    out.append(ch)
                    if ch == "`" or ch == "\n":
                        self._in_inline_code = False
                    i += 1
                    continue

                # Enter fenced or inline code span
                if ch == "`":
                    rem = n - i
                    if rem < 3 and not final and all(c == "`" for c in s[i:]):
                        self._buf = s[i:]
                        break
                    if s.startswith("```", i):
                        self._in_fence = "```"
                        out.append("```")
                        i += 3
                        continue
                    self._in_inline_code = True
                    out.append("`")
                    i += 1
                    continue
                if ch == "~":
                    rem = n - i
                    if rem < 3 and not final and all(c == "~" for c in s[i:]):
                        self._buf = s[i:]
                        break
                    if s.startswith("~~~", i):
                        self._in_fence = "~~~"
                        out.append("~~~")
                        i += 3
                        continue

                # Potential escape / LaTeX paren/bracket delimiter
                if ch == "\\" and not _has_odd_backslashes_before(s, i):
                    if i + 1 >= n:
                        if not final:
                            self._buf = "\\"
                            break
                        out.append(ch)
                        i += 1
                        continue
                    nxt = s[i + 1]
                    if nxt == "(":
                        self._mode = "paren"
                        self._buf = "\\("
                        i += 2
                        continue
                    if nxt == "[":
                        self._mode = "bracket"
                        self._buf = "\\["
                        i += 2
                        continue
                    out.append(ch)
                    out.append(nxt)
                    i += 2
                    continue

                if ch == "$" and not _has_odd_backslashes_before(s, i):
                    if i + 1 >= n and not final:
                        # Might be the first $ of $$ or `$0$` — wait for next chunk
                        self._buf = "$"
                        break
                    if i + 1 < n and s[i + 1] == "$":
                        self._mode = "double"
                        self._buf = "$$"
                        i += 2
                        continue
                    curr_state = _classify_currency_dollar(s, i, streaming=not final)
                    if curr_state == "pending":
                        # Ambiguous `$0` / `$100` at chunk edge: hold without switching mode yet
                        self._buf = s[i:]
                        break
                    if curr_state == "yes":
                        out.append(ch)
                        i += 1
                        continue
                    self._mode = "single"
                    self._buf = "$"
                    i += 1
                    continue

                out.append(ch)
                i += 1
                continue

            # Inside an active math span
            if self._mode == "single":
                ch = s[i]
                self._buf += ch
                i += 1
                if ch == "$" and len(self._buf) >= 2 and not _has_odd_backslashes_before(self._buf, len(self._buf) - 1):
                    inner = self._buf[1:-1].strip()
                    out.append(f"${inner}$" if inner else "")
                    self._buf = ""
                    self._mode = "text"
                    continue
                if ch == "\n" or len(self._buf) > self._MAX_INLINE_HOLD:
                    # Safety valve: avoid stalling stream on malformed orphan $
                    out.append(self._buf[1:])
                    self._buf = ""
                    self._mode = "text"
                    continue
                continue

            if self._mode == "double":
                ch = s[i]
                self._buf += ch
                i += 1
                if (
                    len(self._buf) >= 4
                    and self._buf.endswith("$$")
                    and not _has_odd_backslashes_before(self._buf, len(self._buf) - 2)
                ):
                    inner = self._buf[2:-2].strip()
                    out.append(f"$${inner}$$" if inner else "")
                    self._buf = ""
                    self._mode = "text"
                    continue
                if len(self._buf) > self._MAX_DISPLAY_HOLD:
                    out.append(self._buf[2:])
                    self._buf = ""
                    self._mode = "text"
                    continue
                continue

            if self._mode == "paren":
                ch = s[i]
                self._buf += ch
                i += 1
                if (
                    len(self._buf) >= 4
                    and self._buf.endswith("\\)")
                    and not _has_odd_backslashes_before(self._buf, len(self._buf) - 2)
                ):
                    inner = self._buf[2:-2].strip()
                    out.append(f"${inner}$" if inner else "")
                    self._buf = ""
                    self._mode = "text"
                    continue
                if len(self._buf) > self._MAX_INLINE_HOLD:
                    out.append(self._buf[2:])
                    self._buf = ""
                    self._mode = "text"
                    continue
                continue

            if self._mode == "bracket":
                ch = s[i]
                self._buf += ch
                i += 1
                if (
                    len(self._buf) >= 4
                    and self._buf.endswith("\\]")
                    and not _has_odd_backslashes_before(self._buf, len(self._buf) - 2)
                ):
                    inner = self._buf[2:-2].strip()
                    out.append(f"$${inner}$$" if inner else "")
                    self._buf = ""
                    self._mode = "text"
                    continue
                if len(self._buf) > self._MAX_DISPLAY_HOLD:
                    out.append(self._buf[2:])
                    self._buf = ""
                    self._mode = "text"
                    continue
                continue

        if final and self._buf:
            if self._mode == "single":
                inner = self._buf[1:].strip()
                out.append(f"${inner}$" if inner and re.search(r"[\\^_{}=()A-Za-z0-9]", inner) else inner)
            elif self._mode == "double":
                inner = self._buf[2:].strip()
                out.append(f"$${inner}$$" if inner and re.search(r"[\\^_{}=()A-Za-z0-9]", inner) else inner)
            elif self._mode == "paren":
                inner = self._buf[2:].strip()
                out.append(f"${inner}$" if inner and re.search(r"[\\^_{}=()A-Za-z0-9]", inner) else inner)
            elif self._mode == "bracket":
                inner = self._buf[2:].strip()
                out.append(f"$${inner}$$" if inner and re.search(r"[\\^_{}=()A-Za-z0-9]", inner) else inner)
            else:
                out.append(self._buf)
            self._buf = ""
            self._mode = "text"

        return "".join(out)

    def filter_visible(self, text: str) -> str:
        """Filter already-split visible prose/math chunks without re-running _FastStreamSplitter."""
        if not text:
            return ""
        return self._process(text, final=False)

    def flush_visible(self) -> str:
        """Flush buffered visible text directly without calling _FastStreamSplitter.flush()."""
        return self._process("", final=True)

    def feed(self, chunk: str) -> str:
        visible = self._splitter.feed(chunk)
        if not visible:
            return ""
        return self._process(visible, final=False)

    def flush(self) -> str:
        tail = self._splitter.flush()
        return self._process(tail, final=True)


# ---------------------------------------------------------------------------
# 0-LLM Prerequisite Concept Extractor (2-4 Concepts)
# ---------------------------------------------------------------------------

_CONCEPT_LEXICON: tuple[tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("拉格朗日", "中值定理", "lagrange", "mean value", "mvt", "罗尔", "rolle"),
        ("罗尔定理", "闭区间连续性与最值定理", r"导数与切线斜率 $f'(\xi)$", "费马引理"),
        ("Rolle's theorem", "Extreme value theorem on $[a,b]$", r"Tangent slope $f'(\xi)$", "Fermat's theorem"),
    ),
    (
        ("泰勒", "麦克劳林", "taylor", "maclaurin", "余项", "级数展开"),
        ("高阶导数", "拉格朗日余项", "幂级数收敛半径", "局部线性近似"),
        ("Higher-order derivatives", "Lagrange remainder", "Radius of convergence", "Local linear approximation"),
    ),
    (
        ("洛必达", "l'hopital", "l'hôpital", "未定式", "0/0", "无穷大比无穷大"),
        ("柯西中值定理", "无穷小量阶比较", "极限存在性判定", "泰勒等价代换"),
        ("Cauchy's mean value theorem", "Asymptotic infinitesimal order", "Limit existence test", "Taylor equivalence"),
    ),
    (
        ("特征值", "特征向量", "对角化", "eigen", "diagonaliz", "det(a", "相似矩阵"),
        ("线性变换与不变方向", r"特征方程 $\det(A-\lambda I)=0$", r"相似矩阵 $P\Lambda P^{-1}$", "代数重数与几何重数"),
        ("Invariant subspaces of $Av$", r"Characteristic equation $\det(A-\lambda I)=0$", r"Similarity $P\Lambda P^{-1}$", "Algebraic vs. geometric multiplicity"),
    ),
    (
        ("奇异值", "svd", "主成分", "pca", "正交分解", "谱定理"),
        ("对称矩阵谱分解", "正交矩阵与保距变换", "矩阵的秩与列空间", "最佳低秩逼近"),
        ("Spectral theorem", "Orthogonal matrices", "Matrix rank & column space", "Best low-rank approximation"),
    ),
    (
        ("中心极限定理", "central limit", "clt", "样本均值", "标准误", "大数定律"),
        ("独立同分布 (i.i.d.)", r"样本均值方差 $\sigma^2/n$", "标准化 $Z_n$ 与正态分布", "大数定律与收敛性"),
        ("i.i.d. random variables", r"Sample-mean variance $\sigma^2/n$", "Standardization $Z_n$", "Law of large numbers"),
    ),
    (
        ("贝叶斯", "bayes", "后验", "先验", "似然", "条件概率"),
        ("先验概率与基率", r"条件概率 $P(A\mid B)$", "全概率公式", "极大似然估计 (MLE)"),
        ("Prior & base rate", r"Conditional probability $P(A\mid B)$", "Law of total probability", "Maximum likelihood (MLE)"),
    ),
    (
        ("梯度", "反向传播", "backprop", "链式法则", "梯度下降", "hessian", "凸优化"),
        ("多元复合函数链式法则", "方向导数与梯度方向", "凸函数与局部最优", "学习率与步长稳定性"),
        ("Multivariable chain rule", "Directional derivative & gradient", "Convexity & local optima", "Step size & convergence"),
    ),
    (
        ("注意力", "attention", "transformer", "softmax", "self-attention", "multi-head", "qkv", "自注意力"),
        ("点积相似度与缩放 $\\sqrt{d_k}$", "Softmax 概率归一化", "位置编码 (Positional Encoding)", "多头投影子空间"),
        ("Scaled dot-product $\\sqrt{d_k}$", "Softmax normalization", "Positional encoding", "Multi-head subspaces"),
    ),
    (
        ("熵", "交叉熵", "kl散度", "信息论", "entropy", "kl divergence", "cross-entropy"),
        ("自信息量 $-\\log p(x)$", "香农熵与平均编码长度", "吉布斯不等式", "KL 散度的非对称性"),
        ("Self-information $-\\log p(x)$", "Shannon entropy", "Gibbs' inequality", "Asymmetry of KL divergence"),
    ),
    (
        ("傅里叶", "fourier", "频域", "频谱", "卷积", "拉普拉斯变换"),
        ("正交三角函数基", "欧拉公式 $e^{i\\theta}$", "时域卷积与频域乘积", "采样定理"),
        ("Orthogonal sinusoidal basis", "Euler's formula $e^{i\\theta}$", "Convolution theorem", "Sampling theorem"),
    ),
    (
        ("混杂", "因果", "do(", "confounder", "causal", "反事实", "工具变量"),
        ("相关与因果的区别", "混杂变量 $Z$", r"干预算子 $\operatorname{do}(X)$", "后门准则"),
        ("Correlation vs. causation", "Confounder $Z$", r"Intervention $\operatorname{do}(X)$", "Backdoor criterion"),
    ),
    (
        ("边际", "沉没成本", "marginal", "sunk cost", "弹性", "纳什均衡", "博弈"),
        ("沉没成本与机会成本", "边际收益 $MR$ 与边际成本 $MC$", "增量决策思维", "供需均衡与弹性"),
        ("Sunk vs. opportunity cost", "$MR$ vs. $MC$", "Incremental decision making", "Equilibrium & elasticity"),
    ),
    (
        ("热力学", "吉布斯", "化学平衡", "氧化还原", "gibbs", "enthalpy", "equilibrium"),
        ("焓变 $\\Delta H$ 与熵变 $\\Delta S$", "自发过程判据 $\\Delta G < 0$", "反应商 $Q$ 与平衡常数 $K$", "勒夏特列原理"),
        ("Enthalpy $\\Delta H$ & entropy $\\Delta S$", "Spontaneity $\\Delta G < 0$", "Reaction quotient $Q$ vs. $K$", "Le Chatelier's principle"),
    ),
    (
        ("动态规划", "时间复杂度", "np-hard", "np-complete", "递归", "贪心", "dynamic programming", "big-o"),
        ("最优子结构", "重叠子问题与记忆化", "状态转移方程", "渐近复杂度 $O(\\cdot)$"),
        ("Optimal substructure", "Overlapping subproblems", "State transition recurrence", "Asymptotic complexity $O(\\cdot)$"),
    ),
)

_GENERIC_TERM_STOPWORDS = frozenset(
    {
        "核心直觉",
        "直观理解",
        "总结",
        "结论",
        "注意",
        "例子",
        "反例",
        "关键",
        "提示",
        "步骤",
        "定义",
        "原因",
        "方法",
        "本质",
        "前提",
        "条件",
        "说明",
        "summary",
        "note",
        "example",
        "intuition",
        "takeaway",
        "conclusion",
        "step",
        "key",
        "answer",
        "reason",
        "tip",
    }
)

_BOLD_TERM_RE = re.compile(r"\*\*([^*\n]{2,36})\*\*")
_CJK_QUOTE_TERM_RE = re.compile(r"[「《]([^」》\n]{2,26})[」》]")
_EN_ACRONYM_TERM_RE = re.compile(
    r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}(?:\s+theorem|\s+lemma|\s+rule|\s+inequality|\s+matrix|\s+distribution)?)\b"
)


def _normalize_compare_key(label: str) -> str:
    stripped = re.sub(r"\$[^$]*\$", "", str(label or ""))
    stripped = re.sub(r"[\s\-_·.,，。；;:：()（）\[\]【】「」《》'\"`]+", "", stripped).lower()
    return stripped or str(label or "").strip().lower()


def _make_prereq_concept(idx: int, label: str, language: Literal["zh", "en"]) -> DrillPrereqConcept:
    clean = btw_service._sanitize_prereq_label(label)
    question = (
        f"请用大白话快速讲清前置概念「{clean}」，以及它和当前节点的直接联系。"
        if language == "zh"
        else f"Briefly explain the prerequisite concept '{clean}' in plain intuition and how it connects to this node."
    )
    return DrillPrereqConcept(id=f"prereq-{idx}", label=clean, question=question)


def _trigger_matches_haystack(trigger: str, haystack: str) -> bool:
    if trigger == "先验":
        # Avoid matching ordinary prose like "先验证" ("verify first") as Bayesian prior.
        return re.search(r"先验(?!证)", haystack) is not None
    if trigger.isascii() and trigger.isalpha() and len(trigger) <= 3:
        return re.search(rf"\b{re.escape(trigger)}\b", haystack) is not None
    return trigger in haystack


def extract_prereq_concepts(
    *,
    answer_markdown: str = "",
    question: str = "",
    anchor_quote: str = "",
    llm_raw_prereqs: str = "",
    existing_prereqs: list[dict[str, str]] | None = None,
    ancestor_questions: tuple[str, ...] = (),
    language: Literal["zh", "en"] = "zh",
    max_concepts: int = MAX_PREREQ_COUNT,
) -> list[DrillPrereqConcept]:
    """Extract 2-4 prerequisite concept pills prioritizing 0-LLM dictionary + answer metadata."""
    cap = max(MIN_PREREQ_COUNT, min(MAX_PREREQ_COUNT, int(max_concepts)))
    collected: list[str] = []
    seen_keys: set[str] = set()
    q_key = _normalize_compare_key(question)
    anchor_key = _normalize_compare_key(anchor_quote)
    ancestor_keys = tuple(_normalize_compare_key(aq) for aq in ancestor_questions if aq)

    def _is_self_topic(key: str) -> bool:
        if len(key) < 2:
            return False
        if anchor_key and len(anchor_key) >= 2 and (key == anchor_key or key in anchor_key or anchor_key in key):
            return True
        if q_key and len(key) >= 3 and (key == q_key or key in q_key):
            return True
        return False

    def _try_add(raw_label: str, *, allow_self: bool = False, from_prose: bool = False) -> None:
        if len(collected) >= cap:
            return
        clean = btw_service._sanitize_prereq_label(raw_label)
        if not clean or len(clean) < 2 or len(clean) > 64:
            return
        low = clean.lower()
        if low in _GENERIC_TERM_STOPWORDS:
            return
        # Skip labels that are just punctuation or bare numbers
        if not re.search(r"[A-Za-z\u4e00-\u9fff]", clean):
            return
        # Skip raw sentence fragments with terminal sentence punctuation
        if re.search(r"[。！？!?]", clean):
            return
        if from_prose:
            plain_no_math = re.sub(r"\$[^$]*\$", "", clean).strip()
            # Reject prose-extracted multi-clause quotes/sentences (e.g. 「两侧差商符号相反、极限必须… 」)
            if re.search(r"[，,、；;：:]", plain_no_math):
                return
            cjk_count = len(re.findall(r"[\u4e00-\u9fff]", plain_no_math))
            if cjk_count > 12 or len(plain_no_math) > 28:
                return
        key = _normalize_compare_key(clean)
        if not key or key in seen_keys:
            return
        # Prevent self-referential loops (e.g., node explaining "罗尔定理" suggesting "罗尔定理" again)
        if not allow_self and _is_self_topic(key):
            return
        if not allow_self and len(key) >= 3 and any(key in ak for ak in ancestor_keys) and len(collected) >= MIN_PREREQ_COUNT:
            return
        seen_keys.add(key)
        collected.append(clean)

    # 1. Existing / LLM metadata prereqs (highest precision when emitted)
    if existing_prereqs:
        for item in existing_prereqs:
            if isinstance(item, dict) and item.get("label"):
                _try_add(str(item["label"]))
    if llm_raw_prereqs:
        raw = str(llm_raw_prereqs).strip()
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    for entry in parsed:
                        if isinstance(entry, str):
                            _try_add(entry)
                        elif isinstance(entry, dict) and entry.get("label"):
                            _try_add(str(entry["label"]))
            except ValueError:
                pass
        for cand in btw_service._split_prereq_candidates(raw):
            _try_add(cand)

    # 2. 0-LLM curated academic dictionary matching (scrub local paths first so path segments never become concepts)
    safe_answer = sanitize_no_absolute_paths(answer_markdown) if answer_markdown else ""
    safe_q = sanitize_no_absolute_paths(question) if question else ""
    safe_anchor = sanitize_no_absolute_paths(anchor_quote) if anchor_quote else ""
    haystack = " ".join(part for part in (safe_q, safe_anchor, safe_answer) if part).lower()
    for triggers, zh_labels, en_labels in _CONCEPT_LEXICON:
        if any(_trigger_matches_haystack(t, haystack) for t in triggers):
            for lbl in (zh_labels if language == "zh" else en_labels):
                _try_add(lbl)
            if len(collected) >= cap:
                break

    # 3. 0-LLM lightweight term extraction from sanitized answer text (**bold**, 「term」, Proper Terms)
    if len(collected) < cap and safe_answer:
        for m in _BOLD_TERM_RE.finditer(safe_answer):
            _try_add(m.group(1), from_prose=True)
        for m in _CJK_QUOTE_TERM_RE.finditer(safe_answer):
            _try_add(m.group(1), from_prose=True)
        for m in _EN_ACRONYM_TERM_RE.finditer(safe_answer):
            _try_add(m.group(1), from_prose=True)

    # 4. Ensure at least MIN_PREREQ_COUNT pills with clean domain-neutral fallbacks
    if len(collected) < MIN_PREREQ_COUNT:
        fallbacks = (
            ("核心定义与前提条件", "几何与直观图像", "反例与适用边界")
            if language == "zh"
            else ("Core definition & hypotheses", "Geometric intuition", "Boundary & counterexample")
        )
        for lbl in fallbacks:
            _try_add(lbl, allow_self=True)

    return [_make_prereq_concept(idx + 1, lbl, language) for idx, lbl in enumerate(collected[:cap])]


# ---------------------------------------------------------------------------
# SQLite Schema & CRUD Operations
# ---------------------------------------------------------------------------

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS btw_drill_nodes (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id TEXT NOT NULL UNIQUE,
    parent_id TEXT NULL REFERENCES btw_drill_nodes(node_id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL DEFAULT '',
    material_id TEXT NOT NULL DEFAULT '',
    anchor_quote TEXT NOT NULL DEFAULT '',
    page_number INTEGER NULL,
    question TEXT NOT NULL,
    answer_markdown TEXT NOT NULL DEFAULT '',
    depth INTEGER NOT NULL DEFAULT 0,
    action_kind TEXT NOT NULL DEFAULT 'drill',
    prereq_concepts_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'ok',
    source TEXT NOT NULL DEFAULT 'llm',
    client_key TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_btw_drill_session
    ON btw_drill_nodes(session_id, workspace_id, seq);

CREATE INDEX IF NOT EXISTS idx_btw_drill_parent
    ON btw_drill_nodes(parent_id, seq);

CREATE UNIQUE INDEX IF NOT EXISTS idx_btw_drill_idempotency
    ON btw_drill_nodes(session_id, workspace_id, client_key)
    WHERE client_key IS NOT NULL AND client_key != '';
"""


def ensure_drill_tree_schema(db_path: Path | str | None = None) -> Path:
    """Create the drill-tree SQLite table and indexes if they do not exist."""
    resolved = _resolve_db_path(db_path)
    with _SCHEMA_INIT_LOCK:
        with open_sqlite(resolved, row_factory=sqlite3.Row) as conn:
            conn.executescript(_SCHEMA_SQL)
        try:
            st = resolved.stat()
            _INITIALIZED_DB_KEYS.add((str(resolved.resolve()), st.st_ino))
        except OSError:
            pass
    return resolved


def _ensure_schema_cached(db_path: Path | str | None = None) -> Path:
    """Ensure schema once per database inode so read/write queries avoid per-call DDL locks."""
    resolved = _resolve_db_path(db_path)
    try:
        st = resolved.stat()
        if st.st_size > 0 and (str(resolved.resolve()), st.st_ino) in _INITIALIZED_DB_KEYS:
            return resolved
    except OSError:
        pass
    return ensure_drill_tree_schema(resolved)


def _rebind_provisional_session_in_conn(
    conn: sqlite3.Connection,
    *,
    from_session_id: str,
    to_session_id: str,
    workspace_id: str,
) -> int:
    """Atomically migrate a provisional ``reading-drill:*`` tree into a bound session in the same workspace."""
    if not from_session_id.startswith(_PROVISIONAL_SESSION_PREFIX):
        return 0
    if from_session_id == to_session_id:
        return 0
    rows = conn.execute(
        """
        SELECT node_id, client_key FROM btw_drill_nodes
        WHERE session_id = ? AND workspace_id = ?
        ORDER BY seq ASC
        """,
        (from_session_id, workspace_id),
    ).fetchall()
    if not rows:
        return 0
    existing_keys = {
        str(r["client_key"])
        for r in conn.execute(
            """
            SELECT client_key FROM btw_drill_nodes
            WHERE session_id = ? AND workspace_id = ? AND client_key IS NOT NULL AND client_key != ''
            """,
            (to_session_id, workspace_id),
        ).fetchall()
    }
    now_iso = _utc_now_iso()
    moved = 0
    for row in rows:
        nid = str(row["node_id"])
        ck = str(row["client_key"]) if row["client_key"] else None
        if ck and ck in existing_keys:
            conn.execute(
                "UPDATE btw_drill_nodes SET session_id = ?, client_key = NULL, updated_at = ? WHERE node_id = ?",
                (to_session_id, now_iso, nid),
            )
        else:
            conn.execute(
                "UPDATE btw_drill_nodes SET session_id = ?, updated_at = ? WHERE node_id = ?",
                (to_session_id, now_iso, nid),
            )
            if ck:
                existing_keys.add(ck)
        moved += 1
    return moved


def _row_to_node(row: sqlite3.Row) -> DrillTreeNode:
    prereqs: list[DrillPrereqConcept] = []
    try:
        raw_list = json.loads(row["prereq_concepts_json"] or "[]")
        if isinstance(raw_list, list):
            for idx, item in enumerate(raw_list[:MAX_PREREQ_COUNT]):
                if isinstance(item, dict) and item.get("label"):
                    prereqs.append(
                        DrillPrereqConcept(
                            id=str(item.get("id") or f"prereq-{idx + 1}"),
                            label=str(item["label"]),
                            question=str(item.get("question") or item["label"]),
                        )
                    )
    except ValueError:
        prereqs = []

    raw_page = row["page_number"]
    page_num = int(raw_page) if raw_page is not None else None
    return DrillTreeNode(
        node_id=str(row["node_id"]),
        parent_id=str(row["parent_id"]) if row["parent_id"] is not None else None,
        session_id=str(row["session_id"]),
        workspace_id=str(row["workspace_id"] or ""),
        material_id=str(row["material_id"] or ""),
        anchor_quote=str(row["anchor_quote"] or ""),
        page_number=page_num,
        question=str(row["question"]),
        answer_markdown=str(row["answer_markdown"] or ""),
        depth=int(row["depth"]),
        action_kind=str(row["action_kind"] or "drill"),  # type: ignore[arg-type]
        prereq_concepts=tuple(prereqs),
        status=str(row["status"] or "ok"),  # type: ignore[arg-type]
        source=str(row["source"] or "llm"),  # type: ignore[arg-type]
        client_key=str(row["client_key"]) if row["client_key"] else None,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _derive_natural_client_key(
    *,
    parent_id: str | None,
    action_kind: str,
    question: str,
    anchor_quote: str,
) -> str:
    q_norm = " ".join(question.split()).strip().lower()
    a_norm = " ".join(anchor_quote.split()).strip().lower()
    digest = hashlib.sha256(f"{parent_id or 'ROOT'}|{action_kind}|{q_norm}|{a_norm}".encode("utf-8")).hexdigest()
    return f"auto:{digest[:32]}"


def create_drill_node(
    *,
    session_id: str,
    question: str,
    workspace_id: str = "",
    material_id: str = "",
    parent_id: str | None = None,
    anchor_quote: str = "",
    page_number: int | None = None,
    answer_markdown: str = "",
    action_kind: ActionKind = "drill",
    prereq_concepts: list[dict[str, str]] | list[DrillPrereqConcept] | None = None,
    status: NodeStatus = "ok",
    source: NodeSource = "llm",
    client_key: str | None = None,
    allow_duplicate: bool = False,
    node_id: str | None = None,
    language: Literal["zh", "en"] = "zh",
    db_path: Path | str | None = None,
) -> tuple[DrillTreeNode, bool]:
    """Create a persisted drill-tree node idempotently.

    Returns ``(node, created)`` where ``created`` is False when an idempotent
    collision (explicit ``client_key``, explicit ``node_id``, or identical sibling
    when ``allow_duplicate=False``) resolves to an existing persisted node.
    """
    clean_sid = str(session_id or "").strip()
    if not clean_sid:
        raise ValueError("session_id must not be empty")
    clean_q = str(question or "").strip()
    if not clean_q:
        raise ValueError("question must not be empty")
    clean_ws = str(workspace_id or "").strip()
    clean_mid = str(material_id or "").strip()
    clean_parent = str(parent_id or "").strip() or None
    clean_anchor = str(anchor_quote or "").strip()[:1200]
    clean_answer = balance_math_delimiters(str(answer_markdown or "").strip())
    norm_page = int(page_number) if isinstance(page_number, int) and not isinstance(page_number, bool) and page_number >= 1 else None

    effective_client_key: str | None
    if client_key is not None and str(client_key).strip():
        effective_client_key = str(client_key).strip()[:128]
    elif not allow_duplicate:
        effective_client_key = _derive_natural_client_key(
            parent_id=clean_parent,
            action_kind=action_kind,
            question=clean_q,
            anchor_quote=clean_anchor,
        )
    else:
        effective_client_key = None

    resolved = _ensure_schema_cached(db_path)

    with open_sqlite(resolved, row_factory=sqlite3.Row) as conn:
        # 1. Fast idempotency check by client_key or explicit node_id
        if effective_client_key:
            existing = conn.execute(
                """
                SELECT * FROM btw_drill_nodes
                WHERE session_id = ? AND workspace_id = ? AND client_key = ?
                """,
                (clean_sid, clean_ws, effective_client_key),
            ).fetchone()
            if existing is not None:
                return _row_to_node(existing), False

        if node_id and str(node_id).strip():
            existing_by_id = conn.execute(
                "SELECT * FROM btw_drill_nodes WHERE node_id = ?",
                (str(node_id).strip(),),
            ).fetchone()
            if existing_by_id is not None:
                existing_sid = str(existing_by_id["session_id"])
                existing_ws = str(existing_by_id["workspace_id"] or "")
                if existing_ws == clean_ws and existing_sid != clean_sid and existing_sid.startswith(_PROVISIONAL_SESSION_PREFIX):
                    _rebind_provisional_session_in_conn(
                        conn,
                        from_session_id=existing_sid,
                        to_session_id=clean_sid,
                        workspace_id=clean_ws,
                    )
                    rebound = conn.execute(
                        "SELECT * FROM btw_drill_nodes WHERE node_id = ?",
                        (str(node_id).strip(),),
                    ).fetchone()
                    if rebound is not None:
                        return _row_to_node(rebound), False
                if existing_sid != clean_sid or existing_ws != clean_ws:
                    raise ValueError("node_id belongs to a different session or workspace")
                return _row_to_node(existing_by_id), False

        # 2. Validate parent_id ownership and compute depth server-side
        depth = 0
        if clean_parent is not None:
            parent_row = conn.execute(
                """
                SELECT node_id, session_id, workspace_id, depth, page_number, material_id
                FROM btw_drill_nodes
                WHERE node_id = ?
                """,
                (clean_parent,),
            ).fetchone()
            if parent_row is None:
                raise ValueError(f"parent_id not found: {clean_parent}")
            parent_sid = str(parent_row["session_id"])
            parent_ws = str(parent_row["workspace_id"] or "")
            if parent_ws == clean_ws and parent_sid != clean_sid and parent_sid.startswith(_PROVISIONAL_SESSION_PREFIX):
                _rebind_provisional_session_in_conn(
                    conn,
                    from_session_id=parent_sid,
                    to_session_id=clean_sid,
                    workspace_id=clean_ws,
                )
                parent_sid = clean_sid
            if parent_sid != clean_sid or parent_ws != clean_ws:
                raise ValueError("parent_id does not belong to the target session/workspace")
            depth = int(parent_row["depth"]) + 1
            if depth > MAX_DRILL_DEPTH:
                raise ValueError(f"maximum drill depth ({MAX_DRILL_DEPTH}) exceeded")
            if norm_page is None and parent_row["page_number"] is not None:
                norm_page = int(parent_row["page_number"])
            if not clean_mid and parent_row["material_id"]:
                clean_mid = str(parent_row["material_id"])

        # 3. Prepare prerequisite concepts JSON
        prereq_dicts: list[dict[str, str]] = []
        if prereq_concepts:
            for idx, item in enumerate(prereq_concepts[:MAX_PREREQ_COUNT]):
                if isinstance(item, DrillPrereqConcept):
                    prereq_dicts.append(item.to_dict())
                elif isinstance(item, dict) and item.get("label"):
                    clean_lbl = btw_service._sanitize_prereq_label(str(item["label"]))
                    if clean_lbl:
                        prereq_dicts.append(
                            {
                                "id": str(item.get("id") or f"prereq-{idx + 1}"),
                                "label": clean_lbl,
                                "question": str(item.get("question") or clean_lbl),
                            }
                        )
        elif clean_answer and status == "ok":
            extracted = extract_prereq_concepts(
                answer_markdown=clean_answer,
                question=clean_q,
                anchor_quote=clean_anchor,
                language=language,
            )
            prereq_dicts = [c.to_dict() for c in extracted]

        final_node_id = str(node_id or "").strip() or f"dn_{uuid.uuid4().hex[:16]}"
        now_iso = _utc_now_iso()

        try:
            conn.execute(
                """
                INSERT INTO btw_drill_nodes (
                    node_id, parent_id, session_id, workspace_id, material_id,
                    anchor_quote, page_number, question, answer_markdown, depth,
                    action_kind, prereq_concepts_json, status, source, client_key,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    final_node_id,
                    clean_parent,
                    clean_sid,
                    clean_ws,
                    clean_mid,
                    clean_anchor,
                    norm_page,
                    clean_q,
                    clean_answer,
                    depth,
                    action_kind,
                    json.dumps(prereq_dicts, ensure_ascii=False),
                    status,
                    source,
                    effective_client_key,
                    now_iso,
                    now_iso,
                ),
            )
            inserted = conn.execute(
                "SELECT * FROM btw_drill_nodes WHERE node_id = ?",
                (final_node_id,),
            ).fetchone()
            assert inserted is not None
            return _row_to_node(inserted), True
        except sqlite3.IntegrityError:
            # Concurrent race on unique (session_id, workspace_id, client_key) or node_id
            if effective_client_key:
                raced = conn.execute(
                    """
                    SELECT * FROM btw_drill_nodes
                    WHERE session_id = ? AND workspace_id = ? AND client_key = ?
                    """,
                    (clean_sid, clean_ws, effective_client_key),
                ).fetchone()
                if raced is not None:
                    return _row_to_node(raced), False
            raced_by_id = conn.execute(
                "SELECT * FROM btw_drill_nodes WHERE node_id = ?",
                (final_node_id,),
            ).fetchone()
            if raced_by_id is not None:
                if (
                    str(raced_by_id["session_id"]) != clean_sid
                    or str(raced_by_id["workspace_id"] or "") != clean_ws
                ):
                    raise ValueError("node_id belongs to a different session or workspace")
                return _row_to_node(raced_by_id), False
            raise


def get_drill_node(
    node_id: str,
    *,
    session_id: str | None = None,
    workspace_id: str | None = None,
    db_path: Path | str | None = None,
) -> DrillTreeNode | None:
    clean_id = str(node_id or "").strip()
    if not clean_id:
        return None
    resolved = _ensure_schema_cached(db_path)
    with open_sqlite(resolved, row_factory=sqlite3.Row) as conn:
        row = conn.execute(
            "SELECT * FROM btw_drill_nodes WHERE node_id = ?",
            (clean_id,),
        ).fetchone()
    if row is None:
        return None
    node = _row_to_node(row)
    if session_id is not None and node.session_id != str(session_id).strip():
        return None
    if workspace_id is not None and node.workspace_id != str(workspace_id).strip():
        return None
    return node


def list_drill_nodes(
    session_id: str,
    *,
    workspace_id: str = "",
    material_id: str | None = None,
    db_path: Path | str | None = None,
) -> list[DrillTreeNode]:
    clean_sid = str(session_id or "").strip()
    if not clean_sid:
        return []
    clean_ws = str(workspace_id or "").strip()
    resolved = _ensure_schema_cached(db_path)
    with open_sqlite(resolved, row_factory=sqlite3.Row) as conn:
        if material_id is not None and str(material_id).strip():
            rows = conn.execute(
                """
                SELECT * FROM btw_drill_nodes
                WHERE session_id = ? AND workspace_id = ? AND (material_id = ? OR material_id = '')
                ORDER BY seq ASC
                """,
                (clean_sid, clean_ws, str(material_id).strip()),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM btw_drill_nodes
                WHERE session_id = ? AND workspace_id = ?
                ORDER BY seq ASC
                """,
                (clean_sid, clean_ws),
            ).fetchall()
    return [_row_to_node(row) for row in rows]


def update_drill_node(
    node_id: str,
    *,
    answer_markdown: str | None = None,
    prereq_concepts: list[DrillPrereqConcept] | list[dict[str, str]] | None = None,
    status: NodeStatus | None = None,
    source: NodeSource | None = None,
    page_number: int | None = None,
    db_path: Path | str | None = None,
) -> DrillTreeNode | None:
    clean_id = str(node_id or "").strip()
    if not clean_id:
        return None
    resolved = _ensure_schema_cached(db_path)
    sets: list[str] = ["updated_at = ?"]
    params: list[Any] = [_utc_now_iso()]

    if answer_markdown is not None:
        sets.append("answer_markdown = ?")
        params.append(balance_math_delimiters(str(answer_markdown)))
    if prereq_concepts is not None:
        serialized = [
            c.to_dict() if isinstance(c, DrillPrereqConcept) else dict(c)
            for c in prereq_concepts[:MAX_PREREQ_COUNT]
        ]
        sets.append("prereq_concepts_json = ?")
        params.append(json.dumps(serialized, ensure_ascii=False))
    if status is not None:
        sets.append("status = ?")
        params.append(status)
    if source is not None:
        sets.append("source = ?")
        params.append(source)
    if page_number is not None and page_number >= 1:
        sets.append("page_number = ?")
        params.append(int(page_number))

    params.append(clean_id)
    with open_sqlite(resolved, row_factory=sqlite3.Row) as conn:
        cur = conn.execute(
            f"UPDATE btw_drill_nodes SET {', '.join(sets)} WHERE node_id = ?",
            tuple(params),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM btw_drill_nodes WHERE node_id = ?",
            (clean_id,),
        ).fetchone()
    return _row_to_node(row) if row is not None else None


def delete_drill_node(
    node_id: str,
    *,
    session_id: str | None = None,
    workspace_id: str | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Delete a node and all of its descendants; returns total deleted rows."""
    clean_id = str(node_id or "").strip()
    if not clean_id:
        return 0
    resolved = _ensure_schema_cached(db_path)
    with open_sqlite(resolved, row_factory=sqlite3.Row) as conn:
        target = conn.execute(
            "SELECT node_id, session_id, workspace_id FROM btw_drill_nodes WHERE node_id = ?",
            (clean_id,),
        ).fetchone()
        if target is None:
            return 0
        if session_id is not None and str(target["session_id"]) != str(session_id).strip():
            return 0
        if workspace_id is not None and str(target["workspace_id"] or "") != str(workspace_id).strip():
            return 0
        subtree_rows = conn.execute(
            """
            WITH RECURSIVE sub(nid) AS (
                SELECT node_id FROM btw_drill_nodes WHERE node_id = ?
                UNION ALL
                SELECT c.node_id FROM btw_drill_nodes c
                JOIN sub s ON c.parent_id = s.nid
            )
            SELECT nid FROM sub
            """,
            (clean_id,),
        ).fetchall()
        ids = [str(r["nid"]) for r in subtree_rows]
        if not ids:
            return 0
        # Delete children deepest-first so SQLite rowcount counts every node accurately
        # even with PRAGMA foreign_keys=ON and ON DELETE CASCADE.
        deleted_total = 0
        for nid in reversed(ids):
            cur = conn.execute("DELETE FROM btw_drill_nodes WHERE node_id = ?", (nid,))
            deleted_total += int(cur.rowcount)
        return deleted_total


def clear_session_drill_tree(
    session_id: str,
    *,
    workspace_id: str = "",
    db_path: Path | str | None = None,
) -> int:
    clean_sid = str(session_id or "").strip()
    if not clean_sid:
        return 0
    clean_ws = str(workspace_id or "").strip()
    resolved = _ensure_schema_cached(db_path)
    with open_sqlite(resolved, row_factory=sqlite3.Row) as conn:
        count_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM btw_drill_nodes WHERE session_id = ? AND workspace_id = ?",
            (clean_sid, clean_ws),
        ).fetchone()
        existing_count = int(count_row["cnt"]) if count_row is not None else 0
        if existing_count == 0:
            return 0
        conn.execute(
            "DELETE FROM btw_drill_nodes WHERE session_id = ? AND workspace_id = ?",
            (clean_sid, clean_ws),
        )
        return existing_count


def get_ancestor_chain(
    node_id: str,
    *,
    session_id: str | None = None,
    workspace_id: str | None = None,
    db_path: Path | str | None = None,
) -> list[DrillTreeNode]:
    """Return strict root -> ... -> node lineage with cycle protection."""
    clean_id = str(node_id or "").strip()
    if not clean_id:
        return []
    resolved = _ensure_schema_cached(db_path)
    chain: list[DrillTreeNode] = []
    visited: set[str] = set()
    cur_id: str | None = clean_id
    with open_sqlite(resolved, row_factory=sqlite3.Row) as conn:
        while cur_id and cur_id not in visited and len(chain) <= MAX_DRILL_DEPTH + 4:
            visited.add(cur_id)
            row = conn.execute(
                "SELECT * FROM btw_drill_nodes WHERE node_id = ?",
                (cur_id,),
            ).fetchone()
            if row is None:
                break
            node = _row_to_node(row)
            if session_id is not None and node.session_id != str(session_id).strip():
                break
            if workspace_id is not None and node.workspace_id != str(workspace_id).strip():
                break
            chain.append(node)
            cur_id = node.parent_id
    chain.reverse()
    return chain


def build_nested_tree(nodes: list[DrillTreeNode]) -> list[dict[str, Any]]:
    """Build JSON-serializable nested tree dicts from flat ordered nodes."""
    by_id: dict[str, dict[str, Any]] = {}
    for node in nodes:
        entry = node.to_dict()
        entry["children"] = []
        by_id[node.node_id] = entry

    roots: list[dict[str, Any]] = []
    for node in nodes:
        entry = by_id[node.node_id]
        if node.parent_id and node.parent_id in by_id:
            by_id[node.parent_id]["children"].append(entry)
        else:
            roots.append(entry)
    return roots


# ---------------------------------------------------------------------------
# Multi-Layer Anti-Explosion Ancestor Context Assembly
# ---------------------------------------------------------------------------


def _find_open_math_span_start(text: str) -> int:
    """Return the start index of any unclosed $, $$, \\(, or \\[ span in ``text``, or -1 if balanced."""
    open_kind: Literal["single", "double", "paren", "bracket"] | None = None
    open_idx = -1
    in_inline_code = False
    fence: Literal["```", "~~~"] | None = None
    i = 0
    n = len(text)
    while i < n:
        if not in_inline_code:
            if fence is None and (text.startswith("```", i) or text.startswith("~~~", i)):
                fence = "```" if text.startswith("```", i) else "~~~"
                i += 3
                continue
            if fence is not None and text.startswith(fence, i):
                fence = None
                i += 3
                continue
        if fence is not None:
            i += 1
            continue
        if text[i] == "`":
            in_inline_code = not in_inline_code
            i += 1
            continue
        if in_inline_code:
            if text[i] == "\n":
                in_inline_code = False
            i += 1
            continue

        ch = text[i]
        if ch == "\\" and i + 1 < n and not _has_odd_backslashes_before(text, i):
            nxt = text[i + 1]
            if open_kind is None and nxt == "(":
                open_kind = "paren"
                open_idx = i
                i += 2
                continue
            if open_kind == "paren" and nxt == ")":
                open_kind = None
                open_idx = -1
                i += 2
                continue
            if open_kind is None and nxt == "[":
                open_kind = "bracket"
                open_idx = i
                i += 2
                continue
            if open_kind == "bracket" and nxt == "]":
                open_kind = None
                open_idx = -1
                i += 2
                continue
            i += 2
            continue

        if ch == "$" and not _has_odd_backslashes_before(text, i):
            if open_kind is None:
                if i + 1 < n and text[i + 1] == "$":
                    open_kind = "double"
                    open_idx = i
                    i += 2
                    continue
                if _is_currency_dollar(text, i):
                    i += 1
                    continue
                open_kind = "single"
                open_idx = i
                i += 1
                continue
            if open_kind == "double" and i + 1 < n and text[i + 1] == "$":
                open_kind = None
                open_idx = -1
                i += 2
                continue
            if open_kind == "single":
                open_kind = None
                open_idx = -1
                i += 1
                continue

        if ch == "\n" and open_kind == "single":
            open_kind = None
            open_idx = -1
        i += 1

    return open_idx if open_kind is not None else -1


def _math_safe_truncate(text: str, max_chars: int) -> str:
    """Truncate text cleanly without slicing inside a $...$, $$...$$, \\(...\\), or \\[...\\] span."""
    clean = " ".join(str(text or "").split()).strip()
    if max_chars <= 0:
        return ""
    if len(clean) <= max_chars:
        return clean
    if max_chars <= 4:
        return clean[:max_chars]

    limit = max_chars - 1  # reserve 1 char for ellipsis
    candidate = clean[:limit]
    # Back off strictly before the opening delimiter of any unclosed math span
    # (never bisecting `$$`, chopping a prior closed `$a=1$`, or landing on `\$`).
    open_idx = _find_open_math_span_start(candidate)
    if open_idx >= 0:
        candidate = candidate[:open_idx].rstrip()
    # Trim trailing dangling backslash(es) that could escape the ellipsis or a delimiter
    candidate = candidate.rstrip("\\").rstrip()
    if count_unclosed_math_delimiters(candidate) > 0:
        candidate = balance_math_delimiters(candidate)
        if len(candidate) > limit:
            candidate = candidate[:limit].rstrip("\\").rstrip()
            open_idx2 = _find_open_math_span_start(candidate)
            if open_idx2 >= 0:
                candidate = candidate[:open_idx2].rstrip()
    if not candidate:
        return "…"
    return f"{candidate}…"


def assemble_ancestor_context(
    *,
    parent_id: str | None,
    session_id: str,
    workspace_id: str = "",
    language: Literal["zh", "en"] = "zh",
    max_total_chars: int = DEFAULT_ANCESTOR_BUDGET_CHARS,
    per_ancestor_chars: int = DEFAULT_PER_ANCESTOR_CHARS,
    db_path: Path | str | None = None,
) -> AncestorContextResult:
    """Assemble strictly bounded root->parent context without sibling pollution.

    Guarantees:
    - Walks ONLY the active ancestor lineage (never loads sibling/unrelated subtrees).
    - Strictly enforces ``len(context_text) <= max_total_chars``.
    - Prioritizes root anchor + immediate parent when intermediate ancestors exceed budget.
    - Never slices inside an inline or display KaTeX span.
    """
    budget = max(160, int(max_total_chars))
    if not parent_id:
        return AncestorContextResult(
            context_text="",
            depth=0,
            ancestor_ids=(),
            ancestor_count=0,
            omitted_ancestors=0,
            total_chars=0,
            max_total_chars=budget,
            depth_advisory_triggered=False,
            depth_advisory_note="",
        )

    chain = get_ancestor_chain(
        parent_id,
        session_id=session_id,
        workspace_id=workspace_id,
        db_path=db_path,
    )
    if not chain:
        clean_sid = str(session_id or "").strip()
        clean_ws = str(workspace_id or "").strip()
        provisional_node = get_drill_node(parent_id, workspace_id=clean_ws, db_path=db_path)
        if (
            provisional_node is not None
            and provisional_node.session_id.startswith(_PROVISIONAL_SESSION_PREFIX)
            and provisional_node.session_id != clean_sid
            and clean_sid
        ):
            resolved = _ensure_schema_cached(db_path)
            with open_sqlite(resolved, row_factory=sqlite3.Row) as conn:
                _rebind_provisional_session_in_conn(
                    conn,
                    from_session_id=provisional_node.session_id,
                    to_session_id=clean_sid,
                    workspace_id=clean_ws,
                )
            chain = get_ancestor_chain(
                parent_id,
                session_id=clean_sid,
                workspace_id=clean_ws,
                db_path=db_path,
            )
    if not chain:
        raise ValueError(f"parent_id not found in session: {parent_id}")

    next_depth = len(chain)
    if next_depth > MAX_DRILL_DEPTH:
        raise ValueError(f"maximum drill depth ({MAX_DRILL_DEPTH}) exceeded")

    advisory_triggered = next_depth >= DEPTH_ADVISORY_THRESHOLD
    advisory_note = ""
    if advisory_triggered:
        advisory_note = (
            f"当前已钻取至第 {next_depth} 层，请紧扣当前子问题并回扣根节点主线，避免无限发散。"
            if language == "zh"
            else f"Drill depth is now L{next_depth}; answer concisely and tie back to the root question without drifting."
        )

    # Reserve room for header + advisory note
    header = "钻取父链上下文（根→父）：" if language == "zh" else "Drill ancestor chain (root -> parent):"
    reserved = len(header) + 1 + (len(advisory_note) + 1 if advisory_note else 0)
    avail = max(80, budget - reserved)

    def _format_node_line(node: DrillTreeNode, q_cap: int, a_cap: int) -> str:
        p_tag = f"[p.{node.page_number}] " if node.page_number else ""
        q_part = _math_safe_truncate(node.question, q_cap)
        a_part = _math_safe_truncate(node.answer_markdown, a_cap)
        if a_part:
            return f"[L{node.depth}] {p_tag}Q:{q_part} | A:{a_part}"
        return f"[L{node.depth}] {p_tag}Q:{q_part}"

    # Allocate budgets: give immediate parent 45% of available space, root 30%, middle split remaining
    n_anc = len(chain)
    omitted = 0
    selected_nodes: list[DrillTreeNode] = list(chain)

    # If very deep chain and tiny budget, keep root + most recent ancestors
    while len(selected_nodes) > 2 and (avail // len(selected_nodes)) < 70:
        selected_nodes.pop(1)  # drop oldest non-root intermediate
        omitted += 1

    per_slot = max(48, min(per_ancestor_chars, avail // max(1, len(selected_nodes))))
    lines: list[str] = [header]
    if omitted > 0:
        omit_line = (
            f"（已折叠 {omitted} 层中间节点以防上下文膨胀）"
            if language == "zh"
            else f"({omitted} intermediate ancestor(s) compacted for context budget)"
        )
        lines.append(omit_line)

    used_for_lines = sum(len(x) + 1 for x in lines) + (len(advisory_note) + 1 if advisory_note else 0)
    remaining_budget = max(40, budget - used_for_lines)

    formatted_entries: list[str] = []
    for idx, anc in enumerate(selected_nodes):
        is_parent = idx == len(selected_nodes) - 1
        is_root = idx == 0
        weight = 1.35 if is_parent else (1.05 if is_root else 0.8)
        target_chars = max(48, min(per_ancestor_chars, int(per_slot * weight)))
        q_cap = max(24, int(target_chars * 0.36))
        a_cap = max(24, target_chars - q_cap - 18)
        entry = _format_node_line(anc, q_cap, a_cap)
        formatted_entries.append(entry)

    # Enforce strict total character cap across assembled lines while preserving advisory_note intact
    for _ in range(12):
        candidate_lines = list(lines) + formatted_entries + ([advisory_note] if advisory_note else [])
        joined = "\n".join(candidate_lines)
        if len(joined) <= budget:
            break
        # Compute exact remaining room available strictly for formatted_entries (preserving header/omit/advisory)
        fixed_lines = list(lines) + ([advisory_note] if advisory_note else [])
        fixed_chars = sum(len(x) for x in fixed_lines) + max(0, len(fixed_lines) + len(formatted_entries) - 1)
        if fixed_chars > budget and len(lines) > 1:
            # Drop optional omit_line first so header + advisory_note stay intact under extreme tight budgets
            lines = lines[:1]
            continue
        entries_budget = budget - fixed_chars
        if not formatted_entries:
            break
        if len(formatted_entries) > 1 and entries_budget < len(formatted_entries) * 28:
            # Drop oldest middle ancestor (or root if only 2 remain and budget is extreme)
            drop_idx = 1 if len(formatted_entries) > 2 else 0
            formatted_entries.pop(drop_idx)
            omitted += 1
            continue
        if entries_budget <= 0:
            formatted_entries = []
            break
        # Proportionally trim all entries to fit strictly within entries_budget
        total_entry_len = sum(len(e) for e in formatted_entries)
        if total_entry_len <= entries_budget:
            break
        tightened: list[str] = []
        allocated = 0
        for idx_e, entry in enumerate(formatted_entries):
            if idx_e == len(formatted_entries) - 1:
                target = max(16, entries_budget - allocated)
            else:
                share = max(16, int(entries_budget * (len(entry) / max(1, total_entry_len))))
                target = min(len(entry), share)
            trimmed = _math_safe_truncate(entry, target)
            tightened.append(trimmed)
            allocated += len(trimmed)
        if tightened == formatted_entries:
            if len(formatted_entries) > 1:
                formatted_entries.pop(1 if len(formatted_entries) > 2 else 0)
                omitted += 1
                continue
            formatted_entries[0] = _math_safe_truncate(formatted_entries[0], max(8, entries_budget))
            break
        formatted_entries = tightened

    final_lines = list(lines) + formatted_entries + ([advisory_note] if advisory_note else [])
    context_text = "\n".join(final_lines)
    if len(context_text) > budget:
        context_text = _math_safe_truncate(context_text, budget)

    return AncestorContextResult(
        context_text=context_text,
        depth=next_depth,
        ancestor_ids=tuple(a.node_id for a in chain),
        ancestor_count=n_anc,
        omitted_ancestors=omitted,
        total_chars=len(context_text),
        max_total_chars=budget,
        depth_advisory_triggered=advisory_triggered,
        depth_advisory_note=advisory_note,
        ancestor_questions=tuple(a.question for a in chain),
    )


# ---------------------------------------------------------------------------
# True-Streaming Drill Node Execution
# ---------------------------------------------------------------------------


def _build_drill_system_prompt(language: Literal["zh", "en"]) -> str:
    """Stable cache-friendly system prompt invariant across drill depths."""
    if language == "en":
        return (
            "You are Lucern's in-place drill-down reading tutor. "
            "Answer the current sub-question directly in 70-130 words: start with crisp intuition, "
            "connect cleanly to the anchor quote and parent chain, and use balanced KaTeX ($...$ or $$...$$) for math. "
            "Cite [p.N] when referencing page content. Never output unclosed $ delimiters. "
            f"End on a new line with: {btw_service._PREREQ_MARKER} Concept 1 | Concept 2 | Concept 3 (2-4 short prerequisite concepts)."
        )
    return (
        "你是 Lucern 阅读伴读「原地钻取追问树」助教。"
        "严格精炼在 120-220 字直接回答当前子节点追问：先给直觉破题，紧扣选中锚点与父链主线，数学符号必须用成对规范 KaTeX（$...$ 或 $$...$$，严禁出现未闭合的裸 $）。"
        "涉及页码时自然标注 [p.N]。"
        f"最后另起一行严格输出：{btw_service._PREREQ_MARKER} 前置概念1 | 前置概念2 | 前置概念3（给出 2-4 枚精短前置概念，可含行内 KaTeX）。"
    )


def _action_directive(action_kind: ActionKind, language: Literal["zh", "en"]) -> str:
    if language == "en":
        mapping: dict[str, str] = {
            "counterexample": "Action focus: provide 1 concrete counterexample showing exactly where the claim breaks and why.",
            "plain": "Action focus: explain in ultra-plain everyday intuition without jargon first, then map back to the symbol.",
            "prereq": "Action focus: clarify this prerequisite concept cleanly and link it back to the parent node.",
            "formula_step": "Action focus: unpack why this exact derivation step holds and what intuition motivates it.",
            "drill": "Action focus: drill into the anchored phrase/formula directly.",
        }
        return mapping.get(action_kind, "")
    mapping_zh: dict[str, str] = {
        "counterexample": "钻取要求：给出 1 个具体反例，点明哪条前提失效以及为何失效。",
        "plain": "钻取要求：先用零术语大白话讲透直觉，再扣回原式/原概念。",
        "prereq": "钻取要求：讲清该前置概念的核心直觉，并点出它如何支撑父节点。",
        "formula_step": "钻取要求：拆解这一推导步骤为何成立、从上一步到这一步的关键直觉是什么。",
        "drill": "钻取要求：紧扣选中的锚点短语或公式原地展开讲透。",
    }
    return mapping_zh.get(action_kind, "")


def _build_drill_user_prompt(
    *,
    question: str,
    anchor_quote: str,
    context_excerpt: str | None,
    page_excerpt: str,
    page_num: int | None,
    ancestor_ctx: AncestorContextResult,
    action_kind: ActionKind,
    language: Literal["zh", "en"],
) -> str:
    sections: list[str] = []
    if ancestor_ctx.context_text:
        sections.append(ancestor_ctx.context_text)
    if anchor_quote:
        p_label = f" [p.{page_num}]" if page_num else ""
        hdr = f"Anchored selection{p_label}:" if language == "en" else f"选中锚点片段{p_label}："
        sections.append(f"{hdr}\n{anchor_quote[:600]}")
    if context_excerpt and context_excerpt.strip() and context_excerpt.strip() != anchor_quote.strip():
        hdr = "Additional excerpt:" if language == "en" else "补充片段："
        sections.append(f"{hdr}\n{context_excerpt.strip()[:800]}")
    if page_excerpt:
        p_label = f" (p.{page_num})" if page_num else ""
        hdr = f"Page text{p_label}:" if language == "en" else f"当前页原文{p_label}："
        sections.append(f"{hdr}\n{_math_safe_truncate(page_excerpt, 600)}")
    directive = _action_directive(action_kind, language)
    if directive:
        sections.append(directive)
    q_hdr = "Current drill question:" if language == "en" else "当前追问："
    sections.append(f"{q_hdr}\n{question}")
    return "\n\n".join(sections)


class _InFlightDrillStream:
    """Single-flight broadcaster coalescing concurrent SSE streams for the same node_id."""

    def __init__(self) -> None:
        self.chunks: list[str] = []
        self.terminal_event: dict[str, Any] | None = None
        self.subscribers: list[asyncio.Queue[dict[str, Any] | None]] = []

    def subscribe(self) -> tuple[list[str], dict[str, Any] | None, asyncio.Queue[dict[str, Any] | None]]:
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        snapshot = list(self.chunks)
        terminal = self.terminal_event
        if terminal is None:
            self.subscribers.append(q)
        return snapshot, terminal, q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any] | None]) -> None:
        try:
            self.subscribers.remove(q)
        except ValueError:
            pass

    def publish_delta(self, node_id: str, text: str) -> None:
        self.chunks.append(text)
        evt = {"event": "delta", "data": {"node_id": node_id, "text": text}}
        for q in list(self.subscribers):
            q.put_nowait(evt)

    def finish(self, terminal_event: dict[str, Any]) -> None:
        self.terminal_event = terminal_event
        for q in list(self.subscribers):
            q.put_nowait(terminal_event)
            q.put_nowait(None)
        self.subscribers.clear()


_INFLIGHT_DRILL_STREAMS: dict[str, _InFlightDrillStream] = {}


def _resolve_fast_stream_generation_budget(
    *,
    base_max_tokens: int,
    reasoning_max_tokens: int,
    base_timeout: float,
    reasoning_timeout: float,
) -> tuple[int, float, str | None, bool]:
    """Resolve low-TTFT streaming budget for interactive drill-tree turns.

    For hybrid binary thinking-toggle flash models (e.g. DeepSeek-V4.1-Flash,
    non-thinking-only Qwen3) when the user did not explicitly pin an elevated
    reasoning effort, use the native thinking-off switch (``"none"``, never
    ``"low"``) so short interactive reading explanations stream immediately
    instead of stalling 5-9s in hidden reasoning. Mandatory reasoning models
    (Gemini 4, DeepSeek-R1/Reasoner/V4-Pro, GLM-5.3/5.4, o1/o3/o4) keep full
    ``>= medium`` headroom via :func:`btw_service._resolve_btw_generation_budget`.
    """
    try:
        from deeptutor.services.llm.config import get_llm_config
        from deeptutor.services.llm.reasoning_params import is_forced_thinking_model

        cfg = get_llm_config()
        model_name = str(getattr(cfg, "model", "") or "").strip()
        cfg_effort = str(getattr(cfg, "reasoning_effort", "") or "").strip().lower()
        if (
            model_name
            and _HYBRID_FAST_TOGGLE_MODEL_RE.search(model_name)
            and not is_forced_thinking_model(model_name)
            and cfg_effort not in _HIGH_OR_MED_EFFORTS
        ):
            return (base_max_tokens, base_timeout, "none", False)
    except Exception:
        pass
    return btw_service._resolve_btw_generation_budget(
        base_max_tokens=base_max_tokens,
        reasoning_max_tokens=reasoning_max_tokens,
        base_timeout=base_timeout,
        reasoning_timeout=reasoning_timeout,
    )


def _resolve_drill_generation_budget() -> tuple[int, float, str | None, bool]:
    """Resolve fast-streaming drill budget with hybrid-flash thinking-off support."""
    return _resolve_fast_stream_generation_budget(
        base_max_tokens=_DRILL_STREAM_MAX_TOKENS,
        reasoning_max_tokens=_DRILL_REASONING_MAX_TOKENS,
        base_timeout=_DRILL_STREAM_TIMEOUT_SEC,
        reasoning_timeout=_DRILL_REASONING_TIMEOUT_SEC,
    )


async def stream_drill_node(
    *,
    session_id: str,
    question: str,
    workspace_id: str = "",
    material_id: str = "",
    parent_id: str | None = None,
    anchor_quote: str = "",
    page_number: int | None = None,
    context_excerpt: str | None = None,
    action_kind: ActionKind = "drill",
    language: Literal["zh", "en"] = "zh",
    idempotency_key: str | None = None,
    allow_duplicate: bool = False,
    max_ancestor_chars: int = DEFAULT_ANCESTOR_BUDGET_CHARS,
    precomputed_ancestor_ctx: AncestorContextResult | None = None,
    db_path: Path | str | None = None,
    reading_root: Path | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """Create/reuse a drill node and stream its answer with 0 bare '$' flicker."""
    started = time.perf_counter()
    clean_sid = str(session_id or "").strip()
    clean_ws = str(workspace_id or "").strip()
    clean_mid = str(material_id or "").strip()
    clean_q = str(question or "").strip()
    clean_anchor = str(anchor_quote or "").strip()[:1200]
    clean_parent = str(parent_id or "").strip() or None

    if not clean_sid:
        raise ValueError("session_id must not be empty")
    if not clean_q:
        raise ValueError("question must not be empty")

    # Reuse router-validated ancestor chain when supplied, avoiding redundant SQLite round-trips
    ancestor_ctx = (
        precomputed_ancestor_ctx
        if precomputed_ancestor_ctx is not None
        else assemble_ancestor_context(
            parent_id=clean_parent,
            session_id=clean_sid,
            workspace_id=clean_ws,
            language=language,
            max_total_chars=max_ancestor_chars,
            db_path=db_path,
        )
    )

    # Atomic idempotent creation (or reuse if concurrent/duplicate click already created it)
    node, created = create_drill_node(
        session_id=clean_sid,
        workspace_id=clean_ws,
        material_id=clean_mid,
        parent_id=clean_parent,
        anchor_quote=clean_anchor,
        page_number=page_number,
        question=clean_q,
        answer_markdown="",
        action_kind=action_kind,
        status="streaming",
        source="llm",
        client_key=idempotency_key,
        allow_duplicate=allow_duplicate,
        language=language,
        db_path=db_path,
    )

    page_excerpt, resolved_page = btw_service._read_material_page_context(
        node.material_id or clean_mid or None,
        node.page_number or page_number,
        reading_root=reading_root,
    )
    final_page = node.page_number or resolved_page

    yield {
        "event": "meta",
        "data": {
            "node_id": node.node_id,
            "parent_id": node.parent_id,
            "depth": node.depth,
            "session_id": node.session_id,
            "workspace_id": node.workspace_id,
            "page_number": final_page,
            "anchor_quote": node.anchor_quote,
            "action_kind": node.action_kind,
            "question": node.question,
            "reused": not created,
            "budget": ancestor_ctx.to_budget_dict(),
        },
    }

    # If an already-completed identical node was reused, replay immediately without re-billing LLM
    if not created and node.status == "ok" and node.answer_markdown:
        safe_reused = balance_math_delimiters(node.answer_markdown)
        yield {"event": "delta", "data": {"node_id": node.node_id, "text": safe_reused}}
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        yield {
            "event": "done",
            "data": {
                "node": node.to_dict(),
                "prereq_concepts": [c.to_dict() for c in node.prereq_concepts],
                "latency_ms": elapsed_ms,
                "ttft_ms": elapsed_ms,
                "status": "ok",
                "source": node.source,
                "copyable_prompt": "",
                "budget": ancestor_ctx.to_budget_dict(),
            },
        }
        return

    # Single-flight coalescing: if another coroutine is already streaming this exact node_id,
    # follow its live deltas + terminal event instead of starting a duplicate LLM stream.
    existing_flight = _INFLIGHT_DRILL_STREAMS.get(node.node_id)
    if not created and existing_flight is not None:
        snapshot, terminal, sub_q = existing_flight.subscribe()
        try:
            for chunk_text in snapshot:
                if chunk_text:
                    yield {"event": "delta", "data": {"node_id": node.node_id, "text": chunk_text}}
            if terminal is not None:
                yield terminal
                return
            while True:
                item = await sub_q.get()
                if item is None:
                    break
                yield item
        finally:
            existing_flight.unsubscribe(sub_q)
        return

    # Claim ownership of the in-flight stream for this node_id (also covers in-place retry of error nodes)
    if not created and node.status != "streaming":
        update_drill_node(node.node_id, answer_markdown="", status="streaming", db_path=db_path)

    flight = _InFlightDrillStream()
    _INFLIGHT_DRILL_STREAMS[node.node_id] = flight
    flight_finished = False

    def _emit_terminal(evt: dict[str, Any]) -> dict[str, Any]:
        nonlocal flight_finished
        if not flight_finished:
            flight_finished = True
            flight.finish(evt)
        return evt

    try:
        ancestor_questions = (
            ancestor_ctx.ancestor_questions
            if ancestor_ctx.ancestor_questions
            else tuple(
                a.question
                for a in (
                    get_ancestor_chain(clean_parent, session_id=clean_sid, workspace_id=clean_ws, db_path=db_path)
                    if clean_parent
                    else []
                )
            )
        )

        system_prompt = _build_drill_system_prompt(language)
        user_prompt = _build_drill_user_prompt(
            question=clean_q,
            anchor_quote=clean_anchor,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            page_num=final_page,
            ancestor_ctx=ancestor_ctx,
            action_kind=action_kind,
            language=language,
        )
        copyable_prompt = btw_service._build_copyable_prompt(
            question=clean_q,
            context_excerpt=clean_anchor or context_excerpt,
            page_excerpt=page_excerpt,
            page_num=final_page,
            history_summary=ancestor_ctx.context_text,
            guard_active=False,
            language=language,
        )

        is_unconfigured = (stream is _ORIGINAL_STREAM) and (not btw_service._has_configured_llm())
        if is_unconfigured:
            offline_hit = btw_service._match_offline_experience_fast_reply(
                question=clean_q,
                context_excerpt=clean_anchor or context_excerpt or ancestor_ctx.context_text,
                page_excerpt=page_excerpt,
                page_num=final_page,
                language=language,
            )
            if offline_hit is not None:
                offline_ans, offline_prereqs = offline_hit
                safe_ans = balance_math_delimiters(offline_ans)
                prereqs = extract_prereq_concepts(
                    answer_markdown=safe_ans,
                    question=clean_q,
                    anchor_quote=clean_anchor,
                    existing_prereqs=offline_prereqs,
                    ancestor_questions=ancestor_questions,
                    language=language,
                )
                ttft_ms = max(0, int((time.perf_counter() - started) * 1000))
                flight.publish_delta(node.node_id, safe_ans)
                yield {"event": "delta", "data": {"node_id": node.node_id, "text": safe_ans}}
                updated = update_drill_node(
                    node.node_id,
                    answer_markdown=safe_ans,
                    prereq_concepts=prereqs,
                    status="ok",
                    source="prebaked_offline",
                    page_number=final_page,
                    db_path=db_path,
                ) or node
                elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
                yield _emit_terminal(
                    {
                        "event": "done",
                        "data": {
                            "node": updated.to_dict(),
                            "prereq_concepts": [c.to_dict() for c in prereqs],
                            "latency_ms": elapsed_ms,
                            "ttft_ms": ttft_ms,
                            "status": "ok",
                            "source": "prebaked_offline",
                            "copyable_prompt": "",
                            "budget": ancestor_ctx.to_budget_dict(),
                        },
                    }
                )
                return

            fallback_ans = (
                "No active AI model is configured yet. Connect a model in Settings or copy the prompt below."
                if language == "en"
                else "当前尚未配置可用的大模型，你可以前往设置接入模型，或复制下方提示词到外部 AI 继续钻取。"
            )
            prereqs = extract_prereq_concepts(
                answer_markdown=fallback_ans,
                question=clean_q,
                anchor_quote=clean_anchor,
                ancestor_questions=ancestor_questions,
                language=language,
            )
            ttft_ms = max(0, int((time.perf_counter() - started) * 1000))
            flight.publish_delta(node.node_id, fallback_ans)
            yield {"event": "delta", "data": {"node_id": node.node_id, "text": fallback_ans}}
            updated = update_drill_node(
                node.node_id,
                answer_markdown=fallback_ans,
                prereq_concepts=prereqs,
                status="no_llm_configured",
                source="fallback",
                page_number=final_page,
                db_path=db_path,
            ) or node
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            yield _emit_terminal(
                {
                    "event": "done",
                    "data": {
                        "node": updated.to_dict(),
                        "prereq_concepts": [c.to_dict() for c in prereqs],
                        "latency_ms": elapsed_ms,
                        "ttft_ms": ttft_ms,
                        "status": "no_llm_configured",
                        "source": "fallback",
                        "copyable_prompt": copyable_prompt,
                        "budget": ancestor_ctx.to_budget_dict(),
                    },
                }
            )
            return

        eff_max_tokens, eff_timeout, effort_override, _ = _resolve_drill_generation_budget()
        stream_kwargs: dict[str, Any] = {
            "tools": None,
            "max_tokens": eff_max_tokens,
            "max_retries": 0,
            "temperature": _DRILL_TEMPERATURE,
            "stream_coalesce_chars": _DRILL_COALESCE_CHARS,
            "stream_coalesce_seconds": _DRILL_COALESCE_SEC,
        }
        if effort_override is not None:
            stream_kwargs["reasoning_effort"] = effort_override

        math_buf = MathSafeStreamBuffer()
        answer_parts: list[str] = []
        ttft_ms: int | None = None
        llm_gen: Any = None

        try:
            llm_gen = stream(
                prompt=user_prompt,
                system_prompt=system_prompt,
                **stream_kwargs,
            )
            deadline = time.perf_counter() + eff_timeout
            ait = llm_gen.__aiter__()
            while True:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    raise asyncio.TimeoutError("Drill-tree stream exceeded timeout budget")
                try:
                    raw_chunk = await asyncio.wait_for(ait.__anext__(), timeout=remaining)
                except StopAsyncIteration:
                    break
                text_chunk = str(raw_chunk or "")
                if not text_chunk:
                    continue
                visible = math_buf.feed(text_chunk)
                if visible:
                    if ttft_ms is None:
                        ttft_ms = max(0, int((time.perf_counter() - started) * 1000))
                    answer_parts.append(visible)
                    flight.publish_delta(node.node_id, visible)
                    yield {"event": "delta", "data": {"node_id": node.node_id, "text": visible}}

            trailing = math_buf.flush()
            if trailing:
                if ttft_ms is None:
                    ttft_ms = max(0, int((time.perf_counter() - started) * 1000))
                answer_parts.append(trailing)
                flight.publish_delta(node.node_id, trailing)
                yield {"event": "delta", "data": {"node_id": node.node_id, "text": trailing}}

            full_answer = balance_math_delimiters("".join(answer_parts).strip())
            if not full_answer:
                raise RuntimeError("Empty LLM stream response for drill-tree node")

            prereqs = extract_prereq_concepts(
                answer_markdown=full_answer,
                question=clean_q,
                anchor_quote=clean_anchor,
                llm_raw_prereqs=math_buf.prereq_raw,
                ancestor_questions=ancestor_questions,
                language=language,
            )
            updated = update_drill_node(
                node.node_id,
                answer_markdown=full_answer,
                prereq_concepts=prereqs,
                status="ok",
                source="llm",
                page_number=final_page,
                db_path=db_path,
            ) or node
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            yield _emit_terminal(
                {
                    "event": "done",
                    "data": {
                        "node": updated.to_dict(),
                        "prereq_concepts": [c.to_dict() for c in prereqs],
                        "latency_ms": elapsed_ms,
                        "ttft_ms": ttft_ms if ttft_ms is not None else elapsed_ms,
                        "status": "ok",
                        "source": "llm",
                        "copyable_prompt": "",
                        "budget": ancestor_ctx.to_budget_dict(),
                    },
                }
            )
        except (asyncio.CancelledError, GeneratorExit):
            partial = balance_math_delimiters("".join(answer_parts).strip())
            if partial:
                prereqs = extract_prereq_concepts(
                    answer_markdown=partial,
                    question=clean_q,
                    anchor_quote=clean_anchor,
                    llm_raw_prereqs=math_buf.prereq_raw,
                    ancestor_questions=ancestor_questions,
                    language=language,
                )
                updated = update_drill_node(
                    node.node_id,
                    answer_markdown=partial,
                    prereq_concepts=prereqs,
                    status="ok",
                    source="llm",
                    page_number=final_page,
                    db_path=db_path,
                ) or node
                _emit_terminal(
                    {
                        "event": "done",
                        "data": {
                            "node": updated.to_dict(),
                            "prereq_concepts": [c.to_dict() for c in prereqs],
                            "latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
                            "ttft_ms": ttft_ms if ttft_ms is not None else 0,
                            "status": "ok",
                            "source": "llm",
                            "copyable_prompt": "",
                            "budget": ancestor_ctx.to_budget_dict(),
                        },
                    }
                )
            else:
                update_drill_node(node.node_id, status="error", db_path=db_path)
                _emit_terminal(
                    {
                        "event": "error",
                        "data": {
                            "node_id": node.node_id,
                            "message": (
                                "Drill-down stream was cancelled."
                                if language == "en"
                                else "原地钻取已取消。"
                            ),
                            "status": "error",
                            "copyable_prompt": copyable_prompt,
                            "latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
                        },
                    }
                )
            raise
        except (LLMConfigError, PermissionError):
            fallback_ans = (
                "No active AI model is configured yet. Connect a model in Settings or copy the prompt below."
                if language == "en"
                else "当前尚未配置可用的大模型，你可以前往设置接入模型，或复制下方提示词到外部 AI 继续钻取。"
            )
            prereqs = extract_prereq_concepts(
                answer_markdown=fallback_ans,
                question=clean_q,
                anchor_quote=clean_anchor,
                ancestor_questions=ancestor_questions,
                language=language,
            )
            updated = update_drill_node(
                node.node_id,
                answer_markdown=fallback_ans,
                prereq_concepts=prereqs,
                status="no_llm_configured",
                source="fallback",
                db_path=db_path,
            ) or node
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            flight.publish_delta(node.node_id, fallback_ans)
            yield {"event": "delta", "data": {"node_id": node.node_id, "text": fallback_ans}}
            yield _emit_terminal(
                {
                    "event": "done",
                    "data": {
                        "node": updated.to_dict(),
                        "prereq_concepts": [c.to_dict() for c in prereqs],
                        "latency_ms": elapsed_ms,
                        "ttft_ms": elapsed_ms,
                        "status": "no_llm_configured",
                        "source": "fallback",
                        "copyable_prompt": copyable_prompt,
                        "budget": ancestor_ctx.to_budget_dict(),
                    },
                }
            )
        except Exception as exc:
            logger.warning("Drill-tree stream failed for node %s: %s", node.node_id, exc)
            partial = balance_math_delimiters("".join(answer_parts).strip())
            update_drill_node(
                node.node_id,
                answer_markdown=partial if partial else None,
                status="error",
                db_path=db_path,
            )
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            err_msg = (
                "Drill-down stream could not complete just now. Your existing nodes are preserved—click Retry to continue."
                if language == "en"
                else "原地钻取暂时未能完成，已生成的节点已完整保留，你可以直接点击重试。"
            )
            yield _emit_terminal(
                {
                    "event": "error",
                    "data": {
                        "node_id": node.node_id,
                        "message": err_msg,
                        "status": "error",
                        "copyable_prompt": copyable_prompt,
                        "latency_ms": elapsed_ms,
                    },
                }
            )
        finally:
            if llm_gen is not None and hasattr(llm_gen, "aclose"):
                try:
                    await llm_gen.aclose()
                except Exception:
                    pass
    finally:
        if not flight_finished:
            flight.finish(
                {
                    "event": "error",
                    "data": {
                        "node_id": node.node_id,
                        "message": (
                            "Drill-down stream ended early."
                            if language == "en"
                            else "原地钻取流提前结束。"
                        ),
                        "status": "error",
                        "copyable_prompt": "",
                        "latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
                    },
                }
            )
        if _INFLIGHT_DRILL_STREAMS.get(node.node_id) is flight:
            _INFLIGHT_DRILL_STREAMS.pop(node.node_id, None)


# ---------------------------------------------------------------------------
# Bidirectional Markdown Export (Obsidian / Logseq) & Notebook Save
# ---------------------------------------------------------------------------

_FILE_URI_RE = re.compile(
    r"file://[^\s\"'`<>|()\[\]{}，。；！？]+"
    r"(?: [^\s\"'`<>|()\[\]{}\u4e00-\u9fff]+/[^\s\"'`<>|()\[\]{}，。；！？]+)*"
    r"(?: [^\s\"'`<>|()\[\]{}\u4e00-\u9fff]+\.[A-Za-z0-9]{1,8})?",
    re.IGNORECASE,
)
_WIN_ABS_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z]:(?:\\|/)[^\s\"'`<>|()\[\]{}，。；！？]+"
    r"(?: [^\s\"'`<>|()\[\]{}\u4e00-\u9fff]+(?:\\|/)[^\s\"'`<>|()\[\]{}，。；！？]+)*"
    r"(?: [^\s\"'`<>|()\[\]{}\u4e00-\u9fff]+\.[A-Za-z0-9]{1,8})?)"
)
_UNC_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_\\}\]&])(\\\\[A-Za-z0-9._-]+\\[^\s\"'`<>|()（）\[\]{}，。；！？]+"
    r"(?: [^\s\"'`<>|()（）\[\]{}\u4e00-\u9fff]+\\[^\s\"'`<>|()（）\[\]{}，。；！？]+)*)"
)
_LATEX_UNC_TAIL_MACRO_RE = re.compile(
    r"^\\(?:end|begin|hline|cline|frac|dfrac|tfrac|cfrac|sqrt|sum|int|oint|prod|lim|log|exp|"
    r"sin|cos|tan|left|right|text|mathrm|mathbf|mathbb|mathcal|operatorname|vec|hat|bar|tilde|"
    r"dot|ddot|partial|nabla|cdot|times|pm|mp|le|leq|ge|geq|neq|approx|sim|to|rightarrow|mapsto|"
    r"infty|quad|qquad|ldots|cdots|vdots|ddots|alpha|beta|gamma|delta|epsilon|varepsilon|zeta|"
    r"eta|theta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|"
    r"Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega)(?![A-Za-z0-9_.\\/])"
)
_POSIX_ABS_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_.:/])(/(?:Users|home|var|tmp|opt|etc|private|Volumes|mnt|root|srv)/[^\s\"'`<>|()\[\]{}，。；！？]+"
    r"(?: [^\s\"'`<>|()\[\]{}\u4e00-\u9fff]+/[^\s\"'`<>|()\[\]{}，。；！？]+)*"
    r"(?: [^\s\"'`<>|()\[\]{}\u4e00-\u9fff]+\.[A-Za-z0-9]{1,8})?)"
)
_LATEX_COLON_MACRO_RE = re.compile(
    r"^[A-Za-z]:\\(?:mathbb|mathcal|mathbf|mathrm|mathsf|mathfrak|text|operatorname|"
    r"Omega|Sigma|Gamma|Delta|Lambda|Phi|Psi|Pi|Theta|Xi|Upsilon|"
    r"alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|"
    r"infty|partial|nabla|sum|int|oint|prod|frac|dfrac|tfrac|cfrac|sqrt|left|right|to|rightarrow|mapsto|"
    r"in|notin|subset|subseteq|cup|cap|emptyset|varnothing|forall|exists|ell|hbar)(?![A-Za-z0-9_.\\/])"
)


def _redact_win_path_match(m: re.Match[str]) -> str:
    token = m.group(0)
    tail = token[3:]  # after `X:\` or `X:/`
    # Preserve LaTeX math signatures like `$f:\mathbb{R}$`, `$T:\mathcal{H}$`, `$p:\Omega$`.
    if "\\" not in tail and "/" not in tail and "." not in tail:
        full_src = m.string
        end_idx = m.end()
        if (end_idx < len(full_src) and full_src[end_idx] == "{") or _LATEX_COLON_MACRO_RE.match(token):
            return token
    return "[local-path]"


def _redact_unc_path_match(m: re.Match[str]) -> str:
    token = m.group(0)
    # Split `\\<host>\<rest>` and preserve LaTeX row breaks like `\\y\end{pmatrix}` or `\\x\le 0\end{cases}`.
    sep_idx = token.find("\\", 2)
    if sep_idx != -1:
        tail_with_slash = token[sep_idx:]
        first_seg = tail_with_slash.split(" ", 1)[0]
        first_body = first_seg[1:]
        if "\\" not in first_body and "/" not in first_body and "." not in first_body:
            if _LATEX_UNC_TAIL_MACRO_RE.match(first_seg):
                return token
            full_src = m.string
            end_idx = m.end()
            if (
                "\\" not in tail_with_slash[1:]
                and "/" not in tail_with_slash[1:]
                and "." not in tail_with_slash[1:]
                and end_idx < len(full_src)
                and full_src[end_idx] == "{"
            ):
                return token
    return "[local-path]"


def sanitize_no_absolute_paths(text: str) -> str:
    """Strictly redact any local file://, Windows, UNC, or POSIX absolute paths from exported notes."""
    out = str(text or "")
    out = _FILE_URI_RE.sub("[local-path]", out)
    out = _WIN_ABS_PATH_RE.sub(_redact_win_path_match, out)
    out = _UNC_PATH_RE.sub(_redact_unc_path_match, out)
    out = _POSIX_ABS_PATH_RE.sub("[local-path]", out)
    return out


def _yaml_quote(value: str) -> str:
    cleaned = sanitize_no_absolute_paths(" ".join(str(value or "").splitlines()).strip())
    escaped = cleaned.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _latex_to_readable_wikilink(raw: str) -> str:
    """Convert a pure-LaTeX formula label into a clean, readable Obsidian/Logseq wikilink title."""
    s = sanitize_no_absolute_paths(str(raw or "")).replace("$", "")
    # Unwrap \frac/\dfrac/\tfrac/\cfrac{num}{den} cleanly before stripping braces
    for _ in range(3):
        nxt = re.sub(r"\\(?:d|t|c)?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"(\1)÷(\2)", s)
        if nxt == s:
            break
        s = nxt
    replacements = (
        (r"\\(?:rightarrow|to)\b", "→"),
        (r"\\(?:leq|le)\b", "≤"),
        (r"\\(?:geq|ge)\b", "≥"),
        (r"\\neq\b", "≠"),
        (r"\\approx\b", "≈"),
        (r"\\infty\b", "∞"),
        (r"\\cdot\b", "·"),
        (r"\\times\b", "×"),
        (r"\\pm\b", "±"),
        (r"\\xi\b", "ξ"),
        (r"\\lambda\b", "λ"),
        (r"\\sigma\b", "σ"),
        (r"\\alpha\b", "α"),
        (r"\\beta\b", "β"),
        (r"\\delta\b", "δ"),
        (r"\\theta\b", "θ"),
        (r"\\pi\b", "π"),
        (r"\\lim\b", "lim"),
        (r"\\(?:text|mathrm|mathbf|operatorname)\s*\{([^{}]*)\}", r"\1"),
    )
    for pat, rep in replacements:
        s = re.sub(pat, rep, s)
    s = re.sub(r"\\([A-Za-z]+)", r" \1 ", s)
    s = re.sub(r"_\{([^{}]+)\}", r"(\1) ", s)
    s = re.sub(r"[\\{}]", " ", s)
    return s


def _to_wikilink_title(raw_label: str) -> str:
    """Convert a concept label (which may contain inline math) into a valid Obsidian/Logseq wikilink target."""
    label = sanitize_no_absolute_paths(str(raw_label or ""))
    # Remove math delimiters and wikilink-breaking chars while preserving clean concept wording
    label = re.sub(r"\$[^$]*\$", "", label).strip()
    if not label:
        # Pure formula concept: convert common LaTeX tokens to readable symbols
        label = _latex_to_readable_wikilink(raw_label)
    label = re.sub(r"[\[\]|#^:/\\<>\"?*]+", " ", label)
    label = " ".join(label.split()).strip(" ·-_,，。；;:")
    return label[:60]


def _slugify_filename(title: str) -> str:
    base = sanitize_no_absolute_paths(title)
    base = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", base).strip("-_")
    if not base:
        base = "drill-tree-note"
    return f"{base[:64]}.md"


def _collect_subtree_nodes(
    all_nodes: list[DrillTreeNode],
    root_node_id: str | None,
) -> tuple[list[DrillTreeNode], dict[str, list[DrillTreeNode]], list[DrillTreeNode]]:
    by_id = {n.node_id: n for n in all_nodes}
    children_map: dict[str, list[DrillTreeNode]] = {}
    for n in all_nodes:
        if n.parent_id and n.parent_id in by_id:
            children_map.setdefault(n.parent_id, []).append(n)

    if root_node_id:
        clean_root = str(root_node_id).strip()
        if clean_root not in by_id:
            raise ValueError(f"root_node_id not found in session: {clean_root}")
        roots = [by_id[clean_root]]
    else:
        roots = [n for n in all_nodes if not n.parent_id or n.parent_id not in by_id]

    ordered: list[DrillTreeNode] = []
    visited: set[str] = set()

    def _dfs(curr: DrillTreeNode) -> None:
        if curr.node_id in visited:
            return
        visited.add(curr.node_id)
        ordered.append(curr)
        for child in children_map.get(curr.node_id, []):
            _dfs(child)

    for r in roots:
        _dfs(r)
    return ordered, children_map, roots


def export_drill_tree_markdown(
    *,
    session_id: str,
    workspace_id: str = "",
    root_node_id: str | None = None,
    title: str | None = None,
    language: Literal["zh", "en"] = "zh",
    save_to_notebook: bool = False,
    notebook_id: str | None = None,
    notebook_name: str | None = None,
    db_path: Path | str | None = None,
    notebook_base_dir: Path | str | None = None,
) -> DrillExportResult:
    """Export the full drill tree or a selected subtree to Obsidian/Logseq bidirectional Markdown."""
    all_nodes = list_drill_nodes(session_id, workspace_id=workspace_id, db_path=db_path)
    if not all_nodes:
        raise ValueError("No drill-tree nodes found for this session")
    # Exclude failed empty zombie leaf nodes unless they are the only nodes or have children
    parent_ids = {n.parent_id for n in all_nodes if n.parent_id}
    exportable = [
        n
        for n in all_nodes
        if not (n.status == "error" and not n.answer_markdown.strip() and n.node_id not in parent_ids)
    ]
    if exportable:
        all_nodes = exportable

    subtree_nodes, children_map, roots = _collect_subtree_nodes(all_nodes, root_node_id)
    if not subtree_nodes:
        raise ValueError("No drill-tree nodes found for export")

    base_depth = min(n.depth for n in roots)
    max_rel_depth = max((n.depth - base_depth) for n in subtree_nodes)

    # Gather unique wikilink concepts across all exported nodes
    concept_names: list[str] = []
    seen_concepts: set[str] = set()
    for n in subtree_nodes:
        for prereq in n.prereq_concepts:
            wiki_name = _to_wikilink_title(prereq.label)
            if wiki_name and wiki_name.lower() not in seen_concepts:
                seen_concepts.add(wiki_name.lower())
                concept_names.append(wiki_name)

    primary_root = roots[0]
    default_title = (
        f"{_math_safe_truncate(primary_root.question, 48)} — 钻取追问笔记"
        if language == "zh"
        else f"{_math_safe_truncate(primary_root.question, 48)} — Drill-Down Notes"
    )
    resolved_title = sanitize_no_absolute_paths(str(title or "").strip() or default_title)
    exported_at = _utc_now_iso()

    # Build YAML frontmatter (Obsidian & Logseq compatible; strictly zero local absolute paths)
    fm_lines: list[str] = [
        "---",
        f"title: {_yaml_quote(resolved_title)}",
        "type: drill-tree-note",
        "source: lucern-reading",
        f"session_id: {_yaml_quote(session_id)}",
    ]
    if workspace_id:
        fm_lines.append(f"workspace_id: {_yaml_quote(workspace_id)}")
    if primary_root.material_id:
        fm_lines.append(f"material_id: {_yaml_quote(primary_root.material_id)}")
    if root_node_id:
        fm_lines.append(f"root_node_id: {_yaml_quote(root_node_id)}")
    fm_lines.extend(
        [
            f"node_count: {len(subtree_nodes)}",
            f"max_depth: {max_rel_depth}",
            f"created_at: {_yaml_quote(primary_root.created_at)}",
            f"exported_at: {_yaml_quote(exported_at)}",
            "tags:",
            "  - lucern/drill-tree",
            "  - reading-notes",
        ]
    )
    if concept_names:
        fm_lines.append("concepts:")
        for cname in concept_names[:24]:
            fm_lines.append(f"  - {_yaml_quote(f'[[{cname}]]')}")
    fm_lines.append("---")

    body_lines: list[str] = [
        "",
        f"# {resolved_title}",
        "",
    ]

    if concept_names:
        links_str = " · ".join(f"[[{c}]]" for c in concept_names[:16])
        label = "关联概念" if language == "zh" else "Linked Concepts"
        body_lines.append(f"**{label}**: {links_str}")
        body_lines.append("")

    action_labels_zh = {
        "root": "主问题",
        "prereq": "前置概念",
        "drill": "原地钻取",
        "counterexample": "反例检验",
        "plain": "白话拆解",
        "formula_step": "公式步骤追问",
        "custom": "追问",
    }
    action_labels_en = {
        "root": "Root",
        "prereq": "Prerequisite",
        "drill": "In-place Drill",
        "counterexample": "Counterexample",
        "plain": "Plain Intuition",
        "formula_step": "Formula Step",
        "custom": "Follow-up",
    }
    action_labels = action_labels_zh if language == "zh" else action_labels_en

    visited_render: set[str] = set()

    def _render_node(node: DrillTreeNode, number_path: str, rel_depth: int) -> None:
        if node.node_id in visited_render:
            return
        visited_render.add(node.node_id)

        indent = "  " * rel_depth
        clean_q = sanitize_no_absolute_paths(balance_math_delimiters(node.question))
        clean_anchor = sanitize_no_absolute_paths(balance_math_delimiters(node.anchor_quote))
        clean_ans = sanitize_no_absolute_paths(balance_math_delimiters(node.answer_markdown))
        act_label = action_labels.get(node.action_kind, action_labels["drill"])

        if rel_depth == 0:
            body_lines.append(f"## {number_path}. {clean_q}")
            meta_bits = [f"L{rel_depth}", act_label]
            if node.page_number:
                meta_bits.append(f"p.{node.page_number}")
            body_lines.append(f"- *{' · '.join(meta_bits)}*")
        else:
            p_suffix = f" `[p.{node.page_number}]`" if node.page_number else ""
            body_lines.append(f"{indent}- **{number_path} [{act_label}]** {clean_q}{p_suffix}")

        child_indent = "  " * (rel_depth + 1) if rel_depth > 0 else ""

        if clean_anchor:
            quote_prefix = f"[p.{node.page_number}] " if node.page_number else ""
            anchor_single = " ".join(clean_anchor.splitlines()).strip()
            if rel_depth == 0:
                body_lines.append(f"> {quote_prefix}{anchor_single}")
            else:
                body_lines.append(f"{child_indent}> {quote_prefix}{anchor_single}")

        if clean_ans:
            ans_paras = [p.strip() for p in re.split(r"\n{2,}", clean_ans) if p.strip()]
            for para in ans_paras:
                if rel_depth == 0:
                    body_lines.append("")
                    body_lines.append(para)
                else:
                    para_lines = para.splitlines()
                    first_bullet = re.match(r"^[-*]\s+(.*)$", para_lines[0])
                    if first_bullet:
                        body_lines.append(f"{child_indent}- {first_bullet.group(1)}")
                        for cont in para_lines[1:]:
                            sub_bullet = re.match(r"^[-*]\s+(.*)$", cont)
                            if sub_bullet:
                                body_lines.append(f"{child_indent}- {sub_bullet.group(1)}")
                            else:
                                body_lines.append(f"{child_indent}  {cont}")
                    else:
                        body_lines.append(f"{child_indent}- {para_lines[0]}")
                        for cont in para_lines[1:]:
                            body_lines.append(f"{child_indent}  {cont}")

        node_links = [
            f"[[{w}]]"
            for p in node.prereq_concepts
            if (w := _to_wikilink_title(p.label))
        ]
        if node_links:
            link_hdr = "双链概念" if language == "zh" else "Links"
            if rel_depth == 0:
                body_lines.append("")
                body_lines.append(f"- {link_hdr}: {' · '.join(node_links)}")
            else:
                body_lines.append(f"{child_indent}- {link_hdr}: {' · '.join(node_links)}")

        if rel_depth == 0:
            body_lines.append("")

        for c_idx, child in enumerate(children_map.get(node.node_id, []), start=1):
            _render_node(child, f"{number_path}.{c_idx}", rel_depth + 1)

        if rel_depth == 0:
            body_lines.append("")

    for r_idx, root in enumerate(roots, start=1):
        _render_node(root, str(r_idx), 0)

    markdown = sanitize_no_absolute_paths("\n".join(fm_lines + body_lines).rstrip() + "\n")
    filename = _slugify_filename(resolved_title)

    notebook_receipt: dict[str, Any] | None = None
    if save_to_notebook:
        notebook_receipt = save_drill_tree_to_notebook(
            title=resolved_title,
            root_question=sanitize_no_absolute_paths(primary_root.question),
            markdown=markdown,
            session_id=session_id,
            workspace_id=workspace_id,
            material_id=primary_root.material_id,
            root_node_id=root_node_id,
            node_count=len(subtree_nodes),
            max_depth=max_rel_depth,
            concepts=concept_names,
            language=language,
            notebook_id=notebook_id,
            notebook_name=notebook_name,
            notebook_base_dir=notebook_base_dir,
        )

    return DrillExportResult(
        filename=filename,
        markdown=markdown,
        node_count=len(subtree_nodes),
        max_depth=max_rel_depth,
        concepts=tuple(concept_names),
        notebook_save=notebook_receipt,
    )


def save_drill_tree_to_notebook(
    *,
    title: str,
    root_question: str,
    markdown: str,
    session_id: str,
    workspace_id: str = "",
    material_id: str = "",
    root_node_id: str | None = None,
    node_count: int = 1,
    max_depth: int = 0,
    concepts: list[str] | tuple[str, ...] = (),
    language: Literal["zh", "en"] = "zh",
    notebook_id: str | None = None,
    notebook_name: str | None = None,
    notebook_base_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Persist an exported drill-tree note into Lucern's internal Notebook library."""
    from deeptutor.services.notebook.service import NotebookManager

    manager = (
        NotebookManager(base_dir=str(notebook_base_dir))
        if notebook_base_dir is not None
        else get_notebook_manager()
    )

    target_nb: dict[str, Any] | None = None
    if notebook_id and str(notebook_id).strip():
        target_nb = manager.get_notebook(str(notebook_id).strip())
    if target_nb is None:
        default_nb_name = (
            str(notebook_name or "").strip()
            or ("阅读钻取笔记" if language == "zh" else "Reading Drill Notes")
        )
        default_desc = (
            "来自阅读伴读原地钻取追问树的双链结构化笔记。"
            if language == "zh"
            else "Structured bidirectional Markdown notes exported from Reading Drill Trees."
        )
        target_nb = manager.get_or_create_notebook(
            name=default_nb_name,
            description=default_desc,
            icon="book",
        )

    concept_links = [f"[[{c}]]" for c in concepts[:12]]
    summary = (
        f"共 {node_count} 个钻取节点（最大深度 L{max_depth}）"
        + (f" · {' '.join(concept_links[:5])}" if concept_links else "")
        if language == "zh"
        else f"{node_count} drill nodes (max depth L{max_depth})"
        + (f" · {' '.join(concept_links[:5])}" if concept_links else "")
    )

    safe_meta: dict[str, Any] = {
        "source": "btw_drill_tree",
        "session_id": session_id,
        "workspace_id": workspace_id,
        "material_id": material_id,
        "root_node_id": root_node_id,
        "node_count": node_count,
        "max_depth": max_depth,
        "concepts": list(concepts[:24]),
    }
    res = manager.add_record(
        notebook_ids=[str(target_nb["id"])],
        record_type=RecordType.READING,
        title=sanitize_no_absolute_paths(title),
        user_query=sanitize_no_absolute_paths(root_question),
        output=sanitize_no_absolute_paths(markdown),
        summary=summary,
        metadata=safe_meta,
    )
    record = res["record"]
    return {
        "notebook_id": str(target_nb["id"]),
        "notebook_name": str(target_nb.get("name") or ""),
        "record_id": str(record["id"]),
        "title": str(record["title"]),
        "node_count": node_count,
    }
