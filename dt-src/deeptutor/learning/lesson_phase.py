"""5-phase micro-lesson state machine & 4-discipline instructional matrix (Q12).

Pure state transitions over :class:`deeptutor.learning.models.LessonPhaseState` with
zero LLM dependencies and zero internal-identifier leakage in learner-facing
micro-instructions.
"""

from __future__ import annotations

from typing import Literal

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


def get_phase_micro_instruction(
    discipline_family: DisciplineFamily | str,
    phase: LessonPhase | str,
    *,
    language: str = "zh",
) -> str:
    """Return the single concise phase x discipline micro-instruction (0 internal tokens)."""
    disc = str(discipline_family or "math").strip().lower()
    if disc not in {"math", "physics", "chemistry", "biology"}:
        disc = discipline_from_subject(disc)
    ph = str(phase or "p1_hook").strip().lower()
    if ph not in PHASE_ORDER:
        ph = "p1_hook"
    zh = (language or "zh").strip().lower().startswith("zh")
    table = _PHASE_MICRO_INSTRUCTIONS_ZH if zh else _PHASE_MICRO_INSTRUCTIONS_EN
    return table[(disc, ph)]  # type: ignore[index]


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
    ) -> LessonPhaseState:
        p = float(prior_p or 0.0)
        if direct_challenge or p >= 0.85:
            phase: LessonPhase = "p5_l2_transfer"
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
    def sync_legacy_micro_stage(kp: KnowledgePoint, state: LessonPhaseState) -> KnowledgePoint:
        """Keep legacy ``KnowledgePoint.stem_micro_stage`` synchronized with ``LessonPhaseState``."""
        kp.stem_micro_stage = _LEGACY_MICRO_STAGE_MAP[state.phase]
        return kp


__all__ = [
    "LessonPhase",
    "LessonPhaseMachine",
    "PHASE_ORDER",
    "discipline_from_subject",
    "get_phase_micro_instruction",
]
