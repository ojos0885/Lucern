"""ScholarPhi-inspired cross-page formula symbol & defined-term glossary.

Textbooks and research papers routinely define a mathematical symbol once on an
early page (e.g. "where $\\alpha$ denotes the step size" on page 4) and reuse it
dozens of pages later without repeating the definition.

This module deterministically scans a material's extracted units to build a
source-grounded symbol & definition index cached per material revision:
- ``symbol`` entries: LaTeX or Unicode mathematical symbols paired with their
  explicit in-text "nonce" definitions, first defining locator, exact quote for
  highlight-on-jump, and cross-page occurrence locators.
- ``term`` entries: formal textbook definitions ("定义 2.1", "Definition 3",
  bold/quoted defined concepts) with first locator and grounded quote.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from deeptutor.services.file_io import atomic_write_text

if TYPE_CHECKING:
    from deeptutor.reading.store import ReadingStore

SYMBOL_GLOSSARY_FILENAME = "symbol_glossary.json"
GLOSSARY_SCHEMA_VERSION = 3
MAX_UNITS_SCANNED = 500
MAX_ENTRIES = 160
MAX_OCCURRENCES_PER_ENTRY = 16

_LATEX_TO_UNICODE: dict[str, str] = {
    r"\alpha": "α",
    r"\beta": "β",
    r"\gamma": "γ",
    r"\delta": "δ",
    r"\epsilon": "ϵ",
    r"\varepsilon": "ε",
    r"\zeta": "ζ",
    r"\eta": "η",
    r"\theta": "θ",
    r"\vartheta": "ϑ",
    r"\iota": "ι",
    r"\kappa": "κ",
    r"\lambda": "λ",
    r"\mu": "μ",
    r"\nu": "ν",
    r"\xi": "ξ",
    r"\pi": "π",
    r"\rho": "ρ",
    r"\sigma": "σ",
    r"\tau": "τ",
    r"\upsilon": "υ",
    r"\phi": "ϕ",
    r"\varphi": "φ",
    r"\chi": "χ",
    r"\psi": "ψ",
    r"\omega": "ω",
    r"\Gamma": "Γ",
    r"\Delta": "Δ",
    r"\Theta": "Θ",
    r"\Lambda": "Λ",
    r"\Xi": "Ξ",
    r"\Pi": "Π",
    r"\Sigma": "Σ",
    r"\Phi": "Φ",
    r"\Psi": "Ψ",
    r"\Omega": "Ω",
    r"\nabla": "∇",
    r"\partial": "∂",
    r"\ell": "ℓ",
    r"\infty": "∞",
}

_WRAPPER_CMD_RE = re.compile(
    r"\\(?:mathbf|mathbb|mathcal|mathrm|mathit|mathsf|boldsymbol|hat|tilde|bar|vec|overline)\{([^{}]+)\}"
)

# Stopwords that are prose/numbers rather than meaningful mathematical symbols
_IGNORED_PLAIN_SYMBOLS = {
    "",
    "0",
    "1",
    "2",
    "3",
    "an",
    "the",
    "is",
    "in",
    "of",
    "to",
    "and",
    "or",
}

# Pattern 1: "$sym$ denotes/表示 definition"
_SYM_FIRST_RE = re.compile(
    r"(?:\$([^$\n]{1,44})\$|\\\(([^)\n]{1,44})\\\))\s*"
    r"(?:denotes|represents|is defined as|stands for|signifies|measures|"
    r"is the|are the|表示|代表|定义为|记为|记作|称为|指代|刻画|度量)\s*"
    r"([^.,;。，；\n]{3,140}?)(?=\s+(?:and|or)\s+(?:\$|\\\(|[*「])|[.,;。，；\n]|$)",
    re.IGNORECASE,
)

# Pattern 2: "where/其中 $sym$ is/表示 definition"
_WHERE_SYM_RE = re.compile(
    r"(?:where|here|with|given|其中|式中|这里|此处|设|令)\s*"
    r"(?:\$([^$\n]{1,44})\$|\\\(([^)\n]{1,44})\\\))\s*"
    r"(?:is the|is a|is an|is|are|denotes|represents|be|"
    r"表示|代表|为|是|定义为|记为|指)?\s*"
    r"([^.,;。，；\n]{3,140}?)(?=\s+(?:and|or)\s+(?:\$|\\\(|[*「])|[.,;。，；\n]|$)",
    re.IGNORECASE,
)

# Pattern 3: "Let/把 definition be denoted by/记作 $sym$"
_REVERSE_SYM_RE = re.compile(
    r"(?:let|denote|define|把|将|称)\s*"
    r"([^$\\\n。；;]{3,64}?)\s*"
    r"(?:be denoted by|denoted by|denoted as|记作|记为|表示为|定义为)\s*"
    r"(?:\$([^$\n]{1,44})\$|\\\(([^)\n]{1,44})\\\))",
    re.IGNORECASE,
)

# Pattern 4: Plain/Unicode symbol notation (e.g. PDF text extraction without '$')
_GREEK_ASCII_NAMES = (
    "alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|"
    "lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|nabla"
)
_GREEK_ASCII_SET: frozenset[str] = frozenset(_GREEK_ASCII_NAMES.split("|"))
_PLAIN_SYM_RE = re.compile(
    r"(?:其中|式中|这里|设|令|\bwhere\b|\bhere\b)\s*"
    rf"((?:{_GREEK_ASCII_NAMES})\b|"
    r"[α-ωΑ-Ω∇∂ℓ](?:_[A-Za-z0-9]+)?|[A-Za-z](?:_[A-Za-z0-9]{1,6})?|[A-Z]\([A-Za-z0-9,|]+\))\s*"
    r"(?:表示|代表|定义为|记为|为|是|denotes\b|represents\b|is the\b|is a\b)\s*"
    r"([^.;,。；，\n]{3,120})",
    re.IGNORECASE,
)
_PLAIN_LET_SYM_RE = re.compile(
    rf"\bLet\s+((?:{_GREEK_ASCII_NAMES})\b|[A-Z](?:_[A-Za-z0-9]{{1,6}})?|[α-ωΑ-Ω∇∂ℓ])\s+"
    r"(?:be\s+(?:a|an|the)|denote\s+(?:a|an|the)?)\s+([^.;,。；，\n]{4,140})",
)
_PLAIN_MULTI_SYM_RE = re.compile(
    r"\b(?:where|here|with)\s+"
    r"([A-Z](?:_[A-Za-z0-9]{1,4})?(?:\s*,\s*[A-Z](?:_[A-Za-z0-9]{1,4})?){1,3},?\s+and\s+[A-Z](?:_[A-Za-z0-9]{1,4})?)\s+"
    r"(?:are|denote|represent)\s+(?:the\s+)?([^.;。；\n]{4,140})",
    re.IGNORECASE,
)

_MATH_CONTEXT_RE = re.compile(
    r"[=$∑∫∂∇^α-ω]|\\[a-zA-Z]+|[+*/]\s*\w|公式|方程|变量|系数|概率|矩阵|函数|速度|时间|温度|"
    r"\b(?:equation|formula|coefficient|variable|constant|probability|matrix|density|distance|velocity|time|temperature|slope|rate|radius)\b",
    re.IGNORECASE,
)

# Pattern 5: Formal Textbook Definitions ("定义 1.2 (熵): ..." / "Definition 2.1 (Entropy). ...")
_FORMAL_TERM_RE = re.compile(
    r"(?:定义|Definition)\s*[\d.]*\s*"
    r"(?:[（(]([^）)\n]{2,44})[）)]|[:：.]?\s*\*\*([^*\n]{2,44})\*\*)\s*"
    r"[:：.—-]?\s*([^\n。]{6,180})"
)
_PLAIN_FORMAL_DEF_RE = re.compile(
    r"(?m)^\s*(?:Definition|定义)\s+(\d+(?:\.\d+)*)\s*[.:：]\s*([^\n]{12,180})"
)

# Pattern 6: Bold / Guillemet defined concept ("**交叉熵**是指..." / "**Cross-entropy** is defined as...")
_INLINE_TERM_RE = re.compile(
    r"(?:\*\*([^*\n]{2,40})\*\*|「([^」\n]{2,32})」|《([^》\n]{2,32})》)\s*"
    r"(?:定义为|是指|被称为|称为|is defined as|refers to)\s*"
    r"([^.;。；\n]{6,160})",
    re.IGNORECASE,
)


def _clean_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _compact_ocr_latex(tex: str) -> str:
    """Tighten MinerU OCR spaced scripts/braces (`B _ { 1 } , B _ { 2 }` -> `B_{1}, B_{2}`)."""
    from deeptutor.utils.latex.text_safe import compact_ocr_latex

    return compact_ocr_latex(tex)


def _has_balanced_latex(tex: str) -> bool:
    """Ensure `{}` braces and `\\left`/`\\right` pairs are balanced so broken OCR fragments are dropped."""
    depth = 0
    i = 0
    n = len(tex)
    while i < n:
        ch = tex[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    if depth != 0:
        return False
    lefts = len(re.findall(r"\\left(?![A-Za-z])", tex))
    rights = len(re.findall(r"\\right(?![A-Za-z])", tex))
    if lefts != rights:
        return False
    if tex.endswith(("\\", "_", "^")):
        return False
    return True


def _strip_equality_rhs(raw_symbol: str) -> str:
    """Keep LHS of top-level `\\alpha = 0.01` without ever splitting inside `{...}` like `\\sum_{i=1}`."""
    cleaned = raw_symbol.strip()
    for sep in (":=", "\\triangleq", "\\equiv", "="):
        depth = 0
        i = 0
        n = len(cleaned)
        sep_len = len(sep)
        while i <= n - sep_len:
            ch = cleaned[i]
            if ch == "\\" and sep[0] != "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "{":
                depth += 1
                i += 1
                continue
            if ch == "}":
                depth = max(0, depth - 1)
                i += 1
                continue
            if depth == 0 and cleaned[i : i + sep_len] == sep:
                lhs = cleaned[:i].strip()
                if lhs and _has_balanced_latex(lhs):
                    return lhs
                break
            i += 1
    return cleaned


def normalize_math_symbol(raw_symbol: str) -> tuple[str, str]:
    """Return ``(display_latex, plain_symbol)`` for deduplication & DOM matching."""
    latex = _strip_equality_rhs(raw_symbol.strip().strip("$").strip())
    latex = re.sub(r"^\\\(|\\\)$", "", latex).strip()
    latex = _compact_ocr_latex(latex)
    plain = latex
    # Unwrap styling commands like \mathbf{x} -> x
    for _ in range(3):
        next_plain = _WRAPPER_CMD_RE.sub(r"\1", plain)
        if next_plain == plain:
            break
        plain = next_plain
    for cmd, uni in _LATEX_TO_UNICODE.items():
        plain = re.sub(re.escape(cmd) + r"(?![A-Za-z])", uni, plain)
    plain = plain.replace("{", "").replace("}", "").replace("\\,", "").replace("\\;", "")
    plain = re.sub(r"\s+", "", plain)
    return latex, plain


def _clean_definition(raw_def: str) -> str:
    from deeptutor.utils.latex.text_safe import compact_ocr_latex_in_markdown, truncate_math_safe

    text = _clean_whitespace(raw_def)
    text = text.strip(" ,;:，；：。.")
    # Remove unbalanced trailing markdown markers
    text = re.sub(r"^[:：=\-—]+\s*", "", text)
    text = compact_ocr_latex_in_markdown(text)
    return truncate_math_safe(text, 180, suffix="")


def _extract_quote_around(unit_text: str, start: int, end: int) -> str:
    """Extract a clean single-sentence context quote for ReaderPane highlight jump (math-safe)."""
    from deeptutor.utils.latex.text_safe import extract_math_safe_window

    left = max(0, start - 36)
    right = min(len(unit_text), end + 48)
    # Snap to line boundaries when possible so TextQuoteSelector matches cleanly
    line_start = unit_text.rfind("\n", left, start)
    if line_start != -1:
        left = line_start + 1
    line_end = unit_text.find("\n", end, right)
    if line_end != -1:
        right = line_end
    snippet = extract_math_safe_window(unit_text, left, right, max_len=180)
    return _clean_whitespace(snippet)


def _is_valid_symbol(latex: str, plain: str) -> bool:
    if not plain or len(plain) > 28 or len(latex) > 44:
        return False
    if "$" in latex or not _has_balanced_latex(latex):
        return False
    if plain.casefold() in _IGNORED_PLAIN_SYMBOLS:
        return False
    if re.fullmatch(r"[\d.\-–—()（）\s]+", plain):
        return False
    # Reject bare big-operator fragments such as `\sum_{i` or lone `\sum`
    if re.fullmatch(r"\\(?:sum|prod|int|oint|lim)(?:_\{[^}]*\})?(?:\^\{[^}]*\})?", latex):
        return False
    # Avoid long English words accidentally wrapped in $...$ (allow standard Greek symbol names)
    if re.fullmatch(r"[A-Za-z]{6,}", plain) and plain.casefold() not in _GREEK_ASCII_SET:
        return False
    return True


def _symbol_occurs_in_unit(unit_text: str, latex: str, plain: str) -> bool:
    if latex and len(latex) >= 2 and latex in unit_text:
        return True
    if not plain:
        return False
    if re.fullmatch(r"[A-Za-z0-9_]+", plain):
        # Single ASCII letters like 'x' or 'n' are too noisy unless wrapped in math
        if len(plain) == 1:
            return bool(
                re.search(
                    rf"(?:\$[^$\n]*\b{re.escape(plain)}\b[^$\n]*\$|\\\([^)\n]*\b{re.escape(plain)}\b[^)\n]*\\\))",
                    unit_text,
                )
            )
        return re.search(rf"(?<![A-Za-z0-9]){re.escape(plain)}(?![A-Za-z0-9])", unit_text) is not None
    return plain in unit_text


def extract_symbol_glossary_from_units(
    units: list[tuple[int, str]],
    *,
    unit_kind: str = "page",
) -> list[dict[str, Any]]:
    """Deterministically extract deduplicated symbol & term definitions from `(locator, text)` pairs."""
    entries_by_key: dict[str, dict[str, Any]] = {}

    def _register(
        *,
        kind: Literal["symbol", "term"],
        raw_symbol: str,
        raw_definition: str,
        locator: int,
        unit_text: str,
        span: tuple[int, int],
    ) -> None:
        if len(entries_by_key) >= MAX_ENTRIES:
            return
        definition = _clean_definition(raw_definition)
        if len(definition) < 3:
            return

        if kind == "symbol":
            latex, plain = normalize_math_symbol(raw_symbol)
            if not _is_valid_symbol(latex, plain):
                return
            dedupe_key = f"sym:{plain}"
            display_symbol = latex
        else:
            term = _clean_whitespace(raw_symbol).strip("*「」《》()（） ")
            if len(term) < 2 or len(term) > 44:
                return
            # Never index bare section / equation numbers (e.g. "5.2", "1.2.3") as defined terms
            if re.fullmatch(r"[\d.\-–—()（）\s]+", term):
                return
            latex = term
            plain = term
            dedupe_key = f"term:{term.casefold()}"
            display_symbol = term

        if dedupe_key in entries_by_key:
            return

        entry_id = hashlib.sha1(f"{dedupe_key}:{locator}".encode("utf-8"), usedforsecurity=False).hexdigest()[:12]
        quote = _extract_quote_around(unit_text, span[0], span[1])
        entries_by_key[dedupe_key] = {
            "id": f"sg_{entry_id}",
            "kind": kind,
            "symbol": display_symbol,
            "plain_symbol": plain,
            "definition": definition,
            "first_locator": locator,
            "unit_kind": unit_kind,
            "context_quote": quote,
            "occurrences": [locator],
        }

    for locator, text in units[:MAX_UNITS_SCANNED]:
        if not text or not text.strip():
            continue

        for match in _SYM_FIRST_RE.finditer(text):
            sym = match.group(1) or match.group(2) or ""
            _register(
                kind="symbol",
                raw_symbol=sym,
                raw_definition=match.group(3) or "",
                locator=locator,
                unit_text=text,
                span=match.span(),
            )

        for match in _WHERE_SYM_RE.finditer(text):
            sym = match.group(1) or match.group(2) or ""
            _register(
                kind="symbol",
                raw_symbol=sym,
                raw_definition=match.group(3) or "",
                locator=locator,
                unit_text=text,
                span=match.span(),
            )

        for match in _REVERSE_SYM_RE.finditer(text):
            sym = match.group(2) or match.group(3) or ""
            _register(
                kind="symbol",
                raw_symbol=sym,
                raw_definition=match.group(1) or "",
                locator=locator,
                unit_text=text,
                span=match.span(),
            )

        for match in _PLAIN_SYM_RE.finditer(text):
            if re.fullmatch(r"[a-zA-Z]", match[1]) and not _MATH_CONTEXT_RE.search(
                text[max(0, match.start() - 120) : match.end()]
            ):
                continue
            _register(
                kind="symbol",
                raw_symbol=match.group(1) or "",
                raw_definition=match.group(2) or "",
                locator=locator,
                unit_text=text,
                span=match.span(),
            )

        for match in _PLAIN_LET_SYM_RE.finditer(text):
            _register(
                kind="symbol",
                raw_symbol=match.group(1),
                raw_definition=match.group(2),
                locator=locator,
                unit_text=text,
                span=match.span(),
            )

        for match in _PLAIN_MULTI_SYM_RE.finditer(text):
            raw_syms = [
                s.strip()
                for s in re.split(r",|\band\b", match.group(1), flags=re.IGNORECASE)
                if s.strip()
            ]
            defn = match.group(2)
            for sym in raw_syms:
                _register(
                    kind="symbol",
                    raw_symbol=sym,
                    raw_definition=defn,
                    locator=locator,
                    unit_text=text,
                    span=match.span(),
                )

        for match in _PLAIN_FORMAL_DEF_RE.finditer(text):
            def_num = match.group(1)
            def_body = match.group(2).strip()
            _register(
                kind="term",
                raw_symbol=f"Definition {def_num}",
                raw_definition=def_body,
                locator=locator,
                unit_text=text,
                span=match.span(),
            )

        for match in _FORMAL_TERM_RE.finditer(text):
            term = match.group(1) or match.group(2) or ""
            _register(
                kind="term",
                raw_symbol=term,
                raw_definition=match.group(3) or "",
                locator=locator,
                unit_text=text,
                span=match.span(),
            )

        for match in _INLINE_TERM_RE.finditer(text):
            term = match.group(1) or match.group(2) or match.group(3) or ""
            _register(
                kind="term",
                raw_symbol=term,
                raw_definition=match.group(4) or "",
                locator=locator,
                unit_text=text,
                span=match.span(),
            )

    entries = list(entries_by_key.values())
    if not entries:
        return []

    # Second pass: populate cross-page occurrence locators so readers see where each symbol reappears
    for locator, text in units[:MAX_UNITS_SCANNED]:
        if not text:
            continue
        for entry in entries:
            occ: list[int] = entry["occurrences"]
            if len(occ) >= MAX_OCCURRENCES_PER_ENTRY or locator in occ:
                continue
            if entry["kind"] == "symbol":
                if _symbol_occurs_in_unit(text, entry["symbol"], entry["plain_symbol"]):
                    occ.append(locator)
            else:
                if entry["plain_symbol"] in text:
                    occ.append(locator)

    # Symbols first (ordered by first appearance), then defined terms
    entries.sort(key=lambda item: (0 if item["kind"] == "symbol" else 1, int(item["first_locator"])))
    return entries


def _cache_path(store: "ReadingStore", material_id: str) -> Path:
    return store._dir(material_id) / SYMBOL_GLOSSARY_FILENAME


def get_symbol_glossary(
    store: "ReadingStore",
    material_id: str,
    *,
    force_rebuild: bool = False,
) -> dict[str, Any]:
    """Load or build the revision-keyed ScholarPhi symbol glossary for ``material_id``."""
    manifest = store.manifest(material_id)
    cache_file = _cache_path(store, material_id)

    if not force_rebuild and cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if (
                isinstance(cached, dict)
                and cached.get("schema_version") == GLOSSARY_SCHEMA_VERSION
                and cached.get("revision") == manifest.revision
                and isinstance(cached.get("entries"), list)
            ):
                return {
                    "material_id": manifest.material_id,
                    "revision": manifest.revision,
                    "unit_kind": manifest.unit,
                    "unit_count": manifest.unit_count,
                    "entries": cached["entries"],
                    "symbol_count": sum(1 for e in cached["entries"] if e.get("kind") == "symbol"),
                    "term_count": sum(1 for e in cached["entries"] if e.get("kind") == "term"),
                    "updated_at": cached.get("updated_at"),
                }
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pass

    limit = min(manifest.unit_count, MAX_UNITS_SCANNED)
    units: list[tuple[int, str]] = []
    for locator in range(1, limit + 1):
        try:
            text = store.revision_unit_text(material_id, manifest.revision, locator)
        except Exception:
            continue
        units.append((locator, text))

    entries = extract_symbol_glossary_from_units(units, unit_kind=manifest.unit)
    now_ts = time.time()
    payload_to_store = {
        "schema_version": GLOSSARY_SCHEMA_VERSION,
        "revision": manifest.revision,
        "updated_at": now_ts,
        "entries": entries,
    }
    try:
        atomic_write_text(
            cache_file,
            json.dumps(payload_to_store, ensure_ascii=False, indent=2),
        )
    except OSError:
        pass

    return {
        "material_id": manifest.material_id,
        "revision": manifest.revision,
        "unit_kind": manifest.unit,
        "unit_count": manifest.unit_count,
        "entries": entries,
        "symbol_count": sum(1 for e in entries if e.get("kind") == "symbol"),
        "term_count": sum(1 for e in entries if e.get("kind") == "term"),
        "updated_at": now_ts,
    }


SYMBOL_LOOKUPS_FILENAME = "symbol_lookups.json"


def select_relevant_symbols(
    payload: dict[str, Any],
    *,
    query: str = "",
    locator: int | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Deterministically pick the most relevant textbook symbol definitions for tutor/SymPy grounding."""
    entries = payload.get("entries")
    if not isinstance(entries, list) or not entries:
        return []
    q = (query or "").strip().lower()
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        sym = str(entry.get("symbol") or "").strip()
        plain = str(entry.get("plain_symbol") or sym).strip()
        defn = str(entry.get("definition") or "").strip()
        if not sym or not defn:
            continue
        score = 0
        if q:
            if sym.lower() in q or plain.lower() in q:
                score += 10
            elif any(tok in defn.lower() for tok in re.findall(r"[A-Za-z0-9\u4e00-\u9fff]{2,}", q)[:8]):
                score += 4
        if locator is not None:
            occs = entry.get("occurrences") or []
            if locator == entry.get("first_locator") or locator in occs:
                score += 6
        if entry.get("kind") == "symbol":
            score += 1
        scored.append((score, -idx, entry))
    scored.sort(key=lambda row: (-row[0], -row[1]))
    chosen = [row[2] for row in scored[: max(1, int(limit))]]
    return [
        {
            "symbol": str(e.get("symbol") or ""),
            "plain_symbol": str(e.get("plain_symbol") or e.get("symbol") or ""),
            "definition": str(e.get("definition") or "")[:120],
            "first_locator": int(e.get("first_locator") or 1),
            "kind": str(e.get("kind") or "symbol"),
        }
        for e in chosen
    ]


def record_symbol_lookup(
    store: "ReadingStore",
    material_id: str,
    symbol: str,
    *,
    threshold: int = 2,
) -> dict[str, Any]:
    """Track repeated symbol lookups per material and nudge FSRS-6 symbol card creation at >= threshold."""
    norm = normalize_math_symbol(symbol)
    if isinstance(norm, tuple):
        clean_sym = str(norm[1] or norm[0] or "").strip()
    else:
        clean_sym = str(norm or "").strip()
    clean_sym = clean_sym or str(symbol or "").strip()
    if not clean_sym:
        return {"symbol": "", "lookup_count": 0, "suggest_fsrs_card": False}
    lookups_file = store._dir(material_id) / SYMBOL_LOOKUPS_FILENAME
    counts: dict[str, int] = {}
    if lookups_file.is_file():
        try:
            raw = json.loads(lookups_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                counts = {str(k): int(v) for k, v in raw.items() if isinstance(v, (int, float))}
        except (OSError, ValueError):
            counts = {}
    next_count = counts.get(clean_sym, 0) + 1
    counts[clean_sym] = next_count
    try:
        atomic_write_text(
            lookups_file,
            json.dumps(counts, ensure_ascii=False, indent=2),
        )
    except OSError:
        pass
    return {
        "material_id": material_id,
        "symbol": clean_sym,
        "lookup_count": next_count,
        "suggest_fsrs_card": next_count >= max(1, int(threshold)),
    }


__all__ = [
    "SYMBOL_GLOSSARY_FILENAME",
    "SYMBOL_LOOKUPS_FILENAME",
    "extract_symbol_glossary_from_units",
    "get_symbol_glossary",
    "normalize_math_symbol",
    "record_symbol_lookup",
    "select_relevant_symbols",
]
