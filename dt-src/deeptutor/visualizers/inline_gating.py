"""Model-tier & intent gating for inline interactive visuals in ordinary chat.

Protects 7B-14B local models from tool-schema/context bloat and mis-triggering,
and blocks plain factual/page-lookup/translation queries from wasting tokens or
overdrawing unnecessary diagrams.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from deeptutor.core.context import UnifiedContext
from deeptutor.services.llm.model_tier import (
    TIER_FRONTIER,
    TIER_LOCAL,
    ModelTier,
    resolve_model_tier,
)
from deeptutor.services.llm.weak_model_degrade import (
    DEGRADATION_MATRIX,
    SCENE_COMPLEX_HTML_DIAGRAM,
    TIER_HIGH as _DEGRADE_TIER_HIGH,
    TIER_LOCAL_SMALL as _DEGRADE_TIER_LOCAL,
    TIER_MID as _DEGRADE_TIER_MID,
    resolve_weak_model_degradation,
)
from deeptutor.visualizers.protocol import VISUALIZE_MODE_KEY

#: Capabilities where inline interactive visuals may co-render alongside prose.
INLINE_VISUAL_CAPABILITIES: frozenset[str] = frozenset(
    {
        "",
        "chat",
        "immersive_reading",
        "mastery_path",
        "deep_solve",
    }
)

#: Lightweight visualizers permitted when a local 7B-14B model is explicitly asked
#: to draw a diagram (excludes heavy notebook/GeoGebra payloads).
LOCAL_ALLOWED_VISUALIZERS: tuple[str, ...] = ("html", "svg", "mermaid", "chartjs")

_EXPLICIT_VISUAL_RE = re.compile(
    r"(?:画个|画一张|画张|画幅|画一幅|画图|画出来|配图|配个图|配张图|配(?:一个|个|张|幅)?(?:可交互|交互式?)?图(?:解)?|"
    r"可交互图解|图解一下|画个示意图|画个流程图|画个思维导图|用图展示|给我画|帮我画|交互图|交互式图|可视化|动态演示|做个演示|"
    r"交互演示|滑块演示|做个交互|画一下|"
    r"\b(?:draw\s+(?:a|an|me|the)?\s*(?:diagram|graph|chart|plot|visual|figure|sketch|flowchart|mindmap)|"
    r"visuali[sz]e(?:\s+this|\s+it)?|"
    r"interactive\s+(?:diagram|visual|demo|chart|plot|graph|simulation|widget|explainer)|"
    r"show\s+(?:me\s+)?(?:a|an)?\s*(?:diagram|visual|graph|chart|plot|simulation|flowchart)|"
    r"plot\s+(?:this|it|the|a|y\s*=|f\()|"
    r"mermaid\s+diagram|svg\s+diagram|mind\s*map)\b)",
    re.IGNORECASE,
)

_USER_TEXT_ONLY_RE = re.compile(
    r"(?:(?:不要|不用|无需|不必|不需要|千万别)(?:给我|帮我|再|重新|新|另|去|用|生成|做个|做|画个|画一张|画张){0,4}(?:画图|画|配图|图解|可视化|交互图|插图|示意图)|"
    r"(?:^|[\s，,。；;！!？?（(：:、])别(?:给我|帮我|再|重新|新|另|去|用|生成|做个|做|画个|画一张|画张){0,4}(?:画图|画|配图|图解|可视化|交互图|插图|示意图)|"
    r"纯文字|只(?:需要|用|给|要).{0,6}(?:文字|一句话|纯文本)|"
    r"\b(?:no|without(?:\s+any)?)\s+(?:diagram|visual|chart|plot|figure|graph|sketch|drawing)s?\b|"
    r"\b(?:plain\s+)?text\s+only\b|"
    r"\b(?:don['’]?t|do\s+not)\s+(?:re)?(?:draw|plot|visuali[sz]e|sketch|make|show|generate|create|add|include)\b)",
    re.IGNORECASE,
)

_STATEFUL_FOLLOWUP_RE = re.compile(
    r"\[(?:当前图解参数|Visual state)(?:[\s:：(（]|$)",
    re.IGNORECASE,
)

_PURE_TEXT_LOOKUP_RE = re.compile(
    r"(?:第几页|在哪一?页|页码是多少|哪个章节|哪一节|公式号是多少|式\s*[（(]\s*\d+|"
    r"校对.{0,12}(?:错字|语病|格式)|润色这段|翻译(?:一下|成|为)|只(?:需要|用|给).{0,6}(?:文字|一句话)|"
    r"(?:不要|不用|别)(?:再|重新)?画图|"
    r"\b(?:which\s+page|what\s+page|page\s+number|where\s+is\s+(?:the\s+)?(?:proof|formula|equation|definition)|"
    r"proofread\b|fix\s+typos\b|translate\s+(?:this|the|into|to)\b|"
    r"text\s+only\b|no\s+(?:diagram|visual|chart|plot|figure)s?\b)\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class InlineVisualGateDecision:
    """Resolved per-turn decision on whether to expose inline visual tools."""

    enabled: bool
    tier: ModelTier
    reason: str
    explicit_request: bool = False
    pure_text_lookup: bool = False
    allowed_visualizers: tuple[str, ...] = ()
    degradation_strategy: str = ""
    visual_mode: str = "interactive_html"
    use_static_svg_template: bool = False

    def to_metadata(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "tier": self.tier,
            "reason": self.reason,
            "explicit_request": self.explicit_request,
            "pure_text_lookup": self.pure_text_lookup,
            "allowed_visualizers": list(self.allowed_visualizers),
            "degradation_strategy": self.degradation_strategy,
            "visual_mode": self.visual_mode,
            "use_static_svg_template": self.use_static_svg_template,
        }


def has_explicit_visual_request(text: str) -> bool:
    """Return True when the learner explicitly asks for a diagram/visual/interactive demo."""
    cleaned = str(text or "").strip()
    if not cleaned or _USER_TEXT_ONLY_RE.search(cleaned):
        return False
    return bool(_EXPLICIT_VISUAL_RE.search(cleaned))


def is_pure_text_lookup_query(text: str) -> bool:
    """Return True for pure lookup/translation/proofread/no-visual queries."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return False
    return bool(_PURE_TEXT_LOOKUP_RE.search(cleaned))


def _resolve_tier_and_tool_surface(
    context: UnifiedContext,
    *,
    binding: str = "",
    model: str = "",
    base_url: str | None = None,
) -> tuple[ModelTier, str]:
    meta = context.metadata if isinstance(context.metadata, dict) else {}
    explicit_tier = str(meta.get("_model_tier") or "").strip().lower()
    if explicit_tier in {"frontier", "mid", "local_7b_14b"}:
        tool_surface = str(meta.get("_tool_surface") or "full").strip().lower() or "full"
        return explicit_tier, tool_surface  # type: ignore[return-value]

    eff_binding = str(binding or "").strip()
    eff_model = str(model or "").strip()
    eff_base_url = base_url
    if not eff_model:
        try:
            from deeptutor.services.llm.config import get_llm_config

            cfg = get_llm_config()
            eff_binding = eff_binding or str(getattr(cfg, "binding", "") or "")
            eff_model = str(getattr(cfg, "model", "") or "")
            if eff_base_url is None:
                eff_base_url = getattr(cfg, "base_url", None)
        except Exception:
            # Unconfigured test pipelines without explicit binding/model stay deterministic.
            return TIER_FRONTIER, "full"

    if not eff_model and not eff_binding:
        return TIER_FRONTIER, "full"

    profile = resolve_model_tier(
        eff_binding or "openai",
        eff_model,
        base_url=eff_base_url,
        metadata=meta,
    )
    return profile.tier, profile.tool_surface


def _visual_degrade_fields(
    tier: ModelTier,
    *,
    binding: str = "",
    model: str = "",
    base_url: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve deterministic visual degradation metadata from Boost #5C's matrix."""
    explicit_tier = str((metadata or {}).get("_model_tier") or "").strip().lower()
    if explicit_tier in {"frontier", "mid", "local_7b_14b"} or (not model and not binding):
        mapped = (
            _DEGRADE_TIER_HIGH
            if tier == TIER_FRONTIER
            else (_DEGRADE_TIER_LOCAL if tier == TIER_LOCAL else _DEGRADE_TIER_MID)
        )
        policy = DEGRADATION_MATRIX[SCENE_COMPLEX_HTML_DIAGRAM][mapped]
    else:
        decision = resolve_weak_model_degradation(
            SCENE_COMPLEX_HTML_DIAGRAM,
            binding=binding or None,
            model=model or None,
            base_url=base_url,
            metadata=metadata,
        )
        policy = decision.policy
    return {
        "degradation_strategy": policy.strategy,
        "visual_mode": policy.visual_mode,
        "use_static_svg_template": policy.use_static_svg_template,
    }


def resolve_inline_visuals_gate(
    context: UnifiedContext,
    *,
    binding: str = "",
    model: str = "",
    base_url: str | None = None,
) -> InlineVisualGateDecision:
    """Decide whether to mount ``visualize_guide`` + ``show_inline_visual`` on this turn."""
    meta = context.metadata if isinstance(context.metadata, dict) else {}
    tier, tool_surface = _resolve_tier_and_tool_surface(
        context,
        binding=binding,
        model=model,
        base_url=base_url,
    )
    degrade = _visual_degrade_fields(
        tier,
        binding=binding,
        model=model,
        base_url=base_url,
        metadata=meta,
    )

    if meta.get(VISUALIZE_MODE_KEY):
        return InlineVisualGateDecision(
            enabled=False, tier=tier, reason="disabled_visualize_mode"
        )
    if meta.get("inline_visuals_disabled") or meta.get("companion_strip_tools"):
        return InlineVisualGateDecision(
            enabled=False, tier=tier, reason="disabled_by_config"
        )
    if meta.get("partner_id"):
        return InlineVisualGateDecision(
            enabled=False, tier=tier, reason="disabled_partner"
        )
    if str(meta.get("pedagogy_stage") or "").strip() == "feynman_invite":
        return InlineVisualGateDecision(
            enabled=False, tier=tier, reason="disabled_feynman_invite"
        )

    cap = str(context.active_capability or "").strip().lower()
    if cap not in INLINE_VISUAL_CAPABILITIES:
        return InlineVisualGateDecision(
            enabled=False, tier=tier, reason="disabled_capability"
        )

    if tool_surface == "json_only":
        return InlineVisualGateDecision(
            enabled=False, tier=tier, reason="disabled_no_tool_support"
        )

    user_text = str(context.user_message or "")
    origin_text = str(meta.get("feynman_origin_question") or "").strip()
    user_refused_visual = bool(_USER_TEXT_ONLY_RE.search(user_text))
    explicit_request = (not user_refused_visual) and (
        has_explicit_visual_request(user_text)
        or (bool(origin_text) and has_explicit_visual_request(origin_text))
    )
    pure_text_lookup = is_pure_text_lookup_query(user_text) or bool(
        meta.get("is_page_lookup_stage1")
    )

    # Explicit "don't draw / text only" overrides everything.
    if user_refused_visual:
        return InlineVisualGateDecision(
            enabled=False,
            tier=tier,
            reason="disabled_user_text_only",
            explicit_request=False,
            pure_text_lookup=True,
        )

    # A stateful follow-up from an already-open visual (`[当前图解参数: ...]` / `[Visual state: ...]`)
    # wants a crisp verbal explanation of the current slider values, not a brand-new diagram,
    # unless the learner explicitly asks to draw another visual.
    if _STATEFUL_FOLLOWUP_RE.search(user_text) and not explicit_request:
        return InlineVisualGateDecision(
            enabled=False,
            tier=tier,
            reason="disabled_stateful_followup",
            explicit_request=False,
            pure_text_lookup=False,
        )

    if tier == TIER_LOCAL:
        if explicit_request:
            return InlineVisualGateDecision(
                enabled=True,
                tier=tier,
                reason="local_explicit_request",
                explicit_request=True,
                pure_text_lookup=False,
                allowed_visualizers=LOCAL_ALLOWED_VISUALIZERS,
                **degrade,
            )
        return InlineVisualGateDecision(
            enabled=False,
            tier=tier,
            reason="disabled_local_default",
            explicit_request=False,
            pure_text_lookup=pure_text_lookup,
            **degrade,
        )

    if pure_text_lookup and not explicit_request:
        return InlineVisualGateDecision(
            enabled=False,
            tier=tier,
            reason="disabled_lookup",
            explicit_request=False,
            pure_text_lookup=True,
            **degrade,
        )

    return InlineVisualGateDecision(
        enabled=True,
        tier=tier,
        reason=f"{tier}_default",
        explicit_request=explicit_request,
        pure_text_lookup=False,
        **degrade,
    )


__all__ = [
    "INLINE_VISUAL_CAPABILITIES",
    "InlineVisualGateDecision",
    "LOCAL_ALLOWED_VISUALIZERS",
    "has_explicit_visual_request",
    "is_pure_text_lookup_query",
    "resolve_inline_visuals_gate",
]
