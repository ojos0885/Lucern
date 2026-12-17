"""Deterministic graceful degradation matrix for mid-tier and small local LLMs.

Maps resolved model capabilities into three explicit tiers:
- ``TIER_HIGH``: Frontier cloud models capable of complex multi-blank matrix
  scaffolds and bespoke interactive HTML/Canvas visualizations.
- ``TIER_MID``: Fast/mid cloud models (e.g., ``-mini``, ``-flash``, ``-haiku``,
  ``qwen-plus``, ``deepseek-chat``) that degrade cleanly to single-step focused
  scaffolds or constrained deterministic SVG templates.
- ``TIER_LOCAL_SMALL``: Local 3B-14B / heavily quantized models that degrade to
  atomic single-blank steps or pure static deterministic SVG templates with zero
  handwritten JS.

Iron Rule 4 (Non-Negotiable):
    Degradation simplifies *output structure and visual complexity* ONLY. It
    NEVER lowers ``reasoning_effort`` for any model, and mandatory-thinking /
    reasoning models ALWAYS enforce ``effective_reasoning_effort >= "medium"``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import html
import math
import re
from typing import Any, Literal

from deeptutor.services.llm.model_tier import (
    TIER_FRONTIER,
    TIER_LOCAL,
    TIER_MID as _MODEL_TIER_MID,
    ModelTierProfile,
    resolve_model_tier,
)

WeakModelTier = Literal["TIER_HIGH", "TIER_MID", "TIER_LOCAL_SMALL"]
TIER_HIGH: WeakModelTier = "TIER_HIGH"
TIER_MID: WeakModelTier = "TIER_MID"
TIER_LOCAL_SMALL: WeakModelTier = "TIER_LOCAL_SMALL"

DegradeScene = Literal[
    "matrix_multi_blank_scaffold",
    "complex_html_interactive_diagram",
    "general_chat",
]

SCENE_MATRIX_SCAFFOLD: DegradeScene = "matrix_multi_blank_scaffold"
SCENE_COMPLEX_HTML_DIAGRAM: DegradeScene = "complex_html_interactive_diagram"
SCENE_GENERAL_CHAT: DegradeScene = "general_chat"

MIN_REASONING_EFFORT = "medium"

_EFFORT_ORDER: dict[str, int] = {
    "none": 0,
    "minimal": 1,
    "minimum": 1,
    "low": 2,
    "medium": 3,
    "adaptive": 3,
    "high": 4,
    "xhigh": 5,
    "max": 6,
}

_MANDATORY_THINKING_RE = re.compile(
    r"(?:gemini-4|gemini-3|gemini-2\.5|deepseek-v4|deepseek[-_]?r1|"
    r"deepseek[-_]?reasoner|qwq|qwen3[-_.:/].*think|"
    r"[-_/:.]r1(?:$|[-_/:.0-9])|(?:^|[-_/:.])o[134](?:[-_]|$)|reasoner|thinking)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DegradationPolicy:
    """Static deterministic degradation strategy for one (scene, tier) pair."""

    scene: DegradeScene
    tier: WeakModelTier
    degraded: bool
    strategy: str
    scaffold_mode: Literal[
        "multi_blank_matrix",
        "single_step_focus",
        "single_blank_guided",
        "standard",
    ]
    max_blanks_per_turn: int
    max_steps_per_turn: int
    allow_nested_matrix_schema: bool
    visual_mode: Literal[
        "interactive_html",
        "structured_svg",
        "static_svg_template",
        "none",
    ]
    allow_custom_js: bool
    max_interactive_controls: int
    use_static_svg_template: bool
    fallback_renderer: str
    prompt_directive_zh: str
    prompt_directive_en: str


@dataclass(frozen=True)
class WeakModelDegradeDecision:
    """Resolved runtime degradation decision with Iron Rule 4 reasoning invariants."""

    tier: WeakModelTier
    scene: DegradeScene
    policy: DegradationPolicy
    degraded: bool
    model: str
    binding: str
    is_reasoning_model: bool
    requested_reasoning_effort: str | None
    effective_reasoning_effort: str | None
    reasoning_effort_downgraded: bool
    prompt_directive: str
    profile: ModelTierProfile

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "scene": self.scene,
            "degraded": self.degraded,
            "strategy": self.policy.strategy,
            "scaffold_mode": self.policy.scaffold_mode,
            "max_blanks_per_turn": self.policy.max_blanks_per_turn,
            "max_steps_per_turn": self.policy.max_steps_per_turn,
            "allow_nested_matrix_schema": self.policy.allow_nested_matrix_schema,
            "visual_mode": self.policy.visual_mode,
            "allow_custom_js": self.policy.allow_custom_js,
            "max_interactive_controls": self.policy.max_interactive_controls,
            "use_static_svg_template": self.policy.use_static_svg_template,
            "fallback_renderer": self.policy.fallback_renderer,
            "model": self.model,
            "binding": self.binding,
            "is_reasoning_model": self.is_reasoning_model,
            "requested_reasoning_effort": self.requested_reasoning_effort,
            "effective_reasoning_effort": self.effective_reasoning_effort,
            "reasoning_effort_downgraded": self.reasoning_effort_downgraded,
            "prompt_directive": self.prompt_directive,
        }


DEGRADATION_MATRIX: dict[DegradeScene, dict[WeakModelTier, DegradationPolicy]] = {
    SCENE_MATRIX_SCAFFOLD: {
        TIER_HIGH: DegradationPolicy(
            scene=SCENE_MATRIX_SCAFFOLD,
            tier=TIER_HIGH,
            degraded=False,
            strategy="full_matrix_multi_blank",
            scaffold_mode="multi_blank_matrix",
            max_blanks_per_turn=6,
            max_steps_per_turn=4,
            allow_nested_matrix_schema=True,
            visual_mode="none",
            allow_custom_js=False,
            max_interactive_controls=0,
            use_static_svg_template=False,
            fallback_renderer="multi_blank_matrix",
            prompt_directive_zh="",
            prompt_directive_en="",
        ),
        TIER_MID: DegradationPolicy(
            scene=SCENE_MATRIX_SCAFFOLD,
            tier=TIER_MID,
            degraded=True,
            strategy="single_step_focused_scaffold",
            scaffold_mode="single_step_focus",
            max_blanks_per_turn=2,
            max_steps_per_turn=1,
            allow_nested_matrix_schema=False,
            visual_mode="none",
            allow_custom_js=False,
            max_interactive_controls=0,
            use_static_svg_template=False,
            fallback_renderer="linear_step_cards",
            prompt_directive_zh=(
                "【优雅降级·单步聚焦】将复杂矩阵多空脚手架拆分为当前 1 个关键步骤，每步最多 2 个核心填空，"
                "使用扁平字段输出，避免深层嵌套矩阵 JSON。"
            ),
            prompt_directive_en=(
                "[Graceful Degrade: Single-Step Focus] Simplify the multi-blank matrix scaffold into "
                "1 focused active step with at most 2 blanks using flat JSON fields."
            ),
        ),
        TIER_LOCAL_SMALL: DegradationPolicy(
            scene=SCENE_MATRIX_SCAFFOLD,
            tier=TIER_LOCAL_SMALL,
            degraded=True,
            strategy="atomic_single_blank_step",
            scaffold_mode="single_blank_guided",
            max_blanks_per_turn=1,
            max_steps_per_turn=1,
            allow_nested_matrix_schema=False,
            visual_mode="none",
            allow_custom_js=False,
            max_interactive_controls=0,
            use_static_svg_template=False,
            fallback_renderer="deterministic_step_template",
            prompt_directive_zh=(
                "【优雅降级·原子单空】当前为轻量本地模型：仅输出 1 个单步引导与 1 个原子填空项，"
                "保持极简扁平结构，其余步骤按序顺延。"
            ),
            prompt_directive_en=(
                "[Graceful Degrade: Atomic Single Blank] Local compact model active: emit exactly "
                "1 guided step with 1 atomic blank in flat structure; defer subsequent steps."
            ),
        ),
    },
    SCENE_COMPLEX_HTML_DIAGRAM: {
        TIER_HIGH: DegradationPolicy(
            scene=SCENE_COMPLEX_HTML_DIAGRAM,
            tier=TIER_HIGH,
            degraded=False,
            strategy="full_interactive_html_canvas",
            scaffold_mode="standard",
            max_blanks_per_turn=0,
            max_steps_per_turn=0,
            allow_nested_matrix_schema=False,
            visual_mode="interactive_html",
            allow_custom_js=True,
            max_interactive_controls=5,
            use_static_svg_template=False,
            fallback_renderer="interactive_html",
            prompt_directive_zh="",
            prompt_directive_en="",
        ),
        TIER_MID: DegradationPolicy(
            scene=SCENE_COMPLEX_HTML_DIAGRAM,
            tier=TIER_MID,
            degraded=True,
            strategy="constrained_svg_template",
            scaffold_mode="standard",
            max_blanks_per_turn=0,
            max_steps_per_turn=0,
            allow_nested_matrix_schema=False,
            visual_mode="structured_svg",
            allow_custom_js=False,
            max_interactive_controls=1,
            use_static_svg_template=True,
            fallback_renderer="deterministic_svg_template",
            prompt_directive_zh=(
                "【优雅降级·确定性 SVG 模板】禁止编写复杂多控件 Canvas/JS 动画；"
                "改为输出清晰的结构化图元参数，由确定性 SVG 模板直接渲染静态/单控件示意图。"
            ),
            prompt_directive_en=(
                "[Graceful Degrade: Deterministic SVG Template] Avoid complex multi-control HTML/Canvas JS; "
                "emit structured diagram parameters for deterministic SVG template rendering."
            ),
        ),
        TIER_LOCAL_SMALL: DegradationPolicy(
            scene=SCENE_COMPLEX_HTML_DIAGRAM,
            tier=TIER_LOCAL_SMALL,
            degraded=True,
            strategy="static_deterministic_svg_template",
            scaffold_mode="standard",
            max_blanks_per_turn=0,
            max_steps_per_turn=0,
            allow_nested_matrix_schema=False,
            visual_mode="static_svg_template",
            allow_custom_js=False,
            max_interactive_controls=0,
            use_static_svg_template=True,
            fallback_renderer="static_svg_template",
            prompt_directive_zh=(
                "【优雅降级·纯静态确定性 SVG】本地小模型禁止手写 HTML/JavaScript；"
                "仅输出节点、坐标或矩阵数值，直接走零脚本静态确定性 SVG 模板渲染。"
            ),
            prompt_directive_en=(
                "[Graceful Degrade: Pure Static SVG Template] Local compact model must not handwrite "
                "HTML/JS; emit structured labels/coordinates for zero-script static deterministic SVG."
            ),
        ),
    },
    SCENE_GENERAL_CHAT: {
        TIER_HIGH: DegradationPolicy(
            scene=SCENE_GENERAL_CHAT,
            tier=TIER_HIGH,
            degraded=False,
            strategy="standard_full",
            scaffold_mode="standard",
            max_blanks_per_turn=0,
            max_steps_per_turn=0,
            allow_nested_matrix_schema=True,
            visual_mode="none",
            allow_custom_js=False,
            max_interactive_controls=0,
            use_static_svg_template=False,
            fallback_renderer="markdown",
            prompt_directive_zh="",
            prompt_directive_en="",
        ),
        TIER_MID: DegradationPolicy(
            scene=SCENE_GENERAL_CHAT,
            tier=TIER_MID,
            degraded=False,
            strategy="standard_concise",
            scaffold_mode="standard",
            max_blanks_per_turn=0,
            max_steps_per_turn=0,
            allow_nested_matrix_schema=False,
            visual_mode="none",
            allow_custom_js=False,
            max_interactive_controls=0,
            use_static_svg_template=False,
            fallback_renderer="markdown",
            prompt_directive_zh="",
            prompt_directive_en="",
        ),
        TIER_LOCAL_SMALL: DegradationPolicy(
            scene=SCENE_GENERAL_CHAT,
            tier=TIER_LOCAL_SMALL,
            degraded=True,
            strategy="compact_single_focus",
            scaffold_mode="single_step_focus",
            max_blanks_per_turn=1,
            max_steps_per_turn=1,
            allow_nested_matrix_schema=False,
            visual_mode="none",
            allow_custom_js=False,
            max_interactive_controls=0,
            use_static_svg_template=False,
            fallback_renderer="markdown",
            prompt_directive_zh="保持回答简短聚焦，单次只讲清一个核心步骤。",
            prompt_directive_en="Keep the explanation concise and focused on one core step.",
        ),
    },
}


def map_profile_to_weak_model_tier(profile: ModelTierProfile) -> WeakModelTier:
    """Map ``ModelTierProfile.tier`` onto ``TIER_HIGH`` / ``TIER_MID`` / ``TIER_LOCAL_SMALL``."""
    if profile.tier == TIER_FRONTIER:
        return TIER_HIGH
    if profile.tier == _MODEL_TIER_MID:
        return TIER_MID
    if profile.tier == TIER_LOCAL:
        return TIER_LOCAL_SMALL
    return TIER_MID


def classify_capability_tier(
    binding: str | None = None,
    model: str | None = None,
    *,
    base_url: str | None = None,
    metadata: dict[str, Any] | None = None,
    probe_info: dict[str, Any] | None = None,
    use_circuit_breaker: bool = True,
) -> tuple[WeakModelTier, ModelTierProfile]:
    """Resolve model capability tier using Lucern's unified L1-L5 model tier resolver."""
    profile = resolve_model_tier(
        binding,
        model,
        base_url=base_url,
        metadata=metadata,
        probe_info=probe_info,
        use_circuit_breaker=use_circuit_breaker,
    )
    return map_profile_to_weak_model_tier(profile), profile


def reasoning_effort_rank(effort: str | None) -> int | None:
    """Return comparable ordinal rank for a reasoning_effort token (higher = deeper thinking)."""
    if effort is None:
        return None
    norm = str(effort).strip().lower()
    if not norm or norm == "auto":
        return None
    return _EFFORT_ORDER.get(norm)


def is_mandatory_thinking_model(
    model: str | None,
    *,
    profile: ModelTierProfile | None = None,
) -> bool:
    """Return True if *model* is a reasoning / mandatory-thinking model."""
    if profile is not None and profile.is_reasoning:
        return True
    return bool(_MANDATORY_THINKING_RE.search(str(model or "").strip()))


def enforce_reasoning_effort_invariant(
    requested_effort: str | None,
    *,
    model: str | None = None,
    is_reasoning_model: bool = False,
) -> str | None:
    """Enforce Iron Rule 4: NEVER lower reasoning_effort; reasoning models always >= medium."""
    norm_req = str(requested_effort or "").strip().lower()
    if norm_req == "auto":
        norm_req = ""

    mandatory = bool(is_reasoning_model) or is_mandatory_thinking_model(model)
    if not mandatory:
        # Preserve caller's exact non-empty effort untouched (never downgrade).
        return norm_req or None

    req_rank = _EFFORT_ORDER.get(norm_req) if norm_req else None
    min_rank = _EFFORT_ORDER[MIN_REASONING_EFFORT]
    if req_rank is None or req_rank < min_rank:
        return MIN_REASONING_EFFORT
    return norm_req


def resolve_weak_model_degradation(
    scene: DegradeScene,
    *,
    binding: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    requested_reasoning_effort: str | None = None,
    metadata: dict[str, Any] | None = None,
    probe_info: dict[str, Any] | None = None,
    language: str = "zh",
    use_circuit_breaker: bool = True,
) -> WeakModelDegradeDecision:
    """Resolve deterministic graceful degradation strategy for *(scene, model)*.

    Guarantees:
    - ``effective_reasoning_effort`` is NEVER lower than ``requested_reasoning_effort``.
    - Mandatory-thinking / reasoning models ALWAYS receive ``>= "medium"``.
    - ``reasoning_effort_downgraded`` is invariantly ``False``.
    """
    model_str = str(model or "").strip()
    binding_str = str(binding or "").strip()
    tier, profile = classify_capability_tier(
        binding_str or None,
        model_str or None,
        base_url=base_url,
        metadata=metadata,
        probe_info=probe_info,
        use_circuit_breaker=use_circuit_breaker,
    )
    scene_policies = DEGRADATION_MATRIX.get(scene) or DEGRADATION_MATRIX[SCENE_GENERAL_CHAT]
    policy = scene_policies[tier]

    reasoning_model = is_mandatory_thinking_model(model_str, profile=profile)
    effective_effort = enforce_reasoning_effort_invariant(
        requested_reasoning_effort,
        model=model_str,
        is_reasoning_model=reasoning_model,
    )

    # Double-check invariant defensively so no future edit can accidentally downgrade effort.
    req_rank = reasoning_effort_rank(requested_reasoning_effort)
    eff_rank = reasoning_effort_rank(effective_effort)
    if req_rank is not None and (eff_rank is None or eff_rank < req_rank):
        effective_effort = str(requested_reasoning_effort).strip().lower()

    is_zh = str(language or "zh").strip().lower().startswith("zh")
    directive = policy.prompt_directive_zh if is_zh else policy.prompt_directive_en
    return WeakModelDegradeDecision(
        tier=tier,
        scene=policy.scene,
        policy=policy,
        degraded=policy.degraded,
        model=model_str,
        binding=binding_str,
        is_reasoning_model=reasoning_model,
        requested_reasoning_effort=(
            str(requested_reasoning_effort).strip().lower()
            if requested_reasoning_effort is not None and str(requested_reasoning_effort).strip()
            else None
        ),
        effective_reasoning_effort=effective_effort,
        reasoning_effort_downgraded=False,
        prompt_directive=directive,
        profile=profile,
    )


def simplify_matrix_scaffold_spec(
    spec: dict[str, Any],
    decision: WeakModelDegradeDecision,
) -> dict[str, Any]:
    """Deterministically simplify a multi-blank matrix scaffold payload according to *decision*.

    For ``TIER_HIGH`` the payload is returned intact. For ``TIER_MID`` and
    ``TIER_LOCAL_SMALL`` the payload is trimmed to ``max_steps_per_turn`` and
    ``max_blanks_per_turn`` in flat form while preserving ``deferred_steps_count``
    and ``deferred_blanks_count``.
    """
    raw_steps = spec.get("steps")
    steps = [dict(st) for st in raw_steps if isinstance(st, dict)] if isinstance(raw_steps, list) else []
    if not decision.degraded:
        return {
            **spec,
            "steps": steps,
            "degraded": False,
            "strategy": decision.policy.strategy,
            "scaffold_mode": decision.policy.scaffold_mode,
            "deferred_steps_count": 0,
            "deferred_blanks_count": 0,
        }

    max_steps = max(1, decision.policy.max_steps_per_turn)
    max_blanks = max(1, decision.policy.max_blanks_per_turn)
    kept_steps: list[dict[str, Any]] = []
    deferred_blanks = 0

    for st in steps[:max_steps]:
        st_copy = dict(st)
        raw_blanks = st_copy.get("blanks")
        if isinstance(raw_blanks, list):
            if len(raw_blanks) > max_blanks:
                deferred_blanks += len(raw_blanks) - max_blanks
            st_copy["blanks"] = list(raw_blanks[:max_blanks])
        # Flatten nested matrix cells if nested schemas are disallowed on weaker models.
        if not decision.policy.allow_nested_matrix_schema and isinstance(st_copy.get("matrix"), list):
            flat_cells: list[str] = []
            for row in st_copy["matrix"]:
                if isinstance(row, list):
                    flat_cells.extend(str(cell) for cell in row)
                else:
                    flat_cells.append(str(row))
            st_copy["flat_matrix_entries"] = flat_cells[: max_blanks * 4]
            st_copy.pop("matrix", None)
        kept_steps.append(st_copy)

    deferred_steps = max(0, len(steps) - len(kept_steps))
    for st in steps[max_steps:]:
        if isinstance(st.get("blanks"), list):
            deferred_blanks += len(st["blanks"])

    return {
        **spec,
        "steps": kept_steps,
        "degraded": True,
        "strategy": decision.policy.strategy,
        "scaffold_mode": decision.policy.scaffold_mode,
        "deferred_steps_count": deferred_steps,
        "deferred_blanks_count": deferred_blanks,
    }


def render_deterministic_static_svg_template(
    *,
    kind: Literal["concept_flow", "matrix_grid", "coordinate_curve"] = "concept_flow",
    title: str = "",
    nodes: Sequence[str] = (),
    matrix_rows: Sequence[Sequence[Any]] = (),
    points: Sequence[tuple[float, float]] = (),
    language: str = "zh",
) -> str:
    """Render an offline, zero-JS, XSS-safe static deterministic SVG diagram template."""
    is_zh = str(language or "zh").strip().lower().startswith("zh")
    safe_title = html.escape(
        (title or "").strip() or ("结构化静态示意图" if is_zh else "Structured Static Diagram")
    )
    width, height = 640, 320
    body_parts: list[str] = [
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="12" fill="var(--dt-surface, #fcfbf8)" stroke="var(--dt-border, #d1d5db)" stroke-width="1.5"/>',
        f'<text x="24" y="34" font-size="16" font-weight="700" fill="var(--dt-fg, #1f2328)" font-family="system-ui, sans-serif">{safe_title}</text>',
    ]

    clean_matrix_rows = (
        [list(r)[:6] for r in list(matrix_rows)[:6] if r]
        if kind == "matrix_grid" and matrix_rows
        else []
    )
    finite_points: list[tuple[float, float]] = []
    if kind == "coordinate_curve" and points:
        for pair in list(points)[:64]:
            try:
                fx, fy = float(pair[0]), float(pair[1])
            except (TypeError, ValueError, IndexError):
                continue
            if math.isfinite(fx) and math.isfinite(fy):
                finite_points.append((fx, fy))

    if kind == "matrix_grid" and clean_matrix_rows:
        rows = clean_matrix_rows
        n_rows = len(rows)
        n_cols = max((len(r) for r in rows), default=1)
        cell_w = min(84, max(44, int(520 / max(1, n_cols))))
        cell_h = min(44, max(30, int(210 / max(1, n_rows))))
        grid_w = cell_w * n_cols
        grid_h = cell_h * n_rows
        start_x = (width - grid_w) // 2
        start_y = 64 + max(0, (220 - grid_h) // 2)
        # Matrix left & right brackets
        bx0 = start_x - 10
        bx1 = start_x + grid_w + 10
        by0 = start_y - 4
        by1 = start_y + grid_h + 4
        body_parts.append(
            f'<path d="M {bx0 + 10} {by0} L {bx0} {by0} L {bx0} {by1} L {bx0 + 10} {by1}" '
            f'fill="none" stroke="var(--dt-fg, #1f2328)" stroke-width="2.5"/>'
        )
        body_parts.append(
            f'<path d="M {bx1 - 10} {by0} L {bx1} {by0} L {bx1} {by1} L {bx1 - 10} {by1}" '
            f'fill="none" stroke="var(--dt-fg, #1f2328)" stroke-width="2.5"/>'
        )
        for r_idx, row in enumerate(rows):
            for c_idx, cell in enumerate(row):
                cx = start_x + c_idx * cell_w
                cy = start_y + r_idx * cell_h
                label = html.escape(str(cell)[:16])
                body_parts.append(
                    f'<rect x="{cx + 2}" y="{cy + 2}" width="{cell_w - 4}" height="{cell_h - 4}" rx="6" '
                    f'fill="var(--dt-bg, #ffffff)" stroke="var(--dt-border, #d1d5db)" stroke-width="1"/>'
                    f'<text x="{cx + cell_w // 2}" y="{cy + cell_h // 2 + 5}" text-anchor="middle" '
                    f'font-size="13" fill="var(--dt-fg, #1f2328)" font-family="ui-monospace, monospace">{label}</text>'
                )
    elif kind == "coordinate_curve" and len(finite_points) >= 2:
        pts = finite_points
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        span_x = (max_x - min_x) or 1.0
        span_y = (max_y - min_y) or 1.0
        pad_l, pad_r, pad_t, pad_b = 56, 32, 60, 44
        plot_w = width - pad_l - pad_r
        plot_h = height - pad_t - pad_b
        body_parts.append(
            f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w}" y2="{pad_t + plot_h}" '
            f'stroke="var(--dt-fg, #1f2328)" stroke-width="1.5"/>'
            f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" '
            f'stroke="var(--dt-fg, #1f2328)" stroke-width="1.5"/>'
        )
        svg_pts: list[str] = []
        for x, y in pts:
            sx = round(pad_l + ((x - min_x) / span_x) * plot_w, 2)
            sy = round(pad_t + plot_h - ((y - min_y) / span_y) * plot_h, 2)
            svg_pts.append(f"{sx},{sy}")
        body_parts.append(
            f'<polyline fill="none" stroke="var(--dt-accent, #c2410c)" stroke-width="2.5" '
            f'points="{" ".join(svg_pts)}"/>'
        )
    else:
        labels = [str(n).strip() for n in nodes if str(n).strip()][:5] or (
            ["已知条件", "核心关系", "结论"] if is_zh else ["Given", "Core Relation", "Conclusion"]
        )
        count = len(labels)
        gap = 20
        box_w = min(160, max(92, (width - 48 - gap * (count - 1)) // count))
        box_h = 64
        total_w = count * box_w + (count - 1) * gap
        start_x = (width - total_w) // 2
        y = 132
        for idx, lbl in enumerate(labels):
            x = start_x + idx * (box_w + gap)
            body_parts.append(
                f'<rect x="{x}" y="{y}" width="{box_w}" height="{box_h}" rx="10" '
                f'fill="var(--dt-bg, #ffffff)" stroke="var(--dt-accent, #c2410c)" stroke-width="1.5"/>'
                f'<text x="{x + box_w // 2}" y="{y + box_h // 2 + 5}" text-anchor="middle" '
                f'font-size="13" font-weight="600" fill="var(--dt-fg, #1f2328)" '
                f'font-family="system-ui, sans-serif">{html.escape(lbl[:22])}</text>'
            )
            if idx < count - 1:
                ax0 = x + box_w + 2
                ax1 = x + box_w + gap - 2
                ay = y + box_h // 2
                body_parts.append(
                    f'<line x1="{ax0}" y1="{ay}" x2="{ax1}" y2="{ay}" '
                    f'stroke="var(--dt-fg, #1f2328)" stroke-width="1.5"/>'
                )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label="{safe_title}">'
        + "".join(body_parts)
        + "</svg>"
    )


__all__ = [
    "DEGRADATION_MATRIX",
    "MIN_REASONING_EFFORT",
    "SCENE_COMPLEX_HTML_DIAGRAM",
    "SCENE_GENERAL_CHAT",
    "SCENE_MATRIX_SCAFFOLD",
    "TIER_HIGH",
    "TIER_LOCAL_SMALL",
    "TIER_MID",
    "DegradeScene",
    "DegradationPolicy",
    "WeakModelDegradeDecision",
    "WeakModelTier",
    "classify_capability_tier",
    "enforce_reasoning_effort_invariant",
    "is_mandatory_thinking_model",
    "map_profile_to_weak_model_tier",
    "reasoning_effort_rank",
    "render_deterministic_static_svg_template",
    "resolve_weak_model_degradation",
    "simplify_matrix_scaffold_spec",
]
