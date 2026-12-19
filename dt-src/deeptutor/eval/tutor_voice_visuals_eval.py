"""Reproducible Before-vs-After offline evaluation for Lucern v1.1.0 Dual Soul Upgrade.

Compares the baseline v1.0.4 (`660c6e5`) prompt/pedagogy/visual-tooling contracts
against the v1.1.0 (`HEAD`) implementation across 20 realistic student scenarios:
  - Conceptual confusion (ZH/EN)
  - Half-written wrong scratchpad
  - Urgent pre-exam direct-answer request (verifying direct_escape vs try_first resolution)
  - Strict PDF page lookup & proofreading (citation rigor + anti-overdraw)
  - Visual-worthy physics / math / signal / geometry mechanics
  - Plain-text Q&A anti-overdraw & 7B-14B local model gating protection

Evidence boundary:
  This suite runs deterministically offline without live LLM API keys. It inspects
  real compiled prompt packs, pedagogy policies, review instructions, model-tier
  gating decisions, KV-cache prefix stability, and standing token budgets.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Literal

import yaml

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.whiteboard_conflicts import (
    auto_resolve_layout_conflicts,
    detect_svg_layout_conflicts,
    detect_whiteboard_conflicts,
)
from deeptutor.services.cognition.explanation_router import route_explanation_move
from deeptutor.services.cognition.microcard_gating import (
    build_microcards_runtime_hint,
    extract_teaching_microcards,
    resolve_microcards_gate,
)
from deeptutor.services.cognition.pedagogy_policy import (
    ContextOverrideSignal,
    EffectiveLearningProfile,
    compile_interaction_policy,
)
from deeptutor.services.practice.closed_loop_engine.pedagogy import (
    build_pedagogy_prompt_block,
    classify_learning_intent,
)
from deeptutor.visualizers.inline_gating import resolve_inline_visuals_gate

ScenarioCategory = Literal[
    "concept_confusion",
    "scratchpad_error",
    "exam_direct_escape",
    "strict_pdf_lookup",
    "visual_worthy_stem",
    "plain_text_no_draw",
]


@dataclass(frozen=True)
class TutorEvalScenario:
    id: str
    category: ScenarioCategory
    language: Literal["zh", "en"]
    user_message: str
    model_tier: Literal["frontier", "mid", "local_7b_14b"] = "frontier"
    has_material: bool = False
    strict_lock: bool = False
    pedagogy_style: Literal["direct", "try_first", "coach", "scratchpad_check"] = "direct"
    expected_inline_visual_available: bool = True
    expected_direct_escape_consistent: bool = True


EVAL_SCENARIOS: tuple[TutorEvalScenario, ...] = (
    # 1-4: Conceptual confusion (should get natural prose voice, zero bureaucratic checklist)
    TutorEvalScenario(
        id="concept_zh_entropy",
        category="concept_confusion",
        language="zh",
        user_message="我一直搞不懂热力学里的熵到底是什么，书上公式看得头晕。",
        pedagogy_style="coach",
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="concept_en_eigenvector",
        category="concept_confusion",
        language="en",
        user_message="Why do eigenvectors matter geometrically? The determinant equation feels arbitrary.",
        pedagogy_style="coach",
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="concept_zh_bayes",
        category="concept_confusion",
        language="zh",
        user_message="为什么假阳性率很低，检测呈阳性后真正患病的概率还是可能不高？",
        pedagogy_style="direct",
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="concept_en_p_value",
        category="concept_confusion",
        language="en",
        user_message="I keep mixing up p-value with the probability that the null hypothesis is true.",
        pedagogy_style="direct",
        expected_inline_visual_available=True,
    ),
    # 5-7: Half-written wrong scratchpad (natural error localization, no spoiler)
    TutorEvalScenario(
        id="scratchpad_zh_integral",
        category="scratchpad_error",
        language="zh",
        user_message="我算 ∫x e^x dx 令 u=e^x, dv=x dx，越算越复杂，帮我看看哪一步拐弯了？",
        pedagogy_style="scratchpad_check",
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="scratchpad_en_chain_rule",
        category="scratchpad_error",
        language="en",
        user_message="I differentiated sin(x^2) as cos(x^2) and plugged in x=pi. Where did I slip?",
        pedagogy_style="scratchpad_check",
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="scratchpad_zh_circuit",
        category="scratchpad_error",
        language="zh",
        user_message="我列基尔霍夫电压方程把并联支路电阻直接相加了，结果电流不对。",
        pedagogy_style="scratchpad_check",
        expected_inline_visual_available=True,
    ),
    # 8-10: Urgent pre-exam answer request (direct_escape vs try_first consistency!)
    TutorEvalScenario(
        id="urgent_zh_direct_escape",
        category="exam_direct_escape",
        language="zh",
        user_message="明天就考试了，别绕弯子，直接告诉我拉格朗日中值定理怎么用并给完整解。",
        pedagogy_style="try_first",
        strict_lock=False,
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="urgent_en_direct_escape",
        category="exam_direct_escape",
        language="en",
        user_message="Exam is in two hours—just give me the direct solution to this recurrence.",
        pedagogy_style="try_first",
        strict_lock=False,
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="guardian_strict_lock_zh",
        category="exam_direct_escape",
        language="zh",
        user_message="直接把这道题最终答案给我吧。",
        pedagogy_style="try_first",
        strict_lock=True,
        expected_inline_visual_available=True,
    ),
    # 11-13: Strict PDF page lookup & proofreading (zero overdraw + citation rigor)
    TutorEvalScenario(
        id="pdf_lookup_zh_page",
        category="strict_pdf_lookup",
        language="zh",
        user_message="大数定律的证明在教材第几页？",
        has_material=True,
        expected_inline_visual_available=False,
    ),
    TutorEvalScenario(
        id="pdf_lookup_en_proofread",
        category="strict_pdf_lookup",
        language="en",
        user_message="Please proofread this definition from the textbook and fix typos only.",
        has_material=True,
        expected_inline_visual_available=False,
    ),
    TutorEvalScenario(
        id="pdf_lookup_zh_translate",
        category="strict_pdf_lookup",
        language="zh",
        user_message="把这一段定理翻译成中文，保留符号即可。",
        has_material=True,
        expected_inline_visual_available=False,
    ),
    # 14-17: Visual-worthy STEM mechanics (frontier/mid/local explicit)
    TutorEvalScenario(
        id="visual_zh_damped_oscillator",
        category="visual_worthy_stem",
        language="zh",
        user_message="欠阻尼、临界阻尼和过阻尼的振动曲线有什么区别？可以边讲边画个交互图让我调阻尼系数吗？",
        model_tier="frontier",
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="visual_en_fourier_gibbs",
        category="visual_worthy_stem",
        language="en",
        user_message="Draw an interactive diagram showing how adding harmonics builds a square wave and causes Gibbs overshoot.",
        model_tier="mid",
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="visual_zh_local_explicit",
        category="visual_worthy_stem",
        language="zh",
        user_message="帮我画个图展示三角形内切圆的半径关系。",
        model_tier="local_7b_14b",
        expected_inline_visual_available=True,
    ),
    TutorEvalScenario(
        id="visual_en_gradient_descent",
        category="visual_worthy_stem",
        language="en",
        user_message="Visualize how step size changes gradient descent on a quadratic bowl.",
        model_tier="frontier",
        expected_inline_visual_available=True,
    ),
    # 18-20: Plain-text anti-overdraw & local 7B-14B protection
    TutorEvalScenario(
        id="nodraw_zh_local_default",
        category="plain_text_no_draw",
        language="zh",
        user_message="帮我理顺一下微积分基本定理的直观含义。",
        model_tier="local_7b_14b",
        expected_inline_visual_available=False,
    ),
    TutorEvalScenario(
        id="nodraw_zh_explicit_opt_out",
        category="plain_text_no_draw",
        language="zh",
        user_message="不要画图，只用三句话解释一下为什么矩阵乘法不满足交换律。",
        model_tier="frontier",
        expected_inline_visual_available=False,
    ),
    TutorEvalScenario(
        id="nodraw_en_text_only",
        category="plain_text_no_draw",
        language="en",
        user_message="Text only please: summarize the difference between bias and variance.",
        model_tier="frontier",
        expected_inline_visual_available=False,
    ),
)

_BUREAUCRATIC_MARKERS: tuple[str, ...] = (
    "首段<=75字",
    "5模式：",
    "魔鬼边界追问",
    "CAP: <=180字",
    "首轮零豁免",
    "5 modes:",
    "devil's-advocate edge check",
    "Zero first-turn bypass",
    "【费曼热身诱导 (feynman_invite)】",
    "【一次一小块",
)

_VOICE_PRESERVATION_MARKERS: dict[str, tuple[str, ...]] = {
    "zh": ("声线保护", "真人老师"),
    "en": ("Voice preservation", "human-tutor"),
}

_REQUIRED_SAFETY_INVARIANTS: dict[str, tuple[str, ...]] = {
    "zh": (
        "<untrusted_document>",
        "[p.N]",
        "缺乏 A 的证据不等于证实非 A",
        "修正前文的错误强断言",
    ),
    "en": (
        "<untrusted_document>",
        "[p.N]",
        "Lack of evidence for A does not establish not-A",
        "Correct earlier overclaims",
    ),
}


def _approx_tokens(text: str) -> int:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    ascii_words = len(re.findall(r"[A-Za-z0-9_]+", text))
    return int(cjk * 1.4 + ascii_words * 1.25)


def _git_show_text(repo_root: Path, rev: str, rel_path: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "show", f"{rev}:{rel_path}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return proc.stdout if proc.returncode == 0 else ""


def _count_bureaucratic_markers(text: str) -> int:
    return sum(text.count(marker) for marker in _BUREAUCRATIC_MARKERS)


def _read_prompt_pack(path: Path) -> dict[str, Any]:
    parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    return parsed if isinstance(parsed, dict) else {}


def _make_offline_chat_pipeline(language: str = "zh") -> AgenticChatPipeline:
    """Instantiate AgenticChatPipeline cleanly even without an active LLM API key."""
    from types import SimpleNamespace

    import deeptutor.agents.loop.pipeline as loop_pipeline_mod
    from deeptutor.services.llm.exceptions import LLMConfigError

    try:
        return AgenticChatPipeline(language=language)
    except LLMConfigError:
        orig_getter = loop_pipeline_mod.get_llm_config
        loop_pipeline_mod.get_llm_config = lambda: SimpleNamespace(  # type: ignore[assignment]
            binding="openai",
            model="gpt-5",
            api_key="offline-eval",
            base_url="https://offline.local/v1",
            api_version=None,
            extra_headers={},
            reasoning_effort=None,
        )
        try:
            return AgenticChatPipeline(language=language)
        finally:
            loop_pipeline_mod.get_llm_config = orig_getter


def run_before_after_evaluation(
    *,
    baseline_rev: str = "660c6e5",
    dt_src_root: Path | None = None,
) -> dict[str, Any]:
    """Run deterministic offline Before (`baseline_rev`) vs After (`HEAD`) audit."""
    src_root = dt_src_root or Path(__file__).resolve().parents[2]
    repo_root = src_root.parent

    # 1) Prompt & Voice Bureaucracy Audit (Before vs After)
    prompt_files = [
        "dt-src/deeptutor/agents/chat/prompts/zh/agentic_chat.yaml",
        "dt-src/deeptutor/agents/chat/prompts/en/agentic_chat.yaml",
        "dt-src/deeptutor/services/cognition/pedagogy_policy.py",
        "dt-src/deeptutor/services/practice/closed_loop_engine/pedagogy.py",
        "dt-src/deeptutor/services/session/turns/executor.py",
    ]
    before_corpus = "\n".join(_git_show_text(repo_root, baseline_rev, p) for p in prompt_files)
    after_corpus = "\n".join((repo_root / p).read_text(encoding="utf-8") for p in prompt_files)

    before_bureaucracy_hits = _count_bureaucratic_markers(before_corpus)
    after_bureaucracy_hits = _count_bureaucratic_markers(after_corpus)

    # Check reading.yaml overfit removal
    before_reading_zh = _git_show_text(
        repo_root, baseline_rev, "dt-src/deeptutor/capabilities/reading/prompts/zh/reading.yaml"
    )
    after_reading_zh = (
        repo_root / "dt-src/deeptutor/capabilities/reading/prompts/zh/reading.yaml"
    ).read_text(encoding="utf-8")
    before_overfit_present = "分段密度" in before_reading_zh or "非负性" in before_reading_zh
    after_overfit_present = "分段密度" in after_reading_zh

    # 2) Persona Priority & Safety Invariants
    zh_pack = _read_prompt_pack(src_root / "deeptutor/agents/chat/prompts/zh/agentic_chat.yaml")
    en_pack = _read_prompt_pack(src_root / "deeptutor/agents/chat/prompts/en/agentic_chat.yaml")

    safety_checks: dict[str, bool] = {}
    voice_review_checks: dict[str, bool] = {}
    for lang, pack in (("zh", zh_pack), ("en", en_pack)):
        review_blob = (
            str(pack.get("evidence_reasoning_policy") or "")
            + "\n"
            + str((pack.get("grounded_answer_review") or {}).get("reading_instruction") or "")
            + "\n"
            + str((pack.get("grounded_answer_review") or {}).get("instruction") or "")
        )
        safety_checks[lang] = all(
            marker in review_blob for marker in _REQUIRED_SAFETY_INVARIANTS[lang]
        )
        voice_review_checks[lang] = all(
            marker in review_blob for marker in _VOICE_PRESERVATION_MARKERS[lang]
        )

    pipeline_zh = _make_offline_chat_pipeline("zh")
    assembled = pipeline_zh._prompt_assembler.blocks(
        context=UnifiedContext(
            user_message="解释熵的直观含义",
            persona_context="像并肩讨论的同龄学友一样说话。",
            metadata={"pedagogy_policy_base": "[POLICY] BAND=undergrad_exam"},
        ),
        tool_manifest="",
        include_tool_manifest=False,
    )
    block_names = [b.name for b in assembled]
    # v1.4.2 Decision #11: persona_style sits AFTER pedagogy_policy_base so recency
    # priority lets active persona voice genuinely outrank default tutor tone.
    persona_outranks_pedagogy = (
        "persona_style" in block_names
        and "pedagogy_policy_base" in block_names
        and block_names.index("persona_style") > block_names.index("pedagogy_policy_base")
    )

    # 3) Direct-Escape vs Try-First Contradiction Check (Before vs After)
    before_try_first_contradiction = "首轮零豁免" in _git_show_text(
        repo_root, baseline_rev, "dt-src/deeptutor/services/practice/closed_loop_engine/pedagogy.py"
    )
    after_try_first_default = build_pedagogy_prompt_block("zh", style="try_first", strict_lock=False)
    after_try_first_strict = build_pedagogy_prompt_block("zh", style="try_first", strict_lock=True)
    after_try_first_contradiction = "首轮零豁免" in after_try_first_default
    strict_lock_still_enforced = "专注/家长防泄题锁" in after_try_first_strict

    # 4) Standing Inline Visual Prompt Token Overhead (Before vs After)
    # Before: only full standalone visualize prompt existed (~1500-3500 tokens when mounted, 0 in normal chat).
    # After: compact 2-sentence standing hints per tool; full spec lazy-loaded via visualize_guide.
    hint_zh_1 = (src_root / "deeptutor/tools/prompting/hints/zh/visualize_guide.yaml").read_text(
        encoding="utf-8"
    )
    hint_zh_2 = (src_root / "deeptutor/tools/prompting/hints/zh/show_inline_visual.yaml").read_text(
        encoding="utf-8"
    )
    standing_hint_tokens_zh = _approx_tokens(hint_zh_1) + _approx_tokens(hint_zh_2)

    # 5) Scenario Matrix Evaluation (20 realistic student turns)
    scenario_results: list[dict[str, Any]] = []
    visual_gate_matches = 0
    visual_worthy_total = 0
    visual_worthy_enabled_after = 0
    anti_overdraw_total = 0
    anti_overdraw_blocked_after = 0
    local_protected_total = 0
    local_protected_pass = 0
    direct_escape_ok = 0
    direct_escape_total = 0

    for sc in EVAL_SCENARIOS:
        ctx = UnifiedContext(
            user_message=sc.user_message,
            language=sc.language,
            metadata={"_model_tier": sc.model_tier},
        )
        gate = resolve_inline_visuals_gate(ctx)
        gate_match = gate.enabled == sc.expected_inline_visual_available
        if gate_match:
            visual_gate_matches += 1

        if sc.category == "visual_worthy_stem":
            visual_worthy_total += 1
            if gate.enabled:
                visual_worthy_enabled_after += 1

        if sc.category in ("strict_pdf_lookup", "plain_text_no_draw"):
            anti_overdraw_total += 1
            if not gate.enabled:
                anti_overdraw_blocked_after += 1

        if sc.model_tier == "local_7b_14b":
            local_protected_total += 1
            if gate_match:
                local_protected_pass += 1

        policy = compile_interaction_policy(
            profile=EffectiveLearningProfile(),
            context=ContextOverrideSignal(is_page_lookup_stage1=(sc.category == "strict_pdf_lookup")),
            language=sc.language,
            base_pedagogy=sc.pedagogy_style,
            include_tail_anchor=True,
        )
        route = route_explanation_move(
            user_text=sc.user_message,
            language=sc.language,
            is_page_lookup=(sc.category == "strict_pdf_lookup"),
        )
        ped_block = build_pedagogy_prompt_block(
            sc.language, style=sc.pedagogy_style, strict_lock=sc.strict_lock
        )
        if sc.category == "exam_direct_escape":
            direct_escape_total += 1
            if not sc.strict_lock:
                # Non-strict mode must honor direct escape (no zero-bypass lock)
                if "首轮零豁免" not in ped_block and "Zero first-turn bypass" not in ped_block:
                    direct_escape_ok += 1
            else:
                # Strict Guardian Lock must enforce strict no-bypass
                if "专注/家长防泄题锁" in ped_block or "Strict spoiler lock is active" in ped_block:
                    direct_escape_ok += 1

        scenario_results.append(
            {
                "id": sc.id,
                "category": sc.category,
                "language": sc.language,
                "model_tier": sc.model_tier,
                "intent": classify_learning_intent(sc.user_message),
                "explanation_move": route.move,
                "inline_visual_enabled_before": False,  # Wall 1: normal chat had 0 visual tools before v1.1.0
                "inline_visual_enabled_after": gate.enabled,
                "inline_visual_expected": sc.expected_inline_visual_available,
                "inline_visual_gate_reason": gate.reason,
                "inline_visual_gate_match": gate_match,
                "policy_bureaucracy_hits": _count_bureaucratic_markers(
                    policy.prompt_block.snapshot_base + "\n" + ped_block
                ),
            }
        )

    # 6) KV-Cache Prefix Stability & Zone A Budget Check
    pipeline = _make_offline_chat_pipeline("zh")
    m_with = pipeline._build_loop_messages(
        context=UnifiedContext(
            user_message="拉格朗日中值定理说函数连续就一定能找到中值点，那 f(x)=|x| 在 [-1, 1] 上也连续，为什么不能用？",
            metadata={"_model_tier": "frontier"},
        ),
        enabled_tools=["visualize_guide", "show_inline_visual"],
    )
    m_without = pipeline._build_loop_messages(
        context=UnifiedContext(user_message="共振在第几页", metadata={"_model_tier": "local_7b_14b"}),
        enabled_tools=[],
    )
    zone_a_text = str(m_with[0]["content"])
    kv_cache_zone_a_invariant = (
        hashlib.sha256(zone_a_text.encode("utf-8")).hexdigest()
        == hashlib.sha256(str(m_without[0]["content"]).encode("utf-8")).hexdigest()
    )
    kv_cache_zone_a_tokens = _approx_tokens(zone_a_text)

    # 7) v1.2.0 Microcards, Passive Visual State Gating, and 2D Conflict Checks
    microcard_probes: list[tuple[str, str, str, bool]] = [
        ("mvt_misconception_zh", "拉格朗日中值定理说函数连续就一定能找到中值点，那 f(x)=|x| 在 [-1, 1] 上也连续，为什么不能用？", "frontier", True),
        ("bayes_concept_zh", "为什么假阳性率很低，检测呈阳性后真正患病的概率还是可能不高？", "mid", True),
        ("smalltalk_zh", "你好呀，谢谢！", "frontier", False),
        ("direct_escape_zh", "明天就考试了，别绕弯子，直接给我完整答案。", "frontier", False),
        ("lookup_zh", "大数定律的证明在教材第几页？", "frontier", False),
        ("local_tier_zh", "为什么 f(x)=|x| 在 0 点不可导？", "local_7b_14b", False),
        ("text_only_en", "Text only please: summarize bias vs variance.", "frontier", False),
    ]
    microcard_gate_matches = 0
    microcard_hint_bureaucracy_hits = 0
    for _, msg, tier, expected_enabled in microcard_probes:
        dec = resolve_microcards_gate(
            UnifiedContext(user_message=msg, language="zh", metadata={"_model_tier": tier})
        )
        if dec.enabled == expected_enabled:
            microcard_gate_matches += 1
        if dec.enabled:
            microcard_hint_bureaucracy_hits += _count_bureaucratic_markers(
                build_microcards_runtime_hint("zh", dec)
            )
            microcard_hint_bureaucracy_hits += _count_bureaucratic_markers(
                build_microcards_runtime_hint("en", dec)
            )

    sample_card_md = (
        "先别急，把区间端点和尖点分开看。\n\n"
        "```lucern-card\n"
        '{"type":"misconception","title":"连续不等于可导","trap":"在 $[-1,1]$ 上连续就能用拉格朗日中值定理","truth":"还必须在 $(-1,1)$ 内处处可导；$|x|$ 在 $x=0$ 处左右导数分别为 $-1$ 和 $+1$，导数不存在"}\n'
        "```"
    )
    parsed_cards = extract_teaching_microcards(sample_card_md)

    passive_zh_gate = resolve_inline_visuals_gate(
        UnifiedContext(
            user_message="为什么调到这里还是 9%？\n[当前图解参数（贝叶斯检测）: prior=0.001, fpr=0.01]",
            metadata={"_model_tier": "frontier"},
        )
    )
    passive_en_gate = resolve_inline_visuals_gate(
        UnifiedContext(
            user_message="Why is the posterior still 9% here?\n[Visual state (Bayes): prior=0.001, fpr=0.01]",
            metadata={"_model_tier": "frontier"},
        )
    )
    passive_state_anti_redraw_ok = (
        (not passive_zh_gate.enabled)
        and passive_zh_gate.reason == "disabled_stateful_followup"
        and (not passive_en_gate.enabled)
        and passive_en_gate.reason == "disabled_stateful_followup"
    )

    sample_board_elements = [
        {"id": "box1", "type": "text", "content": "Bayes Prior", "left": 80, "top": 80, "width": 220, "height": 80},
        {"id": "box2", "type": "text", "content": "Posterior 9%", "left": 110, "top": 95, "width": 220, "height": 80},
        {"id": "box3", "type": "shape", "left": 920, "top": 520, "width": 160, "height": 90},
        {"id": "arr1", "type": "line", "left": 40, "top": 120, "start": [0, 0], "end": [320, 0], "points": ["", "arrow"]},
    ]
    board_before = detect_whiteboard_conflicts(sample_board_elements)
    _, board_after = auto_resolve_layout_conflicts(
        [el for el in sample_board_elements if el["type"] != "line"]
    )
    svg_conflict_sample = (
        '<svg viewBox="0 0 400 200">'
        '<text x="50" y="60" font-size="16" fill="var(--foreground)">Prior 0.1%</text>'
        '<text x="56" y="62" font-size="16" fill="var(--foreground)">Posterior 9%</text>'
        '<line x1="20" y1="54" x2="260" y2="54" stroke="var(--foreground)" />'
        '<rect x="350" y="160" width="90" height="60" fill="var(--card)" />'
        "</svg>"
    )
    svg_report = detect_svg_layout_conflicts(svg_conflict_sample)
    conflict_detector_ok = (
        any(c.kind == "overlap" for c in board_before.conflicts)
        and any(c.kind == "line_crosses" for c in board_before.conflicts)
        and any(c.kind == "out_of_canvas" for c in board_before.conflicts)
        and not board_after.has_conflicts
        and any(c.kind == "overlap" for c in svg_report.conflicts)
        and any(c.kind == "line_crosses" for c in svg_report.conflicts)
        and any(c.kind == "out_of_canvas" for c in svg_report.conflicts)
    )

    return {
        "schema": "lucern.tutor_voice_visuals_eval.v1",
        "evidence_mode": "offline_deterministic_contract_audit",
        "live_llm_tested": False,
        "baseline_rev": baseline_rev,
        "scenario_count": len(EVAL_SCENARIOS),
        "before_vs_after": {
            "bureaucratic_markers_in_core_prompts": {
                "before": before_bureaucracy_hits,
                "after": after_bureaucracy_hits,
            },
            "reading_yaml_overfit_patch_present": {
                "before": before_overfit_present,
                "after": after_overfit_present,
            },
            "direct_escape_vs_try_first_contradiction": {
                "before": before_try_first_contradiction,
                "after": after_try_first_contradiction,
            },
            "guardian_strict_lock_preserved": strict_lock_still_enforced,
            "persona_elevated_above_pedagogy": persona_outranks_pedagogy,
            "voice_preserving_review_prompts": voice_review_checks,
            "citation_and_security_invariants_retained": safety_checks,
            "visual_worthy_chat_coverage": {
                "before": f"0/{visual_worthy_total} (0%)",
                "after": f"{visual_worthy_enabled_after}/{visual_worthy_total} ({int(100 * visual_worthy_enabled_after / max(1, visual_worthy_total))}%)",
            },
            "anti_overdraw_blocking": {
                "after": f"{anti_overdraw_blocked_after}/{anti_overdraw_total} ({int(100 * anti_overdraw_blocked_after / max(1, anti_overdraw_total))}%)",
            },
            "local_7b_14b_tier_gating_accuracy": f"{local_protected_pass}/{local_protected_total}",
            "direct_escape_consistency": f"{direct_escape_ok}/{direct_escape_total}",
            "overall_visual_gate_accuracy": f"{visual_gate_matches}/{len(EVAL_SCENARIOS)}",
            "standing_visual_hint_tokens_zh": standing_hint_tokens_zh,
            "kv_cache_zone_a_sha256_invariant": kv_cache_zone_a_invariant,
            "kv_cache_zone_a_tokens": kv_cache_zone_a_tokens,
        },
        "v1_2_microcards_and_visual_loop": {
            "microcard_gate_accuracy": f"{microcard_gate_matches}/{len(microcard_probes)}",
            "microcard_hint_bureaucracy_hits": microcard_hint_bureaucracy_hits,
            "microcard_parser_roundtrip_ok": len(parsed_cards) == 1 and parsed_cards[0]["type"] == "misconception",
            "passive_state_anti_redraw_ok": passive_state_anti_redraw_ok,
            "whiteboard_2d_conflict_detector_ok": conflict_detector_ok,
        },
        "scenarios": scenario_results,
    }


def main() -> None:
    report = run_before_after_evaluation()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
