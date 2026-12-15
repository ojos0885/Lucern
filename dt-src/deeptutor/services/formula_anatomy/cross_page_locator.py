"""Zero-LLM cross-page symbol origin locator over local ReadingStore units.

Invariants:
- Strictly 0 LLM calls, 0 tokens, deterministic local scan (< 50ms typical).
- Strictly read-only: NEVER writes files or creates SQLite rows when a material
  is missing or invalid.
- Reuses ScholarPhi glossary patterns from ``deeptutor.reading.symbol_glossary``
  plus fast local regex matching across material unit files.
"""

from __future__ import annotations

from collections.abc import Sequence
import json
import logging
from pathlib import Path
import re
from typing import Any

from deeptutor.reading.store import (
    _MATERIAL_ID_RE,
    MANIFEST_NAME,
    UNITS_DIR,
    MaterialManifest,
    ReadingStore,
)
from deeptutor.reading.symbol_glossary import (
    GLOSSARY_SCHEMA_VERSION,
    SYMBOL_GLOSSARY_FILENAME,
    extract_symbol_glossary_from_units,
    normalize_math_symbol,
)
from deeptutor.utils.latex.text_safe import extract_math_safe_window

from .schemas import FormulaCrossPageOrigin, FormulaSymbolItem

logger = logging.getLogger(__name__)

MAX_PAGES_SCANNED = 500
MAX_ORIGINS_RETURNED = 6
MAX_OCCURRENCES = 8

_GREEK_LATEX_TO_PLAIN: dict[str, tuple[str, str]] = {
    r"\alpha": ("α", "alpha"),
    r"\beta": ("β", "beta"),
    r"\gamma": ("γ", "gamma"),
    r"\delta": ("δ", "delta"),
    r"\epsilon": ("ϵ", "epsilon"),
    r"\varepsilon": ("ε", "varepsilon"),
    r"\zeta": ("ζ", "zeta"),
    r"\eta": ("η", "eta"),
    r"\theta": ("θ", "theta"),
    r"\lambda": ("λ", "lambda"),
    r"\mu": ("μ", "mu"),
    r"\nu": ("ν", "nu"),
    r"\xi": ("ξ", "xi"),
    r"\pi": ("π", "pi"),
    r"\rho": ("ρ", "rho"),
    r"\sigma": ("σ", "sigma"),
    r"\tau": ("τ", "tau"),
    r"\phi": ("ϕ", "phi"),
    r"\varphi": ("φ", "varphi"),
    r"\chi": ("χ", "chi"),
    r"\psi": ("ψ", "psi"),
    r"\omega": ("ω", "omega"),
    r"\Delta": ("Δ", "Delta"),
    r"\Sigma": ("Σ", "Sigma"),
    r"\Phi": ("Φ", "Phi"),
    r"\Psi": ("Ψ", "Psi"),
    r"\Omega": ("Ω", "Omega"),
    r"\nabla": ("∇", "nabla"),
    r"\partial": ("∂", "partial"),
    # Operators whose English spellings ("int", "sum") collide heavily with normal prose
    # MUST NOT use ASCII word matching — match Unicode symbol / LaTeX command only.
    r"\int": ("∫", ""),
    r"\sum": ("∑", ""),
}


def _load_units_readonly(
    material_id: str,
    *,
    reading_root: Path | None = None,
) -> tuple[list[tuple[int, str]], list[dict[str, Any]] | None]:
    """Read extracted page texts and optional cached symbol glossary strictly read-only."""
    mid = str(material_id or "").strip().lower()
    if not mid or not _MATERIAL_ID_RE.fullmatch(mid):
        return [], None

    try:
        store = ReadingStore(root=reading_root) if reading_root is not None else ReadingStore()
        # Check if material directory exists without mutating catalog/store
        mat_dir = store._dir(mid)  # noqa: SLF001
        manifest_path = mat_dir / MANIFEST_NAME
        if not manifest_path.is_file():
            return [], None
        manifest_raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = MaterialManifest.from_dict(manifest_raw)
    except Exception:
        logger.debug("Cross-page locator could not open material %s", mid, exc_info=True)
        return [], None

    cached_glossary: list[dict[str, Any]] | None = None
    glossary_path = mat_dir / SYMBOL_GLOSSARY_FILENAME
    if glossary_path.is_file():
        try:
            raw_g = json.loads(glossary_path.read_text(encoding="utf-8"))
            if (
                isinstance(raw_g, dict)
                and raw_g.get("schema_version") == GLOSSARY_SCHEMA_VERSION
                and raw_g.get("revision") == manifest.revision
                and isinstance(raw_g.get("entries"), list)
            ):
                cached_glossary = raw_g["entries"]
        except Exception:
            cached_glossary = None

    limit = min(int(manifest.unit_count or 0), MAX_PAGES_SCANNED)
    units: list[tuple[int, str]] = []
    if limit > 0:
        for page in range(1, limit + 1):
            try:
                unit_file = store._unit_file(mat_dir, page, manifest=manifest)  # noqa: SLF001
            except Exception:
                unit_file = mat_dir / UNITS_DIR / f"{page:04d}.txt"
            if not unit_file.is_file():
                continue
            try:
                text = unit_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if text.strip():
                units.append((page, text))
    else:
        units_dir = mat_dir / UNITS_DIR
        if not units_dir.is_dir():
            return [], cached_glossary
        for unit_file in sorted(units_dir.glob("*.txt"))[:MAX_PAGES_SCANNED]:
            stem = unit_file.stem
            if not stem.isdigit():
                continue
            try:
                text = unit_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if text.strip():
                units.append((int(stem), text))

    return units, cached_glossary


def _build_symbol_patterns(token_latex: str) -> tuple[str, list[str], list[re.Pattern[str]]]:
    """Build conservative local regexes that match a formula token across PDF text.

    Returns ``(plain_symbol, glossary_lookup_keys, compiled_patterns)``.
    """
    latex_clean, plain = normalize_math_symbol(token_latex)
    pats: list[re.Pattern[str]] = []
    lookup_keys: list[str] = []
    if plain:
        lookup_keys.append(plain)

    if latex_clean and len(latex_clean) >= 2:
        # Exact LaTeX token match (e.g. \lambda, \nabla f, \sigma)
        if latex_clean.startswith("\\") and latex_clean[1:].isalpha():
            pats.append(re.compile(re.escape(latex_clean) + r"(?![A-Za-z])"))
        else:
            pats.append(re.compile(re.escape(latex_clean)))

    # Unicode & safe ASCII Greek name matches (e.g. λ, lambda, ∇, σ, sigma; NEVER prose words like sum/int)
    for cmd, (uni, ascii_name) in _GREEK_LATEX_TO_PLAIN.items():
        if re.search(re.escape(cmd) + r"(?![A-Za-z])", token_latex):
            pats.append(re.compile(re.escape(uni)))
            if uni not in lookup_keys:
                lookup_keys.append(uni)
            if len(ascii_name) >= 3:
                pats.append(re.compile(rf"\b{re.escape(ascii_name)}\b", re.IGNORECASE))
            # Also match exact LaTeX command prefix (e.g. `\sum` for `\sum_{i=1}^n`)
            if cmd != latex_clean:
                pats.append(re.compile(re.escape(cmd) + r"(?![A-Za-z])"))
            break

    # Subscripted / multi-char plain symbols (e.g. P(A|B), x_0, H(jω))
    if plain and len(plain) >= 2 and not plain.isdigit():
        if re.fullmatch(r"[A-Za-z0-9_]+", plain):
            pats.append(re.compile(rf"(?<![A-Za-z0-9]){re.escape(plain)}(?![A-Za-z0-9])"))
        elif not plain.startswith("\\"):
            pats.append(re.compile(re.escape(plain)))
    elif plain and len(plain) == 1 and plain.isalpha():
        # Single ASCII letter: match ONLY when inside math delimiters or explicit definition cue
        esc = re.escape(plain)
        pats.append(
            re.compile(
                rf"(?:\$[^$\n]{{0,24}}\b{esc}\b[^$\n]{{0,24}}\$|"
                rf"(?:where|let|其中|设|令)\s+{esc}\s+(?:is|be|denotes|represents|表示|为|是))",
                re.IGNORECASE,
            )
        )

    return plain or latex_clean or token_latex, lookup_keys, pats


def _extract_snippet(text: str, start: int, end: int) -> str:
    left = max(0, start - 44)
    right = min(len(text), end + 76)
    line_start = text.rfind("\n", left, start)
    if line_start != -1:
        left = line_start + 1
    line_end = text.find("\n", end, right)
    if line_end != -1:
        right = line_end
    raw = extract_math_safe_window(text, left, right, max_len=200)
    return re.sub(r"\s+", " ", raw).strip()


def _parse_positive_page(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    if isinstance(value, str):
        m = re.search(r"\d+", value)
        if m:
            n = int(m.group(0))
            return n if n >= 1 else None
    return None


def locate_formula_origins_in_units(
    units: Sequence[tuple[int, str]],
    symbols: Sequence[FormulaSymbolItem],
    *,
    current_page: int | None = None,
    cached_glossary: list[dict[str, Any]] | None = None,
) -> list[FormulaCrossPageOrigin]:
    """Pure 0-LLM cross-page origin finder over `(page, text)` units (easy to unit-test)."""
    if not units or not symbols:
        return []

    glossary_entries = (
        cached_glossary
        if cached_glossary is not None
        else extract_symbol_glossary_from_units(list(units), unit_kind="page")
    )
    glossary_by_plain: dict[str, dict[str, Any]] = {}
    for entry in glossary_entries:
        if not isinstance(entry, dict) or entry.get("kind") != "symbol":
            continue
        p = str(entry.get("plain_symbol") or "").strip()
        if p and p not in glossary_by_plain:
            glossary_by_plain[p] = entry

    origins: list[FormulaCrossPageOrigin] = []
    seen_plain: set[str] = set()

    # Scan ALL symbols BEFORE sorting/truncating so an earlier-page glossary match
    # on a later token is never discarded before ranking!
    for sym in symbols:
        plain, lookup_keys, patterns = _build_symbol_patterns(sym.token_latex)
        if not plain or plain in seen_plain:
            continue

        # Layer 1: Explicit ScholarPhi glossary definition match
        g_hit = None
        for key in lookup_keys:
            if key in glossary_by_plain:
                g_hit = glossary_by_plain[key]
                break
        if g_hit is not None:
            first_page = _parse_positive_page(g_hit.get("first_locator"))
            if first_page is not None:
                occs: list[int] = []
                for raw_p in g_hit.get("occurrences") or [first_page]:
                    parsed_p = _parse_positive_page(raw_p)
                    if parsed_p is not None:
                        occs.append(parsed_p)
                if first_page not in occs:
                    occs.insert(0, first_page)
                snippet = str(g_hit.get("context_quote") or g_hit.get("definition") or "").strip()[:260]
                seen_plain.add(plain)
                origins.append(
                    FormulaCrossPageOrigin(
                        symbol_latex=sym.token_latex,
                        plain_symbol=plain,
                        first_page=first_page,
                        snippet=snippet,
                        occurrences=sorted(set(occs))[:MAX_OCCURRENCES],
                        source="glossary",
                    )
                )
                continue

        # Layer 2: Pure local regex scan across all extracted pages
        if not patterns:
            continue
        first_page_found: int | None = None
        first_snippet = ""
        occ_pages: list[int] = []
        for page, text in units:
            matched_span: tuple[int, int] | None = None
            for pat in patterns:
                m = pat.search(text)
                if m is not None:
                    matched_span = m.span()
                    break
            if matched_span is None:
                continue
            if first_page_found is None:
                first_page_found = page
                first_snippet = _extract_snippet(text, matched_span[0], matched_span[1])
            if page not in occ_pages:
                occ_pages.append(page)
            if len(occ_pages) >= MAX_OCCURRENCES:
                break

        if first_page_found is not None:
            seen_plain.add(plain)
            origins.append(
                FormulaCrossPageOrigin(
                    symbol_latex=sym.token_latex,
                    plain_symbol=plain,
                    first_page=first_page_found,
                    snippet=first_snippet[:260],
                    occurrences=occ_pages[:MAX_OCCURRENCES],
                    source="regex_scan",
                )
            )

    # Sort: prefer glossary definitions & earlier origin pages before current_page
    def _sort_key(item: FormulaCrossPageOrigin) -> tuple[int, int, int]:
        earlier_than_current = 0 if (current_page and item.first_page < current_page) else 1
        source_rank = 0 if item.source == "glossary" else 1
        return (earlier_than_current, source_rank, item.first_page)

    origins.sort(key=_sort_key)
    return origins[:MAX_ORIGINS_RETURNED]


def locate_formula_origins_in_material(
    material_id: str | None,
    symbols: Sequence[FormulaSymbolItem],
    *,
    current_page: int | None = None,
    reading_root: Path | None = None,
) -> list[FormulaCrossPageOrigin]:
    """Locate first-appearance pages for formula symbols inside a reading material (0 LLM)."""
    if not material_id or not symbols:
        return []
    units, cached_glossary = _load_units_readonly(material_id, reading_root=reading_root)
    if not units:
        return []
    return locate_formula_origins_in_units(
        units,
        symbols,
        current_page=current_page,
        cached_glossary=cached_glossary,
    )


__all__ = [
    "locate_formula_origins_in_material",
    "locate_formula_origins_in_units",
]
