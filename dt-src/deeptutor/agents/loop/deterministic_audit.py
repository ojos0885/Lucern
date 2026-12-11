"""Zero-token Tier-0 deterministic grounding audit & Tier-1 fast patch (M10-Fast §2.3).

Implements:
- ``TurnEvidenceLedger``: per-turn evidence whitelist attached via
  ``context.extension("evidence_ledger")["ledger"]``.
- ``run_tier0_audit``: ``<5ms`` post-stream audit (Patch #18 physical vs printed
  page distinction, formula self-contradiction, formula denial against read
  evidence, unverified whole-book negation, bounded symbolic sign/value check,
  and low-confidence soft signal).
- ``run_tier1_fast_check``: bounded ``TaskKind.GROUNDED_FAST_CHECK`` fast model
  verification with zero-leak deterministic Hard fallback emitting
  ``StreamEventType.OBSERVATION``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
import json
import logging
import re
import sys
import time
from typing import Any, Literal

from deeptutor.agents.loop.answer_review import (
    evidence_formula_denial_conflict,
    formula_absence_conflicts,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.llm.query_think_policy import lowest_non_thinking_effort
from deeptutor.services.model_selection.tasks import TaskKind, task_llm_scope
from deeptutor.utils.json_parser import parse_json_response

logger = logging.getLogger(__name__)

_MAX_RANGE_SPAN = 40
_TIER0_MATH_BUDGET_SEC = 0.025
_TIER1_TIMEOUT_SECONDS = 4.0
_TIER1_MAX_TOKENS = 300

# Code masking (mirrors web/lib/reading-citations.ts:65-99)
_FENCE_RE = re.compile(
    r"(^|\n)[ \t]*(`{3,}|~{3,})[^\n]*\n?[\s\S]*?(?:\n[ \t]*\2[ \t]*(?=\n|$)|$)"
)
_INLINE_CODE_RE = re.compile(r"(`+)(?:[^`]|(?!\1)`)*?\1")
_STANDALONE_BACKTICK_CITATION_RE = re.compile(
    r"^`[ \t]*\[p\.\s*\d[\d\s,–—-]*\][ \t]*`$", re.IGNORECASE
)

# Structured physical page citations (Hard whitelist)
_BRACKET_PAGE_RE = re.compile(r"`?\[p\.\s*(\d[\d\s,–—-]*)\]`?(?!\()", re.IGNORECASE)
_PHYSICAL_PAGE_LABEL_RE = re.compile(
    r"(?:PDF\s*物理页(?:\s*\(1-based\))?|physical(?:\s+PDF)?\s+page(?:\s*\(1-based\))?)"
    r"\s*[:：]?\s*(\d+(?:\s*[–—-]\s*\d+)?)",
    re.IGNORECASE,
)
_SOURCE_ORDINAL_RE = re.compile(r"\[S(\d+)\]", re.IGNORECASE)

# Natural-language Chinese page mention (Patch #18: exempt when same sentence has valid [p.M])
_NATURAL_ZH_PAGE_RE = re.compile(r"第\s*(\d+)\s*页")

# Universal absence claim (Check 3)
_GLOBAL_ABSENCE_RE = re.compile(
    r"(?:(?:全书|整本书|整个教材|整篇文档|整份资料)\s*.{0,16}?"
    r"(?:没有|未提及|不存在|无此|未包含|未出现))|"
    r"(?:\b(?:throughout\s+the\s+(?:entire\s+)?(?:book|textbook|document)|"
    r"nowhere\s+in\s+the\s+(?:book|textbook|document))\b.{0,20}?"
    r"\b(?:never\s+mentions?|does\s+not\s+mention|not\s+mentioned|absent|no\s+mention)\b)",
    re.IGNORECASE,
)
_LOCAL_SCOPE_QUALIFIER_RE = re.compile(
    r"本页|当前页|这一页|所选章节|所选页|本次检索|本次在|this\s+page|selected\s+section|this\s+lookup",
    re.IGNORECASE,
)

# Specific claim signal for Check 5
_SPECIFIC_CLAIM_RE = re.compile(
    r"\[p\.\s*\d+|PDF\s*物理页|第\s*\d+\s*页|式\s*[（(]\s*\d+|公式\s*\d+|定理\s*\d+|"
    r"\\tag\{|\b(?:equation|eq\.|formula|theorem|lemma|section)\s*\(?\d+",
    re.IGNORECASE,
)

# Inline/display math extraction for Check 4
_DISPLAY_OR_INLINE_MATH_RE = re.compile(r"\$\$([^$]{1,600})\$\$|\$([^$\n]{1,300})\$")
_TAG_RE = re.compile(r"\\tag\s*\{\s*([0-9A-Za-z._-]+)\s*\}")
_LHS_NAME_RE = re.compile(r"^[A-Za-z\\][A-Za-z0-9_\\'\(\)\{\}\[\]]{0,32}$")


@dataclass
class TurnEvidenceLedger:
    """Per-turn grounded evidence ledger attached via ``context.extension("evidence_ledger")``."""

    allowed_pages: dict[str, set[int]] = field(default_factory=dict)
    max_unit_count_by_material: dict[str, int] = field(default_factory=dict)
    allowed_source_ids: set[str] = field(default_factory=set)
    read_page_texts: list[str] = field(default_factory=list)
    searched_whole_book: bool = False
    has_snip_image: bool = False
    retrieval_confidence: float = 1.0
    _confidence_recorded: bool = field(default=False, repr=False)

    def record_pages(
        self,
        material_id: str,
        pages: Iterable[int],
        texts: Iterable[str] = (),
        max_unit_count: int | None = None,
    ) -> None:
        mid = str(material_id or "*").strip() or "*"
        mat_pages = self.allowed_pages.setdefault(mid, set())
        all_pages = self.allowed_pages.setdefault("*", set())
        for raw_page in pages:
            if isinstance(raw_page, bool):
                continue
            try:
                page = int(raw_page)
            except (TypeError, ValueError):
                continue
            if page >= 1:
                mat_pages.add(page)
                all_pages.add(page)
        if (
            max_unit_count is not None
            and not isinstance(max_unit_count, bool)
            and isinstance(max_unit_count, int)
            and max_unit_count >= 1
        ):
            self.max_unit_count_by_material[mid] = max_unit_count
            if len(mat_pages) >= max_unit_count:
                self.searched_whole_book = True
        for text in texts:
            if isinstance(text, str):
                cleaned = text.strip()
                if cleaned and cleaned not in self.read_page_texts:
                    self.read_page_texts.append(cleaned)

    def record_source_ids(self, ids: Iterable[str]) -> None:
        for raw_id in ids:
            sid = str(raw_id or "").strip()
            if sid:
                self.allowed_source_ids.add(sid)

    def mark_whole_book_searched(self) -> None:
        self.searched_whole_book = True

    def update_confidence(self, score: float | int | None) -> None:
        if score is None or isinstance(score, bool):
            return
        try:
            val = max(0.0, min(1.0, float(score)))
        except (TypeError, ValueError):
            return
        if not self._confidence_recorded:
            self.retrieval_confidence = val
            self._confidence_recorded = True
        else:
            self.retrieval_confidence = max(self.retrieval_confidence, val)

    def all_allowed_pages(self) -> set[int]:
        merged: set[int] = set()
        for pages in self.allowed_pages.values():
            merged.update(pages)
        return merged

    def max_unit_count(self) -> int | None:
        if not self.max_unit_count_by_material:
            return None
        return max(self.max_unit_count_by_material.values())

    def has_evidence(self) -> bool:
        return bool(
            self.all_allowed_pages()
            or self.allowed_source_ids
            or self.read_page_texts
            or self.max_unit_count_by_material
        )


def get_evidence_ledger(context: UnifiedContext) -> TurnEvidenceLedger:
    """Return (creating if absent) the turn's :class:`TurnEvidenceLedger`."""
    ext = context.extension("evidence_ledger")
    ledger = ext.get("ledger")
    if not isinstance(ledger, TurnEvidenceLedger):
        ledger = TurnEvidenceLedger()
        ext["ledger"] = ledger
    return ledger


@dataclass(frozen=True, slots=True)
class AuditViolation:
    code: str
    severity: Literal["hard", "soft"]
    message: str
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Tier0AuditResult:
    passed: bool
    has_hard_violation: bool
    has_soft_signal: bool
    violations: tuple[AuditViolation, ...]
    invalid_pages: tuple[int, ...]
    allowed_pages: tuple[int, ...]
    elapsed_ms: int


def _mask_code_spans(text: str) -> str:
    """Replace fenced/inline code spans with spaces, preserving offsets and newlines."""
    if not text:
        return ""
    chars = list(text)
    fence_spans: list[tuple[int, int]] = []
    for match in _FENCE_RE.finditer(text):
        start, end = match.span()
        fence_spans.append((start, end))
        for idx in range(start, end):
            if chars[idx] != "\n":
                chars[idx] = " "

    def _in_fence(pos: int) -> bool:
        return any(start <= pos < end for start, end in fence_spans)

    for match in _INLINE_CODE_RE.finditer(text):
        if _in_fence(match.start()):
            continue
        if _STANDALONE_BACKTICK_CITATION_RE.match(match.group(0)):
            continue
        start, end = match.span()
        for idx in range(start, end):
            if chars[idx] != "\n":
                chars[idx] = " "
    return "".join(chars)


def _expand_page_list(body: str) -> list[int]:
    found: list[int] = []
    for chunk in body.split(","):
        piece = chunk.strip()
        if not piece:
            continue
        range_match = re.match(r"^(\d+)\s*[–—-]\s*(\d+)$", piece)
        if range_match:
            lo = int(range_match.group(1))
            hi = int(range_match.group(2))
            if lo > hi:
                lo, hi = hi, lo
            for page in range(lo, min(hi, lo + _MAX_RANGE_SPAN) + 1):
                found.append(page)
            continue
        if piece.isdigit():
            found.append(int(piece))
    return found


def _sentence_span(text: str, pos: int) -> tuple[int, int]:
    """Return the surrounding sentence bounds around *pos*, without splitting on `[p.N]`."""
    start = 0
    for idx in range(pos - 1, -1, -1):
        ch = text[idx]
        if ch in "\n。！？；;!?":
            start = idx + 1
            break
        if ch == "." and idx > 0 and text[idx - 1].lower() != "p":
            if idx + 1 >= len(text) or not text[idx + 1].isdigit():
                start = idx + 1
                break
    end = len(text)
    for idx in range(pos, len(text)):
        ch = text[idx]
        if ch in "\n。！？；;!?":
            end = idx + 1
            break
        if ch == "." and idx > 0 and text[idx - 1].lower() != "p":
            if idx + 1 >= len(text) or not text[idx + 1].isdigit():
                end = idx + 1
                break
    return start, end


def _is_valid_physical_page(
    page: int, allowed_pages: set[int], max_unit_count: int | None
) -> bool:
    if page < 1:
        return False
    if max_unit_count is not None and page > max_unit_count:
        return False
    if allowed_pages and page not in allowed_pages:
        return False
    return True


def _check_citations(
    masked: str,
    ledger: TurnEvidenceLedger,
) -> tuple[list[AuditViolation], list[int]]:
    allowed = ledger.all_allowed_pages()
    max_unit = ledger.max_unit_count()
    violations: list[AuditViolation] = []
    invalid_pages: list[int] = []

    def _record_invalid_page(page: int) -> None:
        if page not in invalid_pages:
            invalid_pages.append(page)

    # 1. Structured physical page citations -> Hard gate
    structured_hits: list[tuple[int, int, int]] = []
    for match in _BRACKET_PAGE_RE.finditer(masked):
        for page in _expand_page_list(match.group(1)):
            structured_hits.append((match.start(), match.end(), page))
    for match in _PHYSICAL_PAGE_LABEL_RE.finditer(masked):
        for page in _expand_page_list(match.group(1)):
            structured_hits.append((match.start(), match.end(), page))

    bad_structured: list[int] = []
    for _start, _end, page in structured_hits:
        if not _is_valid_physical_page(page, allowed, max_unit):
            _record_invalid_page(page)
            if page not in bad_structured:
                bad_structured.append(page)

    # [S#] source ordinals when S-prefixed IDs are tracked in allowed_source_ids
    tracked_s_ordinals = {
        sid.upper().strip("[]")
        for sid in ledger.allowed_source_ids
        if re.fullmatch(r"\[?S\d+\]?", sid, re.IGNORECASE)
    }
    bad_ordinals: list[str] = []
    if tracked_s_ordinals:
        for match in _SOURCE_ORDINAL_RE.finditer(masked):
            label = f"S{match.group(1)}"
            if label.upper() not in tracked_s_ordinals:
                bad_ordinals.append(f"[{label}]")

    if bad_structured or bad_ordinals:
        violations.append(
            AuditViolation(
                code="illegal_page_citation",
                severity="hard",
                message=(
                    f"Unverified physical citation(s): "
                    f"{', '.join([f'[p.{p}]' for p in bad_structured] + bad_ordinals)}"
                ),
                detail={
                    "invalid_pages": list(bad_structured),
                    "invalid_source_ordinals": bad_ordinals,
                    "allowed_pages": sorted(allowed),
                },
            )
        )

    # 2. Natural-language `第 N 页` (Patch #18)
    soft_natural_pages: list[int] = []
    oob_natural_pages: list[int] = []
    for match in _NATURAL_ZH_PAGE_RE.finditer(masked):
        page = int(match.group(1))
        sent_start, sent_end = _sentence_span(masked, match.start())
        sentence = masked[sent_start:sent_end]
        # Exempt if the same sentence already carries a valid structured physical citation
        has_valid_same_sentence = any(
            sent_start <= s_start and s_end <= sent_end
            and _is_valid_physical_page(s_page, allowed, max_unit)
            for s_start, s_end, s_page in structured_hits
        )
        if has_valid_same_sentence:
            continue
        if max_unit is not None and not (1 <= page <= max_unit):
            _record_invalid_page(page)
            if page not in oob_natural_pages:
                oob_natural_pages.append(page)
        elif allowed and page not in allowed:
            if page not in soft_natural_pages:
                soft_natural_pages.append(page)

    if oob_natural_pages:
        violations.append(
            AuditViolation(
                code="illegal_page_citation",
                severity="hard",
                message=f"Out-of-bounds page reference(s): {', '.join(f'第{p}页' for p in oob_natural_pages)}",
                detail={
                    "invalid_pages": list(oob_natural_pages),
                    "allowed_pages": sorted(allowed),
                    "max_unit_count": max_unit,
                },
            )
        )
    if soft_natural_pages:
        violations.append(
            AuditViolation(
                code="illegal_page_citation",
                severity="soft",
                message=f"Natural-language page reference(s) outside verified physical pages: {', '.join(f'第{p}页' for p in soft_natural_pages)}",
                detail={
                    "natural_pages": list(soft_natural_pages),
                    "allowed_pages": sorted(allowed),
                },
            )
        )

    return violations, invalid_pages


def _normalize_math_key(raw: str) -> str:
    return re.sub(r"\s+", "", raw or "").strip()


def _extract_equations(text: str) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Extract unambiguous ``(lhs -> [rhs])`` and ``(tag -> [expr])`` maps."""
    by_lhs: dict[str, list[str]] = {}
    by_tag: dict[str, list[str]] = {}
    for match in _DISPLAY_OR_INLINE_MATH_RE.finditer(text or ""):
        body = (match.group(1) or match.group(2) or "").strip()
        if not body or len(body) > 240:
            continue
        tag_match = _TAG_RE.search(body)
        tag = tag_match.group(1) if tag_match else ""
        cleaned = _TAG_RE.sub("", body).strip()
        if tag and len(cleaned) <= 120:
            by_tag.setdefault(tag, []).append(cleaned)
        if "=" not in cleaned or any(op in cleaned for op in ("==", "<=", ">=", "!=", "\\neq", "\\approx", "\\le", "\\ge")):
            continue
        lhs, rhs = cleaned.split("=", 1)
        lhs_norm = _normalize_math_key(lhs)
        rhs_clean = rhs.strip()
        if (
            lhs_norm
            and rhs_clean
            and len(lhs_norm) <= 40
            and len(rhs_clean) <= 120
            and _LHS_NAME_RE.fullmatch(lhs_norm)
        ):
            by_lhs.setdefault(lhs_norm, []).append(rhs_clean)
    return by_lhs, by_tag


def _fast_sign_flipped(a: str, b: str) -> bool:
    na = _normalize_math_key(a)
    nb = _normalize_math_key(b)
    if not na or not nb or na == nb:
        return False
    return na == f"-{nb}" or nb == f"-{na}" or na == f"-({nb})" or nb == f"-({na})"


def _equations_mismatch(
    ans_rhs: str,
    ev_rhs: str,
    *,
    deadline: float,
) -> bool:
    if _normalize_math_key(ans_rhs) == _normalize_math_key(ev_rhs):
        return False
    if _fast_sign_flipped(ans_rhs, ev_rhs):
        return True
    if time.perf_counter() >= deadline:
        return False
    try:
        from deeptutor.services.practice.math_verifier import check_symbolic_equivalence

        verdict, _reason = check_symbolic_equivalence(ans_rhs, ev_rhs)
        if verdict is False:
            return True
        if verdict is True:
            return False
    except Exception:  # noqa: BLE001
        pass
    if "math_verify" in sys.modules and time.perf_counter() < deadline - 0.005:
        try:
            from deeptutor.services.practice.grading import math_verify_equivalent

            mv = math_verify_equivalent(ev_rhs, ans_rhs)
            if mv is False:
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def _check_formula_mismatch(
    masked: str,
    read_page_texts: Sequence[str],
) -> AuditViolation | None:
    if not masked or not read_page_texts:
        return None
    deadline = time.perf_counter() + _TIER0_MATH_BUDGET_SEC
    ev_lhs_all: dict[str, list[str]] = {}
    ev_tag_all: dict[str, list[str]] = {}
    for page_text in read_page_texts:
        lhs_map, tag_map = _extract_equations(page_text)
        for key, vals in lhs_map.items():
            ev_lhs_all.setdefault(key, []).extend(vals)
        for key, vals in tag_map.items():
            ev_tag_all.setdefault(key, []).extend(vals)

    if not ev_lhs_all and not ev_tag_all:
        return None

    ans_lhs_all, ans_tag_all = _extract_equations(masked)
    if not ans_lhs_all and not ans_tag_all:
        return None

    try:
        for lhs, ans_rhss in ans_lhs_all.items():
            if time.perf_counter() >= deadline:
                break
            ev_rhss = ev_lhs_all.get(lhs)
            if not ev_rhss:
                continue
            # Skip ambiguous symbols that are defined multiple distinct ways in evidence
            unique_ev = {_normalize_math_key(r): r for r in ev_rhss}
            if len(unique_ev) != 1:
                continue
            ev_rhs = next(iter(unique_ev.values()))
            for ans_rhs in ans_rhss:
                if _equations_mismatch(ans_rhs, ev_rhs, deadline=deadline):
                    return AuditViolation(
                        code="formula_sign_or_value_mismatch",
                        severity="hard",
                        message=f"Formula mismatch for {lhs}: expected '{ev_rhs}', got '{ans_rhs}'.",
                        detail={"lhs": lhs, "expected": ev_rhs, "actual": ans_rhs},
                    )
        for tag, ans_exprs in ans_tag_all.items():
            if time.perf_counter() >= deadline:
                break
            ev_exprs = ev_tag_all.get(tag)
            if not ev_exprs:
                continue
            unique_ev = {_normalize_math_key(e): e for e in ev_exprs}
            if len(unique_ev) != 1:
                continue
            ev_expr = next(iter(unique_ev.values()))
            ev_lhs_part, _, ev_rhs_part = ev_expr.partition("=")
            for ans_expr in ans_exprs:
                ans_lhs_part, _, ans_rhs_part = ans_expr.partition("=")
                lhs_target = ev_rhs_part if ev_lhs_part and ans_lhs_part else ev_expr
                rhs_target = ans_rhs_part if ev_lhs_part and ans_lhs_part else ans_expr
                if _equations_mismatch(rhs_target, lhs_target, deadline=deadline):
                    return AuditViolation(
                        code="formula_sign_or_value_mismatch",
                        severity="hard",
                        message=f"Tagged equation ({tag}) mismatch against source.",
                        detail={"tag": tag, "expected": ev_expr, "actual": ans_expr},
                    )
    except Exception:  # noqa: BLE001
        return None
    return None


def _check_unverified_global_absence(
    masked: str,
    ledger: TurnEvidenceLedger,
    *,
    has_grounding: bool,
) -> AuditViolation | None:
    if not has_grounding or ledger.searched_whole_book:
        return None
    for match in _GLOBAL_ABSENCE_RE.finditer(masked):
        prefix = masked[max(0, match.start() - 24) : match.start()]
        if any(mark in prefix for mark in ("“", "「", '"', "不能说", "错误说法")):
            continue
        span = masked[max(0, match.start() - 20) : min(len(masked), match.end() + 20)]
        if _LOCAL_SCOPE_QUALIFIER_RE.search(span):
            continue
        return AuditViolation(
            code="unverified_global_absence",
            severity="hard",
            message="Universal absence claimed across the whole book without a whole-book search.",
            detail={"excerpt": match.group(0)[:120]},
        )
    return None


def run_tier0_audit(
    answer_text: str,
    ledger: TurnEvidenceLedger,
    *,
    has_grounding: bool = True,
    has_user_snip_image: bool = False,
) -> Tier0AuditResult:
    """Execute the 5 zero-token Tier-0 checks in ``<5ms`` (never raises)."""
    t0 = time.perf_counter()
    text = str(answer_text or "")
    masked = _mask_code_spans(text)
    violations: list[AuditViolation] = []
    invalid_pages: list[int] = []

    if has_grounding or ledger.has_evidence():
        cite_violations, invalid_pages = _check_citations(masked, ledger)
        violations.extend(cite_violations)

    if formula_absence_conflicts(text):
        violations.append(
            AuditViolation(
                code="formula_self_contradiction",
                severity="hard",
                message="Answer claims a formula excludes a symbol that explicitly appears in it.",
            )
        )

    if ledger.read_page_texts and evidence_formula_denial_conflict(text, ledger.read_page_texts):
        violations.append(
            AuditViolation(
                code="evidence_formula_denial",
                severity="hard",
                message="Answer claims the source provides no formula even though read pages display one.",
            )
        )

    global_absence = _check_unverified_global_absence(
        masked, ledger, has_grounding=has_grounding
    )
    if global_absence is not None:
        violations.append(global_absence)

    if ledger.read_page_texts:
        formula_mismatch = _check_formula_mismatch(masked, ledger.read_page_texts)
        if formula_mismatch is not None:
            violations.append(formula_mismatch)

    has_verified_read_or_snip = not invalid_pages and (
        bool(ledger.read_page_texts)
        or bool(has_user_snip_image)
        or bool(ledger.has_snip_image)
    )
    if (
        has_grounding
        and not has_verified_read_or_snip
        and ledger.retrieval_confidence < 0.35
        and len(text.strip()) >= 200
        and _SPECIFIC_CLAIM_RE.search(masked)
    ):
        violations.append(
            AuditViolation(
                code="low_confidence_specific_claim",
                severity="soft",
                message="Answer makes specific page/formula/theorem claims under low retrieval confidence.",
                detail={"retrieval_confidence": round(ledger.retrieval_confidence, 3)},
            )
        )

    elapsed_ms = max(0, int((time.perf_counter() - t0) * 1000))
    has_hard = any(v.severity == "hard" for v in violations)
    has_soft = any(v.severity == "soft" for v in violations)
    return Tier0AuditResult(
        passed=not violations,
        has_hard_violation=has_hard,
        has_soft_signal=has_soft,
        violations=tuple(violations),
        invalid_pages=tuple(invalid_pages),
        allowed_pages=tuple(sorted(ledger.all_allowed_pages())),
        elapsed_ms=elapsed_ms,
    )


def _deterministic_summary(
    tier0: Tier0AuditResult,
    *,
    language: str,
) -> str:
    is_zh = str(language or "").lower().startswith("zh")
    if tier0.invalid_pages:
        bad = ", ".join(f"[p.{p}]" for p in tier0.invalid_pages)
        allowed = (
            ", ".join(f"[p.{p}]" for p in tier0.allowed_pages)
            if tier0.allowed_pages
            else ("无" if is_zh else "none")
        )
        return (
            f"检测到未核实页码引用 {bad}（本轮已读合法页码：{allowed}），建议使用「严格核验重答」重新校对。"
            if is_zh
            else f"Detected unverified page citation(s) {bad} (verified pages this turn: {allowed}). Consider running strict verification."
        )
    codes = {v.code for v in tier0.violations}
    if "formula_self_contradiction" in codes or "evidence_formula_denial" in codes:
        return (
            "检测到公式表述与原文或自身公式存在冲突，建议使用「严格核验重答」复核。"
            if is_zh
            else "Detected a conflict with a displayed formula or source equation. Consider running strict verification."
        )
    if "formula_sign_or_value_mismatch" in codes:
        return (
            "检测到公式符号或系数与已读原文不一致，建议使用「严格核验重答」核对。"
            if is_zh
            else "Detected a formula sign or value mismatch against the source. Consider running strict verification."
        )
    if "unverified_global_absence" in codes:
        return (
            "尚未检索整本书，不能断言全书不存在相关内容；建议使用「严格核验重答」或缩小范围表述。"
            if is_zh
            else "Whole-book absence cannot be claimed without searching the entire book."
        )
    return (
        "检索置信度较低且回答包含具体页码或公式断言，建议复核或点击「严格核验重答」。"
        if is_zh
        else "Retrieval confidence is low for these specific citations; consider strict verification."
    )


async def emit_grounding_correction_observation(
    stream: StreamBus,
    *,
    tier0: Tier0AuditResult,
    summary: str,
    source: str,
    stage: str,
    violations: Sequence[AuditViolation] | None = None,
    can_strict_retry: bool = True,
) -> dict[str, Any]:
    """Emit a ``StreamEventType.OBSERVATION`` correction card for frontend SemanticCallout."""
    active_violations = list(violations if violations is not None else tier0.violations)
    severity = "danger" if tier0.has_hard_violation else "warning"
    payload = {
        "trace_kind": "grounding_correction",
        "severity": severity,
        "violations": [
            {
                "code": v.code,
                "severity": v.severity,
                "message": v.message,
                "detail": dict(v.detail),
            }
            for v in active_violations
        ],
        "invalid_pages": list(tier0.invalid_pages),
        "allowed_pages": list(tier0.allowed_pages),
        "summary": summary,
        "can_strict_retry": bool(can_strict_retry),
    }
    await stream.emit(
        StreamEvent(
            type=StreamEventType.OBSERVATION,
            content="",
            source=source,
            stage=stage,
            metadata=payload,
        )
    )
    return payload


async def _invoke_fast_check_llm(
    *,
    answer_excerpt: str,
    evidence_excerpt: str,
    tier0: Tier0AuditResult,
    language: str,
) -> dict[str, Any] | None:
    from deeptutor.services.llm import complete, get_llm_config

    with task_llm_scope(TaskKind.GROUNDED_FAST_CHECK) as scoped_cfg:
        cfg = scoped_cfg or get_llm_config()
        binding = getattr(cfg, "binding", None) or "openai"
        model = getattr(cfg, "model", None)
        effort = lowest_non_thinking_effort(binding, model)
        prompt_payload = {
            "violations": [
                {"code": v.code, "severity": v.severity, "message": v.message}
                for v in tier0.violations
            ],
            "allowed_pages": list(tier0.allowed_pages),
            "invalid_pages": list(tier0.invalid_pages),
            "answer_excerpt": answer_excerpt[:1200],
            "source_evidence_excerpt": evidence_excerpt[:2500],
        }
        system_prompt = (
            "You are a fast grounding auditor. Inspect the flagged violations against the "
            "allowed_pages and source_evidence_excerpt. Return JSON only: "
            '{"ok": bool, "summary": "one short sentence in '
            + ("Simplified Chinese" if str(language).startswith("zh") else "English")
            + '"}.'
        )
        call_kwargs: dict[str, Any] = {
            "prompt": json.dumps(prompt_payload, ensure_ascii=False),
            "system_prompt": system_prompt,
            "model": model,
            "api_key": getattr(cfg, "api_key", None),
            "base_url": getattr(cfg, "base_url", None),
            "api_version": getattr(cfg, "api_version", None),
            "binding": binding,
            "max_tokens": _TIER1_MAX_TOKENS,
        }
        if effort is not None:
            call_kwargs["reasoning_effort"] = effort
        raw = await complete(**call_kwargs)
        parsed = parse_json_response(raw, fallback=None)
        return parsed if isinstance(parsed, dict) else None


async def run_tier1_fast_check(
    answer_text: str,
    ledger: TurnEvidenceLedger,
    tier0: Tier0AuditResult,
    *,
    context: UnifiedContext,
    stream: StreamBus,
    source: str,
    stage: str,
    language: str = "zh",
    timeout_seconds: float = _TIER1_TIMEOUT_SECONDS,
    can_strict_retry: bool = True,
) -> dict[str, Any] | None:
    """Run Tier-1 fast non-thinking verification on flagged Tier-0 turns.

    Guarantees that any Tier-0 Hard violation ALWAYS emits a grounding correction
    observation even if the fast LLM times out, fails, or returns unparseable text.
    """
    if tier0.passed:
        return None
    _ = context
    evidence_excerpt = "\n\n".join(ledger.read_page_texts)[:2500]
    llm_result: dict[str, Any] | None = None
    try:
        llm_result = await asyncio.wait_for(
            _invoke_fast_check_llm(
                answer_excerpt=answer_text[:1200],
                evidence_excerpt=evidence_excerpt,
                tier0=tier0,
                language=language,
            ),
            timeout=timeout_seconds,
        )
    except Exception:  # noqa: BLE001
        logger.debug("Tier-1 grounded fast check failed/timed out; falling back to Tier-0", exc_info=True)
        llm_result = None

    if not tier0.has_hard_violation:
        # Soft-only signal: silent pass on timeout/None or when fast model confirms ok=True.
        if llm_result is None or (
            isinstance(llm_result, dict) and llm_result.get("ok") is True
        ):
            return None

    summary = ""
    if isinstance(llm_result, dict) and isinstance(llm_result.get("summary"), str):
        summary = llm_result["summary"].strip()
    if not summary:
        summary = _deterministic_summary(tier0, language=language)

    return await emit_grounding_correction_observation(
        stream,
        tier0=tier0,
        summary=summary,
        source=source,
        stage=stage,
        can_strict_retry=can_strict_retry,
    )


__all__ = [
    "AuditViolation",
    "Tier0AuditResult",
    "TurnEvidenceLedger",
    "emit_grounding_correction_observation",
    "evidence_formula_denial_conflict",
    "get_evidence_ledger",
    "run_tier0_audit",
    "run_tier1_fast_check",
]
