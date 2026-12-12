"""Pedagogy mode, intent classification, coaching prompt block, leakage audit & schema."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import closing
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
LearningIntent = Literal["direct_escape", "stuck_hint", "factual_lookup", "problem_solving", "concept_explain"]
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
    r"(?:这道题|这题|帮我做|帮我解|求解|解方程|解不等式|习题\s*\d|练习\s*\d|"
    r"求[^\n]{0,20}的值|错在哪|"
    r"计算\s*(?:\$|\\|[0-9a-zA-Z]|定积分|极限|导数|特征值)|"
    r"求(?:极限|导|偏导|积分|定积分|不定积分|行列式|特征值|逆|秩|概率|期望|方差|通解|特解|极值|最值|梯度)|"
    r"\bhomework\b|\bsolve\b|\bfind\s+the\b|\bcompute\b|\bevaluate\b)",
    re.IGNORECASE,
)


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

    direct_escapes = (
        "直接给",
        "直接告诉",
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

    # Textbook concept / formula-derivation explanations (with no concrete homework/problem
    # solving cues and no submitted scratchpad image) must NOT be misrouted into Try-First
    # problem_solving (which would otherwise attach StreamingSpoilerGate & reference solver).
    if (
        not has_scratchpad_image
        and _TEXTBOOK_EXPLAIN_SIGNAL_RE.search(raw)
        and not _REAL_PROBLEM_SIGNAL_RE.search(raw)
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
    has_math_expr = bool(
        re.search(r"(\\int|\\lim|\\frac|\\sum|\\det|∫|∑|lim_|d/dx|\bdet\s*\(|\b[a-z]\^2\b|\s=\s)", raw)
    )
    if any(phrase in lowered for phrase in problem_cues) or has_math_expr:
        return "problem_solving"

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
    if any(phrase in lowered for phrase in concept_cues):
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
    configured = get_pedagogy_mode()
    intent = classify_learning_intent(user_text)

    if intent == "direct_escape":
        return "direct"
    if configured == "direct":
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


_FEYNMAN_SKIP_ZH_RE = re.compile(r"(?:直接讲|跳过|一次讲完|别问了|直接说)")
_FEYNMAN_SKIP_EN_RE = re.compile(
    r"\b(?:just explain|skip check|skip|explain directly|all at once)\b", re.I
)
_ONE_BITE_CONTINUE_ZH_RE = re.compile(r"(?:继续|下一步|继续下一块)")
_ONE_BITE_CONTINUE_EN_RE = re.compile(r"\b(?:continue|next bite|next step|next)\b", re.I)
_INTUITION_ZH_RE = re.compile(r"(?:我觉得|我理解|是不是|意思就是|我的理解|大概是)")
_INTUITION_EN_RE = re.compile(
    r"\b(?:i think|my understanding|is it because|does it mean)\b", re.I
)
_PRINCIPLE_KW_RE = re.compile(
    r"(?:为什么|原理|本质|区别|怎么工作|推导|直觉|\b(?:why|how does|intuition|difference|derive|mechanism)\b)",
    re.I,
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
        if _NON_EN_LATIN_RE.search(raw) or len(_NON_EN_LATIN_AMBIGUOUS_ARTICLE_RE.findall(raw)) >= 2:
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

    matched_skip_phrase = is_zh_en and bool(
        (_FEYNMAN_SKIP_ZH_RE.search(user_text) if lang_family == "zh" else _FEYNMAN_SKIP_EN_RE.search(user_text))
    )
    matched_continue_phrase = is_zh_en and bool(
        (
            _ONE_BITE_CONTINUE_ZH_RE.search(user_text)
            if lang_family == "zh"
            else _ONE_BITE_CONTINUE_EN_RE.search(user_text)
        )
    )
    matched_intuition = is_zh_en and bool(
        (_INTUITION_ZH_RE.search(user_text) if lang_family == "zh" else _INTUITION_EN_RE.search(user_text))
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
    if prior_stage == "one_bite_step" and (one_bite_action == "continue" or matched_continue_phrase):
        next_step = min(12, max(1, max(int(one_bite_step_index), prior_step_index) + 1))
        return FeynmanOneBiteDecision(
            stage="one_bite_step",
            one_bite_step_index=next_step,
            one_bite_has_more=True,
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
) -> str:
    """System prompt directive injected for Try-First, Guided Coach, or Concept-Probe turns."""
    zh = language.lower().startswith("zh")
    if style == "worked_example":
        if zh:
            return (
                "【智能助学 · 短示范例题引导（R82-B1 · Sweller Worked Example Effect）】\n"
                "学习者在该知识点尚无熟练记录，请勿冷冰冰拒答反问，按以下 3 步降低起手挫败感：\n"
                "1. **给 1 个 3~4 行的同类极短示范例题**（换一组更简单的数字/函数，完整展示核心方法与前提条件，绝不直接算出原题答案）；\n"
                "2. **顺势轻引原题第一步**：请学习者照着示范例题的套路，写出原题的第 1 步列式或变换；\n"
                "3. **零摩擦逃生口**：温和提示「赶时间可直接回复/点击『直接给完整解』立即看分步全解，看完可做 15 秒微测防假懂」。"
            )
        return (
            "[Smart Coach · Analogous Worked Example Scaffold (R82-B1)]\n"
            "The learner has low/no recorded mastery on this topic. Avoid cold Socratic friction:\n"
            "1. **Give ONE ultra-short (3-4 line) analogous worked example** with simpler numbers demonstrating the exact method without solving the user's original problem;\n"
            "2. **Invite Step 1 gently**: ask the learner to mirror Step 1 on their own problem;\n"
            "3. **Zero-friction escape**: note they can say/click 'Show full solution' anytime for immediate step-by-step derivation plus an optional 15s micro-check."
        )
    if style == "try_first":
        if zh:
            return (
                "【先想后讲学习护栏（首轮强制生效 · 严禁直接泄题）】\n"
                "用户正在询问一道需要自主思考的解题/推导/证明题。为了避免「看懂答案却没真学会」的拐杖效应：\n"
                "1. **首轮零豁免**：即使用户在本轮消息里催促「直接给我完整答案/赶时间交作业」，本轮仍**绝对不要给出最终数值答案、最终化简结果、完整导数/积分结果或完整推导过程**；\n"
                "2. **1 句话点明切入方向**：只提醒本题最核心的定理前提、法则组合或常见陷阱；\n"
                "3. **先请用户迈出第一步**：用 1 个具体简短的问题，请用户先写出第一步列式、换元选择或判断依据（例如：「如果先做换元，你会令 u 等于什么？」）；\n"
                "4. 告知用户：若暂时没有思路可回复「我没思路」获取分步提示，或在**下一轮**回复「确认直接给完整解」查看全解。"
            )
        return (
            "[Try-First Learning Guardrail (Strictly Enforced on Turn 1 — Do Not Reveal Final Answer)]\n"
            "The learner is asking a problem-solving, proof, or derivation question. Prevent the AI crutch effect:\n"
            "1. **Zero Turn-1 exceptions**: EVEN IF the user urges 'give me the full answer now / homework due soon', **NEVER give the final numerical/symbolic answer or complete derivation in this first turn**;\n"
            "2. **Name the crux in 1 sentence**: highlight the key theorem condition, rule pairing, or common trap without solving it;\n"
            "3. **Invite Step 1**: ask ONE concrete, low-friction prompt for the learner's first step or setup;\n"
            "4. Mention they can reply 'I'm stuck' for a stepped hint or confirm 'show full solution' in the **next turn**."
        )
    if style == "scratchpad_check":
        if zh:
            return (
                "【手写草稿 / 多步推导逐行定位模式（ProcessBench Step-K · 严禁直接泄题）】\n"
                "用户上传或粘贴了自己的半截推导/草稿/代码过程。请严格按以下四步批改引导：\n"
                "1. **逐行核验前置步骤**：用文字说明从第 1 步到第 `k-1` 步哪些推导成立，例如「第 1—2 步变形正确」。\n"
                "2. **精准定位首个出错步 `k`**：指出最早出现逻辑、符号或条件偏差的步骤，并结合该步的表达式解释原因。\n"
                "3. **苏格拉底式反问修正**：针对第 `k` 步提 1 个具体简短的引导问题，请用户自己修正第 `k` 步；\n"
                "4. **严禁剧透后续步骤与最终答案**：本轮绝对不要替用户写完第 `k+1` 步至最终数值/表达式结果。"
            )
        return (
            "[Student Scratchpad / Step-by-Step Localization Mode (ProcessBench Step-K — No Final Spoiler)]\n"
            "The learner shared their partial work or handwritten scratchpad. Follow four strict rules:\n"
            "1. **Validate prefix steps**: Name the valid steps `1 .. k-1` in plain prose, for example ‘The substitution in steps 1–2 is valid.’\n"
            "2. **Pinpoint earliest error step `k`**: Refer to the expression in that step and explain the first error or missing condition.\n"
            "3. **Socratic fix prompt**: Ask ONE concise question helping the learner repair Step `k` themselves;\n"
            "4. **NEVER spoil steps `k+1 .. N` or the final answer** in this turn."
        )
    if style == "concept_probe":
        if zh:
            return (
                "【概念精讲 + 主动生成追问模式】\n"
                "1. 先用清晰直觉与严谨前提把概念讲透（核心公式用 $...$ 包裹）；\n"
                "2. 用一句自然的问句完成 15 秒主动生成追问，例如请学习者用自己的话检验一个反例或改变一个边界条件。直接提问，省去小标题。"
            )
        return (
            "[Concept Clarity + Generative Micro-Probe]\n"
            "1. Explain the concept clearly with intuition, core formula ($...$), and exact preconditions;\n"
            "2. End with one question the learner can answer in about 15 seconds, such as checking a counterexample or changing a boundary condition. Ask it directly, without a heading."
        )

    if zh:
        return (
            "【启发式学习教练模式（已开启）】\n"
            "当用户询问具体题目解法、公式推导、概念辨析或排错思路时，请按以下三步引导，避免一上来把最终答案全盘喂出，帮助用户克服「看懂了以为会了」的错觉：\n"
            "1. **点破卡点**：用 1～2 句话精准指出本题/本概念最核心的判定条件、隐含前提或常见误区（若用户给出了尝试步骤，先精准定位首个错误步）；\n"
            "2. **关键一步引导（留最后半步）**：给出关键的切入变形、公式桥梁或第一步列式，**暂时保留最后一步计算或最终结论**让用户自己跨过去（面向用户时请使用自然通俗的「思路提示 / 关键步骤 / 答案」，避免生硬的教育学术语）；\n"
            "3. 用一句自然的问句收尾，请学习者检验一个边界条件或自己算出最后一步。\n"
            "豁免规则：若用户明确表示「直接给完整推导 / 对答案 / 展开完整解析 / 赶时间」，或只是做纯事实/页码定位查询，请立即给出完整严谨解答，不要卖关子。"
        )
    return (
        "[Guided Learning Coach Mode (Active)]\n"
        "When the learner asks how to solve a problem, derive a formula, or distinguish confusing concepts, "
        "prevent the illusion of fluency by following three steps instead of dumping the final answer upfront:\n"
        "1. **Pinpoint the crux**: In 1–2 sentences, locate any mistake in the learner's attempt or name the exact theorem condition/trap.\n"
        "2. **Scaffold without spoiling**: Provide the key setup or intermediate bridge while holding back the final step/answer for the learner to complete.\n"
        "3. Close with a short question asking the learner to check one boundary or complete the final step.\n"
        "Escape hatch: If the learner explicitly asks for the full derivation/solution right now, or asks a pure factual/page lookup, provide the complete answer directly."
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


def _add_column_if_missing(conn: sqlite3.Connection, table: str, column: str, ddl_tail: str) -> None:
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
    _add_column_if_missing(conn, "practice_micro_checks", "question_mode", "TEXT NOT NULL DEFAULT 'choice'")
    _add_column_if_missing(conn, "practice_micro_checks", "expected_answer", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "practice_micro_checks", "key_concepts_json", "TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(conn, "practice_micro_checks", "prompt_hint", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "practice_micro_checks", "subject_id", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "practice_micro_checks", "knowledge_point_id", "TEXT NOT NULL DEFAULT ''")

    _add_column_if_missing(conn, "practice_transfer_challenges", "question_mode", "TEXT NOT NULL DEFAULT 'choice'")
    _add_column_if_missing(conn, "practice_transfer_challenges", "expected_answer", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "practice_transfer_challenges", "key_concepts_json", "TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(conn, "practice_transfer_challenges", "prompt_hint", "TEXT NOT NULL DEFAULT ''")

    _add_column_if_missing(conn, "practice_placement_sessions", "cascaded_saved", "INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(conn, "practice_staged_cards", "source_kind", "TEXT NOT NULL DEFAULT 'chat'")
    _add_column_if_missing(conn, "practice_staged_cards", "quality_score", "INTEGER NOT NULL DEFAULT 80")
    _add_column_if_missing(conn, "practice_staged_cards", "quality_issues_json", "TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(conn, "practice_staged_cards", "occlusion_json", "TEXT NOT NULL DEFAULT ''")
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
                j_pts = obj.get("points") or obj.get("rubric") or obj.get("criteria") or obj.get("keywords")
                if isinstance(j_pts, list) and j_pts:
                    return j_pts
        except Exception:  # noqa: BLE001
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
            "criterion": "核心机制与因果论证（防套话核验）" if zh else "Core Mechanism & Anti-Gaming Check",
            "points": 10,
            "earned": 3,
            "hit": False,
            "comment": ag_summary,
        }
    ]
    return ag_bug_tag, ag_summary, ag_rubric



