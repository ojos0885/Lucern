"""PDF Formula Distortion Self-Healing Pipeline (WP-13).

Solves textbook & STEM paper formula garbling without ever re-OCR'ing a
700-page book:

1. **Zero-Cost Formula Anomaly Sniffer** (:func:`sniff_formula_anomalies`):
   Runs locally in <0.5ms/page to detect:
   - Replacement / Private-Use-Area (PUA) / broken math Type1 glyphs
   - Unbalanced or unclosed LaTeX delimiters (`$`, `$$`, `\\frac{...`, `\\begin{...}`, `\\left`/`\\right`)
   - PyMuPDF vertical single-character formula rivers (`x\\n2\\n+\\ny\\n2\\n=\\n1`)
   - Dense corrupted math operator fragments
2. **Targeted High-DPI Local Crop Detection** (:func:`detect_anomalous_formula_bbox`):
   Pinpoints the normalized PDF bounding box of corrupted math blocks when
   corruption is localized to a band of the page (so VLM spend stays tight and
   crisp at 220 DPI).
3. **Versioned Revision-Layer Self-Healing** (:func:`heal_page_formulas`):
   Invokes cached high-DPI VLM formula repair ONLY on anomalous pages, verifies
   that the repaired Markdown actually reduces anomaly score (never degrades a
   page), commits atomically into ``ReadingStore`` as a rollback-safe revision
   via ``apply_page_text``, and refreshes ``ReadingFtsIndex``.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass
import hashlib
import logging
from pathlib import Path
import re
from typing import Any, Literal, Mapping, Sequence
from uuid import uuid4

from deeptutor.reading.models import ReadingError
from deeptutor.reading.page_snapshots import apply_page_text
from deeptutor.reading.vision_ocr import (
    VisionCaller,
    _bbox_key,
    _cache_for_store,
    _default_vision_call,
    _normalize_bbox,
    get_vlm_page_semaphore,
    is_garbled_vertical_cjk_ocr,
    render_pdf_page_png,
)

logger = logging.getLogger(__name__)

FORMULA_HEAL_DPI = 220

_PUA_OR_REPLACEMENT_RE = re.compile(r"[\ufffd\ue000-\uf8ff]")
_CTRL_GLYPH_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_NON_CMEX_CTRL_RE = re.compile(r"[\x00\x01\x04-\x08\x0b\x0e-\x1f]")
_CID_ESCAPE_RE = re.compile(r"\(cid:\d+\)")
_MATH_LINE = r"(?:[A-Za-z0-9+\-=<>∫∑∏√∂∞α-ωΑ-Ω()\[\]]|\\[A-Za-z]+)"
_VERTICAL_MATH_RIVER_RE = re.compile(
    rf"(?m)^[ \t]*{_MATH_LINE}[ \t]*(?:\r?\n[ \t]*{_MATH_LINE}[ \t]*){{3,}}\r?$"
)
_TINY_MATH_LINE = re.compile(r"[A-Za-z0-9+\-=()/∫∑∂]{1,2}")
_IMAGE_MARKER_RE = re.compile(r"\[图片\s*\d+[^\]]*\]")
_PAGE_TOKENS = re.compile(r"[A-Za-z]+|[\u4e00-\u9fff]+|\d+|[^\w\s]")
_DANGLING_SCRIPT_RE = re.compile(r"(?:[_^]\s*\{[^}]*$|(?:^|\s)[_^]\s*(?:\s|$))", re.MULTILINE)
_ORPHAN_MATH_OP_RE = re.compile(r"[∫∑∏√∂∇≈≠≤≥∞]")
_RELATIONAL_MATH_OP_RE = re.compile(r"[=<>≤≥≈≠≡⇒⇔]")
_PURE_MATH_OP_CHARS = "∫∑∏√∂∇≈≠≤≥∞±×÷∈∉⊂⊆∪∩∀∃⇒⇔→←"
_CONSECUTIVE_MATH_OP_RE = re.compile(rf"(?:[{re.escape(_PURE_MATH_OP_CHARS)}][ \t]*){{4,}}")
_SPACED_SINGLE_CJK_RE = re.compile(
    r"(?<![\u4e00-\u9fff])[\u4e00-\u9fff][ \t]+(?=[\u4e00-\u9fff](?![\u4e00-\u9fff]))"
)
_CURRENCY_DOLLAR_RE = re.compile(r"^\s*\d+(?:,\d{3})*(?:\.\d+)?(?:\s|[.,;:!?\)\]]|$)")
_MATH_SYNTAX_OR_ENV_RE = re.compile(r"(?<!\\)\$\$|\\[A-Za-z]+|[_^{}]|[=<>+]")
_LATEX_STRUCTURAL_MARKUP_RE = re.compile(r"[\^_{}]|\\[A-Za-z]+")
_LATEX_BEGIN_RE = re.compile(r"\\begin\{([a-zA-Z*]+)\}")
_LATEX_END_RE = re.compile(r"\\end\{([a-zA-Z*]+)\}")
_UNCLOSED_FRAC_RE = re.compile(r"\\(?:d|t)?frac\s*\{[^{}]*$")
# Real-world Computer Modern / TeX Type1 font-encoding shift discovered on MIT Strang PDFs:
# `(` -> `.`, `)` -> `/`, `=` -> `D`, `!=`/`>=`/`<=` -> `¤`/`¥`/`£` (e.g. `f .t/ D 3 - 2t`, `t ¤ 2`, `t ¥ 2`)
_TYPE1_PAREN_SHIFT_RE = re.compile(
    r"(?<![A-Za-z])[a-zA-Z]\s*\.[a-zA-Z0-9,\s]{1,12}/(?![A-Za-z0-9/])"
)
_TYPE1_EQ_OR_REL_SHIFT_RE = re.compile(
    r"(?:(?<![A-Za-z])[a-zA-Z](?![A-Za-z])\s+D\s+[-+]?\d|(?<![A-Za-z])[a-zA-Z0-9)\]]\s*[¤¥£]\s*[-+]?[a-zA-Z0-9])"
)
_TYPE1_FN_PAREN_RE = re.compile(
    r"(?<![A-Za-z])([a-zA-Z])\s*\.([a-zA-Z0-9,\s+\-]{1,16})/(?![A-Za-z0-9/])"
)
_TYPE1_GROUP_PAREN_RE = re.compile(
    r"(?<![a-zA-Z0-9:/])\.([a-zA-Z0-9][a-zA-Z0-9,\s+\-]{0,18})/(?![a-zA-Z0-9/])"
)
# Prose-safe mathematical LHS/RHS guards: require standalone single-letter variable, number, or bracket;
# never match multi-letter English prose such as "Section D 1", "Vitamin D 3", "point D to", or "in C language".
_TYPE1_MATH_LHS = r"((?<![A-Za-z])[a-zA-Z](?![A-Za-z])|(?<![A-Za-z])\d+(?:\.\d+)?|[)\]])"
_TYPE1_MATH_RHS = r"([-+]?(?:\d+(?:\.\d+)?|[a-zA-Z](?![A-Za-z])|[(\[]))"
_TYPE1_EQ_RE = re.compile(rf"{_TYPE1_MATH_LHS}\s+D\s+{_TYPE1_MATH_RHS}")
_TYPE1_PLUS_RE = re.compile(rf"{_TYPE1_MATH_LHS}\s+C\s+{_TYPE1_MATH_RHS}")
_TYPE1_NEQ_RE = re.compile(r"([a-zA-Z0-9)\]])\s*¤\s*([-+]?[a-zA-Z0-9(\[])")
_TYPE1_GEQ_RE = re.compile(r"([a-zA-Z0-9)\]])\s*¥\s*([-+]?[a-zA-Z0-9(\[])")
_TYPE1_LEQ_RE = re.compile(r"([a-zA-Z0-9)\]])\s*£\s*([-+]?[a-zA-Z0-9(\[])")


def repair_type1_math_text(text: str) -> tuple[str, int]:
    """Tier-0 deterministic (<1ms, $0) repair for Computer Modern / TeX Type1 CMap shifts.

    Converts shifted encodings such as ``f .t/ D 3 - 2t``, ``t ¤ 2``, ``t ¥ 2``,
    and ``t £ 2`` back into readable math (``f(t) = 3 - 2t``, ``t ≠ 2``, ``t ≥ 2``,
    ``t ≤ 2``) ONLY when Type1 shift signals are present, leaving ordinary English
    prose (``Dr. Smith``, ``e.g.``) untouched.
    """
    raw = str(text or "")
    if not raw.strip():
        return raw, 0
    if not (_TYPE1_PAREN_SHIFT_RE.search(raw) or _TYPE1_EQ_OR_REL_SHIFT_RE.search(raw)):
        return raw, 0

    repaired = raw
    replacements = 0

    def _sub(pattern: re.Pattern[str], repl: str, src: str) -> tuple[str, int]:
        out, n = pattern.subn(repl, src)
        return out, n

    repaired, n1 = _sub(_TYPE1_FN_PAREN_RE, r"\1(\2)", repaired)
    replacements += n1
    repaired, n2 = _sub(_TYPE1_GROUP_PAREN_RE, r"(\1)", repaired)
    replacements += n2
    repaired, n3 = _sub(_TYPE1_EQ_RE, r"\1 = \2", repaired)
    replacements += n3
    repaired, n4 = _sub(_TYPE1_NEQ_RE, r"\1 ≠ \2", repaired)
    replacements += n4
    repaired, n5 = _sub(_TYPE1_GEQ_RE, r"\1 ≥ \2", repaired)
    replacements += n5
    repaired, n6 = _sub(_TYPE1_LEQ_RE, r"\1 ≤ \2", repaired)
    replacements += n6
    # Only repair `x C y` -> `x + y` when other Type1 shifts already matched on this page
    if replacements > 0:
        repaired, n7 = _sub(_TYPE1_PLUS_RE, r"\1 + \2", repaired)
        replacements += n7
    return repaired, replacements


def _block_spans(text: str, block: str) -> list[tuple[int, int]]:
    """Offsets in the original string, including overlapping whitespace-normalized matches."""
    words = block.split()
    if not words:
        return []
    body = r"\s+".join(map(re.escape, words))
    return [m.span(1) for m in re.finditer(r"(?<!\S)(?=(" + body + r")(?!\S))", text)]


def _contiguous_span(text: str, spans: list[tuple[int, int]]) -> tuple[int, int] | None:
    if not spans:
        return None
    for (_, end), (start, _) in zip(spans, spans[1:]):
        if end > start or text[end:start].strip():
            return None
    return spans[0][0], spans[-1][1]


def _splice_crop_into_page_text(
    pdf_path: Path,
    locator: int,
    norm_bbox: tuple[float, float, float, float],
    current_text: str,
    repaired_crop_markdown: str,
) -> str:
    """Prove the entire selection against the original text before making a single splice."""
    crop = repaired_crop_markdown.strip()
    if not crop or not pdf_path.is_file():
        return current_text
    left, top, right, bottom = norm_bbox
    spans: list[tuple[int, int]] = []
    # A single column must have a common horizontal interval.
    common_left, common_right = left, right
    try:
        from deeptutor.services.pdf_backend import open_pdf

        with open_pdf(pdf_path) as doc:
            if not 1 <= locator <= len(doc):
                return current_text
            page = doc[locator - 1]
            width, height = page.rect.width, page.rect.height
            blocks = list(page.text_blocks())
            counts = Counter(" ".join(block.text.split()) for block in blocks)
            for block in blocks:
                box = block.bbox
                x0, x1 = box.x0 / width, box.x1 / width
                y0, y1 = box.y0 / height, box.y1 / height
                if x1 <= left or x0 >= right or y1 <= top or y0 >= bottom or not block.text.strip():
                    continue
                if counts[" ".join(block.text.split())] != 1:
                    return current_text
                common_left, common_right = max(common_left, x0), min(common_right, x1)
                matches = _block_spans(current_text, block.text)
                if common_left >= common_right or len(matches) != 1:
                    return current_text
                spans.append(matches[0])
    except Exception:  # noqa: BLE001
        logger.debug("Cannot identify crop blocks for automatic repair", exc_info=True)
        return current_text
    span = _contiguous_span(current_text, spans)
    if span is None:
        return current_text
    return current_text[: span[0]] + crop + current_text[span[1] :]


@dataclass(frozen=True)
class FormulaAnomalyReport:
    """Zero-cost diagnostic result for one parsed PDF page or crop."""

    corrupted: bool
    score: float
    reasons: tuple[str, ...]
    anomalous_spans: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "corrupted": self.corrupted,
            "score": round(self.score, 3),
            "reasons": list(self.reasons),
            "anomalous_spans": list(self.anomalous_spans),
        }


def _has_unbalanced_latex_dollars(text: str) -> bool:
    # Ignore escaped dollar signs `\$`
    cleaned = re.sub(r"\\\$", "", text)
    display_count = len(re.findall(r"(?<!\$)\$\$(?!\$)", cleaned))
    if display_count % 2 != 0:
        return True
    without_display = re.sub(r"\$\$.*?\$\$", " ", cleaned, flags=re.DOTALL)
    inline_count = len(re.findall(r"(?<!\$)\$(?!\$)", without_display))
    return inline_count % 2 != 0


def _has_unclosed_latex_env(text: str) -> bool:
    begins = _LATEX_BEGIN_RE.findall(text)
    ends = _LATEX_END_RE.findall(text)
    if len(begins) != len(ends):
        return True
    for env in set(begins):
        if begins.count(env) != ends.count(env):
            return True
    if _UNCLOSED_FRAC_RE.search(text):
        return True
    lefts = len(re.findall(r"\\left(?:\W)", text))
    rights = len(re.findall(r"\\right(?:\W)", text))
    if abs(lefts - rights) >= 2:
        return True
    return False


def sniff_formula_anomalies(text: str) -> FormulaAnomalyReport:
    """Zero-cost local sniffer detecting PDF formula/LaTeX corruption in <0.5ms."""
    raw = str(text or "")
    stripped = raw.strip()
    if not stripped:
        return FormulaAnomalyReport(corrupted=False, score=0.0, reasons=())

    reasons: list[str] = []
    spans: list[str] = []
    score = 0.0

    # 1. Replacement / PUA / control glyphs (classic Type1 / CID font math loss)
    bad_matches = _PUA_OR_REPLACEMENT_RE.findall(stripped)
    bad_count = len(bad_matches)
    controls = len(_CTRL_GLYPH_RE.findall(raw))
    ctrl_corrupted = controls >= 10 and controls / max(1, len(raw)) > 0.02
    if bad_count >= 2 or bad_count / len(stripped) > 0.02 or ctrl_corrupted:
        reasons.append("garbled_unicode_glyphs")
        score += min(0.65, 0.25 + max(bad_count, controls if ctrl_corrupted else 0) * 0.08)
        span_pattern = _PUA_OR_REPLACEMENT_RE if bad_count else _CTRL_GLYPH_RE
        for m in span_pattern.finditer(raw):
            s = max(0, m.start() - 12)
            e = min(len(stripped), m.end() + 12)
            spans.append(stripped[s:e].replace("\n", " "))
            if len(spans) >= 3:
                break

    # 2. Vertical fragmented single-character math rivers (PyMuPDF stacked fractions/matrices)
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    tiny_count = sum(bool(_TINY_MATH_LINE.fullmatch(line)) for line in lines)
    fragmented = len(lines) >= 8 and tiny_count >= 6 and tiny_count / len(lines) >= 0.35
    river_matches = list(_VERTICAL_MATH_RIVER_RE.finditer(raw))
    if controls or river_matches or fragmented:
        tokens = _PAGE_TOKENS.findall(raw)
        readable = sum(token.isalpha() and len(token) >= 2 for token in tokens)
        # A short scan can contain fewer than ten bytes yet consist mostly
        # of unreadable glyphs. Sparse CMEX bracket bytes inside prose remain clean.
        if (ctrl_corrupted or (controls >= 2 and controls / len(raw) >= 0.30)) and readable < 3:
            reasons.append("unreadable_control_glyphs")
            score += 0.45
        if readable / max(1, len(tokens)) >= 0.55:
            river_matches = []
            fragmented = False
        elif not readable:
            # A short isolated list of variables is ambiguous without surrounding text.
            river_matches = [match for match in river_matches if match[0].count("\n") >= 5]
    if river_matches or fragmented:
        reasons.append("fragmented_math_lines")
        score += min(0.55, 0.35 + 0.1 * max(0, len(river_matches) - 1))
        for m in river_matches[:2]:
            spans.append(m.group(0).strip().replace("\n", " ")[:60])

    # 3. Unbalanced / unclosed LaTeX delimiters or environments
    if _has_unbalanced_latex_dollars(stripped):
        reasons.append("unbalanced_latex_delimiters")
        score += 0.35
    if _has_unclosed_latex_env(stripped):
        reasons.append("unclosed_latex_environment")
        score += 0.35

    # 4. Dangling subscripts/superscripts or dense broken math symbols with replacement artifacts
    if _DANGLING_SCRIPT_RE.search(stripped):
        reasons.append("dangling_math_scripts")
        score += 0.25

    math_ops = len(_ORPHAN_MATH_OP_RE.findall(stripped))
    if math_ops >= 3 and (bad_count >= 1 or river_matches):
        reasons.append("dense_corrupted_math_operators")
        score += 0.20

    # 4b. Real-world Computer Modern / TeX Type1 math glyph shift (e.g. `f .t/ D 3`, `t ¤ 2`, `t ¥ 2`)
    type1_parens = list(_TYPE1_PAREN_SHIFT_RE.finditer(stripped))
    type1_rels = list(_TYPE1_EQ_OR_REL_SHIFT_RE.finditer(stripped))
    if (len(type1_parens) >= 2 and len(type1_rels) >= 1) or len(type1_rels) >= 3:
        reasons.append("type1_math_font_shift")
        score += min(0.65, 0.35 + 0.06 * (len(type1_parens) + len(type1_rels)))
        for m in (type1_parens + type1_rels)[:2]:
            s = max(0, m.start() - 8)
            e = min(len(stripped), m.end() + 12)
            spans.append(stripped[s:e].replace("\n", " "))

    final_score = min(1.0, score)
    corrupted = final_score >= 0.30 or (len(reasons) >= 1 and bad_count >= 2)
    return FormulaAnomalyReport(
        corrupted=corrupted,
        score=final_score,
        reasons=tuple(dict.fromkeys(reasons)),
        anomalous_spans=tuple(spans[:4]),
    )


PageVisualNeed = Literal["clean", "scan_empty", "garbled_text", "formula_review"]


def _is_benign_currency_prose(
    text: str,
    anomaly_report: FormulaAnomalyReport,
    feats: Mapping[str, float],
) -> bool:
    """Allow ordinary currency prose with an odd '$' (e.g. '$45') when math/font corruption is absent."""
    if anomaly_report.reasons != ("unbalanced_latex_delimiters",):
        return False
    if (
        float(feats.get("math_font_ratio", 0.0)) > 0.0
        or float(feats.get("missing_tounicode_font_ratio", 0.0)) > 0.0
        or float(feats.get("bbox_overlap_ratio", 0.0)) >= 0.25
        or float(feats.get("cid_escape_ratio", 0.0)) > 0.0
        or float(feats.get("pua_replacement_ratio", 0.0)) > 0.0
        or float(feats.get("control_char_ratio", 0.0)) >= 0.02
        or float(feats.get("type1_shift_hits", 0.0)) > 0.0
        or float(feats.get("max_vertical_river_lines", 0.0)) >= 3.0
        or float(feats.get("math_op_density", 0.0)) > 0.0
    ):
        return False
    cleaned = re.sub(r"\\\$", "", text)
    if re.search(r"(?<!\$)\$\$(?!\$)", cleaned):
        return False
    if _MATH_SYNTAX_OR_ENV_RE.search(cleaned):
        return False
    single_dollars = list(re.finditer(r"(?<!\$)\$(?!\$)", cleaned))
    if not single_dollars:
        return False
    return all(_CURRENCY_DOLLAR_RE.match(cleaned[m.end() :]) for m in single_dollars)


def _has_severe_latex_corruption(
    text: str,
    anomaly_report: FormulaAnomalyReport,
) -> bool:
    """Detect unmistakable LaTeX syntax corruption beyond a single bare '$' delimiter."""
    if not anomaly_report.corrupted:
        return False
    reasons = set(anomaly_report.reasons)
    if reasons - {"unbalanced_latex_delimiters"}:
        return True
    cleaned = re.sub(r"\\\$", "", text)
    display_count = len(re.findall(r"(?<!\$)\$\$(?!\$)", cleaned))
    if display_count % 2 != 0:
        return True
    without_display = re.sub(r"\$\$.*?\$\$", " ", cleaned, flags=re.DOTALL)
    inline_count = len(re.findall(r"(?<!\$)\$(?!\$)", without_display))
    if inline_count % 2 == 1 and inline_count >= 3:
        return True
    return bool(_LATEX_STRUCTURAL_MARKUP_RE.search(cleaned))


def classify_page_visual_need(
    text: str,
    *,
    has_images: bool = False,
    image_area_ratio: float = 0.0,
    drawings_count: int = 0,
    raw_text_before_repair: str | None = None,
    page_signals: Mapping[str, float] | None = None,
) -> PageVisualNeed:
    """Classify native PDF text into 4 OCR routing buckets (pure PdfBackend 22d + v2 GBDT)."""
    raw_stripped = _IMAGE_MARKER_RE.sub("", text or "")
    pre_repair_stripped = (
        _IMAGE_MARKER_RE.sub("", raw_text_before_repair)
        if raw_text_before_repair is not None
        else raw_stripped
    )
    repaired, type1_repairs = repair_type1_math_text(raw_stripped)
    clean = repaired.strip()
    sig = page_signals or {}
    eff_img_ratio = float(
        sig.get(
            "image_area_ratio",
            image_area_ratio if image_area_ratio > 0 else (0.15 if has_images else 0.0),
        )
    )
    eff_drawings = int(sig.get("drawings_count", drawings_count))
    eff_has_images = bool(has_images or eff_img_ratio > 0.0)

    # Hard deterministic extremes that always short-circuit safely (ADR-FLYWHEEL-V2 §3.3A)
    if not clean:
        return "scan_empty" if eff_has_images else "clean"
    if eff_has_images:
        if is_garbled_vertical_cjk_ocr(clean):
            return "garbled_text"
        if len("".join(clean.split())) < 30:
            return "scan_empty"
    elif (
        is_garbled_vertical_cjk_ocr(clean)
        and not _PUA_OR_REPLACEMENT_RE.search(clean)
        and not _CTRL_GLYPH_RE.search(repaired)
        and not _CID_ESCAPE_RE.search(clean)
        and not sniff_formula_anomalies(repaired).corrupted
    ):
        return "clean"

    denom = max(1, len(clean))
    pua_ratio = len(_PUA_OR_REPLACEMENT_RE.findall(clean)) / denom
    ctrl_ratio = len(_CTRL_GLYPH_RE.findall(repaired)) / max(1, len(repaired))
    if pua_ratio > 0.08 or ctrl_ratio > 0.05:
        return "garbled_text"

    # WP-B2: Pages deterministically repaired at Tier-0 during ingestion (pre != repaired)
    # with no remaining anomaly or embedded images stay clean without VLM re-OCR.
    if (
        raw_text_before_repair is not None
        and pre_repair_stripped != raw_stripped
        and not eff_has_images
        and not _CID_ESCAPE_RE.search(clean)
        and not sniff_formula_anomalies(repaired).corrupted
    ):
        return "clean"

    from deeptutor.reading.ocr_bucket_calibrator import (
        extract_ocr_page_features_14d,
        extract_ocr_page_features_22d,
        get_region_review_thresholds,
        load_ocr_calibrator,
        predict_ocr_bucket,
    )

    feats = extract_ocr_page_features_22d(
        repaired,
        raw_text_before_repair=pre_repair_stripped,
        image_area_ratio=eff_img_ratio,
        full_page_image_flag=sig.get("full_page_image_flag"),
        drawings_count=eff_drawings,
        horizontal_rule_ratio=float(sig.get("horizontal_rule_ratio", 0.0)),
        math_font_ratio=float(sig.get("math_font_ratio", 0.0)),
        missing_tounicode_font_ratio=float(sig.get("missing_tounicode_font_ratio", 0.0)),
        bbox_overlap_ratio=float(sig.get("bbox_overlap_ratio", 0.0)),
    )
    cid_escape_ratio = float(feats.get("cid_escape_ratio", 0.0))
    math_op_density = float(feats.get("math_op_density", 0.0))
    readable_word_ratio = float(feats.get("readable_word_ratio", 0.0))
    math_font_ratio = float(feats.get("math_font_ratio", 0.0))
    missing_tounicode_font_ratio = float(feats.get("missing_tounicode_font_ratio", 0.0))
    bbox_overlap_ratio = float(feats.get("bbox_overlap_ratio", 0.0))
    unbalanced_latex_count = float(feats.get("unbalanced_latex_count", 0.0))

    pure_math_op_count = sum(1 for ch in clean if ch in _PURE_MATH_OP_CHARS)
    has_consecutive_math_ops = bool(_CONSECUTIVE_MATH_OP_RE.search(clean))
    has_relational_op = bool(_RELATIONAL_MATH_OP_RE.search(clean))
    has_balanced_dollar_math = (
        "$" in clean
        and not _has_unbalanced_latex_dollars(clean)
        and bool(re.search(r"\$[^$\n]+\$", clean))
    )
    is_non_relational_op_soup = (
        not has_relational_op
        and not has_balanced_dollar_math
        and (
            (pure_math_op_count >= 5 and math_op_density >= 0.06)
            or (pure_math_op_count >= 4 and readable_word_ratio < 0.15 and math_op_density >= 0.15)
        )
    )
    is_dense_math_op_corrupt = (
        math_op_density >= 0.35
        or has_consecutive_math_ops
        or is_non_relational_op_soup
        or (
            pure_math_op_count >= 5
            and math_op_density >= 0.15
            and (readable_word_ratio < 0.25 or math_op_density >= 0.20)
        )
        or (math_op_density >= 0.20 and readable_word_ratio < 0.25 and len(clean) >= 40)
    )
    has_non_cmex_ctrl = bool(_NON_CMEX_CTRL_RE.search(repaired))
    cmex_ctrl_safe = (not has_non_cmex_ctrl) and (
        ("\x02" not in repaired and "\x03" not in repaired)
        or (repaired.count("\x02") == repaired.count("\x03") and readable_word_ratio >= 0.50)
    )
    anomaly_report = sniff_formula_anomalies(repaired)
    sniffer_corrupted = anomaly_report.corrupted
    benign_currency_prose = _is_benign_currency_prose(repaired, anomaly_report, feats)
    severe_latex_corruption = _has_severe_latex_corruption(repaired, anomaly_report)

    # When a calibrated v2 22d OvR shallow GBDT model is active, let it arbitrate ALL
    # non-extreme pages uniformly so heuristic early-returns cannot over-trigger false positives.
    art = load_ocr_calibrator()
    models_map = art.get("models") if isinstance(art, Mapping) else None
    page_22d_spec = models_map.get("page_22d") if isinstance(models_map, Mapping) else None
    is_v2_calibrator = bool(
        isinstance(art, Mapping)
        and (
            str(art.get("model_generation") or "") == "v2_gbdt"
            or (
                isinstance(page_22d_spec, Mapping)
                and page_22d_spec.get("model_type") in {"ovr_shallow_gbdt", "ovr_shallow_gbdt_v2"}
            )
            or str(art.get("schema_version") or "").endswith(".v2")
            or (
                isinstance(art.get("model"), Mapping)
                and art["model"].get("model_type") == "ovr_shallow_gbdt"
            )
        )
    )
    if is_v2_calibrator:
        pred = predict_ocr_bucket(feats)
        if pred is not None:
            bucket, probs = pred
            thresholds = get_region_review_thresholds()
            p_formula = float(probs.get("formula_review", 0.0))
            p_garbled = float(probs.get("garbled_text", 0.0))
            p_scan = float(probs.get("scan_empty", 0.0))

            non_ws_count = max(1, len("".join(repaired.split())))
            cjk_char_count = float(round(float(feats.get("cjk_char_ratio", 0.0)) * non_ws_count))
            iso_cjk = float(feats.get("isolated_cjk_ratio", 0.0))
            spaced_single_cjk_count = len(_SPACED_SINGLE_CJK_RE.findall(repaired))
            isolated_cjk_safe = (
                iso_cjk < 0.25
                or cjk_char_count < 12.0
                or (not eff_has_images and spaced_single_cjk_count == 0 and iso_cjk < 0.50)
            )
            zero_corruption_signals = (
                float(feats.get("pua_replacement_ratio", 0.0)) == 0.0
                and cid_escape_ratio == 0.0
                and float(feats.get("type1_shift_hits", 0.0)) == 0.0
                and math_font_ratio == 0.0
                and missing_tounicode_font_ratio == 0.0
                and bbox_overlap_ratio < 0.25
                and unbalanced_latex_count == 0.0
                and float(feats.get("control_char_ratio", 0.0)) < 0.02
                and cmex_ctrl_safe
                and float(feats.get("max_vertical_river_lines", 0.0)) < 3.0
                and isolated_cjk_safe
                and not is_dense_math_op_corrupt
                and not sniffer_corrupted
            )
            clean_zh_stem_prose = False
            if (
                zero_corruption_signals
                and not eff_has_images
                and spaced_single_cjk_count == 0
                and cjk_char_count >= 2.0
                and math_op_density < 0.10
            ):
                if "$" in repaired and re.search(r"\$[^$\n]+\$", repaired):
                    prose_outside = re.sub(r"\$\$.*?\$\$|\$[^$\n]+\$", " ", repaired)
                    outside_cjk = len(re.findall(r"[\u4e00-\u9fff]", prose_outside))
                    outside_tokens = len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", prose_outside))
                    if (
                        outside_tokens > 0 and (outside_cjk / outside_tokens) >= 0.50
                    ) or readable_word_ratio >= 0.30:
                        clean_zh_stem_prose = True
                elif (
                    cjk_char_count >= 8.0
                    and readable_word_ratio >= 0.15
                    and len(re.findall(r"[\u4e00-\u9fff]{2,}", repaired)) >= 2
                ):
                    clean_zh_stem_prose = True

            is_clean_prose_guard = (
                zero_corruption_signals
                and (
                    (math_op_density < 0.10 and readable_word_ratio >= 0.40)
                    or (
                        math_op_density == 0.0
                        and readable_word_ratio >= 0.30
                        and cjk_char_count >= 2.0
                    )
                    or clean_zh_stem_prose
                )
                and not (
                    pure_math_op_count >= 5
                    and math_op_density >= 0.06
                    and not has_relational_op
                    and not has_balanced_dollar_math
                )
            )
            is_clean_standalone_math = (
                0.0 < math_op_density < 0.35
                and len(clean) <= 120
                and (pure_math_op_count <= 4 or math_op_density < 0.12)
                and not (
                    readable_word_ratio < 0.15 and pure_math_op_count >= 4 and not has_relational_op
                )
                and zero_corruption_signals
            )
            if p_formula >= thresholds.get("formula_review", 0.55):
                if (
                    bucket == "clean"
                    and float(probs.get("clean", 0.0)) >= p_formula + 0.10
                    and p_formula < 0.40
                    and zero_corruption_signals
                ):
                    return "clean"
                if (
                    benign_currency_prose
                    and p_garbled < thresholds.get("garbled_text", 0.50)
                    and p_scan < thresholds.get("scan_empty", 0.60)
                ):
                    return "clean"
                if is_clean_prose_guard or (is_clean_standalone_math and p_formula < 0.60):
                    if p_garbled < thresholds.get("garbled_text", 0.50) and p_scan < thresholds.get(
                        "scan_empty", 0.60
                    ):
                        return "clean"
                else:
                    return "formula_review"
            if p_garbled >= thresholds.get("garbled_text", 0.50):
                if (
                    is_clean_prose_guard or is_clean_standalone_math or benign_currency_prose
                ) and p_scan < thresholds.get("scan_empty", 0.60):
                    return "clean"
                if (
                    bucket == "clean"
                    and p_garbled < 0.35
                    and float(feats.get("pua_replacement_ratio", 0.0)) == 0.0
                    and float(feats.get("control_char_ratio", 0.0)) == 0.0
                    and cid_escape_ratio == 0.0
                    and not is_dense_math_op_corrupt
                    and float(feats.get("max_vertical_river_lines", 0.0)) < 3.0
                    and isolated_cjk_safe
                    and float(feats.get("type1_shift_hits", 0.0)) == 0.0
                    and not severe_latex_corruption
                    and math_font_ratio == 0.0
                    and missing_tounicode_font_ratio == 0.0
                    and bbox_overlap_ratio < 0.25
                ):
                    return "clean"
                return "garbled_text"
            if p_scan >= thresholds.get("scan_empty", 0.60):
                return "scan_empty"
            if cid_escape_ratio >= 0.50 or has_non_cmex_ctrl:
                return "garbled_text"
            if cid_escape_ratio > 0.0 or is_dense_math_op_corrupt:
                return "formula_review"
            if (
                math_font_ratio >= 0.50
                or missing_tounicode_font_ratio >= 0.50
                or bbox_overlap_ratio >= 0.50
            ):
                return "formula_review"
            if severe_latex_corruption and not benign_currency_prose:
                if "unreadable_control_glyphs" in anomaly_report.reasons or (
                    "garbled_unicode_glyphs" in anomaly_report.reasons and pua_ratio > 0.04
                ):
                    return "garbled_text"
                return "formula_review"
            if (
                bucket in {"garbled_text", "formula_review"}
                and (is_clean_prose_guard or is_clean_standalone_math or benign_currency_prose)
                and p_scan < thresholds.get("scan_empty", 0.60)
            ):
                return "clean"
            if bucket in {"clean", "scan_empty", "garbled_text", "formula_review"}:
                return bucket  # type: ignore[return-value]

    # Legacy heuristic + v1 calibrator fallback (active until Wave E2 fits v2 on 4,000p Forge-B2-V2)
    report = anomaly_report
    if "unreadable_control_glyphs" in report.reasons or has_non_cmex_ctrl:
        return "garbled_text"
    if "garbled_unicode_glyphs" in report.reasons and pua_ratio > 0.04:
        return "garbled_text"
    if cid_escape_ratio >= 0.50:
        return "garbled_text"
    if (
        report.corrupted
        or cid_escape_ratio > 0.0
        or is_dense_math_op_corrupt
        or math_font_ratio >= 0.50
        or missing_tounicode_font_ratio >= 0.50
        or bbox_overlap_ratio >= 0.50
    ):
        return "formula_review"

    if len(clean) >= 120 or type1_repairs > 0 or eff_drawings >= 12:
        v1_feats = extract_ocr_page_features_14d(
            raw_stripped,
            image_area_ratio=eff_img_ratio,
            drawings_count=eff_drawings,
        )
        has_signal = (
            v1_feats["pua_replacement_ratio"] > 0
            or v1_feats["control_char_ratio"] > 0
            or v1_feats["max_vertical_river_lines"] >= 3
            or v1_feats["type1_shift_hits"] >= 1
            or v1_feats["math_op_density"] >= 0.008
            or v1_feats["unbalanced_latex_count"] >= 1
            or v1_feats["readable_word_ratio"] < 0.55
        )
        if has_signal:
            pred = predict_ocr_bucket(v1_feats)
            if pred is not None:
                bucket, probs = pred
                if bucket in {"garbled_text", "formula_review"} and probs.get(bucket, 0.0) >= 0.60:
                    return bucket  # type: ignore[return-value]
    return "clean"


def scan_material_formula_anomalies(
    store: Any,
    material_id: str,
    *,
    locators: Sequence[int] | None = None,
    max_pages: int = 200,
) -> list[dict[str, Any]]:
    """Scan selected pages of a material at 0 LLM cost; return ONLY anomalous pages."""
    manifest = store.manifest(material_id)
    if locators is not None:
        targets = [int(p) for p in locators if isinstance(p, int) and 1 <= p <= manifest.unit_count]
    else:
        targets = list(range(1, min(manifest.unit_count, max_pages) + 1))

    flagged: list[dict[str, Any]] = []
    for loc in targets:
        try:
            text = store.revision_unit_text(material_id, manifest.revision, loc)
        except Exception:  # noqa: BLE001
            continue
        report = sniff_formula_anomalies(text)
        if report.corrupted:
            flagged.append({"locator": loc, **report.to_dict()})
    return flagged


def detect_anomalous_formula_bbox(
    pdf_path: Path,
    locator: int,
) -> tuple[float, float, float, float] | None:
    """Locate a tight normalized [left, top, right, bottom] crop around corrupted math blocks.

    Returns ``None`` when anomalies span most of the page (>70% height) or no
    localized text block matches, in which case full-page high-DPI repair is safer.
    """
    if not pdf_path.is_file():
        return None
    try:
        from deeptutor.services.pdf_backend import open_pdf

        with open_pdf(pdf_path) as doc:
            if not 1 <= locator <= len(doc):
                return None
            page = doc[locator - 1]
            rect = page.rect
            if rect.width <= 0 or rect.height <= 0:
                return None
            blocks = page.text_blocks()
            bad_boxes: list[tuple[float, float, float, float]] = []
            for blk in blocks:
                x0, y0, x1, y1 = blk.bbox.bounds
                if sniff_formula_anomalies(blk.text).corrupted:
                    bad_boxes.append(
                        (x0 / rect.width, y0 / rect.height, x1 / rect.width, y1 / rect.height)
                    )
            if not bad_boxes:
                return None
            pad = 0.025
            left = max(0.0, min(b[0] for b in bad_boxes) - pad)
            top = max(0.0, min(b[1] for b in bad_boxes) - pad)
            right = min(1.0, max(b[2] for b in bad_boxes) + pad)
            bottom = min(1.0, max(b[3] for b in bad_boxes) + pad)
            if (bottom - top) > 0.72:
                # Top+bottom disconnected anomalies must not be dropped wholesale; try multi-region clustering.
                from deeptutor.reading.region_patches import _cluster_formula_blocks

                clusters = _cluster_formula_blocks(blocks, rect.width, rect.height)
                if len(clusters) >= 2:
                    best = max(clusters, key=lambda c: float(c.get("anomaly_score_before") or 0.0))
                    cb = best["bbox"]
                    if (
                        (cb[3] - cb[1]) <= 0.72
                        and (cb[2] - cb[0]) >= 0.05
                        and (cb[3] - cb[1]) >= 0.03
                    ):
                        return (
                            round(float(cb[0]), 4),
                            round(float(cb[1]), 4),
                            round(float(cb[2]), 4),
                            round(float(cb[3]), 4),
                        )
                return None
            if (right - left) < 0.05 or (bottom - top) < 0.03:
                return None
            return (round(left, 4), round(top, 4), round(right, 4), round(bottom, 4))
    except Exception:  # noqa: BLE001
        logger.debug("Localized formula bbox detection skipped", exc_info=True)
        return None


def detect_anomalous_formula_regions(
    store: Any,
    material_id: str,
    locator: int,
) -> list[dict[str, Any]]:
    """Multi-region low-confidence formula & table detector (delegates to region_patches)."""
    from deeptutor.reading.region_patches import detect_page_low_confidence_regions

    return detect_page_low_confidence_regions(store, material_id, locator)


def _formula_repair_prompts(*, is_crop: bool, language: str) -> tuple[str, str]:
    zh = str(language or "zh").lower().startswith("zh")
    if zh:
        sys_p = (
            "你是高精度 STEM 教材与论文公式自愈引擎。"
            "请严格对照图片精准还原所有文字与数学公式，修正 PDF 提取产生的乱码、断行、缺失上下标和分式结构。"
            "行内公式一律用 `$...$`，独立公式一律用 `$$...$$`，确保所有 `$`、`\\left`/`\\right`、`\\begin`/`\\end` 严格闭合。"
            "只输出修复后的干净 Markdown，不添加解释。"
        )
        usr_p = (
            "请修复并转写该局部高清公式选区中的全部数学公式与上下文文字。"
            if is_crop
            else "请修复并转写该高清 PDF 页面中的全部文字与数学公式。"
        )
        return sys_p, usr_p
    sys_p = (
        "You are a high-precision STEM formula repair OCR engine. "
        "Restore all prose and mathematical formulas from the high-DPI PDF render, fixing garbled glyphs, "
        "broken line splits, subscripts/superscripts, and fractions. "
        "Use strictly balanced `$...$` for inline math and `$$...$$` for display math. "
        "Output ONLY the repaired Markdown."
    )
    usr_p = (
        "Repair and transcribe all formulas and text in this high-DPI crop."
        if is_crop
        else "Repair and transcribe all prose and formulas on this high-DPI PDF page."
    )
    return sys_p, usr_p


async def heal_page_formulas(
    store: Any,
    material_id: str,
    locator: int,
    *,
    bbox: Sequence[float] | None = None,
    force: bool = False,
    apply_to_store: bool = True,
    language: str = "zh",
    dpi: int = FORMULA_HEAL_DPI,
    vision_caller: VisionCaller | None = None,
    semaphore: asyncio.Semaphore | None = None,
) -> dict[str, Any]:
    """Targeted high-DPI VLM formula self-healing with versioned revision commit (WP-13).

    - Skips clean pages at 0 VLM cost (unless ``force=True``).
    - Renders at ``220 DPI`` (optional localized crop when ``bbox`` is supplied).
    - Rejects degraded outputs whose anomaly score is worse than the original.
    - Commits full-page heals atomically into ``ReadingStore`` as a new revision
      and updates ``ReadingFtsIndex`` so search immediately reflects clean LaTeX.
    """
    manifest = store.manifest(material_id)
    if manifest.render_mode != "pdf" or not 1 <= locator <= manifest.unit_count:
        raise ReadingError("Formula self-healing requires a valid PDF page locator.")

    current_text = store.revision_unit_text(material_id, manifest.revision, locator)
    before_report = sniff_formula_anomalies(current_text)
    if not force and not before_report.corrupted:
        return {
            "ok": True,
            "healed": False,
            "skipped": True,
            "reason": "page_clean",
            "locator": locator,
            "revision": manifest.revision,
            "before_anomaly": before_report.to_dict(),
            "markdown": current_text,
        }

    norm_bbox = _normalize_bbox(bbox)
    # Tier 0: Zero-cost deterministic TeX Type1 CMap repair when full-page Type1 shift is detected.
    if not force and norm_bbox is None and "type1_math_font_shift" in before_report.reasons:
        tier0_text, tier0_count = repair_type1_math_text(current_text)
        if tier0_count > 0:
            tier0_after = sniff_formula_anomalies(tier0_text)
            if not tier0_after.corrupted or tier0_after.score < before_report.score * 0.5:
                new_revision = manifest.revision
                applied = False
                fts_reindexed = False
                glossary_entry_count = 0
                if apply_to_store:
                    res = await asyncio.to_thread(
                        apply_page_text,
                        store,
                        material_id,
                        locator=locator,
                        text=tier0_text,
                        expected_revision=manifest.revision,
                        repair_id=uuid4().hex,
                    )
                    new_revision = int(res.get("revision") or manifest.revision)
                    applied = True
                    try:
                        from deeptutor.reading.fts_index import ReadingFtsIndex

                        fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
                        fts.sync_from_reading_store(store, allowed_material_ids={material_id})
                        fts_reindexed = True
                    except Exception:  # noqa: BLE001
                        logger.debug("Post-tier0-heal FTS5 refresh skipped", exc_info=True)
                    try:
                        from deeptutor.reading.symbol_glossary import get_symbol_glossary

                        glossary = await asyncio.to_thread(
                            get_symbol_glossary,
                            store,
                            material_id,
                            force_rebuild=True,
                        )
                        glossary_entry_count = len(glossary.get("entries") or [])
                    except Exception:  # noqa: BLE001
                        logger.debug(
                            "Post-tier0-heal Symbol Glossary refresh skipped", exc_info=True
                        )
                    try:
                        from deeptutor.services.settings.beta_telemetry import record_beta_event

                        await asyncio.to_thread(
                            record_beta_event,
                            "formula_self_healed",
                            status_code="ok",
                            meta={"surface": "reading"},
                        )
                    except Exception:  # noqa: BLE001
                        logger.debug("Formula self-heal telemetry skipped", exc_info=True)
                return {
                    "ok": True,
                    "healed": True,
                    "skipped": False,
                    "cached": False,
                    "applied": applied,
                    "fts_reindexed": fts_reindexed,
                    "glossary_entry_count": glossary_entry_count,
                    "tier": "tier0_type1_cmap",
                    "locator": locator,
                    "bbox_key": "tier0:type1_cmap",
                    "revision": new_revision,
                    "model_used": "deterministic-type1-cmap",
                    "before_anomaly": before_report.to_dict(),
                    "after_anomaly": tier0_after.to_dict(),
                    "markdown": tier0_text,
                }

    eff_dpi = max(150, min(300, int(dpi)))
    bkey = f"heal:{dpi}:{_bbox_key(norm_bbox)}"
    content_id = manifest.source_hash or manifest.material_id
    raw_pdf = store.render_path(material_id)
    png_bytes = await asyncio.to_thread(
        render_pdf_page_png,
        raw_pdf,
        locator,
        bbox=norm_bbox,
        dpi=eff_dpi,
    )
    page_hash = hashlib.sha256(png_bytes).hexdigest()
    cache = _cache_for_store(store)

    cached = False
    markdown = ""
    model_used = ""
    tier_used = "tier2_vlm_220dpi"

    # Tier 1.5: Zero-cost local RapidLaTeXOCR ONNX for localized formula bbox crops.
    if norm_bbox is not None:
        try:
            from deeptutor.services.ocr.formula_onnx import (
                is_local_formula_ocr_available,
                recognize_formula_png,
            )

            if is_local_formula_ocr_available():
                onnx_bkey = f"heal_onnx:{dpi}:{_bbox_key(norm_bbox)}"
                onnx_cached = False
                onnx_md = ""
                onnx_model = "rapid_latex_onnx"
                if not force:
                    onnx_hit = await asyncio.to_thread(
                        cache.get,
                        content_id=content_id,
                        page_no=locator,
                        bbox_key=onnx_bkey,
                        page_hash=page_hash,
                    )
                    if onnx_hit is not None:
                        onnx_cached = True
                        onnx_md = str(onnx_hit["ocr_markdown"] or "").strip()
                        onnx_model = str(onnx_hit["model_used"] or "rapid_latex_onnx")
                if not onnx_md:
                    onnx_res = await recognize_formula_png(png_bytes)
                    if onnx_res.get("ok"):
                        onnx_md = str(onnx_res.get("markdown") or "").strip()
                        onnx_model = str(onnx_res.get("engine") or "rapid_latex_onnx")
                if onnx_md:
                    onnx_after = sniff_formula_anomalies(onnx_md)
                    onnx_acceptable = not onnx_after.corrupted and (
                        not before_report.corrupted or onnx_after.score < before_report.score
                    )
                    if onnx_acceptable:
                        bkey = onnx_bkey
                        cached = onnx_cached
                        markdown = onnx_md
                        model_used = onnx_model
                        tier_used = "tier1_5_formula_onnx"
        except Exception:  # noqa: BLE001
            logger.debug("Tier-1.5 formula_onnx repair skipped", exc_info=True)

    if not markdown and not force:
        hit = await asyncio.to_thread(
            cache.get,
            content_id=content_id,
            page_no=locator,
            bbox_key=bkey,
            page_hash=page_hash,
        )
        if hit is not None:
            cached = True
            markdown = str(hit["ocr_markdown"] or "").strip()
            model_used = str(hit["model_used"] or "vlm")

    if not markdown:
        sys_p, usr_p = _formula_repair_prompts(is_crop=norm_bbox is not None, language=language)
        sem = semaphore or get_vlm_page_semaphore()
        async with sem:
            if vision_caller is not None:
                called = await vision_caller(png_bytes, sys_p, usr_p)
            else:
                called = await _default_vision_call(png_bytes, sys_p, usr_p)
        if called is None:
            return {
                "ok": False,
                "healed": False,
                "skipped": False,
                "vision_required": True,
                "locator": locator,
                "revision": manifest.revision,
                "before_anomaly": before_report.to_dict(),
                "markdown": current_text,
            }
        markdown, model_used = called
        markdown = (markdown or "").strip()
        if not markdown:
            raise ReadingError("Formula self-healing VLM returned empty output.")

    after_report = sniff_formula_anomalies(markdown)
    # Safety check BEFORE writing cache: never persist a corrupted/rejected VLM output into
    # vision_ocr_cache.sqlite3 (prevents permanent cache poisoning).
    if (
        before_report.corrupted
        and after_report.corrupted
        and after_report.score >= before_report.score
    ):
        return {
            "ok": False,
            "healed": False,
            "skipped": True,
            "reason": "repair_quality_rejected",
            "locator": locator,
            "revision": manifest.revision,
            "before_anomaly": before_report.to_dict(),
            "after_anomaly": after_report.to_dict(),
            "markdown": current_text,
        }

    if not cached:
        await asyncio.to_thread(
            cache.put,
            content_id=content_id,
            page_no=locator,
            bbox_key=bkey,
            page_hash=page_hash,
            ocr_markdown=markdown,
            model_used=model_used or "vlm",
        )

    new_revision = manifest.revision
    applied = False
    fts_reindexed = False
    glossary_entry_count = 0
    if apply_to_store:
        text_to_commit = (
            markdown
            if norm_bbox is None
            else await asyncio.to_thread(
                _splice_crop_into_page_text,
                raw_pdf,
                locator,
                norm_bbox,
                current_text,
                markdown,
            )
        )
        if norm_bbox is not None and text_to_commit == current_text:
            return {
                "ok": True,
                "healed": False,
                "applied": False,
                "pending_review": True,
                "reason": "crop_location_unverified",
                "skipped": False,
                "tier": tier_used,
                "bbox_key": bkey,
                "model_used": model_used or "vlm",
                "before_anomaly": before_report.to_dict(),
                "after_anomaly": after_report.to_dict(),
                "cached": cached,
                "locator": locator,
                "revision": manifest.revision,
                "markdown": markdown,
                "fts_reindexed": False,
                "glossary_entry_count": 0,
            }
        res = await asyncio.to_thread(
            apply_page_text,
            store,
            material_id,
            locator=locator,
            text=text_to_commit,
            expected_revision=manifest.revision,
            repair_id=uuid4().hex,
        )
        new_revision = int(res.get("revision") or manifest.revision)
        applied = True
        # SYN-05: Refresh local CJK FTS5 index & Symbol Glossary immediately (0 extra Vision calls)
        try:
            from deeptutor.reading.fts_index import ReadingFtsIndex

            fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
            fts.sync_from_reading_store(store, allowed_material_ids={material_id})
            fts_reindexed = True
        except Exception:  # noqa: BLE001
            logger.debug("Post-heal FTS5 refresh skipped", exc_info=True)
        try:
            from deeptutor.reading.symbol_glossary import get_symbol_glossary

            glossary = await asyncio.to_thread(
                get_symbol_glossary,
                store,
                material_id,
                force_rebuild=True,
            )
            glossary_entry_count = len(glossary.get("entries") or [])
        except Exception:  # noqa: BLE001
            logger.debug("Post-heal Symbol Glossary refresh skipped", exc_info=True)
        try:
            from deeptutor.services.settings.beta_telemetry import record_beta_event

            await asyncio.to_thread(
                record_beta_event,
                "formula_self_healed",
                status_code="ok",
                meta={"surface": "reading"},
            )
        except Exception:  # noqa: BLE001
            logger.debug("Formula self-heal telemetry skipped", exc_info=True)

    return {
        "ok": True,
        "healed": True,
        "skipped": False,
        "cached": cached,
        "applied": applied,
        "fts_reindexed": fts_reindexed,
        "glossary_entry_count": glossary_entry_count,
        "tier": tier_used,
        "locator": locator,
        "bbox_key": bkey,
        "revision": new_revision,
        "model_used": model_used or "vlm",
        "before_anomaly": before_report.to_dict(),
        "after_anomaly": after_report.to_dict(),
        "markdown": markdown,
    }


__all__ = [
    "FORMULA_HEAL_DPI",
    "FormulaAnomalyReport",
    "detect_anomalous_formula_bbox",
    "detect_anomalous_formula_regions",
    "heal_page_formulas",
    "classify_page_visual_need",
    "repair_type1_math_text",
    "scan_material_formula_anomalies",
    "sniff_formula_anomalies",
]
