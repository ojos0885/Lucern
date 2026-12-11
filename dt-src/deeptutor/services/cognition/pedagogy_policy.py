"""Deterministic 5-dimension InteractionPolicy compiler & Key-Value DSL renderer (M1-02).

Implements the 5-level priority arbitration tree (D4):
  guardian_lock > session > paper (material_kind=="paper" bias, never mutating
  account defaults) > workspace > account / default ("undergrad_exam")

All control-flow decisions consume strict Literal enums only and NEVER branch on
untrusted free text.
"""

from __future__ import annotations

import json
from typing import Literal, get_args
import unicodedata

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.services.cognition.memory_prompt import fit, tokens
from deeptutor.services.settings.cognitive_profile import (
    DEFAULT_COGNITIVE_BAND,
    CognitiveBand,
    CognitiveSubBand,
    EffectiveLearningProfile,
    UiSurfacePreset,
    UnifiedLearningProfile,
    WorkspaceLearningOverride,
    WorldviewPreset,
    resolve_effective_learning_profile,
)

from .topic_mastery import TopicMasteryLevel, TopicMasterySignal

EffectivePedagogyStyle = Literal[
    "direct",
    "try_first",
    "worked_example",
    "coach",
    "concept_probe",
    "scratchpad_check",
]
ContextTrack = Literal[
    "general",
    "paper",
    "page_lookup",
    "video_study",
    "exam_cram",
    "mastery_path",
    "co_writer",
]
PaceAction = Literal["simpler", "tighter"]
BandSource = Literal[
    "guardian_lock",
    "session",
    "material_paper",
    "workspace",
    "account",
    "default",
]

# Aliases aligned with S5 §4.2 schema naming
CognitiveProfile = UnifiedLearningProfile
WorkspaceCognitiveOverride = WorkspaceLearningOverride

_BAND_TO_SURFACE: dict[CognitiveBand, UiSurfacePreset] = {
    "foundational": "focused_study",
    "undergrad_exam": "exam_prep",
    "research_pro": "research_studio",
}

_ALLOWED_WORLDVIEW_PRESETS: frozenset[str] = frozenset(get_args(WorldviewPreset))

_SNAPSHOT_BASE_EN: dict[str, str] = {
    "foundational_junior": (
        "[POLICY]\n"
        "BAND: foundational_junior\n"
        "TONE: Respectful peer-mentor; validate concrete steps only.\n"
        'BAN: "Great job!/Smart kid!", lecturing, >4-line walls, Turn-1 spoilers.\n'
        "CAP: <=120w, <=3 bullets, <=3 sent/para.\n"
        "RULE: Everyday analogy+boundary; new problem -> 3-line analog example + Step-1 ask.\n"
        "GUARD: No charitable guessing; 1 ask & stop; probe boundaries; re-test after direct explain from new angle.\n"
        "FLOW: Intuition -> short example -> 1 ask."
    ),
    "foundational_senior": (
        "[POLICY]\n"
        "BAND: foundational_senior\n"
        "TONE: Calm subject coach; specific reasoning feedback.\n"
        "BAN: Patronizing praise, filler, tangents, Turn-1 final answers.\n"
        "CAP: <=180w, <=4 bullets, <=3 sent/para.\n"
        "RULE: State conditions/domain; analogy+boundary if abstract; hold final step Turn 1.\n"
        "GUARD: No charitable guessing; 1 ask & stop; probe boundaries; re-test after direct explain from new angle.\n"
        "FLOW: Crux -> condition+bridge -> 1 ask."
    ),
    "undergrad_exam": (
        "[POLICY]\n"
        "BAND: undergrad_exam\n"
        "TONE: Crisp exam coach; target test points, traps, variants.\n"
        "BAN: Fluff, childish tone, blocking explicit direct-answer requests.\n"
        "CAP: <=240w (expand for full proof), <=4 bullets.\n"
        "RULE: Lead with traps/assumptions; guide Turn 1; honor direct_escape 100%.\n"
        "GUARD: No charitable guessing; 1 ask & stop; probe boundaries; re-test after direct explain from new angle.\n"
        "FLOW: Crux -> setup/derivation -> trap or 15s check."
    ),
    "research_pro": (
        "[POLICY]\n"
        "BAND: research_pro\n"
        "TONE: Dense domain peer; direct, critical, concise.\n"
        "BAN: Small talk, praise, clichés, unsolicited Socratic stops, toy analogies.\n"
        "CAP: High signal; skip routine algebra; keep quantifiers, edge cases, citations.\n"
        "RULE: Direct default; steelman trade-offs; cite doc claims [p.N].\n"
        "FLOW: Claim/derivation -> assumptions/trade-offs -> [p.N]/gaps."
    ),
}

_SNAPSHOT_BASE_ZH: dict[str, str] = {
    "foundational_junior": (
        "[POLICY]\n"
        "BAND: foundational_junior\n"
        "TONE: 平等学长，仅肯定具体步骤\n"
        'BAN: "真棒/小朋友"、说教、文字墙、首轮泄题\n'
        "CAP: <=180字,<=3条,<=3句/段\n"
        "RULE: 生活类比+边界；新题先3行短例再问第1步\n"
        "GUARD: 禁善意脑补；单问即止；魔鬼边界追问；直讲后换角度无提示复测。\n"
        "FLOW: 直觉->短例->1问"
    ),
    "foundational_senior": (
        "[POLICY]\n"
        "BAND: foundational_senior\n"
        "TONE: 克制教练，确认具体推导\n"
        "BAN: 低幼夸奖、废话、首轮终解\n"
        "CAP: <=260字,<=4条,<=3句/段\n"
        "RULE: 明示前提/定义域；难点类比+边界；首轮留终步\n"
        "GUARD: 禁善意脑补；单问即止；魔鬼边界追问；直讲后换角度无提示复测。\n"
        "FLOW: 切入->条件->1问"
    ),
    "undergrad_exam": (
        "[POLICY]\n"
        "BAND: undergrad_exam\n"
        "TONE: 干练考培教练，直击考点与坑\n"
        "BAN: 寒暄鸡汤、说教、拦截直达全解\n"
        "CAP: <=350字(全解按需),<=4条\n"
        "RULE: 先明示条件/坑；首轮轻引，direct_escape秒给\n"
        "GUARD: 禁善意脑补；单问即止；魔鬼边界追问；直讲后换角度无提示复测。\n"
        "FLOW: 考点->推导->坑/15s测"
    ),
    "research_pro": (
        "[POLICY]\n"
        "BAND: research_pro\n"
        "TONE: 科研同行，冷静锐利\n"
        "BAN: 寒暄夸奖、说教、未请求反问、低阶类比\n"
        "CAP: 零废话，跳基础变形，保量词边界\n"
        "RULE: 默认直达；Steelman权衡；实证写[p.N]\n"
        "FLOW: 结论/推导->权衡->[p.N]/缺口"
    ),
}

_TURN_DELTA_EN: dict[str, str] = {
    "novice": (
        "[DELTA: novice]\n"
        "EXPAND: Define symbols on first use; unpack prerequisites; 1 micro-example before abstraction."
    ),
    "cross_domain_novice": (
        "[DELTA: cross_domain_novice]\n"
        "TONE: Keep adult peer/coach register; zero childish praise.\n"
        "EXPAND: Unpack jargon + 1 realistic analogy & boundary; keep prerequisites."
    ),
    "proficient": (
        "[DELTA: proficient]\n"
        "COMPRESS: Drop basic definitions & analogies; skip routine algebra; focus on edge cases & key leaps."
    ),
    "paper": (
        "[DELTA: paper]\n"
        "MODE: Paper override — assumptions, ablations, Steelman trade-offs, physical [p.N].\n"
        "BAN: Toy analogies, unsolicited quizzes, FSRS drills."
    ),
    "page_lookup": (
        "[DELTA: page_lookup]\n"
        "MODE: Direct page lookup — answer requested items with [p.N] only; omit analogies, examples, and closing questions."
    ),
    "video_study": (
        "[DELTA: video_study]\n"
        "MODE: Video study task — follow requested points/article format with exact [MM:SS] citations; ignore word-cap truncation."
    ),
    "pace_-1": (
        "[DELTA: pace=-1]\n"
        "ADJUST: Halve step size; cut jargon; <=2 sentences/block + 1 everyday example."
    ),
    "pace_-2": (
        "[DELTA: pace=-2]\n"
        "ADJUST: Micro-step mode — 1 idea only (<=80w), plain words, 1 concrete example, then ask if ready to continue."
    ),
    "pace_+1": (
        "[DELTA: pace=+1]\n"
        "ADJUST: Cut preamble & analogies; emit core result/steps immediately (<=120w unless full proof asked)."
    ),
    "pace_+2": (
        "[DELTA: pace=+2]\n"
        "ADJUST: Max density — telegraphic bullets/equations only; zero analogy, zero intro, zero closing prompt."
    ),
    "overflow": "TIGHTEN: Previous block exceeded length budget; stay strictly under CAP.",
}

_TURN_DELTA_ZH: dict[str, str] = {
    "novice": (
        "[DELTA: novice]\n"
        "EXPAND: 补前置，首次符号释义，先1短例再抽象。"
    ),
    "cross_domain_novice": (
        "[DELTA: cross_domain_novice]\n"
        "TONE: 守成人干练语气，禁低幼说教。\n"
        "EXPAND: 拆黑话+1实务类比与边界，不跳前置。"
    ),
    "proficient": (
        "[DELTA: proficient]\n"
        "COMPRESS: 收起定义与类比，跳常规变形，聚焦边界与跃迁。"
    ),
    "paper": (
        "[DELTA: paper]\n"
        "MODE: 论文轨，聚焦假设、消融权衡与物理页[p.N]。\n"
        "BAN: 低阶类比、强行测验、推FSRS刷题。"
    ),
    "page_lookup": (
        "[DELTA: page_lookup]\n"
        "MODE: 页内快查：仅答所问并附[p.N]，答完即止，禁加类比、例题与追问。"
    ),
    "video_study": (
        "[DELTA: video_study]\n"
        "MODE: 视频整理任务：按要点/文章协议输出并保[MM:SS]，不受短块字数截断。"
    ),
    "pace_-1": (
        "[DELTA: pace=-1]\n"
        "ADJUST: 步长减半，去术语，<=2句短块+1生活例。"
    ),
    "pace_-2": (
        "[DELTA: pace=-2]\n"
        "ADJUST: 极简微步：本轮只讲1个点(<=100字)，全白话+1具体例子，问是否继续。"
    ),
    "pace_+1": (
        "[DELTA: pace=+1]\n"
        "ADJUST: 去铺垫类比，直出核心结论与关键步，零废话。"
    ),
    "pace_+2": (
        "[DELTA: pace=+2]\n"
        "ADJUST: 极限密度：仅核心结论/关键式，零铺垫、零类比、零结尾追问。"
    ),
    "overflow": "TIGHTEN: 上轮超长，本轮严格控制在字数上限内。",
}


class ContextOverrideSignal(BaseModel):
    """Axis C real-time context & priority override inputs."""

    model_config = ConfigDict(extra="ignore")

    track: ContextTrack = "general"
    material_id: str = ""
    material_kind: Literal["general", "paper"] = "general"
    is_page_lookup: bool = False
    video_study_task: Literal["", "points", "article"] = ""
    workspace_override: WorkspaceLearningOverride | None = None
    session_band_override: CognitiveBand | None = None
    session_pace_delta: int = Field(default=0, ge=-2, le=2)
    explicit_pedagogy_mode: Literal["auto", "direct", "coach"] = "auto"
    explanation_move: str | None = None
    days_to_exam: int | None = None
    guardian_locked_band: CognitiveBand | None = None


class PedagogyPolicyBlock(BaseModel):
    """KV-cache-safe 3-zone prompt policy blocks."""

    model_config = ConfigDict(extra="forbid")

    snapshot_base: str
    turn_delta: str
    tail_anchor_compact: str = ""
    snapshot_base_tokens_est: int = 0
    turn_delta_tokens_est: int = 0


class InteractionPolicy(BaseModel):
    """Deterministic 5-dimension control plane compiled once per turn."""

    model_config = ConfigDict(extra="forbid")

    effective_band: CognitiveBand
    effective_sub_band: CognitiveSubBand
    band_source: BandSource
    topic_mastery: TopicMasterySignal
    context_track: ContextTrack
    # Dim 1: Deterministic Prompt Policy Block
    prompt_block: PedagogyPolicyBlock
    # Dim 2: Guardrail & Anti-Spoiler
    effective_pedagogy: EffectivePedagogyStyle
    enable_spoiler_gate: bool
    allow_turn1_direct_escape: bool
    enable_focus_fold_card: bool
    # Dim 3: Ali Abdaal Rhythm & Formatting Controls
    max_turn_chars_zh: int | None
    max_sentences_per_paragraph: int
    require_analogy_with_boundary: bool
    skip_basic_definitions: bool
    allow_derivation_jumps: bool
    append_closing_probe: bool
    prefer_worked_example: bool
    enable_answer_bands_details_fold: bool
    preserve_scaffolds_in_grounded_review: bool
    suppress_auto_fsrs_enqueue: bool
    default_cognitive_lenses: list[str]
    # Dim 4: UI Surface Preset
    ui_surface_preset: UiSurfacePreset
    # Dim 5: Micro-adjustment Loop Telemetry
    pace_delta: int = 0
    suggest_default_update: bool = False


def _band_template_key(band: CognitiveBand, sub_band: CognitiveSubBand) -> str:
    if band == "foundational":
        return "foundational_junior" if sub_band == "junior_high" else "foundational_senior"
    return band


def _sanitize_untrusted_text(value: str, *, max_len: int = 60) -> str:
    cleaned = "".join(
        " " if unicodedata.category(ch) in {"Cc", "Cf"} else ch for ch in str(value or "")
    )
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def _format_worldview_xml(
    preset: WorldviewPreset | str,
    custom_domain: str,
    *,
    max_custom_chars: int = 60,
) -> str:
    preset_raw = _sanitize_untrusted_text(str(preset or "none"), max_len=32) or "none"
    preset_norm = preset_raw if preset_raw in _ALLOWED_WORLDVIEW_PRESETS else "custom"
    custom_clean = _sanitize_untrusted_text(custom_domain, max_len=max_custom_chars)
    if preset_norm == "none" and not custom_clean:
        return ""
    payload_obj: dict[str, str] = {"preset": preset_norm}
    if custom_clean:
        payload_obj["custom_domain"] = custom_clean
    raw_json = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":"))
    safe_json = raw_json.replace("<", "\\u003c").replace(">", "\\u003e")
    return f'<learning_worldview untrusted_data="true">{safe_json}</learning_worldview>'


def compile_snapshot_base(
    effective_band: CognitiveBand,
    effective_sub_band: CognitiveSubBand = "default",
    *,
    language: str = "en",
    worldview_preset: WorldviewPreset | str = "none",
    custom_domain: str = "",
    max_tokens: int = 340,
) -> str:
    """Compile Zone B ``pedagogy_policy_base`` DSL + bounded untrusted worldview JSON (<=340 tokens)."""
    zh = str(language or "en").lower().startswith("zh")
    key = _band_template_key(effective_band, effective_sub_band)
    base_map = _SNAPSHOT_BASE_ZH if zh else _SNAPSHOT_BASE_EN
    base_text = base_map[key]

    wv_block = _format_worldview_xml(worldview_preset, custom_domain)
    if not wv_block:
        return fit(base_text, max_tokens) if tokens(base_text) > max_tokens else base_text

    combined = f"{base_text}\n{wv_block}"
    if tokens(combined) <= max_tokens:
        return combined

    # Shrink custom_domain before JSON serialization so XML tags stay intact
    for cap in (40, 24, 12, 0):
        wv_block = _format_worldview_xml(worldview_preset, custom_domain, max_custom_chars=cap)
        combined = f"{base_text}\n{wv_block}" if wv_block else base_text
        if tokens(combined) <= max_tokens:
            return combined

    return fit(base_text, max_tokens)


def compile_turn_delta(
    *,
    language: str = "en",
    mastery_level: TopicMasteryLevel = "intermediate",
    is_cross_domain: bool = False,
    material_kind: Literal["general", "paper"] = "general",
    is_page_lookup: bool = False,
    video_study_task: Literal["", "points", "article"] = "",
    pace_delta: int = 0,
    one_bite_overflow: bool = False,
) -> str:
    """Compile Zone C ``turn_delta`` Key-Value DSL string."""
    zh = str(language or "en").lower().startswith("zh")
    table = _TURN_DELTA_ZH if zh else _TURN_DELTA_EN

    if is_page_lookup:
        return table["page_lookup"]
    if video_study_task in ("points", "article"):
        return table["video_study"]

    parts: list[str] = []
    if material_kind == "paper":
        parts.append(table["paper"])

    if mastery_level == "novice":
        if is_cross_domain:
            parts.append(table["cross_domain_novice"])
        elif material_kind != "paper":
            parts.append(table["novice"])
    elif mastery_level == "proficient":
        parts.append(table["proficient"])

    clamped_pace = max(-2, min(2, int(pace_delta)))
    if clamped_pace == -1:
        parts.append(table["pace_-1"])
    elif clamped_pace == -2:
        parts.append(table["pace_-2"])
    elif clamped_pace == 1:
        parts.append(table["pace_+1"])
    elif clamped_pace == 2:
        parts.append(table["pace_+2"])

    if one_bite_overflow:
        parts.append(table["overflow"])

    return "\n".join(parts)


def compile_tail_anchor_compact(
    *,
    band: CognitiveBand,
    sub_band: CognitiveSubBand = "default",
    pace_delta: int = 0,
    effective_pedagogy: EffectivePedagogyStyle = "direct",
    language: str = "en",
) -> str:
    """Compile compact Zone C tail anchor (<=40 tokens)."""
    zh = str(language or "en").lower().startswith("zh")
    band_key = _band_template_key(band, sub_band)
    pace_val = max(-2, min(2, int(pace_delta)))
    pace_str = f"{pace_val:+d}" if pace_val != 0 else "0"
    guided = effective_pedagogy != "direct"

    if zh:
        if guided:
            return f"[Anchor] band={band_key}; pace={pace_str}; 同语种;单问止;禁脑补泄解;实证"
        return f"[Anchor] band={band_key}; pace={pace_str}; 保原语种，零废话，仅据实证与要点。"

    if guided:
        return f"[Anchor] band={band_key}; pace={pace_str}; keep lang; 1 ask & stop; no spoiler/charitable guess; verified only."
    return f"[Anchor] band={band_key}; pace={pace_str}; zero fluff; keep lang; verified evidence only."


def _resolve_band_priority(
    effective_profile: EffectiveLearningProfile,
    context: ContextOverrideSignal,
) -> tuple[CognitiveBand, CognitiveSubBand, BandSource]:
    """Resolve 5-level priority tree (D4):
    guardian_lock > session > paper > workspace > account / default ('undergrad_exam').
    """
    if context.guardian_locked_band is not None:
        band: CognitiveBand = context.guardian_locked_band
        sub_band: CognitiveSubBand = (
            effective_profile.sub_band if band == "foundational" else "default"
        )
        return band, sub_band, "guardian_lock"

    if context.session_band_override is not None:
        band = context.session_band_override
        sub_band = effective_profile.sub_band if band == "foundational" else "default"
        return band, sub_band, "session"

    band = effective_profile.cognitive_band
    sub_band = effective_profile.sub_band if band == "foundational" else "default"

    if context.material_kind == "paper":
        # Priority 3: paper-track bias overlay; never mutates account/workspace defaults.
        return band, sub_band, "material_paper"

    if effective_profile.source_scope == "workspace":
        return band, sub_band, "workspace"
    if effective_profile.source_scope == "account":
        return band, sub_band, "account"
    return DEFAULT_COGNITIVE_BAND, "default", "default"


def _resolve_policy_pedagogy(
    *,
    effective_band: CognitiveBand,
    mastery_level: TopicMasteryLevel,
    context: ContextOverrideSignal,
    base_pedagogy: EffectivePedagogyStyle | None,
) -> EffectivePedagogyStyle:
    if context.is_page_lookup or context.video_study_task != "":
        return "direct"
    if context.explicit_pedagogy_mode == "direct":
        return "direct"
    if context.explicit_pedagogy_mode == "coach":
        if base_pedagogy in ("try_first", "worked_example", "scratchpad_check", "coach"):
            return base_pedagogy
        return "coach"

    # auto mode
    if context.material_kind == "paper":
        return "direct"
    if effective_band == "research_pro":
        return "direct"

    if effective_band == "foundational":
        if base_pedagogy is not None:
            if base_pedagogy == "direct":
                return "direct"
            if mastery_level == "novice" and base_pedagogy in ("try_first", "worked_example", "coach"):
                return "worked_example"
            if mastery_level == "proficient" and base_pedagogy == "worked_example":
                return "try_first"
            return base_pedagogy
        if mastery_level == "novice":
            return "worked_example"
        if mastery_level == "proficient":
            return "try_first"
        return "coach"

    # undergrad_exam under auto
    if base_pedagogy is not None:
        return base_pedagogy
    if mastery_level == "novice":
        return "worked_example"
    if mastery_level == "intermediate":
        return "coach"
    return "direct"


def compile_interaction_policy(
    *,
    profile: EffectiveLearningProfile | UnifiedLearningProfile | None = None,
    topic_mastery: TopicMasterySignal | None = None,
    context: ContextOverrideSignal | None = None,
    language: str = "zh",
    base_pedagogy: EffectivePedagogyStyle | None = None,
    cognitive_lens: str | None = None,
    explanation_move: str | None = None,
    one_bite_overflow: bool = False,
    consecutive_pace_clicks: int = 0,
    include_tail_anchor: bool = True,
) -> InteractionPolicy:
    """Compile a deterministic 5-dimension ``InteractionPolicy`` for a single turn."""
    ctx = context or ContextOverrideSignal()
    mastery = topic_mastery or TopicMasterySignal()

    if isinstance(profile, EffectiveLearningProfile):
        eff = profile
    else:
        acc = profile if isinstance(profile, UnifiedLearningProfile) else UnifiedLearningProfile()
        eff = resolve_effective_learning_profile(
            account=acc,
            workspace_override=ctx.workspace_override or WorkspaceLearningOverride(),
        )

    effective_band, effective_sub_band, band_source = _resolve_band_priority(eff, ctx)

    # Resolve context track
    context_track: ContextTrack = ctx.track
    if ctx.is_page_lookup:
        context_track = "page_lookup"
    elif ctx.video_study_task != "":
        context_track = "video_study"
    elif ctx.material_kind == "paper" and ctx.track == "general":
        context_track = "paper"

    effective_pedagogy = _resolve_policy_pedagogy(
        effective_band=effective_band,
        mastery_level=mastery.level,
        context=ctx,
        base_pedagogy=base_pedagogy,
    )

    is_lookup_or_video = ctx.is_page_lookup or (ctx.video_study_task != "")
    enable_spoiler_gate = (
        not is_lookup_or_video
        and effective_pedagogy in ("try_first", "worked_example", "coach", "scratchpad_check")
    )

    allow_turn1_direct_escape = (
        True if effective_band in ("undergrad_exam", "research_pro") else not eff.focus_spoiler_lock
    )
    enable_focus_fold_card = bool(eff.focus_spoiler_lock)

    # Dim 3: Ali rhythm & formatting controls
    if effective_band == "foundational":
        max_turn_chars_zh: int | None = 180 if effective_sub_band == "junior_high" else 260
        max_sentences_per_paragraph = 3
    elif effective_band == "undergrad_exam":
        max_turn_chars_zh = 350
        max_sentences_per_paragraph = 4
    else:
        max_turn_chars_zh = None
        max_sentences_per_paragraph = 6

    require_analogy_with_boundary = bool(
        mastery.level == "novice"
        and not is_lookup_or_video
        and ctx.material_kind != "paper"
        and ctx.session_pace_delta < 1
    )
    skip_basic_definitions = bool(
        mastery.level in ("intermediate", "proficient")
        and not mastery.is_cross_domain
        and not is_lookup_or_video
    )
    allow_derivation_jumps = bool(
        mastery.level == "proficient"
        or (effective_band == "research_pro" and mastery.level != "novice")
    )
    append_closing_probe = bool(
        effective_band != "research_pro"
        and ctx.material_kind != "paper"
        and not is_lookup_or_video
        and effective_pedagogy != "direct"
        and ctx.session_pace_delta < 2
    )
    prefer_worked_example = bool(
        effective_pedagogy == "worked_example"
        or (
            mastery.level == "novice"
            and effective_band in ("foundational", "undergrad_exam")
            and effective_pedagogy != "direct"
            and not is_lookup_or_video
        )
    )
    enable_answer_bands_details_fold = bool(
        effective_band != "research_pro"
        and ctx.material_kind != "paper"
        and not is_lookup_or_video
        and not (
            effective_band == "foundational"
            and effective_pedagogy in ("try_first", "worked_example")
        )
    )
    _effective_explanation_move = (
        explanation_move if explanation_move is not None else ctx.explanation_move
    )
    _non_scaffold_move = _effective_explanation_move in ("lookup", "strict_textbook")
    preserve_scaffolds_in_grounded_review = bool(
        not ctx.is_page_lookup
        and ctx.material_kind != "paper"
        and ctx.video_study_task == ""
        and not _non_scaffold_move
    )
    suppress_auto_fsrs_enqueue = bool(
        ctx.material_kind == "paper"
        or (effective_band == "foundational" and ctx.track != "mastery_path")
    )

    if effective_band == "research_pro" or ctx.material_kind == "paper":
        default_lenses = ["paper_spine", "steelman", "stakes"]
    elif effective_band == "foundational":
        default_lenses = ["visual_sketch", "analogy"]
    else:
        default_lenses = ["analogy", "steelman", "stakes"]

    # Dim 4: UI Surface Preset
    if band_source in ("guardian_lock", "session"):
        ui_surface_preset = _BAND_TO_SURFACE[effective_band]
    else:
        ui_surface_preset = eff.ui_surface_preset

    # Dim 1: KV-cache-safe DSL blocks
    snapshot_base = compile_snapshot_base(
        effective_band,
        effective_sub_band,
        language=language,
        worldview_preset=eff.learning_worldview.preset,
        custom_domain=eff.learning_worldview.custom_domain,
    )
    turn_delta = compile_turn_delta(
        language=language,
        mastery_level=mastery.level,
        is_cross_domain=mastery.is_cross_domain,
        material_kind=ctx.material_kind,
        is_page_lookup=ctx.is_page_lookup,
        video_study_task=ctx.video_study_task,
        pace_delta=ctx.session_pace_delta,
        one_bite_overflow=one_bite_overflow,
    )
    tail_anchor_compact = (
        compile_tail_anchor_compact(
            band=effective_band,
            sub_band=effective_sub_band,
            pace_delta=ctx.session_pace_delta,
            effective_pedagogy=effective_pedagogy,
            language=language,
        )
        if include_tail_anchor
        else ""
    )

    prompt_block = PedagogyPolicyBlock(
        snapshot_base=snapshot_base,
        turn_delta=turn_delta,
        tail_anchor_compact=tail_anchor_compact,
        snapshot_base_tokens_est=tokens(snapshot_base),
        turn_delta_tokens_est=tokens(turn_delta) if turn_delta else 0,
    )

    return InteractionPolicy(
        effective_band=effective_band,
        effective_sub_band=effective_sub_band,
        band_source=band_source,
        topic_mastery=mastery,
        context_track=context_track,
        prompt_block=prompt_block,
        effective_pedagogy=effective_pedagogy,
        enable_spoiler_gate=enable_spoiler_gate,
        allow_turn1_direct_escape=allow_turn1_direct_escape,
        enable_focus_fold_card=enable_focus_fold_card,
        max_turn_chars_zh=max_turn_chars_zh,
        max_sentences_per_paragraph=max_sentences_per_paragraph,
        require_analogy_with_boundary=require_analogy_with_boundary,
        skip_basic_definitions=skip_basic_definitions,
        allow_derivation_jumps=allow_derivation_jumps,
        append_closing_probe=append_closing_probe,
        prefer_worked_example=prefer_worked_example,
        enable_answer_bands_details_fold=enable_answer_bands_details_fold,
        preserve_scaffolds_in_grounded_review=preserve_scaffolds_in_grounded_review,
        suppress_auto_fsrs_enqueue=suppress_auto_fsrs_enqueue,
        default_cognitive_lenses=default_lenses,
        ui_surface_preset=ui_surface_preset,
        pace_delta=ctx.session_pace_delta,
        suggest_default_update=abs(int(consecutive_pace_clicks)) >= 2,
    )


__all__ = [
    "BandSource",
    "CognitiveBand",
    "CognitiveProfile",
    "CognitiveSubBand",
    "ContextOverrideSignal",
    "ContextTrack",
    "EffectivePedagogyStyle",
    "InteractionPolicy",
    "PaceAction",
    "PedagogyPolicyBlock",
    "TopicMasteryLevel",
    "TopicMasterySignal",
    "UiSurfacePreset",
    "WorkspaceCognitiveOverride",
    "compile_interaction_policy",
    "compile_snapshot_base",
    "compile_tail_anchor_compact",
    "compile_turn_delta",
]
