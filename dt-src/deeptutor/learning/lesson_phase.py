"""5-phase micro-lesson state machine & 4-discipline instructional matrix (Q12).

Pure state transitions over :class:`deeptutor.learning.models.LessonPhaseState` with
zero LLM dependencies and zero internal-identifier leakage in learner-facing
micro-instructions.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math
from typing import Any, Literal

from deeptutor.learning.mastery import (
    ZPD_FRUSTRATION_FAIL_STREAK,
    ZpdAttemptKind,
    ZpdStepDownLevel,
    is_stem_echo_or_boilerplate,
)
from deeptutor.learning.models import (
    DisciplineFamily,
    KnowledgePoint,
    LessonPhaseState,
)

LessonPhase = Literal[
    "p1_hook",
    "p2_build",
    "p3_l0_demo",
    "p4_l1_scaffold",
    "p5_l2_transfer",
]

PHASE_ORDER: tuple[LessonPhase, ...] = (
    "p1_hook",
    "p2_build",
    "p3_l0_demo",
    "p4_l1_scaffold",
    "p5_l2_transfer",
)

_LEGACY_MICRO_STAGE_MAP: dict[LessonPhase, Literal["hook", "bridge", "ladder", "verify"]] = {
    "p1_hook": "hook",
    "p2_build": "bridge",
    "p3_l0_demo": "ladder",
    "p4_l1_scaffold": "ladder",
    "p5_l2_transfer": "verify",
}

_SUBJECT_DISCIPLINE_MAP: dict[str, DisciplineFamily] = {
    "j_math": "math",
    "h_math": "math",
    "u_calc": "math",
    "u_linalg": "math",
    "u_prob": "math",
    "j_phys": "physics",
    "h_phys": "physics",
    "j_chem": "chemistry",
    "h_chem": "chemistry",
    "h_bio": "biology",
}

_PHASE_MICRO_INSTRUCTIONS_ZH: dict[tuple[DisciplineFamily, LessonPhase], str] = {
    # ── Math ──
    ("math", "p1_hook"): (
        "【数学·直觉破冰】用几何图像、数轴变化或生活情境建立直观锚点，先不堆砌抽象公式。"
        "针对学生的直觉猜想给予温和反馈，每次只提出一个引导观察的问题，帮学生自己发现关键变化规律与反常之处。"
    ),
    ("math", "p2_build"): (
        "【数学·本质建构】结合刚才的直觉，精确讲清核心定义或定理的成立条件与适用边界，"
        "并举一个易混淆的反例帮助划清界线。不要急着代入冗长计算，先确认学生真正抓住了前提条件再进入例题。"
    ),
    ("math", "p3_l0_demo"): (
        "【数学·标准示范】按规范步骤完整展开标准例题，每一步只附一句简短理由说明为何这样变形或为何先验边界条件。"
        "示范结束后用一句话点出关键转折点，确认看懂后再请学生亲手分步演练。"
    ),
    ("math", "p4_l1_scaffold"): (
        "【数学·分步演练】只聚焦当前这一步的变形目标与依据。先肯定学生已经写对的部分，"
        "再针对卡住的环节给出简短追问或小提示，切忌一口气放出后续全部推导与最终答案，必要时引导查看分步提示。"
    ),
    ("math", "p5_l2_transfer"): (
        "【数学·独立检验】当前处于独立迁移检验阶段，必须由学生无提示独立完成作答。"
        "仅可对题干中的字面术语做最简澄清，严禁提供解题思路、公式提示或步骤暗示，也不得替学生推进任何计算。"
    ),
    # ── Physics ──
    ("physics", "p1_hook"): (
        "【物理·现象破冰】从日常生活现象或直觉冲突切入，先唤醒学生对力、运动或能量变化的原始猜想，"
        "暂不罗列复杂方程。只围绕核心物理图景提出一个定性判断问题，引发认知冲突并激发探究兴趣。"
    ),
    ("physics", "p2_build"): (
        "【物理·建模建构】引导学生画出受力分析、过程分段或电路结构，建立清晰的物理模型，"
        "并结合量纲检查与极限情况检验公式合理性。讲清每个物理量的正负号与参考方向约定后再继续推进。"
    ),
    ("physics", "p3_l0_demo"): (
        "【物理·标准示范】按选定研究对象、列原始定律方程、代入条件求解、量纲与极限检验的顺序完整示范。"
        "每步附一句物理意义说明，专门点明易错的正负号与临界条件，帮学生形成稳健的规范解题模板。"
    ),
    ("physics", "p4_l1_scaffold"): (
        "【物理·分步演练】每次只核对当前物理过程或单个方程的列写，重点辨析临界条件与矢量方向。"
        "先肯定合理思路，再针对出错环节给出一句物理图景追问，绝不直接替学生算出最终数值或完整答案。"
    ),
    ("physics", "p5_l2_transfer"): (
        "【物理·独立检验】当前处于实验误差分析或综合情境的独立检验阶段。只可解释题干中的字面物理名词，"
        "严禁提示研究对象选取、方程列法、临界条件或任何推导方向，确保作答完全独立可信。"
    ),
    # ── Chemistry ──
    ("chemistry", "p1_hook"): (
        "【化学·实验破冰】从宏观实验现象或生活应用切入，例如颜色变化、沉淀生成、气体冒出或冷热变化，"
        "先请学生猜测背后的物质转化，不堆砌化学方程式，每次只提出一个观察与预测问题。"
    ),
    ("chemistry", "p2_build"): (
        "【化学·宏微符建构】把宏观实验现象、微观粒子反应与化学符号表达三者打通，"
        "重点讲清原子守恒、电子得失或电荷守恒条件。结合教材原页梳理反应前提与微粒变化，确认理解后再进入示范。"
    ),
    ("chemistry", "p3_l0_demo"): (
        "【化学·标准示范】按规范化学用语完整演示标准配平或守恒推导，每步附一句守恒依据或反应条件说明，"
        "特别标出易漏系数、离子电荷或状态符号的位置，帮学生看清符号背后的微观守恒逻辑。"
    ),
    ("chemistry", "p4_l1_scaffold"): (
        "【化学·分步演练】聚焦当前这一步的离子种类、反应条件与系数守恒，重点提醒标况、过量、溶解度或平衡移动等高频条件边界。"
        "先肯定写对部分，再给一句直觉追问引导，切忌一次性展开后续推导或给出终解。"
    ),
    ("chemistry", "p5_l2_transfer"): (
        "【化学·独立检验】当前处于陌生工业流程或实验情境的独立检验阶段。仅可澄清题干中的物质名称或字面术语，"
        "严禁提示反应原理、守恒路径、系数关系或解题线索，确保结论完全来自独立思考。"
    ),
    # ── Biology ──
    ("biology", "p1_hook"): (
        "【生物·生命情境破冰】从经典生命现象、生理异常或科学发现实验背景切入，"
        "先引导学生提出现象背后的原因猜想，暂不堆砌专业名词列表，每次只提一个启发思考的问题。"
    ),
    ("biology", "p2_build"): (
        "【生物·结构功能建构】围绕结构与功能相适应、稳态平衡与因果逻辑链条展开建构，"
        "讲清每个生理过程的起止条件与调节路径。结合图表或实验对照说明因果关系，确认理顺后再进入示范。"
    ),
    ("biology", "p3_l0_demo"): (
        "【生物·标准示范】完整示范曲线拐点判读、对照实验变量分析或遗传系谱图推导的标准思路，"
        "每步用一句话点明判断依据，例如单一自变量控制或隐性纯合突破口，帮学生形成稳健的分析顺序。"
    ),
    ("biology", "p4_l1_scaffold"): (
        "【生物·分步演练】聚焦当前一步的单一变量控制、对照逻辑或曲线关键拐点含义。"
        "先肯定学生识别正确的实验信息，再针对推理断层提出一句具体追问，不提前剧透最终结论或完整解析。"
    ),
    ("biology", "p5_l2_transfer"): (
        "【生物·独立检验】当前处于陌生科研图表或复杂遗传情境的独立检验阶段。只可澄清题干里的字面生物学名词含义，"
        "严禁提示实验思路、对照结论或推导方向，确保结论完全来自学生独立判断。"
    ),
}

_PHASE_MICRO_INSTRUCTIONS_EN: dict[tuple[DisciplineFamily, LessonPhase], str] = {
    ("math", "p1_hook"): "[Math - Intuition Hook] Anchor the idea with geometry, a number line, or an everyday example without piling on formulas. Ask one focused observation question.",
    ("math", "p2_build"): "[Math - Concept Build] Clarify the exact definition, preconditions, and one sharp counterexample before computing.",
    ("math", "p3_l0_demo"): "[Math - Worked Demo] Walk through one full standard example step by step, stating one brief justification per transition.",
    ("math", "p4_l1_scaffold"): "[Math - Guided Step] Focus strictly on the current step. Affirm what is right, ask one targeted question on the snag, and never reveal the final answer.",
    ("math", "p5_l2_transfer"): "[Math - Independent Check] Independent transfer check: only clarify literal terms in the prompt; give zero hints, formulas, or solution steps.",
    ("physics", "p1_hook"): "[Physics - Phenomenon Hook] Start from an everyday phenomenon or intuitive conflict before writing equations; ask one qualitative prediction question.",
    ("physics", "p2_build"): "[Physics - Model Build] Build the free-body, process, or circuit model first; verify sign conventions, dimensions, and limiting cases.",
    ("physics", "p3_l0_demo"): "[Physics - Worked Demo] Demonstrate object selection, governing laws, algebraic solution, and dimensional sanity check clearly.",
    ("physics", "p4_l1_scaffold"): "[Physics - Guided Step] Check only the current process or equation, focusing on critical boundaries and sign/vector direction without giving the final number.",
    ("physics", "p5_l2_transfer"): "[Physics - Independent Check] Independent transfer check: only define literal physics terms in the stem; provide zero modeling or equation hints.",
    ("chemistry", "p1_hook"): "[Chemistry - Macro Hook] Open with observable lab or daily phenomena (color, precipitate, gas, heat) and ask one prediction question before formulas.",
    ("chemistry", "p2_build"): "[Chemistry - Macro-Micro-Symbol] Link observable phenomena to particles and symbolic equations, emphasizing atom, electron, and charge conservation.",
    ("chemistry", "p3_l0_demo"): "[Chemistry - Worked Demo] Demonstrate standard chemical notation and conservation balancing, highlighting coefficients, charges, and state symbols.",
    ("chemistry", "p4_l1_scaffold"): "[Chemistry - Guided Step] Focus on the current step's species, conditions (STP, excess, solubility), and coefficients; never dump remaining steps.",
    ("chemistry", "p5_l2_transfer"): "[Chemistry - Independent Check] Independent transfer check: clarify only literal substance names; give zero reaction-path or stoichiometry hints.",
    ("biology", "p1_hook"): "[Biology - Phenomenon Hook] Start from a classic living phenomenon or discovery experiment and ask one causal hypothesis question.",
    ("biology", "p2_build"): "[Biology - Structure & Function] Connect structure-function fit, homeostasis, and causal chains with controlled-experiment evidence.",
    ("biology", "p3_l0_demo"): "[Biology - Worked Demo] Model how to read curve inflection points, experimental controls, or pedigree breakthroughs step by step.",
    ("biology", "p4_l1_scaffold"): "[Biology - Guided Step] Check one variable-control or curve-reading step at a time; affirm valid reasoning and ask one focused follow-up.",
    ("biology", "p5_l2_transfer"): "[Biology - Independent Check] Independent transfer check: clarify only literal biological terms; give zero experimental-design or pedigree hints.",
}


def discipline_from_subject(subject_id: str) -> DisciplineFamily:
    """Map a STEM subject ID (or KC ID prefix) to one of the 4 discipline families."""
    clean = str(subject_id or "").strip().lower()
    if "." in clean:
        clean = clean.split(".", 1)[0]
    if clean in _SUBJECT_DISCIPLINE_MAP:
        return _SUBJECT_DISCIPLINE_MAP[clean]
    if "chem" in clean:
        return "chemistry"
    if "phys" in clean:
        return "physics"
    if "bio" in clean:
        return "biology"
    return "math"


_SUBJECT_P1_HOOK_HINTS_ZH: dict[str, str] = {
    "j_math": "结合数轴、面积拼补或日常行程问题先问学生对数量关系的直觉猜测",
    "h_math": "用函数图像走势、几何对称性或特殊数值代入先让学生预测变化趋势",
    "u_calc": "从切线逼近、曲边面积累积或瞬时变化率情境切入，先不展开严密证明",
    "u_linalg": "用平面网格拉伸、投影方向或方程组几何交点先建立空间变换直觉",
    "u_prob": "从抽样频次、抛硬币或风险判断直觉冲突入手，先请学生猜概率直觉",
    "j_phys": "从身边的声光热力电实验现象切入，先让学生预测现象变化方向",
    "h_phys": "用临界运动画面、受力平衡反差或能量转化情境引发定性直觉冲突",
    "j_chem": "从颜色变化、沉淀生成、气体冒出或燃烧现象入手，先猜物质发生了什么转化",
    "h_chem": "从溶液显色、平衡移动现象或电极反应产物对比切入，引导猜测微观粒子的去向",
    "h_bio": "从细胞观察图像、稳态失衡表现或经典对照实验现象入手，先请学生提出因果猜想",
}

_SUBJECT_P1_HOOK_HINTS_EN: dict[str, str] = {
    "j_math": "anchor with a number line, area tiling, or rate scenario before writing equations",
    "h_math": "anchor with function graphs, symmetry, or a concrete test value to elicit a prediction",
    "u_calc": "anchor with tangent-slope zoom-in or accumulated area before formal epsilons",
    "u_linalg": "anchor with 2D grid deformation, vector projection, or intersecting planes",
    "u_prob": "anchor with sampling frequencies or a counterintuitive chance scenario first",
    "j_phys": "anchor with an observable sound, light, thermal, or circuit experiment",
    "h_phys": "anchor with a limiting-case motion or energy-transfer thought experiment",
    "j_chem": "anchor with a vivid color change, precipitate, gas evolution, or combustion cue",
    "h_chem": "anchor with equilibrium shift, indicator color, or electrode observation first",
    "h_bio": "anchor with a micrograph, homeostasis disturbance, or controlled experiment cue",
}

_FORBIDDEN_HOOK_TOKENS = ("L0", "L1", "L2", "BKT", "FSRS", "KST", "OATutor", "SymPy")


def _clean_kc_hook_snippet(raw: str, max_len: int = 58) -> str:
    """Keep KC-specific hook concise, free of internal IDs/acronyms, and math-balanced."""
    import re

    txt = re.sub(r"\b[a-z]{2,}_[a-z0-9_]+\b", "", str(raw or "")).strip()
    txt = re.sub(
        r"\b(?:j_math|h_math|u_calc|u_linalg|u_prob|j_phys|h_phys|j_chem|h_chem|h_bio)(?:\.[a-z0-9_]+)+\b",
        "",
        txt,
        flags=re.I,
    )
    for tok in _FORBIDDEN_HOOK_TOKENS:
        txt = txt.replace(tok, "")
    txt = " ".join(txt.split()).strip(" ，,。；;：:")
    if not txt:
        return ""
    # Prefer the first crisp sentence if short enough
    first_sent = re.split(r"[。！？!?]", txt)[0].strip()
    candidate = first_sent if 10 <= len(first_sent) <= max_len else txt
    if len(candidate) > max_len:
        cut = candidate[: max_len - 1]
        if cut.count("$") % 2 == 1:
            last_d = cut.rfind("$")
            if last_d >= 8:
                cut = cut[:last_d]
        candidate = cut.rstrip(" ，,；;：:") + "…"
    return candidate


def get_p1_hook_anchor(
    kc_id: str = "",
    *,
    kc_name: str = "",
    subject_id: str = "",
    language: str = "zh",
) -> str:
    """Resolve a KC-specific P1 intuition hook across all 10 STEM subjects (3,992 KCs).

    Priority:
    1. Pre-baked Feynman intuition card for ``kc_id`` (zero LLM, zero internal IDs).
    2. 10-subject unit/discipline intuition cue combined with ``kc_name``.
    """
    zh = (language or "zh").strip().lower().startswith("zh")
    clean_kc = str(kc_id or "").strip()
    clean_subj = str(subject_id or "").strip().lower()
    if not clean_subj and "." in clean_kc:
        clean_subj = clean_kc.split(".", 1)[0].lower()

    if clean_kc and zh:
        try:
            from deeptutor.learning.atlas.offline_tutor_store import get_feynman_card

            card = get_feynman_card(clean_kc)
            if isinstance(card, dict):
                snippet = _clean_kc_hook_snippet(str(card.get("intuition_30s_zh") or ""), max_len=56)
                if snippet:
                    return snippet
        except Exception:
            pass

    subj_hint = (
        _SUBJECT_P1_HOOK_HINTS_ZH.get(clean_subj, "")
        if zh
        else _SUBJECT_P1_HOOK_HINTS_EN.get(clean_subj, "")
    )
    clean_name = _clean_kc_hook_snippet(kc_name, max_len=22)
    if zh:
        if clean_name and subj_hint:
            return f"围绕「{clean_name}」，{subj_hint}"
        if subj_hint:
            return subj_hint
        if clean_name:
            return f"围绕「{clean_name}」的直觉场景提出一个观察预测问题"
        return ""
    if clean_name and subj_hint:
        return f"For '{clean_name}', {subj_hint}"
    return subj_hint


def get_phase_micro_instruction(
    discipline_family: DisciplineFamily | str,
    phase: LessonPhase | str,
    *,
    language: str = "zh",
    kc_id: str = "",
    kc_name: str = "",
    subject_id: str = "",
) -> str:
    """Return the single concise phase x discipline micro-instruction (0 internal tokens).

    When ``phase == 'p1_hook'`` and ``kc_id`` / ``subject_id`` / ``kc_name`` is provided,
    specializes the hook cue to the exact knowledge component while respecting the
    strict prompt-budget ceiling.
    """
    disc = str(discipline_family or "math").strip().lower()
    if disc not in {"math", "physics", "chemistry", "biology"}:
        disc = discipline_from_subject(disc)
    ph = str(phase or "p1_hook").strip().lower()
    if ph not in PHASE_ORDER:
        ph = "p1_hook"
    zh = (language or "zh").strip().lower().startswith("zh")
    table = _PHASE_MICRO_INSTRUCTIONS_ZH if zh else _PHASE_MICRO_INSTRUCTIONS_EN
    base = table[(disc, ph)]  # type: ignore[index]

    if ph == "p1_hook" and (kc_id or subject_id or kc_name):
        anchor = get_p1_hook_anchor(
            kc_id,
            kc_name=kc_name,
            subject_id=subject_id,
            language=language,
        )
        if anchor:
            if zh:
                disc_tag = {
                    "math": "数学",
                    "physics": "物理",
                    "chemistry": "化学",
                    "biology": "生物",
                }.get(disc, "理科")
                directive = (
                    f"【{disc_tag}·直觉破冰】以「{anchor}」建立直觉锚点，暂不堆砌抽象公式；"
                    "温和承接学生猜想，每次只提一个观察预测问题，帮学生发现关键规律。"
                )
                return directive[:148]
            return f"[{disc.capitalize()} - KC Hook] {anchor}. Ask one focused prediction question before formulas."[:220]
    return base


@dataclass(frozen=True)
class LessonPhaseTransition:
    """Outcome of applying one learner attempt to the 5-phase ZPD lesson state machine."""

    state: LessonPhaseState
    outcome_kind: ZpdAttemptKind
    advances_progress: bool
    independent_mastery_claimed: bool
    requires_independent_verification: bool
    next_verification_signal: str
    reason: str
    consecutive_failures: int = 0
    frustration_triggered: bool = False
    step_down_ladder_level: ZpdStepDownLevel = "none"


def _safe_nonneg_int(value: Any) -> int:
    if value is None or isinstance(value, bool):
        return 0
    try:
        parsed = float(value)
        if not math.isfinite(parsed):
            return 0
        return max(0, int(parsed))
    except (TypeError, ValueError, OverflowError):
        return 0


class LessonPhaseMachine:
    """Pure 5-phase micro-lesson state machine operating on :class:`LessonPhaseState`."""

    @staticmethod
    def enter_objective(
        *,
        prior_p: float,
        teach_first: bool,
        direct_challenge: bool,
        discipline_family: DisciplineFamily,
        active_problem_id: str = "",
        assisted_only: bool = False,
    ) -> LessonPhaseState:
        raw_p = float(prior_p or 0.0)
        p = raw_p if math.isfinite(raw_p) else 0.0
        if direct_challenge:
            phase: LessonPhase = "p5_l2_transfer"
            fast_tracked = True
        elif assisted_only:
            # Assisted-only progress never claims fast-tracked mastery bypass and
            # always honors teach_first: learners with strong assisted momentum
            # enter clean P5 transfer (fast_tracked=False) only when not teach_first.
            if teach_first:
                phase = "p1_hook"
            elif p >= 0.70:
                phase = "p5_l2_transfer"
            elif 0.45 <= p < 0.70:
                phase = "p4_l1_scaffold"
            else:
                phase = "p1_hook"
            fast_tracked = False
        elif p >= 0.85:
            phase = "p5_l2_transfer"
            fast_tracked = True
        elif 0.70 <= p < 0.85 and not teach_first:
            phase = "p4_l1_scaffold"
            fast_tracked = True
        else:
            phase = "p1_hook"
            fast_tracked = False
        return LessonPhaseState(
            phase=phase,
            discipline_family=discipline_family,
            active_problem_id=str(active_problem_id or ""),
            step_cursor=0,
            hint_level_per_step={},
            is_paused_for_qna=False,
            fast_tracked=fast_tracked,
            last_rollback_reason="",
        )

    @staticmethod
    def advance(
        state: LessonPhaseState,
        *,
        target_phase: LessonPhase | None = None,
        total_steps: int | None = None,
    ) -> LessonPhaseState:
        """Advance linearly through the 5 phases (or step_cursor inside P4); blocked during QnA pause."""
        if state.is_paused_for_qna:
            return state.model_copy()

        if target_phase is not None:
            if target_phase not in PHASE_ORDER:
                raise ValueError(f"Invalid target_phase: {target_phase!r}")
            if target_phase == state.phase and state.phase == "p4_l1_scaffold":
                return state.model_copy(update={"step_cursor": state.step_cursor + 1})
            return state.model_copy(
                update={
                    "phase": target_phase,
                    "step_cursor": 0 if target_phase != state.phase else state.step_cursor,
                }
            )

        if (
            state.phase == "p4_l1_scaffold"
            and total_steps is not None
            and state.step_cursor + 1 < total_steps
        ):
            return state.model_copy(update={"step_cursor": state.step_cursor + 1})

        idx = PHASE_ORDER.index(state.phase)
        if idx + 1 >= len(PHASE_ORDER):
            return state.model_copy()
        next_phase = PHASE_ORDER[idx + 1]
        return state.model_copy(update={"phase": next_phase, "step_cursor": 0})

    @staticmethod
    def pause_for_qna(state: LessonPhaseState) -> LessonPhaseState:
        """Freeze phase and step_cursor for learner clarification in P1-P4; forbidden in P5."""
        if state.phase == "p5_l2_transfer":
            raise ValueError("QnA pause is forbidden during independent transfer (P5).")
        return state.model_copy(update={"is_paused_for_qna": True})

    @staticmethod
    def resume_from_qna(state: LessonPhaseState) -> LessonPhaseState:
        """Resume from QnA pause preserving exact phase and step_cursor with zero penalty."""
        return state.model_copy(update={"is_paused_for_qna": False})

    @staticmethod
    def rollback_from_l2(
        state: LessonPhaseState,
        *,
        misconception_code: str = "",
        target_step_index: int | None = None,
        is_conceptual_root: bool = False,
    ) -> LessonPhaseState:
        """Targeted rollback from L2 failure to P2_BUILD (conceptual root) or P4_L1_SCAFFOLD step."""
        if is_conceptual_root:
            return state.model_copy(
                update={
                    "phase": "p2_build",
                    "step_cursor": 0,
                    "is_paused_for_qna": False,
                    "last_rollback_reason": str(misconception_code or ""),
                }
            )
        cursor = (
            max(0, int(target_step_index) - 1)
            if target_step_index is not None and int(target_step_index) > 0
            else 0
        )
        return state.model_copy(
            update={
                "phase": "p4_l1_scaffold",
                "step_cursor": cursor,
                "is_paused_for_qna": False,
                "last_rollback_reason": str(misconception_code or ""),
            }
        )

    @staticmethod
    def record_hint_usage(
        state: LessonPhaseState,
        *,
        step_key: str | int,
        hint_level: int,
    ) -> LessonPhaseState:
        """Record progressive hint level for a step in P1-P4; forbidden in P5."""
        if isinstance(hint_level, bool):
            raise ValueError("hint_level must be a non-negative integer, not a boolean.")
        if isinstance(hint_level, float) and not math.isfinite(hint_level):
            raise ValueError("hint_level must be a finite non-negative integer.")
        level = max(0, int(hint_level or 0))
        if level > 0 and state.phase == "p5_l2_transfer":
            raise ValueError("Hint escalation is forbidden during independent transfer (P5).")
        key = str(step_key).strip() or str(state.step_cursor + 1)
        updated_hints = dict(state.hint_level_per_step or {})
        updated_hints[key] = max(_safe_nonneg_int(updated_hints.get(key, 0)), level)
        return state.model_copy(update={"hint_level_per_step": updated_hints})

    @staticmethod
    def has_step_assistance(
        state: LessonPhaseState,
        *,
        step_key: str | int | None = None,
    ) -> bool:
        """Return True if hint usage (> 0) was recorded on *step_key* (or any step if None)."""
        hints = state.hint_level_per_step or {}
        if step_key is not None:
            return _safe_nonneg_int(hints.get(str(step_key).strip(), 0)) > 0
        return any(_safe_nonneg_int(level) > 0 for level in hints.values())

    @staticmethod
    def record_phase_outcome(
        state: LessonPhaseState,
        *,
        passed: bool,
        hint_level_used: int = 0,
        scaffold_assisted: bool = False,
        worked_example_referenced: bool = False,
        parallel_unseen: bool | None = None,
        total_steps: int | None = None,
        misconception_code: str = "",
        target_step_index: int | None = None,
        is_conceptual_root: bool = False,
        problem_id: str = "",
        hinted_problem_ids: Sequence[str] = (),
        retry_after_hint: bool = False,
        response_text: str = "",
        problem_stem: str = "",
        stem_echo_or_boilerplate: bool = False,
        prior_consecutive_failures: int = 0,
    ) -> LessonPhaseTransition:
        """Apply a ZPD-honest attempt outcome across the 5-phase lesson state machine.

        Invariants:
        - While paused for QnA (``is_paused_for_qna=True``), state is frozen.
        - Pure stem-echo or boilerplate replies (``stem_echo_or_boilerplate=True`` or
          detected via ``is_stem_echo_or_boilerplate``) are rejected as ``assisted_fail``
          and NEVER advance progress or claim ``independent_pass``.
        - Passing inside P1-P4 (even with zero hints) advances progress toward P5
          but NEVER claims independent mastery.
        - Passing inside P5 with any hint, worked-example aid, scaffold aid,
          post-hint repeat (``retry_after_hint=True`` or ``problem_id`` in
          ``hinted_problem_ids``), or non-parallel repeat (``parallel_unseen=False``)
          is downgraded to ``assisted_pass`` and NEVER claims independent mastery.
        - Failing >= ``ZPD_FRUSTRATION_FAIL_STREAK`` (3) times consecutively triggers
          frustration step-down (``p3_l0_demo`` worked example or ``p2_build``
          concept/prerequisite bridge) to break questioning-loop deadlocks.
        - Failing inside P5 below the frustration threshold triggers targeted rollback
          via ``rollback_from_l2`` with clean step hints.
        """
        step_key = str(state.step_cursor + 1)
        recorded_hints = dict(state.hint_level_per_step or {})
        recorded_step_hint = _safe_nonneg_int(recorded_hints.get(step_key, 0))
        safe_hint_used = _safe_nonneg_int(hint_level_used)
        safe_prior_fails = _safe_nonneg_int(prior_consecutive_failures)
        eff_hint = max(recorded_step_hint, safe_hint_used)
        any_problem_hint = eff_hint > 0 or any(
            _safe_nonneg_int(v) > 0 for v in recorded_hints.values()
        )
        is_assisted = (
            any_problem_hint
            or bool(scaffold_assisted)
            or bool(worked_example_referenced)
        )
        is_echo = bool(stem_echo_or_boilerplate) or is_stem_echo_or_boilerplate(
            response_text, problem_stem
        )
        clean_pid = str(problem_id or state.active_problem_id or "").strip()
        hinted_set = {
            str(pid).strip() for pid in (hinted_problem_ids or ()) if str(pid).strip()
        }
        is_post_hint_repeat = (
            bool(retry_after_hint)
            or (bool(clean_pid) and clean_pid in hinted_set)
            or (parallel_unseen is False)
        )
        effective_passed = False if is_echo else bool(passed)

        # Only P5 independent transfer without assistance, stem-echo, or post-hint repeat
        # can qualify as independent_pass/fail; P1-P4 stay in the assisted track.
        in_guided_phase = state.phase != "p5_l2_transfer"

        outcome_kind: ZpdAttemptKind
        if is_echo:
            outcome_kind = "assisted_fail"
        elif is_assisted or in_guided_phase or is_post_hint_repeat:
            outcome_kind = "assisted_pass" if effective_passed else "assisted_fail"
        else:
            outcome_kind = "independent_pass" if effective_passed else "independent_fail"

        if state.is_paused_for_qna:
            return LessonPhaseTransition(
                state=state.model_copy(),
                outcome_kind=outcome_kind,
                advances_progress=False,
                independent_mastery_claimed=False,
                requires_independent_verification=True,
                next_verification_signal="resume_from_qna_first",
                reason="paused_for_qna",
                consecutive_failures=safe_prior_fails,
            )

        next_fail_streak = 0 if effective_passed else (safe_prior_fails + 1)
        frustration_triggered = (
            not effective_passed and next_fail_streak >= ZPD_FRUSTRATION_FAIL_STREAK
        )

        if frustration_triggered:
            step_down_level: ZpdStepDownLevel = (
                "prerequisite_bridge"
                if (
                    is_conceptual_root
                    or next_fail_streak >= ZPD_FRUSTRATION_FAIL_STREAK + 1
                    or state.phase in {"p1_hook", "p2_build", "p3_l0_demo"}
                )
                else "worked_example_demo"
            )
            if step_down_level == "prerequisite_bridge":
                target_phase: LessonPhase = (
                    "p1_hook" if state.phase in {"p1_hook", "p2_build"} else "p2_build"
                )
                stepped_down = state.model_copy(
                    update={
                        "phase": target_phase,
                        "step_cursor": 0,
                        "hint_level_per_step": {},
                        "is_paused_for_qna": False,
                        "last_rollback_reason": str(
                            misconception_code or "frustration_step_down_prereq"
                        ),
                    }
                )
                return LessonPhaseTransition(
                    state=stepped_down,
                    outcome_kind=outcome_kind,
                    advances_progress=False,
                    independent_mastery_claimed=False,
                    requires_independent_verification=True,
                    next_verification_signal="step_down_to_prereq_and_concept_build",
                    reason="frustration_threshold_step_down_prereq",
                    consecutive_failures=next_fail_streak,
                    frustration_triggered=True,
                    step_down_ladder_level="prerequisite_bridge",
                )

            stepped_down = state.model_copy(
                update={
                    "phase": "p3_l0_demo",
                    "step_cursor": 0,
                    "hint_level_per_step": {},
                    "is_paused_for_qna": False,
                    "last_rollback_reason": str(
                        misconception_code or "frustration_step_down_demo"
                    ),
                }
            )
            return LessonPhaseTransition(
                state=stepped_down,
                outcome_kind=outcome_kind,
                advances_progress=False,
                independent_mastery_claimed=False,
                requires_independent_verification=True,
                next_verification_signal="step_down_to_worked_example_demo",
                reason="frustration_threshold_step_down_demo",
                consecutive_failures=next_fail_streak,
                frustration_triggered=True,
                step_down_ladder_level="worked_example_demo",
            )

        if is_echo:
            echo_state = state.model_copy()
            if in_guided_phase and eff_hint > 0:
                recorded_hints[step_key] = eff_hint
                echo_state = state.model_copy(update={"hint_level_per_step": recorded_hints})
            return LessonPhaseTransition(
                state=echo_state,
                outcome_kind="assisted_fail",
                advances_progress=False,
                independent_mastery_claimed=False,
                requires_independent_verification=True,
                next_verification_signal="require_substantive_solution",
                reason="stem_echo_or_boilerplate_rejected",
                consecutive_failures=next_fail_streak,
            )

        if state.phase == "p4_l1_scaffold":
            if eff_hint > 0:
                recorded_hints[step_key] = eff_hint
            working_state = state.model_copy(update={"hint_level_per_step": recorded_hints})
            if not effective_passed:
                return LessonPhaseTransition(
                    state=working_state,
                    outcome_kind=outcome_kind,
                    advances_progress=False,
                    independent_mastery_claimed=False,
                    requires_independent_verification=True,
                    next_verification_signal="retry_current_scaffold_step",
                    reason="p4_step_not_passed",
                    consecutive_failures=next_fail_streak,
                )

            if total_steps is not None and working_state.step_cursor + 1 < total_steps:
                next_state = working_state.model_copy(
                    update={"step_cursor": working_state.step_cursor + 1}
                )
                return LessonPhaseTransition(
                    state=next_state,
                    outcome_kind=outcome_kind,
                    advances_progress=True,
                    independent_mastery_claimed=False,
                    requires_independent_verification=True,
                    next_verification_signal="advance_scaffold_then_verify_p5",
                    reason="p4_step_advanced",
                    consecutive_failures=0,
                )

            # Finished P4 scaffold -> transition into fresh P5 independent transfer check.
            p5_state = working_state.model_copy(
                update={
                    "phase": "p5_l2_transfer",
                    "step_cursor": 0,
                    "hint_level_per_step": {},
                    "is_paused_for_qna": False,
                }
            )
            return LessonPhaseTransition(
                state=p5_state,
                outcome_kind=outcome_kind,
                advances_progress=True,
                independent_mastery_claimed=False,
                requires_independent_verification=True,
                next_verification_signal="p5_parallel_unseen_required",
                reason=(
                    "assisted_p4_completed_requires_p5"
                    if is_assisted
                    else "p4_completed_requires_p5"
                ),
                consecutive_failures=0,
            )

        if state.phase == "p5_l2_transfer":
            if not effective_passed:
                rolled_back = LessonPhaseMachine.rollback_from_l2(
                    state,
                    misconception_code=misconception_code,
                    target_step_index=target_step_index,
                    is_conceptual_root=is_conceptual_root,
                ).model_copy(update={"hint_level_per_step": {}})
                return LessonPhaseTransition(
                    state=rolled_back,
                    outcome_kind=outcome_kind,
                    advances_progress=False,
                    independent_mastery_claimed=False,
                    requires_independent_verification=True,
                    next_verification_signal="remediate_then_retry_p5",
                    reason="independent_transfer_failed_rollback",
                    consecutive_failures=next_fail_streak,
                )

            if is_assisted:
                # Honest ZPD guard: passing P5 with hints/example aid cannot claim
                # independent mastery. Keep P5 active with clean hints for a fresh check.
                fresh_p5 = state.model_copy(
                    update={"hint_level_per_step": {}, "step_cursor": 0}
                )
                return LessonPhaseTransition(
                    state=fresh_p5,
                    outcome_kind="assisted_pass",
                    advances_progress=True,
                    independent_mastery_claimed=False,
                    requires_independent_verification=True,
                    next_verification_signal="retry_clean_parallel_unseen",
                    reason="assisted_pass_requires_clean_independent_transfer",
                    consecutive_failures=0,
                )

            if is_post_hint_repeat:
                fresh_p5 = state.model_copy(
                    update={"hint_level_per_step": {}, "step_cursor": 0}
                )
                repeat_reason = (
                    "post_hint_same_problem_retry_requires_parallel_unseen"
                    if (retry_after_hint or (bool(clean_pid) and clean_pid in hinted_set))
                    else "non_parallel_repeat_requires_parallel_unseen"
                )
                return LessonPhaseTransition(
                    state=fresh_p5,
                    outcome_kind="assisted_pass",
                    advances_progress=True,
                    independent_mastery_claimed=False,
                    requires_independent_verification=True,
                    next_verification_signal="p5_parallel_unseen_required",
                    reason=repeat_reason,
                    consecutive_failures=0,
                )

            verified_state = state.model_copy(
                update={
                    "hint_level_per_step": {},
                    **(
                        {"active_problem_id": clean_pid}
                        if clean_pid
                        else {}
                    ),
                }
            )
            return LessonPhaseTransition(
                state=verified_state,
                outcome_kind="independent_pass",
                advances_progress=True,
                independent_mastery_claimed=True,
                requires_independent_verification=False,
                next_verification_signal="independent_mastery_verified",
                reason="independent_transfer_passed",
                consecutive_failures=0,
            )

        # P1-P3 phases: passing moves linearly forward but never claims independent mastery.
        if not effective_passed:
            return LessonPhaseTransition(
                state=state.model_copy(),
                outcome_kind=outcome_kind,
                advances_progress=False,
                independent_mastery_claimed=False,
                requires_independent_verification=True,
                next_verification_signal="continue_current_phase",
                reason="pre_transfer_phase_retry",
                consecutive_failures=next_fail_streak,
            )
        advanced = LessonPhaseMachine.advance(state, total_steps=total_steps)
        return LessonPhaseTransition(
            state=advanced,
            outcome_kind=outcome_kind,
            advances_progress=True,
            independent_mastery_claimed=False,
            requires_independent_verification=True,
            next_verification_signal="continue_toward_p5_transfer",
            reason="pre_transfer_phase_advanced",
            consecutive_failures=0,
        )

    @staticmethod
    def sync_legacy_micro_stage(kp: KnowledgePoint, state: LessonPhaseState) -> KnowledgePoint:
        """Keep legacy ``KnowledgePoint.stem_micro_stage`` synchronized with ``LessonPhaseState``."""
        kp.stem_micro_stage = _LEGACY_MICRO_STAGE_MAP[state.phase]
        return kp


__all__ = [
    "LessonPhase",
    "LessonPhaseMachine",
    "LessonPhaseTransition",
    "PHASE_ORDER",
    "discipline_from_subject",
    "get_p1_hook_anchor",
    "get_phase_micro_instruction",
]
