"""OpenMAIC 5-dimension Whiteboard Quality Rubric Evaluator.

Pure offline deterministic baseline + optional async VLM Critic hook.

Layering contract:
- Pure headless learning module: MUST NOT import ``deeptutor.api``, ``fastapi``, or ``electron``.
- Directly reuses read-only ``deeptutor.learning.whiteboard_conflicts`` for 2D zero-conflict scoring.
- Student/teacher-facing titles, grades, findings, and actionable suggestions are strictly
  human-readable Chinese with zero raw English enum leakage.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import logging
import math
import re
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.learning.motion_scene_dsl import (
    LayoutElementBox,
    MotionSceneDeck,
    MotionSceneFrame,
    _estimate_block_dimensions,
)
from deeptutor.learning.whiteboard_compiler import (
    BoardMarkdownBlock,
    DiagramSvgBlock,
    FormulaAnatomyCardSpec,
    KitLabBlock,
    MicroChartBlock,
    WhiteboardLessonDeck,
    WhiteboardLessonFrame,
)
from deeptutor.learning.whiteboard_conflicts import (
    DEFAULT_CANVAS_HEIGHT,
    DEFAULT_CANVAS_WIDTH,
    DEFAULT_OVERLAP_THRESHOLD,
    LayoutConflict,
    detect_svg_layout_conflicts,
    detect_whiteboard_conflicts,
)

logger = logging.getLogger(__name__)

RubricDimensionKey = Literal[
    "spatial_breathing",
    "formula_clarity",
    "zero_conflict_2d",
    "pedagogical_pacing",
    "visual_anchor_coverage",
]

_DIMENSION_META: dict[RubricDimensionKey, tuple[str, float]] = {
    "spatial_breathing": ("空间呼吸感", 0.20),
    "formula_clarity": ("符号与公式清晰度", 0.20),
    "zero_conflict_2d": ("二维零冲突得分", 0.25),
    "pedagogical_pacing": ("教学分步梯度", 0.20),
    "visual_anchor_coverage": ("可视化锚点覆盖", 0.15),
}

_PHASE_ORDER: dict[str, int] = {
    "p1_hook": 0,
    "p2_build": 1,
    "p3_l0_demo": 2,
}

_RAW_TEX_CMD_RE = re.compile(
    r"\\(?:frac|sqrt|sum|int|lim|prod|alpha|beta|gamma|delta|theta|lambda|sigma|omega|xi|vec|cdot|times|leq|geq|neq|approx|infty)\b"
)
_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```|`[^`\n]+`")
_ENV_TOKEN_RE = re.compile(r"\\(begin|end)\{([A-Za-z*]+)\}")

_RAW_ENUM_REPLACEMENTS_ZH: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bOUT OF CANVAS\b", re.IGNORECASE), "超出画布边界"),
    (re.compile(r"\bLINE CROSSES\b", re.IGNORECASE), "连线穿字"),
    (re.compile(r"\bOVERLAP\b", re.IGNORECASE), "元素重叠"),
    (re.compile(r"\bp1_hook\b"), "直觉引入幕"),
    (re.compile(r"\bp2_build\b"), "核心推导幕"),
    (re.compile(r"\bp3_l0_demo\b"), "示范巩固幕"),
    (re.compile(r"\bboard_markdown\b"), "板书正文卡"),
    (re.compile(r"\bdiagram_svg\b"), "矢量图解"),
    (re.compile(r"\bmicro_chart\b"), "公式与微图卡"),
    (re.compile(r"\bkit_lab\b"), "交互实验"),
    (re.compile(r"\bconcept_heading\b"), "概念标题"),
    (re.compile(r"\bquick_check_anchor\b"), "随堂快检"),
    (re.compile(r"\bspatial_breathing\b"), "空间呼吸感"),
    (re.compile(r"\bformula_clarity\b"), "符号与公式清晰度"),
    (re.compile(r"\bzero_conflict_2d\b"), "二维零冲突得分"),
    (re.compile(r"\bpedagogical_pacing\b"), "教学分步梯度"),
    (re.compile(r"\bvisual_anchor_coverage\b"), "可视化锚点覆盖"),
)


def _sanitize_zh_feedback(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    for pattern, zh in _RAW_ENUM_REPLACEMENTS_ZH:
        text = pattern.sub(zh, text)
    return text


class StrictRubricModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, allow_inf_nan=False)


class RubricDimensionScore(StrictRubricModel):
    """Score and actionable Chinese feedback for one OpenMAIC rubric dimension."""

    dimension_key: RubricDimensionKey
    title_zh: str
    score: float = Field(..., ge=0.0, le=100.0)
    weight: float = Field(..., gt=0.0, le=1.0)
    grade_zh: str
    findings_zh: list[str] = Field(default_factory=list)
    suggestions_zh: list[str] = Field(default_factory=list)


class VlmCriticAdjustment(StrictRubricModel):
    """Optional bounded score adjustment returned by an async VLM Critic hook."""

    dimension_deltas: dict[RubricDimensionKey, float] = Field(default_factory=dict)
    notes_zh: list[str] = Field(default_factory=list)
    suggestions_zh: list[str] = Field(default_factory=list)


class BoardRubricReport(StrictRubricModel):
    """Structured OpenMAIC 5-dimension whiteboard quality evaluation report."""

    total_score: float = Field(..., ge=0.0, le=100.0)
    grade_zh: str
    passed: bool
    dimensions: list[RubricDimensionScore] = Field(..., min_length=5, max_length=5)
    actionable_suggestions_zh: list[str] = Field(default_factory=list)
    conflict_count: int = Field(default=0, ge=0)
    frame_count: int = Field(default=0, ge=0)
    vlm_critic_used: bool = False
    vlm_critic_notes_zh: list[str] = Field(default_factory=list)


@runtime_checkable
class VlmBoardCritic(Protocol):
    """Async VLM Critic hook protocol for optional multimodal rubric refinement."""

    async def critique(
        self,
        target: MotionSceneDeck | WhiteboardLessonDeck,
        baseline: BoardRubricReport,
    ) -> VlmCriticAdjustment | Mapping[str, Any] | None: ...


def _clamp_score(val: float) -> float:
    return round(max(0.0, min(100.0, float(val))), 1)


def _score_to_grade_zh(score: float) -> str:
    if score >= 90.0:
        return "优秀"
    if score >= 75.0:
        return "良好"
    if score >= 60.0:
        return "待优化"
    return "需返工"


def _coerce_deck(
    deck_or_scene: MotionSceneDeck | WhiteboardLessonDeck | Mapping[str, Any],
) -> MotionSceneDeck | WhiteboardLessonDeck:
    if isinstance(deck_or_scene, (MotionSceneDeck, WhiteboardLessonDeck)):
        return deck_or_scene
    if isinstance(deck_or_scene, Mapping):
        if deck_or_scene.get("schema_version") == 2 or (
            isinstance(deck_or_scene.get("frames"), list)
            and any(
                isinstance(f, Mapping)
                and any(
                    k in f
                    for k in ("layout_boxes", "word_timings", "camera_keyframes", "svg_stroke_reveals")
                )
                for f in deck_or_scene.get("frames", [])
            )
        ):
            return MotionSceneDeck.model_validate(deck_or_scene)
        return WhiteboardLessonDeck.model_validate(deck_or_scene)
    raise TypeError("Expected MotionSceneDeck, WhiteboardLessonDeck, or mapping")


def _boxes_to_conflict_elements(boxes: Sequence[LayoutElementBox]) -> list[dict[str, Any]]:
    return [
        {
            "id": box.block_id,
            "type": box.kind,
            "left": box.left,
            "top": box.top,
            "width": box.width,
            "height": box.height,
            "label": box.label or box.block_id,
        }
        for box in boxes
    ]


def _default_frame_elements(
    frame: WhiteboardLessonFrame | MotionSceneFrame,
    canvas_width: float,
    canvas_height: float,
) -> list[dict[str, Any]]:
    if isinstance(frame, MotionSceneFrame) and frame.layout_boxes:
        return _boxes_to_conflict_elements(frame.layout_boxes)

    margin_x = 24.0
    margin_y = 20.0
    gap_x = 20.0
    gap_y = 14.0
    col_w = max(180.0, (canvas_width - 2 * margin_x - gap_x) / 2.0)
    left_y = margin_y + (78.0 if any(b.kind == "concept_heading" for b in frame.blocks) else 0.0)
    right_y = left_y
    heading_y = margin_y
    out: list[dict[str, Any]] = []

    for block in frame.blocks:
        w, h, lbl = _estimate_block_dimensions(block, canvas_width, canvas_height)
        if block.kind == "concept_heading":
            el_x, el_y, el_w, el_h = margin_x, heading_y, min(w, canvas_width - 2 * margin_x), h
            heading_y = el_y + el_h + gap_y
            left_y = max(left_y, heading_y)
            right_y = max(right_y, heading_y)
        elif block.kind in ("diagram_svg", "kit_lab", "micro_chart") and right_y <= left_y + 60.0:
            el_x, el_y, el_w, el_h = margin_x + col_w + gap_x, right_y, min(w, col_w), h
            right_y = el_y + el_h + gap_y
        elif left_y <= right_y:
            el_x, el_y, el_w, el_h = margin_x, left_y, min(w, col_w), h
            left_y = el_y + el_h + gap_y
        else:
            el_x, el_y, el_w, el_h = margin_x + col_w + gap_x, right_y, min(w, col_w), h
            right_y = el_y + el_h + gap_y

        out.append(
            {
                "id": block.id,
                "type": block.kind,
                "left": round(el_x, 2),
                "top": round(el_y, 2),
                "width": round(el_w, 2),
                "height": round(el_h, 2),
                "label": lbl,
            }
        )
    return out


def _evaluate_spatial_breathing(
    frames: Sequence[WhiteboardLessonFrame | MotionSceneFrame],
    elements_by_frame: dict[str, list[dict[str, Any]]],
    canvas_width: float,
    canvas_height: float,
) -> RubricDimensionScore:
    title, weight = _DIMENSION_META["spatial_breathing"]
    if not frames:
        return RubricDimensionScore(
            dimension_key="spatial_breathing",
            title_zh=title,
            score=0.0,
            weight=weight,
            grade_zh=_score_to_grade_zh(0.0),
            findings_zh=["当前板书不包含任何画幕，无法评估空间留白与排布密度。"],
            suggestions_zh=["至少补充 3 幕结构清晰的板书内容，并控制每幕元素数量在 2 至 5 个之间。"],
        )

    canvas_area = max(1.0, canvas_width * canvas_height)
    frame_scores: list[float] = []
    findings: list[str] = []
    suggestions: list[str] = []

    for idx, frame in enumerate(frames, start=1):
        els = elements_by_frame.get(frame.frame_id, [])
        occupied = 0.0
        for el in els:
            w = float(el.get("width", el.get("w", 0.0)) or 0.0)
            h = float(el.get("height", el.get("h", 0.0)) or 0.0)
            if w > 0 and h > 0:
                occupied += w * h
        coverage = occupied / canvas_area
        whitespace_ratio = max(0.0, 1.0 - min(1.5, coverage))

        score = 100.0
        block_count = len(frame.blocks)
        char_count = sum(
            len(b.markdown or "")
            for b in frame.blocks
            if isinstance(b, BoardMarkdownBlock)
        )

        # Ideal whitespace ratio: 0.25 .. 0.72 (coverage 0.28 .. 0.75)
        if coverage > 0.90:
            score -= min(45.0, (coverage - 0.90) * 120.0 + 20.0)
            findings.append(f"第 {idx} 幕画布占满率偏高（约 {round(coverage * 100)}%），留白呼吸空间不足。")
            suggestions.append(f"建议精简第 {idx} 幕卡片数量或拆分为两幕，保持至少 25% 以上的暖纸留白。")
        elif coverage > 0.78:
            score -= (coverage - 0.78) * 100.0
            suggestions.append(f"第 {idx} 幕内容略显紧凑，可适当收起辅助推导区以提升视觉呼吸感。")
        elif coverage < 0.08:
            score -= 22.0
            findings.append(f"第 {idx} 幕元素过于稀疏（占比不足 8%），信息承载偏薄。")
            suggestions.append(f"为第 {idx} 幕补充核心公式卡或配套图解，避免画布大面积空置。")

        if block_count > 6:
            score -= min(30.0, (block_count - 6) * 8.0)
            findings.append(f"第 {idx} 幕单幕堆叠了 {block_count} 个板书模块，认知负荷偏高。")
            suggestions.append(f"将第 {idx} 幕拆分为递进分镜，每幕控制在 2 至 5 个核心模块内。")
        elif block_count == 0:
            score -= 55.0
            findings.append(f"第 {idx} 幕为空白画幕。")

        if char_count > 480:
            score -= min(25.0, (char_count - 480) / 25.0)
            suggestions.append(f"第 {idx} 幕文字量较大（{char_count} 字），建议提炼为要点短句并折叠次要推导。")

        frame_scores.append(_clamp_score(score))

    avg_score = _clamp_score(sum(frame_scores) / len(frame_scores))
    if not findings:
        findings.append("各幕留白比例与模块密度均衡，具备良好的手账阅读呼吸感。")
    return RubricDimensionScore(
        dimension_key="spatial_breathing",
        title_zh=title,
        score=avg_score,
        weight=weight,
        grade_zh=_score_to_grade_zh(avg_score),
        findings_zh=findings[:4],
        suggestions_zh=_dedup_keep_order(suggestions)[:3],
    )


def _count_unmatched_latex_envs(expr: str) -> int:
    stack: list[str] = []
    errors = 0
    for m in _ENV_TOKEN_RE.finditer(expr):
        kind, env_name = m.group(1), m.group(2)
        if kind == "begin":
            stack.append(env_name)
        elif stack and stack[-1] == env_name:
            stack.pop()
        else:
            errors += 1
    return errors + len(stack)


def _is_escaped(text: str, pos: int) -> bool:
    """Return True iff the character at ``pos`` is preceded by an odd number of backslashes."""
    backslashes = 0
    idx = pos - 1
    while idx >= 0 and text[idx] == "\\":
        backslashes += 1
        idx -= 1
    return (backslashes % 2) == 1


def _has_explicit_math_delim(text: str) -> bool:
    """Return True iff ``text`` contains any unescaped ``$``, ``\\(``, ``\\)``, ``\\[``, or ``\\]``."""
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch == "$" and not _is_escaped(text, i):
            return True
        if ch == "\\" and i + 1 < n and text[i + 1] in ("(", ")", "[", "]") and not _is_escaped(text, i):
            return True
        i += 1
    return False


def _extract_paired_delim(
    text: str,
    open_tok: str,
    close_tok: str,
) -> tuple[str, list[str], int]:
    """Scan ``open_tok`` / ``close_tok`` in strict left-to-right order, respecting backslash parity.

    Returns ``(masked_text, extracted_segments, unclosed_or_stray_count)``.
    """
    segments: list[str] = []
    out_parts: list[str] = []
    unclosed = 0
    n = len(text)
    o_len = len(open_tok)
    c_len = len(close_tok)
    i = 0
    last_copy = 0
    open_pos: int | None = None

    while i < n:
        if open_tok == close_tok:
            if text.startswith(open_tok, i) and not _is_escaped(text, i):
                if open_pos is None:
                    out_parts.append(text[last_copy:i])
                    open_pos = i + o_len
                else:
                    segments.append(text[open_pos:i])
                    out_parts.append(" @@MATH@@ ")
                    last_copy = i + c_len
                    open_pos = None
                i += o_len
                continue
        else:
            if text.startswith(open_tok, i) and not _is_escaped(text, i):
                if open_pos is None:
                    out_parts.append(text[last_copy:i])
                    open_pos = i + o_len
                else:
                    # Nested/unclosed open delimiter
                    unclosed += 1
                i += o_len
                continue
            if text.startswith(close_tok, i) and not _is_escaped(text, i):
                if open_pos is not None:
                    segments.append(text[open_pos:i])
                    out_parts.append(" @@MATH@@ ")
                    last_copy = i + c_len
                    open_pos = None
                else:
                    # Stray/reversed closing delimiter without matching open
                    unclosed += 1
                i += c_len
                continue
        i += 1

    if open_pos is not None:
        unclosed += 1
        out_parts.append(text[open_pos - o_len :])
    else:
        out_parts.append(text[last_copy:])

    return "".join(out_parts), segments, unclosed


def _extract_inline_single_dollar(text: str) -> tuple[str, list[str], int]:
    """Scan single ``$...$`` segments per line, ignoring escaped ``\\$`` and ``$$``."""
    segments: list[str] = []
    masked_lines: list[str] = []
    unclosed = 0

    for line in text.splitlines():
        n = len(line)
        i = 0
        last_copy = 0
        open_pos: int | None = None
        parts: list[str] = []
        while i < n:
            if (
                line[i] == "$"
                and not _is_escaped(line, i)
                and not (i + 1 < n and line[i + 1] == "$")
                and not (i > 0 and line[i - 1] == "$" and not _is_escaped(line, i - 1))
            ):
                if open_pos is None:
                    parts.append(line[last_copy:i])
                    open_pos = i + 1
                else:
                    segments.append(line[open_pos:i])
                    parts.append(" @@MATH@@ ")
                    last_copy = i + 1
                    open_pos = None
                i += 1
                continue
            i += 1

        if open_pos is not None:
            unclosed += 1
            parts.append(line[open_pos - 1 :])
        else:
            parts.append(line[last_copy:])
        masked_lines.append("".join(parts))

    return "\n".join(masked_lines), segments, unclosed


def _check_latex_hygiene(text: str) -> tuple[int, int, int, int]:
    """Return ``(unclosed_delim_count, unbalanced_brace_count, raw_tex_count, dense_stack_count)``."""
    stripped = _CODE_FENCE_RE.sub(" ", text or "")
    unclosed_delims = 0
    unbalanced_braces = 0
    raw_tex = 0
    dense_stack = 0
    math_segments: list[str] = []

    # 1) Display $$ ... $$
    after_display, segs_display, u_display = _extract_paired_delim(stripped, "$$", "$$")
    unclosed_delims += u_display
    math_segments.extend(segs_display)

    # 2) Display \[ ... \] (strict order-aware, respects backslash parity e.g. \\[6pt] vs \\\] )
    after_bracket, segs_bracket, u_bracket = _extract_paired_delim(after_display, r"\[", r"\]")
    unclosed_delims += u_bracket
    math_segments.extend(segs_bracket)

    # 3) Inline \( ... \) (strict order-aware)
    after_paren, segs_paren, u_paren = _extract_paired_delim(after_bracket, r"\(", r"\)")
    unclosed_delims += u_paren
    math_segments.extend(segs_paren)

    # 4) Inline single $ ... $ per line
    outside_math, segs_inline, u_inline = _extract_inline_single_dollar(after_paren)
    unclosed_delims += u_inline
    math_segments.extend(segs_inline)

    # Check balanced braces, \left/\right, and \begin/\end inside all matched math segments
    for expr in math_segments:
        depth = 0
        i = 0
        while i < len(expr):
            if expr[i] == "\\":
                i += 2
                continue
            if expr[i] == "{":
                depth += 1
            elif expr[i] == "}":
                depth -= 1
                if depth < 0:
                    unbalanced_braces += 1
                    depth = 0
            i += 1
        if depth != 0:
            unbalanced_braces += 1
        lefts = len(re.findall(r"\\left\b", expr))
        rights = len(re.findall(r"\\right\b", expr))
        if lefts != rights:
            unbalanced_braces += 1
        unbalanced_braces += _count_unmatched_latex_envs(expr)
        if len(expr.strip()) > 130:
            dense_stack += 1

    # Check unwrapped raw LaTeX commands outside all math delimiters
    raw_tex = len(_RAW_TEX_CMD_RE.findall(outside_math))
    unbalanced_braces += _count_unmatched_latex_envs(outside_math)

    # Check consecutive display math lines without prose separation
    consecutive_math_lines = 0
    for line in stripped.splitlines():
        s = line.strip()
        if s.startswith("$$") or s.startswith(r"\[") or (s.startswith("$") and s.endswith("$") and len(s) > 4):
            consecutive_math_lines += 1
            if consecutive_math_lines >= 4:
                dense_stack += 1
        elif s:
            consecutive_math_lines = 0

    return unclosed_delims, unbalanced_braces, raw_tex, dense_stack


def _check_formula_anatomy_latex(raw_latex: str, *, check_dense: bool) -> tuple[int, int, int]:
    """Check a FormulaAnatomyCardSpec LaTeX field for unclosed delimiters, unbalanced braces/envs, and density."""
    cleaned = raw_latex.strip()
    if not cleaned:
        return 0, 0, 0
    if _has_explicit_math_delim(cleaned):
        u, b, _, d = _check_latex_hygiene(cleaned)
        return u, b, (d if check_dense else 0)
    # Wrap bare LaTeX in display math delimiters so multi-line environments
    # (e.g. \begin{cases}...\n...\end{cases} or \begin{aligned}...\end{aligned}) are audited in full.
    u, b, _, d = _check_latex_hygiene(f"$$\n{cleaned}\n$$")
    return u, b, (d if check_dense else 0)


def _evaluate_formula_clarity(
    frames: Sequence[WhiteboardLessonFrame | MotionSceneFrame],
) -> RubricDimensionScore:
    title, weight = _DIMENSION_META["formula_clarity"]
    if not frames:
        return RubricDimensionScore(
            dimension_key="formula_clarity",
            title_zh=title,
            score=0.0,
            weight=weight,
            grade_zh=_score_to_grade_zh(0.0),
            findings_zh=["缺少板书内容，无法检验符号与公式规范性。"],
            suggestions_zh=["补充规范闭合的数学公式及符号说明。"],
        )

    total_unclosed = 0
    total_unbalanced = 0
    total_raw_tex = 0
    total_dense = 0
    findings: list[str] = []
    suggestions: list[str] = []

    for idx, frame in enumerate(frames, start=1):
        frame_unclosed = 0
        frame_unbalanced = 0
        frame_raw = 0
        frame_dense = 0

        for block in frame.blocks:
            if isinstance(block, BoardMarkdownBlock):
                u, b, r, d = _check_latex_hygiene(block.markdown or "")
                frame_unclosed += u
                frame_unbalanced += b
                frame_raw += r
                frame_dense += d
            elif isinstance(block, MicroChartBlock) and isinstance(
                block.normalized_spec, FormulaAnatomyCardSpec
            ):
                spec = block.normalized_spec
                if spec.hero_formula_latex:
                    u, b, d = _check_formula_anatomy_latex(
                        spec.hero_formula_latex, check_dense=True
                    )
                    frame_unclosed += u
                    frame_unbalanced += b
                    frame_dense += d
                for sym in spec.symbol_breakdowns:
                    if sym.symbol_latex:
                        u, b, _ = _check_formula_anatomy_latex(
                            sym.symbol_latex, check_dense=False
                        )
                        frame_unclosed += u
                        frame_unbalanced += b

        total_unclosed += frame_unclosed
        total_unbalanced += frame_unbalanced
        total_raw_tex += frame_raw
        total_dense += frame_dense

        if frame_unclosed > 0:
            findings.append(f"第 {idx} 幕存在 {frame_unclosed} 处未闭合的数学公式分隔符。")
            suggestions.append(f"修复第 {idx} 幕未成对闭合的行内或独立公式分隔符，防止公式渲染错位。")
        if frame_unbalanced > 0:
            findings.append(f"第 {idx} 幕存在 {frame_unbalanced} 处花括号或左右定界符不匹配。")
            suggestions.append(f"核对第 {idx} 幕公式中的花括号与左右括号成对闭合情况。")
        if frame_raw > 0:
            findings.append(f"第 {idx} 幕检测到 {frame_raw} 处裸露未包裹的公式命令。")
            suggestions.append(f"将第 {idx} 幕正文中的裸公式命令放入标准数学公式定界符中。")
        if frame_dense > 0:
            findings.append(f"第 {idx} 幕公式连续堆叠或单行过长，易造成阅读拥挤。")
            suggestions.append(f"将第 {idx} 幕长公式拆分步骤，在连续公式间穿插简短中文推导意图。")

    penalty = (
        total_unclosed * 26.0
        + total_unbalanced * 20.0
        + total_raw_tex * 14.0
        + total_dense * 10.0
    )
    score = _clamp_score(100.0 - penalty)
    if not findings:
        findings.append("全册公式定界符闭合完整、花括号配对准确且排版层次清晰。")
    return RubricDimensionScore(
        dimension_key="formula_clarity",
        title_zh=title,
        score=score,
        weight=weight,
        grade_zh=_score_to_grade_zh(score),
        findings_zh=findings[:4],
        suggestions_zh=_dedup_keep_order(suggestions)[:3],
    )


def _localize_conflict_zh(frame_index: int, conflict: LayoutConflict, *, is_svg: bool = False) -> tuple[str, str]:
    scope = "矢量图解" if is_svg else "画布卡片"
    if conflict.kind == "overlap":
        pct = round((conflict.overlap_ratio or 0.0) * 100)
        finding = (
            f"第 {frame_index} 幕{scope}存在元素重叠（重叠比例约 {pct}%）。"
            if pct > 0
            else f"第 {frame_index} 幕{scope}存在元素相互遮挡重叠。"
        )
        suggestion = f"重新排布第 {frame_index} 幕重叠的{scope}坐标或启用自动解冲突排版。"
        return finding, suggestion
    if conflict.kind == "line_crosses":
        finding = f"第 {frame_index} 幕{scope}出现连线或箭头横穿文字/卡片区域。"
        suggestion = f"调整第 {frame_index} 幕箭头起止点或挪开被遮挡标签，避免线条压字。"
        return finding, suggestion
    finding = f"第 {frame_index} 幕{scope}存在元素超出可视画布边界被裁切。"
    suggestion = f"将第 {frame_index} 幕越界元素缩回安全画布范围内并保留边距。"
    return finding, suggestion


def _evaluate_zero_conflict_2d(
    frames: Sequence[WhiteboardLessonFrame | MotionSceneFrame],
    elements_by_frame: dict[str, list[dict[str, Any]]],
    canvas_width: float,
    canvas_height: float,
) -> tuple[RubricDimensionScore, int]:
    title, weight = _DIMENSION_META["zero_conflict_2d"]
    if not frames:
        return (
            RubricDimensionScore(
                dimension_key="zero_conflict_2d",
                title_zh=title,
                score=0.0,
                weight=weight,
                grade_zh=_score_to_grade_zh(0.0),
                findings_zh=["缺少画幕，无法执行二维几何冲突检测。"],
                suggestions_zh=["补充板书画幕后再执行二维零冲突质检。"],
            ),
            0,
        )

    total_conflicts = 0
    penalty = 0.0
    findings: list[str] = []
    suggestions: list[str] = []

    for idx, frame in enumerate(frames, start=1):
        els = elements_by_frame.get(frame.frame_id, [])
        board_report = detect_whiteboard_conflicts(
            els,
            canvas_width=canvas_width,
            canvas_height=canvas_height,
            overlap_threshold=DEFAULT_OVERLAP_THRESHOLD,
            language="zh",
        )
        for c in board_report.conflicts:
            total_conflicts += 1
            if c.kind == "overlap":
                penalty += 28.0
            elif c.kind == "out_of_canvas":
                penalty += 22.0
            else:
                penalty += 20.0
            f_zh, s_zh = _localize_conflict_zh(idx, c, is_svg=False)
            findings.append(f_zh)
            suggestions.append(s_zh)

        for block in frame.blocks:
            if isinstance(block, DiagramSvgBlock) and (block.svg or "").strip():
                try:
                    svg_report = detect_svg_layout_conflicts(block.svg, language="zh")
                except Exception:  # noqa: BLE001
                    svg_report = None
                for c in (svg_report.conflicts if svg_report is not None else ()):
                    total_conflicts += 1
                    if c.kind == "overlap":
                        penalty += 24.0
                    elif c.kind == "out_of_canvas":
                        penalty += 18.0
                    else:
                        penalty += 16.0
                    f_zh, s_zh = _localize_conflict_zh(idx, c, is_svg=True)
                    findings.append(f_zh)
                    suggestions.append(s_zh)

    score = _clamp_score(100.0 - penalty)
    if total_conflicts == 0:
        findings.append("全册二维卡片坐标与矢量图解零重叠、零越界、零压字。")
    return (
        RubricDimensionScore(
            dimension_key="zero_conflict_2d",
            title_zh=title,
            score=score,
            weight=weight,
            grade_zh=_score_to_grade_zh(score),
            findings_zh=_dedup_keep_order(findings)[:4],
            suggestions_zh=_dedup_keep_order(suggestions)[:3],
        ),
        total_conflicts,
    )


def _evaluate_pedagogical_pacing(
    deck: MotionSceneDeck | WhiteboardLessonDeck,
) -> RubricDimensionScore:
    title, weight = _DIMENSION_META["pedagogical_pacing"]
    frames = deck.frames
    if not frames:
        return RubricDimensionScore(
            dimension_key="pedagogical_pacing",
            title_zh=title,
            score=0.0,
            weight=weight,
            grade_zh=_score_to_grade_zh(0.0),
            findings_zh=["尚未规划教学分幕，无法评估由浅入深的讲解梯度。"],
            suggestions_zh=["按“直觉引入 → 核心推导 → 巩固演示”设计至少 3 幕渐进式板书。"],
        )

    score = 100.0
    findings: list[str] = []
    suggestions: list[str] = []

    if len(frames) < 2:
        score -= 35.0
        findings.append("整节板书仅有单幕内容，缺少循序渐进的分步铺垫。")
        suggestions.append("将完整讲解拆分为“直觉引入、分步推导、例题检验”至少 3 幕递进结构。")
    elif len(frames) == 2:
        score -= 10.0
        suggestions.append("可补充一幕收束检验或变式应用，让教学闭环更完整。")

    # Phase progression check (monotonic hook -> build -> demo)
    phase_ranks = [_PHASE_ORDER.get(f.lesson_phase, 1) for f in frames]
    distinct_phases = len(set(phase_ranks))
    inversions = sum(1 for i in range(len(phase_ranks) - 1) if phase_ranks[i + 1] < phase_ranks[i])
    if inversions > 0:
        score -= min(24.0, inversions * 12.0)
        findings.append("幕间教学阶段顺序出现回跳，过渡不够自然。")
        suggestions.append("调整画幕顺序，遵循“直觉引入 → 建构推导 → 示范应用”的递进梯度。")
    if len(frames) >= 3 and distinct_phases < 2:
        score -= 15.0
        suggestions.append("区分引入、推导与演示不同教学阶段，避免多幕停留于同一讲解层级。")

    # Keypoint & narration completeness
    keypoints = [str(f.keypoint_zh or "").strip() for f in frames]
    empty_kp = sum(1 for kp in keypoints if not kp)
    if empty_kp > 0:
        score -= min(20.0, empty_kp * 10.0)
        findings.append(f"有 {empty_kp} 幕缺少核心要点概括。")
        suggestions.append("为每一幕补充简明中文核心要点，方便学生把握当前步骤目标。")
    elif len(frames) >= 2 and len(set(keypoints)) < len(keypoints):
        score -= 10.0
        suggestions.append("避免多幕复用完全相同的核心要点标题，突出每一步新增的推导推进。")

    weak_narration = sum(
        1
        for f in frames
        if len(str(f.narration.spoken_narration_zh or "").strip()) < 6
    )
    if weak_narration > 0:
        score -= min(20.0, weak_narration * 8.0)
        suggestions.append("为缺少讲稿的画幕补充口语化分段解说，匹配视觉板书节拍。")

    has_check_or_pitfall = any(
        f.quick_check is not None
        or any(isinstance(b, BoardMarkdownBlock) and b.tone == "pitfall" for b in f.blocks)
        for f in frames
    )
    if not has_check_or_pitfall and len(frames) >= 2:
        score -= 8.0
        suggestions.append("建议在关键推导后加入一处避坑提示或随堂自测锚点，强化主动回忆。")

    final_score = _clamp_score(score)
    if not findings:
        findings.append("幕间按照由浅入深的教学梯度层层递进，要点与讲稿衔接自然。")
    return RubricDimensionScore(
        dimension_key="pedagogical_pacing",
        title_zh=title,
        score=final_score,
        weight=weight,
        grade_zh=_score_to_grade_zh(final_score),
        findings_zh=findings[:4],
        suggestions_zh=_dedup_keep_order(suggestions)[:3],
    )


def _evaluate_visual_anchor_coverage(
    deck: MotionSceneDeck | WhiteboardLessonDeck,
) -> RubricDimensionScore:
    title, weight = _DIMENSION_META["visual_anchor_coverage"]
    frames = deck.frames
    if not frames:
        return RubricDimensionScore(
            dimension_key="visual_anchor_coverage",
            title_zh=title,
            score=0.0,
            weight=weight,
            grade_zh=_score_to_grade_zh(0.0),
            findings_zh=["缺少画幕，无法评估公式、图示与动态参数锚点覆盖度。"],
            suggestions_zh=["补充图解、公式解剖卡或交互实验锚点。"],
        )

    has_persistent = deck.persistent_visual is not None or deck.pinned_lab is not None
    visual_frames = 0
    total_cues = 0
    valid_block_cues = 0
    has_motion_anchors = False
    formula_frames = 0
    formula_linked_frames = 0

    for frame in frames:
        block_ids = {b.id for b in frame.blocks}
        frame_has_visual = has_persistent or any(
            isinstance(b, (DiagramSvgBlock, MicroChartBlock, KitLabBlock))
            for b in frame.blocks
        )
        if frame_has_visual:
            visual_frames += 1

        frame_has_formula = any(
            (isinstance(b, MicroChartBlock) and isinstance(b.normalized_spec, FormulaAnatomyCardSpec))
            or (isinstance(b, BoardMarkdownBlock) and "$" in (b.markdown or ""))
            for b in frame.blocks
        )
        if frame_has_formula:
            formula_frames += 1

        for cue in frame.narration.captions:
            total_cues += 1
            if cue.block_id and cue.block_id in block_ids:
                valid_block_cues += 1

        if isinstance(frame, MotionSceneFrame):
            if (
                frame.svg_stroke_reveals
                or frame.kit_param_interpolations
                or len(frame.camera_keyframes) > 1
            ):
                has_motion_anchors = True
            if frame_has_formula and any(wt.formula_token_id for wt in frame.word_timings):
                formula_linked_frames += 1

    visual_ratio = visual_frames / len(frames)
    cue_anchor_ratio = (valid_block_cues / total_cues) if total_cues > 0 else 0.5

    score = 100.0
    findings: list[str] = []
    suggestions: list[str] = []

    if visual_ratio < 0.34:
        score -= 36.0
        findings.append("可视化图示与公式解剖卡片覆盖率偏低，多数画幕为纯文字呈现。")
        suggestions.append("为核心概念幕配套矢量图解、公式拆解卡或交互实验，建立图文双编码。")
    elif visual_ratio < 0.67:
        score -= 14.0
        suggestions.append("可为纯推导幕挂载常驻视觉参考或轻量图示，保持上下文连贯。")

    if total_cues == 0:
        score -= 16.0
        findings.append("讲稿尚未切分为带模块锚点的分段字幕，无法精准同步聚焦高亮。")
        suggestions.append("为各幕讲稿配置关联至具体板书模块的分段字幕锚点。")
    elif cue_anchor_ratio < 0.6:
        score -= 18.0
        findings.append("部分字幕锚点未指向当前画幕中的有效模块，镜头跟随容易失焦。")
        suggestions.append("核对分段字幕所绑定的板书模块标识，确保每条讲稿都能精准高亮对应卡片。")

    if isinstance(deck, MotionSceneDeck):
        if formula_frames > 0 and formula_linked_frames == 0:
            score -= 10.0
            suggestions.append("为含公式画幕的词级时间轴关联公式符号锚点，启用暖金卡拉 OK 同步高亮。")
        if has_motion_anchors:
            score = min(100.0, score + 4.0)

    final_score = _clamp_score(score)
    if not findings:
        findings.append("公式、图示、字幕锚点与动态聚焦参数匹配度良好。")
    return RubricDimensionScore(
        dimension_key="visual_anchor_coverage",
        title_zh=title,
        score=final_score,
        weight=weight,
        grade_zh=_score_to_grade_zh(final_score),
        findings_zh=findings[:4],
        suggestions_zh=_dedup_keep_order(suggestions)[:3],
    )


def _dedup_keep_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        s = str(item or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def evaluate_board_rubric(
    deck_or_scene: MotionSceneDeck | WhiteboardLessonDeck | Mapping[str, Any],
    *,
    layout_elements_by_frame: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    canvas_width: float | None = None,
    canvas_height: float | None = None,
) -> BoardRubricReport:
    """Run deterministic offline OpenMAIC 5-dimension quality scoring on a whiteboard deck."""
    deck = _coerce_deck(deck_or_scene)
    eff_w = float(
        canvas_width
        if canvas_width is not None
        else (deck.canvas_width if isinstance(deck, MotionSceneDeck) else DEFAULT_CANVAS_WIDTH)
    )
    eff_h = float(
        canvas_height
        if canvas_height is not None
        else (deck.canvas_height if isinstance(deck, MotionSceneDeck) else DEFAULT_CANVAS_HEIGHT)
    )
    if not math.isfinite(eff_w) or eff_w <= 0:
        raise ValueError("canvas_width must be a finite positive number")
    if not math.isfinite(eff_h) or eff_h <= 0:
        raise ValueError("canvas_height must be a finite positive number")

    elements_by_frame: dict[str, list[dict[str, Any]]] = {}
    for frame in deck.frames:
        if layout_elements_by_frame and frame.frame_id in layout_elements_by_frame:
            elements_by_frame[frame.frame_id] = [
                dict(el) for el in layout_elements_by_frame[frame.frame_id]
            ]
        else:
            elements_by_frame[frame.frame_id] = _default_frame_elements(frame, eff_w, eff_h)

    d_space = _evaluate_spatial_breathing(deck.frames, elements_by_frame, eff_w, eff_h)
    d_formula = _evaluate_formula_clarity(deck.frames)
    d_conflict, total_conflicts = _evaluate_zero_conflict_2d(
        deck.frames, elements_by_frame, eff_w, eff_h
    )
    d_pacing = _evaluate_pedagogical_pacing(deck)
    d_anchors = _evaluate_visual_anchor_coverage(deck)

    dims = [d_space, d_formula, d_conflict, d_pacing, d_anchors]
    weighted = sum(d.score * d.weight for d in dims)
    total_score = _clamp_score(weighted)

    # Prioritize conflict fixes first, then lowest-scoring dimensions
    ordered_suggestions: list[str] = []
    for dim in sorted(dims, key=lambda item: (0 if item.dimension_key == "zero_conflict_2d" else 1, item.score)):
        ordered_suggestions.extend(dim.suggestions_zh)
    actionable = _dedup_keep_order(ordered_suggestions)

    return BoardRubricReport(
        total_score=total_score,
        grade_zh=_score_to_grade_zh(total_score),
        passed=(total_score >= 75.0 and total_conflicts == 0),
        dimensions=dims,
        actionable_suggestions_zh=actionable,
        conflict_count=total_conflicts,
        frame_count=len(deck.frames),
        vlm_critic_used=False,
        vlm_critic_notes_zh=[],
    )


async def evaluate_board_rubric_async(
    deck_or_scene: MotionSceneDeck | WhiteboardLessonDeck | Mapping[str, Any],
    *,
    vlm_critic: VlmBoardCritic | None = None,
    layout_elements_by_frame: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    canvas_width: float | None = None,
    canvas_height: float | None = None,
) -> BoardRubricReport:
    """Run deterministic OpenMAIC 5-dimension rubric plus optional async VLM Critic hook."""
    deck = _coerce_deck(deck_or_scene)
    baseline = evaluate_board_rubric(
        deck,
        layout_elements_by_frame=layout_elements_by_frame,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
    )
    if vlm_critic is None:
        return baseline

    try:
        raw_adj = await vlm_critic.critique(deck, baseline)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Optional VLM board critic failed; falling back to offline baseline: %s", exc)
        return baseline

    if raw_adj is None:
        return baseline

    try:
        adj = (
            raw_adj
            if isinstance(raw_adj, VlmCriticAdjustment)
            else VlmCriticAdjustment.model_validate(raw_adj)
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Invalid VLM critic adjustment payload ignored: %s", exc)
        return baseline

    updated_dims: list[RubricDimensionScore] = []
    for dim in baseline.dimensions:
        raw_delta = adj.dimension_deltas.get(dim.dimension_key, 0.0)
        delta_val = (
            float(raw_delta)
            if isinstance(raw_delta, (int, float))
            and not isinstance(raw_delta, bool)
            and math.isfinite(raw_delta)
            else 0.0
        )
        # Bound VLM delta to [-15, +10]; never allow VLM to inflate 2D collision ground truth upward when conflicts exist
        upper_cap = 0.0 if (dim.dimension_key == "zero_conflict_2d" and baseline.conflict_count > 0) else 10.0
        bounded_delta = max(-15.0, min(upper_cap, delta_val))
        new_score = _clamp_score(dim.score + bounded_delta)
        updated_dims.append(
            dim.model_copy(
                update={
                    "score": new_score,
                    "grade_zh": _score_to_grade_zh(new_score),
                }
            )
        )

    total_score = _clamp_score(sum(d.score * d.weight for d in updated_dims))
    clean_vlm_notes = _dedup_keep_order([_sanitize_zh_feedback(n) for n in adj.notes_zh])
    clean_vlm_suggestions = _dedup_keep_order([_sanitize_zh_feedback(s) for s in adj.suggestions_zh])
    merged_suggestions = _dedup_keep_order(
        list(baseline.actionable_suggestions_zh) + clean_vlm_suggestions
    )
    return baseline.model_copy(
        update={
            "total_score": total_score,
            "grade_zh": _score_to_grade_zh(total_score),
            "passed": (total_score >= 75.0 and baseline.conflict_count == 0),
            "dimensions": updated_dims,
            "actionable_suggestions_zh": merged_suggestions,
            "vlm_critic_used": True,
            "vlm_critic_notes_zh": clean_vlm_notes,
        }
    )


__all__ = [
    "BoardRubricReport",
    "RubricDimensionKey",
    "RubricDimensionScore",
    "VlmBoardCritic",
    "VlmCriticAdjustment",
    "evaluate_board_rubric",
    "evaluate_board_rubric_async",
]
