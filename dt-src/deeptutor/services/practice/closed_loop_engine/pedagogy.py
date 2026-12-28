"""Pedagogy mode, intent classification, coaching prompt block, leakage audit & schema."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import closing
import json
import logging
from pathlib import Path
import re
import sqlite3
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)


class RubricUnavailableError(RuntimeError):
    pass


PedagogyMode = Literal["auto", "direct", "coach"]
EffectivePedagogyStyle = Literal[
    "direct",
    "try_first",
    "worked_example",
    "coach",
    "concept_probe",
    "scratchpad_check",
]
LearningIntent = Literal[
    "direct_escape", "stuck_hint", "factual_lookup", "problem_solving", "concept_explain"
]
QuestionMode = Literal["choice", "generative"]
TransferVerdict = Literal["transfer_mastered", "illusion_caught", "still_blocked"]
PedagogyStage = Literal[
    "direct",
    "try_first",
    "worked_example",
    "coach",
    "concept_probe",
    "scratchpad_check",
    "feynman_invite",
    "feynman_diagnose",
    "one_bite_step",
]
FeynmanAction = Literal["auto", "skip_direct", "submit_intuition"]
OneBiteAction = Literal["auto", "continue", "expand_all"]
CognitiveLensId = Literal["analogy", "steelman", "stakes", "visual_sketch"]

_PEDAGOGY_FILENAME = "pedagogy_mode.json"
_OPTION_KEYS = ("A", "B", "C", "D")
_GENERIC_2CHAR_TOKENS = frozenset(
    {
        "线性",
        "基本",
        "概念",
        "定义",
        "计算",
        "性质",
        "方法",
        "定理",
        "公式",
        "应用",
        "问题",
        "条件",
        "分析",
        "基础",
        "推导",
        "判断",
    }
)


# ── 1. Pedagogy Mode & Auto-ZPD Coaching Policy ─────────────────────────────


def _pedagogy_path() -> Path:
    from deeptutor.services.path_service import get_path_service

    ps = get_path_service()
    ws_getter = getattr(ps, "get_workspace_dir", None)
    if callable(ws_getter):
        return Path(ws_getter()) / _PEDAGOGY_FILENAME
    return Path(ps.get_settings_dir()) / _PEDAGOGY_FILENAME


def _legacy_pedagogy_path() -> Path:
    from deeptutor.services.path_service import get_path_service

    return Path(get_path_service().get_settings_dir()) / _PEDAGOGY_FILENAME


def get_pedagogy_mode() -> PedagogyMode:
    from deeptutor.services.cognition.preferences import read_preference

    data = read_preference("pedagogy_mode", _pedagogy_path())
    return data.get("mode") if data.get("mode") in {"auto", "direct", "coach"} else "auto"


def set_pedagogy_mode(mode: PedagogyMode) -> PedagogyMode:
    from deeptutor.services.cognition.preferences import edit_preference

    if mode not in {"auto", "direct", "coach"}:
        raise ValueError("Unknown pedagogy mode")
    with edit_preference("pedagogy_mode", _pedagogy_path()) as preferences:
        preferences["mode"] = mode
    return mode


_TEXTBOOK_EXPLAIN_SIGNAL_RE = re.compile(
    r"(?:解释|讲讲|理解|原理|含义|为什么|书里|教材|课本|书中|第\s*\d+\s*页|"
    r"定理[^\n]{0,20}(?:证明思路|推导思路)|"
    r"公式[^\n]{0,40}(?:推导过程|怎么推导|推导思路|怎么来的|由来|是什么)|"
    r"(?:推导过程是什么|怎么推导|推导思路|证明思路|物理意义|直观理解|怎么证明的)|"
    r"\bexplain\b|\bintuition\b|\bmeaning\s+of\b|\bwhat\s+does\b|\bwhy\s+(?:does|is)\b|"
    r"\bwhat\s+is\s+the\s+derivation\b|\bhow\s+is\b[^\n]{0,40}\bderived\b)",
    re.IGNORECASE,
)
_REAL_PROBLEM_SIGNAL_RE = re.compile(
    r"(?:这道题|这题|帮我做|帮我解|帮我算|求解|解方程|解不等式|习题\s*\d|练习\s*\d|"
    r"练(?:一下|练)?手|(?:想|来|去)刷[^\n]{0,6}题|"
    r"求[^\n]{0,20}的值|错在哪|"
    r"计算\s*(?:\$|\\|[0-9a-zA-Z]|定积分|极限|导数|特征值)|"
    r"求(?:极限|导|偏导|积分|定积分|不定积分|行列式|特征值|逆|秩|概率|期望|方差|通解|特解|极值|最值|梯度)|"
    r"\bhomework\b|\bsolve\b|\bfind\s+the\b|\bcompute\b|\bevaluate\b)",
    re.IGNORECASE,
)
_REAL_PROBLEM_SIGNAL_NO_DEMO_RE = re.compile(
    r"(?:帮我做|帮我解|帮我算|求解|解方程|解不等式|习题\s*\d|练习\s*\d|"
    r"练(?:一下|练)?手|(?:想|来|去)刷[^\n]{0,6}题|"
    r"求[^\n]{0,20}的值|错在哪|"
    r"计算\s*(?:\$|\\|[0-9a-zA-Z]|定积分|极限|导数|特征值)|"
    r"求(?:极限|导|偏导|积分|定积分|不定积分|行列式|特征值|逆|秩|概率|期望|方差|通解|特解|极值|最值|梯度)|"
    r"\bhomework\b|\bsolve\b|\bfind\s+the\b|\bcompute\b|\bevaluate\b)",
    re.IGNORECASE,
)
_EXPLICIT_COMPUTE_ASK_RE = re.compile(
    r"(?:怎么(?:求|算|解|做)|帮我(?:算|解|做)|练(?:一下|练)?手|(?:想|来|去)刷[^\n]{0,6}题)",
    re.IGNORECASE,
)
_NON_EXAM_PROBLEM_MENTION_RE = re.compile(
    r"(?:这(?:道)?题[^，。？！?\n]{0,8}(?:考试不考|不考|只是(?:好奇|想聊|聊聊|顺便|问问|看看)|顺便问|不是作业|不是做题)|"
    r"考试不考|只是好奇|纯粹好奇|纯粹想聊|顺便问(?:一下|一嘴|一句|问)?|"
    r"\b(?:not\s+on\s+the\s+exam|not\s+homework|just\s+curious)\b)",
    re.IGNORECASE,
)
_INCOMPLETE_ATTEMPT_GUARD_RE = re.compile(
    r"(?:没算出来|没算完|还没算完|算不出来|卡住|卡在|没思路|不会做|只算到|待计算|"
    r"中间(?:步骤)?(?:不会|省略|跳过|空着)|后面不会|"
    r"\b(?:stuck|haven'?t\s+finished|partial|couldn'?t\s+solve|no\s+idea|tbd)\b)",
    re.IGNORECASE,
)
_USER_SOLUTION_CLAIM_RE = re.compile(
    r"(?:(?:我|自己)[^。？！?\n]{0,48}(?:算出|算出来|算得|求得|求出|解得|解出|得到|推出|写出来?)|"
    r"(?:最后|最终|勉强|已经)(?:算出|算出来|算得|求得|求出|解得|解出)|"
    r"(?:我的|我算的)(?:导数|积分|极限|结果|答案|解|值)(?:是|为|=)|"
    r"(?:导数|积分|极限|结果|答案|解|值)(?:是|为|=)\s*[^\s，,。？！?]{0,16}[0-9=+\-*/^$√π∞\\]|"
    r"\b(?:i\s+(?:got|found|calculated|computed|solved|obtained|derived)\b|"
    r"my\s+(?:answer|result|solution|derivative|integral)\s+(?:is|=)\b))",
    re.IGNORECASE,
)
_USER_SOLUTION_VERIFY_RE = re.compile(
    r"(?:我这样做(?:对吗|对了吗|对了没有|对了没|对不对|行吗|正确吗)|"
    r"这样做(?:对吗|对了吗|对了没有|对了没|对不对|行吗|正确吗)|"
    r"(?:算|做|求|解)(?:得)?对(?:了吗|了没有|了没|吗|不对)|"
    r"(?:对了吗|对了没有|对了没|对吗|对不对|正确吗|行不行|没错吧)[？?]?|"
    r"帮我(?:核对|核验|对一下|检查(?:一下)?|看(?:一下|下)?(?:对不对|对吗|对了吗|对了没有|对了没))|"
    r"看看(?:对不对|对吗|对了吗|对了没有|对了没)|"
    r"\b(?:is\s+(?:this|that|it|my\s+(?:answer|solution|result|method))\s+(?:right|correct)|"
    r"did\s+i\s+(?:do|get)\s+(?:it|this)\s+right|am\s+i\s+(?:right|correct)|check\s+my\s+(?:answer|solution|work))\b)",
    re.IGNORECASE,
)


def has_user_submitted_solution(user_text: str) -> bool:
    """Return True when Turn 1 already includes the learner's completed result asking for verification.

    Excludes unfinished/stuck partial attempts so ProcessBench/pending-calc coaching still works.
    """
    raw = (user_text or "").strip()
    if not raw:
        return False
    if _INCOMPLETE_ATTEMPT_GUARD_RE.search(raw):
        return False
    # A request to check work that has not been shown is not a worked solution.
    if re.search(
        r"(?:算|解|做|写|求)出来了?[，,。！!\s]*(?:你能|可以|请|能不能)?帮我(?:检查|核对|看看)", raw
    ) and not re.search(r"[=＝\d√π∞]|(?:答案|结果|极限|导数|解)(?:是|为)\S", raw):
        return False
    return bool(_USER_SOLUTION_CLAIM_RE.search(raw) and _USER_SOLUTION_VERIFY_RE.search(raw))


def classify_learning_intent(
    user_text: str,
    *,
    has_scratchpad_image: bool = False,
) -> LearningIntent:
    """Round 65 P0.3: Lightweight per-turn learning intent classifier.

    Routes problem-solving/derivation queries to Try-First by default (Bastani PNAS
    guardrail), concept queries to Explain+Probe, and pure factual/syntax lookups
    or explicit user overrides straight to Direct mode.
    """
    raw = (user_text or "").strip()
    lowered = raw.casefold()
    if not lowered:
        return "factual_lookup"

    from deeptutor.services.cognition.response_scope import (
        has_explicit_quick_check_request,
        reply_scope,
    )

    if has_explicit_quick_check_request(raw) and not has_scratchpad_image:
        return "concept_explain"
    if reply_scope(raw) == "hint":
        return "stuck_hint"

    direct_escapes = (
        "直接给",
        "直接告诉",
        "告诉我答案",
        "直接算",
        "答案是什么",
        "完整推导",
        "完整解析",
        "完整解答",
        "完整答案",
        "对答案",
        "赶时间",
        "别卖关子",
        "full solution",
        "full derivation",
        "just give me the answer",
        "give me the answer",
        "what is the answer",
        "show the full answer",
        "direct answer",
    )
    if any(phrase in lowered for phrase in direct_escapes):
        return "direct_escape"

    stuck_cues = (
        "我没思路",
        "没思路",
        "不会做",
        "卡住了",
        "给一步提示",
        "给点提示",
        "no idea",
        "i am stuck",
        "i'm stuck",
        "give me a hint",
    )
    if any(phrase in lowered for phrase in stuck_cues):
        return "stuck_hint"

    factual_cues = (
        "第几页",
        "哪一页",
        "目录",
        "哪一年",
        "是什么时候",
        "翻译",
        "语法",
        "怎么写",
        "命令是什么",
        "api",
        "what page",
        "which page",
        "table of contents",
        "translate ",
        "syntax for",
        "how do i write",
        "list chapters",
    )
    if any(phrase in lowered for phrase in factual_cues):
        return "factual_lookup"

    # v1.4.2 Fix 1 (P10): "这道题/这题" followed by "考试不考/不考/只是好奇" is NOT a problem_solving drill.
    is_non_exam_mention = bool(_NON_EXAM_PROBLEM_MENTION_RE.search(raw))
    real_problem_re = (
        _REAL_PROBLEM_SIGNAL_NO_DEMO_RE if is_non_exam_mention else _REAL_PROBLEM_SIGNAL_RE
    )
    has_math_expr = bool(
        re.search(
            r"(\\int|\\lim|\\frac|\\sum|\\det|∫|∑|lim_|d/dx|\bdet\s*\(|\b[a-z]\^2\b|\s=\s)", raw
        )
    )
    has_explicit_compute_ask = bool(_EXPLICIT_COMPUTE_ASK_RE.search(raw))

    # Textbook concept / formula-derivation explanations (with no concrete homework/problem
    # solving cues and no submitted scratchpad image) must NOT be misrouted into Try-First
    # problem_solving (which would otherwise attach StreamingSpoilerGate & reference solver).
    if (
        not has_scratchpad_image
        and _TEXTBOOK_EXPLAIN_SIGNAL_RE.search(raw)
        and not real_problem_re.search(raw)
        and not (has_math_expr and has_explicit_compute_ask)
    ):
        return "concept_explain"

    problem_cues = (
        "求解",
        "计算",
        "求极限",
        "求导",
        "求偏导",
        "求积分",
        "求定积分",
        "求不定积分",
        "求行列式",
        "求特征值",
        "求逆",
        "求秩",
        "求概率",
        "求期望",
        "求方差",
        "求通解",
        "求特解",
        "求极值",
        "求最值",
        "求梯度",
        "证明",
        "推导",
        "解方程",
        "解不等式",
        "这道题",
        "这题",
        "帮我做",
        "帮我解",
        "帮我算",
        "练一下手",
        "练练手",
        "怎么解",
        "怎么做",
        "错在哪",
        "化简",
        "solve ",
        "prove ",
        "derive ",
        "calculate ",
        "evaluate ",
        "compute ",
        "find the value",
        "find the limit",
        "find the determinant",
        "find the eigenvalue",
        "integrate ",
        "differentiate ",
        "homework",
        "what is wrong with my solution",
    )
    effective_problem_cues = (
        tuple(p for p in problem_cues if p not in ("这道题", "这题"))
        if is_non_exam_mention
        else problem_cues
    )
    if (
        any(phrase in lowered for phrase in effective_problem_cues)
        or (has_math_expr and (not is_non_exam_mention or has_explicit_compute_ask))
        or bool(re.search(r"(?:想|来|去)刷[^\n]{0,6}题", raw))
    ):
        return "problem_solving"
    if is_non_exam_mention:
        return "concept_explain"

    concept_cues = (
        "为什么",
        "原理",
        "区别",
        "联系",
        "本质",
        "直观理解",
        "怎么理解",
        "意义",
        "什么是",
        "何为",
        "何谓",
        "定义",
        "概念",
        "含义",
        "讲讲",
        "介绍一下",
        "干嘛的",
        "干嘛用的",
        "干什么用的",
        "干啥的",
        "干啥用的",
        "有什么用",
        "是啥",
        "啥意思",
        "什么意思",
        "怎么回事",
        "差在哪",
        "有什么不同",
        "说人话",
        "讲人话",
        "大白话",
        "通俗",
        "零基础",
        "零高数",
        "看不懂",
        "听不懂",
        "还是不懂",
        "越看越懵",
        "越看越晕",
        "why does",
        "why is",
        "explain ",
        "difference between",
        "intuition",
        "how does",
        "what is ",
        "what are ",
        "meaning of ",
        "define ",
        "concept of ",
    )
    if any(phrase in lowered for phrase in concept_cues) or is_non_exam_mention:
        return "concept_explain"

    return "factual_lookup"


def _should_use_worked_example(
    db_path: Path | None,
    *,
    user_text: str,
    material_id: str,
) -> bool:
    """R82-B1 (Sweller Worked Example Effect / NBER Khanmigo RCT):
    When a learner asks a Turn-1 problem-solving question in a real workspace DB
    and has low/no prior mastery (< 0.35) on the matched topic, guide via one
    ultra-short analogous worked example instead of cold Socratic refusal.
    """
    if db_path is None or not Path(db_path).exists():
        return False
    tokens = [
        tok
        for tok in re.findall(r"[\u4e00-\u9fff]{2,8}|[a-zA-Z]{3,20}", (user_text or "").casefold())
        if tok not in _GENERIC_2CHAR_TOKENS
    ]
    try:
        with closing(sqlite3.connect(db_path, timeout=4)) as conn:
            has_lks = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type IN ('view','table') AND name='learner_knowledge_state'"
                ).fetchone()
            )
            if not has_lks:
                return False
            from deeptutor.multi_user.learning_access import assigned_reading_material_ids
            from deeptutor.services.cognition.identity import scope_keys
            from deeptutor.services.cognition.store import list_kc_snapshot

            allowed = assigned_reading_material_ids()
            if material_id:
                if allowed is not None and material_id not in allowed:
                    return True
                allowed = {material_id}
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='learner_kc_state'").fetchone():
                user, workspace = scope_keys(None, None)
                snapshots = list_kc_snapshot(
                    conn,
                    user_id=user,
                    workspace_id=workspace,
                    allowed_material_ids=allowed,
                    limit=500,
                )
                rows = [
                    (row["display_name"], row["m_live"], row["verified_attempts"])
                    for row in snapshots
                ]
            elif allowed is None:
                # Compatibility for an independently opened legacy teaching database.
                rows = conn.execute(
                    "SELECT knowledge_point_id,p_mastery,attempts FROM learner_knowledge_state"
                ).fetchall()
            else:
                rows = []
            matched_masteries: list[float] = []
            mat_norm = (material_id or "").strip().casefold()
            raw_norm = (user_text or "").casefold()
            for kp_id, p_mastery, attempts in rows:
                kp_norm = str(kp_id or "").casefold().strip()
                if not kp_norm:
                    continue
                if (
                    (mat_norm and mat_norm in kp_norm)
                    or (len(kp_norm) >= 2 and kp_norm in raw_norm)
                    or any(tok in kp_norm for tok in tokens[:8])
                ):
                    if int(attempts or 0) > 0:
                        matched_masteries.append(float(p_mastery or 0.0))
            if not matched_masteries:
                return True
            return max(matched_masteries) < 0.35
    except Exception as exc:  # noqa: BLE001
        logger.debug("Worked-example mastery lookup skipped: %s", exc)
        return False


def resolve_effective_pedagogy_mode(
    db_path: Path | None = None,
    *,
    user_text: str = "",
    material_id: str = "",
    has_prior_user_attempt: bool = False,
    cognitive_band: Literal["foundational", "undergrad_exam", "research_pro"] | None = None,
    material_kind: Literal["general", "paper"] = "general",
    topic_mastery_level: Literal["novice", "intermediate", "proficient"] | None = None,
    focus_spoiler_lock: bool = False,
) -> EffectivePedagogyStyle:
    """Resolve ZPD teaching gear per turn (Round 65 P0.3 + R82-B1 + Control Plane M1).

    - `direct` config -> always `direct`.
    - `coach` config -> `direct` on explicit escape or `factual_lookup`, else `try_first`/
      `worked_example` on Turn 1 problem solving or `coach` on follow-up/blindspot turns.
    - `auto` config (DEFAULT):
      * `direct_escape` / `factual_lookup` -> `direct` (100% honored, never stalls lookups).
      * `material_kind == "paper"` or `cognitive_band == "research_pro"` -> `direct`.
      * Active blindspot hit -> `coach`.
      * `stuck_hint` -> `coach` (stepped hint ladder).
      * `problem_solving` -> checks local A/B `exp_try_first_coach`:
        - treatment: `worked_example` on first turn when learner has low/no prior mastery
          in `learner_knowledge_state` (Sweller Worked Example Effect), `try_first` for
          familiar topics (`not has_prior_user_attempt`), and `coach` after attempt.
        - control: `direct`.
      * `concept_explain` -> `concept_probe` (clear explanation + 1 generative check).
    """
    from deeptutor.services.cognition.pedagogy_policy import (
        detect_affective_state,
        is_tired_farewell,
    )

    configured = get_pedagogy_mode()
    intent = classify_learning_intent(user_text)
    has_user_solution = has_user_submitted_solution(user_text)
    affective_state = detect_affective_state(user_text)
    tired_farewell = is_tired_farewell(user_text)

    if intent == "direct_escape":
        return "direct"
    if configured == "direct":
        return "direct"
    if not focus_spoiler_lock:
        # v1.4.2 Fix 2 (P04): Turn-1 complete user solution asking for verification
        # routes directly to verification feedback (never worked_example / try_first).
        if has_user_solution:
            return "direct"
        # v1.4.2 P0-1: Affective & Dignity Gate and tired goodnight farewells bypass worked_example / try_first.
        if affective_state != "none" or tired_farewell:
            return "direct"
    if configured == "coach":
        if intent == "factual_lookup":
            return "direct"
        if intent == "problem_solving" and not has_prior_user_attempt:
            if cognitive_band == "foundational" and topic_mastery_level == "novice":
                return "worked_example"
            return "try_first"
        return "coach"

    # `auto` mode
    if intent == "factual_lookup":
        return "direct"
    if material_kind == "paper" or cognitive_band == "research_pro":
        return "direct"
    if intent == "stuck_hint":
        return "coach"

    if db_path is not None:
        try:
            from deeptutor.multi_user.learning_access import assigned_reading_material_ids

            from .diagnostics import list_active_blindspots

            hits = list_active_blindspots(
                db_path,
                user_text=user_text,
                material_id=material_id,
                limit=6,
                allowed_material_ids=assigned_reading_material_ids(),
            )
            for hit in hits:
                if int(hit.get("overlap") or 0) >= 1 or bool(hit.get("material_match")):
                    return "coach"
        except Exception as exc:  # noqa: BLE001
            logger.debug("Auto pedagogy blindspot lookup skipped: %s", exc)

    if intent == "problem_solving":
        from .llm_helpers import _clean_snippet

        topic_key = _clean_snippet(user_text, 48) or material_id or "general_problem"
        try:
            from ..experiments import is_treatment_active

            if not is_treatment_active("exp_try_first_coach", topic_key):
                return "direct"
        except Exception as exc:  # noqa: BLE001
            logger.debug("pedagogy:L379 fallback skipped: %s", exc)
        if has_prior_user_attempt:
            return "coach"
        if topic_mastery_level == "novice":
            return "worked_example"
        if topic_mastery_level in ("intermediate", "proficient"):
            return "try_first"
        if _should_use_worked_example(db_path, user_text=user_text, material_id=material_id):
            return "worked_example"
        return "try_first"

    if intent == "concept_explain":
        return "concept_probe"

    return "direct"


_FEYNMAN_SKIP_ZH_RE = re.compile(
    r"(?:直接讲|跳过(?:费曼)?(?:热身)?|一次讲完|别问了|直接说|"
    r"不要(?:费曼)?热身|直接完整讲|直接帮我讲)"
)
_FEYNMAN_SKIP_EN_RE = re.compile(
    r"\b(?:just explain|skip check|skip(?:\s+feynman|\s+warm-?up)?|no\s+warm-?up|explain directly|all at once)\b",
    re.I,
)
_ONE_BITE_CONTINUE_ZH_RE = re.compile(r"(?:继续|下一步|继续下一块)")
_ONE_BITE_CONTINUE_EN_RE = re.compile(r"\b(?:continue|next bite|next step|next)\b", re.I)
_SELF_DOUBT_RHETORICAL_ZH_RE = re.compile(
    r"(?:(?:我?是不是|是不是我)[^，。？！?\n]{0,12}(?:笨|蠢|傻|菜|不适合|没天赋|太差|弱智|脑子(?:不行|有问题|不好使))|"
    r"(?:难道)?不是吗|是不是太笨|是不是很蠢|是不是很弱智)"
)
_INTUITION_ZH_RE = re.compile(
    r"(?:我觉得|我理解|意思就是|我的理解|大概是|"
    r"是不是(?:因为|指|意味着|说明|等于|就是|可以理解成|表示|相当于))"
)
_INTUITION_EN_RE = re.compile(r"\b(?:i think|my understanding|is it because|does it mean)\b", re.I)
_PRINCIPLE_KW_RE = re.compile(
    r"(?:为什么|原理|本质|区别|怎么工作|推导|直觉|\b(?:why|how does|intuition|difference|derive|mechanism)\b)",
    re.I,
)
_EXPLICIT_FULL_OR_COMPOUND_ZH_RE = re.compile(
    r"(?:讲透|讲清楚|讲明白|彻底讲|详细(?:讲|解释|说明|介绍)|全面(?:讲|解析|解释|介绍)|系统(?:讲|梳理|介绍)|"
    r"完整(?:讲|解释|说明|梳理)|结合.{0,8}(?:教材|原文|课本|书里|书中)|"
    r"可交互图解|交互(?:式)?(?:图解?|演示)|配(?:一个|个|张|幅)?(?:可交互|交互式?)?图(?:解)?|"
    r"画(?:一个|个|张|幅)?(?:可交互|交互式?|示意)?图|动态演示|可视化|"
    r"(?:再|顺便|并|然后)?(?:出|附|配|给)(?:一道|几道|个|些|道).{0,10}(?:题|小题|选择题|测验|小测|练习|验真)|"
    r"随堂(?:验真|小测|练习|测验|选择题))"
)
_EXPLICIT_FULL_OR_COMPOUND_EN_RE = re.compile(
    r"\b(?:explain\s+(?:in\s+detail|thoroughly|completely|fully)|thorough\s+explanation|"
    r"walk\s+me\s+through|combine\s+with\s+the\s+textbook|"
    r"interactive\s+(?:diagram|visual|demo|widget|chart|plot|simulation)|"
    r"draw\s+(?:a|an|me)?\s*(?:diagram|figure|plot|graph)|"
    r"with\s+(?:an?\s+)?(?:interactive\s+)?(?:diagram|visual|demo|chart|plot|figure|quiz|quick\s+check)|"
    r"quiz\s+me|practice\s+(?:question|problem)|quick\s+check)\b",
    re.I,
)


def _is_explicit_full_or_compound_request(user_text: str) -> bool:
    """Return True when the learner explicitly asks for a thorough/textbook explanation
    or concrete compound deliverables (interactive visual, quick check/quiz) that
    should NOT be stalled behind a short feynman_invite warm-up."""
    raw = (user_text or "").strip()
    if not raw:
        return False
    return bool(
        _EXPLICIT_FULL_OR_COMPOUND_ZH_RE.search(raw) or _EXPLICIT_FULL_OR_COMPOUND_EN_RE.search(raw)
    )


_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_NON_ZH_EN_SCRIPT_RE = re.compile(
    r"[\u3040-\u30ff\uac00-\ud7af\u0400-\u04ff\u0600-\u06ff\u0900-\u097f\u0e00-\u0e7f\u00c0-\u024f]"
)
_NON_EN_LATIN_RE = re.compile(
    r"\b(?:qu'est|est-ce|c'est|pourquoi|comment|dans|avec|une|les|des|"
    r"du|sur|sont|qui|que|quoi|quel|quelle|cette|ces|mais|donc|sans|chez|"
    r"etre|avoir|faire|peut|peuvent|expliquer|explique|expliquez|methode|simplement|"
    r"theoreme|demontrer|resoudre|comprendre|"
    r"warum|wieso|weshalb|nicht|eine|einem|einen|einer|sind|wird|werden|auch|oder|und|"
    r"der|das|dem|den|fuer|ueber|durch|zwischen|erklaere|erklaeren|einfach|beispiel|"
    r"porque|como|para|los|las|cual|cuales|donde|cuando|explica|explicar|metodo|"
    r"sobre|entre|desde|hasta|puede|pueden|"
    r"perche|spiega|spiegare|quale|quali|senza|della|dello|delle|degli|nella|sulla|questo|questa)\b",
    re.I,
)
_NON_EN_LATIN_AMBIGUOUS_ARTICLE_RE = re.compile(r"\b(?:le|la|el)\b", re.I)


def _detect_text_language_family(text: str) -> Literal["zh", "en", "other"]:
    raw = (text or "").strip()
    if not raw:
        return "other"
    if _NON_ZH_EN_SCRIPT_RE.search(raw):
        # Kana/Hangul/Cyrillic/Arabic/accents (ja/ko/fr/de/etc.)
        if re.search(r"[\u3040-\u30ff]", raw) or not _CJK_RE.search(raw):
            return "other"
    if _CJK_RE.search(raw):
        return "zh"
    if re.search(r"[A-Za-z]", raw):
        if (
            _NON_EN_LATIN_RE.search(raw)
            or len(_NON_EN_LATIN_AMBIGUOUS_ARTICLE_RE.findall(raw)) >= 2
        ):
            return "other"
        return "en"
    return "other"


class FeynmanOneBiteDecision(BaseModel):
    """Pure deterministic output of the 6-gate Feynman-First + One-Bite FSM."""

    model_config = ConfigDict(extra="forbid")

    stage: PedagogyStage
    feynman_skippable: bool = False
    feynman_skipped: bool = False
    one_bite_step_index: int = Field(default=0, ge=0, le=12)
    one_bite_has_more: bool = False
    suppress_micro_check_bar: bool = False
    skip_answer_review: bool = False
    gate_reason: str = ""
    cooldown_active: bool = False
    session_skip_count: int = 0


def _extract_pedagogy_meta(entry: Mapping[str, Any]) -> Mapping[str, Any]:
    nested = entry.get("turn_pedagogy_meta")
    if isinstance(nested, Mapping):
        return nested
    return entry


def decide_feynman_one_bite_stage(
    *,
    user_text: str = "",
    configured_mode: PedagogyMode = "auto",
    resolved_style: EffectivePedagogyStyle = "direct",
    intent: LearningIntent | None = None,
    feynman_first: Literal["off", "gentle", "strict"] = "gentle",
    one_bite: Literal["off", "auto", "always"] = "auto",
    feynman_action: FeynmanAction = "auto",
    one_bite_action: OneBiteAction = "auto",
    one_bite_step_index: int = 0,
    cognitive_lens: CognitiveLensId | None = None,
    cognitive_band: Literal["foundational", "undergrad_exam", "research_pro"] = "undergrad_exam",
    material_kind: Literal["general", "paper"] = "general",
    is_page_lookup: bool = False,
    recent_assistant_metas: Sequence[Mapping[str, Any]] = (),
    resolved_affective_state: str | None = None,
    resolved_reply_scope: str | None = None,
) -> FeynmanOneBiteDecision:
    """Zero-LLM 6-gate Feynman-First + One-Bite state machine (S2 §2.1)."""
    resolved_intent = intent if intent is not None else classify_learning_intent(user_text)
    lang_family = _detect_text_language_family(user_text)
    is_zh_en = lang_family in ("zh", "en")

    # Inspect up to last 6 assistant messages on active branch
    history_window = [_extract_pedagogy_meta(m) for m in list(recent_assistant_metas)[-6:]]
    prior_meta = history_window[-1] if history_window else {}
    prior_stage = str(prior_meta.get("stage") or "")
    prior_step_index = int(prior_meta.get("one_bite_step_index") or 0)
    cooldown_active = any(
        str(m.get("stage") or "") == "feynman_invite" or bool(m.get("feynman_skipped"))
        for m in history_window[-3:]
    )
    session_skip_count = sum(1 for m in history_window if bool(m.get("feynman_skipped")))

    # Cognitive lens bypasses Feynman/One-Bite FSM
    if cognitive_lens is not None:
        return FeynmanOneBiteDecision(
            stage="direct",
            skip_answer_review=cognitive_lens in ("analogy", "stakes", "visual_sketch"),
            gate_reason="cognitive_lens",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    from deeptutor.services.cognition.pedagogy_policy import (
        detect_affective_state,
        is_plain_talk_request,
        is_tired_farewell,
    )

    matched_skip_phrase = is_zh_en and bool(
        (
            _FEYNMAN_SKIP_ZH_RE.search(user_text)
            if lang_family == "zh"
            else _FEYNMAN_SKIP_EN_RE.search(user_text)
        )
    )
    matched_continue_phrase = is_zh_en and bool(
        (
            _ONE_BITE_CONTINUE_ZH_RE.search(user_text)
            if lang_family == "zh"
            else _ONE_BITE_CONTINUE_EN_RE.search(user_text)
        )
    )
    matched_intuition = is_zh_en and bool(
        (
            _INTUITION_ZH_RE.search(user_text)
            and not _SELF_DOUBT_RHETORICAL_ZH_RE.search(user_text)
            if lang_family == "zh"
            else _INTUITION_EN_RE.search(user_text)
        )
    )
    affective_state = resolved_affective_state or detect_affective_state(user_text)
    plain_talk_requested = is_plain_talk_request(user_text)

    from deeptutor.services.cognition.response_scope import turn_reply_scope

    scope = (
        resolved_reply_scope if resolved_reply_scope is not None else turn_reply_scope(user_text)
    )
    if scope == "hint" and prior_stage == "feynman_invite" and feynman_action == "auto":
        return FeynmanOneBiteDecision(
            stage="coach",
            suppress_micro_check_bar=True,
            gate_reason="hint_after_invite",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )
    if scope in ("explain_only", "brief", "quiz_only") and feynman_action == "auto":
        return FeynmanOneBiteDecision(
            stage="direct",
            suppress_micro_check_bar=True,
            gate_reason="explicit_reply_limit",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Direct mode / page_lookup bypass
    if configured_mode == "direct" or is_page_lookup:
        return FeynmanOneBiteDecision(
            stage="direct",
            feynman_skipped=(feynman_action == "skip_direct"),
            gate_reason="direct_mode_or_page_lookup",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Gate 3: explicit skip / expand_all / direct_escape (must run before continuations & factual_lookup)
    if (
        feynman_action == "skip_direct"
        or one_bite_action == "expand_all"
        or matched_skip_phrase
        or resolved_intent == "direct_escape"
    ):
        skipped = bool(
            feynman_action == "skip_direct"
            or matched_skip_phrase
            or prior_stage == "feynman_invite"
        )
        return FeynmanOneBiteDecision(
            stage="direct",
            feynman_skipped=skipped,
            gate_reason="gate3_skip_or_expand",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count + (1 if skipped else 0),
        )

    # v1.4.2 P0-1 Affective & Dignity Gate: shame/self-doubt, exam panic/burnout,
    # vulnerable reassurance, and poetic wonder ALWAYS penetrate feynman_invite,
    # feynman_diagnose, and worked_example straight to direct warm support.
    if affective_state != "none" and feynman_action != "submit_intuition":
        return FeynmanOneBiteDecision(
            stage="direct",
            feynman_skippable=False,
            feynman_skipped=False,
            suppress_micro_check_bar=True,
            skip_answer_review=False,
            gate_reason=f"affective_dignity_gate:{affective_state}",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Tired farewell / goodnight wrap-up routes straight to direct warm closure.
    if is_tired_farewell(user_text) and feynman_action != "submit_intuition":
        return FeynmanOneBiteDecision(
            stage="direct",
            feynman_skippable=False,
            feynman_skipped=False,
            suppress_micro_check_bar=True,
            skip_answer_review=False,
            gate_reason="tired_farewell_direct",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # v1.4.2 Fix 2 (P04): Turn-1 complete user solution asking for verification
    # routes straight to direct verification feedback instead of worked_example/coach.
    if has_user_submitted_solution(user_text) and feynman_action != "submit_intuition":
        return FeynmanOneBiteDecision(
            stage="direct",
            feynman_skippable=False,
            feynman_skipped=False,
            suppress_micro_check_bar=False,
            skip_answer_review=False,
            gate_reason="user_submitted_solution_direct",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # v1.4.2 Fix 4 (P16 & P13): explicit plain-talk / zero-formula requests bypass
    # feynman_invite warm-ups straight to direct plain-talk explanation.
    if (
        resolved_intent == "concept_explain"
        and plain_talk_requested
        and feynman_action != "submit_intuition"
    ):
        return FeynmanOneBiteDecision(
            stage="direct",
            feynman_skippable=False,
            feynman_skipped=False,
            suppress_micro_check_bar=False,
            skip_answer_review=False,
            gate_reason="plain_talk_direct",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # A new topic or a declined guess supplies nothing to diagnose.
    if (
        prior_stage == "feynman_invite"
        and feynman_action == "auto"
        and re.search(
            r"换(?:个|一个)?(?:问题|话题)|新问题|另一个问题|问个别的|没(?:有)?(?:想法|思路|头绪)|不想猜|"
            r"(?:先|直接)举(?:个|一个)(?:具体的?)?小?例子|"
            r"\b(?:different question|new (?:topic|question|problem)|no idea|no guess|show me an example)\b",
            user_text,
            re.IGNORECASE,
        )
    ):
        return FeynmanOneBiteDecision(
            stage="direct",
            gate_reason="no_guess_or_topic_change",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Continuation from feynman_invite -> feynman_diagnose (runs before factual_lookup)
    if prior_stage == "feynman_invite" or feynman_action == "submit_intuition":
        has_more = one_bite != "off"
        return FeynmanOneBiteDecision(
            stage="feynman_diagnose",
            one_bite_step_index=1,
            one_bite_has_more=has_more,
            suppress_micro_check_bar=has_more,
            gate_reason="feynman_followup_diagnose",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Continuation from one_bite_step -> next one_bite_step (runs before factual_lookup)
    if prior_stage in ("one_bite_step", "feynman_diagnose") and (
        one_bite_action == "continue" or matched_continue_phrase
    ):
        # TurnPostActionBar sends the destination. Typed continuations send zero.
        next_step = min(12, max(1, prior_step_index + 1, int(one_bite_step_index)))
        return FeynmanOneBiteDecision(
            stage="one_bite_step",
            one_bite_step_index=next_step,
            one_bite_has_more=next_step < 12,
            suppress_micro_check_bar=True,
            gate_reason="one_bite_continue",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Factual lookup bypass on fresh turns
    if resolved_intent == "factual_lookup":
        return FeynmanOneBiteDecision(
            stage="direct",
            gate_reason="direct_bypass",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # P0-5 gate: explicit thorough/textbook-grounded explanation or compound
    # deliverable requests (interactive visual, quick-check quiz) skip feynman_invite
    # AND one_bite truncation so the tutor fulfills the full request on Turn 1.
    if resolved_intent == "concept_explain" and _is_explicit_full_or_compound_request(user_text):
        return FeynmanOneBiteDecision(
            stage="direct",
            feynman_skippable=False,
            feynman_skipped=False,
            suppress_micro_check_bar=False,
            skip_answer_review=False,
            gate_reason="explicit_compound_or_full_request",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Gate 1: mode in {auto, coach}, feynman_first != off, not research_pro/paper/page_lookup
    if (
        configured_mode not in ("auto", "coach")
        or feynman_first == "off"
        or cognitive_band == "research_pro"
        or material_kind == "paper"
    ):
        if (
            resolved_intent == "concept_explain"
            and one_bite == "always"
            and cognitive_band != "research_pro"
            and material_kind != "paper"
        ):
            return FeynmanOneBiteDecision(
                stage="one_bite_step",
                one_bite_step_index=1,
                one_bite_has_more=True,
                suppress_micro_check_bar=True,
                gate_reason="gate1_one_bite_always",
                cooldown_active=cooldown_active,
                session_skip_count=session_skip_count,
            )
        return FeynmanOneBiteDecision(
            stage=resolved_style,
            gate_reason="gate1_bypass",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Gate 2: intent == concept_explain and cognitive_lens is None
    if resolved_intent != "concept_explain":
        return FeynmanOneBiteDecision(
            stage=resolved_style,
            gate_reason="gate2_non_concept",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Non-zh/en language fallback: gentle skips regex-triggered feynman_invite
    if not is_zh_en and feynman_first == "gentle":
        if one_bite != "off":
            return FeynmanOneBiteDecision(
                stage="one_bite_step",
                one_bite_step_index=1,
                one_bite_has_more=True,
                suppress_micro_check_bar=True,
                gate_reason="non_zh_en_gentle_one_bite",
                cooldown_active=cooldown_active,
                session_skip_count=session_skip_count,
            )
        return FeynmanOneBiteDecision(
            stage=resolved_style,
            gate_reason="non_zh_en_gentle_bypass",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Gate 4: exclude short lookups (<8 zh chars or <4 en words without principle keyword)
    has_principle_kw = bool(_PRINCIPLE_KW_RE.search(user_text)) if is_zh_en else False
    if lang_family == "zh":
        is_short_lookup = len(_CJK_RE.findall(user_text)) < 8 and not has_principle_kw
    elif lang_family == "en":
        is_short_lookup = len(re.findall(r"[A-Za-z0-9']+", user_text)) < 4 and not has_principle_kw
    else:
        is_short_lookup = len(user_text.strip()) < 16

    if is_short_lookup:
        if one_bite != "off":
            return FeynmanOneBiteDecision(
                stage="one_bite_step",
                one_bite_step_index=1,
                one_bite_has_more=True,
                suppress_micro_check_bar=True,
                gate_reason="gate4_short_lookup",
                cooldown_active=cooldown_active,
                session_skip_count=session_skip_count,
            )
        return FeynmanOneBiteDecision(
            stage=resolved_style,
            gate_reason="gate4_short_lookup_no_bite",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Gate 5: user already gave intuition (>= 22 chars + intuition pattern) -> feynman_diagnose
    if len(user_text.strip()) >= 22 and matched_intuition:
        has_more = one_bite != "off"
        return FeynmanOneBiteDecision(
            stage="feynman_diagnose",
            one_bite_step_index=1,
            one_bite_has_more=has_more,
            suppress_micro_check_bar=has_more,
            gate_reason="gate5_intuition_provided",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # Gate 6: persistent branch cooldown (3-turn cooldown or >=2 skips silent degrade)
    if cooldown_active or session_skip_count >= 2:
        if one_bite != "off":
            return FeynmanOneBiteDecision(
                stage="one_bite_step",
                one_bite_step_index=1,
                one_bite_has_more=True,
                suppress_micro_check_bar=True,
                gate_reason="gate6_cooldown_degrade",
                cooldown_active=cooldown_active,
                session_skip_count=session_skip_count,
            )
        return FeynmanOneBiteDecision(
            stage=resolved_style,
            gate_reason="gate6_cooldown_bypass",
            cooldown_active=cooldown_active,
            session_skip_count=session_skip_count,
        )

    # All 6 gates passed -> feynman_invite
    return FeynmanOneBiteDecision(
        stage="feynman_invite",
        feynman_skippable=True,
        suppress_micro_check_bar=True,
        skip_answer_review=True,
        gate_reason="all_6_gates_passed",
        cooldown_active=cooldown_active,
        session_skip_count=session_skip_count,
    )


def build_pedagogy_prompt_block(
    language: str = "zh",
    style: EffectivePedagogyStyle = "coach",
    *,
    strict_lock: bool = False,
) -> str:
    """System prompt directive injected for Try-First, Guided Coach, or Concept-Probe turns."""
    zh = language.lower().startswith("zh")
    if style == "worked_example":
        if zh:
            return (
                "学习者对这个知识点还在起步阶段，请用自然温和的真人老师口吻带他上手，不要冷冰冰反问。"
                "先换一道严格更简单的同类例题（难度守恒：演示题绝不可比原题系数更复杂、阶数更高或更难算，如原题是 $\\int x e^x dx$ 绝不可换成 $\\int x e^{2x} dx$；若原题本身已是教材最简原型，直接用原题拆解第一步，不要生造更难的替代题），"
                "用 3–4 行顺畅演示一遍核心做法和前提（不直接替他算出原题终解）；"
                "接着若演示的是同类例题，顺势请他照着写出原题的第一步列式；若已直接拆解原题第一步，只需请他顺手补完余下收尾步骤（不要让他重复抄写刚示范过的第一步）。语气放松，不用编号清单，也提醒他随时可以直接要完整解。"
            )
        return (
            "The learner is still building fluency on this topic, so guide warmly like a human tutor instead of quizzing cold. "
            "Walk through one quick 3–4 line analogous example that is STRICTLY simpler than their problem "
            "(difficulty conservation: never pick harder coefficients, higher order, or extra chain-rule factors—e.g. never replace $\\int x e^x dx$ with $\\int x e^{2x} dx$; "
            "if the original problem is already the simplest textbook prototype, walk through Step 1 directly on the original problem instead of inventing a harder substitute), "
            "showing the method and key condition without solving their original problem completely, "
            "then invite them to try Step 1 on their own problem (or, if you already walked through Step 1 of the original problem, invite them to finish the remaining wrap-up step without repeating Step 1). Keep it conversational and remind them they can ask for the full solution anytime."
        )
    if style == "try_first":
        if strict_lock:
            if zh:
                return (
                    "【先想后讲 · 严格护栏（严禁直接泄题）】\n"
                    "当前开启了专注/家长防泄题锁：本轮绝对不要给出最终数值、最终化简结果或完整推导。"
                    "用自然简短的一两句话点破本题最核心的前提或切入点，然后提一个具体的引导问题，请对方先迈出第一步；"
                    "如果卡住，提醒对方可以说「给一步提示」。"
                )
            return (
                "[Try-First Strict Guardrail — NEVER give the final answer]\n"
                "Strict spoiler lock is active: NEVER give the final numerical/symbolic result or complete derivation in this turn. "
                "In one or two natural sentences, point out the key theorem condition or entry angle, then ask one concrete prompt for the learner's first step."
            )
        if zh:
            return (
                "【轻引导模式（严禁直接泄题）】\n"
                "这是一道值得对方先动一下脑子的题：本轮暂不直接给出最终数值答案或完整推导，用自然口语帮他找到切入方向。"
                "一两句话点出关键前提、法则选择或常见坑，再抛一个好接话的小问题请他迈出第一步；"
                "语气像坐在旁边的老师一样轻松，也顺带说一句「要是想直接看完整推导或卡住了，随时告诉我」。"
            )
        return (
            "[Guided First-Step Nudge — NEVER give the final answer yet]\n"
            "Help the learner take the opening step themselves: NEVER give the final numerical/symbolic answer or full derivation on this opening turn. "
            "In one or two natural sentences, highlight the key condition or angle of attack, then invite their first step with one approachable question; "
            "let them know they can ask for a hint or the full solution anytime."
        )
    if style == "scratchpad_check":
        if zh:
            return (
                "【手写草稿 / 多步推导逐行定位（ProcessBench Step-K · 严禁剧透后续步骤与最终答案）】\n"
                "学习者发来了自己的半截推导或草稿。用自然口语直接帮他定位：先明确肯定从第 1 步到第 `k-1` 步里哪些变形成立，"
                "再精准指出最早出错的第 `k` 步，结合具体表达式说清为什么那里不对或漏了条件，"
                "最后提一个简短具体的问题请他自己修正第 `k` 步——本轮严禁剧透后续步骤与最终答案。"
            )
        return (
            "[Student Scratchpad Localization (ProcessBench Step-K — No Final Spoiler)]\n"
            "The learner shared their partial work. Respond in calm, natural prose: acknowledge which prefix steps `1 .. k-1` are valid, "
            "pinpoint the earliest faulty step `k` by referring directly to its expression and explaining the slip or missing condition, "
            "and ask one concise question so they can repair Step `k` themselves—NEVER spoil steps `k+1 .. N` or the final answer in this turn."
        )
    if style == "concept_probe":
        if zh:
            return (
                "用自然通俗的短段把概念讲透（核心直觉、前提条件和关键公式 `$...$` 自然衔接，不堆小标题和机械清单）；"
                "讲完后顺势接一句轻松的 15 秒主动生成追问，比如换个边界条件或举个临界反例请对方试着判断，直接提问即可。"
            )
        return (
            "Explain the concept in clear, conversational short paragraphs—connecting intuition, exact preconditions, and key `$...$` math without stiff headings or checklists. "
            "Close naturally with one quick ~15-second question (e.g., testing a boundary case or counterexample) directly, with no extra heading."
        )

    if zh:
        return (
            "【启发式学习教练模式】\n"
            "用自然口语像真人老师一样引导，而不是一口气把答案倒出来："
            "先用一两句话点破卡点（如果对方发了尝试步骤，先肯定对的部分再点出首个偏差），给出关键的切入变形或桥梁并留出最后半步让对方跨过去，"
            "最后用一句自然的问句请他验算边界或补上最后一步（对用户只说通俗的「思路提示 / 关键步骤 / 答案」，不说生硬术语）。"
            "如果对方明确说要完整推导、对答案或赶时间，或者只是查页码事实，立刻直给完整答案，绝不卖关子。"
        )
    return (
        "[Guided Learning Coach Mode]\n"
        "Guide like a real teacher in natural prose instead of dumping the finished solution upfront: "
        "in one or two sentences pinpoint the crux (or the earliest slip in the learner's attempt), offer the key bridge while holding back the final step, "
        "and end with one natural question inviting them to finish or test a boundary. "
        "If they explicitly ask for the full derivation/answer or ask a factual/page lookup, give the complete answer immediately."
    )


def audit_tutor_response_leakage(
    response_text: str,
    *,
    expected_answer: str = "",
    user_prompt: str = "",
) -> dict[str, Any]:
    """MathTutorBench-style 3-layer auditor for Try-First answer leakage & consistency."""
    from ..tutor_guard import detect_runtime_answer_leakage

    return detect_runtime_answer_leakage(
        response_text,
        expected_answer=expected_answer,
        user_prompt=user_prompt,
    )


# ── SQLite Schema & In-Place Upgrade ────────────────────────────────────────


def _add_column_if_missing(
    conn: sqlite3.Connection, table: str, column: str, ddl_tail: str
) -> None:
    cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        try:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_tail}")
        except sqlite3.OperationalError:
            # Another inbox writer may have completed this migration while we waited.
            if column not in {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}:
                raise


def ensure_closed_loop_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS practice_transfer_challenges (
            challenge_id TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL,
            diagnosis_tag TEXT NOT NULL DEFAULT '',
            diagnosis_detail TEXT NOT NULL DEFAULT '',
            question TEXT NOT NULL,
            options_json TEXT NOT NULL,
            correct_answer TEXT NOT NULL,
            question_mode TEXT NOT NULL DEFAULT 'choice',
            expected_answer TEXT NOT NULL DEFAULT '',
            key_concepts_json TEXT NOT NULL DEFAULT '[]',
            prompt_hint TEXT NOT NULL DEFAULT '',
            explanation TEXT NOT NULL DEFAULT '',
            was_original_correct INTEGER NOT NULL DEFAULT 0,
            verified INTEGER NOT NULL DEFAULT 0,
            passed INTEGER NOT NULL DEFAULT 0,
            user_answer TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL,
            verified_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_transfer_entry
            ON practice_transfer_challenges(entry_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS practice_placement_sessions (
            token TEXT PRIMARY KEY,
            path_id TEXT NOT NULL,
            items_json TEXT NOT NULL,
            submitted INTEGER NOT NULL DEFAULT 0,
            cascaded_saved INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS practice_blindspot_dismissals (
            tag_key TEXT PRIMARY KEY,
            tag TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT 'mastered',
            dismissed_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS practice_micro_checks (
            check_id TEXT PRIMARY KEY,
            blindspot_tag TEXT NOT NULL,
            question TEXT NOT NULL,
            options_json TEXT NOT NULL,
            correct_answer TEXT NOT NULL,
            explanation TEXT NOT NULL,
            session_id TEXT NOT NULL DEFAULT '',
            turn_id TEXT NOT NULL DEFAULT '',
            material_id TEXT NOT NULL DEFAULT '',
            material_title TEXT NOT NULL DEFAULT '',
            locator INTEGER NOT NULL DEFAULT 0,
            committed_entry_id INTEGER,
            created_at REAL NOT NULL,
            subject_id TEXT NOT NULL DEFAULT '',
            knowledge_point_id TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS practice_step_diagnoses (
            diag_id TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL,
            broken_step_number INTEGER NOT NULL DEFAULT 1,
            broken_step_text TEXT NOT NULL DEFAULT '',
            bug_tag TEXT NOT NULL DEFAULT '',
            diagnosis TEXT NOT NULL DEFAULT '',
            fix_guide TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_step_diag_entry
            ON practice_step_diagnoses(entry_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS practice_grade_tokens (
            grade_token TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL,
            passed INTEGER NOT NULL,
            score_ratio REAL NOT NULL DEFAULT 0.0,
            transcribed_text TEXT NOT NULL DEFAULT '',
            grading_mode TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL,
            consumed_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_practice_grade_tokens_entry
            ON practice_grade_tokens(entry_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS practice_staged_cards (
            draft_id TEXT PRIMARY KEY,
            source_kind TEXT NOT NULL DEFAULT 'chat',
            session_id TEXT NOT NULL DEFAULT '',
            turn_id TEXT NOT NULL DEFAULT '',
            material_id TEXT NOT NULL DEFAULT '',
            material_title TEXT NOT NULL DEFAULT '',
            locator INTEGER NOT NULL DEFAULT 0,
            knowledge_point_id TEXT NOT NULL DEFAULT '',
            question TEXT NOT NULL,
            question_type TEXT NOT NULL DEFAULT 'fill_in_blank',
            correct_answer TEXT NOT NULL,
            explanation TEXT NOT NULL DEFAULT '',
            source_excerpt TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            committed_entry_id INTEGER,
            created_at REAL NOT NULL,
            decided_at REAL
        );
        CREATE TABLE IF NOT EXISTS practice_staged_card_sources (
            draft_id TEXT NOT NULL,
            source_key TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            session_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            material_id TEXT NOT NULL,
            material_title TEXT NOT NULL,
            locator INTEGER NOT NULL,
            source_excerpt TEXT NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (draft_id, source_key)
        );
        CREATE INDEX IF NOT EXISTS idx_staged_card_sources_turn
            ON practice_staged_card_sources(turn_id, source_kind);
        CREATE INDEX IF NOT EXISTS idx_staged_cards_status
            ON practice_staged_cards(status, created_at DESC);
        """
    )
    _add_column_if_missing(
        conn, "practice_micro_checks", "question_mode", "TEXT NOT NULL DEFAULT 'choice'"
    )
    _add_column_if_missing(
        conn, "practice_micro_checks", "expected_answer", "TEXT NOT NULL DEFAULT ''"
    )
    _add_column_if_missing(
        conn, "practice_micro_checks", "key_concepts_json", "TEXT NOT NULL DEFAULT '[]'"
    )
    _add_column_if_missing(conn, "practice_micro_checks", "prompt_hint", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "practice_micro_checks", "subject_id", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(
        conn, "practice_micro_checks", "knowledge_point_id", "TEXT NOT NULL DEFAULT ''"
    )

    _add_column_if_missing(
        conn, "practice_transfer_challenges", "question_mode", "TEXT NOT NULL DEFAULT 'choice'"
    )
    _add_column_if_missing(
        conn, "practice_transfer_challenges", "expected_answer", "TEXT NOT NULL DEFAULT ''"
    )
    _add_column_if_missing(
        conn, "practice_transfer_challenges", "key_concepts_json", "TEXT NOT NULL DEFAULT '[]'"
    )
    _add_column_if_missing(
        conn, "practice_transfer_challenges", "prompt_hint", "TEXT NOT NULL DEFAULT ''"
    )

    _add_column_if_missing(
        conn, "practice_placement_sessions", "cascaded_saved", "INTEGER NOT NULL DEFAULT 0"
    )
    _add_column_if_missing(conn, "practice_staged_cards", "committed_entry_id", "INTEGER")
    _add_column_if_missing(
        conn, "practice_staged_cards", "source_kind", "TEXT NOT NULL DEFAULT 'chat'"
    )
    _add_column_if_missing(
        conn, "practice_staged_cards", "quality_score", "INTEGER NOT NULL DEFAULT 80"
    )
    _add_column_if_missing(
        conn, "practice_staged_cards", "quality_issues_json", "TEXT NOT NULL DEFAULT '[]'"
    )
    _add_column_if_missing(
        conn, "practice_staged_cards", "occlusion_json", "TEXT NOT NULL DEFAULT ''"
    )
    _add_column_if_missing(conn, "practice_staged_cards", "fingerprint", "TEXT NOT NULL DEFAULT ''")
    # Legacy duplicates stay intact. Only new, active identities are constrained.
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_staged_cards_active_v2
        ON practice_staged_cards(fingerprint)
        WHERE substr(fingerprint, 1, 3) = 'v2:' AND status IN ('pending','accepted','auto_enqueued')""")
    conn.execute("""CREATE INDEX IF NOT EXISTS idx_staged_cards_legacy_content
        ON practice_staged_cards(material_id, question_type, created_at DESC)
        WHERE fingerprint='' OR length(fingerprint)=24""")
    from ..tutor_guard import ensure_tutor_guard_tables

    ensure_tutor_guard_tables(conn)


# ── Shared Helpers & Generative Grading ─────────────────────────────────────


def _extract_entry_rubric_points(
    entry: dict[str, Any],
    expected: str,
    *,
    kp_checklist: list[str] | None = None,
    rubric_items: list[dict[str, Any]] | None = None,
) -> list[Any]:
    raw_pts = entry.get("concept_rubric") or entry.get("rubric_points")
    if isinstance(raw_pts, list) and raw_pts:
        return raw_pts
    exp = (expected or "").strip()
    if exp.startswith("{") and exp.endswith("}"):
        try:
            obj = json.loads(exp)
            if isinstance(obj, dict):
                j_pts = (
                    obj.get("points")
                    or obj.get("rubric")
                    or obj.get("criteria")
                    or obj.get("keywords")
                )
                if isinstance(j_pts, list) and j_pts:
                    return j_pts
        except (json.JSONDecodeError, RecursionError):
            # A free-text answer can itself be a brace-delimited math set.
            pass
    if kp_checklist:
        return list(kp_checklist)
    if rubric_items:
        return [str(item.get("criterion") or "") for item in rubric_items if item.get("criterion")]
    if exp:
        clauses = [c.strip() for c in re.split(r"[；;。.\n]+", exp) if c.strip()]
        if clauses:
            return clauses
    return []


def _evaluate_concept_rubric_antigaming(
    ans_text: str,
    *,
    question_text: str = "",
    rubric_points: list[Any] | tuple[Any, ...] = (),
) -> dict[str, Any] | None:
    if not (ans_text or "").strip():
        return None
    try:
        from deeptutor.services.practice.concept_rubric_antigaming import (
            score_antigaming_probability,
        )

        return score_antigaming_probability(
            ans_text,
            question_text=question_text,
            rubric_points=rubric_points,
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Concept rubric anti-gaming check skipped: %s", exc)
        return None


def _build_antigaming_fast_path_feedback(zh: bool) -> tuple[str, str, list[dict[str, Any]]]:
    ag_bug_tag = "空洞套话/关键词堆砌" if zh else "Low-Substance / Rubric Gaming"
    ag_summary = (
        "作答存在空洞套话、机械复述题干或仅堆砌关键词，缺少针对核心原理/因果机制的具体说明，请用自己的话写出关键依据。"
        if zh
        else "Answer relies on hollow filler, prompt parroting, or keyword stuffing without concrete causal/mechanism reasoning."
    )
    ag_rubric = [
        {
            "criterion": "核心机制与因果论证（防套话核验）"
            if zh
            else "Core Mechanism & Anti-Gaming Check",
            "points": 10,
            "earned": 3,
            "hit": False,
            "comment": ag_summary,
        }
    ]
    return ag_bug_tag, ag_summary, ag_rubric
