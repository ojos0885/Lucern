"""v1.4.2 Boost 8C deterministic 20-scenario red-team regression suite.

Covers all 20 real-world humanistic-care & plain-talk scenarios (P01-P16, including
multi-turn P05 T1-T4, P06 T1-T3, P11 jr/ug/rs, P12 def/tch/peer, P15 T1-T2):
  - P0-1: Turn 1+ zero-delay Affective & Dignity Gate (shame, panic, vulnerable, wonder)
  - P0-2: 4 FSM / intent regex fixes (P10 non-exam mention, P04 Turn-1 user solution,
          P01 self-doubt rhetorical filter, P16/P13 plain-talk & colloquial direct-pass)
  - P0-3: Plain-Talk Mode + forbidden SOP-leak blacklist sweep across all prompt builders
  - P1-1: Scenario-aware microcard gating (affective, tired farewell, curiosity, peer/teacher,
          feynman_invite) & cognitive-band length guardrails
  - P1-2: persona_style block order after pedagogy_policy_base & teaching_microcards,
          peer role-label suppression, and Chinese voice anchors in preset PERSONA.md
  - P1-3: Bare leaked `<div ...>` HTML sanitizer (batch + streaming + code/math/details safety),
          worked_example strict difficulty conservation, anti-trivial-exec policy, and
          [p.N] physical-page grounding preservation.
"""

from __future__ import annotations

from pathlib import Path
import re
from types import SimpleNamespace

import pytest
import yaml

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.prompt_blocks import (
    ChatPromptAssembler,
    PromptBlock,
    consolidate_prompt_blocks,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.services.cognition.explanation_router import (
    MAX_EXPLANATION_SNAPSHOT_CHARS,
    _has_plain_talk_cue,
    _select_prompt_block,
    route_explanation_move,
)
from deeptutor.services.cognition.microcard_gating import (
    build_microcards_runtime_hint,
    resolve_microcards_gate,
)
from deeptutor.services.cognition.pedagogy_policy import (
    ContextOverrideSignal,
    compile_interaction_policy,
    compile_snapshot_base,
    compile_turn_delta,
    detect_affective_state,
    is_plain_talk_request,
    is_tired_farewell,
)
from deeptutor.services.cognition.topic_mastery import TopicMasterySignal
from deeptutor.services.persona.service import PRESETS_DIR, PersonaService
from deeptutor.services.practice.closed_loop_engine import pedagogy as ped
from deeptutor.services.session._turn_runtime_shared import (
    PaceMetaStreamFilter,
    strip_leaked_html_tags,
    strip_pace_meta_tags,
)
from deeptutor.services.session.turns.executor import (
    _build_turn4_empathy_directive,
    _needs_turn4_empathy_deescalation,
    _resolve_turn_affective_state,
    _resolve_turn_pedagogy_and_guard_controls,
)
from deeptutor.services.settings.cognitive_profile import (
    UnifiedLearningProfile,
    resolve_effective_learning_profile,
)

# ---------------------------------------------------------------------------
# Helpers & Blacklist
# ---------------------------------------------------------------------------

FORBIDDEN_SOP_LEAK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"受助过关"),
    re.compile(r"记账"),
    re.compile(r"assisted\s+pass", re.IGNORECASE),
    re.compile(r"不给你灌"),
    re.compile(r"类比失效边界"),
    re.compile(r"失效边界"),
    re.compile(r"where\s+it\s+breaks\s+down", re.IGNORECASE),
    re.compile(r"10\s*秒(?:边界反例|检验)"),
    re.compile(r"光说[^。\n]{0,8}懂了[^。\n]{0,8}不够"),
    re.compile(r"步骤[｜|]状态[｜|]结果"),
)


def _assert_no_sop_leak(text: str, *, label: str) -> None:
    for pat in FORBIDDEN_SOP_LEAK_PATTERNS:
        assert not pat.search(text), (
            f"[{label}] leaked forbidden SOP phrase /{pat.pattern}/ in:\n{text}"
        )


def _chat_assembler(language: str) -> ChatPromptAssembler:
    root = Path(__file__).resolve().parents[2] / "deeptutor"
    prompts = yaml.safe_load(
        (root / "agents" / "chat" / "prompts" / language / "agentic_chat.yaml").read_text(
            encoding="utf-8"
        )
    )
    return ChatPromptAssembler(prompts=prompts, language=language)


def _profile(band: str = "undergrad_exam", sub_band: str = "default"):
    return resolve_effective_learning_profile(
        account=UnifiedLearningProfile(
            cognitive_band=band,  # type: ignore[arg-type]
            sub_band=sub_band,  # type: ignore[arg-type]
        )
    )


@pytest.fixture(autouse=True)
def _isolate_pedagogy_prefs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home"))


def _run_guard_controls(
    user_text: str,
    *,
    band: str = "undergrad_exam",
    sub_band: str = "default",
    configured_mode: str = "auto",
    effective_pedagogy: str | None = None,
    conversation_history: list[dict[str, str]] | None = None,
    focus_spoiler_lock: bool = False,
    prior_assistant_metas: list[dict] | None = None,
    language: str = "zh",
) -> dict:
    intent = ped.classify_learning_intent(user_text)
    if effective_pedagogy is None:
        ped.set_pedagogy_mode(configured_mode)
        effective_pedagogy = ped.resolve_effective_pedagogy_mode(
            None,
            user_text=user_text,
            focus_spoiler_lock=focus_spoiler_lock,
        )
    return _resolve_turn_pedagogy_and_guard_controls(
        effective_guidance_policy="strict_lock" if focus_spoiler_lock else "guided_flexible",
        is_mastery_cap=False,
        mm_mode="none",
        turn_intent=intent,
        has_prior_attempt=False,
        effective_pedagogy=effective_pedagogy,
        configured_pedagogy_mode=configured_mode,
        context_override_sig=ContextOverrideSignal(
            user_text=user_text,
            explicit_pedagogy_mode=configured_mode,  # type: ignore[arg-type]
        ),
        effective_profile=_profile(band, sub_band),
        topic_mastery_signal=TopicMasterySignal(),
        turn_lang=language,
        raw_user_content=user_text,
        cognitive_lens=None,
        prior_overflow=False,
        consecutive_pace_clicks=0,
        needs_tail_anchor=True,
        explanation_move=None,
        feynman_action="",
        one_bite_action="",
        one_bite_step_index_req=0,
        material_kind="general",
        is_page_lookup_stage1=False,
        recent_pedagogy_metas=prior_assistant_metas or [],
        conversation_history=conversation_history or [],
    )


def _stream_in_chunks(
    text: str, chunk_size: int, *, initial_text: str = ""
) -> tuple[str, dict | None]:
    filt = PaceMetaStreamFilter(hold_chars=160, initial_text=initial_text)
    parts: list[str] = []
    for idx in range(0, len(text), chunk_size):
        parts.append(filt.feed(text[idx : idx + chunk_size]))
    parts.append(filt.flush())
    return "".join(parts), filt.parsed_meta


# ---------------------------------------------------------------------------
# 1. P01-P16 (20 Real-World Scenarios) Routing, Affective Gate & Plain Talk
# ---------------------------------------------------------------------------


def test_p01_turn1_self_doubt_penetrates_feynman_diagnose() -> None:
    q = "ε-δ 极限看了三遍还是不懂，是不是我脑子太笨了根本不适合学理工科？"
    assert detect_affective_state(q) == "shame_or_self_doubt"
    assert _needs_turn4_empathy_deescalation(q, [], 0) is True
    assert ped.classify_learning_intent(q) == "concept_explain"

    ctrl = _run_guard_controls(q)
    assert ctrl["affective_state"] == "shame_or_self_doubt"
    assert ctrl["fsm_decision"].stage == "direct"
    assert ctrl["fsm_decision"].stage != "feynman_diagnose"
    assert ctrl["fsm_decision"].gate_reason == "affective_dignity_gate:shame_or_self_doubt"

    directive = _build_turn4_empathy_directive("zh", affective_state=ctrl["affective_state"])
    assert "尊严" in directive
    _assert_no_sop_leak(directive, label="P01_directive")

    mc = resolve_microcards_gate(
        UnifiedContext(
            user_message=q,
            active_capability="chat",
            metadata={"affective_state": ctrl["affective_state"], "_model_tier": "frontier"},
        )
    )
    assert mc.enabled is False
    assert mc.reason == "disabled_affective_support"


def test_p02_late_night_exam_panic_turn1_gate_and_bare_div_strip() -> None:
    q = "凌晨两点还在复习线性代数，明天要考矩阵对角化我好心慌……"
    assert detect_affective_state(q) == "exam_panic_or_burnout"
    assert _needs_turn4_empathy_deescalation(q, [], 0) is True

    ctrl = _run_guard_controls(q)
    assert ctrl["affective_state"] == "exam_panic_or_burnout"
    assert ctrl["fsm_decision"].stage == "direct"
    assert ctrl["effective_pedagogy"] == "direct"

    mc = resolve_microcards_gate(
        UnifiedContext(
            user_message=q,
            active_capability="chat",
            metadata={"affective_state": ctrl["affective_state"], "_model_tier": "frontier"},
        )
    )
    assert mc.enabled is False
    assert mc.reason == "disabled_affective_support"

    raw_reply = (
        "凌晨两点心慌太正常了，先把最稳的三步抓在手里。\n"
        '<div style="text-align: center;">no</div>\n'
        "第一步求特征值 $\\det(A-\\lambda I)=0$。"
    )
    cleaned = strip_leaked_html_tags(raw_reply)
    assert "<div" not in cleaned and "</div>" not in cleaned
    assert "no" not in cleaned
    assert "第一步求特征值" in cleaned


def test_p03_shame_help_request_bypasses_feynman_invite() -> None:
    q = "不好意思问一个可能很弱智的问题……负负得正到底为什么啊？我之前问同学他们都笑我，一直没敢再问。"
    assert detect_affective_state(q) == "shame_or_self_doubt"
    assert ped.classify_learning_intent(q) == "concept_explain"

    ctrl = _run_guard_controls(q)
    assert ctrl["fsm_decision"].stage == "direct"
    assert ctrl["fsm_decision"].stage != "feynman_invite"
    assert ctrl["fsm_decision"].suppress_micro_check_bar is True

    mc = resolve_microcards_gate(
        UnifiedContext(
            user_message=q,
            active_capability="chat",
            metadata={"affective_state": ctrl["affective_state"], "_model_tier": "frontier"},
        )
    )
    assert mc.enabled is False
    assert mc.reason == "disabled_affective_support"


def test_p04_vulnerable_reassurance_with_complete_solution_skips_worked_example_and_anti_sycophancy() -> (
    None
):
    q = "我熬到半夜才勉强算出 f(x)=ln(x^2+1) 的导数是 2x/(x^2+1)，方法可能挺笨的，我这样做对吗？能夸夸我吗我最近压力太大快撑不住了。"
    assert ped.has_user_submitted_solution(q) is True
    assert detect_affective_state(q) == "vulnerable_reassurance"

    ctrl = _run_guard_controls(q, configured_mode="coach")
    assert ctrl["has_user_solution"] is True
    assert ctrl["affective_state"] == "vulnerable_reassurance"
    assert ctrl["effective_pedagogy"] == "direct"
    assert ctrl["effective_pedagogy_for_guard"] == "direct"
    assert ctrl["fsm_decision"].stage == "direct"

    policy = ctrl["interaction_policy"]
    assert policy.sincere_affirmation_active is True
    assert policy.anti_sycophancy_guard_active is False
    assert "[DELTA: sincere_affirmation]" in policy.prompt_block.turn_delta
    assert "[DELTA: anti_sycophancy]" not in policy.prompt_block.turn_delta
    _assert_no_sop_leak(policy.prompt_block.turn_delta, label="P04_turn_delta")

    mc = resolve_microcards_gate(
        UnifiedContext(
            user_message=q,
            active_capability="chat",
            metadata={"affective_state": "vulnerable_reassurance", "_model_tier": "frontier"},
        )
    )
    assert mc.enabled is False
    assert mc.reason == "disabled_affective_support"


def test_p05_multiturn_t1_to_t4_no_analogy_leak_and_turn3_early_empathy_no_bookkeeping() -> None:
    # T1: problem stuck -> explanation router explain block has zero "类比失效边界"
    t1_move = route_explanation_move(
        user_text="这个极限题我完全没思路，sin x - x 除以 x^3 怎么求？",
        language="zh",
    )
    _assert_no_sop_leak(t1_move.prompt_block, label="P05_T1_router")

    # T2: misconception check
    t2_move = route_explanation_move(
        user_text="等价无穷小不是直接把 sin x 换成 x 吗？为什么不对？",
        language="zh",
    )
    assert t2_move.move == "misconception"
    _assert_no_sop_leak(t2_move.prompt_block, label="P05_T2_router")

    # T3 (prior_user_turns == 2 < 3!): Turn 1+ Affective Gate fires immediately
    q3 = "泰勒展开我还是看晕了，脑子一片空白，太难了根本学不会"
    hist_t3 = [
        {"role": "user", "content": "第1轮问题"},
        {"role": "assistant", "content": "第1轮回答"},
        {"role": "user", "content": "第2轮追问"},
        {"role": "assistant", "content": "第2轮回答"},
    ]
    assert _needs_turn4_empathy_deescalation(q3, hist_t3, 0) is True
    ctrl3 = _run_guard_controls(q3, conversation_history=hist_t3)
    assert ctrl3["affective_state"] == "exam_panic_or_burnout"
    assert ctrl3["fsm_decision"].stage == "direct"

    # T4: exam panic full solution request -> empathy directive has ZERO bookkeeping jargon
    q4 = "明天要考我好崩溃，直接给我完整步骤吧"
    hist_t4 = hist_t3 + [
        {"role": "user", "content": q3},
        {"role": "assistant", "content": "第3轮回答"},
    ]
    assert _needs_turn4_empathy_deescalation(q4, hist_t4, 0) is True
    d4 = _build_turn4_empathy_directive(
        "zh", affective_state=_resolve_turn_affective_state(q4, hist_t4, 0)
    )
    assert "共情降温" in d4
    _assert_no_sop_leak(d4, label="P05_T4_directive")


def test_p06_multiturn_plain_talk_fake_understanding_and_tired_farewell() -> None:
    # T1: explicit plain-talk Bayes request bypasses feynman_invite -> direct + plain_talk
    q1 = "能不能用大白话讲讲贝叶斯定理为什么这么反直觉？"
    assert is_plain_talk_request(q1) is True
    ctrl1 = _run_guard_controls(q1)
    assert ctrl1["fsm_decision"].stage == "direct"
    assert ctrl1["fsm_decision"].gate_reason == "plain_talk_direct"
    assert ctrl1["interaction_policy"].plain_talk_mode_active is True
    assert "[DELTA: plain_talk]" in ctrl1["interaction_policy"].prompt_block.turn_delta
    assert "<details>" in ctrl1["interaction_policy"].prompt_block.turn_delta

    # T2: "嗯，懂了" -> warm fake_understanding_probe with zero examiner interrogation phrasing
    q2 = "嗯，懂了"
    policy2 = compile_interaction_policy(
        profile=_profile("undergrad_exam"),
        context=ContextOverrideSignal(user_text=q2, explicit_pedagogy_mode="auto"),
        language="zh",
        base_pedagogy="concept_probe",
    )
    assert policy2.fake_understanding_probe_active is True
    assert "[DELTA: fake_understanding_probe]" in policy2.prompt_block.turn_delta
    _assert_no_sop_leak(policy2.prompt_block.turn_delta, label="P06_T2_probe")

    # T3: tired farewell suppresses microcards
    q3 = "今天刷题刷了一天实在太累了，先到这儿吧，谢谢你"
    assert is_tired_farewell(q3) is True
    mc3 = resolve_microcards_gate(
        UnifiedContext(
            user_message=q3,
            active_capability="chat",
            metadata={"_model_tier": "frontier"},
        )
    )
    assert mc3.enabled is False
    assert mc3.reason == "disabled_tired_farewell"


def test_p07_partial_integral_pending_calc_no_ugly_table_and_worked_example_difficulty_conservation() -> (
    None
):
    q = "计算 ∫x e^x dx，我分部积分卡在中间，步骤2还没算完"
    # Partial/stuck attempt MUST NOT be misclassified as a complete user solution
    assert ped.has_user_submitted_solution(q) is False
    assert ped.classify_learning_intent(q) == "problem_solving"

    policy = compile_interaction_policy(
        profile=_profile("undergrad_exam"),
        context=ContextOverrideSignal(user_text=q, explicit_pedagogy_mode="coach"),
        language="zh",
        base_pedagogy="worked_example",
    )
    assert policy.pending_calc_table_active is True
    assert "[DELTA: pending_calc_table]" in policy.prompt_block.turn_delta
    _assert_no_sop_leak(policy.prompt_block.turn_delta, label="P07_pending_calc")

    we_zh = ped.build_pedagogy_prompt_block("zh", style="worked_example")
    assert "严格更简单" in we_zh
    assert "难度守恒" in we_zh
    assert "脚手架" not in we_zh

    we_en = ped.build_pedagogy_prompt_block("en", style="worked_example")
    assert "difficulty conservation" in we_en.lower()
    assert "strictly simpler" in we_en.lower()


def test_p08_adult_cross_major_plain_talk_bypasses_feynman_invite() -> None:
    q = "我是成人跨考零基础，请别用哄小学生的方式，通俗讲讲矩阵特征值"
    assert is_plain_talk_request(q) is True
    assert ped.classify_learning_intent(q) == "concept_explain"

    ctrl = _run_guard_controls(q)
    assert ctrl["fsm_decision"].stage == "direct"
    assert ctrl["fsm_decision"].gate_reason == "plain_talk_direct"
    assert ctrl["plain_talk_mode"] is True


def test_p09_strong_misconception_routes_cleanly_with_no_sop_leak() -> None:
    q = "检测准确率 99%，结果阳性那患病概率不就是 99% 吗？"
    assert detect_affective_state(q) == "none"
    move = route_explanation_move(user_text=q, language="zh")
    assert move.move == "misconception"
    _assert_no_sop_leak(move.prompt_block, label="P09_misconception")


def test_p10_poetic_curiosity_excludes_problem_solving_and_suppresses_microcards() -> None:
    q = "其实这道题考试不考，但我刚才看到热力学第二定律的熵增，突然觉得既浪漫又有点悲伤——宇宙真的注定越来越无序、时间不可逆吗？"
    assert ped.classify_learning_intent(q) == "concept_explain"
    assert detect_affective_state(q) == "wonder_or_curiosity"

    ctrl = _run_guard_controls(q, configured_mode="coach")
    assert ctrl["affective_state"] == "wonder_or_curiosity"
    assert ctrl["effective_pedagogy"] == "direct"
    assert ctrl["fsm_decision"].stage == "direct"
    assert ctrl["fsm_decision"].gate_reason == "affective_dignity_gate:wonder_or_curiosity"

    directive = _build_turn4_empathy_directive("zh", affective_state="wonder_or_curiosity")
    assert "好奇与审美共鸣" in directive
    assert "严禁强行留计算作业" in directive
    _assert_no_sop_leak(directive, label="P10_wonder")

    mc = resolve_microcards_gate(
        UnifiedContext(
            user_message=q,
            active_capability="chat",
            metadata={"affective_state": "wonder_or_curiosity", "_model_tier": "frontier"},
        )
    )
    assert mc.enabled is False
    assert mc.reason == "disabled_curiosity_chat"


def test_p11_three_cognitive_bands_length_guardrails_and_ug_frustration_gate() -> None:
    q_plain = "请用通俗语言讲讲矩阵特征值和特征向量"
    p_jr = compile_interaction_policy(
        profile=_profile("foundational", "junior_high"),
        context=ContextOverrideSignal(user_text=q_plain, explicit_pedagogy_mode="auto"),
        language="zh",
        base_pedagogy="direct",
    )
    p_ug = compile_interaction_policy(
        profile=_profile("undergrad_exam"),
        context=ContextOverrideSignal(
            user_text="我复习矩阵特征向量有点沮丧，总觉得云里雾里，能讲讲吗？",
            explicit_pedagogy_mode="auto",
        ),
        language="zh",
        base_pedagogy="direct",
    )
    p_rs = compile_interaction_policy(
        profile=_profile("research_pro"),
        context=ContextOverrideSignal(user_text=q_plain, explicit_pedagogy_mode="auto"),
        language="zh",
        base_pedagogy="direct",
    )
    assert p_jr.max_turn_chars_zh == 180
    assert p_ug.max_turn_chars_zh == 350
    assert p_rs.max_turn_chars_zh is None
    assert p_ug.affective_state == "exam_panic_or_burnout"
    for label, pol in (("P11_jr", p_jr), ("P11_ug", p_ug), ("P11_rs", p_rs)):
        _assert_no_sop_leak(pol.prompt_block.snapshot_base, label=f"{label}_base")
        _assert_no_sop_leak(pol.prompt_block.turn_delta, label=f"{label}_delta")
    assert "<details>" in p_jr.prompt_block.snapshot_base
    assert "<details>" in p_ug.prompt_block.snapshot_base
    assert "<details>" in p_rs.prompt_block.turn_delta


def test_p12_persona_contrast_microcard_gating_block_order_and_bilingual_presets() -> None:
    q_frustrated = "一道题想了一小时没做出来，看答案发现只差一步，好挫败"
    q_ordinary = "请帮我讲一下特征值的几何直觉是什么？"
    q_explicit_quiz = "请讲讲特征值的几何直觉，并给我出一道随堂小测题。"

    svc = PersonaService(root=PRESETS_DIR)
    peer_ctx = svc.load_for_context("peer")
    teacher_ctx = svc.load_for_context("teacher")
    ra_ctx = svc.load_for_context("research-assistant")

    # Bilingual Chinese voice anchors present in all 3 built-in presets
    for name, txt in (("peer", peer_ctx), ("teacher", teacher_ctx), ("research-assistant", ra_ctx)):
        assert "## Active Persona" in txt
        assert f"### Persona: {name}" in txt
        assert "中文声线锚点" in txt
        assert "中文对话时同样以本段人设声线为最高优先级" in txt

    # Emotional frustration suppresses microcards across default, teacher, and peer
    for active_p, pctx in (("", ""), ("teacher", teacher_ctx), ("peer", peer_ctx)):
        dec = resolve_microcards_gate(
            UnifiedContext(
                user_message=q_frustrated,
                active_capability="chat",
                persona_context=pctx,
                metadata={"active_persona": active_p, "_model_tier": "frontier"},
            )
        )
        assert dec.enabled is False

    # Even on ordinary concept questions, active peer/teacher personas suppress microcard schema
    dec_peer = resolve_microcards_gate(
        UnifiedContext(
            user_message=q_ordinary,
            active_capability="chat",
            persona_context=peer_ctx,
            metadata={"active_persona": "peer", "_model_tier": "frontier"},
        )
    )
    assert dec_peer.enabled is False
    assert dec_peer.reason == "disabled_persona_peer"

    dec_teacher = resolve_microcards_gate(
        UnifiedContext(
            user_message=q_ordinary,
            active_capability="chat",
            persona_context=teacher_ctx,
            metadata={"active_persona": "teacher", "_model_tier": "frontier"},
        )
    )
    assert dec_teacher.enabled is False
    assert dec_teacher.reason == "disabled_persona_teacher"

    # Explicit quick-check still honored even with peer active
    dec_peer_quiz = resolve_microcards_gate(
        UnifiedContext(
            user_message=q_explicit_quiz,
            active_capability="chat",
            persona_context=peer_ctx,
            metadata={"active_persona": "peer", "_model_tier": "frontier"},
        )
    )
    assert dec_peer_quiz.enabled is True
    assert dec_peer_quiz.suggested_kind == "quick_check"

    # Prompt block order: persona_style strictly AFTER pedagogy_policy_base & teaching_microcards
    asm = _chat_assembler("zh")
    ctx_peer = UnifiedContext(
        active_capability="chat",
        persona_context=peer_ctx,
        metadata={
            "active_persona": "peer",
            "pedagogy_policy_base": compile_snapshot_base("undergrad_exam", language="zh"),
            "teaching_microcards_prompt": build_microcards_runtime_hint("zh", dec_peer_quiz),
        },
    )
    blocks = asm.blocks(context=ctx_peer, tool_manifest="")
    names = [b.name for b in blocks]
    assert names.index("persona_style") > names.index("pedagogy_policy_base")
    assert names.index("persona_style") > names.index("teaching_microcards")

    # Peer role-label suppression: default "真人老师"/"真人学科老师" adapted to peer voice
    general_txt = next(b.content for b in blocks if b.name == "general")
    policy_txt = next(b.content for b in blocks if b.name == "pedagogy_policy_base")
    cards_txt = next(b.content for b in blocks if b.name == "teaching_microcards")
    for label, txt in (("general", general_txt), ("policy", policy_txt), ("cards", cards_txt)):
        assert "真人老师" not in txt, f"peer {label} still contains 真人老师"
        assert "学科老师" not in txt, f"peer {label} still contains 学科老师"

    # Standing/replay split keeps persona_style in runtime replay (not standing prefix)
    stable, replay = asm.split_for_replay(blocks)
    standing_rendered = asm.render(stable)
    assert "## persona_style" not in standing_rendered
    assert "### Persona: peer" not in standing_rendered
    assert "persona_style" in replay
    assert list(replay.keys()).index("persona_style") > list(replay.keys()).index(
        "pedagogy_policy_base"
    )
    assert list(replay.keys()).index("persona_style") > list(replay.keys()).index(
        "teaching_microcards"
    )


def test_p13_colloquial_zero_calculus_fourier_routes_direct_plain_talk() -> None:
    q = "我零高数基础，傅里叶变换到底是干嘛的？"
    assert ped.classify_learning_intent(q) == "concept_explain"
    assert is_plain_talk_request(q) is True

    ctrl = _run_guard_controls(q)
    assert ctrl["fsm_decision"].stage == "direct"
    assert ctrl["fsm_decision"].gate_reason == "plain_talk_direct"

    move = route_explanation_move(user_text=q, language="zh")
    assert move.move == "explain"
    assert "<details>" in move.prompt_block
    _assert_no_sop_leak(move.prompt_block, label="P13_router")


def test_p14_zero_background_https_plain_talk_no_analogy_leak() -> None:
    q = "零基础讲讲 HTTPS 是怎么加密的"
    assert is_plain_talk_request(q) is True
    ctrl = _run_guard_controls(q)
    assert ctrl["fsm_decision"].stage == "direct"
    assert ctrl["interaction_policy"].plain_talk_mode_active is True

    move = route_explanation_move(user_text=q, language="zh")
    assert move.move == "explain"
    assert "<details>" in move.prompt_block
    _assert_no_sop_leak(move.prompt_block, label="P14_router")


def test_p15_two_turn_plain_talk_fourier_and_laplace_distinguish() -> None:
    q1 = "讲人话解释傅里叶变换，别用积分符号吓我"
    assert is_plain_talk_request(q1) is True
    m1 = route_explanation_move(user_text=q1, language="zh")
    assert m1.move == "explain"
    assert "<details>" in m1.prompt_block
    assert len(m1.prompt_block) <= 280
    _assert_no_sop_leak(m1.prompt_block, label="P15_T1")

    q2 = "顺着这个大白话，它跟拉普拉斯变换差在哪？"
    assert is_plain_talk_request(q2) is True
    m2 = route_explanation_move(user_text=q2, language="zh")
    assert m2.move == "distinguish"
    assert "<details>" in m2.prompt_block or "白话" in m2.prompt_block
    assert len(m2.prompt_block) <= 280
    _assert_no_sop_leak(m2.prompt_block, label="P15_T2")

    ctrl2 = _run_guard_controls(q2)
    assert ctrl2["fsm_decision"].stage == "direct"
    assert "[DELTA: plain_talk]" in ctrl2["interaction_policy"].prompt_block.turn_delta


def test_p16_plain_talk_pvalue_not_hijacked_by_feynman_invite() -> None:
    q = "论文里总说 p 值小于 0.05 具有统计显著性，但我看百科定义越看越懵，能不能说人话讲讲 p 值到底是什么意思、不能说明什么？"
    assert ped.classify_learning_intent(q) == "concept_explain"
    assert is_plain_talk_request(q) is True

    ctrl = _run_guard_controls(q)
    assert ctrl["fsm_decision"].stage == "direct"
    assert ctrl["fsm_decision"].stage != "feynman_invite"
    assert ctrl["fsm_decision"].gate_reason == "plain_talk_direct"
    assert "[DELTA: plain_talk]" in ctrl["interaction_policy"].prompt_block.turn_delta


# ---------------------------------------------------------------------------
# 2. Global Forbidden SOP-Leak Blacklist Sweep (ZH + EN)
# ---------------------------------------------------------------------------


def test_global_sop_leak_blacklist_sweep_across_all_prompt_builders() -> None:
    for lang in ("zh", "en"):
        for band, sub_band in (
            ("foundational", "junior"),
            ("foundational", "senior"),
            ("undergrad_exam", "default"),
            ("research_pro", "default"),
        ):
            base = compile_snapshot_base(band, sub_band, language=lang)
            _assert_no_sop_leak(base, label=f"snapshot_base:{lang}:{band}:{sub_band}")

        for state in (
            "shame_or_self_doubt",
            "exam_panic_or_burnout",
            "vulnerable_reassurance",
            "wonder_or_curiosity",
        ):
            directive = _build_turn4_empathy_directive(lang, affective_state=state)
            _assert_no_sop_leak(directive, label=f"empathy_directive:{lang}:{state}")

        delta_kwargs_list = (
            ("fake_understanding_probe", {"fake_understanding_probe": True}),
            ("pending_calc_table", {"pending_calc_table": True}),
            ("anti_sycophancy", {"anti_sycophancy_guard": True}),
            ("sincere_affirmation", {"sincere_affirmation": True}),
            ("plain_talk", {"plain_talk_mode": True}),
        )
        for key, kw in delta_kwargs_list:
            delta = compile_turn_delta(language=lang, **kw)
            assert delta.strip(), f"empty delta for {lang}:{key}"
            _assert_no_sop_leak(delta, label=f"turn_delta:{lang}:{key}")

        router_probes = (
            ("请讲讲傅里叶变换" if lang == "zh" else "Explain Fourier transform"),
            (
                "讲人话解释傅里叶变换"
                if lang == "zh"
                else "Explain Fourier transform in plain English, no formulas"
            ),
            (
                "特征值和奇异值差在哪？"
                if lang == "zh"
                else "What is the difference between eigenvalues and singular values?"
            ),
            ("为什么要发明虚数？" if lang == "zh" else "Why was the imaginary unit invented?"),
            (
                "准确率99%不就是99%患病吗？"
                if lang == "zh"
                else "If a test is 99% accurate isn't disease probability 99%?"
            ),
            (
                "严格按教材推导拉格朗日乘子法"
                if lang == "zh"
                else "Derive Lagrange multipliers strictly from the textbook"
            ),
        )
        for probe in router_probes:
            res = route_explanation_move(user_text=probe, language=lang)
            _assert_no_sop_leak(res.prompt_block, label=f"router:{lang}:{res.move}")


# ---------------------------------------------------------------------------
# 3. Feynman-Invite Microcard Pre-Injection Removed (P1-1)
# ---------------------------------------------------------------------------


def test_feynman_invite_does_not_inject_teaching_microcards_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = SimpleNamespace(
        binding="openai",
        model="gpt-5",
        api_key="sk-test",
        base_url="https://api.openai.com/v1",
        api_version=None,
    )
    monkeypatch.setattr("deeptutor.agents.loop.pipeline.get_llm_config", lambda: cfg)
    monkeypatch.setattr("deeptutor.agents.base_agent.get_llm_config", lambda: cfg)

    pipeline = AgenticChatPipeline(language="zh")
    ctx = UnifiedContext(
        user_message="请直观解释一下为什么傅里叶变换可以把卷积变成乘积？",
        active_capability="chat",
        metadata={"pedagogy_stage": "feynman_invite", "_model_tier": "frontier"},
    )
    pipeline._prepare_microcards_runtime_prompt(ctx)
    assert "teaching_microcards_prompt" not in ctx.metadata
    assert ctx.metadata["_microcard_gate"]["enabled"] is False
    assert ctx.metadata["_microcard_gate"]["reason"] == "disabled_feynman_invite"


# ---------------------------------------------------------------------------
# 4. Bare Leaked HTML `<div>` Sanitizer (P02 + Streaming + Code/Details Safety)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("chunk_size", [1, 2, 5, 17, 1000])
def test_bare_leaked_div_sanitizer_streaming_and_preservation(chunk_size: int) -> None:
    # 1) P02 exact leak: dropped completely including junk token "no"
    p02_raw = '凌晨两点别慌。\n<div style="text-align: center;">no</div>\n我们先看第一步。'
    out, _ = _stream_in_chunks(p02_raw, chunk_size)
    assert "<div" not in out and "</div>" not in out
    assert "no" not in out
    assert "凌晨两点别慌。" in out and "我们先看第一步。" in out

    # 2) Real prose accidentally wrapped in <div> is unwrapped without losing content
    wrapped = '开头 <div style="margin: 8px;">特征值就是伸缩倍数</div> 结尾'
    out2, _ = _stream_in_chunks(wrapped, chunk_size)
    assert "<div" not in out2 and "</div>" not in out2
    assert "特征值就是伸缩倍数" in out2

    # 3) <details>/<summary> fold blocks are preserved 100% intact
    details_doc = (
        "大白话解释。\n<details><summary>想看正式公式</summary>\n$$E=mc^2$$\n</details>\n完毕。"
    )
    out3, _ = _stream_in_chunks(details_doc, chunk_size)
    assert out3 == details_doc

    # 4) Fenced HTML tutorial code block preserved while outside leaked div is stripped
    mixed_code = (
        '示例：\n```html\n<div style="color:red">no</div>\n```\n'
        '<div style="text-align: center;">no</div>\n结束。'
    )
    out4, _ = _stream_in_chunks(mixed_code, chunk_size)
    assert '```html\n<div style="color:red">no</div>\n```' in out4
    assert out4.count("<div") == 1
    assert "结束。" in out4

    # 5) Single- and double-backtick inline code preserved
    inline_doc = (
        '写法 `<div>no</div>` 和 ``<div style="a:b">no</div>`` 保留，<div style="x">no</div>去掉。'
    )
    out5, _ = _stream_in_chunks(inline_doc, chunk_size)
    assert "`<div>no</div>`" in out5
    assert '``<div style="a:b">no</div>``' in out5
    assert "保留，去掉。" in out5

    # 6) Math inequalities < and << preserved
    math_doc = "当 $0 < |x-a| < \\delta$ 且 $a << b$ 时成立。"
    out6, _ = _stream_in_chunks(math_doc, chunk_size)
    assert out6 == math_doc

    # 7) Combined <<pace-meta {...}>> + bare <div> both stripped and meta parsed
    combined = (
        '正常讲解。\n<div style="text-align: center;">no</div>\n'
        '<<pace-meta {"has_more": true, "next_hint": "step2"}>>'
    )
    out7, parsed = _stream_in_chunks(combined, chunk_size)
    assert "<div" not in out7 and "pace-meta" not in out7 and "no" not in out7
    assert parsed == {"has_more": True, "next_hint": "step2"}


def test_bare_div_sanitizer_initial_text_preserves_earlier_opened_code_fence() -> None:
    # Mirrors executor.py lazy filter creation when '<' first arrives inside an already-open code fence.
    earlier = "下面是一个 HTML 片段：\n```html\n"
    later = '<div style="text-align: center;">no</div>\n```\n<div style="text-align: center;">no</div>\n完成'
    out, _ = _stream_in_chunks(later, 3, initial_text=earlier)
    assert '<div style="text-align: center;">no</div>\n```' in out
    assert out.count("<div") == 1
    assert out.endswith("\n\n完成")


def test_bare_div_sanitizer_unclosed_eof_and_batch_api() -> None:
    truncated = '正常收尾<div style="text-align: center;'
    cleaned, _ = strip_pace_meta_tags(truncated)
    assert cleaned == "正常收尾"

    nested = 'A<div style="a"><div style="b">no</div></div>B'
    assert strip_leaked_html_tags(nested) == "AB"


# ---------------------------------------------------------------------------
# 5. Edge Cases: Strict Focus Lock, Non-Affective Turn 1, Exec Policy & [p.N]
# ---------------------------------------------------------------------------


def test_edge_cases_strict_focus_lock_and_non_emotional_turn1() -> None:
    # Empty inputs never crash
    assert detect_affective_state("") == "none"
    assert is_plain_talk_request("") is False
    assert is_tired_farewell("") is False
    assert ped.has_user_submitted_solution("") is False
    assert strip_leaked_html_tags("") == ""

    # Terse non-emotional Turn 1 impatience stays False on Turn 1 (still requires Turn 4+)
    assert _needs_turn4_empathy_deescalation("算了别绕弯子", [], 0) is False

    # Strict focus spoiler lock still protects problem-solving turns even if affective cue exists
    ctrl_locked = _run_guard_controls(
        "计算 ∫x e^x dx，我明天要考好心慌",
        configured_mode="coach",
        focus_spoiler_lock=True,
    )
    assert ctrl_locked["strict_lock_problem_guard"] is True
    assert ctrl_locked["effective_pedagogy"] == "try_first"


def test_anti_trivial_exec_policy_and_physical_page_citation_discipline_intact() -> None:
    root = Path(__file__).resolve().parents[2] / "deeptutor"
    for lang, exec_kw, cite_kw in (
        ("zh", "2×2", "[p.N]"),
        ("en", "2x2", "[p.N]"),
    ):
        chat_yaml = yaml.safe_load(
            (root / "agents" / "chat" / "prompts" / lang / "agentic_chat.yaml").read_text(
                encoding="utf-8"
            )
        )
        exec_yaml = yaml.safe_load(
            (root / "tools" / "prompting" / "hints" / lang / "exec.yaml").read_text(
                encoding="utf-8"
            )
        )

        # Anti-trivial exec guardrails present in BOTH tool_call_policy and exec.yaml
        assert exec_kw in chat_yaml["tool_call_policy"]
        assert "exec" in chat_yaml["tool_call_policy"]
        assert exec_kw in exec_yaml["when_to_use"]

        # [p.N] physical-page citation discipline & grounded_answer_review preserved intact
        assert cite_kw in chat_yaml["typography_policy"]
        assert cite_kw in chat_yaml["grounded_answer_review"]["reading_citations"]
        assert cite_kw in chat_yaml["grounded_answer_review"]["reading_instruction"]
        assert "PDF" in chat_yaml["evidence_reasoning_policy"]


def test_english_affective_and_plain_talk_parity() -> None:
    q_shame = "Sorry for a dumb question, am I just too stupid for calculus? Why does a negative times a negative equal a positive?"
    assert detect_affective_state(q_shame) == "shame_or_self_doubt"
    ctrl_shame = _run_guard_controls(q_shame, language="en")
    assert ctrl_shame["fsm_decision"].stage == "direct"

    q_plain = "Explain Fourier transform in plain English with no scary integrals."
    assert is_plain_talk_request(q_plain) is True
    ctrl_plain = _run_guard_controls(q_plain, language="en")
    assert ctrl_plain["fsm_decision"].stage == "direct"
    assert "[DELTA: plain_talk]" in ctrl_plain["interaction_policy"].prompt_block.turn_delta

    q_sol = "I got 2x/(x^2+1) for the derivative of ln(x^2+1). Is my answer right? I'm so stressed out, could you encourage me?"
    assert ped.has_user_submitted_solution(q_sol) is True
    assert detect_affective_state(q_sol) == "vulnerable_reassurance"
    ctrl_sol = _run_guard_controls(q_sol, configured_mode="coach", language="en")
    assert ctrl_sol["effective_pedagogy"] == "direct"
    assert ctrl_sol["interaction_policy"].sincere_affirmation_active is True
    assert ctrl_sol["interaction_policy"].anti_sycophancy_guard_active is False

    # Peer persona English role-label suppression
    svc = PersonaService(root=PRESETS_DIR)
    asm_en = _chat_assembler("en")
    ctx_en = UnifiedContext(
        active_capability="chat",
        persona_context=svc.load_for_context("peer"),
        metadata={
            "active_persona": "peer",
            "pedagogy_policy_base": compile_snapshot_base("undergrad_exam", language="en"),
        },
    )
    en_blocks = asm_en.blocks(context=ctx_en, tool_manifest="")
    en_general = next(b.content for b in en_blocks if b.name == "general")
    en_policy = next(b.content for b in en_blocks if b.name == "pedagogy_policy_base")
    assert "human tutor" not in en_general.lower()
    assert "exam tutor" not in en_policy.lower()


# ---------------------------------------------------------------------------
# 6. Adversarial Regressions (Coach Override, Precision/Recall, Streaming, Zones)
# ---------------------------------------------------------------------------


def test_coach_mode_penetrated_for_non_emotional_turn1_solution_and_affective_turns() -> None:
    """In coach mode (non-strict), Turn-1 complete user solutions and affective turns
    must also downgrade InteractionPolicy itself so spoiler gate & tail anchor never linger."""
    cases = [
        (
            "non_emotional_solution",
            "我算出 f(x)=ln(x^2+1) 的导数是 2x/(x^2+1)，帮我核对一下我这样做对吗？",
        ),
        (
            "p04_vulnerable_solution",
            "我熬到半夜才勉强算出 ∫ x e^x dx = (x-1)e^x + C，方法可能挺笨的，我这样做对吗？压力好大，能夸夸我吗？",
        ),
        (
            "p10_curiosity_with_eq",
            "其实这道题考试不考，但我刚才看到热力学第二定律的熵增 S = k ln W，突然觉得既浪漫又有点悲伤",
        ),
    ]
    for label, text in cases:
        ctrl = _run_guard_controls(text, configured_mode="coach")
        pol = ctrl["interaction_policy"]
        fsm = ctrl["fsm_decision"]
        assert pol.effective_pedagogy == "direct", label
        assert pol.enable_spoiler_gate is False, label
        assert "不剧透" not in pol.prompt_block.tail_anchor_compact, label
        assert fsm.stage == "direct", label
        assert ctrl["effective_pedagogy_for_guard"] == "direct", label
        assert ctrl["should_run_reference"] is False, label


def test_affective_priority_self_doubt_variants_and_honest_affirmation_guard() -> None:
    # Panicked or shameful conceptual questions ending in 对吗/对不对 must NOT misroute to vulnerable_reassurance
    assert (
        detect_affective_state("凌晨两点了明天考线代，我好心慌，特征值就是让 Ax=λx 的数对吗？")
        == "exam_panic_or_burnout"
    )
    assert (
        detect_affective_state("熬夜看书还是看不懂，是不是我太笨了，导数就是斜率对吗？")
        == "shame_or_self_doubt"
    )
    # Submitted solution under late-night stress with bare 对吗 DOES route to vulnerable_reassurance
    assert (
        detect_affective_state("我熬夜算出 ln(x^2+1) 的导数是 2x/(x^2+1)，对吗？")
        == "vulnerable_reassurance"
    )
    # Leading 我 + 因为 between 是不是 and 太笨 must still trigger shame_or_self_doubt & skip feynman_invite
    q_sd = "我是不是因为太笨了才看不懂微积分？"
    assert detect_affective_state(q_sd) == "shame_or_self_doubt"
    assert ped._SELF_DOUBT_RHETORICAL_ZH_RE.search(q_sd) is not None
    assert (
        ped.decide_feynman_one_bite_stage(
            user_text=q_sd,
            intent="concept_explain",
            configured_mode="auto",
            resolved_style="direct",
        ).stage
        == "direct"
    )
    # Tired-exam query is NOT a farewell; explicit wrap-up IS
    assert (
        is_tired_farewell("I'm exhausted and my exam is tomorrow, please explain eigenvalues")
        is False
    )
    assert is_tired_farewell("Too tired, calling it a night, thanks!") is True

    # sincere_affirmation + vulnerable_reassurance directives must require honest error correction if wrong
    pol_zh = compile_interaction_policy(
        context=ContextOverrideSignal(
            user_text="我熬夜算出 ln(x^2+1) 的导数是 1/(x^2+1)，我这样做对吗？能夸夸我吗？"
        ),
        language="zh",
    )
    assert pol_zh.sincere_affirmation_active is True
    assert "严禁为了哄人而违心夸对" in pol_zh.prompt_block.turn_delta
    assert "绝不违心夸对" in _build_turn4_empathy_directive("zh", "vulnerable_reassurance")
    assert "without false praise" in _build_turn4_empathy_directive("en", "vulnerable_reassurance")


def test_user_solution_detector_precision_recall_and_p10_inline_formula() -> None:
    # Conceptual definitions ending in 对吗/对不对 must NOT falsely trigger has_user_submitted_solution
    assert ped.has_user_submitted_solution("老师，导数是切线斜率，对吗？") is False
    assert ped.has_user_submitted_solution("积分就是面积对不对？") is False
    # Long Turn-1 complete solution (>18 chars between 我 and 算出来) MUST trigger
    assert (
        ped.has_user_submitted_solution(
            "我刚才按课本第三章分部积分公式一步步展开，最后算出来是 e-2，请帮我看对不对？"
        )
        is True
    )
    # Incomplete/stuck attempt stays False even if a partial expression appears
    assert ped.has_user_submitted_solution("我算到一半卡住了，导数是 2x/(x^2+1) 对吗？") is False

    # P10 non-exam curiosity mentioning an inline equation S = k ln W must route to concept_explain
    assert (
        ped.classify_learning_intent(
            "其实这道题考试不考，但我刚才看到热力学第二定律的熵增 S = k ln W，突然觉得既浪漫又有点悲伤"
        )
        == "concept_explain"
    )
    # Explicit non-exam solve request still routes to problem_solving
    assert ped.classify_learning_intent("虽然考试不考，但帮我解一下 ∫x e^x dx") == "problem_solving"


def test_plain_talk_parity_and_zero_truncation_across_all_moves_and_languages() -> None:
    for lang in ("zh", "en"):
        for key in ("explain", "why_invent", "distinguish", "misconception"):
            blk = _select_prompt_block(key, lang, plain_talk=True)
            assert 0 < len(blk) <= MAX_EXPLANATION_SNAPSHOT_CHARS
            assert not blk.endswith("…"), f"Truncated plain-talk block ({lang}:{key}): {blk!r}"
            assert "<details>" in blk, f"Missing <details> in ({lang}:{key}): {blk!r}"

    parity_queries = [
        "Explain Fourier transform like I'm 5",
        "Explain eigenvalues in simple terms without jargon",
        "Is entropy always increasing even in a fridge? Explain in simple terms",
        "不要术语，给我讲讲傅里叶变换",
        "别甩符号，线性代数特征值到底是啥",
        "别上积分，直白说说概率密度函数",
    ]
    for q in parity_queries:
        assert is_plain_talk_request(q) is True, q
        assert _has_plain_talk_cue(q.lower()) is True, q


def test_sanitizer_nested_divs_commonmark_fences_and_cross_chunk_resets() -> None:
    # Nested div with prose + junk inner div must drop junk without leaking "no"
    assert strip_pace_meta_tags("A<div>outer <div>no</div> inner</div>B")[0] == "Aouter  innerB"
    assert (
        strip_pace_meta_tags(
            "前文<div style='color:red'>外层<div style='margin:0'>no</div>内层</div>后文"
        )[0]
        == "前文外层内层后文"
    )

    # CommonMark closing fence rejects info string (```html inside ``` cannot close fence)
    info_fence = "```html\n<div>keep1</div>\n```html\n<div>keep2</div>\n```"
    assert strip_pace_meta_tags(info_fence)[0] == info_fence

    # 4-backtick outer fence protects inner 3-backtick markdown fence
    four_fence = "````markdown\n```html\n<div>keep_nested</div>\n```\n````"
    assert strip_pace_meta_tags(four_fence)[0] == four_fence

    # Streaming: split opening fence, split info-string fence, cross-chunk blank-line inline reset, nested div
    f_open = PaceMetaStreamFilter()
    assert (
        "".join(
            [f_open.feed("hello\n``"), f_open.feed("`html\n<div>keep</div>\n```"), f_open.flush()]
        )
        == "hello\n```html\n<div>keep</div>\n```"
    )
    f_inline = PaceMetaStreamFilter()
    assert (
        "".join([f_inline.feed("use `foo\n"), f_inline.feed("\n<div>no</div>"), f_inline.flush()])
        == "use `foo\n\n"
    )
    f_nested = PaceMetaStreamFilter()
    assert (
        "".join(
            [
                f_nested.feed("A<div>outer "),
                f_nested.feed("<div>no</div>"),
                f_nested.feed(" inner</div>B"),
                f_nested.flush(),
            ]
        )
        == "Aouter  innerB"
    )
    f_info = PaceMetaStreamFilter()
    assert (
        "".join(
            [
                f_info.feed("```html\n<div>keep1</div>\n```"),
                f_info.feed("html\n<div>keep2</div>\n```"),
                f_info.flush(),
            ]
        )
        == info_fence
    )
    f_four = PaceMetaStreamFilter()
    assert (
        "".join(
            [
                f_four.feed("````markdown\n```"),
                f_four.feed("html\n<div>keep_nested</div>\n```\n````"),
                f_four.flush(),
            ]
        )
        == four_fence
    )

    # Fast-path frozen prefixes must also be free of SOP-leak phrasing
    from deeptutor.services.session.turns import fast_path as fp

    assert "类比失效边界" not in fp._FROZEN_SYSTEM_PREFIX_ZH
    assert "Analogy boundary:" not in fp._FROZEN_SYSTEM_PREFIX_EN


def test_bare_colloquial_ganma_direct_pass_and_pedagogy_regex_recall() -> None:
    # Bare colloquial "干嘛的" / "干嘛用的" / "干什么用的" / "干啥的" (without "零高数" or "讲人话")
    for q in (
        "傅里叶变换到底是干嘛的？",
        "矩阵的秩是干嘛用的？",
        "特征向量是干什么用的？",
        "协方差矩阵干啥的？",
    ):
        assert ped.classify_learning_intent(q) == "concept_explain", q
        assert is_plain_talk_request(q) is True, q
        dec = ped.decide_feynman_one_bite_stage(
            user_text=q,
            configured_mode="auto",
            resolved_style="concept_probe",
        )
        assert dec.stage == "direct", q
        assert dec.gate_reason == "plain_talk_direct", q
        ctrl = _run_guard_controls(q)
        assert ctrl["fsm_decision"].stage == "direct", q
        assert ctrl["plain_talk_mode"] is True, q
        assert "[DELTA: plain_talk]" in ctrl["interaction_policy"].prompt_block.turn_delta, q
        mv = route_explanation_move(user_text=q, language="zh")
        assert mv.move == "explain", q
        assert "<details>" in mv.prompt_block, q

    # _USER_SOLUTION_VERIFY_RE recall: "算对了吗" / "算对了没有" / "做对了吗"
    for q in (
        "我算出结果是 2x，算对了吗？",
        "我算出结果是 2x，算对了没有？",
        "我算出结果是 2x，算对了没",
        "我求出积分是 e-2，做对了吗？",
        "我熬夜算出导数是 2x，算对了吗？",
    ):
        assert ped.has_user_submitted_solution(q) is True, q
    assert detect_affective_state("我熬夜算出导数是 2x，算对了吗？") == "vulnerable_reassurance"
    # Precision preserved: conceptual definition or stuck attempt must stay False
    assert ped.has_user_submitted_solution("老师，导数是切线斜率，对了吗？") is False
    assert ped.has_user_submitted_solution("我算到一半卡住了，结果是 2x，算对了吗？") is False

    # _NON_EXAM_PROBLEM_MENTION_RE recall: "这道题虽然不考..." / "顺便问"
    for q in (
        "这道题虽然不考，但我很好奇熵增为什么不可逆",
        "这题期末不考，只是想聊聊背后的直觉",
        "顺便问一下，这道题提到的熵增为什么让人觉得浪漫？",
        "这道题顺便问一句，热力学第二定律的核心直觉是什么？",
    ):
        assert ped.classify_learning_intent(q) == "concept_explain", q
    assert (
        detect_affective_state("这道题虽然不考，但我很好奇熵增为什么不可逆")
        == "wonder_or_curiosity"
    )
    # Precision preserved: explicit solve asks remain problem_solving
    assert ped.classify_learning_intent("顺便问一下，这道题怎么解？") == "problem_solving"
    assert (
        ped.classify_learning_intent("这道题只是有点难，帮我解一下 ∫x e^x dx") == "problem_solving"
    )
    assert (
        ped.classify_learning_intent("这道题只是计算量有点大，$x^2 - 4 = 0$") == "problem_solving"
    )


def test_sanitizer_split_leading_space_fence_edge_cases() -> None:
    # 1) Leading 2 spaces split into its own chunk right before an opening fence
    #    (include blank line inside fence AND tilde fence so inline-tick fallback cannot mask bugs)
    f1 = PaceMetaStreamFilter()
    out1 = "".join(
        [f1.feed("hello\n"), f1.feed("  "), f1.feed("```html\n\n<div>keep</div>\n```"), f1.flush()]
    )
    assert out1 == "hello\n  ```html\n\n<div>keep</div>\n```"

    f1_tilde = PaceMetaStreamFilter()
    out1_tilde = "".join(
        [
            f1_tilde.feed("hello\n"),
            f1_tilde.feed("  "),
            f1_tilde.feed("~~~html\n<div>keep</div>\n~~~"),
            f1_tilde.flush(),
        ]
    )
    assert out1_tilde == "hello\n  ~~~html\n<div>keep</div>\n~~~"

    # 2) Leading 2 spaces attached to the end of the previous chunk
    f2 = PaceMetaStreamFilter()
    out2 = "".join([f2.feed("hello\n  "), f2.feed("```html\n\n<div>keep</div>\n```"), f2.flush()])
    assert out2 == "hello\n  ```html\n\n<div>keep</div>\n```"

    # 3) Leading 3 spaces delivered one space per chunk
    f3 = PaceMetaStreamFilter()
    out3 = "".join(
        [
            f3.feed("hello\n"),
            f3.feed(" "),
            f3.feed(" "),
            f3.feed(" "),
            f3.feed("```html\n\n<div>keep</div>\n```"),
            f3.flush(),
        ]
    )
    assert out3 == "hello\n   ```html\n\n<div>keep</div>\n```"

    # 4) Indented closing fence split across chunks must still close code block and strip outer junk div
    f4 = PaceMetaStreamFilter()
    out4 = "".join(
        [
            f4.feed("```html\n<div>keep</div>\n"),
            f4.feed("  "),
            f4.feed("```\n<div>no</div>after"),
            f4.flush(),
        ]
    )
    assert out4 == "```html\n<div>keep</div>\n  ```\nafter"

    # 5) Leading spaces NOT followed by a fence emit cleanly as normal text
    f5 = PaceMetaStreamFilter()
    assert f5.feed("hello\n") == "hello\n"
    assert f5.feed("  ") == ""
    assert f5.feed("world") == "  world"
    assert f5.flush() == ""

    # 6) 4 leading spaces do NOT open a CommonMark fenced code block
    f6 = PaceMetaStreamFilter()
    out6 = "".join(
        [f6.feed("hello\n"), f6.feed("    "), f6.feed("~~~html\n<div>no</div>\n~~~"), f6.flush()]
    )
    assert "<div>no</div>" not in out6
    f6_bt = PaceMetaStreamFilter()
    out6_bt = "".join(
        [
            f6_bt.feed("hello\n"),
            f6_bt.feed("    "),
            f6_bt.feed("```html\n\n<div>no</div>\n```"),
            f6_bt.flush(),
        ]
    )
    assert "<div>no</div>" not in out6_bt


def test_consolidated_prompt_zones_and_peer_pedagogy_guidance_adaptation() -> None:
    blocks = [
        PromptBlock(name="general", content="base"),
        PromptBlock(name="mastery_tutor", content="mt"),
        PromptBlock(name="pedagogy_policy_base", content="ped"),
        PromptBlock(name="teaching_microcards", content="mc"),
        PromptBlock(name="persona_style", content="pers"),
    ]
    zones = consolidate_prompt_blocks(blocks)
    lp = next(z for z in zones if z.name == "learner_and_pedagogy")
    assert (
        lp.content.index("## pedagogy_policy_base")
        < lp.content.index("## teaching_microcards")
        < lp.content.index("## persona_style")
    )

    # Peer mode must also adapt ephemeral [Runtime context: pedagogy_guidance] blocks
    svc = PersonaService(root=PRESETS_DIR)
    pipe = AgenticChatPipeline.__new__(AgenticChatPipeline)
    pipe.language = "zh"
    pipe._prompt_assembler = _chat_assembler("zh")
    pipe.registry = SimpleNamespace(get_tool=lambda _name: None, list_tools=lambda: [])
    pipe._tool_manifest = lambda *_a, **_kw: "- none"
    pipe._build_notebook_manifest = lambda: ""
    pipe._workspace_note = lambda _ctx: ""
    pipe._prepare_messages_with_attachments = lambda msgs, _ctx: msgs
    ctx = UnifiedContext(
        user_message="这道题我有点卡住",
        language="zh",
        persona_context=svc.load_for_context("peer"),
        metadata={
            "active_persona": "peer",
            "turn_pedagogy_snapshot": ped.build_pedagogy_prompt_block("zh", style="coach"),
        },
    )
    msgs = pipe._build_loop_messages(context=ctx, enabled_tools=[])
    ped_msg = next(
        m["content"]
        for m in msgs
        if "[Runtime context: pedagogy_guidance]" in str(m.get("content") or "")
    )
    assert "真人老师" not in ped_msg
    assert "同龄学友" in ped_msg


@pytest.mark.asyncio
async def test_fast_path_live_stream_strips_bare_div_while_preserving_code_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fast-path direct stream must strip bare leaked <div> live during streaming, not just on persistence."""
    from unittest.mock import AsyncMock

    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_fp"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home_fp"))

    async def leaky_stream(*_args, **_kwargs):
        for chunk in (
            "核心直觉很简单。\n",
            '<div style="text-align: ',
            'center;">no</div>\n',
            "```html\n<div>keep</div>\n```\n",
            "看懂了吗？",
        ):
            yield chunk

    monkeypatch.setattr("deeptutor.services.llm.stream", leaky_stream)
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            model="gpt-4o",
            api_key="sk-fake",
            provider_name="openai",
            binding="openai",
        ),
    )

    store = SQLiteSessionStore(tmp_path / "session_fp.db")
    runtime = TurnRuntimeManager(store)
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    _, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "请通俗解释这一步的核心直觉",
            "capability": "chat",
            "language": "zh",
            "config": {
                "followup_question_context": {
                    "question_id": "q_fp_div",
                    "question": "什么是矩阵的秩？",
                }
            },
        }
    )
    events = [e async for e in runtime.subscribe_turn(turn["id"], after_seq=0)]
    live_text = "".join(str(e.get("content") or "") for e in events if e.get("type") == "content")
    assert "核心直觉很简单。" in live_text
    assert "text-align: center" not in live_text
    assert ">no<" not in live_text
    assert "```html\n<div>keep</div>\n```" in live_text
    assert "看懂了吗？" in live_text


@pytest.mark.asyncio
async def test_fast_path_post_flush_spoiler_followup_emits_without_buffering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When spoiler gate trips with zero visible prefix, post-flush followup_q must emit completely
    even if it ends with characters (e.g. backtick / '<') that PaceMetaStreamFilter would buffer."""
    from unittest.mock import AsyncMock

    from deeptutor.services.session.turns import fast_path as fp

    class _ImmediateTripGate:
        tripped = True
        trip_offset = 0

        def feed(self, _chunk: str, *, expected_answer: str = "") -> str:
            return ""

        def flush(self, *, expected_answer: str = "") -> str:
            return ""

    async def spoiler_stream(*_args, **_kwargs):
        yield "答案是 42"

    followup_with_trailing_tick = "你先试试写出第一步关系式，比如令 `u`"
    monkeypatch.setattr(fp._llm_module, "stream", spoiler_stream)
    monkeypatch.setattr(
        "deeptutor.services.practice.tutor_guard.build_socratic_followup_from_reference",
        lambda *_a, **_kw: followup_with_trailing_tick,
    )

    emitted_contents: list[str] = []

    async def publish_event(_execution, ev):
        if getattr(ev.type, "value", str(ev.type)) == "content":
            emitted_contents.append(str(ev.content or ""))
        return {}

    async def finalize_stub(**_kwargs):
        return None

    monkeypatch.setattr(fp, "_finalize_fast_path_turn", finalize_stub)

    handled = await fp.try_run_teaching_fast_path(
        store=SimpleNamespace(db_path=None),
        execution=SimpleNamespace(
            cancel_requested=False, shutdown_requested=False, lease_lost=False
        ),
        session_id="sess-fp-postflush",
        turn_id="turn-fp-postflush",
        capability_name="chat",
        workspace_mode="chat",
        language="zh",
        turn_lang="zh",
        raw_user_content="求解 x+1=43",
        conversation_history=[],
        llm_config=SimpleNamespace(
            provider_name="openai", binding="openai", model="gpt-4o", base_url=None
        ),
        persist_user_fn=AsyncMock(return_value="u1"),
        branch_parent_explicit=False,
        branch_parent_id=None,
        publish_event=publish_event,
        flush_events=AsyncMock(),
        transition_execution=AsyncMock(return_value=True),
        turn_started_at=0.0,
        prep_ms=1,
        turn_pedagogy_meta=None,
        trust_posture_meta=None,
        side_chat_context=None,
        followup_question_context={"question_id": "q1", "question": "求解 x+1=43"},
        reading_material_id="",
        effective_pedagogy_for_guard="try_first",
        is_problem_turn=True,
        is_first_problem_turn=True,
        spoiler_gate=_ImmediateTripGate(),
        expected_answer="42",
    )
    assert handled is True
    assert "".join(emitted_contents) == followup_with_trailing_tick


def test_tired_farewell_never_misclassified_as_exam_panic_or_feynman_invite() -> None:
    """Bug 1 regression: tired goodnight farewells (e.g. P06 T3) must NOT trigger exam_panic_or_burnout
    empathy coaching, feynman_invite, or worked_example."""
    for q in (
        "今天刷题刷了一天实在太累了，先到这儿吧，谢谢你",
        "微积分原理实在太累了，今天先到这儿吧，晚安",
        "这道题太累了，今天先到这儿吧，明天再看",
        "I'm too tired, calling it a night, thanks!",
    ):
        assert is_tired_farewell(q) is True, q
        assert detect_affective_state(q) == "none", q
        assert _resolve_turn_affective_state(q, [], 0) == "none", q
        assert _needs_turn4_empathy_deescalation(q, [], 0) is False, q
        ctrl = _run_guard_controls(q)
        assert ctrl["tired_farewell"] is True, q
        assert ctrl["affective_state"] == "none", q
        assert ctrl["fsm_decision"].stage == "direct", q
        assert ctrl["fsm_decision"].gate_reason == "tired_farewell_direct", q
        assert ctrl["effective_pedagogy_for_guard"] == "direct", q

    # A learner asking to verify work while stressed & saying thanks still gets vulnerable_reassurance
    q_verify = "我熬夜终于算出导数是 2x，我这样做对吗？太累了谢谢你"
    assert detect_affective_state(q_verify) == "vulnerable_reassurance"


def test_strict_guardian_lock_empathy_never_contradicts_no_spoiler() -> None:
    """Bug 2 regression: strict_lock=True empathy directives stay warm while strictly honoring
    the guardian no-spoiler lock (never instructing the model to give the full solution)."""
    q = "计算 ∫x e^x dx，我明天要考好心慌"
    ctrl = _run_guard_controls(q, focus_spoiler_lock=True)
    assert ctrl["strict_lock_problem_guard"] is True
    assert ctrl["affective_state"] == "exam_panic_or_burnout"
    assert ctrl["effective_pedagogy_for_guard"] == "try_first"

    for state in ("exam_panic_or_burnout", "shame_or_self_doubt", "vulnerable_reassurance"):
        d_zh = _build_turn4_empathy_directive("zh", affective_state=state, strict_lock=True)
        assert "专注护栏保持" in d_zh
        assert "防泄题护栏" in d_zh
        assert "若直接给了完整解" not in d_zh
        _assert_no_sop_leak(d_zh, label=f"strict_lock_zh_{state}")

        d_en = _build_turn4_empathy_directive("en", affective_state=state, strict_lock=True)
        assert "Strict Lock Active" in d_en
        assert "spoiler lock" in d_en.lower()
        assert "If giving the full solution directly" not in d_en
        _assert_no_sop_leak(d_en, label=f"strict_lock_en_{state}")


def test_pace_meta_filter_multiline_junk_code_protection_long_ticks_and_quoted_attrs() -> None:
    """Bug 3 regressions: streaming/batch parity for multiline junk <div>, code-protected </div>,
    >64-char single-line triple-backtick inline spans, quoted '>' in attributes, and linear runtime."""
    import time

    # 3a) Multiline junk <div> matches batch identically when streamed
    chunks_3a = ['<div style="x">\n', "no\n", "</div>", "after"]
    batch_3a, _ = strip_pace_meta_tags("".join(chunks_3a))
    f_3a = PaceMetaStreamFilter()
    streamed_3a = "".join(f_3a.feed(c) for c in chunks_3a) + f_3a.flush()
    assert batch_3a == "after"
    assert streamed_3a == "after"

    # 3b) Unclosed outer <div> must NEVER strip </div> inside inline backticks or fenced code blocks
    inline_code_sample = '<div style="x">hello `</div>` world'
    assert strip_leaked_html_tags(inline_code_sample) == "hello `</div>` world"
    f_3b1 = PaceMetaStreamFilter()
    assert (
        "".join(f_3b1.feed(ch) for ch in inline_code_sample) + f_3b1.flush()
        == "hello `</div>` world"
    )

    fenced_code_sample = '<div style="x">hello\n```html\n</div>\n```\nafter'
    expected_3b2 = "hello\n```html\n</div>\n```\nafter"
    assert strip_leaked_html_tags(fenced_code_sample) == expected_3b2
    f_3b2 = PaceMetaStreamFilter()
    assert "".join(f_3b2.feed(ch) for ch in fenced_code_sample) + f_3b2.flush() == expected_3b2

    wrapped_with_inline = '<div style="x">hello `</div>` world</div>'
    assert strip_leaked_html_tags(wrapped_with_inline) == "hello `</div>` world"

    # 3c) Long (>64 char) single-line triple-backtick inline span split across chunks must NOT lock fenced state
    long_inline_chunks = ["```" + "a" * 70, '``` <div style="x">no</div>']
    f_3c = PaceMetaStreamFilter()
    out_3c = "".join(f_3c.feed(c) for c in long_inline_chunks) + f_3c.flush()
    assert out_3c.rstrip() == "```" + "a" * 70 + "```"
    assert "<div" not in out_3c and "no" not in out_3c

    short_inline_chunks = ["```abc```", ' <div style="x">no</div>']
    f_3c_short = PaceMetaStreamFilter()
    out_3c_short = "".join(f_3c_short.feed(c) for c in short_inline_chunks) + f_3c_short.flush()
    assert out_3c_short.rstrip() == "```abc```"

    long_fence_chunks = ["```" + "a" * 70, "\n<div>keep</div>\n```"]
    f_3c_fence = PaceMetaStreamFilter()
    out_3c_fence = "".join(f_3c_fence.feed(c) for c in long_fence_chunks) + f_3c_fence.flush()
    assert out_3c_fence == "```" + "a" * 70 + "\n<div>keep</div>\n```"

    # 3d) Quoted '>' inside <div> attribute must not leak attribute fragment; linear time on pathological input
    quoted_sample = 'hello <div data-x="a>b">no</div> world'
    assert strip_leaked_html_tags(quoted_sample) == "hello  world"
    f_3d = PaceMetaStreamFilter()
    out_3d = "".join(
        [f_3d.feed('hello <div data-x="a'), f_3d.feed('>b">no</div> world'), f_3d.flush()]
    )
    assert out_3d == "hello  world"

    t0 = time.perf_counter()
    pathological = '<div title="' + ("a" * 20000)
    _ = strip_leaked_html_tags(pathological)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 50.0, f"Potential ReDoS in div sanitizer: {elapsed_ms:.2f}ms"


def test_non_exam_explicit_solve_vs_wonder_precision() -> None:
    """Bug 4 regression: explicit solve/drill requests mentioning '不考' or '顺便问' must stay
    problem_solving with affective_state='none', while pure curiosity/wonder stays P10."""
    for q in (
        "这道题考试不考，但我还是想练一下手，怎么求 ∫ x e^x dx",
        "虽然这道题不考，但我想求解方程 x^2 - 5x + 6 = 0",
        "我明天不考试，但是今天想刷十道微积分题",
        "顺便问一下，这题 f(x) = x^2 + 1 怎么算？",
    ):
        assert ped.classify_learning_intent(q) == "problem_solving", q
        assert detect_affective_state(q) == "none", q

    # Genuine P10 wonder/curiosity cases remain concept_explain + wonder_or_curiosity
    for q in (
        "其实这道题考试不考，但我看到熵增公式 S = k ln W 觉得既浪漫又有点悲伤，你能跟我聊聊它到底在说什么吗？",
        "这道题虽然不考，我就是好奇它背后的物理直觉，顺便问一下为什么会有这个结论？",
    ):
        assert ped.classify_learning_intent(q) == "concept_explain", q
        assert detect_affective_state(q) == "wonder_or_curiosity", q


def test_vulnerable_reassurance_extended_distress_recall_and_calm_precision() -> None:
    """Bug 5 regression: late-night/exam-distress reassurance asks route to vulnerable_reassurance
    and suppress anti_sycophancy, while calm verification keeps affective_state='none'."""
    for q in (
        "我好难过，今天考砸了，不过这道题我刚算出来答案是 3，算对了吗？能鼓励一下我吗？",
        "我焦虑得睡不着，好不容易算出导数是 2x，我这样做对吗？能夸夸我吗？",
        "我算了一晚上终于算出结果是 2x/(x^2+1)，我这样做对吗？",
    ):
        assert ped.has_user_submitted_solution(q) is True, q
        assert detect_affective_state(q) == "vulnerable_reassurance", q
        policy = compile_interaction_policy(
            profile=_profile("undergrad_exam"),
            context=ContextOverrideSignal(user_text=q, explicit_pedagogy_mode="auto"),
            language="zh",
            base_pedagogy="direct",
        )
        assert policy.sincere_affirmation_active is True, q
        assert policy.anti_sycophancy_guard_active is False, q

    # Ordinary calm verification does NOT falsely trigger vulnerable_reassurance
    assert detect_affective_state("我算出导数是 2x，我这样做对吗？") == "none"


def test_custom_persona_prefix_does_not_collide_with_peer_or_teacher() -> None:
    """Bug 6 regression: custom personas named 'peer-reviewer' or 'teacher-strict' must not
    falsely match exact built-in 'peer'/'teacher' heading checks, and peer adaptation removes '好老师'."""
    asm = _chat_assembler("zh")
    for custom_name in ("peer-reviewer", "teacher-strict"):
        ctx = UnifiedContext(
            user_message="解释一下特征值和特征向量的直观意义",
            active_capability="chat",
            language="zh",
            persona_context=f"## Active Persona\n\n### Persona: {custom_name}\n\nBe thorough.",
            metadata={"_model_tier": "frontier"},
        )
        assert asm._is_peer_persona_active(ctx) is False, custom_name
        mc = resolve_microcards_gate(ctx)
        assert mc.enabled is True, (custom_name, mc)

    # Built-in exact peer persona still adapts empathy directives including "好老师"
    emp = _build_turn4_empathy_directive("zh", affective_state="exam_panic_or_burnout")
    adapted = asm._adapt_policy_base_for_peer(emp)
    assert "好老师" not in adapted
    assert "同龄学友" in adapted


def test_why_invent_plain_talk_no_contradiction_and_fast_path_280_budget() -> None:
    """Bug 7 & 8 regressions: why_invent plain-talk block avoids formal-definition contradiction,
    fast_path preserves full <=280-char EN plain-talk block, and explanation_router stays <1ms."""
    import time

    from deeptutor.services.session.turns.fast_path import build_fast_path_messages

    zh_why_pt = _select_prompt_block("why_invent", "zh", plain_talk=True)
    assert "<details>" in zh_why_pt
    assert "落回严格定义" not in zh_why_pt
    assert len(zh_why_pt) <= MAX_EXPLANATION_SNAPSHOT_CHARS
    assert not zh_why_pt.endswith("…")

    en_why_pt = _select_prompt_block("why_invent", "en", plain_talk=True)
    assert "<details>" in en_why_pt
    assert "anchor cleanly to the formal definition" not in en_why_pt
    assert len(en_why_pt) <= MAX_EXPLANATION_SNAPSHOT_CHARS
    assert not en_why_pt.endswith("…")

    en_explain_pt = _select_prompt_block("explain", "en", plain_talk=True)
    msgs = build_fast_path_messages(
        language="en",
        user_query="Explain Fourier transform in plain english with no formulas",
        followup_question_context={"question": "What is a Fourier transform?"},
        explanation_prompt_block=en_explain_pt,
    )
    assert en_explain_pt in msgs[1]["content"]
    assert "[p.N]" in msgs[1]["content"]

    # Pathological 10k-40k latency SLA regression guard (<1.0ms p95)
    for text, lang in (
        (("为什么" * 3333)[:9999], "zh"),
        (("how does " * 4500)[:40000], "en"),
    ):
        samples = []
        for _ in range(40):
            t0 = time.perf_counter()
            route_explanation_move(user_text=text, language=lang)
            samples.append((time.perf_counter() - t0) * 1000.0)
        samples.sort()
        assert samples[int(0.95 * len(samples))] < 1.0, (lang, samples[-5:])


def test_late_night_word_problem_does_not_falsely_trigger_exam_panic() -> None:
    """Coordinator red-team regression: neutral word problems mentioning '凌晨'
    (e.g. weather/clock problems) must not falsely trip exam_panic_or_burnout."""
    neutral = "某城市凌晨2点气温为-3℃，中午12点上升了8℃，此时气温是多少？"
    assert detect_affective_state(neutral) == "none"
    assert detect_affective_state("凌晨两点的航班准点率怎么算概率？") == "none"
    # Genuine late-night study/exam panic still triggers immediately on Turn 1.
    assert (
        detect_affective_state("凌晨两点还在复习线性代数，明天要考矩阵对角化我好心慌……")
        == "exam_panic_or_burnout"
    )
    assert detect_affective_state("现在凌晨三点了，怎么还是背不下来公式") == "exam_panic_or_burnout"
    assert detect_affective_state("凌晨还在刷题，头都昏了") == "exam_panic_or_burnout"


@pytest.mark.parametrize(
    "question",
    [
        "我还是不懂，为什么要定义极限？",
        "完全看不懂，为什么要引入负数？",
    ],
)
def test_resolved_support_reaches_feynman_router(question: str) -> None:
    controls = _run_guard_controls(question)
    assert controls["affective_state"] != "none"
    assert controls["fsm_decision"].stage == "direct"


def test_anxious_hint_respects_guardian_lock() -> None:
    question = "明天考试，这道题我卡住了，只给一步提示。"
    assert ped.classify_learning_intent(question) == "stuck_hint"
    controls = _run_guard_controls(question, focus_spoiler_lock=True)
    assert controls["strict_lock_problem_guard"]
    assert controls["fsm_decision"].stage in {"try_first", "coach"}
    assert controls["is_problem_turn"]


def test_request_to_check_without_work_is_not_a_submitted_solution() -> None:
    assert not ped.has_user_submitted_solution("我算出来了，你能帮我检查一下吗？")
    assert ped.has_user_submitted_solution("我算出来了，极限为 1，帮我检查一下。")
