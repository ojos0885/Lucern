"""Motion Scene DSL v2 models and deterministic 2D-deconflicted compiler.

Layering contract:
- Pure headless learning module: MUST NOT import ``deeptutor.api``, ``fastapi``, or ``electron``.
- Read-only reuse of ``deeptutor.learning.whiteboard_conflicts`` for deterministic 2D
  collision detection and auto-deconfliction.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
import re
from typing import Any, Literal, Union
from xml.etree import ElementTree as StdET

import defusedxml.ElementTree as ET
from pydantic import BaseModel, ConfigDict, Field, model_validator

from deeptutor.learning.whiteboard_compiler import (
    DiagramSvgBlock,
    FormulaAnatomyCardSpec,
    KitLabBlock,
    LessonPhaseLiteral,
    MicroChartBlock,
    NarrationCue,
    WhiteboardBlock,
    WhiteboardLessonDeck,
    WhiteboardLessonFrame,
    WhiteboardNarration,
    WhiteboardQuickCheckSpec,
    WhiteboardSourceMode,
)
from deeptutor.learning.whiteboard_conflicts import (
    DEFAULT_CANVAS_HEIGHT,
    DEFAULT_CANVAS_WIDTH,
    DEFAULT_OVERLAP_THRESHOLD,
    auto_resolve_layout_conflicts,
    detect_svg_layout_conflicts,
    detect_whiteboard_conflicts,
)

MotionEasingLiteral = Literal["linear", "ease_in_out", "ease_out", "spring"]
StrokeEasingLiteral = Literal["linear", "ease_out", "ease_in_out"]
KitEasingLiteral = Literal["linear", "ease_in_out", "ease_out"]

_MATH_SEGMENT_RE = re.compile(r"\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$")
_CJK_SPAN_RE = re.compile(r"[\u4e00-\u9fff]+")
_TOKEN_SPLIT_RE = re.compile(
    r"\$\$[^$]+?\$\$|\$[^$\n]+?\$|[A-Za-z0-9_]+(?:[.=+\-*/^_][A-Za-z0-9_]+)*|[\u4e00-\u9fff]+"
)
_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
_TEX_STRIP_RE = re.compile(r"\\[A-Za-z]+|[{}^_$\\]")

_GREEK_SPOKEN_ALIASES: dict[str, tuple[str, ...]] = {
    "alpha": ("阿尔法", "α", "alpha"),
    "beta": ("贝塔", "β", "beta"),
    "gamma": ("伽马", "γ", "gamma"),
    "delta": ("德尔塔", "δ", "Δ", "delta", "变化量"),
    "epsilon": ("艾普西隆", "ε", "epsilon"),
    "theta": ("西塔", "θ", "theta", "夹角"),
    "lambda": ("拉姆达", "λ", "lambda"),
    "mu": ("缪", "μ", "mu"),
    "pi": ("派", "π", "pi"),
    "sigma": ("西格玛", "σ", "Σ", "sigma"),
    "omega": ("欧米伽", "ω", "Ω", "omega"),
    "xi": ("克西", "ξ", "xi", "中值"),
    "phi": ("斐", "φ", "Φ", "phi"),
}


class StrictMotionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, allow_inf_nan=False)


class WordTimingSpan(StrictMotionModel):
    """Word- or phrase-level karaoke timing span with optional formula symbol anchor."""

    word: str = Field(..., min_length=1)
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=0)
    formula_token_id: str | None = None
    block_id: str | None = None
    cue_id: str | None = None

    @model_validator(mode="after")
    def _validate_range(self) -> WordTimingSpan:
        if self.end_ms < self.start_ms:
            raise ValueError("WordTimingSpan.end_ms must be >= start_ms")
        return self


class CameraKeyframe(StrictMotionModel):
    """Smooth 2D camera push/pull keyframe anchored to an optional board block."""

    at_ms: int = Field(..., ge=0)
    focus_block_id: str | None = None
    zoom: float = Field(default=1.0, ge=0.5, le=2.5)
    tx: float = 0.0
    ty: float = 0.0
    easing: MotionEasingLiteral = "ease_in_out"


class SvgStrokeReveal(StrictMotionModel):
    """Handwriting-style SVG stroke-dashoffset reveal schedule."""

    element_id: str = Field(..., min_length=1)
    start_ms: int = Field(..., ge=0)
    duration_ms: int = Field(..., gt=0)
    path_length_hint: float = Field(default=320.0, gt=0.0)
    block_id: str | None = None
    easing: StrokeEasingLiteral = "ease_out"


class KitParamInterpolation(StrictMotionModel):
    """Continuous numeric parameter interpolation for SandboxedKitFrame scenes."""

    kit_id: str = Field(..., min_length=1)
    param_name: str = Field(..., min_length=1)
    from_value: float
    to_value: float
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=0)
    easing: KitEasingLiteral = "ease_in_out"
    block_id: str | None = None

    @model_validator(mode="after")
    def _validate_range(self) -> KitParamInterpolation:
        if self.end_ms < self.start_ms:
            raise ValueError("KitParamInterpolation.end_ms must be >= start_ms")
        return self


class LayoutElementBox(StrictMotionModel):
    """Deterministic 2D bounding box for a board block on the canonical canvas."""

    block_id: str = Field(..., min_length=1)
    kind: str = Field(..., min_length=1)
    left: float
    top: float
    width: float = Field(..., gt=0.0)
    height: float = Field(..., gt=0.0)
    label: str = ""


class ConflictResolutionSummary(StrictMotionModel):
    """Summary of 2D geometric conflict scan and automatic deconfliction."""

    initial_conflict_count: int = Field(default=0, ge=0)
    resolved_conflict_count: int = Field(default=0, ge=0)
    svg_conflict_count: int = Field(default=0, ge=0)
    auto_rearranged: bool = False
    canvas_width: float = Field(default=DEFAULT_CANVAS_WIDTH, gt=0.0)
    canvas_height: float = Field(default=DEFAULT_CANVAS_HEIGHT, gt=0.0)
    messages: list[str] = Field(default_factory=list)


class MotionSceneFrame(StrictMotionModel):
    """Motion Scene DSL v2 frame backward-compatible with WhiteboardLessonFrame."""

    frame_id: str
    frame_index: int = Field(..., ge=1)
    lesson_phase: LessonPhaseLiteral
    keypoint_zh: str
    blocks: list[WhiteboardBlock] = Field(default_factory=list)
    narration: WhiteboardNarration
    quick_check: WhiteboardQuickCheckSpec | None = None

    duration_ms: int = Field(default=0, ge=0)
    layout_boxes: list[LayoutElementBox] = Field(default_factory=list)
    word_timings: list[WordTimingSpan] = Field(default_factory=list)
    camera_keyframes: list[CameraKeyframe] = Field(default_factory=list)
    svg_stroke_reveals: list[SvgStrokeReveal] = Field(default_factory=list)
    kit_param_interpolations: list[KitParamInterpolation] = Field(default_factory=list)
    conflict_report: ConflictResolutionSummary = Field(default_factory=ConflictResolutionSummary)


class MotionSceneDeck(StrictMotionModel):
    """Motion Scene DSL v2 deck backward-compatible with WhiteboardLessonDeck."""

    schema_version: Literal[2] = 2
    base_schema_version: Literal[1] = 1
    deck_id: str
    familiar_progress: float = Field(default=0.0, ge=0.0, le=1.0)
    last_frame_id: str | None = None
    path_id: str
    kp_id: str
    topic_id: str | None = None
    subject_id: str | None = None
    source_mode: WhiteboardSourceMode
    total_frames: int = Field(..., ge=1)
    estimated_minutes: float = Field(..., ge=0.5)
    persistent_visual: Union[KitLabBlock, DiagramSvgBlock, MicroChartBlock, None] = None
    pinned_lab: KitLabBlock | None = None
    feynman_intuition_zh: str = ""
    suggested_questions_zh: list[str] = Field(default_factory=list)

    frames: list[MotionSceneFrame] = Field(default_factory=list)
    total_duration_ms: int = Field(default=0, ge=0)
    canvas_width: float = Field(default=DEFAULT_CANVAS_WIDTH, gt=0.0)
    canvas_height: float = Field(default=DEFAULT_CANVAS_HEIGHT, gt=0.0)
    total_initial_conflicts: int = Field(default=0, ge=0)
    total_remaining_conflicts: int = Field(default=0, ge=0)
    auto_deconflicted: bool = False


def _estimate_duration_ms(text: str) -> int:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return 1200
    return max(800, min(18000, int(round(len(cleaned) * 240))))


def _normalize_cue_timings(
    cue_timings: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
) -> dict[str, dict[str, int]]:
    """Normalize flexible cue_timings inputs into ``{cue_id: {duration_ms? , start_ms?, end_ms?}}``."""
    out: dict[str, dict[str, int]] = {}
    if cue_timings is None:
        return out

    def _record(cid: str, val: Any) -> None:
        key = str(cid or "").strip()
        if not key:
            return
        if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val) and val > 0:
            out[key] = {"duration_ms": max(100, int(round(val)))}
            return
        if isinstance(val, (tuple, list)) and len(val) >= 2:
            s, e = val[0], val[1]
            if (
                isinstance(s, (int, float))
                and isinstance(e, (int, float))
                and not isinstance(s, bool)
                and not isinstance(e, bool)
                and math.isfinite(s)
                and math.isfinite(e)
            ):
                start_i = max(0, int(round(s)))
                end_i = max(start_i + 1, int(round(e)))
                out[key] = {"start_ms": start_i, "end_ms": end_i, "duration_ms": end_i - start_i}
            return
        if isinstance(val, Mapping):
            entry: dict[str, int] = {}
            dur = val.get("duration_ms") or val.get("actual_duration_ms") or val.get("actualDurationMs")
            st = val.get("start_ms") if "start_ms" in val else val.get("actualStartMs")
            en = val.get("end_ms") if "end_ms" in val else val.get("actualEndMs")
            if isinstance(st, (int, float)) and not isinstance(st, bool) and math.isfinite(st):
                entry["start_ms"] = max(0, int(round(st)))
            if isinstance(en, (int, float)) and not isinstance(en, bool) and math.isfinite(en):
                entry["end_ms"] = max(0, int(round(en)))
            if isinstance(dur, (int, float)) and not isinstance(dur, bool) and math.isfinite(dur) and dur > 0:
                entry["duration_ms"] = max(100, int(round(dur)))
            elif "start_ms" in entry and "end_ms" in entry and entry["end_ms"] > entry["start_ms"]:
                entry["duration_ms"] = entry["end_ms"] - entry["start_ms"]
            if entry:
                out[key] = entry

    if isinstance(cue_timings, Mapping):
        for k, v in cue_timings.items():
            _record(str(k), v)
    elif isinstance(cue_timings, Sequence) and not isinstance(cue_timings, (str, bytes)):
        for item in cue_timings:
            if isinstance(item, Mapping):
                cid = str(item.get("cue_id") or item.get("cueId") or item.get("id") or "")
                _record(cid, item)
    return out


def _reconcile_frame_narration(
    narration: WhiteboardNarration,
    normalized_timings: dict[str, dict[str, int]],
    fallback_block_id: str,
    fallback_text: str,
) -> tuple[WhiteboardNarration, list[NarrationCue], int]:
    """Deterministically reconcile caption cues with optional measured durations."""
    captions = list(narration.captions)
    if not captions:
        base_text = (
            narration.subtitle_zh.strip()
            or narration.spoken_narration_zh.strip()
            or fallback_text.strip()
            or "板书讲解"
        )
        override = normalized_timings.get("cue_0") or {}
        dur = override.get("duration_ms") or (
            narration.duration_ms if narration.duration_ms > 0 else _estimate_duration_ms(base_text)
        )
        dur = max(400, int(dur))
        synth_cue = NarrationCue(
            cue_id="cue_0",
            block_id=fallback_block_id,
            start_ms=0,
            end_ms=dur,
            text=base_text,
        )
        updated_narration = narration.model_copy(
            update={"duration_ms": dur, "captions": [synth_cue]}
        )
        return updated_narration, [synth_cue], dur

    reconciled: list[NarrationCue] = []
    cursor = 0
    for idx, cue in enumerate(captions):
        override = normalized_timings.get(cue.cue_id) or {}
        if "start_ms" in override and "end_ms" in override and override["end_ms"] > override["start_ms"]:
            start_ms = max(cursor, override["start_ms"])
            dur_ms = max(100, override["end_ms"] - override["start_ms"])
            end_ms = start_ms + dur_ms
        elif "duration_ms" in override:
            start_ms = cursor
            end_ms = start_ms + max(100, override["duration_ms"])
        else:
            raw_dur = cue.end_ms - cue.start_ms
            dur_ms = raw_dur if raw_dur > 0 else _estimate_duration_ms(cue.text)
            start_ms = cursor
            end_ms = start_ms + max(100, dur_ms)
        cursor = end_ms
        reconciled.append(
            NarrationCue(
                cue_id=cue.cue_id or f"cue_{idx}",
                block_id=cue.block_id or fallback_block_id,
                start_ms=start_ms,
                end_ms=end_ms,
                text=cue.text,
            )
        )

    total_ms = max(cursor, 1)
    updated_narration = narration.model_copy(
        update={"duration_ms": total_ms, "captions": reconciled}
    )
    return updated_narration, reconciled, total_ms


def _extract_formula_anchors(blocks: Sequence[WhiteboardBlock]) -> list[tuple[str, set[str]]]:
    """Collect ``(formula_token_id, match_terms)`` pairs from formula cards and board math."""
    anchors: list[tuple[str, set[str]]] = []

    def _expand_terms(raw: str) -> set[str]:
        terms: set[str] = set()
        clean = raw.strip().strip("$").strip()
        if not clean:
            return terms
        terms.add(clean.lower())
        stripped = _TEX_STRIP_RE.sub("", clean).strip().lower()
        if stripped:
            terms.add(stripped)
        for cmd in re.findall(r"\\([A-Za-z]+)", clean):
            low = cmd.lower()
            terms.add(low)
            for alias in _GREEK_SPOKEN_ALIASES.get(low, ()):
                terms.add(alias.lower())
        for var in re.findall(r"[A-Za-z][A-Za-z0-9_]{0,5}", stripped):
            terms.add(var.lower())
        return {t for t in terms if t}

    for block in blocks:
        if isinstance(block, MicroChartBlock) and isinstance(
            block.normalized_spec, FormulaAnatomyCardSpec
        ):
            spec = block.normalized_spec
            if spec.hero_formula_latex.strip():
                anchors.append(
                    (f"{block.id}:hero", _expand_terms(spec.hero_formula_latex))
                )
            for idx, item in enumerate(spec.symbol_breakdowns):
                token_id = item.byrne_ref.strip() or f"{block.id}:sym:{idx}"
                terms = _expand_terms(item.symbol_latex)
                if item.role_label_zh.strip():
                    terms.add(item.role_label_zh.strip().lower())
                    for part in re.findall(r"[\u4e00-\u9fff]{2,4}", item.role_label_zh):
                        terms.add(part)
                anchors.append((token_id, terms))
        elif block.kind == "board_markdown":
            for idx, m in enumerate(_MATH_SEGMENT_RE.finditer(block.markdown or "")):
                expr = (m.group(1) or m.group(2) or "").strip()
                if expr:
                    anchors.append((f"{block.id}:math:{idx}", _expand_terms(expr)))
    return anchors


def _tokenize_karaoke_words(text: str) -> list[str]:
    """Split bilingual/math narration into readable karaoke phrase/word tokens."""
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return []
    raw_tokens = _TOKEN_SPLIT_RE.findall(cleaned)
    if not raw_tokens:
        return [cleaned]
    tokens: list[str] = []
    for tok in raw_tokens:
        if _CJK_SPAN_RE.fullmatch(tok) and len(tok) > 4:
            # Chunk long Chinese runs into natural 2-4 char rhythmic spans
            pos = 0
            n = len(tok)
            while pos < n:
                rem = n - pos
                step = 3 if rem >= 5 or rem == 3 else (2 if rem in (2, 4) else rem)
                tokens.append(tok[pos : pos + step])
                pos += step
        else:
            tokens.append(tok)
    return [t for t in tokens if t.strip()]


def _match_formula_token_id(
    token: str,
    anchors: Sequence[tuple[str, set[str]]],
) -> str | None:
    if not anchors:
        return None
    low = token.strip().strip("$").lower()
    stripped = _TEX_STRIP_RE.sub("", low).strip()
    if not low:
        return None
    # Pass 1: exact symbol/term match (prefer symbol breakdowns over broad hero formula)
    for token_id, terms in anchors:
        if token_id.endswith(":hero"):
            continue
        if low in terms or (stripped and stripped in terms):
            return token_id
    # Pass 2: substring match for multi-char formula terms / Chinese role names
    for token_id, terms in anchors:
        if token_id.endswith(":hero"):
            continue
        for term in terms:
            if len(term) >= 2 and (term in low or (len(low) >= 2 and low in term)):
                return token_id
    # Pass 3: math expression fallback against hero formula
    if "$" in token or "\\" in token or any(ch in token for ch in "=+-*/^_"):
        for token_id, terms in anchors:
            if low in terms or (stripped and stripped in terms):
                return token_id
    return None


def _build_word_timings(
    cues: Sequence[NarrationCue],
    blocks: Sequence[WhiteboardBlock],
) -> list[WordTimingSpan]:
    anchors = _extract_formula_anchors(blocks)
    spans: list[WordTimingSpan] = []

    for cue in cues:
        tokens = _tokenize_karaoke_words(cue.text)
        if not tokens:
            continue
        cue_start = cue.start_ms
        cue_end = max(cue_start + 1, cue.end_ms)
        cue_dur = cue_end - cue_start
        weights = [max(1.0, float(len(tok.strip("$")))) for tok in tokens]
        total_weight = sum(weights)

        acc = 0.0
        prev_end = cue_start
        for idx, (tok, w) in enumerate(zip(tokens, weights)):
            if idx == len(tokens) - 1:
                seg_end = cue_end
            else:
                acc += w
                raw_end = cue_start + int(round((acc / total_weight) * cue_dur))
                seg_end = max(prev_end, min(cue_end, raw_end))
            seg_start = prev_end
            if seg_end < seg_start:
                seg_end = seg_start
            formula_id = _match_formula_token_id(tok, anchors)
            spans.append(
                WordTimingSpan(
                    word=tok,
                    start_ms=seg_start,
                    end_ms=seg_end,
                    formula_token_id=formula_id,
                    block_id=cue.block_id or None,
                    cue_id=cue.cue_id or None,
                )
            )
            prev_end = seg_end
    return spans


def _estimate_block_dimensions(
    block: WhiteboardBlock,
    canvas_width: float,
    canvas_height: float,
) -> tuple[float, float, str]:
    kind = block.kind
    if kind == "concept_heading":
        return min(canvas_width - 48.0, 920.0), 66.0, block.title[:28]
    if kind == "board_markdown":
        line_count = max(2, min(8, len((block.markdown or "").splitlines()) + 1))
        h = min(210.0, max(88.0, 34.0 + line_count * 22.0))
        return min(canvas_width * 0.46, 456.0), h, "markdown"
    if kind == "diagram_svg":
        return min(canvas_width * 0.46, 460.0), min(canvas_height * 0.44, 240.0), block.caption[:24] or "diagram"
    if kind == "kit_lab":
        return min(canvas_width * 0.48, 470.0), min(canvas_height * 0.48, 260.0), block.title[:24] or "kit_lab"
    if kind == "micro_chart":
        return min(canvas_width * 0.46, 460.0), min(canvas_height * 0.44, 236.0), block.title_zh[:24] or "micro_chart"
    if kind == "quick_check_anchor":
        return min(canvas_width - 64.0, 440.0), 76.0, block.prompt[:24] or "quick_check"
    return 360.0, 120.0, kind


def _resolve_frame_layout(
    frame: WhiteboardLessonFrame,
    *,
    frame_overrides: Mapping[str, Mapping[str, float]] | None,
    canvas_width: float,
    canvas_height: float,
) -> tuple[list[LayoutElementBox], ConflictResolutionSummary]:
    margin_x = 24.0
    margin_y = 20.0
    gap_x = 20.0
    gap_y = 14.0

    elements: list[dict[str, Any]] = []
    heading_bottom = margin_y
    left_y = margin_y
    right_y = margin_y
    col_width = max(180.0, (canvas_width - 2 * margin_x - gap_x) / 2.0)

    # First pass: place headings across top, then balance text & visual blocks into two columns
    has_heading = any(b.kind == "concept_heading" for b in frame.blocks)
    if has_heading:
        left_y = margin_y + 78.0
        right_y = margin_y + 78.0

    for block in frame.blocks:
        default_w, default_h, label = _estimate_block_dimensions(block, canvas_width, canvas_height)
        override = frame_overrides.get(block.id) if frame_overrides else None
        if override:
            def _finite_override(keys: tuple[str, ...], fallback: float, min_val: float | None = None) -> float:
                for k in keys:
                    if k in override:
                        raw_v = override.get(k)
                        if isinstance(raw_v, (int, float)) and not isinstance(raw_v, bool) and math.isfinite(raw_v):
                            v = float(raw_v)
                            return max(min_val, v) if min_val is not None else v
                return max(min_val, fallback) if min_val is not None else fallback

            left = _finite_override(("left", "x"), margin_x)
            top = _finite_override(("top", "y"), margin_y)
            width = _finite_override(("width", "w"), default_w, min_val=40.0)
            height = _finite_override(("height", "h"), default_h, min_val=32.0)
        elif block.kind == "concept_heading":
            left = margin_x
            top = heading_bottom
            width = min(default_w, canvas_width - 2 * margin_x)
            height = default_h
            heading_bottom = top + height + gap_y
            left_y = max(left_y, heading_bottom)
            right_y = max(right_y, heading_bottom)
        else:
            width = min(default_w, col_width)
            height = default_h
            prefer_right = block.kind in ("diagram_svg", "kit_lab", "micro_chart")
            if prefer_right and right_y <= left_y + 60.0:
                left = margin_x + col_width + gap_x
                top = right_y
                right_y = top + height + gap_y
            elif left_y <= right_y:
                left = margin_x
                top = left_y
                left_y = top + height + gap_y
            else:
                left = margin_x + col_width + gap_x
                top = right_y
                right_y = top + height + gap_y

        elements.append(
            {
                "id": block.id,
                "type": block.kind,
                "left": round(left, 2),
                "top": round(top, 2),
                "width": round(width, 2),
                "height": round(height, 2),
                "label": label,
            }
        )

    initial_report = detect_whiteboard_conflicts(
        elements,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        overlap_threshold=DEFAULT_OVERLAP_THRESHOLD,
        language="zh",
    )
    resolved_elements = elements
    final_report = initial_report
    auto_rearranged = False

    if initial_report.has_conflicts and elements:
        resolved_elements, final_report = auto_resolve_layout_conflicts(
            elements,
            canvas_width=canvas_width,
            canvas_height=canvas_height,
            overlap_threshold=DEFAULT_OVERLAP_THRESHOLD,
            padding=10.0,
            max_passes=10,
            language="zh",
        )
        auto_rearranged = True

        # If canvas was saturated by oversized blocks, perform a deterministic grid reflow
        if final_report.has_conflicts:
            n = len(resolved_elements)
            aspect = max(0.5, canvas_width / max(1.0, canvas_height))
            cols = max(1, min(n, int(math.ceil(math.sqrt(n * aspect)))))
            rows = max(1, int(math.ceil(n / cols)))
            pad = min(
                12.0,
                max(2.0, canvas_width / max(4.0, (cols + 1) * 8.0)),
                max(2.0, canvas_height / max(4.0, (rows + 1) * 8.0)),
            )
            cell_w = max(8.0, (canvas_width - pad * (cols + 1)) / cols)
            cell_h = max(8.0, (canvas_height - pad * (rows + 1)) / rows)
            grid_elements: list[dict[str, Any]] = []
            for idx, el in enumerate(resolved_elements):
                r = idx // cols
                c = idx % cols
                gw = round(max(8.0, min(float(el["width"]), cell_w)), 2)
                gh = round(max(8.0, min(float(el["height"]), cell_h)), 2)
                grid_elements.append(
                    {
                        **el,
                        "left": round(pad + c * (cell_w + pad), 2),
                        "top": round(pad + r * (cell_h + pad), 2),
                        "width": gw,
                        "height": gh,
                    }
                )
            resolved_elements, final_report = auto_resolve_layout_conflicts(
                grid_elements,
                canvas_width=canvas_width,
                canvas_height=canvas_height,
                overlap_threshold=DEFAULT_OVERLAP_THRESHOLD,
                padding=min(8.0, pad),
                max_passes=6,
                language="zh",
            )

    # Scan embedded SVG blocks read-only via whiteboard_conflicts
    svg_conflict_messages: list[str] = []
    svg_conflict_count = 0
    for block in frame.blocks:
        if isinstance(block, DiagramSvgBlock) and block.svg:
            try:
                svg_report = detect_svg_layout_conflicts(block.svg, language="zh")
            except Exception:  # noqa: BLE001
                svg_report = None
            if svg_report is not None and svg_report.has_conflicts:
                svg_conflict_count += len(svg_report.conflicts)
                svg_conflict_messages.extend(c.message for c in svg_report.conflicts)

    boxes = [
        LayoutElementBox(
            block_id=str(el["id"]),
            kind=str(el["type"]),
            left=float(el["left"]),
            top=float(el["top"]),
            width=float(el["width"]),
            height=float(el["height"]),
            label=str(el.get("label") or ""),
        )
        for el in resolved_elements
    ]
    summary = ConflictResolutionSummary(
        initial_conflict_count=len(initial_report.conflicts),
        resolved_conflict_count=len(final_report.conflicts),
        svg_conflict_count=svg_conflict_count,
        auto_rearranged=auto_rearranged,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        messages=[c.message for c in final_report.conflicts] + svg_conflict_messages,
    )
    return boxes, summary


def _build_camera_keyframes(
    cues: Sequence[NarrationCue],
    layout_boxes: Sequence[LayoutElementBox],
    duration_ms: int,
    canvas_width: float,
    canvas_height: float,
) -> list[CameraKeyframe]:
    box_map = {b.block_id: b for b in layout_boxes}
    keyframes: list[CameraKeyframe] = [
        CameraKeyframe(
            at_ms=0,
            focus_block_id=layout_boxes[0].block_id if layout_boxes else None,
            zoom=1.0,
            tx=0.0,
            ty=0.0,
            easing="ease_out",
        )
    ]

    visited: set[str] = set()
    cx_canvas = canvas_width / 2.0
    cy_canvas = canvas_height / 2.0

    for cue in cues:
        bid = (cue.block_id or "").strip()
        if not bid or bid not in box_map or bid in visited:
            continue
        visited.add(bid)
        box = box_map[bid]
        zoom = 1.14 if box.kind in ("diagram_svg", "micro_chart", "kit_lab") else 1.08
        box_cx = box.left + box.width / 2.0
        box_cy = box.top + box.height / 2.0
        raw_tx = (cx_canvas - box_cx) * 0.45
        raw_ty = (cy_canvas - box_cy) * 0.45
        max_tx = canvas_width * 0.18
        max_ty = canvas_height * 0.18
        tx = round(max(-max_tx, min(max_tx, raw_tx)), 2)
        ty = round(max(-max_ty, min(max_ty, raw_ty)), 2)
        at_ms = max(0, min(duration_ms, cue.start_ms))
        if at_ms == 0 and len(keyframes) == 1:
            keyframes[0] = CameraKeyframe(
                at_ms=0,
                focus_block_id=bid,
                zoom=zoom,
                tx=tx,
                ty=ty,
                easing="ease_out",
            )
        else:
            keyframes.append(
                CameraKeyframe(
                    at_ms=at_ms,
                    focus_block_id=bid,
                    zoom=zoom,
                    tx=tx,
                    ty=ty,
                    easing="ease_in_out",
                )
            )

    if len(keyframes) > 1 and duration_ms > 800:
        pullback_ms = max(keyframes[-1].at_ms + 1, int(round(duration_ms * 0.92)))
        if pullback_ms <= duration_ms:
            keyframes.append(
                CameraKeyframe(
                    at_ms=pullback_ms,
                    focus_block_id=None,
                    zoom=1.0,
                    tx=0.0,
                    ty=0.0,
                    easing="ease_out",
                )
            )

    keyframes.sort(key=lambda kf: kf.at_ms)
    return keyframes


def _parse_float_attr(node: Any, attr: str, default: float = 0.0) -> float:
    raw = node.attrib.get(attr)
    if raw is None:
        return default
    m = _NUM_RE.search(str(raw))
    if not m:
        return default
    try:
        return float(m.group(0))
    except ValueError:
        return default


def _estimate_svg_path_length(node: Any, tag: str) -> float:
    if tag == "line":
        x1 = _parse_float_attr(node, "x1")
        y1 = _parse_float_attr(node, "y1")
        x2 = _parse_float_attr(node, "x2")
        y2 = _parse_float_attr(node, "y2")
        return max(24.0, round(math.hypot(x2 - x1, y2 - y1), 2))
    if tag == "circle":
        r = max(1.0, _parse_float_attr(node, "r", 24.0))
        return max(24.0, round(2.0 * math.pi * r, 2))
    if tag == "ellipse":
        rx = max(1.0, _parse_float_attr(node, "rx", 24.0))
        ry = max(1.0, _parse_float_attr(node, "ry", 16.0))
        # Ramanujan perimeter approximation
        perim = math.pi * (3 * (rx + ry) - math.sqrt(max(1.0, (3 * rx + ry) * (rx + 3 * ry))))
        return max(24.0, round(perim, 2))
    if tag == "rect":
        w = max(1.0, _parse_float_attr(node, "width", 80.0))
        h = max(1.0, _parse_float_attr(node, "height", 50.0))
        return max(24.0, round(2.0 * (w + h), 2))
    if tag in ("polyline", "polygon"):
        nums = [float(m.group(0)) for m in _NUM_RE.finditer(str(node.attrib.get("points") or ""))]
        pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
        if len(pts) >= 2:
            total = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))
            if tag == "polygon":
                total += math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
            return max(24.0, round(total, 2))
        return 220.0
    if tag == "path":
        d = str(node.attrib.get("d") or "")
        nums = [float(m.group(0)) for m in _NUM_RE.finditer(d)]
        if len(nums) >= 4:
            # Estimate polyline chord length from coordinate pairs
            pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            chord = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))
            if chord > 10.0:
                return max(40.0, min(4000.0, round(chord * 1.15, 2)))
        return max(80.0, round(max(1, len(d)) * 6.0, 2))
    return 240.0


def _build_svg_stroke_reveals(
    blocks: Sequence[WhiteboardBlock],
    cues: Sequence[NarrationCue],
    frame_duration_ms: int,
) -> tuple[list[SvgStrokeReveal], list[WhiteboardBlock]]:
    cue_windows: dict[str, tuple[int, int]] = {}
    for cue in cues:
        bid = (cue.block_id or "").strip()
        if not bid:
            continue
        if bid not in cue_windows:
            cue_windows[bid] = (cue.start_ms, cue.end_ms)
        else:
            prev_s, prev_e = cue_windows[bid]
            cue_windows[bid] = (min(prev_s, cue.start_ms), max(prev_e, cue.end_ms))

    reveals: list[SvgStrokeReveal] = []
    updated_blocks: list[WhiteboardBlock] = []
    drawable_tags = {"path", "line", "polyline", "polygon", "circle", "ellipse", "rect"}
    skip_tags = {"defs", "clippath", "mask", "marker", "pattern", "symbol"}

    for block in blocks:
        if not isinstance(block, DiagramSvgBlock) or not (block.svg or "").strip():
            updated_blocks.append(block)
            continue
        try:
            root = ET.fromstring(block.svg.strip())
        except Exception:  # noqa: BLE001 — catches ParseError and DefusedXmlException
            updated_blocks.append(block)
            continue

        shapes: list[tuple[str, float]] = []
        seq = 0
        stamped_any_id = False

        def _walk(node: Any) -> None:
            nonlocal seq, stamped_any_id
            tag = node.tag.split("}", 1)[-1].lower() if isinstance(node.tag, str) else ""
            if tag in skip_tags:
                return
            if tag in drawable_tags:
                # Skip background backdrop rects covering >= 75% of a typical canvas
                if tag == "rect":
                    w = _parse_float_attr(node, "width")
                    h = _parse_float_attr(node, "height")
                    fill = str(node.attrib.get("fill") or "").lower()
                    stroke = str(node.attrib.get("stroke") or "").lower()
                    if w >= 600 and h >= 350 and stroke in ("", "none") and fill not in ("", "none"):
                        return
                seq += 1
                existing_id = str(node.attrib.get("id") or "").strip()
                if existing_id:
                    el_id = existing_id
                else:
                    el_id = f"{block.id}_stroke_{seq}"
                    node.set("id", el_id)
                    stamped_any_id = True
                length_hint = _estimate_svg_path_length(node, tag)
                shapes.append((el_id, length_hint))
            for child in list(node):
                _walk(child)

        _walk(root)
        if stamped_any_id:
            StdET.register_namespace("", "http://www.w3.org/2000/svg")
            StdET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
            updated_svg = StdET.tostring(root, encoding="unicode")
            updated_blocks.append(block.model_copy(update={"svg": updated_svg}))
        else:
            updated_blocks.append(block)

        if not shapes:
            continue

        win_start, win_end = cue_windows.get(block.id, (0, max(frame_duration_ms, 1000)))
        win_dur = max(300, win_end - win_start)
        count = len(shapes)
        # Overlap strokes slightly for natural handwriting cadence
        step_ms = max(60, int(round(win_dur / max(1, count))))
        for idx, (el_id, length_hint) in enumerate(shapes):
            s_ms = min(win_end - 1, win_start + idx * step_ms)
            d_ms = max(180, min(win_end - s_ms, int(round(step_ms * 1.15))))
            reveals.append(
                SvgStrokeReveal(
                    element_id=el_id,
                    start_ms=max(0, s_ms),
                    duration_ms=max(100, d_ms),
                    path_length_hint=length_hint,
                    block_id=block.id,
                    easing="ease_out",
                )
            )
    return reveals, updated_blocks


def _build_kit_param_interpolations(
    frame: WhiteboardLessonFrame,
    deck: WhiteboardLessonDeck,
    frame_duration_ms: int,
) -> list[KitParamInterpolation]:
    kit_blocks: list[KitLabBlock] = [
        b for b in frame.blocks if isinstance(b, KitLabBlock)
    ]
    if not kit_blocks:
        if isinstance(deck.persistent_visual, KitLabBlock):
            kit_blocks.append(deck.persistent_visual)
        elif isinstance(deck.pinned_lab, KitLabBlock):
            kit_blocks.append(deck.pinned_lab)

    interpolations: list[KitParamInterpolation] = []
    safe_dur = max(400, frame_duration_ms)

    for kb in kit_blocks:
        kit_id = kb.scene_id.strip() or kb.template_id.strip() or kb.id
        keyframes = [kf for kf in (kb.step_keyframes or []) if isinstance(kf, dict)]
        if len(keyframes) < 2:
            continue

        # Prefer transition into current frame_index when keyframes carry frame_index
        indexed = [
            kf for kf in keyframes
            if isinstance(kf.get("frame_index"), int) and isinstance(kf.get("values"), dict)
        ]
        pairs: list[tuple[dict[str, Any], dict[str, Any], int, int]] = []
        if indexed:
            indexed.sort(key=lambda item: int(item["frame_index"]))
            curr_idx = next(
                (i for i, item in enumerate(indexed) if int(item["frame_index"]) == frame.frame_index),
                None,
            )
            if curr_idx is not None and curr_idx > 0:
                pairs.append((indexed[curr_idx - 1], indexed[curr_idx], 0, safe_dur))
            elif curr_idx == 0 and len(indexed) >= 2:
                pairs.append((indexed[0], indexed[1], 0, safe_dur))
        if not pairs:
            numeric_kfs = [kf for kf in keyframes if isinstance(kf.get("values"), dict)]
            if len(numeric_kfs) >= 2:
                seg_count = len(numeric_kfs) - 1
                seg_ms = max(200, int(round(safe_dur / seg_count)))
                for i in range(seg_count):
                    st = i * seg_ms
                    en = safe_dur if i == seg_count - 1 else min(safe_dur, (i + 1) * seg_ms)
                    pairs.append((numeric_kfs[i], numeric_kfs[i + 1], st, max(st + 1, en)))

        for kf_a, kf_b, st_ms, en_ms in pairs:
            vals_a = kf_a.get("values") or {}
            vals_b = kf_b.get("values") or {}
            for param_name, raw_a in vals_a.items():
                if param_name not in vals_b:
                    continue
                raw_b = vals_b[param_name]
                if (
                    isinstance(raw_a, (int, float))
                    and isinstance(raw_b, (int, float))
                    and not isinstance(raw_a, bool)
                    and not isinstance(raw_b, bool)
                    and math.isfinite(raw_a)
                    and math.isfinite(raw_b)
                    and float(raw_a) != float(raw_b)
                ):
                    interpolations.append(
                        KitParamInterpolation(
                            kit_id=kit_id,
                            param_name=str(param_name),
                            from_value=float(raw_a),
                            to_value=float(raw_b),
                            start_ms=st_ms,
                            end_ms=en_ms,
                            easing="ease_in_out",
                            block_id=kb.id,
                        )
                    )
    return interpolations


def _coerce_input_to_lesson_deck(
    deck: WhiteboardLessonDeck | MotionSceneDeck | Mapping[str, Any],
) -> WhiteboardLessonDeck:
    if isinstance(deck, WhiteboardLessonDeck):
        return deck
    if isinstance(deck, MotionSceneDeck):
        return WhiteboardLessonDeck(
            schema_version=1,
            deck_id=deck.deck_id,
            familiar_progress=deck.familiar_progress,
            last_frame_id=deck.last_frame_id,
            path_id=deck.path_id,
            kp_id=deck.kp_id,
            topic_id=deck.topic_id,
            subject_id=deck.subject_id,
            source_mode=deck.source_mode,
            total_frames=deck.total_frames,
            estimated_minutes=deck.estimated_minutes,
            persistent_visual=deck.persistent_visual,
            pinned_lab=deck.pinned_lab,
            feynman_intuition_zh=deck.feynman_intuition_zh,
            suggested_questions_zh=list(deck.suggested_questions_zh),
            frames=[
                WhiteboardLessonFrame(
                    frame_id=f.frame_id,
                    frame_index=f.frame_index,
                    lesson_phase=f.lesson_phase,
                    keypoint_zh=f.keypoint_zh,
                    blocks=list(f.blocks),
                    narration=f.narration,
                    quick_check=f.quick_check,
                )
                for f in deck.frames
            ],
        )
    if isinstance(deck, Mapping) and deck.get("schema_version") == 2:
        return _coerce_input_to_lesson_deck(MotionSceneDeck.model_validate(deck))
    return WhiteboardLessonDeck.model_validate(deck)


def compile_motion_scene(
    deck: WhiteboardLessonDeck | MotionSceneDeck | Mapping[str, Any],
    cue_timings: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    *,
    layout_overrides: Mapping[str, Mapping[str, Any]] | None = None,
    canvas_width: float = DEFAULT_CANVAS_WIDTH,
    canvas_height: float = DEFAULT_CANVAS_HEIGHT,
) -> MotionSceneDeck:
    """Compile a ``WhiteboardLessonDeck`` (or re-compile a ``MotionSceneDeck``) into a 2D-deconflicted ``MotionSceneDeck`` (v2).

    Deterministically reconciles word-level karaoke spans, smooth camera push/pull
    keyframes, SVG stroke reveals, SandboxedKitFrame parameter interpolations,
    and automatic 2D layout conflict resolution via ``whiteboard_conflicts.py``.
    """
    if (
        not isinstance(canvas_width, (int, float))
        or isinstance(canvas_width, bool)
        or not math.isfinite(canvas_width)
        or canvas_width <= 0
    ):
        raise ValueError("canvas_width must be a finite positive number")
    if (
        not isinstance(canvas_height, (int, float))
        or isinstance(canvas_height, bool)
        or not math.isfinite(canvas_height)
        or canvas_height <= 0
    ):
        raise ValueError("canvas_height must be a finite positive number")

    validated_deck = _coerce_input_to_lesson_deck(deck)
    normalized_timings = _normalize_cue_timings(cue_timings)

    motion_frames: list[MotionSceneFrame] = []
    total_duration_ms = 0
    total_initial_conflicts = 0
    total_remaining_conflicts = 0
    any_deconflicted = False

    for frame in validated_deck.frames:
        fallback_block_id = frame.blocks[0].id if frame.blocks else f"{frame.frame_id}_root"
        reconciled_narration, cues, frame_dur_ms = _reconcile_frame_narration(
            frame.narration,
            normalized_timings,
            fallback_block_id=fallback_block_id,
            fallback_text=frame.keypoint_zh,
        )

        # Resolve per-frame or flat block layout overrides
        frame_ov: dict[str, Mapping[str, float]] = {}
        if layout_overrides:
            by_frame = layout_overrides.get(frame.frame_id)
            if isinstance(by_frame, Mapping) and not any(
                k in by_frame for k in ("left", "top", "x", "y", "width", "height")
            ):
                for bid, rect in by_frame.items():
                    if isinstance(rect, Mapping):
                        frame_ov[str(bid)] = rect
            else:
                for b in frame.blocks:
                    rect = layout_overrides.get(b.id)
                    if isinstance(rect, Mapping):
                        frame_ov[b.id] = rect

        layout_boxes, conflict_summary = _resolve_frame_layout(
            frame,
            frame_overrides=frame_ov or None,
            canvas_width=canvas_width,
            canvas_height=canvas_height,
        )
        word_timings = _build_word_timings(cues, frame.blocks)
        camera_keyframes = _build_camera_keyframes(
            cues,
            layout_boxes,
            frame_dur_ms,
            canvas_width,
            canvas_height,
        )
        svg_reveals, stamped_blocks = _build_svg_stroke_reveals(frame.blocks, cues, frame_dur_ms)
        kit_interps = _build_kit_param_interpolations(frame, validated_deck, frame_dur_ms)

        total_duration_ms += frame_dur_ms
        total_initial_conflicts += conflict_summary.initial_conflict_count
        total_remaining_conflicts += (
            conflict_summary.resolved_conflict_count + conflict_summary.svg_conflict_count
        )
        if conflict_summary.auto_rearranged:
            any_deconflicted = True

        motion_frames.append(
            MotionSceneFrame(
                frame_id=frame.frame_id,
                frame_index=frame.frame_index,
                lesson_phase=frame.lesson_phase,
                keypoint_zh=frame.keypoint_zh,
                blocks=stamped_blocks,
                narration=reconciled_narration,
                quick_check=frame.quick_check,
                duration_ms=frame_dur_ms,
                layout_boxes=layout_boxes,
                word_timings=word_timings,
                camera_keyframes=camera_keyframes,
                svg_stroke_reveals=svg_reveals,
                kit_param_interpolations=kit_interps,
                conflict_report=conflict_summary,
            )
        )

    return MotionSceneDeck(
        schema_version=2,
        base_schema_version=1,
        deck_id=validated_deck.deck_id,
        familiar_progress=validated_deck.familiar_progress,
        last_frame_id=validated_deck.last_frame_id,
        path_id=validated_deck.path_id,
        kp_id=validated_deck.kp_id,
        topic_id=validated_deck.topic_id,
        subject_id=validated_deck.subject_id,
        source_mode=validated_deck.source_mode,
        total_frames=max(1, len(motion_frames), validated_deck.total_frames),
        estimated_minutes=validated_deck.estimated_minutes,
        persistent_visual=validated_deck.persistent_visual,
        pinned_lab=validated_deck.pinned_lab,
        feynman_intuition_zh=validated_deck.feynman_intuition_zh,
        suggested_questions_zh=list(validated_deck.suggested_questions_zh),
        frames=motion_frames,
        total_duration_ms=total_duration_ms,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        total_initial_conflicts=total_initial_conflicts,
        total_remaining_conflicts=total_remaining_conflicts,
        auto_deconflicted=any_deconflicted,
    )


__all__ = [
    "CameraKeyframe",
    "ConflictResolutionSummary",
    "KitEasingLiteral",
    "KitParamInterpolation",
    "LayoutElementBox",
    "MotionEasingLiteral",
    "MotionSceneDeck",
    "MotionSceneFrame",
    "StrictMotionModel",
    "StrokeEasingLiteral",
    "SvgStrokeReveal",
    "WordTimingSpan",
    "compile_motion_scene",
]
