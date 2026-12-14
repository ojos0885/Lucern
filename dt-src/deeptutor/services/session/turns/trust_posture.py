"""Deterministic 4-state TrustPosture calibration and risky shell/SQL command scanner."""

from __future__ import annotations

import re

from deeptutor.core.turn_request import CognitiveLensId, TrustPostureMeta

_EXPLORATION_LENSES = frozenset({"analogy", "stakes", "visual_sketch"})

_RISKY_FENCED_BLOCK_RE = re.compile(
    r"```(?:bash|sh|zsh|shell|powershell|pwsh|cmd|bat|sql)\b[^\n]*\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)
_ANY_FENCED_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_SPAN_RE = re.compile(r"(?<!`)(`+)([^`\n]+?)\1(?!`)")

_RISKY_COMMAND_PATTERNS: tuple[re.Pattern[str], ...] = (
    # POSIX / macOS / Linux destructive file / disk / permission / git commands
    re.compile(r"\brm\s+(?:-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r|--no-preserve-root)\b"),
    re.compile(r"\bmkfs(?:\.[a-z0-9]+)?\b", re.IGNORECASE),
    re.compile(r"\bdd\s+if=", re.IGNORECASE),
    re.compile(r"\bchmod\s+(?:-R\s+)?777\b", re.IGNORECASE),
    re.compile(r"\bgit\s+reset\s+--hard\b", re.IGNORECASE),
    re.compile(r"\bgit\s+push\s+(?:[^\n]*\s)?(?:--force|-f)\b", re.IGNORECASE),
    re.compile(r"(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:sh|bash|zsh)\b", re.IGNORECASE),
    # PowerShell / Windows cmd destructive commands
    re.compile(r"\bRemove-Item\b[^\n]*(?:-Recurse|-Force)", re.IGNORECASE),
    re.compile(r"\b(?:del|erase)\b[^\n]*(?:/s\b|/q\b)", re.IGNORECASE),
    re.compile(r"\brmdir\b[^\n]*/s\b", re.IGNORECASE),
    # SQL destructive schema/table operations
    re.compile(r"\bDROP\s+(?:TABLE|DATABASE|SCHEMA)\b", re.IGNORECASE),
    re.compile(r"\bTRUNCATE\s+TABLE\b", re.IGNORECASE),
    # Privileged execution & firewall modifications (S2 §6.2)
    re.compile(r"\bsudo\s+", re.IGNORECASE),
    re.compile(r"\biptables\b", re.IGNORECASE),
    re.compile(r"\bufw\b", re.IGNORECASE),
)

_SQL_DELETE_RE = re.compile(r"\bDELETE\s+FROM\b", re.IGNORECASE)
_SQL_WHERE_RE = re.compile(r"\bWHERE\b", re.IGNORECASE)

_PAGE_LOCATOR_RE = re.compile(
    r"(?:\[pp?\.?\s*\d+(?:\s*[-–—,]\s*(?:pp?\.?\s*)?\d+)*\]"
    r"|[\[【]\s*第\s*\d+(?:\s*[-–—,]\s*\d+)*\s*页\s*[\]】]"
    r"|(?<![A-Za-z0-9_/])pp?\.\s*\d+(?:\s*[-–—]\s*\d+)?"
    r"|第\s*\d+(?:\s*[-–—]\s*\d+)?\s*页)",
    re.IGNORECASE,
)
_TIMESTAMP_LOCATOR_RE = re.compile(r"\[\d{1,2}:\d{2}(?::\d{2})?\]")
_EPISTEMIC_FALLBACK_MARKERS: tuple[str, ...] = (
    "当前文档摘录未包含该节",
    "[Not in retrieved excerpt",
    "[补充]",
    "[Supplement]",
)


def _body_has_risky_commands(body: str) -> bool:
    if any(pattern.search(body) for pattern in _RISKY_COMMAND_PATTERNS):
        return True
    for stmt in body.split(";"):
        if _SQL_DELETE_RE.search(stmt) and not _SQL_WHERE_RE.search(stmt):
            return True
    return False


def detect_risky_commands(markdown_text: str) -> bool:
    """Return True if any fenced shell/SQL block or inline backtick code span contains destructive commands."""
    raw = str(markdown_text or "")
    if not raw:
        return False
    for block_match in _RISKY_FENCED_BLOCK_RE.finditer(raw):
        body = block_match.group(1) or ""
        if _body_has_risky_commands(body):
            return True
    stripped_fences = _ANY_FENCED_BLOCK_RE.sub(" ", raw)
    for inline_match in _INLINE_CODE_SPAN_RE.finditer(stripped_fences):
        body = inline_match.group(2) or ""
        if _body_has_risky_commands(body):
            return True
    return False


def has_epistemic_fallback_marker(markdown_text: str) -> bool:
    """Return True when the assistant answer explicitly indicates general-knowledge fallback."""
    raw = str(markdown_text or "")
    if not raw:
        return False
    return any(marker in raw for marker in _EPISTEMIC_FALLBACK_MARKERS)


def extract_citation_signals(
    markdown_text: str,
    *,
    source_locators: int = 0,
) -> tuple[int, float]:
    """Deterministically count ``[p.N]`` / ``[MM:SS]`` anchors (+ tool locators) and coverage."""
    raw = str(markdown_text or "")
    page_hits = len(_PAGE_LOCATOR_RE.findall(raw))
    time_hits = len(_TIMESTAMP_LOCATOR_RE.findall(raw))
    total_locators = max(0, int(source_locators or 0)) + page_hits + time_hits
    if total_locators <= 0:
        return 0, 0.0
    sentences = [seg for seg in re.split(r"[。！？.!?\n]+", raw) if seg.strip()]
    denom = max(1, len(sentences))
    coverage = min(1.0, round(total_locators / denom, 3))
    return total_locators, coverage


def compute_trust_posture(
    *,
    had_sources: bool = False,
    locator_count: int = 0,
    citation_coverage: float | None = None,
    active_lens: CognitiveLensId | None = None,
    high_risk_domain: bool = False,
    stage: str | None = None,
    epistemic_fallback_triggered: bool = False,
    tutor_consistency: str = "unchecked",
    consistency_warning: str = "",
    command_safety_applied: bool = False,
) -> TrustPostureMeta:
    """Compute deterministic 4-state TrustPostureMeta via strict 5-level priority rules."""
    safe_locators = max(0, int(locator_count or 0))
    safe_coverage = (
        min(1.0, max(0.0, float(citation_coverage)))
        if citation_coverage is not None
        else 0.0
    )

    if tutor_consistency == "mismatch":
        consistency_status = "mismatch"
    elif tutor_consistency in ("ok", "aligned", "consistent"):
        consistency_status = "ok"
    else:
        consistency_status = "unchecked"

    warning_text = str(consistency_warning or "").strip()[:400]

    # Priority 1: solver / tutor consistency conflict overrides everything (including grounded)
    if consistency_status == "mismatch":
        return TrustPostureMeta(
            posture="verification_conflict",
            evidence_basis="solver_conflict",
            locator_count=safe_locators,
            citation_coverage=safe_coverage,
            epistemic_fallback_triggered=bool(epistemic_fallback_triggered),
            active_lens=active_lens,
            consistency_status="mismatch",
            consistency_warning=warning_text,
            command_safety_applied=bool(command_safety_applied),
        )

    # Priority 2: exploration lenses, high-risk domains, or ungrounded feynman_invite warm-up.
    # If a feynman_invite turn is already bound to a source AND cites >=1 page/locator,
    # do NOT contradict the answer by labeling it "exploration / unbound single source".
    is_ungrounded_feynman = (stage == "feynman_invite") and not (
        had_sources and safe_locators > 0
    )
    if active_lens in _EXPLORATION_LENSES or high_risk_domain or is_ungrounded_feynman:
        if active_lens in _EXPLORATION_LENSES:
            basis = f"lens:{active_lens}"
        elif high_risk_domain:
            basis = "high_risk_domain"
        else:
            basis = "stage:feynman_invite"
        return TrustPostureMeta(
            posture="exploration",
            evidence_basis=basis,
            locator_count=safe_locators,
            citation_coverage=safe_coverage,
            epistemic_fallback_triggered=bool(epistemic_fallback_triggered),
            active_lens=active_lens,
            consistency_status=consistency_status,
            consistency_warning=warning_text,
            command_safety_applied=bool(command_safety_applied),
        )

    # Priority 3: explicit epistemic fallback to general subject guidance
    if epistemic_fallback_triggered:
        return TrustPostureMeta(
            posture="general_pedagogy",
            evidence_basis="epistemic_fallback",
            locator_count=safe_locators,
            citation_coverage=safe_coverage,
            epistemic_fallback_triggered=True,
            active_lens=active_lens,
            consistency_status=consistency_status,
            consistency_warning=warning_text,
            command_safety_applied=bool(command_safety_applied),
        )

    # Priority 4: source-grounded response with >=1 locator
    if had_sources and safe_locators > 0:
        return TrustPostureMeta(
            posture="grounded",
            evidence_basis="sources",
            locator_count=safe_locators,
            citation_coverage=safe_coverage,
            epistemic_fallback_triggered=False,
            active_lens=active_lens,
            consistency_status=consistency_status,
            consistency_warning=warning_text,
            command_safety_applied=bool(command_safety_applied),
        )

    # Priority 5: general pedagogy fallback
    return TrustPostureMeta(
        posture="general_pedagogy",
        evidence_basis="pedagogy",
        locator_count=safe_locators,
        citation_coverage=safe_coverage,
        epistemic_fallback_triggered=bool(epistemic_fallback_triggered),
        active_lens=active_lens,
        consistency_status=consistency_status,
        consistency_warning=warning_text,
        command_safety_applied=bool(command_safety_applied),
    )


__all__ = [
    "compute_trust_posture",
    "detect_risky_commands",
    "extract_citation_signals",
    "has_epistemic_fallback_marker",
]
