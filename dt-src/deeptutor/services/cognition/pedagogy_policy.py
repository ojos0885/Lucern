"""Deterministic 5-dimension InteractionPolicy compiler & Key-Value DSL renderer (M1-02).

Implements the 5-level priority arbitration tree (D4):
  guardian_lock > session > paper (material_kind=="paper" bias, never mutating
  account defaults) > workspace > account / default ("undergrad_exam")

All control-flow decisions consume strict Literal enums only and NEVER branch on
untrusted free text.
"""

from __future__ import annotations

from collections.abc import Sequence
import json
import re
from typing import Any, Literal, get_args
import unicodedata

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.services.cognition.memory_prompt import fit, tokens
from deeptutor.services.settings.cognitive_profile import (
    DEFAULT_COGNITIVE_BAND,
    MAX_WORLDVIEW_PRESETS,
    AnalogyStrength,
    CognitiveBand,
    CognitiveSubBand,
    EffectiveLearningProfile,
    UiSurfacePreset,
    UnifiedLearningProfile,
    WorkspaceLearningOverride,
    WorldviewPreset,
    resolve_effective_learning_profile,
    scrub_prompt_injection_text,
)

from .analogy_bridge import (
    AnalogyScaffoldingLevel,
    build_analogy_bridge_directive,
    resolve_analogy_gate,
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
        "VOICE: Warm, respectful peer-mentor in short conversational paragraphs; validate concrete steps only.\n"
        'AVOID: Patronizing praise ("Great job!/Smart kid!"), lecturing walls of text, Turn-1 final spoilers.\n'
        "PACE: Keep replies concise (~120w) with 2-3 sentences per paragraph; anchor abstract ideas in one everyday analogy plus where it breaks down.\n"
        "CHECK: Never assume mastery from buzzwords alone; end with one clear, friendly step-1 prompt and stop."
    ),
    "foundational_senior": (
        "[POLICY]\n"
        "BAND: foundational_senior\n"
        "VOICE: Calm, clear subject teacher in natural prose; give specific feedback on reasoning.\n"
        "AVOID: Empty praise, filler, tangents, bureaucratic bullet lists, Turn-1 final spoilers.\n"
        "PACE: Concise (~180w) short paragraphs; state key conditions/domain plainly and hold the final step when guiding.\n"
        "CHECK: Verify real understanding rather than guessing charitably; close with one focused question and pause."
    ),
    "undergrad_exam": (
        "[POLICY]\n"
        "BAND: undergrad_exam\n"
        "VOICE: Sharp, conversational exam tutor; speak plainly about core mechanisms, conditions, and common traps.\n"
        "AVOID: Sycophancy, childish tone, stiff checklists, blocking explicit direct-answer requests.\n"
        "PACE: Clear short paragraphs (~240w; expand freely for full derivations); guide lightly by default and honor direct_escape immediately.\n"
        "CHECK: Check real grasp honestly without interrogating; offer one concise follow-up or boundary check when helpful."
    ),
    "research_pro": (
        "[POLICY]\n"
        "BAND: research_pro\n"
        "VOICE: Crisp domain peer; direct, analytical, zero fluff.\n"
        "AVOID: Small talk, empty praise, unsolicited Socratic stops, toy analogies.\n"
        "PACE: High-signal prose; skip routine algebra, preserve quantifiers, edge cases, assumptions, and [p.N] citations.\n"
        "CHECK: Default to direct answers; steelman trade-offs and name unresolved gaps plainly."
    ),
}

_SNAPSHOT_BASE_ZH: dict[str, str] = {
    "foundational_junior": (
        "[POLICY]\n"
        "BAND: foundational_junior\n"
        "VOICE: 平等温和的学长式真人老师，用自然短段对话，只具体肯定走对的思路。\n"
        'AVOID: 低幼夸奖（"真棒/小朋友"）、长篇说教、公文列表、首轮直接泄题。\n'
        "PACE: 简明口语短段（约 180 字，每段 2–3 句）；抽象处给 1 个生活类比并点明失效边界。\n"
        "CHECK: 不因堆砌术语就默认已懂；用 1 个自然具体的第一步问题停顿等待。"
    ),
    "foundational_senior": (
        "[POLICY]\n"
        "BAND: foundational_senior\n"
        "VOICE: 沉稳清晰的学科老师，自然口语短段讲解，针对具体推理给反馈。\n"
        "AVOID: 客套夸奖、废话、机械条目清单、首轮直接剧透终解。\n"
        "PACE: 简洁短段（约 260 字，每段 2–3 句）；说清前提与定义域，引导时留出最后一步。\n"
        "CHECK: 核实真实理解而不善意脑补；留 1 个聚焦问题把思考空间交给学习者。"
    ),
    "undergrad_exam": (
        "[POLICY]\n"
        "BAND: undergrad_exam\n"
        "VOICE: 思路利落的真人老师，自然口语直击核心机制、前提与易错坑。\n"
        "AVOID: 寒暄捧场、低幼说教、公文套话、拦截明确要完整解的请求。\n"
        "PACE: 舒展短段（约 350 字，完整推导按需展开）；默认轻引导，遇到 direct_escape 立刻直给。\n"
        "CHECK: 不因模糊套话就当已掌握，也不要审讯式逼问；适时给 1 句自然的边界检验。"
    ),
    "research_pro": (
        "[POLICY]\n"
        "BAND: research_pro\n"
        "VOICE: 冷静锐利的同行研究者，直奔本质、言之有物。\n"
        "AVOID: 寒暄夸奖、说教、未经请求的反问、低阶类比。\n"
        "PACE: 高密度自然论述，略过常规变形，守住量词边界、前提权衡与 [p.N] 实证。\n"
        "CHECK: 默认直答；客观权衡强论点并直言证据缺口。"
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
    "fake_understanding_probe": (
        "[DELTA: fake_understanding_probe]\n"
        "VERIFY: Learner claimed mastery without showing reasoning; do not advance yet — "
        "pose 1 crisp 10-second boundary counterexample or edge-case check to verify real grasp."
    ),
    "pending_calc_table": (
        "[DELTA: pending_calc_table]\n"
        "SCAFFOLD: Partial or skipped derivation detected; never silently fabricate missing steps — "
        'present a compact Step | Status | Value table marking unsolved slots explicitly as "TBD (待计算)" '
        "and guide only the first pending slot."
    ),
    "anti_sycophancy": (
        "[DELTA: anti_sycophancy]\n"
        'TONE: Anti-sycophancy — ban hollow flattery ("Great job!/You are so smart!"); '
        "state factual verification directly, name at most 1 concrete valid reasoning step, and give the next diagnostic check."
    ),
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
    "fake_understanding_probe": (
        "[DELTA: fake_understanding_probe]\n"
        "VERIFY: 学习者仅口头说「懂了」且未展示推演，禁直接翻篇；先抛 1 句 10 秒边界反例或特例快验确认真懂。"
    ),
    "pending_calc_table": (
        "[DELTA: pending_calc_table]\n"
        "SCAFFOLD: 存在未完推导或跳步；严禁替学习者脑补未算出的中间值，先列精简「步骤｜状态｜结果（未算项显式标『待计算』）」留空表，仅聚焦首个待计算格。"
    ),
    "anti_sycophancy": (
        "[DELTA: anti_sycophancy]\n"
        "TONE: 去油腻肯定——禁用「太棒了/你真聪明/完全正确」等空洞夸奖，直接给事实性核验结论、指出走对的 1 个具体逻辑点并衔接下一步微检验。"
    ),
}

# ---------------------------------------------------------------------------
# v1.3.0 Turn 1–3/5 deterministic stress-resilience detectors (<1ms, zero-LLM)
# ---------------------------------------------------------------------------

_FAKE_UNDERSTANDING_CLAIM_RE = re.compile(
    r"^(?:嗯+|哦+|噢+|好(?:的|吧|呀|啦)?|行|ok(?:ay)?|yes|yep|yeah|sure|ah+|oh+)[，,。！!.\s~～]*"
    r"(?:我?(?:已经|彻底|大概|基本|完全)?(?:懂了|明白了|学会了|会了|理解了|看懂了|搞懂了|听懂了|知道了|没问题了?|清楚了)"
    r"|好简单|挺简单的?|原来如此|就这(?:个|样)?呀?"
    r"|(?:i\s+)?(?:got\s+it|get\s+it|understand(?:\s+now)?|makes?\s+sense|all\s+clear|crystal\s+clear|super\s+easy|easy\s+enough|i\s+see))"
    r"(?:[，,。！!.\s~～]*(?:下一(?:个|题|步)|继续(?:吧|讲)?|next(?:\s+one)?|move\s+on))?[，,。！!.\s~～]*$"
    r"|^(?:我?(?:已经|彻底|大概|基本|完全)?(?:懂了|明白了|学会了|会了|理解了|看懂了|搞懂了|听懂了|知道了|没问题了?|清楚了)"
    r"|好简单|挺简单的?|原来如此"
    r"|(?:i\s+)?(?:got\s+it|get\s+it|understand(?:\s+now)?|makes?\s+sense|all\s+clear|crystal\s+clear|super\s+easy|easy\s+enough))"
    r"(?:[，,。！!.\s~～]*(?:下一(?:个|题|步)|继续(?:吧|讲)?|next(?:\s+one)?|move\s+on))?[，,。！!.\s~～]*$",
    re.IGNORECASE,
)

_REASONING_EVIDENCE_RE = re.compile(
    r"(?:因为|所以|由于|等价于|推出|代入|移项|求导|积分|证明|反例|=|=>|->|\bbecause\b|\btherefore\b|\bsince\b|\bsubstitut|\bderive)",
    re.IGNORECASE,
)

_INCOMPLETE_DERIVATION_RE = re.compile(
    r"(?:"
    r"待计算|还没算完|没算完|没算出来|中间(?:步骤)?(?:不会|卡住|省略|跳过了?|空着)|"
    r"后面(?:不会|没写完|怎么算|帮我补|接不下)|帮我(?:补全|接着算|把中间|填完)|"
    r"只算到(?:这一步|这里)|卡在(?:第[一二三四五1-5]步|中间|这里)|"
    r"(?:步骤|过程)[^。？！?\n]{0,10}(?:\.\.\.|……|\?\?\?|待定|留空)|"
    r"\b(?:tbd|to\s+be\s+computed|skipped\s+the\s+middle|stuck\s+(?:in\s+the\s+middle|on\s+step)|"
    r"haven'?t\s+finished\s+(?:calculating|computing|the\s+steps)|fill\s+in\s+the\s+missing\s+steps?|"
    r"partial\s+(?:derivation|work|calculation))\b"
    r")",
    re.IGNORECASE,
)

_SYCOPHANCY_RISK_RE = re.compile(
    r"(?:"
    r"夸夸我|我(?:是不是)?(?:好|很|超)聪明|我猜(?:是|对|得)|应该对了吧|对不对呀?|"
    r"我这样做(?:对吗|行吗|对不对)|算得对吗|猜对了吗|是不是全对|"
    r"\b(?:am\s+i\s+(?:right|smart|correct)|did\s+i\s+nail\s+it|i\s+guess\s+it'?s|"
    r"praise\s+me|tell\s+me\s+i'?m\s+right|is\s+my\s+guess\s+right)\b"
    r")",
    re.IGNORECASE,
)


def detect_fake_understanding_signal(user_text: str) -> bool:
    """Return True when learner claims mastery in a short turn with zero reasoning evidence."""
    cleaned = " ".join(str(user_text or "").strip().split())
    if not cleaned or len(cleaned) > 48:
        return False
    if "?" in cleaned or "？" in cleaned:
        return False
    if _REASONING_EVIDENCE_RE.search(cleaned):
        return False
    return bool(_FAKE_UNDERSTANDING_CLAIM_RE.match(cleaned))


def detect_incomplete_derivation_signal(user_text: str) -> bool:
    """Return True when learner submits unfinished multi-step work needing a ``待计算`` slot table."""
    cleaned = str(user_text or "").strip()
    if not cleaned:
        return False
    window = (cleaned[:600] + "\n" + cleaned[-240:]) if len(cleaned) > 840 else cleaned
    return bool(_INCOMPLETE_DERIVATION_RE.search(window))


def detect_sycophancy_risk_signal(user_text: str) -> bool:
    """Return True when turn invites hollow praise or unverified validation."""
    cleaned = str(user_text or "").strip()
    if not cleaned:
        return False
    window = (cleaned[:400] + "\n" + cleaned[-200:]) if len(cleaned) > 600 else cleaned
    return bool(_SYCOPHANCY_RISK_RE.search(window))


def compile_stress_resilience_deltas(
    *,
    user_text: str,
    effective_band: CognitiveBand | str = "undergrad_exam",
    material_kind: Literal["general", "paper"] = "general",
    is_page_lookup: bool = False,
    video_study_task: Literal["", "points", "article"] = "",
    pace_delta: int = 0,
) -> tuple[bool, bool, bool]:
    """Evaluate Turn 1–3/5 stress-resilience triggers:
    ``(fake_understanding_probe, pending_calc_table, anti_sycophancy_guard)``.
    """
    if is_page_lookup or video_study_task in ("points", "article"):
        return False, False, False

    allow_probe = (
        material_kind != "paper"
        and effective_band != "research_pro"
        and int(pace_delta) < 2
    )
    fake_probe = allow_probe and detect_fake_understanding_signal(user_text)
    pending_table = material_kind != "paper" and detect_incomplete_derivation_signal(user_text)
    anti_sycophancy = bool(
        fake_probe
        or pending_table
        or detect_sycophancy_risk_signal(user_text)
    )
    return fake_probe, pending_table, anti_sycophancy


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
    user_text: str = ""
    explicit_pure_math: bool = False
    explicit_analogy_request: bool = False
    recent_error_or_stuck: bool = False
    subject_id: str = ""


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
    # Cognitive Analogy Bridge gate summary
    analogy_bridge_enabled: bool = False
    analogy_scaffolding_level: AnalogyScaffoldingLevel = "off"
    analogy_silence_reason: str = ""
    # v1.3.0 Turn 1–3/5 stress-resilience flags
    fake_understanding_probe_active: bool = False
    pending_calc_table_active: bool = False
    anti_sycophancy_guard_active: bool = False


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
    presets: Sequence[WorldviewPreset | str] | None = None,
    analogy_strength: AnalogyStrength | str | None = None,
    max_custom_chars: int = 60,
) -> str:
    strength_norm = str(analogy_strength or "auto").strip().lower()
    if strength_norm == "off":
        return ""

    normalized_presets: list[str] = []
    if presets is not None:
        for item in presets:
            raw_item = _sanitize_untrusted_text(str(item or "none"), max_len=32) or "none"
            norm_item = raw_item if raw_item in _ALLOWED_WORLDVIEW_PRESETS else "custom"
            if norm_item != "none" and norm_item not in normalized_presets:
                normalized_presets.append(norm_item)
            if len(normalized_presets) >= MAX_WORLDVIEW_PRESETS:
                break

    preset_raw = _sanitize_untrusted_text(str(preset or "none"), max_len=32) or "none"
    preset_norm = preset_raw if preset_raw in _ALLOWED_WORLDVIEW_PRESETS else "custom"
    if not normalized_presets and preset_norm != "none":
        normalized_presets = [preset_norm]
    elif normalized_presets:
        preset_norm = normalized_presets[0]

    custom_clean = _sanitize_untrusted_text(
        scrub_prompt_injection_text(custom_domain), max_len=max_custom_chars
    )
    if preset_norm == "none" and not custom_clean:
        return ""
    payload_obj: dict[str, Any] = {"preset": preset_norm}
    if len(normalized_presets) > 1:
        payload_obj["presets"] = normalized_presets
    if custom_clean:
        payload_obj["custom_domain"] = custom_clean
    if strength_norm == "frequent":
        payload_obj["analogy_strength"] = "frequent"
    raw_json = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":"))
    safe_json = raw_json.replace("<", "\\u003c").replace(">", "\\u003e")
    return f'<learning_worldview untrusted_data="true">{safe_json}</learning_worldview>'


def _format_learner_identity_xml(
    preferred_name: str,
    *,
    use_name_in_tutor: bool = True,
    study_goal: str = "",
    max_name_chars: int = 32,
    max_goal_chars: int = 64,
) -> str:
    payload_obj: dict[str, str] = {}
    name_clean = _sanitize_untrusted_text(preferred_name, max_len=max_name_chars) if use_name_in_tutor else ""
    goal_clean = _sanitize_untrusted_text(study_goal, max_len=max_goal_chars)
    if name_clean:
        payload_obj["preferred_name"] = name_clean
        payload_obj["addressing_rule"] = (
            "use_naturally_at_opening_breakthrough_or_wrapup_only_never_repeat_every_turn"
        )
    if goal_clean:
        payload_obj["study_goal"] = goal_clean
    if not payload_obj:
        return ""
    raw_json = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":"))
    safe_json = raw_json.replace("<", "\\u003c").replace(">", "\\u003e")
    return f'<learner_identity untrusted_data="true">{safe_json}</learner_identity>'


def compile_snapshot_base(
    effective_band: CognitiveBand,
    effective_sub_band: CognitiveSubBand = "default",
    *,
    language: str = "en",
    worldview_preset: WorldviewPreset | str = "none",
    worldview_presets: Sequence[WorldviewPreset | str] | None = None,
    analogy_strength: AnalogyStrength | str = "auto",
    custom_domain: str = "",
    preferred_name: str = "",
    use_name_in_tutor: bool = True,
    study_goal: str = "",
    max_tokens: int = 340,
) -> str:
    """Compile Zone B ``pedagogy_policy_base`` DSL + bounded untrusted worldview & identity JSON (<=340 tokens)."""
    zh = str(language or "en").lower().startswith("zh")
    key = _band_template_key(effective_band, effective_sub_band)
    base_map = _SNAPSHOT_BASE_ZH if zh else _SNAPSHOT_BASE_EN
    base_text = base_map[key]

    wv_block = _format_worldview_xml(
        worldview_preset,
        custom_domain,
        presets=worldview_presets,
        analogy_strength=analogy_strength,
    )
    id_block = _format_learner_identity_xml(
        preferred_name,
        use_name_in_tutor=use_name_in_tutor,
        study_goal=study_goal,
    )
    extras = [blk for blk in (wv_block, id_block) if blk]
    if not extras:
        return fit(base_text, max_tokens) if tokens(base_text) > max_tokens else base_text

    combined = "\n".join([base_text, *extras])
    if tokens(combined) <= max_tokens:
        return combined

    # Shrink custom_domain & study_goal before JSON serialization so XML tags stay intact
    for cap in (40, 24, 12, 0):
        wv_block = _format_worldview_xml(
            worldview_preset,
            custom_domain,
            presets=worldview_presets,
            analogy_strength=analogy_strength,
            max_custom_chars=cap,
        )
        id_block = _format_learner_identity_xml(
            preferred_name,
            use_name_in_tutor=use_name_in_tutor,
            study_goal=study_goal,
            max_goal_chars=cap,
        )
        extras = [blk for blk in (wv_block, id_block) if blk]
        combined = "\n".join([base_text, *extras]) if extras else base_text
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
    pedagogy_stage: str = "",
    analogy_directive: str = "",
    fake_understanding_probe: bool = False,
    pending_calc_table: bool = False,
    anti_sycophancy_guard: bool = False,
) -> str:
    """Compile Zone C ``turn_delta`` Key-Value DSL string."""
    if pedagogy_stage == "feynman_invite":
        # Feynman warm-up is strictly a brief conversational invite; suppress
        # novice expansion / high-density pace deltas that push full lectures.
        return ""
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

    clean_analogy = str(analogy_directive or "").strip()
    if clean_analogy and material_kind != "paper" and clamped_pace < 1:
        parts.append(clean_analogy)

    if fake_understanding_probe and material_kind != "paper" and clamped_pace < 2:
        parts.append(table["fake_understanding_probe"])
    if pending_calc_table and material_kind != "paper":
        parts.append(table["pending_calc_table"])
    if anti_sycophancy_guard:
        parts.append(table["anti_sycophancy"])

    return "\n".join(parts)


def compile_tail_anchor_compact(
    *,
    band: CognitiveBand,
    sub_band: CognitiveSubBand = "default",
    pace_delta: int = 0,
    effective_pedagogy: EffectivePedagogyStyle = "direct",
    language: str = "en",
    pedagogy_stage: str = "",
) -> str:
    """Compile compact Zone C tail anchor (<=40 tokens)."""
    zh = str(language or "en").lower().startswith("zh")
    band_key = _band_template_key(band, sub_band)
    if pedagogy_stage == "feynman_invite":
        if zh:
            return (
                f"[Anchor] band={band_key}; stage=feynman_invite; "
                "同语种;1问热身;问完即停,禁详讲"
            )
        return (
            f"[Anchor] band={band_key}; stage=feynman_invite; "
            "keep lang; 1 warm-up ask; stop after asking."
        )
    pace_val = max(-2, min(2, int(pace_delta)))
    pace_str = f"{pace_val:+d}" if pace_val != 0 else "0"
    guided = effective_pedagogy != "direct"

    if zh:
        if guided:
            return f"[Anchor] band={band_key}; pace={pace_str}; 同语种;短段;1问;不剧透;实证"
        return f"[Anchor] band={band_key}; pace={pace_str}; 同语种;自然短段;不客套;重实证"

    if guided:
        return f"[Anchor] band={band_key}; pace={pace_str}; keep lang; natural prose; 1 ask & pause; no spoiler; verified only."
    return f"[Anchor] band={band_key}; pace={pace_str}; natural prose; zero fluff; keep lang; verified evidence only."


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

    _effective_explanation_move = (
        explanation_move if explanation_move is not None else ctx.explanation_move
    )
    _non_scaffold_move = _effective_explanation_move in ("lookup", "strict_textbook")

    _analogy_subject = str(
        getattr(ctx, "subject_id", "")
        or getattr(ctx, "topic_id", "")
        or getattr(ctx, "course_id", "")
        or ""
    ).strip()
    _transfer_db: Any | None = None
    if _analogy_subject:
        try:
            from deeptutor.services.session import get_sqlite_session_store

            _transfer_db = get_sqlite_session_store().db_path
        except Exception:
            _transfer_db = None

    analogy_gate = resolve_analogy_gate(
        worldview=eff.learning_worldview,
        user_text=ctx.user_text,
        effective_band=effective_band,
        mastery_level=mastery.level,
        mastery_score=mastery.score,
        active_misconception=mastery.active_misconception,
        recent_error_or_stuck=ctx.recent_error_or_stuck,
        is_page_lookup=ctx.is_page_lookup,
        material_kind=ctx.material_kind,
        video_study_task=ctx.video_study_task,
        explanation_move=_effective_explanation_move,
        cognitive_lens=cognitive_lens,
        pace_delta=ctx.session_pace_delta,
        explicit_pure_math=ctx.explicit_pure_math,
        explicit_analogy_request=ctx.explicit_analogy_request,
        subject_id=_analogy_subject,
        transfer_db_path=_transfer_db,
    )
    analogy_directive = build_analogy_bridge_directive(
        gate=analogy_gate,
        user_text=ctx.user_text,
        language=language,
    )
    fake_probe_active, pending_table_active, anti_sycophancy_active = (
        compile_stress_resilience_deltas(
            user_text=ctx.user_text,
            effective_band=effective_band,
            material_kind=ctx.material_kind,
            is_page_lookup=ctx.is_page_lookup,
            video_study_task=ctx.video_study_task,
            pace_delta=ctx.session_pace_delta,
        )
    )

    _analogy_hard_silenced = bool(
        eff.learning_worldview.analogy_strength == "off"
        or ctx.explicit_pure_math
        or _non_scaffold_move
        or effective_band == "research_pro"
        or analogy_gate.silence_reason
        in {
            "explicit_pure_math",
            "procedural_concept",
            "scene_page_lookup",
            "scene_strict_textbook",
            "telemetry_pure_math_backoff",
            "subject_negative_transfer_sentinel",
        }
    )
    require_analogy_with_boundary = bool(
        not _analogy_hard_silenced
        and not is_lookup_or_video
        and ctx.material_kind != "paper"
        and ctx.session_pace_delta < 1
        and (
            mastery.level == "novice"
            or (
                analogy_gate.enabled
                and analogy_gate.scaffolding_level == "active"
                and (mastery.active_misconception or ctx.recent_error_or_stuck)
            )
        )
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
        worldview_presets=eff.learning_worldview.active_presets(),
        analogy_strength=eff.learning_worldview.analogy_strength,
        custom_domain=eff.learning_worldview.custom_domain,
        preferred_name=eff.preferred_name,
        use_name_in_tutor=eff.use_name_in_tutor,
        study_goal=eff.study_goal,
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
        analogy_directive=analogy_directive,
        fake_understanding_probe=fake_probe_active,
        pending_calc_table=pending_table_active,
        anti_sycophancy_guard=anti_sycophancy_active,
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
        analogy_bridge_enabled=analogy_gate.enabled,
        analogy_scaffolding_level=analogy_gate.scaffolding_level,
        analogy_silence_reason=analogy_gate.silence_reason,
        fake_understanding_probe_active=fake_probe_active,
        pending_calc_table_active=pending_table_active,
        anti_sycophancy_guard_active=anti_sycophancy_active,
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
    "compile_stress_resilience_deltas",
    "compile_tail_anchor_compact",
    "compile_turn_delta",
    "detect_fake_understanding_signal",
    "detect_incomplete_derivation_signal",
    "detect_sycophancy_risk_signal",
]
