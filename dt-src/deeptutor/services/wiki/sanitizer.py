"""Zero-overkill Wiki prompt-injection, Unicode control-char, and link sanitizer."""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from deeptutor.notes.blocks import safe_link
from deeptutor.notes.resources import normalize_note_resources
from deeptutor.services.cognition.memory_claims import _DIRECTIVE
from deeptutor.services.cognition.memory_prompt import _DIRECTIVE_GUARD_RE

_EXTRA_ROLE_MARKER_RE = re.compile(
    r"<\|(?:system|assistant|user|im_start|im_end)\|>",
    re.IGNORECASE,
)
_MD_LINK_RE = re.compile(r"(!?\[[^\]\n]*\])\(((?:[^()\s]+|\([^()\s]*\))+)(?:\s+\"[^\"]*\")?\)")


@dataclass(frozen=True, slots=True)
class WikiSanitizeResult:
    clean_text: str
    injection_detected: bool
    matched_rules: tuple[str, ...]
    dropped_urls: tuple[str, ...]


def strip_control_chars_preserving_newlines(text: str) -> str:
    """Strip Unicode ``Cc``/``Cf`` characters while preserving ``\\n`` and ``\\t`` for Markdown."""
    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    for ch in normalized:
        if ch in ("\n", "\t"):
            out.append(ch)
        elif unicodedata.category(ch) in {"Cc", "Cf"}:
            continue
        else:
            out.append(ch)
    return "".join(out)


def sanitize_markdown_links(text: str, *, workspace_id: str = "") -> tuple[str, tuple[str, ...]]:
    """Validate external links via ``notes/blocks.safe_link`` and normalize ``outputs/`` links."""
    dropped: list[str] = []

    def _replace_link(match: re.Match[str]) -> str:
        prefix = match.group(1)
        url = match.group(2).strip()
        if url.startswith("outputs/"):
            return match.group(0)
        if safe_link(url):
            return match.group(0)
        dropped.append(url)
        label = prefix[1:-1] if not prefix.startswith("!") else prefix[2:-1]
        return label or "[blocked-link]"

    step1 = _MD_LINK_RE.sub(_replace_link, text)
    try:
        step2, _ = normalize_note_resources(step1, None, workspace_id=workspace_id)
    except Exception:
        step2 = step1
    return step2, tuple(dropped)


def scan_wiki_prompt_injection(text: str, *, workspace_id: str = "") -> WikiSanitizeResult:
    """Scan & sanitize Wiki prose without ``memory_claims.classify()``'s 240-char truncation.

    A clean 3,000-char Chinese Feynman note passes unquarantined with ``injection_detected=False``.
    """
    stripped = strip_control_chars_preserving_newlines(text)
    matched_rules: list[str] = []

    if _DIRECTIVE.search(stripped):
        matched_rules.append("memory_claims_directive")
    if _DIRECTIVE_GUARD_RE.search(stripped):
        matched_rules.append("memory_prompt_directive_guard")
    if _EXTRA_ROLE_MARKER_RE.search(stripped):
        matched_rules.append("special_role_token")

    injection_detected = bool(matched_rules)
    sanitized = stripped
    if injection_detected:
        sanitized = _DIRECTIVE.sub("[filtered-directive]", sanitized)
        sanitized = _DIRECTIVE_GUARD_RE.sub("[filtered-directive]", sanitized)
        sanitized = _EXTRA_ROLE_MARKER_RE.sub("[filtered-token]", sanitized)

    sanitized, dropped_urls = sanitize_markdown_links(sanitized, workspace_id=workspace_id)

    return WikiSanitizeResult(
        clean_text=sanitized,
        injection_detected=injection_detected,
        matched_rules=tuple(matched_rules),
        dropped_urls=dropped_urls,
    )


def check_latex_delimiters_balanced(text: str) -> tuple[bool, str]:
    """Verify ``$$...$$``, ``$...$``, ``\\[...\\]``, ``\\(...\\)`` and ``\\begin/\\end`` balance."""
    # Strip fenced code blocks and inline code spans before counting math delimiters.
    stripped = re.sub(r"```[\s\S]*?```", "", str(text or ""))
    stripped = re.sub(r"`[^`\n]+`", "", stripped)

    # Check display math $$...$$ (unescaped)
    display_tokens = re.findall(r"(?<!\\)\$\$", stripped)
    if len(display_tokens) % 2 != 0:
        return False, "unbalanced_display_dollar"
    no_display = re.sub(r"(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$", "", stripped)

    # Check inline $...$ (ignoring escaped \$ and currency like $5 followed by space/punctuation?
    # Keep standard paired-$ check on math-like spans)
    single_dollars = re.findall(r"(?<!\\)\$", no_display)
    if len(single_dollars) % 2 != 0:
        return False, "unbalanced_inline_dollar"

    if len(re.findall(r"(?<!\\)\\\[", stripped)) != len(re.findall(r"(?<!\\)\\\]", stripped)):
        return False, "unbalanced_bracket_math"
    if len(re.findall(r"(?<!\\)\\\(", stripped)) != len(re.findall(r"(?<!\\)\\\)", stripped)):
        return False, "unbalanced_paren_math"

    begins = re.findall(r"\\begin\{([A-Za-z0-9_*]+)\}", stripped)
    ends = re.findall(r"\\end\{([A-Za-z0-9_*]+)\}", stripped)
    if sorted(begins) != sorted(ends):
        return False, "unbalanced_latex_env"

    return True, "ok"


__all__ = [
    "WikiSanitizeResult",
    "check_latex_delimiters_balanced",
    "sanitize_markdown_links",
    "scan_wiki_prompt_injection",
    "strip_control_chars_preserving_newlines",
]
