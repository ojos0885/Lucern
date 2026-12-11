"""PDF segmentation, OCR cache reuse, XY-Cut 2-column reorder, and cross-page OpenQuestionBuffer."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Callable

from deeptutor.services.pdf_backend import open_pdf
from deeptutor.services.pdf_backend.types import PdfRect, TextBlock, is_scan_pending_extractor

from .models import (
    INFERRED_DEFAULT_POINTS,
    OpenQuestionBuffer,
    PageSegmentOutcome,
    PointsSource,
    QuestionType,
    SegmentedQuestion,
    normalize_bbox_01,
)
from .ocr_port import get_offline_ocr_port

_TOP_QUESTION_RE = re.compile(
    r"^(?:第\s*[一二三四五六七八九十\d]+\s*题"
    r"|(?:Question|Problem)\s+\d{1,2}(?!\s*[-–—~]\s*\d)\b"
    r"|Q\.?\s*\d{1,2}(?!\s*[-–—~]\s*\d)(?=\s|[.):\-(\[])"
    r"|\d{1,2}\s*[.、．)]"
    r"|（[一二三四五六七八九十]）)",
    re.I,
)
_Q_NO_EXTRACT_RE = re.compile(
    r"^(?:第\s*([一二三四五六七八九十\d]+)\s*题"
    r"|(?:Question|Problem)\s+(\d{1,2})(?!\s*[-–—~]\s*\d)\b"
    r"|Q\.?\s*(\d{1,2})(?!\s*[-–—~]\s*\d)(?=\s|[.):\-(\[])"
    r"|(\d{1,2})\s*[.、．)]"
    r"|（([一二三四五六七八九十])）)",
    re.I,
)
_SUB_QUESTION_RE = re.compile(r"^(?:\(\s*\d+\s*\)|（\s*\d+\s*）|[①②③④⑤⑥⑦⑧⑨⑩])")
_SECTION_HEADER_RE = re.compile(r"^[一二三四五六七八九十]+\s*[、.．]\s*(.+)$")
_EN_PART_SECTION_HEADER_RE = re.compile(
    r"^(?:Part|Section)\s+(?:[IVX]+|[A-Z]|\d+)\s*"
    r"(?:[:.\-—–]\s*|\(\s*|\s+(?=(?:multiple|single|true|false|fill|short|long|free|essay|proofs?\b|problems?\b|calculation|comput|coding|programming|algorithm|case|open|written)))"
    r"(.+)$",
    re.I,
)
# Case-sensitive uppercase Roman numeral section headers only (never match lowercase subparts i), ii), iv)).
_EN_ROMAN_SECTION_HEADER_RE = re.compile(
    r"^(?:I|II|III|IV|V|VI|VII|VIII|IX|X)\s*[.:)\-]\s*(.+)$"
)
_EN_IMPERATIVE_SUBPART_RE = re.compile(
    r"^(?:prove|show|verify|demonstrate|compute|calculate|evaluate|find|solve|determine|"
    r"derive|explain|describe|analyze|analyse|design\s+(?:a|an|the)\b|implement\s+(?:a|an|the)\b|"
    r"write\s+(?:a|an|the)\b|construct|give\s+(?:a|an|the)\b|state\s+and\s+prove|"
    r"let\b|suppose\b|assume\b|given\b|consider\b|what\b|which\b|why\b|how\b)",
    re.I,
)
_SECTION_POINTS_RE = re.compile(
    r"每(?:小)?题\s*(\d+(?:\.\d+)?)\s*分"
    r"|(\d+(?:\.\d+)?)\s*(?:points?|pts?\.?|marks?)\s*(?:each|per\s+(?:question|problem|item))"
    r"|(?:each|per)\s+(?:question|problem|item)\s*(?:is\s+worth|worth|:|=)?\s*(\d+(?:\.\d+)?)\s*(?:points?|pts?\.?|marks?)",
    re.I,
)
_EXPLICIT_POINTS_RE = re.compile(
    r"(?:本题满分|本题|满分|共)\s*[（(]?\s*(\d+(?:\.\d+)?)\s*分\s*[)）]?"
    r"|[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[)）]"
    r"|[(\[（]\s*(?:worth\s+)?(\d+(?:\.\d+)?)\s*(?:points?|pts?\.?|marks?)(?!\s*(?:each|per\b))\s*[)\]）]"
    r"|\bworth\s+(\d+(?:\.\d+)?)\s*(?:points?|pts?\.?|marks?)(?!\s*(?:each|per\b))",
    re.I,
)


@dataclass(slots=True)
class _NormBlock:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float


def _is_margin_block(nb: _NormBlock) -> bool:
    if nb.y1 <= 0.06 or nb.y0 >= 0.94:
        return True
    if (nb.y0 < 0.06 or nb.y1 > 0.94) and (nb.y1 - nb.y0) < 0.04:
        first_line = nb.text.strip().splitlines()[0].strip() if nb.text.strip() else ""
        if not _TOP_QUESTION_RE.match(first_line):
            return True
    return False


def reorder_two_column_blocks(
    blocks: list[TextBlock],
    page_rect: PdfRect,
) -> list[_NormBlock]:
    """Normalize coordinates, drop header/footer margins, and apply XY-Cut 2-column reorder."""
    if page_rect.width <= 0 or page_rect.height <= 0:
        return []
    norm_blocks: list[_NormBlock] = []
    for blk in blocks:
        txt = str(blk.text or "").strip()
        if not txt:
            continue
        nr = blk.bbox.normalized(page_rect)
        nb = _NormBlock(
            text=txt,
            x0=max(0.0, min(1.0, nr.x0)),
            y0=max(0.0, min(1.0, nr.y0)),
            x1=max(0.0, min(1.0, nr.x1)),
            y1=max(0.0, min(1.0, nr.y1)),
        )
        if _is_margin_block(nb):
            continue
        norm_blocks.append(nb)

    if len(norm_blocks) < 6:
        norm_blocks.sort(key=lambda b: (round(b.y0, 4), round(b.x0, 4)))
        return norm_blocks

    best_gutter: float | None = None
    best_clear_span = 0.0
    for step in range(42, 59):
        gx = step / 100.0
        left = [b for b in norm_blocks if b.x1 <= gx + 0.015]
        right = [b for b in norm_blocks if b.x0 >= gx - 0.015]
        if len(left) < 3 or len(right) < 3:
            continue
        crossing = sorted(
            (b for b in norm_blocks if b.x0 < gx - 0.015 and b.x1 > gx + 0.015),
            key=lambda b: b.y0,
        )
        # Measure contiguous vertical coverage in [0.06, 0.94] free of crossing blocks
        covered = 0.0
        cur_end = 0.06
        for cb in crossing:
            cy0 = max(0.06, cb.y0)
            cy1 = min(0.94, cb.y1)
            if cy1 > cur_end:
                covered += cy1 - max(cur_end, cy0)
                cur_end = cy1
        clear_span = max(0.0, (0.94 - 0.06) - covered)
        if clear_span > 0.65 and clear_span > best_clear_span:
            best_clear_span = clear_span
            best_gutter = gx

    if best_gutter is None:
        norm_blocks.sort(key=lambda b: (round(b.y0, 4), round(b.x0, 4)))
        return norm_blocks

    gx = best_gutter
    left_col = [b for b in norm_blocks if b.x1 <= gx + 0.015]
    right_col = [b for b in norm_blocks if b.x0 >= gx - 0.015]
    spanning = [b for b in norm_blocks if b not in left_col and b not in right_col]
    left_col.sort(key=lambda b: (round(b.y0, 4), round(b.x0, 4)))
    right_col.sort(key=lambda b: (round(b.y0, 4), round(b.x0, 4)))
    spanning.sort(key=lambda b: (round(b.y0, 4), round(b.x0, 4)))

    first_col_y = min(
        min((b.y0 for b in left_col), default=1.0),
        min((b.y0 for b in right_col), default=1.0),
    )
    top_spanning = [b for b in spanning if b.y1 <= first_col_y + 0.02]
    tail_spanning = [b for b in spanning if b not in top_spanning]
    return [*top_spanning, *left_col, *right_col, *tail_spanning]


def _classify_ocr_need(
    raw_text: str,
    signals: dict[str, float],
) -> tuple[bool, str | None]:
    from deeptutor.reading import vision_ocr

    stripped = (raw_text or "").strip()
    if signals.get("full_page_image_flag", 0.0) >= 1.0:
        return True, "full_page_image_flag"
    if signals.get("image_area_ratio", 0.0) > 0.72:
        return True, "image_area_ratio"
    if signals.get("missing_tounicode_font_ratio", 0.0) > 0.35:
        return True, "missing_tounicode_font_ratio"
    if len(stripped) < 30:
        return True, "low_text_density"
    if vision_ocr.page_needs_vision_ocr(
        raw_text,
        has_images=signals.get("image_area_ratio", 0.0) > 0.15,
    ):
        return True, "garbled_or_formula_ocr"
    return False, None


def _infer_question_type(text: str, section_type: QuestionType | None) -> QuestionType:
    if section_type is not None and section_type != "unknown":
        return section_type
    t = text or ""
    t_lower = t.lower()
    has_upper_choices = (
        bool(re.search(r"(?:^|\s)A\s*[.、)]", t))
        and bool(re.search(r"(?:^|\s)B\s*[.、)]", t))
    )
    has_lower_mcq_choices = (
        "(a)" in t_lower
        and "(b)" in t_lower
        and ("(c)" in t_lower or "multiple choice" in t_lower)
    )
    if (
        has_upper_choices
        or "（   ）" in t
        or "(   )" in t
        or has_lower_mcq_choices
    ):
        return "choice"
    if "____" in t or "＿＿" in t or "填空" in t or "fill in the blank" in t_lower:
        return "fill"
    if "证明" in t or re.search(r"\b(?:prove|show\s+that)\b", t_lower):
        return "proof"
    if any(tok in t for tok in ("计算", "求", "设", "已知")) or re.search(
        r"\b(?:compute|calculate|evaluate|find|solve|determine|derive|explain|describe|implement|design)\b",
        t_lower,
    ):
        return "essay"
    return "unknown"


def _parse_section_header(line: str) -> tuple[QuestionType | None, float | None]:
    stripped = line.strip()
    m = _SECTION_HEADER_RE.match(stripped)
    is_english = False
    if not m:
        m = _EN_PART_SECTION_HEADER_RE.match(stripped) or _EN_ROMAN_SECTION_HEADER_RE.match(stripped)
        is_english = bool(m)
    if not m:
        return None, None
    body = m.group(1).strip()
    body_lower = body.lower()
    pts_m = _SECTION_POINTS_RE.search(body)
    pts_str = next((g for g in pts_m.groups() if g is not None), None) if pts_m else None
    pts = float(pts_str) if pts_str is not None else None
    if pts is not None and pts <= 0:
        pts = None

    # Guard against question subparts like "Part 1: Prove that BFS..." or "Part 2: Design an algorithm..."
    if is_english and pts is None and _EN_IMPERATIVE_SUBPART_RE.match(body):
        return None, None

    q_type: QuestionType | None = None
    if (
        "选择" in body
        or "判断" in body
        or any(
            kw in body_lower
            for kw in ("multiple choice", "single choice", "true/false", "true or false", "mcq")
        )
    ):
        q_type = "choice"
    elif "填空" in body or any(
        kw in body_lower
        for kw in ("fill in the blank", "fill-in-the-blank", "fill in blank", "completion")
    ):
        q_type = "fill"
    elif "证明" in body or bool(re.search(r"\bproofs?\b", body_lower)):
        q_type = "proof"
    elif any(
        kw in body
        for kw in (
            "解答",
            "计算",
            "简答",
            "论述",
            "综合",
            "案例",
            "应用",
            "分析",
            "名词解释",
            "编程",
            "算法",
            "设计",
            "问答",
            "实务",
        )
    ) or any(
        kw in body_lower
        for kw in (
            "short answer",
            "long answer",
            "free response",
            "essay",
            "open-ended",
            "open ended",
            "problem solving",
            "problems",
            "calculation",
            "computation",
            "computational",
            "analytical",
            "analysis",
            "programming",
            "coding",
            "algorithm",
            "design",
            "case study",
            "written",
        )
    ):
        q_type = "essay"
    return q_type, pts


def _extract_explicit_points(text: str) -> float | None:
    m = _EXPLICIT_POINTS_RE.search(text or "")
    if not m:
        return None
    val_str = next((g for g in m.groups() if g is not None), None)
    try:
        val = float(val_str) if val_str is not None else 0.0
        return val if val > 0 else None
    except (TypeError, ValueError):
        return None


def _extract_question_no(line: str) -> str | None:
    stripped = line.strip()
    if _SUB_QUESTION_RE.match(stripped):
        return None
    m = _Q_NO_EXTRACT_RE.match(stripped)
    if not m:
        return None
    return next((str(g).strip() for g in m.groups() if g is not None), None)


def _resolve_points(
    *,
    text: str,
    q_type: QuestionType,
    section_points: float | None,
) -> tuple[float, PointsSource]:
    exp = _extract_explicit_points(text)
    if exp is not None:
        return exp, "explicit"
    if section_points is not None and section_points > 0:
        return float(section_points), "section_header"
    return float(INFERRED_DEFAULT_POINTS.get(q_type, 5.0)), "inferred_default"


def _union_bbox(b1: list[float] | None, b2: list[float] | None) -> list[float] | None:
    if b1 is None:
        return b2
    if b2 is None:
        return b1
    return [
        round(min(b1[0], b2[0]), 4),
        round(min(b1[1], b2[1]), 4),
        round(max(b1[2], b2[2]), 4),
        round(max(b1[3], b2[3]), 4),
    ]


def _flush_buffer(buf: OpenQuestionBuffer | None) -> SegmentedQuestion | None:
    if buf is None:
        return None
    full_text = "\n".join(buf.text_parts).strip()
    if not full_text:
        return None
    quote = " ".join(full_text.split())[:200]
    return SegmentedQuestion(
        question_no=buf.question_no,
        question_type=buf.question_type,
        page_1based=buf.start_page,
        continuation_pages=list(buf.continuation_pages),
        bbox_norm=buf.bbox_norm,
        text=full_text,
        quote_snippet=quote,
        points=buf.points,
        points_source=buf.points_source,
    )


class PdfExamSegmenter:
    """Page-by-page PDF segmenter with OCR cache reuse and checkpoint state."""

    def __init__(
        self,
        *,
        reading_store: Any | None = None,
        use_offline_ocr_if_available: bool = True,
    ) -> None:
        self.reading_store = reading_store
        self.use_offline_ocr_if_available = bool(use_offline_ocr_if_available)

    def _try_reuse_cached_text(
        self,
        *,
        material_id: str | None,
        manifest: Any | None,
        page_1based: int,
    ) -> str | None:
        if self.reading_store is None or manifest is None or not material_id:
            return None
        from deeptutor.reading import vision_ocr

        # 1. Check ReadingStore.revision_unit_text()
        try:
            if not is_scan_pending_extractor(getattr(manifest, "extractor", "")):
                rev_text = self.reading_store.revision_unit_text(
                    material_id, int(manifest.revision), int(page_1based)
                )
                if (
                    isinstance(rev_text, str)
                    and len(rev_text.strip()) >= 30
                    and not vision_ocr.page_needs_vision_ocr(rev_text, has_images=False)
                ):
                    return rev_text
        except Exception:
            pass

        # 2. Check Vision OCR cache (ai_artifact_cache.sqlite3 + legacy fallback)
        try:
            source_hash = str(getattr(manifest, "source_hash", "") or getattr(manifest, "material_id", ""))
            cached = vision_ocr.lookup_cached_page_ocr(
                self.reading_store.root,
                source_hash,
                int(page_1based),
            )
            if cached and str(cached.get("ocr_markdown") or "").strip():
                return str(cached["ocr_markdown"]).strip()
        except Exception:
            pass
        return None

    def process_page(
        self,
        pdf_page: Any,
        *,
        page_1based: int,
        material_id: str | None,
        manifest: Any | None,
        state: dict[str, Any],
    ) -> tuple[PageSegmentOutcome, list[SegmentedQuestion]]:
        """Process one PdfPage, updating `state` (with OpenQuestionBuffer) in place."""
        from deeptutor.reading import vision_ocr

        reused_text = self._try_reuse_cached_text(
            material_id=material_id,
            manifest=manifest,
            page_1based=page_1based,
        )
        segments: list[tuple[str, list[float] | None]] = []
        reused_cache = False

        if reused_text is not None:
            reused_cache = True
            for line in reused_text.splitlines():
                if line.strip():
                    segments.append((line.strip(), None))
        else:
            raw_text = str(pdf_page.extract_text() or "")
            signals = dict(pdf_page.ocr_signals() or {})
            needs_ocr, reason = _classify_ocr_need(raw_text, signals)
            if needs_ocr:
                port = get_offline_ocr_port() if self.use_offline_ocr_if_available else None
                if port is not None and port.is_available():
                    rect = pdf_page.rect
                    png_bytes = pdf_page.render_png(dpi=144)
                    ocr_text = str(
                        port.ocr_png_bytes(png_bytes, float(rect.width), float(rect.height)) or ""
                    ).strip()
                    if ocr_text:
                        if self.reading_store is not None and manifest is not None:
                            try:
                                source_hash = str(
                                    getattr(manifest, "source_hash", "")
                                    or getattr(manifest, "material_id", "")
                                )
                                if source_hash:
                                    vision_ocr._cache_for_store(self.reading_store).put(
                                        content_id=source_hash,
                                        page_no=int(page_1based),
                                        bbox_key="full",
                                        page_hash=source_hash,
                                        ocr_markdown=ocr_text,
                                        model_used="offline_ocr_port",
                                    )
                            except Exception:
                                pass
                        for line in ocr_text.splitlines():
                            if line.strip():
                                segments.append((line.strip(), None))
                    else:
                        return (
                            PageSegmentOutcome(
                                page_1based=page_1based,
                                page_status="needs_ocr",
                                ocr_reason=reason or "empty_ocr",
                            ),
                            [],
                        )
                else:
                    return (
                        PageSegmentOutcome(
                            page_1based=page_1based,
                            page_status="needs_ocr",
                            ocr_reason=reason or "needs_ocr",
                        ),
                        [],
                    )
            else:
                blocks = list(pdf_page.text_blocks() or [])
                if blocks:
                    reordered = reorder_two_column_blocks(blocks, pdf_page.rect)
                    for nb in reordered:
                        nb_box = [
                            round(nb.x0, 4),
                            round(nb.y0, 4),
                            round(nb.x1, 4),
                            round(nb.y1, 4),
                        ]
                        for line in nb.text.splitlines():
                            if line.strip():
                                segments.append((line.strip(), nb_box))
                else:
                    for line in raw_text.splitlines():
                        if line.strip():
                            segments.append((line.strip(), None))

        if not segments:
            return (
                PageSegmentOutcome(
                    page_1based=page_1based,
                    page_status="skipped_empty",
                    reused_ocr_cache=reused_cache,
                ),
                [],
            )

        flushed: list[SegmentedQuestion] = []
        raw_buf = state.get("open_question")
        buf = OpenQuestionBuffer.from_dict(raw_buf) if isinstance(raw_buf, dict) else None
        section_type: QuestionType | None = state.get("section_type")
        section_points: float | None = state.get("section_points")

        for line_text, bbox in segments:
            sec_t, sec_p = _parse_section_header(line_text)
            if sec_t is not None or sec_p is not None:
                # Section header closes any previous open question before starting new section
                done = _flush_buffer(buf)
                if done is not None:
                    flushed.append(done)
                buf = None
                if sec_t is not None:
                    section_type = sec_t
                    section_points = sec_p
                elif sec_p is not None:
                    section_points = sec_p
                continue

            q_no = _extract_question_no(line_text)
            if q_no is not None:
                done = _flush_buffer(buf)
                if done is not None:
                    flushed.append(done)
                q_type = _infer_question_type(line_text, section_type)
                pts, pts_src = _resolve_points(
                    text=line_text,
                    q_type=q_type,
                    section_points=section_points,
                )
                buf = OpenQuestionBuffer(
                    question_no=q_no,
                    question_type=q_type,
                    start_page=page_1based,
                    bbox_norm=normalize_bbox_01(bbox),
                    points=pts,
                    points_source=pts_src,
                    continuation_pages=[],
                    text_parts=[line_text],
                )
            elif buf is not None:
                buf.append_text(page_1based, line_text)
                if page_1based == buf.start_page and bbox is not None:
                    buf.bbox_norm = _union_bbox(buf.bbox_norm, normalize_bbox_01(bbox))
                # Re-check explicit points if found on continuation line of same question
                if buf.points_source != "explicit":
                    exp = _extract_explicit_points(line_text)
                    if exp is not None:
                        buf.points = exp
                        buf.points_source = "explicit"
                if buf.question_type == "unknown":
                    inferred = _infer_question_type("\n".join(buf.text_parts), section_type)
                    if inferred != "unknown":
                        buf.question_type = inferred
                        if buf.points_source == "inferred_default":
                            buf.points = float(INFERRED_DEFAULT_POINTS.get(inferred, 5.0))

        state["open_question"] = buf.to_dict() if buf is not None else None
        state["section_type"] = section_type
        state["section_points"] = section_points
        return (
            PageSegmentOutcome(
                page_1based=page_1based,
                page_status="done",
                reused_ocr_cache=reused_cache,
            ),
            flushed,
        )

    def segment_pdf_file(
        self,
        pdf_path: Path,
        *,
        material_id: str | None = None,
        manifest: Any | None = None,
        start_page: int = 1,
        initial_state: dict[str, Any] | None = None,
        on_page_done: Callable[[PageSegmentOutcome, list[SegmentedQuestion], dict[str, Any]], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> tuple[list[PageSegmentOutcome], list[SegmentedQuestion]]:
        """Segment a PDF via `open_pdf(pdf_path)` with optional per-page callbacks."""
        state: dict[str, Any] = dict(initial_state or {})
        outcomes: list[PageSegmentOutcome] = []
        questions: list[SegmentedQuestion] = []

        with open_pdf(pdf_path) as doc:
            total = len(doc)
            for p_1based in range(max(1, int(start_page)), total + 1):
                if should_stop is not None and should_stop():
                    break
                page = doc[p_1based - 1]
                outcome, flushed = self.process_page(
                    page,
                    page_1based=p_1based,
                    material_id=material_id,
                    manifest=manifest,
                    state=state,
                )
                outcomes.append(outcome)
                questions.extend(flushed)
                if on_page_done is not None:
                    on_page_done(outcome, flushed, state)

        # Flush remaining open question only if we completed up to the end (not stopped early)
        if should_stop is None or not should_stop():
            raw_buf = state.get("open_question")
            if isinstance(raw_buf, dict):
                last_q = _flush_buffer(OpenQuestionBuffer.from_dict(raw_buf))
                if last_q is not None:
                    questions.append(last_q)
                    state["open_question"] = None

        return outcomes, questions


def flush_open_question_state(state: dict[str, Any]) -> SegmentedQuestion | None:
    raw_buf = state.get("open_question")
    if isinstance(raw_buf, dict):
        q = _flush_buffer(OpenQuestionBuffer.from_dict(raw_buf))
        state["open_question"] = None
        return q
    return None
