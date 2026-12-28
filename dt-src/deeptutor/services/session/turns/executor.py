"""Generated behavior slice of the unified turn runtime."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import contextlib
from contextvars import Token
import functools
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import TYPE_CHECKING, Any

from deeptutor.core import grounding
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.core.turn_request import TurnPedagogyMeta
from deeptutor.services.llm.turn_errors import (
    exception_fields,
    failure_text,
    localized_terminal,
    terminal_failure_metadata,
)
from deeptutor.services.session.artifact_attachments import (
    artifact_attachments,
    fill_preview_text,
)
from deeptutor.services.session.model_history import SOURCE_MESSAGE_METADATA_KEY
from deeptutor.services.session.provider_response_state import (
    normalize_provider_response_state,
)
from deeptutor.services.session.workspace_preferences import (
    WORKSPACE_MODE_MASTERY,
    WORKSPACE_MODE_READING,
)
from deeptutor.services.workspace.activity import workspace_writer

from .._turn_runtime_shared import (
    PaceMetaStreamFilter,
    _assemble_persisted_answer,
    _build_question_bank_context,
    _clip_text,
    _count_branch_user_turns,
    _extract_followup_question_context,
    _extract_memory_references,
    _extract_side_chat_context,
    _format_followup_question_context,
    _format_side_chat_context,
    _mastery_action_context,
    _mastery_path_id,
    _partner_group_references,
    _reading_action_context,
    _reading_material_id,
    _reading_material_revision,
    _reading_references,
    _reading_viewport,
    _reading_viewport_image_attachments,
    _reading_workspace_id,
    _repair_chinese_emphasis_for_persistence,
    _request_snapshot_metadata,
    _resolve_side_chat_context,
    _resolve_turn_failure_metadata,
    _resolve_turn_outcome,
    _settle_answer_round,
    _should_capture_assistant_content,
    _should_render_viewport_page,
    _stamp_content_offset,
    _topic_material_manifest,
    _TurnExecution,
    _workspace_mode,
    compute_effective_body_chars,
    strip_pace_meta_tags,
)
from ..quote_attachments import is_quote, quote_block, read_quotes, with_quotes
from .inbox import TurnInbox

if TYPE_CHECKING:
    from deeptutor.runtime.coordination import RuntimeCoordinator
    from deeptutor.services.llm.config import LLMConfig
    from deeptutor.services.session.protocol import SessionStoreProtocol

logger = logging.getLogger(__name__)


def _positive_non_bool_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def _normalize_reading_viewport(value: Any) -> dict[str, Any]:
    """Normalize ``reading_viewport`` while accepting legacy ``page`` and rejecting ``bool``."""
    if not isinstance(value, dict):
        return {}
    locator = _positive_non_bool_int(value.get("locator")) or _positive_non_bool_int(
        value.get("page")
    )
    sanitized = {k: v for k, v in value.items() if k not in {"locator", "page"}}
    if locator > 0:
        sanitized["locator"] = locator
    return _reading_viewport(sanitized)


_VAGUE_STUDY_GOAL_RE = re.compile(
    r"(?:我要|我想|准备|打算|计划|帮我)?\s*(?:备考|准备考|考|学|自学|入门|复习|冲刺|系统学)\s*"
    r"(?:考研|数学[一二三]|高数|高等数学|线代|线性代数|概率论|英语[一二]|政治|408|公考|国考|省考|行测|申论|法考|教资|雅思|托福|GRE|GMAT|微积分|物理|化学|算法|数据结构|机器学习|深度学习|Python|C\+\+|编程|[A-Za-z\u4e00-\u9fff]{2,14})"
    r"|\b(?:i\s+want\s+to\s+(?:study|learn|prepare\s+for)|help\s+me\s+(?:prepare\s+for|study|plan))\b",
    re.IGNORECASE,
)
_CONCRETE_PROBLEM_OR_PLAN_RE = re.compile(
    r"[$\\=<>]|第\s*\d+\s*[题章节讲页]|这道题|求[解证导极限积分]|证明|计算|化简|为什么|怎么解|区别|对比|\b(?:solve|prove|evaluate|integral|derivative|error|traceback|week\s*\d|month|days?|hours?)\b|每天\s*\d+|还有\s*\d+\s*[天周月]|大纲如下|目录如下",
    re.IGNORECASE,
)


def _detect_vague_study_goal(
    *,
    raw_user_content: str,
    history: list[dict[str, Any]],
    has_image: bool,
    extracted_text: str,
    turn_intent: str,
    is_chat_capability: bool,
    is_mastery_cap: bool,
    side_chat_context: bool,
    is_regenerate: bool,
) -> bool:
    """R73 P1-1: Strict 5-gate detector for broad study/exam goals needing <=2-question calibration."""
    # Gate 1: Plain chat capability only (never mastery/side-chat/regenerate).
    if not is_chat_capability or is_mastery_cap or side_chat_context or is_regenerate:
        return False
    # Gate 2: Fresh turn (<=1 prior message) so answered ask_user follow-ups never re-trigger.
    if len(history) > 1:
        return False
    # Gate 3: Zero attachments/images/concrete problem solving intent.
    if (
        has_image
        or (extracted_text or "").strip()
        or turn_intent in ("problem_solving", "direct_escape")
    ):
        return False
    clean = (raw_user_content or "").strip()
    # Gate 4: Short broad request lacking explicit timeline/chapter/formula specifics.
    if not clean or len(clean) > 64 or _CONCRETE_PROBLEM_OR_PLAN_RE.search(clean):
        return False
    # Gate 5: Matches a genuine broad exam/subject study goal.
    return bool(_VAGUE_STUDY_GOAL_RE.search(clean))


def _build_vague_goal_calibration_prompt(language: str) -> str:
    if (language or "").lower().startswith("zh"):
        return (
            "【宽泛学习目标快速定标（R73）】\n"
            "学习者刚提出一个宽泛的备考/自学目标且尚未提供基础与周期。**不要直接堆一大段通用攻略**，请立即调用 `ask_user` 发送 1 张包含**最多 2 个点选问题**的定标卡片：\n"
            "1. 当前基础阶段（如：零基础刚起步 / 学过但基础薄弱 / 已刷完一轮想冲刺提分）；\n"
            "2. 目标周期或每天可投入时间（如：1-2 个月冲刺 / 3-6 个月系统备考 / 长期每天 1 小时）。\n"
            "等用户点选提交后，立刻基于结果调用 `propose_study_plan` 或 `propose_mastery_course` 输出一键落盘卡片。"
        )
    return (
        "[Broad Study Goal Quick Calibration]\n"
        "The learner stated a broad exam/study goal without baseline or timeline. Do NOT dump a generic wall of text. "
        "Immediately call `ask_user` with ONE compact card containing at most 2 clickable questions: "
        "(1) current baseline/stage, (2) target timeline or daily study time. "
        "Once answered, call `propose_study_plan` or `propose_mastery_course` so they can apply the plan in 1 click."
    )


@functools.lru_cache(maxsize=16)
def _turn_prompt_version(capability: str, *, reading: bool) -> str | None:
    """Fingerprint the static template bundle, not the rendered/private prompt."""
    root = Path(__file__).resolve().parents[3]
    if capability == "deep_question":
        directories = [root / "agents/question/prompts"]
    elif capability in {"chat", "immersive_reading"}:
        directories = [root / "agents/chat/prompts"]
    else:
        return None
    if reading:
        directories.append(root / "capabilities/reading/prompts")
    digest = hashlib.sha256()
    try:
        for directory in directories:
            files = sorted(p for p in directory.rglob("*") if p.is_file())
            if not files:
                return None
            for path in files:
                digest.update(path.relative_to(root).as_posix().encode() + b"\0")
                digest.update(path.read_bytes() + b"\0")
    except OSError:
        return None
    return f"bundle-sha256:{capability}:{digest.hexdigest()}"


def _apply_pace_meta(meta: dict[str, Any], stage: str, pace: Any) -> None:
    """Model suggestions cannot extend the 12-step protocol or relabel a finished lesson."""
    if stage not in ("one_bite_step", "feynman_diagnose"):
        return
    step = _positive_non_bool_int(meta.get("one_bite_step_index"))
    if isinstance(pace, dict):
        if isinstance(pace.get("has_more"), bool):
            meta["one_bite_has_more"] = pace["has_more"]
        total = _positive_non_bool_int(pace.get("estimated_total"))
        if max(step, 1) <= total <= 12:
            meta["one_bite_estimated_total"] = total
        if isinstance(pace.get("next_label"), str):
            meta["next_bite_label"] = pace["next_label"].strip()[:80]
    if step >= 12:
        meta["one_bite_has_more"] = False
    if meta.get("one_bite_has_more") is False:
        meta.pop("next_bite_label", None)


def _is_strict_lock_problem_guard(
    *,
    effective_guidance_policy: str,
    is_mastery_cap: bool,
    turn_intent: str,
    mm_mode: str,
) -> bool:
    return bool(
        effective_guidance_policy == "strict_lock"
        and not is_mastery_cap
        and (
            turn_intent in ("problem_solving", "direct_escape", "stuck_hint")
            or mm_mode in ("blank_problem_image", "scratchpad_check")
        )
    )


def _compute_problem_guard_eligibility(
    *,
    effective_guidance_policy: str,
    is_mastery_cap: bool,
    turn_intent: str,
    mm_mode: str,
    fsm_stage: str,
    enable_spoiler_gate: bool,
    effective_pedagogy_for_guard: str,
) -> tuple[bool, bool]:
    """Return ``(should_run_reference, is_problem_turn)`` with strict_lock override on direct_escape."""
    strict_lock_guard = _is_strict_lock_problem_guard(
        effective_guidance_policy=effective_guidance_policy,
        is_mastery_cap=is_mastery_cap,
        turn_intent=turn_intent,
        mm_mode=mm_mode,
    )
    guard_problem_intent = (turn_intent == "problem_solving") or strict_lock_guard
    should_run_reference = bool(
        guard_problem_intent
        and fsm_stage != "feynman_invite"
        and enable_spoiler_gate
        and effective_pedagogy_for_guard in ("try_first", "coach", "scratchpad_check")
    )
    is_problem_turn = bool(
        should_run_reference or (guard_problem_intent and mm_mode == "scratchpad_check")
    )
    return should_run_reference, is_problem_turn


_DIRECT_EXPLAIN_FOLLOWUP_RE = re.compile(
    r"^(?:请)?(?:直接(?:讲解|讲|告诉我|说|回答|给出|展开)|"
    r"不用问了|别问了|跳过|一次讲完|继续(?:讲|说|吧)?|往下讲|展开讲(?:讲)?|"
    r"explain\s+directly|just\s+explain|tell\s+me\s+directly|go\s+ahead|continue|skip(?:\s+warm-?up|\s+check)?)"
    r"[\s。！!？?.，,]*$",
    re.IGNORECASE,
)
_ANCHORED_DIRECT_EXPLAIN_PREFIX_RE = re.compile(
    r"^(?:请直接讲解|Please\s+explain\s+directly)\s*[：:]",
    re.IGNORECASE,
)
_FRUSTRATION_CUE_RE = re.compile(
    r"(?:还是不懂|还是不明白|完全看不懂|太难了|搞不懂|听晕了|看晕了|好崩溃|崩溃了|想放弃|学不会|头大|越看越乱|"
    r"脑子(?:太|很|好)?笨|弱智|笑我|没敢再问|不适合学|心慌|撑不住|好挫败|太累了|脑子(?:就|突然)?(?:一片)?空白|"
    r"明天要考|明天考|"
    r"\b(?:still\s+(?:confused|don'?t\s+(?:get|understand))|totally\s+lost|makes\s+no\s+sense|"
    r"too\s+hard|give\s+up|so\s+frustrated|i'?m\s+stuck|exam\s+tomorrow|panicking|burn(?:ed)?\s*out)\b)",
    re.IGNORECASE,
)
_MULTI_TURN_IMPATIENCE_RE = re.compile(
    r"(?:算了别绕弯子|别绕弯子|直接给我抄|别问了直接|\bjust\s+let\s+me\s+copy\b)",
    re.IGNORECASE,
)


def _resolve_turn_affective_state(
    raw_user_content: str,
    conversation_history: Any = (),
    consecutive_pace_clicks: int = 0,
) -> str:
    """Zero-delay Turn 1+ Affective & Dignity Gate resolver (<1ms, zero-LLM).

    Returns one of: ``'none'``, ``'shame_or_self_doubt'``,
    ``'exam_panic_or_burnout'``, ``'vulnerable_reassurance'``, ``'wonder_or_curiosity'``.
    """
    from deeptutor.services.cognition.pedagogy_policy import (
        detect_affective_state,
        is_tired_farewell,
    )

    text = (raw_user_content or "").strip()
    detected = detect_affective_state(text)
    if detected != "none":
        return detected
    if is_tired_farewell(text):
        return "none"
    if consecutive_pace_clicks <= -2:
        return "exam_panic_or_burnout"
    if not text:
        return "none"
    if _FRUSTRATION_CUE_RE.search(text):
        return "exam_panic_or_burnout"
    if _MULTI_TURN_IMPATIENCE_RE.search(text):
        prior_user_turns = sum(
            1
            for msg in (conversation_history or ())
            if isinstance(msg, dict) and msg.get("role") == "user"
        )
        if prior_user_turns >= 3:
            return "exam_panic_or_burnout"
    return "none"


def _needs_turn4_empathy_deescalation(
    raw_user_content: str,
    conversation_history: Any,
    consecutive_pace_clicks: int,
) -> bool:
    """Trigger Turn 1+ zero-delay Affective & Dignity Gate empathy de-escalation."""
    return (
        _resolve_turn_affective_state(
            raw_user_content,
            conversation_history=conversation_history,
            consecutive_pace_clicks=consecutive_pace_clicks,
        )
        != "none"
    )


def _build_turn4_empathy_directive(
    language: str,
    affective_state: str = "exam_panic_or_burnout",
    *,
    strict_lock: bool = False,
) -> str:
    zh = (language or "").lower().startswith("zh")
    if affective_state == "wonder_or_curiosity":
        if zh:
            return (
                "【好奇与审美共鸣】学习者正带着纯粹的好奇或审美感来聊这个概念（非功利刷题）："
                "1) 开头先真诚接住并共鸣那份浪漫、惊叹或好奇，绝不要泼冷水或生硬割裂情绪与结论；"
                "2) 再用清晰温润的日常语言讲透背后的科学直觉与适用边界，凡出现专业术语当场用白话解释；"
                "3) 严禁强行留计算作业或测验题，保持平等愉快的对话感。"
            )
        return (
            "[Wonder & Curiosity Resonance] The learner is sharing genuine curiosity or aesthetic wonder rather than doing exam drills: "
            "(1) Warmly resonate with that sense of wonder first—never dismiss emotions to lecture; "
            "(2) Explain the underlying scientific intuition and scope in clear everyday words, translating any unavoidable technical term on first use; "
            "(3) Do NOT assign homework exercises or unasked quizzes."
        )
    if affective_state == "vulnerable_reassurance":
        from deeptutor.services.cognition.pedagogy_policy import grounded_encouragement

        guidance = grounded_encouragement(language or "en")
        if strict_lock:
            return (
                "【专注护栏保持】遵守防泄题护栏。只提示一个检查方向，不剧透最终结果或完整推导。"
                if zh
                else "[Strict Lock Active] Respect the spoiler lock. Give one small hint. "
                "Keep the final answer and full reasoning private. "
            ) + guidance
        return ("绝不违心夸对。" if zh else "") + guidance
    if affective_state == "shame_or_self_doubt":
        if strict_lock:
            if zh:
                return (
                    "【情绪与尊严守护 · 专注护栏保持】学习者正流露自我怀疑或羞耻感，同时当前开启了专注/家长防泄题锁："
                    "1) 开头立刻用 1 句平等、真诚、不端着的话稳住他的心理安全，告诉他卡在这里非常正常；"
                    "2) 严守防泄题护栏——本轮绝不给出最终结果或完整推导，只把认知负担压到最轻，给一个生活化、零压力的第一步小抓手；"
                    "3) 结尾自然留一个轻松出口，绝不贴任何考核或评分标签。"
                )
            return (
                "[Affective & Dignity Gate · Strict Lock Active] The learner is expressing self-doubt or shame while strict spoiler lock is active: "
                "(1) Open with ONE equal, warm, grounded sentence protecting their dignity and normalizing the confusion; "
                "(2) Honor the strict spoiler lock—NEVER give the final result or full derivation; cut cognitive load in half and offer only a gentle, zero-pressure Step-1 foothold; "
                "(3) Close warmly with zero grading labels."
            )
        if zh:
            return (
                "【情绪与尊严守护】学习者正流露自我怀疑或羞耻感（担心问题丢人、被嘲笑或怀疑自己太笨）："
                "1) 从题目中容易混淆的地方说起。别代入他人的反应、猜测错误原因、评价智力或使用输赢比喻；"
                "2) 绝不反问施压或架上去先答，直接用最轻、最通俗、生活化的小例子把困惑讲透，把字数压到平常的一半以内以减轻心理负担；"
                "3) 选一种直观方法，一步讲清就停，不催答、不额外出题，别重复安慰。"
            )
        return (
            "[Affective & Dignity Gate] The learner is expressing self-doubt or shame (worrying their question is 'dumb' or feeling inadequate): "
            "(1) Open with ONE equal, warm, grounded sentence protecting their dignity and normalizing the confusion—never preach or brush it off; "
            "(2) Do NOT put them on the spot with a warm-up quiz—explain the core idea directly with one light everyday example in roughly half the usual length; "
            "(3) Stop after one example. Never infer an unstated error, judge intelligence or add a task."
        )
    if strict_lock:
        if zh:
            return (
                "【共情降温 · 专注护栏保持】学习者正处于挫败或考前高压中，同时当前开启了专注/家长防泄题锁："
                "1) 开头先用 1 句平等、温暖、平实的自然话接住情绪（温和真诚，不居高临下说教）；"
                "2) 严格遵守防泄题护栏——本轮绝不给出最终数值、最终化简结果或完整推导，只把步子缩到最轻，给出一个极简、能稳住心态的第一步抓手；"
                "3) 严禁贴任何系统评分或考核标签。"
            )
        return (
            "[Calm Empathy De-escalation · Strict Lock Active] The learner is experiencing frustration, burnout, or exam panic while strict spoiler lock is enabled: "
            "(1) Open with ONE brief, equal, genuinely warm sentence acknowledging the strain—no lecturing; "
            "(2) Respect the strict spoiler lock—NEVER give the final result or complete derivation; shrink cognitive load and offer only the gentlest Step-1 foothold; "
            "(3) Never attach grading or bookkeeping labels."
        )
    if zh:
        return (
            "【共情降温】学习者正处于挫败、羞耻或考前高压中："
            "1) 开头先用 1 句像真人朋友/好老师一样平等、平实的自然话接住情绪（温和真诚，不居高临下说教）；"
            "2) 立刻给出最轻、最清晰、能直接看懂的解答或只差临门一脚的抓手，把字数压到平常的一半以减轻认知压力；"
            "3) 问复习安排时，按可用时间选一两件能完成的事，优先用手头的错题和范围，不列公式清单、不猜考点或保证效果。没看到过程不要断言错因。"
        )
    return (
        "[Calm Empathy De-escalation] The learner is experiencing frustration, burnout, or exam panic: "
        "(1) Open with ONE brief, equal, genuinely warm sentence acknowledging the strain—no lecturing; "
        "(2) Immediately give the lightest, clearest explanation or final-step foothold in roughly half the usual length to lower cognitive load; "
        "(3) For study plans, fit one or two tasks to the available time and the learner’s own notes. Avoid formula dumps, guessed exam priorities, or guarantees."
    )


def _extract_plain_history_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            str(part.get("text") or "").strip()
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        ]
        return " ".join(p for p in parts if p).strip()
    return ""


def _resolve_feynman_origin_question(
    *,
    raw_user_content: str,
    feynman_action: str,
    prior_stage: str,
    preloaded_lineage: Any = None,
    conversation_history: Any = None,
) -> str:
    """Recover the learner's prior original question when they click '直接讲'
    (`skip_direct`) or reply '请直接讲解。' right after a `feynman_invite` turn."""
    clean_current = (raw_user_content or "").strip()
    is_direct_followup = bool(
        feynman_action == "skip_direct"
        or (
            prior_stage == "feynman_invite"
            and bool(clean_current)
            and (
                (len(clean_current) <= 40 and _DIRECT_EXPLAIN_FOLLOWUP_RE.match(clean_current))
                or bool(_ANCHORED_DIRECT_EXPLAIN_PREFIX_RE.match(clean_current))
            )
        )
    )
    if not is_direct_followup:
        return ""
    for seq in (preloaded_lineage, conversation_history):
        if not isinstance(seq, list):
            continue
        for item in reversed(seq):
            if not isinstance(item, dict) or item.get("role") != "user":
                continue
            text = _extract_plain_history_text(item.get("content"))
            if not text or text == clean_current or len(text) < 3:
                continue
            if text.startswith("[Runtime context:") or text.startswith("[Knowledge Base Context]"):
                continue
            if len(text) <= 40 and _DIRECT_EXPLAIN_FOLLOWUP_RE.match(text):
                continue
            return text
    return ""


def _resolve_turn_pedagogy_and_guard_controls(
    *,
    effective_guidance_policy: str,
    is_mastery_cap: bool,
    mm_mode: str,
    turn_intent: str,
    has_prior_attempt: bool,
    effective_pedagogy: str,
    configured_pedagogy_mode: str,
    context_override_sig: Any,
    effective_profile: Any,
    topic_mastery_signal: Any,
    turn_lang: str,
    raw_user_content: str,
    cognitive_lens: Any,
    prior_overflow: bool,
    consecutive_pace_clicks: int,
    needs_tail_anchor: bool,
    explanation_move: Any,
    feynman_action: str,
    one_bite_action: str,
    one_bite_step_index_req: int,
    material_kind: str,
    is_page_lookup_stage1: bool,
    recent_pedagogy_metas: Any,
    resolved_reply_scope: str | None = None,
    conversation_history: Any = (),
) -> dict[str, Any]:
    """Resolve effective_pedagogy, InteractionPolicy, FSM stage, and guard eligibility."""
    from deeptutor.services.cognition.pedagogy_policy import (
        compile_interaction_policy,
        is_plain_talk_request,
        is_tired_farewell,
    )
    from deeptutor.services.practice.closed_loop_engine.pedagogy import (
        decide_feynman_one_bite_stage,
        has_user_submitted_solution,
    )

    strict_lock_problem_guard = _is_strict_lock_problem_guard(
        effective_guidance_policy=effective_guidance_policy,
        is_mastery_cap=is_mastery_cap,
        turn_intent=turn_intent,
        mm_mode=mm_mode,
    )
    affective_state = _resolve_turn_affective_state(
        raw_user_content,
        conversation_history=conversation_history,
        consecutive_pace_clicks=consecutive_pace_clicks,
    )
    has_user_solution = has_user_submitted_solution(raw_user_content)
    plain_talk_mode = is_plain_talk_request(raw_user_content)
    tired_farewell = is_tired_farewell(raw_user_content)

    resolved_pedagogy = effective_pedagogy
    resolved_ctx_sig = context_override_sig
    if not is_mastery_cap:
        if (
            effective_guidance_policy == "direct_walkthrough"
            and turn_intent != "stuck_hint"
            and mm_mode != "scratchpad_check"
            and resolved_pedagogy in ("try_first", "coach")
        ):
            resolved_pedagogy = "worked_example"
        elif strict_lock_problem_guard:
            resolved_pedagogy = (
                "scratchpad_check"
                if mm_mode == "scratchpad_check"
                else ("coach" if has_prior_attempt else "try_first")
            )
            if resolved_ctx_sig.explicit_pedagogy_mode == "direct":
                resolved_ctx_sig = resolved_ctx_sig.model_copy(
                    update={"explicit_pedagogy_mode": "coach"}
                )
        # v1.4.2 Affective & Dignity Gate + Turn-1 complete-solution verification + tired farewell:
        # penetrate worked_example / try_first / coach cleanly unless strict guardian lock holds.
        if not strict_lock_problem_guard and (
            affective_state != "none" or has_user_solution or tired_farewell
        ):
            resolved_pedagogy = "direct"
            if resolved_ctx_sig.explicit_pedagogy_mode != "direct":
                resolved_ctx_sig = resolved_ctx_sig.model_copy(
                    update={"explicit_pedagogy_mode": "direct"}
                )

    interaction_policy = compile_interaction_policy(
        profile=effective_profile,
        topic_mastery=topic_mastery_signal,
        context=resolved_ctx_sig,
        language=turn_lang,
        base_pedagogy=resolved_pedagogy,
        cognitive_lens=cognitive_lens,
        one_bite_overflow=prior_overflow,
        consecutive_pace_clicks=consecutive_pace_clicks,
        include_tail_anchor=needs_tail_anchor,
    )
    if strict_lock_problem_guard and (
        interaction_policy.effective_pedagogy == "direct"
        or not interaction_policy.enable_spoiler_gate
    ):
        interaction_policy = interaction_policy.model_copy(
            update={
                "effective_pedagogy": resolved_pedagogy,
                "enable_spoiler_gate": True,
            }
        )

    effective_feynman_action = (
        "skip_direct"
        if (explanation_move is not None and feynman_action == "auto")
        else feynman_action
    )
    fsm_decision = decide_feynman_one_bite_stage(
        user_text=raw_user_content,
        resolved_affective_state=affective_state,
        resolved_reply_scope=resolved_reply_scope,
        configured_mode=(
            "coach"
            if strict_lock_problem_guard and configured_pedagogy_mode == "direct"
            else configured_pedagogy_mode
        ),  # type: ignore[arg-type]
        resolved_style=interaction_policy.effective_pedagogy,
        intent=(
            "problem_solving"
            if strict_lock_problem_guard and turn_intent == "direct_escape"
            else turn_intent
        ),  # type: ignore[arg-type]
        feynman_first=effective_profile.pedagogy_rhythm.feynman_first,
        one_bite=effective_profile.pedagogy_rhythm.one_bite,
        feynman_action=effective_feynman_action,  # type: ignore[arg-type]
        one_bite_action=one_bite_action,  # type: ignore[arg-type]
        one_bite_step_index=one_bite_step_index_req,
        cognitive_lens=cognitive_lens,
        cognitive_band=interaction_policy.effective_band,
        material_kind=material_kind,  # type: ignore[arg-type]
        is_page_lookup=False if strict_lock_problem_guard else is_page_lookup_stage1,
        recent_assistant_metas=recent_pedagogy_metas,
    )
    if strict_lock_problem_guard and fsm_decision.stage == "direct":
        fsm_decision = fsm_decision.model_copy(update={"stage": resolved_pedagogy})
    elif fsm_decision.stage == "feynman_invite":
        from deeptutor.services.cognition.microcard_gating import (
            has_explicit_quick_check_request,
        )

        if has_explicit_quick_check_request(raw_user_content):
            fsm_decision = fsm_decision.model_copy(
                update={
                    "stage": "direct",
                    "feynman_skippable": False,
                    "feynman_skipped": False,
                    "suppress_micro_check_bar": False,
                    "skip_answer_review": False,
                    "gate_reason": "explicit_quick_check_request",
                }
            )

    effective_pedagogy_for_guard = (
        "direct"
        if fsm_decision.stage in ("feynman_invite", "direct")
        else interaction_policy.effective_pedagogy
    )
    if strict_lock_problem_guard:
        effective_pedagogy_for_guard = resolved_pedagogy

    should_run_reference, is_problem_turn = _compute_problem_guard_eligibility(
        effective_guidance_policy=effective_guidance_policy,
        is_mastery_cap=is_mastery_cap,
        turn_intent=turn_intent,
        mm_mode=mm_mode,
        fsm_stage=fsm_decision.stage,
        enable_spoiler_gate=interaction_policy.enable_spoiler_gate,
        effective_pedagogy_for_guard=effective_pedagogy_for_guard,
    )
    return {
        "strict_lock_problem_guard": strict_lock_problem_guard,
        "effective_pedagogy": resolved_pedagogy,
        "context_override_sig": resolved_ctx_sig,
        "interaction_policy": interaction_policy,
        "fsm_decision": fsm_decision,
        "effective_pedagogy_for_guard": effective_pedagogy_for_guard,
        "should_run_reference": should_run_reference,
        "is_problem_turn": is_problem_turn,
        "affective_state": affective_state,
        "plain_talk_mode": plain_talk_mode,
        "has_user_solution": has_user_solution,
        "tired_farewell": tired_farewell,
    }


def _validated_turn_source_reference(
    payload: dict[str, Any], capability: str
) -> dict[str, Any] | None:
    """Resolve a single request-page anchor in the current authorized workspace."""
    if (
        capability not in {"chat", "immersive_reading", "deep_question"}
        or _workspace_mode(payload.get("workspace_mode"), capability=capability)
        != WORKSPACE_MODE_READING
    ):
        return None
    if any(
        payload.get(key)
        for key in (
            "attachments",
            "followup_question_context",
            "selection_tutor_context",
            "mastery_path_id",
        )
    ):
        return None
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading import ReadingStore
    from deeptutor.reading.models import ReadingError
    from deeptutor.services.session.notebook_source import reading_source

    material_id = _reading_material_id(payload.get("reading_material_id"))
    snapshot = {
        "readingMaterialId": material_id,
        "readingMaterialRevision": payload.get("reading_material_revision"),
        "readingViewport": payload.get("reading_viewport"),
        "readingReferences": payload.get("reading_references"),
        "config": payload.get("config"),
        **{
            target: payload.get(source)
            for source, target in (
                ("knowledge_bases", "knowledgeBases"),
                ("book_references", "bookReferences"),
                ("question_notebook_references", "questionNotebookReferences"),
                ("notebook_references", "notebookReferences"),
                ("history_references", "historyReferences"),
                ("partner_group_references", "partnerGroupReferences"),
            )
        },
    }
    anchor = reading_source(snapshot)
    if anchor is None or anchor[0] != material_id:
        return None
    assert_learning_material(material_id)
    try:
        manifest = ReadingStore().manifest(material_id)
    except (ReadingError, OSError):
        return None
    _, locator, declared_revision = anchor
    if locator > manifest.unit_count or (
        declared_revision is not None and declared_revision != manifest.revision
    ):
        return None
    return {"material_id": manifest.material_id, "locator": locator, "revision": manifest.revision}


class TurnExecutor:
    if TYPE_CHECKING:
        store: SessionStoreProtocol
        coordinator: RuntimeCoordinator | None
        turn_engine: Any
        _lock: asyncio.Lock
        _executions: dict[str, _TurnExecution]
        _reply_queues: dict[str, asyncio.Queue[dict[str, Any] | None]]
        _inboxes: dict[str, TurnInbox]

        def _create_context_builder(self, *, tutoring: bool = False) -> Any: ...

        async def _publish_live_event(
            self,
            execution: _TurnExecution,
            event: StreamEvent,
        ) -> dict[str, Any]: ...

        async def _grade_submitted_card_answer(
            self,
            execution: _TurnExecution,
            *,
            path_id: str,
            answer: dict[str, Any],
        ) -> dict[str, Any] | None: ...

        async def _skip_card_question(
            self,
            execution: _TurnExecution,
            *,
            path_id: str,
            skip: dict[str, Any],
        ) -> dict[str, Any] | None: ...

        async def _publish_mastery_path_change(
            self,
            execution: _TurnExecution,
            *,
            capability_name: str,
            started_on: str,
            ended_on: str,
            mastery_mode: bool = False,
        ) -> None: ...

        async def _publish_mastery_mode_change(
            self,
            execution: _TurnExecution,
            *,
            started_in: str,
            ended_in: str,
        ) -> None: ...

        async def _flush_buffered_events(self, execution: _TurnExecution) -> None: ...

        async def _transition_execution(
            self,
            execution: _TurnExecution,
            status: str,
            error: str = "",
            *,
            failure_code: str = "",
            retryable: bool = False,
        ) -> bool: ...

        async def _maybe_generate_session_title(
            self,
            *,
            execution: _TurnExecution,
            session_id: str,
            ui_language: str,
            allow_llm: bool = True,
        ) -> None: ...

    @workspace_writer
    async def _run_turn(self, execution: _TurnExecution) -> None:
        _turn_started_at = time.perf_counter()
        payload = execution.payload
        turn_lang = str(payload.get("language") or "en")
        session_id = execution.session_id
        capability_name = execution.capability
        workspace_mode = _workspace_mode(payload.get("workspace_mode"), capability=capability_name)
        mastery_lease_managed = bool(payload.get("mastery_path_lease_managed"))
        turn_id = execution.turn_id
        attachments = []
        attachment_records = []
        assistant_events: list[dict[str, Any]] = []
        assistant_content = ""
        provider_response_state: dict[str, Any] | None = None
        context: UnifiedContext | None = None
        # Streaming chunks stay provisional until the model finishes the round.
        content_segments: list[tuple[str | None, str]] = []

        def _persisted_answer() -> str:
            # clean_thinking_tags is a second line of defence: providers that
            # inline <think> in the content channel are split at streaming
            # time by the agent loop, but anything that slips through must
            # never be persisted as the user-facing answer.
            return _assemble_persisted_answer(content_segments)

        def _visible_prefix() -> str:
            # A failed stream may leave unexposed text in the spoiler or
            # pacing buffer. Only retain answer chunks already published.
            accepted = {call_id for call_id, _ in content_segments}
            published = []
            visible = []
            for event in assistant_events:
                if event.get("type") != StreamEventType.CONTENT.value:
                    continue
                text = str(event.get("content") or "")
                visible.append(text)
                call_id = (event.get("metadata") or {}).get("call_id")
                if (str(call_id) if call_id else None) in accepted:
                    published.append((None, text))
            settled = _persisted_answer()
            if settled and "".join(visible).endswith(settled):
                return settled
            return _assemble_persisted_answer(published)

        # Files the model generated this turn (exec artifacts),
        # persisted as assistant-message attachments so the UI shows openable
        # cards. Deduped by URL across the turn's SOURCES events.
        generated_attachments: list[dict[str, Any]] = []
        seen_artifact_urls: set[str] = set()
        stream_done_sent = False
        assistant_message_id: int | str | None = None
        assistant_parent: int | str | None = None
        assistant_commit_started = False

        async def _commit_assistant(content: str, metadata: dict[str, Any] | None):
            nonlocal assistant_commit_started
            assistant_commit_started = True
            kwargs = dict(
                session_id=session_id,
                content=content,
                capability=capability_name,
                attachments=generated_attachments or None,
                metadata=metadata,
                parent_message_id=assistant_parent,
            )
            commit = getattr(self.store, "commit_turn_assistant", None)
            if callable(commit):
                lease = execution.lease
                return await commit(
                    turn_id,
                    owner_id=lease.owner_id if lease else "",
                    fencing_token=lease.fencing_token if lease else 0,
                    **kwargs,
                )
            message_id = await self.store.add_message(role="assistant", events=[], **kwargs)
            await self.store.link_turn_message(turn_id, message_id)
            return message_id

        reference_task: asyncio.Task[dict[str, Any]] | None = None
        defer_local_reference = False
        reference_handed_off = False
        llm_scope_token: Token[LLMConfig | None] | None = None
        reset_active_llm_selection: Callable[[Token[LLMConfig | None] | None], None] | None = None
        # One queue per turn for ``ask_user`` style pause-resume.
        # Created here (BEFORE the orchestrator runs) so the pipeline can
        # await on the awaitable we publish into ``context.metadata``.
        # Cleaned up unconditionally in the outer ``finally``.
        reply_queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self._reply_queues[turn_id] = reply_queue
        inbox = TurnInbox()
        self._inboxes[turn_id] = inbox

        async def _wait_for_user_reply(
            on_ready: Callable[[], Awaitable[None]] | None = None,
        ) -> dict[str, Any] | None:
            # Mark awaiting synchronously before the first await so a reply
            # triggered by WAIT_FOR_INPUT or waiting_input cannot race ahead
            # of the flag and get misclassified as a dead waiter.
            execution.awaiting_user_reply = True
            entered_waiting = False
            try:
                # Publish the pause so a turn that wants the same mastery path can
                # tell "busy generating" apart from "parked, learner walked away".
                entered_waiting = await self.store.transition_turn(
                    execution.turn_id,
                    "waiting_input",
                    expected_status="running",
                    fencing_token=(
                        execution.lease.fencing_token if execution.lease is not None else None
                    ),
                )
                if not entered_waiting:
                    execution.lease_lost = self.coordinator is not None
                    raise asyncio.CancelledError
                if on_ready is not None:
                    await on_ready()
                return await reply_queue.get()
            finally:
                execution.awaiting_user_reply = False
                if entered_waiting:
                    # Restore the active execution state before the loop resumes or
                    # the outer cancellation handler performs its terminal CAS.
                    # A stale fencing token is rejected by the repository.
                    with contextlib.suppress(Exception):
                        await asyncio.shield(
                            self.store.transition_turn(
                                execution.turn_id,
                                "running",
                                expected_status="waiting_input",
                                fencing_token=(
                                    execution.lease.fencing_token
                                    if execution.lease is not None
                                    else None
                                ),
                            )
                        )

        _wait_for_user_reply._supports_on_ready = True  # type: ignore[attr-defined]

        # What this conversation narrowed its reach to. Entered before the turn
        # body so prompt building, the deferred tool view and ``read_skill``
        # all resolve against the same selection; ContextVars are task-local,
        # so a concurrent turn in another conversation is unaffected.
        # #1920/#1926: context condensation and pre-capability grading are
        # part of this turn too; the orchestrator inherits this collector.
        from deeptutor.services.llm.metrics import TurnUsage, current_usage
        from deeptutor.services.workspace.resources import turn_resource_selection

        usage_token = current_usage.set(
            TurnUsage(session_id=session_id, turn_id=turn_id, source=capability_name)
        )
        resource_scope = contextlib.ExitStack()
        resource_scope.enter_context(
            turn_resource_selection(
                skills=list(payload.get("skills") or []),
                mcp=list(payload.get("mcp") or []),
            )
        )
        try:
            if execution.shutdown_requested or execution.cancel_requested or execution.lease_lost:
                # A stop immediately after admission must enter this handler
                # before dispatch, even when the request has no user row yet.
                await asyncio.sleep(0)
                raise asyncio.CancelledError
            from deeptutor.core.response_languages import reply_language_scope
            from deeptutor.services.llm.attribution import call_attribution_scope

            resource_scope.enter_context(reply_language_scope(turn_lang))
            resource_scope.enter_context(
                call_attribution_scope(
                    operation_id=turn_id,
                    task_kind=capability_name,
                    prompt_version=_turn_prompt_version(
                        capability_name, reading=workspace_mode == WORKSPACE_MODE_READING
                    ),
                    source_reference=None,
                )
            )
            # A queued turn may start after a learner's material grant changes.
            # Recheck before prompt construction and reading-tool execution.
            material_id = _reading_material_id(payload.get("reading_material_id"))
            if material_id:
                from deeptutor.multi_user.learning_access import assert_learning_material

                assert_learning_material(material_id)
            source_reference = (
                await asyncio.to_thread(_validated_turn_source_reference, payload, capability_name)
                if workspace_mode == WORKSPACE_MODE_READING
                else None
            )
            resource_scope.enter_context(call_attribution_scope(source_reference=source_reference))
            from deeptutor.agents.notebook import NotebookAnalysisAgent
            from deeptutor.core.context import Attachment, TurnRuntimeContext, UnifiedContext
            from deeptutor.core.source_context import SourceContext
            from deeptutor.modules.catalog import require_module
            from deeptutor.services.learning_journal import get_learning_journal_store
            from deeptutor.services.model_selection.runtime import (
                activate_llm_selection,
            )
            from deeptutor.services.model_selection.runtime import (
                reset_llm_selection as reset_active_llm_selection,
            )
            from deeptutor.services.workspace import get_content_workspace_service

            request_config = dict(payload.get("config", {}) or {})
            strict_answer_review = bool(payload.get("strict_answer_review"))
            data_saver_mode = bool(payload.get("data_saver_mode"))
            followup_question_context = _extract_followup_question_context(
                {"followup_question_context": payload.get("followup_question_context")}
            )
            # An exercise can change on every turn of the same conversation.
            # Never persist a card as the system prompt for the whole session.
            step_question = None
            if (
                workspace_mode == WORKSPACE_MODE_MASTERY
                and capability_name == "mastery_path"
                and (followup_question_context or {}).get("question_type") == "step_scaffold"
            ):
                step_question, followup_question_context = followup_question_context, None
            raw_side_chat_context = _extract_side_chat_context(
                {"selection_tutor_context": payload.get("selection_tutor_context")}
            )
            persist_user_message = bool(payload.get("persist_user_message", True))
            is_regenerate = bool(payload.get("regenerate", False))
            raw_user_content = str(payload.get("content", "") or "")
            # Edit-branching tip: when the FE includes ``parent_message_id``
            # (even as ``null``), the new user message attaches at that
            # exact parent — creating a sibling of any existing children
            # and forcing LLM context to come from that parent's ancestor
            # chain only. When the key is absent (legacy callers), the
            # store auto-appends to the latest message in the session.
            branch_parent_explicit = "parent_message_id" in payload
            branch_parent_raw = payload.get("parent_message_id")
            branch_parent_id: int | None
            if branch_parent_explicit:
                try:
                    branch_parent_id = (
                        int(branch_parent_raw) if branch_parent_raw is not None else None
                    )
                except (TypeError, ValueError):
                    branch_parent_id = None
                    branch_parent_explicit = False
            else:
                branch_parent_id = None
            notebook_references = payload.get("notebook_references", []) or []
            history_references = payload.get("history_references", []) or []
            partner_group_references = _partner_group_references(
                payload.get("partner_group_references")
            )
            question_notebook_references = payload.get("question_notebook_references", []) or []
            book_context_result = SourceContext()
            if notebook_references:
                require_module("notebook")
                from deeptutor.services.notebook import get_notebook_manager

            book_references = book_context_result.references
            reading_references = _reading_references(payload.get("reading_references"))
            memory_references = _extract_memory_references(payload)
            notebook_context = ""
            history_context = ""
            question_bank_context = ""
            book_context = book_context_result.text
            is_chat_capability = (capability_name or "") in {"", "chat"}
            active_mat_id = str(material_id or "")
            requested_persona = str(payload.get("persona") or "").strip()
            _tm_mastery_pid = _mastery_path_id(payload.get("mastery_path_id"))

            llm_config, llm_scope_token = activate_llm_selection(payload.get("llm_selection"))
            # Selection captured the enclosing attribution token; unwind it
            # before those scopes so a finished turn cannot be resurrected.
            resource_scope.callback(reset_active_llm_selection, llm_scope_token)

            async def _persist_user_row_early() -> int | str | None:
                if not persist_user_message:
                    return None
                parent_kwargs: dict[str, Any] = (
                    {"parent_message_id": branch_parent_id} if branch_parent_explicit else {}
                )
                return await self.store.add_message(
                    session_id=session_id,
                    role="user",
                    content=raw_user_content,
                    capability=capability_name,
                    attachments=None,
                    metadata={
                        **_request_snapshot_metadata(
                            payload=payload,
                            content=raw_user_content,
                            capability=capability_name,
                            config=request_config,
                            attachments=None,
                            notebook_references=notebook_references,
                            history_references=history_references,
                            partner_group_references=partner_group_references,
                            question_notebook_references=question_notebook_references,
                            book_references=book_references,
                            reading_references=reading_references,
                            persona=None,
                            memory_references=memory_references,
                            llm_selection=payload.get("llm_selection"),
                        ),
                        "turn_id": turn_id,
                    },
                    **parent_kwargs,
                )

            if (
                followup_question_context
                and str(followup_question_context.get("atlas_kc_id") or "").strip()
            ):
                from deeptutor.services.cognition.microcard_gating import (
                    has_explicit_quick_check_request,
                )

                from .fast_path import is_fast_path_eligible, try_entry3_offline_fast_path

                _early_ped_raw = (
                    dict(payload.get("pedagogy_turn") or {})
                    if isinstance(payload.get("pedagogy_turn"), dict)
                    else {}
                )
                _early_lens = _early_ped_raw.get("cognitive_lens")
                _early_kbs = [
                    str(kb)
                    for kb in (payload.get("knowledge_bases") or [])
                    if str(kb)
                    and str(kb)
                    != str((payload.get("_inherited_knowledge_base") or {}).get("name") or "")
                ]
                if not has_explicit_quick_check_request(raw_user_content) and is_fast_path_eligible(
                    capability_name=capability_name,
                    workspace_mode=workspace_mode,
                    strict_answer_review=strict_answer_review,
                    visualize=bool(request_config.get("visualize") or payload.get("visualize")),
                    is_regenerate=is_regenerate,
                    is_vague_study_goal=False,
                    attachments=payload.get("attachments") or [],
                    attachment_records=[],
                    document_texts=[],
                    prior_images=[],
                    notebook_references=notebook_references,
                    history_references=history_references,
                    book_references=payload.get("book_references") or book_references,
                    partner_group_references=partner_group_references,
                    question_notebook_references=question_notebook_references,
                    explicit_kbs=_early_kbs,
                    cognitive_lens=_early_lens,
                    followup_question_context=followup_question_context,
                    side_chat_context=raw_side_chat_context,
                    reading_material_id=str(material_id or ""),
                    reading_viewport=_normalize_reading_viewport(payload.get("reading_viewport")),
                    viewport_has_render=False,
                    user_query=raw_user_content,
                ):
                    if await try_entry3_offline_fast_path(
                        store=self.store,
                        execution=execution,
                        session_id=session_id,
                        turn_id=turn_id,
                        capability_name=capability_name,
                        language=turn_lang,
                        raw_user_content=raw_user_content,
                        llm_config=llm_config,
                        persist_user_fn=_persist_user_row_early,
                        branch_parent_explicit=branch_parent_explicit,
                        branch_parent_id=branch_parent_id,
                        publish_event=self._publish_live_event,
                        flush_events=self._flush_buffered_events,
                        transition_execution=lambda ex, st, err="": self._transition_execution(
                            ex, st, err
                        ),
                        turn_started_at=_turn_started_at,
                        followup_question_context=followup_question_context,
                    ):
                        stream_done_sent = True
                        try:
                            current_usage.reset(usage_token)
                            usage_token = None
                            await self._maybe_generate_session_title(
                                execution=execution,
                                session_id=session_id,
                                ui_language=turn_lang,
                            )
                        except Exception:
                            logger.warning(
                                "Session title generation failed for Entry 3 turn %s",
                                turn_id,
                                exc_info=True,
                            )
                        await self._flush_buffered_events(execution)
                        return

            from deeptutor.modules.catalog import module_enabled
            from deeptutor.multi_user.context import get_current_user
            from deeptutor.services.cognition.pedagogy_policy import (
                ContextOverrideSignal,
                compile_interaction_policy,
                compile_tail_anchor_compact,
            )
            from deeptutor.services.cognition.topic_mastery import estimate_topic_mastery
            from deeptutor.services.memory import get_memory_store
            from deeptutor.services.persona import (
                get_persona_service,
                load_visible_for_context,
            )
            from deeptutor.services.practice.closed_loop_engine import (
                build_pedagogy_prompt_block,
                classify_learning_intent,
                get_pedagogy_mode,
                resolve_effective_pedagogy_mode,
            )
            from deeptutor.services.settings.cognitive_profile import (
                EffectiveLearningProfile,
                resolve_effective_learning_profile,
            )
            from deeptutor.services.skill.runtime import skill_manifest

            current_user = get_current_user()
            _profile_workspace_id = str(
                payload.get("_content_workspace_id") or payload.get("workspace_id") or "default"
            )

            # ------------------------------------------------------------------
            # Stage P0: Race-free parallel prep (independent DB/IO/attachments).
            # Iron Rule: ALL attachment_store.put() calls finish inside P0,
            # strictly BEFORE Stage P2's store.add_message(user_message).
            # ------------------------------------------------------------------
            async def _p0_side_and_followup() -> dict[str, Any] | None:
                resolved_side = raw_side_chat_context
                if resolved_side:
                    resolved_side = await _resolve_side_chat_context(self.store, resolved_side)
                if followup_question_context:
                    existing_messages = await self.store.get_messages_for_context(
                        session_id, leaf_message_id=branch_parent_id
                    )
                    if not existing_messages:
                        await self.store.add_message(
                            session_id=session_id,
                            role="system",
                            content=_format_followup_question_context(
                                followup_question_context,
                                language=turn_lang,
                            ),
                            capability=capability_name or "chat",
                        )
                return resolved_side

            async def _p0_attachments() -> tuple[
                list[dict[str, Any]],
                set[str],
                list[dict[str, Any]],
                list[str],
                bool,
                bool,
                list[Attachment],
                list[dict[str, Any]],
            ]:
                import base64 as _b64
                import uuid as _uuid

                from deeptutor.services.session.attachment_parsing import (
                    parse_chat_pdf_attachments,
                )
                from deeptutor.services.storage import get_attachment_store
                from deeptutor.utils.document_extractor import (
                    extract_documents_from_records,
                    is_document_extension,
                )

                local_records: list[dict[str, Any]] = []
                for item in payload.get("attachments", []):
                    local_records.append(
                        {
                            "type": item.get("type", "file"),
                            "url": item.get("url", ""),
                            "base64": item.get("base64", ""),
                            "filename": item.get("filename", ""),
                            "mime_type": item.get("mime_type", ""),
                            "id": item.get("id", "") or _uuid.uuid4().hex[:12],
                        }
                    )
                local_submitted_ids = {record["id"] for record in local_records}

                attachment_store = get_attachment_store()
                materialize_session = getattr(attachment_store, "materialize_session", None)
                if callable(materialize_session):
                    try:
                        await materialize_session(session_id)
                    except OSError as exc:
                        logger.warning(
                            "could not move previous attachments into workspace: %s", exc
                        )
                for record in local_records:
                    if record.get("url"):
                        continue
                    b64 = record.get("base64") or ""
                    if not b64:
                        continue
                    try:
                        raw_bytes = _b64.b64decode(b64, validate=False)
                    except Exception as exc:
                        logger.warning(
                            "skipping attachment upload for %r: invalid base64 (%s)",
                            record.get("filename"),
                            exc,
                        )
                        continue
                    try:
                        record["url"] = await attachment_store.put(
                            session_id=session_id,
                            attachment_id=record["id"],
                            filename=record.get("filename", "") or "file",
                            data=raw_bytes,
                            mime_type=record.get("mime_type", "") or "",
                        )
                    except Exception as exc:
                        logger.warning(
                            "attachment store rejected %r: %s",
                            record.get("filename"),
                            exc,
                        )

                local_quotes = read_quotes(local_records)
                quote_records = [r for r in local_records if is_quote(r)]
                non_quote_records = [r for r in local_records if not is_quote(r)]
                # Regenerated turns carry a file reference; extracted text
                # never belongs on the client wire. Resolve it from the same
                # stored user turn, never from a URL or a later submission.
                saved_documents = ()
                if is_regenerate and any(
                    not r.get("base64") and is_document_extension(r["filename"])
                    for r in non_quote_records
                ):
                    previous = await self.store.get_last_message(session_id, role="user")
                    if previous and previous["id"] == payload.get("regenerated_from_message_id"):
                        saved_documents = previous.get("attachments") or ()
                local_doc_texts, extracted_records = await asyncio.to_thread(
                    extract_documents_from_records,
                    non_quote_records,
                    saved_documents=saved_documents,
                )
                local_records = quote_records + extracted_records

                pdf_records = [
                    record
                    for record in local_records
                    if str(record.get("filename") or "").lower().endswith(".pdf")
                ]
                pdf_names = {
                    str(record.get("id") or ""): str(record.get("filename") or "PDF attachment")
                    for record in pdf_records
                }
                loop = asyncio.get_running_loop()

                def _attachment_progress(attachment_id: str, phase: str, message: str) -> None:
                    loop.call_soon_threadsafe(
                        lambda: asyncio.create_task(
                            self._publish_live_event(
                                execution,
                                StreamEvent(
                                    type=StreamEventType.PROGRESS,
                                    source="attachment_parsing",
                                    stage=phase,
                                    content=message,
                                    metadata={
                                        "attachment_id": attachment_id,
                                        "filename": pdf_names.get(attachment_id, "PDF attachment"),
                                        "phase": phase,
                                    },
                                ),
                            )
                        )
                    )

                for record in pdf_records:
                    _attachment_progress(
                        str(record.get("id") or ""),
                        "received",
                        "PDF uploaded to DeepTutor",
                    )

                local_records, local_doc_texts = await parse_chat_pdf_attachments(
                    local_records,
                    attachment_store=attachment_store,
                    session_id=session_id,
                    document_texts=local_doc_texts,
                    on_progress=_attachment_progress,
                )

                local_has_user_attachments = bool(local_records)
                local_viewport_has_render = False
                if (
                    workspace_mode == "immersive_reading"
                    and payload.get("_reading_breakdown") != "selection"
                ):
                    vp_parsed = _normalize_reading_viewport(payload.get("reading_viewport"))
                    include_page_render = (
                        _should_render_viewport_page(
                            material_id,
                            vp_parsed,
                            raw_user_content,
                        )
                        if material_id
                        else False
                    )
                    if getattr(
                        _reading_viewport_image_attachments, "_is_default_viewport_loader", False
                    ):
                        vp_records = await asyncio.to_thread(
                            _reading_viewport_image_attachments,
                            material_id,
                            vp_parsed,
                            include_page_render=include_page_render,
                        )
                    else:
                        vp_records = await asyncio.to_thread(
                            _reading_viewport_image_attachments,
                            material_id,
                            vp_parsed,
                        )
                    for vp_rec in vp_records:
                        if isinstance(vp_rec, dict):
                            vp_rec.setdefault("ephemeral_viewport", True)
                            if vp_rec.get("kind") == "page_render" or str(
                                vp_rec.get("id") or ""
                            ).startswith("rv-"):
                                local_viewport_has_render = True
                    local_records.extend(vp_records)

                for record in local_records:
                    if record.get("url") or not record.get("base64"):
                        continue
                    try:
                        raw_bytes = _b64.b64decode(record["base64"], validate=False)
                    except Exception as exc:
                        logger.warning(
                            "skipping embedded-image upload for %r: invalid base64 (%s)",
                            record.get("filename"),
                            exc,
                        )
                        continue
                    try:
                        record["url"] = await attachment_store.put(
                            session_id=session_id,
                            attachment_id=record.get("id") or _uuid.uuid4().hex[:12],
                            filename=record.get("filename", "") or "image",
                            data=raw_bytes,
                            mime_type=record.get("mime_type", "") or "",
                        )
                    except Exception as exc:
                        logger.warning(
                            "attachment store rejected embedded image %r: %s",
                            record.get("filename"),
                            exc,
                        )

                local_attachments = [
                    Attachment(
                        type=r.get("type", "file"),
                        url=r.get("url", ""),
                        base64=r.get("base64", ""),
                        filename=r.get("filename", ""),
                        mime_type=r.get("mime_type", ""),
                        id=r.get("id", ""),
                        extracted_text=r.get("extracted_text", ""),
                    )
                    for r in local_records
                ]
                local_persisted = [
                    {
                        **{k: v for k, v in r.items() if k != "base64"},
                        "base64": "",
                    }
                    for r in local_records
                ]
                return (
                    local_records,
                    local_submitted_ids,
                    local_quotes,
                    local_doc_texts,
                    local_has_user_attachments,
                    local_viewport_has_render,
                    local_attachments,
                    local_persisted,
                )

            async def _p0_session_messages() -> list[dict[str, Any]] | None:
                get_msgs = getattr(self.store, "get_messages", None)
                if not callable(get_msgs):
                    return None
                try:
                    rows = await get_msgs(session_id)
                except (AttributeError, NotImplementedError):
                    return None
                return rows if isinstance(rows, list) else None

            def _p0_manifest_sync() -> tuple[str, str, str]:
                mat_kind = "general"
                openreview_summary = ""
                stance_summary = ""
                is_steelman_req = (
                    isinstance(payload.get("pedagogy_turn"), dict)
                    and payload["pedagogy_turn"].get("cognitive_lens") == "steelman"
                )
                if active_mat_id:
                    with contextlib.suppress(Exception):
                        from deeptutor.reading import ReadingStore

                        rstore = ReadingStore()
                        manifest = rstore.manifest(active_mat_id)
                        if getattr(manifest, "material_kind", None) in ("general", "paper"):
                            mat_kind = str(manifest.material_kind)
                        paper_meta = getattr(manifest, "paper_meta", None)
                        if isinstance(paper_meta, dict) and isinstance(
                            paper_meta.get("openreview"), dict
                        ):
                            or_data = paper_meta["openreview"]
                            or_snippets: list[str] = []
                            for rev in (or_data.get("reviews") or [])[:2]:
                                if not isinstance(rev, dict):
                                    continue
                                wk = str(
                                    rev.get("weaknesses") or rev.get("questions") or ""
                                ).strip()
                                if wk:
                                    or_snippets.append(wk[:220])
                            openreview_summary = " | ".join(or_snippets)
                return mat_kind, openreview_summary, stance_summary

            def _p0_profile_sync() -> tuple[str | None, EffectiveLearningProfile, str]:
                locked_band: str | None = None
                if not current_user.is_admin:
                    from deeptutor.multi_user.identity import get_user_by_id

                    account = get_user_by_id(current_user.id)
                    if account and str(account[1].get("preset") or "standard") == "learner":
                        lp_raw = account[1].get("learner_profile")
                        if isinstance(lp_raw, dict):
                            glock = lp_raw.get("guardian_band_lock")
                            if glock in ("foundational", "undergrad_exam", "research_pro"):
                                locked_band = glock
                try:
                    profile = resolve_effective_learning_profile(
                        user_id=current_user.id,
                        workspace_id=_profile_workspace_id,
                    )
                except Exception:  # noqa: BLE001
                    profile = EffectiveLearningProfile()
                return locked_band, profile, get_pedagogy_mode()

            async def _p0_recent_pedagogy() -> list[dict[str, Any]]:
                getter = getattr(self.store, "get_recent_branch_assistant_pedagogy_meta", None)
                if not callable(getter):
                    return []
                with contextlib.suppress(Exception):
                    rows = await getter(session_id, leaf_message_id=branch_parent_id, limit=6)
                    return list(rows or [])
                return []

            async def _p0_session_prefs() -> dict[str, Any]:
                with contextlib.suppress(Exception):
                    sess_row = await self.store.get_session(session_id)
                    if isinstance(sess_row, dict) and isinstance(sess_row.get("preferences"), dict):
                        return dict(sess_row["preferences"])
                return {}

            async def _p0_memory() -> str:
                if raw_side_chat_context:
                    return ""
                if memory_references:
                    require_module("memory")
                if not module_enabled("memory"):
                    return ""

                def _read_mem_sync() -> str:
                    try:
                        mission = get_learning_journal_store().stable_mission_text()
                    except (OSError, ValueError):
                        logger.exception("Unable to read the learning journal; preserving its file")
                        mission = ""
                    if memory_references or mission:
                        return get_memory_store().read_l3_concat(memory_references, mission=mission)
                    return ""

                return await asyncio.to_thread(_read_mem_sync)

            def _p0_persona_and_skills_sync() -> tuple[str, str, str]:
                p_ctx = (
                    load_visible_for_context(
                        requested_persona,
                        workspace=get_persona_service(),
                    )
                    if requested_persona
                    else ""
                )
                a_persona = requested_persona if p_ctx else ""
                return p_ctx, a_persona, skill_manifest()

            async def _p0_mastery() -> tuple[
                dict[str, Any] | None,
                dict[str, Any] | None,
                dict[str, Any] | None,
                str,
                str,
                tuple[str, ...],
            ]:
                card_grade: dict[str, Any] | None = None
                card_rejection: dict[str, Any] | None = None
                card_skip: dict[str, Any] | None = None
                if workspace_mode == WORKSPACE_MODE_MASTERY:
                    card_grade = await self._grade_submitted_card_answer(
                        execution,
                        path_id=_tm_mastery_pid,
                        answer=payload.get("mastery_answer") or {},
                    )
                    if card_grade and card_grade.get("reason") == "stale_card":
                        card_rejection = card_grade
                        card_grade = None
                    card_skip = await self._skip_card_question(
                        execution,
                        path_id=_tm_mastery_pid,
                        skip=payload.get("mastery_skip") or {},
                    )
                tm_prior = ""
                tm_kc = ""
                tm_prereqs: tuple[str, ...] = ()
                if _tm_mastery_pid:
                    with contextlib.suppress(Exception):
                        from deeptutor.learning.policy import (
                            next_objective,
                            resolve_active_objective,
                        )
                        from deeptutor.learning.storage import LearningStore

                        def _load_mastery_tm_hints(
                            path_id: str,
                        ) -> tuple[str, str, tuple[str, ...]]:
                            prog = LearningStore().load(path_id)
                            if prog is None:
                                return "", "", ()
                            prior_txt = str(
                                getattr(prog.learner_profile, "prior_knowledge", "") or ""
                            )
                            step = next_objective(prog)
                            if not step.knowledge_point_id:
                                return prior_txt, "", ()
                            active_kp, _, _ = resolve_active_objective(
                                prog, step.knowledge_point_id
                            )
                            if active_kp is not None:
                                kc = str(getattr(active_kp, "atlas_kc_id", "") or "")
                                prereqs = tuple(
                                    str(x)
                                    for x in (
                                        getattr(active_kp, "atlas_prerequisite_ids", ()) or ()
                                    )
                                    if x
                                )
                                return prior_txt, kc, prereqs
                            if step.knowledge_point_id.startswith("detour:"):
                                parts = step.knowledge_point_id.split(":", 2)
                                kc = parts[2] if len(parts) == 3 else ""
                                return prior_txt, kc, ()
                            return prior_txt, "", ()

                        tm_prior, tm_kc, tm_prereqs = await asyncio.to_thread(
                            _load_mastery_tm_hints, _tm_mastery_pid
                        )
                return card_grade, card_rejection, card_skip, tm_prior, tm_kc, tm_prereqs

            (
                side_chat_context,
                (
                    attachment_records,
                    submitted_attachment_ids,
                    quotes,
                    document_texts,
                    has_user_attachments,
                    _viewport_has_render,
                    attachments,
                    persisted_attachment_records,
                ),
                _session_messages,
                (material_kind, paper_openreview_summary, paper_stance_summary),
                (guardian_locked_band, effective_profile, configured_pedagogy_mode),
                recent_pedagogy_metas,
                sess_prefs,
                memory_context,
                (persona_context, active_persona, skills_manifest),
                (
                    mastery_card_grade,
                    mastery_card_rejection,
                    mastery_card_skip,
                    _tm_prior_knowledge,
                    _tm_atlas_kc_id,
                    _tm_atlas_prereq_ids,
                ),
            ) = await asyncio.gather(
                _p0_side_and_followup(),
                _p0_attachments(),
                _p0_session_messages(),
                asyncio.to_thread(_p0_manifest_sync),
                asyncio.to_thread(_p0_profile_sync),
                _p0_recent_pedagogy(),
                _p0_session_prefs(),
                _p0_memory(),
                asyncio.to_thread(_p0_persona_and_skills_sync),
                _p0_mastery(),
            )
            from deeptutor.services.settings.interface_settings import (
                resolve_effective_guidance_mode,
            )

            effective_guidance_policy = await asyncio.to_thread(
                resolve_effective_guidance_mode,
                "practice" if workspace_mode == WORKSPACE_MODE_MASTERY else "chat",
                payload.get("guidance_policy"),
            )
            learning_journal_context = ""

            sidebar_system_context = ""
            if side_chat_context:
                sidebar_system_context = _format_side_chat_context(
                    side_chat_context,
                    language=turn_lang,
                )
            scope_payload = payload.get("search_scope") or request_config.get("search_scope")
            scope_hint = _format_search_scope(scope_payload)
            if scope_hint:
                sidebar_system_context = (
                    sidebar_system_context + "\n\n" + scope_hint
                    if sidebar_system_context
                    else scope_hint
                )
            precedence_hint = _format_reading_reference_precedence(reading_references)
            if precedence_hint:
                sidebar_system_context = (
                    sidebar_system_context + "\n\n" + precedence_hint
                    if sidebar_system_context
                    else precedence_hint
                )
            if not side_chat_context:
                no_kb_guard = grounding.turn_guard_notice(
                    knowledge_bases=payload.get("knowledge_bases") or [],
                    book_references=book_references,
                    reading_references=reading_references,
                    reading_material_id=material_id,
                    user_text=raw_user_content,
                    language=turn_lang,
                    has_current_attachment=has_user_attachments,
                )
                if no_kb_guard:
                    sidebar_system_context = (
                        sidebar_system_context + "\n\n" + no_kb_guard
                        if sidebar_system_context
                        else no_kb_guard
                    )

            inherited_kb = payload.get("_inherited_knowledge_base") or {}
            inherited_name = str(inherited_kb.get("name") or "")
            mounted_kbs = [str(kb) for kb in (payload.get("knowledge_bases") or []) if str(kb)]
            explicit_kbs = [kb for kb in mounted_kbs if kb != inherited_name]
            scope_kind = (
                str((scope_payload or {}).get("scope") or "").strip().lower()
                if isinstance(scope_payload, dict)
                else ""
            )
            if scope_kind == "selected" and inherited_name and not explicit_kbs:
                selected_notice = (
                    f"本轮检索范围是「已选资料」，但学习者这一轮没有手动挂载任何资料，"
                    f"只有自动继承的《{inherited_name}》"
                    f"（来源：{'当前打开的教材' if inherited_kb.get('source') == 'reading_material' else '工作区默认教材'}）。"
                    f"不要把《{inherited_name}》当作已选资料去检索；"
                    "先说明这一点，再请学习者手动挂载资料，或把范围改成「本书」。"
                )
                sidebar_system_context = (
                    f"{sidebar_system_context}\n\n{selected_notice}"
                    if sidebar_system_context
                    else selected_notice
                )

            builder = (
                self._create_context_builder(tutoring=True)
                if workspace_mode == WORKSPACE_MODE_MASTERY
                else self._create_context_builder()
            )

            async def _emit_context_event(event: StreamEvent) -> None:
                if event.source in {"context", "context_builder"}:
                    return
                await self._publish_live_event(execution, event)

            turn_pedagogy_parts: list[str] = []
            _effective_pedagogy_for_guard = "direct"
            _is_first_problem_turn = True
            _is_problem_turn = False
            _can_check_followup = False
            _spoiler_gate = None
            _local_sympy_final_answer = ""
            _last_content_meta: dict[str, Any] | None = None
            _last_content_source: str = ""
            _guard_finalized_inline = False
            _inline_ref_sol: dict[str, Any] | None = None
            _is_vague_study_goal = False
            _should_run_reference = False
            _turn_is_local = False
            _is_step_scaffold_or_known = False
            _known_expected_answer = str(
                (followup_question_context or {}).get("correct_answer")
                or payload.get("expected_answer")
                or request_config.get("expected_answer")
                or ""
            ).strip()
            _first_img_data_url = ""
            _attachment_extracted_text = ""
            _viewport_has_render_flag = False

            pedagogy_turn_raw = (
                dict(payload.get("pedagogy_turn") or {})
                if isinstance(payload.get("pedagogy_turn"), dict)
                else {}
            )
            feynman_action = str(pedagogy_turn_raw.get("feynman_action") or "auto")
            if feynman_action not in ("auto", "skip_direct", "submit_intuition"):
                feynman_action = "auto"
            one_bite_action = str(pedagogy_turn_raw.get("one_bite_action") or "auto")
            if one_bite_action not in ("auto", "continue", "expand_all"):
                one_bite_action = "auto"
            try:
                one_bite_step_index_req = max(
                    0, min(12, int(pedagogy_turn_raw.get("one_bite_step_index") or 0))
                )
            except (TypeError, ValueError):
                one_bite_step_index_req = 0
            cognitive_lens = pedagogy_turn_raw.get("cognitive_lens")
            if cognitive_lens not in ("analogy", "steelman", "stakes", "visual_sketch"):
                cognitive_lens = None
            lens_selection_excerpt = str(
                pedagogy_turn_raw.get("lens_selection_excerpt") or ""
            ).strip()[:4000]
            session_band_override = pedagogy_turn_raw.get("session_band_override")
            if session_band_override not in ("foundational", "undergrad_exam", "research_pro"):
                session_band_override = None
            try:
                pace_delta_step = int(pedagogy_turn_raw.get("pace_delta_step") or 0)
            except (TypeError, ValueError):
                pace_delta_step = 0
            if pace_delta_step not in (-1, 0, 1):
                pace_delta_step = 0
            explanation_move = pedagogy_turn_raw.get("explanation_move")
            if explanation_move not in (
                "plain_analogy",
                "counterexample",
                "why_invent",
                "strict_textbook",
            ):
                explanation_move = None

            prior_turn_meta = (
                (recent_pedagogy_metas[-1].get("turn_pedagogy_meta") or {})
                if recent_pedagogy_metas
                else {}
            )
            prior_overflow = bool(prior_turn_meta.get("one_bite_overflow", False))
            prev_mastery_level = prior_turn_meta.get("topic_mastery_level")
            if prev_mastery_level not in ("novice", "intermediate", "proficient"):
                prev_mastery_level = None

            try:
                base_pace_delta = int(
                    sess_prefs.get("session_pace_delta", prior_turn_meta.get("pace_delta") or 0)
                    or 0
                )
            except (TypeError, ValueError):
                base_pace_delta = 0
            session_pace_delta = max(-2, min(2, base_pace_delta + pace_delta_step))
            consecutive_pace_clicks = 0
            suggested_direction: str | None = None
            _pace_pref_update: dict[str, Any] | None = None
            if pace_delta_step != 0:
                pace_direction = "simpler" if pace_delta_step < 0 else "tighter"
                prev_dir = str(sess_prefs.get("pace_streak_dir") or "")
                try:
                    prev_count = int(sess_prefs.get("pace_streak_count") or 0)
                except (TypeError, ValueError):
                    prev_count = 0
                streak_count = (prev_count + 1) if prev_dir == pace_direction else 1
                consecutive_pace_clicks = -streak_count if pace_delta_step < 0 else streak_count
                if streak_count >= 2:
                    suggested_direction = pace_direction
                if not payload.get("preserve_session_preferences"):
                    _pace_pref_update = {
                        "session_pace_delta": session_pace_delta,
                        "pace_streak_dir": pace_direction,
                        "pace_streak_count": streak_count,
                    }

            # ------------------------------------------------------------------
            # Stage P1: Context builder + source inventory + prior images
            # sharing the single preloaded lineage slice from P0.
            # ------------------------------------------------------------------
            from deeptutor.services.session.source_inventory import (
                build_inventory,
                collect_prior_image_attachments,
                fresh_source_ids,
                render_manifest,
                slice_lineage_from_messages,
            )

            _preloaded_lineage = (
                slice_lineage_from_messages(_session_messages, leaf_message_id=branch_parent_id)
                if _session_messages is not None
                else None
            )

            async def _p1_prior_images() -> list[dict[str, Any]]:
                if side_chat_context:
                    return []
                return await collect_prior_image_attachments(
                    self.store,
                    session_id=session_id,
                    leaf_message_id=branch_parent_id,
                    exclude_urls={
                        str(r.get("url") or "") for r in attachment_records if r.get("url")
                    },
                    preloaded_lineage=_preloaded_lineage,
                )

            async def _p1_update_pace_prefs() -> None:
                if _pace_pref_update is None:
                    return
                with contextlib.suppress(Exception):
                    await self.store.update_session_preferences(session_id, _pace_pref_update)

            async def _p1_sources() -> tuple[str, dict[str, str], list[str], str, str, str, str]:
                nonlocal notebook_context, history_context, question_bank_context
                local_manifest = ""
                local_source_index: dict[str, str] = {}
                local_fresh_ids: list[str] = []
                local_effective_msg = raw_user_content
                local_nb_ctx = ""
                local_hist_ctx = ""
                local_qb_ctx = ""

                if is_chat_capability:
                    resolved_notebook_records = (
                        await asyncio.to_thread(
                            get_notebook_manager().get_records_by_references,
                            notebook_references,
                        )
                        if notebook_references
                        else []
                    )
                    current_turn_ordinal = (
                        await _count_branch_user_turns(
                            self.store,
                            session_id,
                            branch_parent_id,
                            preloaded_messages=_preloaded_lineage,
                        )
                        + 1
                    )
                    inventory = await build_inventory(
                        self.store,
                        session_id=session_id,
                        leaf_message_id=branch_parent_id,
                        current_turn_ordinal=current_turn_ordinal,
                        fresh_attachment_records=attachment_records,
                        fresh_notebook_records=resolved_notebook_records,
                        fresh_book_context_text=book_context,
                        fresh_book_references=book_references,
                        fresh_history_session_ids=history_references,
                        fresh_question_entry_ids=question_notebook_references,
                        fresh_partner_group_references=partner_group_references,
                        fresh_reading_references=reading_references,
                        language=turn_lang,
                        preloaded_lineage=_preloaded_lineage,
                    )
                    local_manifest, local_source_index = render_manifest(inventory)
                    local_fresh_ids = fresh_source_ids(inventory)
                    local_effective_msg = with_quotes(raw_user_content, quotes)
                else:
                    if notebook_references:
                        referenced_records = await asyncio.to_thread(
                            get_notebook_manager().get_records_by_references,
                            notebook_references,
                        )
                        if referenced_records:
                            analysis_agent = NotebookAnalysisAgent(language=turn_lang)
                            local_nb_ctx = await analysis_agent.analyze(
                                user_question=raw_user_content,
                                records=referenced_records,
                                emit=_emit_context_event,
                            )

                    if history_references:
                        from deeptutor.services.session.source_inventory import (
                            serialize_referenced_transcript,
                        )

                        history_records: list[dict[str, Any]] = []
                        for session_ref in history_references:
                            history_session_id = str(session_ref or "").strip()
                            if not history_session_id:
                                continue

                            history_session = await self.store.get_session(history_session_id)
                            if not history_session:
                                continue

                            history_messages = await self.store.get_messages_for_context(
                                history_session_id
                            )
                            transcript = serialize_referenced_transcript(
                                history_session,
                                history_messages,
                                language=turn_lang,
                            )
                            if not transcript:
                                continue

                            history_summary = str(
                                history_session.get("compressed_summary", "") or ""
                            ).strip()
                            if not history_summary:
                                history_summary = _clip_text(
                                    " ".join(
                                        str(message.get("content", "") or "").strip()
                                        for message in history_messages[-4:]
                                        if str(message.get("content", "") or "").strip()
                                    ),
                                    limit=400,
                                )
                            if not history_summary:
                                history_summary = f"{len(history_messages)} messages"

                            history_records.append(
                                {
                                    "id": history_session_id,
                                    "notebook_id": "__history__",
                                    "notebook_name": "History",
                                    "title": str(
                                        history_session.get("title", "") or "Untitled session"
                                    ),
                                    "summary": history_summary,
                                    "output": transcript,
                                    "metadata": {
                                        "session_id": history_session_id,
                                        "source": "history",
                                    },
                                }
                            )

                        if history_records:
                            analysis_agent = NotebookAnalysisAgent(language=turn_lang)
                            local_hist_ctx = await analysis_agent.analyze(
                                user_question=raw_user_content,
                                records=history_records,
                                emit=_emit_context_event,
                            )
                            if not local_hist_ctx.strip():
                                MAX_FALLBACK_CHARS = 8000
                                parts: list[str] = []
                                total = 0
                                for record in history_records:
                                    output = record.get("output")
                                    if not output:
                                        continue
                                    part = (
                                        f"## Session: {record.get('title', 'Untitled')}\n{output}"
                                    )
                                    if total + len(part) > MAX_FALLBACK_CHARS:
                                        remaining = MAX_FALLBACK_CHARS - total
                                        if remaining > 100:
                                            parts.append(part[:remaining] + "\n...(truncated)")
                                        break
                                    parts.append(part)
                                    total += len(part)
                                local_hist_ctx = "\n\n".join(parts)

                    if question_notebook_references:
                        local_qb_ctx = await _build_question_bank_context(
                            self.store, question_notebook_references
                        )

                    local_effective_msg = raw_user_content
                    context_parts: list[str] = []
                    if quotes:
                        context_parts.append(quote_block(quotes))
                    if document_texts:
                        context_parts.append("[Attached Documents]\n" + "\n\n".join(document_texts))
                    if book_context:
                        context_parts.append(f"[Book Context]\n{book_context}")
                    if local_nb_ctx:
                        context_parts.append(f"[Notebook Context]\n{local_nb_ctx}")
                    if local_hist_ctx:
                        context_parts.append(f"[History Context]\n{local_hist_ctx}")
                    if local_qb_ctx:
                        context_parts.append(f"[Question Bank Context]\n{local_qb_ctx}")
                    if context_parts:
                        context_parts.append(f"[User Question]\n{raw_user_content}")
                        local_effective_msg = "\n\n".join(context_parts)

                return (
                    local_manifest,
                    local_source_index,
                    local_fresh_ids,
                    local_effective_msg,
                    local_nb_ctx,
                    local_hist_ctx,
                    local_qb_ctx,
                )

            (
                history_result,
                prior_images,
                (
                    source_manifest_text,
                    source_index,
                    _fresh_source_ids,
                    effective_user_message,
                    notebook_context,
                    history_context,
                    question_bank_context,
                ),
                _,
            ) = await asyncio.gather(
                builder.build(
                    session_id=session_id,
                    llm_config=llm_config,
                    language=turn_lang,
                    on_event=_emit_context_event,
                    leaf_message_id=branch_parent_id,
                ),
                _p1_prior_images(),
                _p1_sources(),
                _p1_update_pace_prefs(),
            )
            if prior_images:
                attachments.extend(
                    Attachment(
                        type="image",
                        url=rec["url"],
                        base64="",
                        filename=rec.get("filename", ""),
                        mime_type=rec.get("mime_type", ""),
                        id=rec.get("id", ""),
                    )
                    for rec in prior_images
                )

            raw_db_path = getattr(self.store, "db_path", None)
            is_mastery_cap = (capability_name or "") == "mastery_path"
            raw_video_task = str(request_config.get("video_study_task") or "").strip()
            video_study_task = raw_video_task if raw_video_task in ("points", "article") else ""
            is_page_lookup_stage1 = False
            if active_mat_id:
                with contextlib.suppress(Exception):
                    from deeptutor.capabilities.reading.capability import (
                        PAGE_QUESTION,
                        is_page_lookup,
                    )
                    from deeptutor.services.cognition.microcard_gating import (
                        has_explicit_quick_check_request,
                    )

                    is_page_lookup_stage1 = bool(
                        (
                            PAGE_QUESTION.search(raw_user_content)
                            or re.search(r"第\s*\d+\s*页|\bpage\s+\d+\b", raw_user_content, re.I)
                        )
                        and is_page_lookup(raw_user_content)
                        and not has_explicit_quick_check_request(raw_user_content)
                    )

            _tail_anchor_min_msgs = 4
            _cap_model_name = ""
            try:
                from deeptutor.services.local_runtime_probe import (
                    infer_model_capability_profile,
                )

                _cap_model_name = str(
                    (
                        llm_config.model
                        if "llm_config" in locals() and getattr(llm_config, "model", None)
                        else ""
                    )
                    or payload.get("model")
                    or ""
                )
                if _cap_model_name:
                    _cap_profile = infer_model_capability_profile(_cap_model_name)
                    _interval_turns = max(2, int(_cap_profile.get("tail_anchor_interval") or 3))
                    _tail_anchor_min_msgs = (_interval_turns - 1) * 2
            except Exception:  # noqa: BLE001
                _tail_anchor_min_msgs = 4
            _needs_tail_anchor = len(
                history_result.conversation_history
            ) >= _tail_anchor_min_msgs or bool((history_result.conversation_summary or "").strip())

            feynman_origin_question = _resolve_feynman_origin_question(
                raw_user_content=raw_user_content,
                feynman_action=feynman_action,
                prior_stage=str(prior_turn_meta.get("stage") or ""),
                preloaded_lineage=_preloaded_lineage,
                conversation_history=history_result.conversation_history,
            )
            anchored_user_query = feynman_origin_question or raw_user_content

            topic_mastery_signal = await asyncio.to_thread(
                estimate_topic_mastery,
                Path(raw_db_path) if raw_db_path else None,
                user_id=current_user.id,
                workspace_id=_profile_workspace_id,
                material_id=active_mat_id,
                material_kind=material_kind,  # type: ignore[arg-type]
                user_text=anchored_user_query,
                prior_knowledge_text=_tm_prior_knowledge,
                turn_index=max(0, len(history_result.conversation_history) // 2),
                prev_level=prev_mastery_level,
                turn_ema_delta=0.0,
                pace_delta=session_pace_delta,
                effective_band=effective_profile.cognitive_band,
                explicit_pace_clicked=(pace_delta_step != 0),
                atlas_kc_id=_tm_atlas_kc_id,
                atlas_prereq_ids=_tm_atlas_prereq_ids,
            )
            context_track = (
                "mastery_path"
                if is_mastery_cap
                else (
                    "paper"
                    if material_kind == "paper"
                    else ("page_lookup" if is_page_lookup_stage1 else "general")
                )
            )
            from deeptutor.services.cognition.explanation_router import (
                route_explanation_move,
            )

            explanation_route = route_explanation_move(
                user_text=anchored_user_query,
                explicit_move=explanation_move,  # type: ignore[arg-type]
                language=turn_lang,
                is_page_lookup=is_page_lookup_stage1,
            )
            effective_explanation_move: str | None = (
                explanation_move
                if explanation_move is not None
                else (
                    None
                    if (material_kind == "paper" or video_study_task != "")
                    else explanation_route.move
                )
            )
            context_override_sig = ContextOverrideSignal(
                track=context_track,  # type: ignore[arg-type]
                material_id=active_mat_id,
                material_kind=material_kind,  # type: ignore[arg-type]
                is_page_lookup=is_page_lookup_stage1,
                video_study_task=video_study_task,  # type: ignore[arg-type]
                session_band_override=session_band_override,  # type: ignore[arg-type]
                session_pace_delta=session_pace_delta,
                explicit_pedagogy_mode=configured_pedagogy_mode,  # type: ignore[arg-type]
                explanation_move=effective_explanation_move,
                guardian_locked_band=guardian_locked_band,  # type: ignore[arg-type]
                user_text=anchored_user_query,
            )
            interaction_policy = compile_interaction_policy(
                profile=effective_profile,
                topic_mastery=topic_mastery_signal,
                context=context_override_sig,
                language=turn_lang,
                cognitive_lens=cognitive_lens,
                one_bite_overflow=prior_overflow,
                consecutive_pace_clicks=consecutive_pace_clicks,
                include_tail_anchor=_needs_tail_anchor,
            )
            pedagogy_policy_base = interaction_policy.prompt_block.snapshot_base

            _pedagogy_stage = "direct"
            _affective_state = "none"
            _plain_talk_mode = False
            _reply_scope = ""
            _is_tired_farewell = False
            _strict_lock_problem_guard = False
            _skip_answer_review = bool(is_page_lookup_stage1)
            _turn_pedagogy_meta = TurnPedagogyMeta(
                stage="direct",
                effective_band=interaction_policy.effective_band,
                effective_sub_band=interaction_policy.effective_sub_band,
                topic_mastery_level=topic_mastery_signal.level,
                is_cross_domain=topic_mastery_signal.is_cross_domain,
                pace_delta=interaction_policy.pace_delta,
                suggest_default_update=interaction_policy.suggest_default_update,
                suggested_direction=suggested_direction,  # type: ignore[arg-type]
                suppress_micro_check_bar=(
                    interaction_policy.effective_band == "research_pro"
                    or material_kind == "paper"
                    or is_page_lookup_stage1
                ),
                analogy_bridge_enabled=interaction_policy.analogy_bridge_enabled,
            )
            from deeptutor.services.session.turns.trust_posture import (
                compute_trust_posture,
                detect_risky_commands,
                extract_citation_signals,
                has_epistemic_fallback_marker,
            )

            lens_high_risk_domain = False
            _trust_posture_meta = compute_trust_posture(
                active_lens=cognitive_lens,  # type: ignore[arg-type]
                high_risk_domain=lens_high_risk_domain,
                stage=_pedagogy_stage,
                command_safety_applied=False,
            )

            if (capability_name or "") in {
                "",
                "chat",
                "immersive_reading",
                "deep_solve",
                "video_lesson",
                "mastery_path",
            }:
                from deeptutor.services.practice.math_verifier import (
                    build_stem_accuracy_guardrail,
                    decimal_comparison_note,
                    factor_sign_check,
                    inequality_hint_note,
                    motion_quantity_note,
                )
                from deeptutor.services.practice.tutor_guard import (
                    StreamingSpoilerGate,
                    classify_multimodal_turn_mode,
                    detect_problem_episode_state,
                    extract_student_followup_answer,
                    solve_reference_solution,
                )

                vp = _normalize_reading_viewport(payload.get("reading_viewport"))
                active_locator = int(
                    (vp.get("locator") or vp.get("page") or 1) if isinstance(vp, dict) else 1
                )

                # Round 67 P0.2 (Q4): Extract image data URL + OCR text for multimodal problem & scratchpad routing
                _first_img_data_url = ""
                _ext_texts: list[str] = []
                for rec in attachment_records:
                    if rec.get("id") not in submitted_attachment_ids:
                        continue  # Reader viewport and document figures are context, not a submitted problem.
                    ext_t = str(rec.get("extracted_text") or "").strip()
                    if ext_t:
                        _ext_texts.append(ext_t)
                    if not _first_img_data_url and str(rec.get("type") or "") == "image":
                        raw_b64 = str(rec.get("base64") or "").strip()
                        mime_t = str(rec.get("mime_type") or "image/png").strip() or "image/png"
                        if raw_b64:
                            _first_img_data_url = (
                                raw_b64
                                if raw_b64.startswith("data:")
                                else f"data:{mime_t};base64,{raw_b64}"
                            )
                _attachment_extracted_text = "\n".join(_ext_texts).strip()

                mm_mode = (
                    "none"
                    if is_mastery_cap
                    else classify_multimodal_turn_mode(
                        raw_user_content,
                        has_image=bool(_first_img_data_url),
                        extracted_text=_attachment_extracted_text,
                    )
                )
                # Round 69 P0.2 (Q1): Track scaffolding & spoiler-gate boundaries per Problem Episode
                # so new problems asked on Turn 2+ of a multi-turn study session still get Try-First + Gate!
                _ep_state = detect_problem_episode_state(
                    raw_user_content,
                    history_result.conversation_history,
                    mm_mode=mm_mode,
                )
                has_prior_attempt = _ep_state["has_prior_problem_attempt"]
                _is_first_problem_turn = _ep_state["is_new_problem_episode"]
                effective_pedagogy = (
                    "direct"
                    if is_mastery_cap
                    else resolve_effective_pedagogy_mode(
                        Path(raw_db_path) if raw_db_path else None,
                        user_text=(
                            "求解这道题"
                            if (mm_mode == "blank_problem_image" and not raw_user_content.strip())
                            else raw_user_content
                        ),
                        material_id=active_mat_id,
                        has_prior_user_attempt=has_prior_attempt,
                        cognitive_band=interaction_policy.effective_band,
                        material_kind=material_kind,  # type: ignore[arg-type]
                        topic_mastery_level=topic_mastery_signal.level,
                        focus_spoiler_lock=effective_profile.focus_spoiler_lock,
                    )
                )
                from deeptutor.services.cognition.response_scope import turn_reply_scope

                if not is_mastery_cap and cognitive_lens is None and not is_page_lookup_stage1:
                    _reply_scope = turn_reply_scope(
                        raw_user_content, history_result.conversation_history
                    )
                turn_intent = classify_learning_intent(
                    raw_user_content,
                    has_scratchpad_image=(mm_mode == "scratchpad_check"),
                )
                # Explicit help limits beat the default walkthrough. A saved
                # coach mode applies when no per-turn walkthrough was selected.
                # Neither can relax a guardian's strict lock.
                if effective_guidance_policy == "direct_walkthrough" and (
                    _reply_scope == "hint"
                    or (configured_pedagogy_mode == "coach" and not payload.get("guidance_policy"))
                ):
                    effective_guidance_policy = "guided_flexible"
                if _reply_scope == "hint":
                    turn_intent = "stuck_hint"
                    effective_pedagogy = "coach"
                elif _reply_scope and effective_pedagogy == "concept_probe":
                    effective_pedagogy = "direct"
                elif (
                    mm_mode == "scratchpad_check"
                    and turn_intent != "direct_escape"
                    and configured_pedagogy_mode != "direct"
                ):
                    effective_pedagogy = "scratchpad_check"
                    turn_intent = "problem_solving"
                elif mm_mode == "blank_problem_image" and turn_intent not in (
                    "direct_escape",
                    "stuck_hint",
                ):
                    turn_intent = "problem_solving"
                    if effective_pedagogy == "direct":
                        effective_pedagogy = resolve_effective_pedagogy_mode(
                            Path(raw_db_path) if raw_db_path else None,
                            user_text="求解这道题",
                            material_id=active_mat_id,
                            has_prior_user_attempt=has_prior_attempt,
                            cognitive_band=interaction_policy.effective_band,
                            material_kind=material_kind,  # type: ignore[arg-type]
                            topic_mastery_level=topic_mastery_signal.level,
                            focus_spoiler_lock=effective_profile.focus_spoiler_lock,
                        )

                if (
                    explanation_move is None
                    and not is_page_lookup_stage1
                    and (turn_intent == "problem_solving" or cognitive_lens is not None)
                ):
                    effective_explanation_move = None
                    context_override_sig = context_override_sig.model_copy(
                        update={"explanation_move": None}
                    )

                _guard_controls = _resolve_turn_pedagogy_and_guard_controls(
                    resolved_reply_scope=_reply_scope,
                    effective_guidance_policy=effective_guidance_policy,
                    is_mastery_cap=is_mastery_cap,
                    mm_mode=mm_mode,
                    turn_intent=turn_intent,
                    has_prior_attempt=has_prior_attempt,
                    effective_pedagogy=effective_pedagogy,
                    configured_pedagogy_mode=configured_pedagogy_mode,
                    context_override_sig=context_override_sig,
                    effective_profile=effective_profile,
                    topic_mastery_signal=topic_mastery_signal,
                    turn_lang=turn_lang,
                    raw_user_content=raw_user_content,
                    cognitive_lens=cognitive_lens,
                    prior_overflow=prior_overflow,
                    consecutive_pace_clicks=consecutive_pace_clicks,
                    needs_tail_anchor=_needs_tail_anchor,
                    explanation_move=explanation_move,
                    feynman_action=feynman_action,
                    one_bite_action=one_bite_action,
                    one_bite_step_index_req=one_bite_step_index_req,
                    material_kind=material_kind,
                    is_page_lookup_stage1=is_page_lookup_stage1,
                    recent_pedagogy_metas=recent_pedagogy_metas,
                    conversation_history=history_result.conversation_history,
                )
                _strict_lock_problem_guard = bool(_guard_controls["strict_lock_problem_guard"])
                effective_pedagogy = str(_guard_controls["effective_pedagogy"])
                context_override_sig = _guard_controls["context_override_sig"]
                interaction_policy = _guard_controls["interaction_policy"]
                pedagogy_policy_base = interaction_policy.prompt_block.snapshot_base
                fsm_decision = _guard_controls["fsm_decision"]
                _pedagogy_stage = fsm_decision.stage
                _affective_state = str(_guard_controls.get("affective_state") or "none")
                _plain_talk_mode = bool(_guard_controls.get("plain_talk_mode"))
                _is_tired_farewell = bool(_guard_controls.get("tired_farewell"))
                _skip_answer_review = bool(_skip_answer_review or fsm_decision.skip_answer_review)
                _turn_pedagogy_meta = TurnPedagogyMeta(
                    stage=fsm_decision.stage,
                    feynman_skippable=fsm_decision.feynman_skippable,
                    feynman_skipped=fsm_decision.feynman_skipped,
                    one_bite_step_index=fsm_decision.one_bite_step_index,
                    one_bite_has_more=fsm_decision.one_bite_has_more,
                    # Keep the response as short as requested across both the
                    # live turn and history. No affect label is sent to the UI.
                    suppress_followup_suggestions=bool(
                        _reply_scope
                        or _is_tired_farewell
                        or _affective_state
                        in {
                            "shame_or_self_doubt",
                            "vulnerable_reassurance",
                            "exam_panic_or_burnout",
                        }
                    ),
                    suppress_micro_check_bar=bool(
                        fsm_decision.suppress_micro_check_bar
                        or bool(_reply_scope)
                        or interaction_policy.effective_band == "research_pro"
                        or material_kind == "paper"
                        or is_page_lookup_stage1
                    ),
                    effective_band=interaction_policy.effective_band,
                    effective_sub_band=interaction_policy.effective_sub_band,
                    topic_mastery_level=topic_mastery_signal.level,
                    is_cross_domain=topic_mastery_signal.is_cross_domain,
                    pace_delta=interaction_policy.pace_delta,
                    suggest_default_update=interaction_policy.suggest_default_update,
                    suggested_direction=suggested_direction,  # type: ignore[arg-type]
                    analogy_bridge_enabled=interaction_policy.analogy_bridge_enabled,
                )

                _effective_pedagogy_for_guard = str(_guard_controls["effective_pedagogy_for_guard"])
                # R73 P1-1: 5-gate vague_study_goal short-circuit BEFORE solve_reference_solution:
                # only triggers on fresh plain-chat turns with no attachments/math/problems when the
                # user states a broad study/exam goal (e.g. "我要考数学一"). Emits 1 concise <=2-question
                # ask_user calibration directive instead of wasting a reference-solver call.
                _is_vague_study_goal = not _reply_scope and _detect_vague_study_goal(
                    raw_user_content=raw_user_content,
                    history=history_result.conversation_history,
                    has_image=bool(_first_img_data_url),
                    extracted_text=_attachment_extracted_text,
                    turn_intent=turn_intent,
                    is_chat_capability=(capability_name or "") in {"", "chat"},
                    is_mastery_cap=is_mastery_cap,
                    side_chat_context=bool(side_chat_context),
                    is_regenerate=bool(is_regenerate),
                )
                if _is_vague_study_goal:
                    turn_pedagogy_parts.append(_build_vague_goal_calibration_prompt(turn_lang))
                _is_step_scaffold_or_known = bool(
                    _known_expected_answer
                    or (followup_question_context or {}).get("atlas_kc_id")
                    or (followup_question_context or {}).get("step_id")
                    or payload.get("step_scaffold_session_id")
                )
                # A new answer to the same question needs its own visibility guard.
                # Keep grading and other post-turn writes disabled on regenerate.
                if raw_db_path and not is_mastery_cap and not _is_vague_study_goal:
                    _can_check_followup = has_prior_attempt and bool(
                        extract_student_followup_answer(raw_user_content)
                    )
                    # WP-11 LLM Call Budget Gate: only launch the parallel
                    # reference-solver / anti-spoiler guard when coaching mode
                    # is actually active (never waste an extra LLM call in
                    # explicit `direct` mode or `direct_escape`). For explicit
                    # scratchpad checks under `direct` mode, record turn_guard
                    # metadata deterministically without spawning reference_task.
                    _should_run_reference, _computed_problem_turn = (
                        _compute_problem_guard_eligibility(
                            effective_guidance_policy=effective_guidance_policy,
                            is_mastery_cap=is_mastery_cap,
                            turn_intent=turn_intent,
                            mm_mode=mm_mode,
                            fsm_stage=fsm_decision.stage,
                            enable_spoiler_gate=interaction_policy.enable_spoiler_gate,
                            effective_pedagogy_for_guard=_effective_pedagogy_for_guard,
                        )
                    )
                    if _computed_problem_turn:
                        _is_problem_turn = True
                        if _should_run_reference:
                            from deeptutor.services.llm.local_concurrency import (
                                active_config_is_local,
                                is_local_llm_target,
                            )

                            _turn_is_local = (
                                is_local_llm_target(
                                    binding=getattr(llm_config, "provider_name", None)
                                    or getattr(llm_config, "binding", None),
                                    base_url=getattr(llm_config, "effective_url", None)
                                    or getattr(llm_config, "base_url", None),
                                )
                                if llm_config is not None
                                else active_config_is_local()
                            )
                            if _turn_is_local or _is_step_scaffold_or_known or is_regenerate:
                                # Never spawn parallel LLM reference solving ahead of `local_foreground_scope`
                                # or on L1/L2 step-scaffold/known-answer turns: prefer known expected_answer
                                # + pure-CPU (<5ms) SymPy solver + <=40-char StreamingSpoilerGate window.
                                defer_local_reference = _turn_is_local and not (
                                    _is_step_scaffold_or_known or is_regenerate
                                )
                                if _known_expected_answer:
                                    _local_sympy_final_answer = _known_expected_answer
                                elif (
                                    _is_first_problem_turn or is_regenerate
                                ) and not _first_img_data_url:
                                    try:
                                        from deeptutor.services.practice.tutor_guard import (
                                            _offline_sympy_reference_solution,
                                        )

                                        _sympy_ref = _offline_sympy_reference_solution(
                                            f"{raw_user_content}\n{_attachment_extracted_text}".strip(),
                                            language=turn_lang,
                                        )
                                        _local_sympy_final_answer = str(
                                            (_sympy_ref or {}).get("final_answer") or ""
                                        ).strip()
                                    except Exception:
                                        _local_sympy_final_answer = ""
                    # Keep the streaming guard even for a follow-up limited to
                    # checking one step. This does not require a second solver call.
                    if (
                        _should_run_reference and (_is_first_problem_turn or is_regenerate)
                    ) or _reply_scope == "hint":
                        _is_problem_turn = True
                        _spoiler_gate = StreamingSpoilerGate(
                            # A file is exercise evidence. Only the learner sets the scope,
                            # both here and when the turn is saved.
                            user_prompt=(
                                raw_user_content
                                if _reply_scope == "hint"
                                else f"{raw_user_content}\n{_attachment_extracted_text}".strip()
                            ),
                            language=turn_lang,
                            hold_chars=40 if _is_step_scaffold_or_known else 48,
                            strip_think=True,
                            model_name=_cap_model_name,
                            guidance_policy=effective_guidance_policy,
                            requested_step=_reply_scope == "hint",
                        )
                # Zone C: per-turn delta + Feynman/One-Bite directive + compact tail anchor
                if (
                    interaction_policy.prompt_block.turn_delta
                    and fsm_decision.stage != "feynman_invite"
                ):
                    turn_pedagogy_parts.append(interaction_policy.prompt_block.turn_delta)
                if fsm_decision.stage == "feynman_invite":
                    turn_pedagogy_parts.append(
                        "本轮是费曼热身开场，只做一次简短自然的对话（全文约 120–260 字，1–2 个短段）：给 1 句轻量的直觉线索或画面感引子，提出 1 个轻松开放的小问题请学习者先说说自己的第一直觉（不要替学习者列举现成选项或帮他猜测答案），并顺带轻说一句「想让我直接讲也随时说」。问完即止、把说话空间留给学习者；本轮严禁调用任何工具、严禁输出 `lucern-card` 微卡片、严禁在提问后继续展开完整推导、分节讲解、例题或坑点清单（此热身边界优先于默认详讲节奏）。"
                        if turn_lang.startswith("zh")
                        else "This turn is a brief conversational warm-up (~60–130 words, 1–2 short paragraphs): offer one light intuition clue or mental picture, ask one relaxed open question inviting the learner's first guess (do NOT put words or candidate guesses in the learner's mouth), and mention casually they can say 'explain directly' anytime. Stop right after the question and leave room for their reply—do NOT call tools, do NOT emit `lucern-card` microcards, and do NOT follow up with a full derivation, multi-section lecture, worked examples, or pitfall list (this warm-up boundary overrides default full-explanation pacing)."
                    )
                elif fsm_decision.stage == "feynman_diagnose":
                    turn_pedagogy_parts.append(
                        f'先自然回应学习者的直觉（肯定说对的点，温和点明偏差），接着用一两段通顺短文把第一个核心意思讲明白（正文约 200 字以内），顺口问一句是否清楚；文末附 `<<pace-meta {{"has_more": {str(fsm_decision.one_bite_has_more).lower()}, "next_label": "继续下一步"}}>>`。'
                        if turn_lang.startswith("zh")
                        else f'Respond naturally to the learner\'s intuition (credit what fits, gently clarify what drifts), then unpack just the first core idea in 1–2 short conversational paragraphs (~150 words) with a quick check-in; end with `<<pace-meta {{"has_more": {str(fsm_decision.one_bite_has_more).lower()}, "next_label": "Continue"}}>>`.'
                    )
                elif fsm_decision.stage == "one_bite_step":
                    if fsm_decision.one_bite_step_index >= 12:
                        turn_pedagogy_parts.append(
                            '第 12 步是最后一步。讲清眼前的关键点后收束，不预告后续步骤。文末附 `<<pace-meta {"has_more": false}>>`。'
                            if turn_lang.startswith("zh")
                            else 'Step 12 is the last step. Finish this idea without offering a further step. End with `<<pace-meta {"has_more": false}>>`.'
                        )
                    else:
                        turn_pedagogy_parts.append(
                            f'一次一小块，继续自然讲第 {fsm_decision.one_bite_step_index} 步：只把眼前这一个关键点说透（正文约 200 字以内，不含公式），结尾顺手问一句听懂没有；文末附 `<<pace-meta {{"has_more": true, "next_label": "继续第 {fsm_decision.one_bite_step_index + 1} 步"}}>>`（若已讲完则设 `"has_more": false`）。'
                            if turn_lang.startswith("zh")
                            else f'One-Bite Step {fsm_decision.one_bite_step_index}: continue naturally with just this one key idea (~150 words excluding math) and check in briefly; append `<<pace-meta {{"has_more": true, "next_label": "Continue step {fsm_decision.one_bite_step_index + 1}"}}>>` (set `"has_more": false` on the final step).'
                        )
                elif cognitive_lens is not None:
                    from deeptutor.reading.cognitive_lenses import (
                        build_cognitive_lens_prompt_block,
                        detect_high_risk_domain,
                    )

                    lens_block, lens_high_risk_domain = build_cognitive_lens_prompt_block(
                        cognitive_lens,
                        language=turn_lang,
                        track="paper" if material_kind == "paper" else "textbook",
                        selection_excerpt=lens_selection_excerpt,
                        openreview_summary=paper_openreview_summary,
                        citation_stance_summary=(
                            paper_stance_summary
                            if (material_kind == "paper" and cognitive_lens == "steelman")
                            else ""
                        ),
                        high_risk=detect_high_risk_domain(raw_user_content, lens_selection_excerpt),
                    )
                    if lens_block:
                        turn_pedagogy_parts.append(lens_block)
                    _trust_posture_meta = compute_trust_posture(
                        active_lens=cognitive_lens,  # type: ignore[arg-type]
                        high_risk_domain=lens_high_risk_domain,
                        stage=_pedagogy_stage,
                        command_safety_applied=False,
                    )
                elif _effective_pedagogy_for_guard != "direct" and (
                    not _reply_scope or _strict_lock_problem_guard
                ):
                    coach_block = build_pedagogy_prompt_block(
                        turn_lang,
                        style=_effective_pedagogy_for_guard,  # type: ignore[arg-type]
                        strict_lock=_strict_lock_problem_guard,
                    )
                    if coach_block:
                        turn_pedagogy_parts.append(coach_block)
                _should_inject_explanation_route = (
                    not _reply_scope
                    and not _is_vague_study_goal
                    and fsm_decision.stage != "feynman_invite"
                    and (
                        explanation_move is not None
                        or (
                            not _is_tired_farewell
                            and not step_question
                            and cognitive_lens is None
                            and material_kind != "paper"
                            and video_study_task == ""
                            and not (
                                turn_intent == "problem_solving"
                                and _effective_pedagogy_for_guard
                                in ("try_first", "worked_example", "coach", "scratchpad_check")
                            )
                            and not (
                                turn_intent == "problem_solving"
                                and explanation_route.move == "lookup"
                                and not is_page_lookup_stage1
                            )
                        )
                    )
                )
                if (
                    explanation_move is None
                    and not is_page_lookup_stage1
                    and not _should_inject_explanation_route
                    and effective_explanation_move is not None
                ):
                    effective_explanation_move = None
                    context_override_sig = context_override_sig.model_copy(
                        update={"explanation_move": None}
                    )
                    interaction_policy = compile_interaction_policy(
                        profile=effective_profile,
                        topic_mastery=topic_mastery_signal,
                        context=context_override_sig,
                        language=turn_lang,
                        base_pedagogy=effective_pedagogy,
                        cognitive_lens=cognitive_lens,
                        one_bite_overflow=prior_overflow,
                        consecutive_pace_clicks=consecutive_pace_clicks,
                        include_tail_anchor=_needs_tail_anchor,
                    )
                if _should_inject_explanation_route and explanation_route.prompt_block:
                    turn_pedagogy_parts.append(explanation_route.prompt_block)
                _is_direct_skip_turn = bool(
                    fsm_decision.stage == "direct"
                    and (
                        fsm_decision.feynman_skipped
                        or feynman_action == "skip_direct"
                        or bool(feynman_origin_question)
                        or bool(
                            _ANCHORED_DIRECT_EXPLAIN_PREFIX_RE.match(
                                (raw_user_content or "").strip()
                            )
                        )
                    )
                )
                if fsm_decision.stage == "direct" and feynman_origin_question:
                    turn_pedagogy_parts.append(
                        f"【直接讲解主题锚定】学习者跳过了费曼热身，要求直接回答其上一轮原问题：「{feynman_origin_question[:320]}」。请严格围绕该原问题展开完整讲解，并逐一兑现其中提出的具体要求（如结合教材原文、配可交互图解、出随堂验真小题等）；切勿因本轮消息简短而跑题去讲当前页上的其他无关例题或小节。"
                        if turn_lang.startswith("zh")
                        else f'[Direct-Explanation Topic Anchor] The learner skipped the warm-up and requested a direct answer to their previous question: "{feynman_origin_question[:320]}". Answer that exact original question thoroughly and fulfill every explicit request in it (such as textbook grounding, an interactive visual, or a quick check); do NOT drift to unrelated examples or sections on the same page.'
                    )
                if _is_direct_skip_turn:
                    turn_pedagogy_parts.append(
                        "【严禁假定学习者猜测】学习者本轮直接要求讲解，并未提交任何猜测、直觉回答或解题尝试。上一轮助手热身提问中提到的比喻、现象或设问（例如「是不是……」「互相抵消」等）均属于助手自己抛出的引子，绝不是学习者的观点！严禁写「你上一轮猜的……」「你刚才说……」「按你的直觉……」或评判学习者从未发表过的猜测；请直接从概念本身自然展开讲解。"
                        if turn_lang.startswith("zh")
                        else "[No Assumed Learner Guess] The learner requested a direct explanation and did NOT submit any guess, intuition, or attempt. Any examples, metaphors, or rhetorical options mentioned in the assistant's previous warm-up message came solely from the assistant—NEVER attribute them to the learner! Do NOT write phrases like 'your guess from last turn', 'as you guessed', or critique an unstated guess; explain the concept directly on its own terms."
                    )
                if (
                    not (_reply_scope == "hint" and _affective_state == "shame_or_self_doubt")
                    and fsm_decision.stage != "feynman_invite"
                    and _affective_state != "none"
                    and not (
                        _affective_state == "vulnerable_reassurance"
                        and interaction_policy.sincere_affirmation_active
                        and bool(interaction_policy.prompt_block.turn_delta)
                    )
                ):
                    turn_pedagogy_parts.append(
                        _build_turn4_empathy_directive(
                            turn_lang,
                            affective_state=_affective_state,
                            strict_lock=_strict_lock_problem_guard,
                        )
                    )
                if _reply_scope == "quiz_only":
                    turn_pedagogy_parts.append(
                        "只出这道题，等学习者作答。正文不讲解、不暗示正确选项。使用交互题卡时，把答案和解析仅留在选择后显示的反馈中。"
                        if turn_lang.startswith("zh")
                        else "Ask the requested question and wait. No clues or answer in the prose. Keep the solution in post-choice feedback only."
                    )
                if _reply_scope == "explain_only":
                    from deeptutor.services.cognition.response_scope import explain_only_goal

                    turn_pedagogy_parts.append(explain_only_goal(raw_user_content, turn_lang))
                if _reply_scope == "brief":
                    from deeptutor.services.cognition.response_scope import brief_reply_goal

                    turn_pedagogy_parts.append(
                        brief_reply_goal(
                            raw_user_content, history_result.conversation_history, turn_lang
                        )
                    )
                if turn_intent == "stuck_hint":
                    for note in (
                        factor_sign_check(anchored_user_query),
                        inequality_hint_note(anchored_user_query, turn_lang),
                    ):
                        if note:
                            turn_pedagogy_parts.append(note)
                if fsm_decision.stage != "feynman_invite":
                    comparison = ""
                    if turn_intent != "stuck_hint" and not _strict_lock_problem_guard:
                        if _reply_scope in ("", "explain_only", "brief"):
                            comparison = decimal_comparison_note(
                                anchored_user_query,
                                history_result.conversation_history,
                                turn_lang,
                            )
                            if comparison:
                                turn_pedagogy_parts.append(comparison)
                        motion_note = motion_quantity_note(anchored_user_query, turn_lang)
                        if motion_note:
                            turn_pedagogy_parts.append(motion_note)
                    if (
                        not comparison
                        and turn_intent != "stuck_hint"
                        and _reply_scope != "quiz_only"
                    ):
                        stem_guardrail = build_stem_accuracy_guardrail(
                            anchored_user_query, turn_lang
                        )
                        if stem_guardrail:
                            turn_pedagogy_parts.append(stem_guardrail)
                if (
                    _needs_tail_anchor
                    and (_reply_scope != "hint" or _strict_lock_problem_guard)
                    and interaction_policy.prompt_block.tail_anchor_compact
                ):
                    # S2 guardrail B: one_bite_step / feynman_diagnose use single-step anchor
                    if fsm_decision.stage in ("one_bite_step", "feynman_diagnose"):
                        turn_pedagogy_parts.append(
                            f"[Anchor] band={interaction_policy.effective_band}; stage={fsm_decision.stage}; 保原语种，本轮仅推进当前微步（<=220字），仅据实证。"
                            if turn_lang.startswith("zh")
                            else f"[Anchor] band={interaction_policy.effective_band}; stage={fsm_decision.stage}; keep lang; single micro-step only (<=160w); verified evidence only."
                        )
                    elif fsm_decision.stage == "feynman_invite":
                        turn_pedagogy_parts.append(
                            compile_tail_anchor_compact(
                                band=interaction_policy.effective_band,
                                sub_band=interaction_policy.effective_sub_band,
                                pace_delta=interaction_policy.pace_delta,
                                effective_pedagogy=interaction_policy.effective_pedagogy,
                                language=turn_lang,
                                pedagogy_stage="feynman_invite",
                            )
                        )
                    else:
                        turn_pedagogy_parts.append(
                            interaction_policy.prompt_block.tail_anchor_compact
                        )
                if not side_chat_context:
                    from deeptutor.services.cognition.memory_prompt import dynamic_cognition

                    try:
                        cognition_block = await asyncio.to_thread(
                            dynamic_cognition,
                            query=anchored_user_query,
                            material_id=active_mat_id,
                            memory_references=memory_references,
                            language=turn_lang,
                        )
                        if cognition_block:
                            turn_pedagogy_parts.append(cognition_block)
                    except (OSError, ValueError, sqlite3.Error):
                        logger.warning("Learner cognition unavailable for this turn", exc_info=True)
                if turn_intent == "stuck_hint":
                    from deeptutor.services.cognition.response_scope import (
                        checks_own_step,
                        single_hint_goal,
                    )
                    from deeptutor.services.practice.signed_step import division_review, group_hint

                    if _reply_scope == "hint" and not _strict_lock_problem_guard:
                        if checks_own_step(raw_user_content):
                            reviewed = division_review(
                                raw_user_content,
                                history_result.conversation_history,
                                turn_lang,
                            )
                        else:
                            reviewed = group_hint(raw_user_content, turn_lang)
                        if reviewed:
                            turn_pedagogy_parts.append(reviewed)
                    turn_pedagogy_parts.append(
                        single_hint_goal(
                            raw_user_content,
                            turn_lang,
                            self_doubt=_affective_state == "shame_or_self_doubt",
                            exercise_text=(
                                str(vp.get("selection") or "")
                                or _attachment_extracted_text
                                or (document_texts[0] if document_texts else "")
                                or (str(quotes[0]) if quotes else "")
                            ),
                        )
                    )
            mastery_topic_source_index: dict[str, str] = {}
            if workspace_mode == WORKSPACE_MODE_MASTERY and not source_index:
                if _tm_mastery_pid:
                    source_manifest_text, mastery_topic_source_index = await asyncio.to_thread(
                        _topic_material_manifest, _tm_mastery_pid
                    )

            # Agentic actions receive workspace behavior through loop
            # capabilities and tools. Standalone pipelines (Quiz, Research,
            # Visualize) cannot call those hooks, so give them a bounded,
            # explicit snapshot of the same workspace instead.
            if not is_chat_capability and capability_name not in {
                "ask_questions",
                "audio_overview",
                "deep_solve",
                "immersive_reading",
                "mastery_path",
                "course_study",
            }:
                workspace_context = ""
                if workspace_mode == WORKSPACE_MODE_READING:
                    workspace_context = await asyncio.to_thread(
                        _reading_action_context,
                        _reading_material_id(payload.get("reading_material_id")),
                        _normalize_reading_viewport(payload.get("reading_viewport")),
                        raw_user_content,
                    )
                elif workspace_mode == WORKSPACE_MODE_MASTERY:
                    workspace_context = await asyncio.to_thread(
                        _mastery_action_context,
                        _mastery_path_id(payload.get("mastery_path_id")),
                        source_manifest_text,
                        mastery_topic_source_index,
                    )
                if workspace_context:
                    effective_user_message = (
                        f"[Workspace Context]\n{workspace_context}\n\n"
                        f"[User Question]\n{effective_user_message}"
                    )

            conversation_history = list(history_result.conversation_history)
            conversation_context_text = history_result.context_text

            # Teaching Fast-Path: strictly BEFORE Stage P2 store.add_message(user)
            # and AgentLoop/turn_engine.execute(). Never intercepts mastery_path.
            async def _persist_user_row_once() -> int | str | None:
                if not persist_user_message:
                    return None
                parent_kwargs: dict[str, Any] = (
                    {"parent_message_id": branch_parent_id} if branch_parent_explicit else {}
                )
                return await self.store.add_message(
                    session_id=session_id,
                    role="user",
                    content=raw_user_content,
                    capability=capability_name,
                    attachments=persisted_attachment_records,
                    metadata={
                        **_request_snapshot_metadata(
                            payload=payload,
                            content=raw_user_content,
                            capability=capability_name,
                            config=request_config,
                            attachments=persisted_attachment_records,
                            notebook_references=notebook_references,
                            history_references=history_references,
                            partner_group_references=partner_group_references,
                            question_notebook_references=question_notebook_references,
                            book_references=book_references,
                            reading_references=reading_references,
                            persona=active_persona,
                            memory_references=memory_references,
                            llm_selection=payload.get("llm_selection"),
                        ),
                        "turn_id": turn_id,
                    },
                    **parent_kwargs,
                )

            from deeptutor.services.cognition.microcard_gating import (
                has_explicit_quick_check_request,
            )

            from .fast_path import is_fast_path_eligible, try_run_teaching_fast_path

            _prep_ms = max(0, int(round((time.perf_counter() - _turn_started_at) * 1000.0)))
            _active_reading_mid = _reading_material_id(payload.get("reading_material_id"))
            # Dual-pane reading turns with a mounted material and explicit quick-check
            # requests MUST run through AgentLoop + ReadingCapability + microcard_gating
            # so current/mentioned pages produce real citation pills, grounded trust
            # posture, and structured interactive quick_check cards instead of fast-path
            # single-excerpt plain prose.
            _bypass_fast_path = bool(
                (
                    workspace_mode == WORKSPACE_MODE_READING
                    and _active_reading_mid
                    and not followup_question_context
                    and not side_chat_context
                )
                or _affective_state != "none"
                or bool(active_persona)
                or has_explicit_quick_check_request(raw_user_content)
                or has_explicit_quick_check_request(anchored_user_query)
            )
            _fp_eligible = (
                False
                if _bypass_fast_path
                else is_fast_path_eligible(
                    capability_name=capability_name,
                    workspace_mode=workspace_mode,
                    strict_answer_review=strict_answer_review,
                    visualize=bool(request_config.get("visualize") or payload.get("visualize")),
                    is_regenerate=is_regenerate,
                    is_vague_study_goal=_is_vague_study_goal,
                    attachments=attachments,
                    attachment_records=attachment_records,
                    document_texts=document_texts,
                    prior_images=prior_images,
                    notebook_references=notebook_references,
                    history_references=history_references,
                    book_references=book_references,
                    partner_group_references=partner_group_references,
                    question_notebook_references=question_notebook_references,
                    explicit_kbs=explicit_kbs,
                    cognitive_lens=cognitive_lens,
                    followup_question_context=followup_question_context,
                    side_chat_context=side_chat_context,
                    reading_material_id=_active_reading_mid,
                    reading_viewport=_normalize_reading_viewport(payload.get("reading_viewport")),
                    viewport_has_render=bool(_viewport_has_render),
                    user_query=raw_user_content,
                )
            )
            if _fp_eligible:
                _fp_handled = await try_run_teaching_fast_path(
                    store=self.store,
                    execution=execution,
                    session_id=session_id,
                    turn_id=turn_id,
                    capability_name=capability_name,
                    workspace_mode=workspace_mode,
                    language=turn_lang,
                    turn_lang=turn_lang,
                    raw_user_content=raw_user_content,
                    llm_config=llm_config,
                    persist_user_fn=_persist_user_row_once,
                    branch_parent_explicit=branch_parent_explicit,
                    branch_parent_id=branch_parent_id,
                    publish_event=self._publish_live_event,
                    flush_events=self._flush_buffered_events,
                    transition_execution=lambda ex, st, err="": self._transition_execution(
                        ex, st, err
                    ),
                    turn_started_at=_turn_started_at,
                    prep_ms=_prep_ms,
                    followup_question_context=followup_question_context,
                    side_chat_context=side_chat_context,
                    reading_material_id=_reading_material_id(payload.get("reading_material_id")),
                    reading_viewport=_normalize_reading_viewport(payload.get("reading_viewport")),
                    conversation_history=conversation_history,
                    topic_mastery_level=topic_mastery_signal.level,
                    effective_band=interaction_policy.effective_band,
                    explanation_prompt_block=(
                        explanation_route.prompt_block if explanation_route is not None else ""
                    ),
                    spoiler_gate=_spoiler_gate,
                    expected_answer=_local_sympy_final_answer,
                    effective_pedagogy_for_guard=_effective_pedagogy_for_guard,
                    is_first_problem_turn=_is_first_problem_turn,
                    is_problem_turn=_is_problem_turn,
                    turn_pedagogy_meta=_turn_pedagogy_meta.model_dump(mode="python"),
                    trust_posture_meta=_trust_posture_meta.model_dump(mode="python"),
                )
                if _fp_handled:
                    stream_done_sent = True
                    try:
                        current_usage.reset(usage_token)
                        usage_token = None
                        from deeptutor.runtime.resource_guard import MemoryCriticalError
                        from deeptutor.services.llm.local_concurrency import local_background_slot

                        try:
                            async with local_background_slot(
                                binding=getattr(llm_config, "provider_name", None)
                                or getattr(llm_config, "binding", None),
                                base_url=getattr(llm_config, "effective_url", None)
                                or getattr(llm_config, "base_url", None),
                                skip_on_pressure=True,
                                wait_timeout_s=3.0,
                            ):
                                await self._maybe_generate_session_title(
                                    execution=execution,
                                    session_id=session_id,
                                    ui_language=turn_lang,
                                )
                        except (MemoryCriticalError, TimeoutError, asyncio.TimeoutError):
                            # Never hold the session lease hostage under memory pressure or background contention;
                            # immediately apply the zero-LLM heuristic title fallback so the next turn can proceed.
                            await self._maybe_generate_session_title(
                                execution=execution,
                                session_id=session_id,
                                ui_language=turn_lang,
                                allow_llm=False,
                            )
                    except Exception:
                        logger.warning(
                            "Session title generation failed for fast-path turn %s",
                            turn_id,
                            exc_info=True,
                        )
                    await self._flush_buffered_events(execution)
                    return

            if (
                _should_run_reference
                and not is_regenerate
                and not _turn_is_local
                and not _is_step_scaffold_or_known
                and reference_task is None
            ):
                from deeptutor.services.practice.tutor_guard import solve_reference_solution

                reference_task = asyncio.create_task(
                    solve_reference_solution(
                        raw_user_content,
                        language=turn_lang,
                        image_data_url=_first_img_data_url,
                        extracted_text=_attachment_extracted_text,
                    )
                )

            # Resolve this after the turn limit, including a follow-up to a hint.
            answer_bands = _format_answer_bands(
                has_material=bool(
                    payload.get("knowledge_bases") or book_references or reading_references
                ),
                user_text=raw_user_content,
                language=turn_lang,
                resolved_reply_scope=_reply_scope,
                strict_lock=_strict_lock_problem_guard,
                enable_details_fold=interaction_policy.enable_answer_bands_details_fold,
                suppress_all=(
                    interaction_policy.effective_band == "research_pro"
                    or material_kind == "paper"
                    or is_page_lookup_stage1
                ),
            )
            if answer_bands:
                sidebar_system_context = (
                    sidebar_system_context + "\n\n" + answer_bands
                    if sidebar_system_context
                    else answer_bands
                )

            # SQLite returns integer rowids; PocketBase returns its string
            # record ids. Both are opaque to this layer — they only flow into
            # ``parent_message_id`` chaining and the DONE reconcile metadata.
            new_user_message_id: int | str | None = await _persist_user_row_once()
            # Pin once before streaming. A concurrent branch edit must not
            # change the parent chosen by the cancellation path.
            if new_user_message_id is not None:
                assistant_parent = new_user_message_id
            elif branch_parent_explicit:
                assistant_parent = branch_parent_id
            elif is_regenerate and payload.get("regenerated_from_message_id") is not None:
                assistant_parent = payload["regenerated_from_message_id"]
            elif _session_messages:
                assistant_parent = _session_messages[-1].get("id")

            # P0-5: On feynman_invite warm-up turns, drop auto-rendered ephemeral
            # viewport page screenshots (preserve any user-submitted attachments)
            # so warm-ups stay fast without heavy vision encoding overhead.
            effective_attachments = attachments
            if _pedagogy_stage == "feynman_invite":
                ephemeral_vp_ids = {
                    str(r.get("id") or "")
                    for r in attachment_records
                    if isinstance(r, dict) and r.get("ephemeral_viewport")
                }
                if ephemeral_vp_ids:
                    effective_attachments = [
                        a
                        for a in attachments
                        if str(getattr(a, "id", "") or "") not in ephemeral_vp_ids
                    ]

            if step_question:
                from .scaffold_followup import scaffold_turn_message

                effective_user_message = scaffold_turn_message(
                    effective_user_message, step_question, turn_lang
                )
            context = UnifiedContext(
                session_id=session_id,
                user_message=effective_user_message,
                conversation_history=conversation_history,
                enabled_tools=_tools_for_search_scope(payload.get("tools"), scope_payload),
                # Selected-text tutoring must stay isolated from global
                # memory and every other auto-mounted built-in.
                allowed_builtin_tools=[] if side_chat_context else None,
                active_capability=payload.get("capability"),
                knowledge_bases=payload.get("knowledge_bases", []),
                attachments=effective_attachments,
                config_overrides=request_config,
                language=turn_lang,
                memory_context=memory_context,
                learning_journal_context=learning_journal_context,
                persona_context=persona_context,
                sidebar_context=sidebar_system_context,
                skills_manifest=skills_manifest,
                source_manifest=source_manifest_text,
                runtime=TurnRuntimeContext(
                    model_history=getattr(history_result, "model_history", None),
                    previous_model_turn=getattr(history_result, "previous_model_turn", None),
                    previous_user_turn_at=getattr(history_result, "previous_user_turn_at", 0),
                    turn_id=turn_id,
                    wait_for_user_reply=_wait_for_user_reply,
                    drain_user_inputs=inbox.drain,
                    subagent_consult_budget=payload.get("subagent_consult_budget"),
                    consult_partner_id=payload.get("consult_partner_id"),
                    partner_discussion_group_id=payload.get("partner_discussion_group_id"),
                    answer_by=payload.get("answer_by"),
                    workspace=get_content_workspace_service().create_runtime_context(
                        capability=capability_name,
                        session_id=session_id,
                        turn_id=turn_id,
                        workspace_id=payload.get("_content_workspace_id"),
                        instructions=payload.get("_workspace_instructions"),
                    ),
                ),
                metadata={
                    "conversation_summary": history_result.conversation_summary,
                    "conversation_context_text": conversation_context_text,
                    "history_token_count": history_result.token_count,
                    "history_budget": history_result.budget,
                    "reply_language_fixed": bool(payload.get("_reply_language_fixed")),
                    "reply_language": turn_lang,
                    "turn_id": turn_id,
                    "question_followup_context": followup_question_context or {},
                    "side_chat_context": side_chat_context or {},
                    "notebook_references": notebook_references,
                    "history_references": history_references,
                    "partner_group_references": partner_group_references,
                    "question_notebook_references": question_notebook_references,
                    "book_references": book_references,
                    "course_id": str(payload.get("course_id") or ""),
                    "course_conventions": str(payload.get("course_conventions") or ""),
                    "reading_references": reading_references,
                    # Which of this turn's knowledge bases the learner picked
                    # versus which arrived by inheritance; "已选资料" reads it.
                    "explicit_knowledge_bases": explicit_kbs,
                    "inherited_knowledge_base": inherited_kb,
                    "has_user_attachments": has_user_attachments,
                    "fresh_source_ids": _fresh_source_ids if is_chat_capability else [],
                    "strict_answer_review": strict_answer_review,
                    "data_saver_mode": data_saver_mode,
                    "guidance_policy": effective_guidance_policy,
                    "auto_reading_action": bool(payload.get("_auto_reading_action")),
                    "reading_breakdown": payload.get("_reading_breakdown"),
                    # The turn's retrieval window rides along so the agent
                    # loop's pre-seed search can honour it too. Without this the
                    # scope only reached explicit ``rag`` tool calls, and the
                    # automatic "retrieve before reasoning" step still pulled
                    # whole-book passages into the prompt.
                    **(
                        {"search_scope": scope_payload}
                        if isinstance(scope_payload, dict) and scope_payload
                        else {}
                    ),
                    **(
                        {"pedagogy_policy_base": pedagogy_policy_base}
                        if pedagogy_policy_base
                        else {}
                    ),
                    "effective_pedagogy": _effective_pedagogy_for_guard,
                    "pedagogy_stage": _pedagogy_stage,
                    "affective_state": _affective_state,
                    "plain_talk_mode": _plain_talk_mode,
                    "reply_scope": _reply_scope,
                    "group_step_language": (
                        turn_lang
                        if _reply_scope == "hint" and not _strict_lock_problem_guard
                        else ""
                    ),
                    **(
                        {"feynman_origin_question": feynman_origin_question}
                        if feynman_origin_question
                        else {}
                    ),
                    "cognitive_lens": cognitive_lens,
                    "explanation_move": effective_explanation_move,
                    "is_page_lookup_stage1": is_page_lookup_stage1,
                    "preserve_scaffolds_in_grounded_review": (
                        interaction_policy.preserve_scaffolds_in_grounded_review
                    ),
                    "skip_answer_review": _skip_answer_review,
                    "turn_pedagogy_meta": _turn_pedagogy_meta.model_dump(mode="python"),
                    "trust_posture_meta": _trust_posture_meta.model_dump(mode="python"),
                    "memory_references": memory_references,
                    **(
                        {"turn_pedagogy_snapshot": "\n\n".join(turn_pedagogy_parts)}
                        if turn_pedagogy_parts
                        else {}
                    ),
                    "mastery_path_id": _mastery_path_id(payload.get("mastery_path_id")),
                    "mastery_mode": workspace_mode == WORKSPACE_MODE_MASTERY,
                    # What this conversation is doing. It picks the tutor's
                    # prompt block and decides which tools will run, so it has
                    # to reach the turn context, not just the payload. Raw:
                    # "never recorded" is a distinct state from any mode.
                    "mastery_session_mode": payload.get("mastery_session_mode"),
                    # The ruling this turn opened with, when it opened with one.
                    # The tutor reads it as a seed rather than grading again.
                    "mastery_card_grade": mastery_card_grade or {},
                    "mastery_card_rejection": mastery_card_rejection or {},
                    # The question this turn opened by dropping, if it did.
                    "mastery_card_skip": mastery_card_skip or {},
                    # Whether the message is a pick on the open card at all,
                    # graded or not: "A" is an answer, not something to search.
                    "mastery_card_answered": workspace_mode == WORKSPACE_MODE_MASTERY
                    and bool(payload.get("mastery_answer")),
                    # The exact card this turn is answering, so mastery_assess
                    # resolves a choice label only against that interaction.
                    "mastery_card_answer_question_id": str(
                        (payload.get("mastery_answer") or {}).get("question_id") or ""
                    ).strip(),
                    "mastery_path_lease_managed": mastery_lease_managed,
                    # Immersive reading: the open material activates the reading
                    # capability and binds its tools; the viewport tells the
                    # model where the user is actually looking.
                    "note_document_id": payload.get("note_document_id"),
                    "note_generation": payload.get("note_generation") or {},
                    # What this conversation is authoring, for the creator
                    # loop extension (deeptutor.capabilities.creator). Empty
                    # string, like every other turn-kind flag here, means
                    # "not active" rather than absent.
                    "create_target": payload.get("create_target") or "",
                    "reading_material_id": _reading_material_id(payload.get("reading_material_id")),
                    "reading_material_revision": _reading_material_revision(
                        payload.get("reading_material_revision")
                    ),
                    "reading_workspace_id": _reading_workspace_id(
                        payload.get("reading_workspace_id")
                    ),
                    "immersive_reading_mode": workspace_mode == WORKSPACE_MODE_READING,
                    "reading_viewport": _normalize_reading_viewport(
                        payload.get("reading_viewport")
                    ),
                    "book_context": book_context,
                    "book_context_warnings": book_context_result.warnings,
                    "question_bank_context": question_bank_context,
                    "memory_context": memory_context,
                    "active_persona": active_persona,
                    "llm_selection": payload.get("llm_selection") or {},
                    "llm_model": str(getattr(llm_config, "model", "") or ""),
                    "llm_provider": str(getattr(llm_config, "provider_name", "") or ""),
                    "llm_reasoning_effort": str(getattr(llm_config, "reasoning_effort", "") or ""),
                    "capability_route": payload.get("capability_route"),
                    # Per-turn full-text payload for read_source. Empty when
                    # the manifest is empty (non-chat capabilities, or chat
                    # turns with no attached sources). Consumed by the chat
                    # pipeline's tool kwargs injector, and — a non-empty value
                    # here specifically — by the explore_context pre-pass.
                    "source_index": source_index,
                    # A mastery topic's materials, read on demand by the
                    # tutor's own read_source calls (see
                    # ``MasteryLoopCapability.augment_kwargs``). Kept separate
                    # from ``source_index`` so topic materials never trigger
                    # explore_context's forced pre-pass.
                    "mastery_topic_source_index": {
                        **mastery_topic_source_index,
                        **getattr(history_result, "history_sources", {}),
                    },
                },
            )

            from deeptutor.services.llm.local_concurrency import local_foreground_scope

            if workspace_mode == WORKSPACE_MODE_READING:
                context.extension("reading")["viewport_has_render"] = bool(
                    _viewport_has_render and _pedagogy_stage != "feynman_invite"
                )
            _prep_ms = max(0, int(round((time.perf_counter() - _turn_started_at) * 1000.0)))
            _turn_latency_ext = context.extension("turn_latency")
            _turn_latency_ext.setdefault("schema", "lucern.turn_latency.v1")
            _turn_latency_ext["prep_ms"] = _prep_ms

            pending_done_event: StreamEvent | None = None
            _pace_meta_filter = PaceMetaStreamFilter(hold_chars=160)
            _turn_stream_started_at = time.perf_counter()
            _turn_first_token_at: float | None = None
            _turn_first_visible_token_at: float | None = None
            _turn_had_sources = bool(
                active_mat_id
                or reading_references
                or book_references
                or explicit_kbs
                or inherited_kb
            )
            _turn_source_locators = sum(
                len(r.get("locators") or []) for r in reading_references if isinstance(r, dict)
            )
            _seen_tool_locators: set[tuple[str, int]] = set()
            from deeptutor.core.stream_cleanup import owned_stream

            async with (
                local_foreground_scope(
                    binding=getattr(llm_config, "provider_name", None)
                    or getattr(llm_config, "binding", None),
                    base_url=getattr(llm_config, "effective_url", None)
                    or getattr(llm_config, "base_url", None),
                ),
                owned_stream(self.turn_engine.execute(context)) as events,
            ):
                async for event in events:
                    if (
                        execution.cancel_requested
                        or execution.shutdown_requested
                        or execution.lease_lost
                    ):
                        raise asyncio.CancelledError
                    if event.type == StreamEventType.SESSION:
                        continue
                    failure = terminal_failure_metadata(event.type.value, event.metadata)
                    if failure is not None:
                        event.content, event.metadata = localized_terminal(
                            event.type.value, turn_lang, failure
                        )
                    if (
                        _spoiler_gate is not None
                        and not _strict_lock_problem_guard
                        and _reply_scope != "hint"
                        and (
                            context.metadata.get("effective_pedagogy") == "direct"
                            or (
                                isinstance(context.metadata.get("turn_pedagogy_meta"), dict)
                                and context.metadata["turn_pedagogy_meta"].get("stage") == "direct"
                            )
                        )
                    ):
                        # Stage-2 arbitration (e.g. brief_page_answer / page_lookup) downgraded
                        # effective_pedagogy to "direct" after pre_loop(): bypass spoiler gate.
                        _flushed_held = _spoiler_gate._buffer.getvalue()[
                            _spoiler_gate.emitted_len :
                        ]
                        if _flushed_held:
                            _clean_held = _pace_meta_filter.feed(_flushed_held)
                            if _clean_held:
                                _held_ev = StreamEvent(
                                    type=StreamEventType.CONTENT,
                                    content=_clean_held,
                                    source=_last_content_source or capability_name,
                                    metadata=_last_content_meta
                                    or {"call_kind": "llm_final_response"},
                                )
                                if _turn_first_visible_token_at is None and _clean_held.strip():
                                    _turn_first_visible_token_at = time.perf_counter()
                                _held_payload = await self._publish_live_event(execution, _held_ev)
                                assistant_events.append(_held_payload)
                        _spoiler_gate = None
                        _effective_pedagogy_for_guard = "direct"
                        _is_problem_turn = False
                    if event.type == StreamEventType.SOURCES and (event.metadata or {}).get(
                        "sources"
                    ):
                        from deeptutor.agents.loop.answer_review import (
                            extract_physical_page_from_source,
                        )

                        _turn_had_sources = True
                        _ev_sources = (event.metadata or {}).get("sources") or []
                        if isinstance(_ev_sources, list):
                            for _src in _ev_sources:
                                if isinstance(_src, dict):
                                    _src_mat = str(
                                        _src.get("material_id")
                                        or _src.get("source_document_id")
                                        or _src.get("doc_id")
                                        or _src.get("kb_name")
                                        or ""
                                    )
                                    _src_page = extract_physical_page_from_source(_src)
                                    if _src_page is not None:
                                        _key = (_src_mat, _src_page)
                                        if _key not in _seen_tool_locators:
                                            _seen_tool_locators.add(_key)
                                            _turn_source_locators += 1
                                        continue
                                _turn_source_locators += 1
                    elif event.type == StreamEventType.TOOL_RESULT:
                        _tm = (event.metadata or {}).get("tool_metadata")
                        if (
                            isinstance(_tm, dict)
                            and isinstance(_tm.get("locators"), list)
                            and not _tm.get("scanned_pdf_no_text_layer")
                        ):
                            _tm_mat = str(_tm.get("material_id") or active_mat_id or "")
                            for _loc in _tm["locators"]:
                                if (
                                    isinstance(_loc, int)
                                    and not isinstance(_loc, bool)
                                    and _loc >= 1
                                ):
                                    _turn_had_sources = True
                                    _key = (_tm_mat, _loc)
                                    if _key not in _seen_tool_locators:
                                        _seen_tool_locators.add(_key)
                                        _turn_source_locators += 1
                    if event.type == StreamEventType.DONE:
                        pending_done_event = event
                        if event.metadata.get("usage_summary"):
                            assistant_events.append(event.to_dict())
                        capability_route = payload.get("capability_route")
                        if isinstance(capability_route, dict):
                            pending_done_event.metadata = {
                                **pending_done_event.metadata,
                                "capability_route": dict(capability_route),
                            }
                        continue
                    _settle_answer_round(event, content_segments)
                    _capture_this = _should_capture_assistant_content(event)
                    _raw_ev_content = event.content
                    if (
                        _capture_this
                        and _turn_first_token_at is None
                        and (_raw_ev_content or "").strip()
                    ):
                        _turn_first_token_at = time.perf_counter()
                    _raw_ev_call_id = (event.metadata or {}).get("call_id")
                    # Suppress raw reasoning/thinking tokens from live WS & public events while
                    # StreamingSpoilerGate is active so <think> chains never leak the final answer.
                    if _spoiler_gate is not None and event.type == StreamEventType.THINKING:
                        continue
                    # Progress and tool events can arrive between adjacent answer
                    # chunks. Leave the gate's lookahead in place through them.
                    if _capture_this and _spoiler_gate is not None:
                        _last_content_meta = dict(event.metadata or {})
                        _last_content_source = str(event.source or capability_name or "")
                        _live_exp = _local_sympy_final_answer
                        if (
                            reference_task is not None
                            and reference_task.done()
                            and not reference_task.cancelled()
                            and reference_task.exception() is None
                        ):
                            _live_exp = (
                                str((reference_task.result() or {}).get("final_answer") or "")
                                or _local_sympy_final_answer
                            )
                        _safe_chunk = _spoiler_gate.feed(_raw_ev_content, expected_answer=_live_exp)
                        if not _safe_chunk:
                            content_segments.append(
                                (str(_raw_ev_call_id) if _raw_ev_call_id else None, _raw_ev_content)
                            )
                            for attachment in artifact_attachments(event):
                                if attachment["url"] not in seen_artifact_urls:
                                    seen_artifact_urls.add(attachment["url"])
                                    generated_attachments.append(attachment)
                            continue
                        _clean_chunk = _pace_meta_filter.feed(_safe_chunk)
                        if not _clean_chunk:
                            content_segments.append(
                                (str(_raw_ev_call_id) if _raw_ev_call_id else None, _raw_ev_content)
                            )
                            for attachment in artifact_attachments(event):
                                if attachment["url"] not in seen_artifact_urls:
                                    seen_artifact_urls.add(attachment["url"])
                                    generated_attachments.append(attachment)
                            continue
                        event = StreamEvent(
                            type=event.type,
                            content=_clean_chunk,
                            source=event.source,
                            metadata=dict(event.metadata or {}),
                        )
                    elif _capture_this:
                        _last_content_meta = dict(event.metadata or {})
                        _last_content_source = str(event.source or capability_name or "")
                        _raw_text_ev = str(_raw_ev_content or "")
                        _clean_chunk = _pace_meta_filter.feed(_raw_text_ev)
                        if not _clean_chunk:
                            content_segments.append(
                                (str(_raw_ev_call_id) if _raw_ev_call_id else None, _raw_ev_content)
                            )
                            for attachment in artifact_attachments(event):
                                if attachment["url"] not in seen_artifact_urls:
                                    seen_artifact_urls.add(attachment["url"])
                                    generated_attachments.append(attachment)
                            continue
                        if _clean_chunk != _raw_ev_content:
                            event = StreamEvent(
                                type=event.type,
                                content=_clean_chunk,
                                source=event.source,
                                metadata=dict(event.metadata or {}),
                            )
                    # Stamp the settled body boundary before publication: a
                    # coordinator or a full journal batch may persist it immediately.
                    _stamp_content_offset(
                        {"type": event.type.value, "metadata": event.metadata}, _persisted_answer
                    )
                    if (
                        event.type == StreamEventType.CONTENT
                        and _turn_first_visible_token_at is None
                        and (event.content or "").strip()
                    ):
                        _turn_first_visible_token_at = time.perf_counter()
                    payload_event = await self._publish_live_event(execution, event)
                    if payload_event.get("type") not in {"done", "session"}:
                        assistant_events.append(payload_event)
                    if _capture_this:
                        content_segments.append(
                            (str(_raw_ev_call_id) if _raw_ev_call_id else None, _raw_ev_content)
                        )
                    for attachment in artifact_attachments(event):
                        if attachment["url"] not in seen_artifact_urls:
                            seen_artifact_urls.add(attachment["url"])
                            generated_attachments.append(attachment)

            _spoiler_tail_chunk = ""
            if _spoiler_gate is not None:
                _live_exp_end = _local_sympy_final_answer
                if (
                    reference_task is not None
                    and reference_task.done()
                    and not reference_task.cancelled()
                    and reference_task.exception() is None
                ):
                    _live_exp_end = (
                        str((reference_task.result() or {}).get("final_answer") or "")
                        or _local_sympy_final_answer
                    )
                _spoiler_tail_chunk = _spoiler_gate.flush(expected_answer=_live_exp_end)
            _pace_tail_chunk = (
                _pace_meta_filter.feed(_spoiler_tail_chunk) if _spoiler_tail_chunk else ""
            ) + _pace_meta_filter.flush()
            if _pace_tail_chunk:
                _tail_ev = StreamEvent(
                    type=StreamEventType.CONTENT,
                    content=_pace_tail_chunk,
                    source=_last_content_source or capability_name,
                    metadata=_last_content_meta or {"call_kind": "llm_final_response"},
                )
                if _turn_first_visible_token_at is None and _pace_tail_chunk.strip():
                    _turn_first_visible_token_at = time.perf_counter()
                _tail_payload = await self._publish_live_event(execution, _tail_ev)
                assistant_events.append(_tail_payload)

            if execution.cancel_requested or execution.shutdown_requested or execution.lease_lost:
                raise asyncio.CancelledError
            provider_response_state = normalize_provider_response_state(
                context.runtime.provider_response_state
            )
            assistant_provider_metadata = {
                **(
                    {"provider_response_state": provider_response_state}
                    if provider_response_state
                    else {}
                ),
                **(
                    {"model_turn": context.runtime.model_turn} if context.runtime.model_turn else {}
                ),
            } or None
            if side_chat_context:
                # Persist the identity beside the prompt so a future backfill
                # does not have to parse localized instructions. The preference
                # on the thread remains the canonical anchor.
                source_message_id = side_chat_context.get("quoted_message_id")
                if source_message_id is None and side_chat_context.get("selected_text"):
                    source_message_id = side_chat_context.get("source_message_id")
                if source_message_id is not None:
                    assistant_provider_metadata = assistant_provider_metadata or {}
                    assistant_provider_metadata[SOURCE_MESSAGE_METADATA_KEY] = {
                        "message_id": source_message_id,
                        "role": str(side_chat_context.get("source_message_role") or ""),
                    }

            # A mastery turn may have changed which path it is on
            # (``mastery_switch`` / ``mastery_leave``). The conversation's
            # stored preference already followed it; tell the open client too,
            # so what it shows as "currently mastering" is not the path the
            # turn merely started on.
            await self._publish_mastery_path_change(
                execution,
                capability_name=capability_name,
                started_on=_mastery_path_id(payload.get("mastery_path_id")),
                ended_on=str(context.metadata.get("mastery_path_id") or ""),
                mastery_mode=mastery_lease_managed,
            )
            # …and it may have changed what the conversation is *doing*
            # (``mastery_mode``). Same reason as the path above: the stored
            # preference already followed it, the open client has not.
            await self._publish_mastery_mode_change(
                execution,
                started_in=str(payload.get("mastery_session_mode") or ""),
                ended_in=str(context.metadata.get("mastery_session_mode") or ""),
            )

            # Office binaries the browser cannot render need their text pulled
            # out now, while the files are still on disk, or their preview card
            # opens empty. Skipped on the cancelled path below: that one is
            # already unwinding and must not start new blocking work.
            await fill_preview_text(generated_attachments)
            if execution.cancel_requested or execution.shutdown_requested or execution.lease_lost:
                raise asyncio.CancelledError

            # Persist the accepted answer. Strip any <<pace-meta ...>> tags
            # cleanly and apply CJK Markdown repair before add_message().
            _stripped_answer, _persisted_pace_meta = strip_pace_meta_tags(_persisted_answer())
            _parsed_pace_meta = _persisted_pace_meta or (
                _pace_meta_filter.parsed_meta if _pace_meta_filter is not None else None
            )
            assistant_content = _repair_chinese_emphasis_for_persistence(
                _stripped_answer,
                turn_lang,
            )

            # Finalize turn_pedagogy_meta and trust_posture_meta BEFORE add_message()
            # so SQLite messages.metadata AND DONE.metadata stay 100% consistent.
            _ctx_tpm = (
                dict(context.metadata.get("turn_pedagogy_meta") or {})
                if isinstance(context.metadata.get("turn_pedagogy_meta"), dict)
                else _turn_pedagogy_meta.model_dump(mode="python")
            )
            _final_stage = str(_ctx_tpm.get("stage") or _pedagogy_stage or "direct")
            _apply_pace_meta(_ctx_tpm, _final_stage, _parsed_pace_meta)
            _effective_body_chars = compute_effective_body_chars(assistant_content)
            _one_bite_overflow = bool(
                _effective_body_chars > 450
                and _final_stage in ("one_bite_step", "feynman_diagnose")
            )
            _ctx_tpm["one_bite_overflow"] = _one_bite_overflow
            finalized_turn_pedagogy_meta = TurnPedagogyMeta.model_validate(_ctx_tpm).model_dump(
                mode="python"
            )

            _locator_count, _citation_coverage = extract_citation_signals(
                assistant_content,
                source_locators=_turn_source_locators,
            )
            _epistemic_fallback = bool(
                context.metadata.get("epistemic_fallback_triggered")
                or has_epistemic_fallback_marker(assistant_content)
            )
            _command_safety_applied = detect_risky_commands(assistant_content)
            finalized_trust_posture_meta = compute_trust_posture(
                had_sources=_turn_had_sources,
                locator_count=_locator_count,
                citation_coverage=_citation_coverage,
                active_lens=cognitive_lens,  # type: ignore[arg-type]
                high_risk_domain=lens_high_risk_domain,
                stage=_final_stage,
                epistemic_fallback_triggered=_epistemic_fallback,
                command_safety_applied=_command_safety_applied,
            ).model_dump(mode="python")

            if context.runtime.model_turn and isinstance(
                context.runtime.model_turn.get("messages"), list
            ):
                for _mt_msg in context.runtime.model_turn["messages"]:
                    if (
                        isinstance(_mt_msg, dict)
                        and _mt_msg.get("role") == "assistant"
                        and isinstance(_mt_msg.get("content"), str)
                    ):
                        _mt_clean, _ = strip_pace_meta_tags(_mt_msg["content"])
                        _mt_msg["content"] = _mt_clean

            _visible_ttft_ms = (
                max(1, int(round((_turn_first_visible_token_at - _turn_started_at) * 1000.0)))
                if _turn_first_visible_token_at is not None
                else None
            )
            _total_ms = max(0, int(round((time.perf_counter() - _turn_started_at) * 1000.0)))
            _turn_latency = dict(context.extension("turn_latency"))
            _turn_latency["schema"] = "lucern.turn_latency.v1"
            _turn_latency["prep_ms"] = _prep_ms
            if _visible_ttft_ms is not None:
                _turn_latency["visible_ttft_ms"] = _visible_ttft_ms
            _turn_latency["total_ms"] = _total_ms

            assistant_provider_metadata = {
                **(assistant_provider_metadata or {}),
                **(
                    {"model_turn": context.runtime.model_turn} if context.runtime.model_turn else {}
                ),
                "turn_pedagogy_meta": finalized_turn_pedagogy_meta,
                "trust_posture_meta": finalized_trust_posture_meta,
                "turn_latency": _turn_latency,
            }

            assistant_message_id = await _commit_assistant(
                assistant_content, assistant_provider_metadata
            )
            turn_status, turn_error = _resolve_turn_outcome(
                assistant_events,
                pending_done_event,
            )
            failure_code, retryable = _resolve_turn_failure_metadata(assistant_events)
            if pending_done_event is None:
                pending_done_event = StreamEvent(
                    type=StreamEventType.DONE,
                    source=capability_name,
                    metadata={"status": turn_status},
                )
            else:
                pending_done_event.metadata = {
                    **pending_done_event.metadata,
                    "status": turn_status,
                }
            if turn_status in ("failed", "cancelled"):
                # A custom engine can report failure on DONE alone, or omit
                # the status on DONE after an ERROR. Do not trust its free text.
                pending_done_event.content, pending_done_event.metadata = localized_terminal(
                    "done", turn_lang, pending_done_event.metadata
                )
                if not turn_error:
                    turn_error = failure_text(turn_lang, pending_done_event.metadata)
                    failure_code = pending_done_event.metadata.get("error_code", "")
                    retryable = pending_done_event.metadata.get("retryable", False)
            if failure_code:
                pending_done_event.metadata["error_code"] = failure_code
            if retryable:
                pending_done_event.metadata["retryable"] = True
            # Attach the persisted row ids so the frontend can reconcile its
            # optimistic (negative) message ids with a targeted in-place swap
            # instead of refetching and re-rendering the whole session.
            accepted_user_message_id = new_user_message_id
            if accepted_user_message_id is None and is_regenerate:
                accepted_user_message_id = payload.get("regenerated_from_message_id")
            persisted_ids = {
                key: value
                for key, value in (
                    ("user_message_id", accepted_user_message_id),
                    ("assistant_message_id", assistant_message_id),
                )
                if value
            }
            if persisted_ids:
                pending_done_event.metadata = {**pending_done_event.metadata, **persisted_ids}
            pending_done_event.metadata = {
                **pending_done_event.metadata,
                "turn_pedagogy_meta": finalized_turn_pedagogy_meta,
                "trust_posture_meta": finalized_trust_posture_meta,
                "turn_latency": _turn_latency,
            }
            # Round 67 P0.2 (Q3): Finalize deterministic tutor guard BEFORE publishing `DONE`
            # so `DONE.metadata.turn_guard` and SQLite `practice_turn_reference_solutions` are
            # ready with 0ms race when streaming stops!
            if (
                turn_status == "completed"
                and _is_problem_turn
                and getattr(self.store, "db_path", None)
            ):
                try:
                    from deeptutor.services.practice.tutor_guard import finalize_turn_tutor_guard

                    if reference_task is not None and not reference_task.done():
                        try:
                            await asyncio.wait_for(asyncio.shield(reference_task), timeout=0.9)
                        except Exception:  # noqa: BLE001
                            pass
                    _ref_ready = reference_task is None or (
                        reference_task.done()
                        and not reference_task.cancelled()
                        and reference_task.exception() is None
                    )
                    if _ref_ready or (_spoiler_gate is not None and _spoiler_gate.tripped):
                        _inline_ref = (
                            reference_task.result()
                            if (reference_task is not None and _ref_ready)
                            else (
                                {"final_answer": _local_sympy_final_answer}
                                if _local_sympy_final_answer
                                else {}
                            )
                        )
                        _inline_guard = await finalize_turn_tutor_guard(
                            Path(self.store.db_path),
                            turn_id=turn_id,
                            session_id=session_id,
                            assistant_message_id=int(assistant_message_id)
                            if assistant_message_id
                            else None,
                            user_prompt=raw_user_content,
                            assistant_answer=assistant_content,
                            pedagogy_mode=_effective_pedagogy_for_guard,
                            is_first_turn=_is_first_problem_turn,
                            ref_sol=_inline_ref,
                            material_id=active_mat_id,
                            language=turn_lang,
                            allow_llm_judge=False,
                            forced_fold_offset=(
                                _spoiler_gate.trip_offset
                                if (_spoiler_gate is not None and _spoiler_gate.tripped)
                                else None
                            ),
                            guidance_policy=effective_guidance_policy,
                            requested_step=_reply_scope == "hint",
                        )
                        _inline_ref_sol = _inline_guard.get("reference_solution")
                        _guard_finalized_inline = _ref_ready
                        _guard_consistency = str(
                            _inline_guard.get("tutor_consistency") or "unchecked"
                        )
                        _updated_trust = compute_trust_posture(
                            had_sources=_turn_had_sources,
                            locator_count=int(
                                finalized_trust_posture_meta.get("locator_count") or 0
                            ),
                            citation_coverage=finalized_trust_posture_meta.get("citation_coverage"),
                            active_lens=cognitive_lens,  # type: ignore[arg-type]
                            high_risk_domain=lens_high_risk_domain,
                            stage=_final_stage,
                            epistemic_fallback_triggered=bool(
                                finalized_trust_posture_meta.get("epistemic_fallback_triggered")
                            ),
                            tutor_consistency=_guard_consistency,
                            consistency_warning=str(
                                _inline_guard.get("consistency_warning")
                                or (
                                    "Tutor response consistency check flagged a mismatch."
                                    if _guard_consistency == "mismatch"
                                    else ""
                                )
                            ),
                            command_safety_applied=bool(
                                finalized_trust_posture_meta.get("command_safety_applied")
                            ),
                        ).model_dump(mode="python")
                        if assistant_message_id:
                            _meta_updater = getattr(self.store, "update_message_metadata", None)
                            if callable(_meta_updater):
                                await _meta_updater(
                                    session_id,
                                    int(assistant_message_id),
                                    {"trust_posture_meta": _updated_trust},
                                )
                        pending_done_event.metadata = {
                            **pending_done_event.metadata,
                            "trust_posture_meta": _updated_trust,
                            "turn_guard": {
                                "turn_id": turn_id,
                                "session_id": session_id,
                                "assistant_message_id": int(assistant_message_id)
                                if assistant_message_id
                                else None,
                                "pedagogy_mode": _inline_guard["pedagogy_mode"],
                                "is_first_turn": _inline_guard["is_first_turn"],
                                "student_tried_first": False,
                                "leaked": _inline_guard["leaked"],
                                "leak_fold_char_offset": _inline_guard["leak_fold_char_offset"],
                                "followup_question": _inline_guard["followup_question"],
                                "tutor_consistency": _inline_guard["tutor_consistency"],
                                "student_attempt_graded": False,
                                "student_attempt_correct": None,
                                "knowledge_point": str(
                                    (_inline_ref_sol or {}).get("knowledge_point") or ""
                                ),
                                **(
                                    {"full_content": assistant_content}
                                    if _inline_guard["leaked"]
                                    else {}
                                ),
                            },
                        }
                except Exception:  # noqa: BLE001
                    logger.debug("Inline pre-DONE tutor guard skipped", exc_info=True)

            # Commit all non-terminal events and the terminal row before DONE
            # becomes visible. The DONE envelope itself is then appended and
            # synchronously flushed, so a reconnect can never observe a
            # terminal row with a missing durable event prefix.
            await self._flush_buffered_events(execution)
            transitioned = await self._transition_execution(
                execution,
                turn_status,
                turn_error,
                failure_code=failure_code,
                retryable=retryable,
            )
            if not transitioned:
                execution.lease_lost = True
                raise asyncio.CancelledError
            # Desktop quit can arrive the moment a subscriber sees DONE.
            execution.settling_usage = True
            # Refresh total_ms right before publishing DONE & logging breakdown.
            _total_ms = max(0, int(round((time.perf_counter() - _turn_started_at) * 1000.0)))
            _turn_latency["total_ms"] = _total_ms
            pending_done_event.metadata = {
                **pending_done_event.metadata,
                "turn_latency": dict(_turn_latency),
            }
            logger.info(
                "turn_latency_breakdown session_id=%s turn_id=%s latency=%s",
                session_id,
                turn_id,
                json.dumps(_turn_latency, ensure_ascii=False, sort_keys=True),
            )
            await self._publish_live_event(execution, pending_done_event)
            stream_done_sent = True
            await self._flush_buffered_events(execution)
            if not is_regenerate and turn_status == "completed":
                # WP-A4: Real local-only Beta Telemetry v2 instrumentation (zero PII / zero network upload).
                try:
                    _ttft_ms = (
                        _visible_ttft_ms
                        if _visible_ttft_ms is not None
                        else (
                            max(
                                1,
                                int(
                                    round((_turn_first_token_at - _turn_stream_started_at) * 1000.0)
                                ),
                            )
                            if _turn_first_token_at is not None
                            else None
                        )
                    )
                    _usage_meta = (
                        (pending_done_event.metadata or {}).get("usage_summary")
                        if pending_done_event is not None
                        else None
                    )
                    _llm_calls = 1
                    _cost_cny_cents: int | None = None
                    if isinstance(_usage_meta, dict):
                        _calls_val = (
                            _usage_meta.get("total_calls")
                            or _usage_meta.get("call_count")
                            or _usage_meta.get("calls")
                        )
                        if isinstance(_calls_val, int) and _calls_val >= 1:
                            _llm_calls = min(20, _calls_val)
                        _usd = _usage_meta.get("estimated_cost_usd")
                        if not isinstance(_usd, (int, float)):
                            # Sum per-call billing snapshots emitted by summarize_calls()
                            _call_details = _usage_meta.get("call_details")
                            if isinstance(_call_details, list):
                                _sum_usd = 0.0
                                _has_billing = False
                                for _cd in _call_details:
                                    if not isinstance(_cd, dict):
                                        continue
                                    _bill = _cd.get("billing")
                                    if isinstance(_bill, dict):
                                        _cval = _bill.get("estimated_cost_usd")
                                        if not isinstance(_cval, (int, float)):
                                            _cval = _bill.get("cost_usd")
                                        if isinstance(_cval, (int, float)) and _cval >= 0:
                                            _sum_usd += float(_cval)
                                            _has_billing = True
                                if _has_billing:
                                    _usd = _sum_usd
                        if isinstance(_usd, (int, float)) and _usd >= 0:
                            _cost_cny_cents = max(0, int(round(float(_usd) * 725.0)))
                    _meta_tel: dict[str, Any] = {
                        "surface": "reading"
                        if workspace_mode == WORKSPACE_MODE_READING
                        else "chat",
                        "turn_llm_calls": _llm_calls,
                    }
                    if _ttft_ms is not None:
                        _meta_tel["ttft_ms"] = _ttft_ms
                    if _cost_cny_cents is not None:
                        _meta_tel["estimated_cost_cny_cents"] = _cost_cny_cents
                    for _lat_key in (
                        "prep_ms",
                        "visible_ttft_ms",
                        "total_ms",
                        "explore_path",
                        "explore_ms",
                        "model_stream_ms",
                        "answer_review_mode",
                        "answer_review_ms",
                        "read_source_calls",
                    ):
                        _lat_val = _turn_latency.get(_lat_key)
                        if _lat_val is not None and _lat_val != "":
                            _meta_tel[_lat_key] = _lat_val

                    def _emit_turn_beta_telemetry() -> None:
                        from deeptutor.services.settings.beta_telemetry import record_beta_event

                        record_beta_event(
                            "grounded_qa_turn",
                            elapsed_ms=_ttft_ms,
                            status_code="ok",
                            meta=_meta_tel,
                        )
                        if _turn_had_sources:
                            record_beta_event(
                                "first_grounded_qa_completed",
                                elapsed_ms=_ttft_ms,
                                status_code="ok",
                                meta={"surface": _meta_tel["surface"]},
                            )
                        if _one_bite_overflow:
                            record_beta_event(
                                "one_bite_overflow",
                                status_code="ok",
                                meta={
                                    "surface": _meta_tel["surface"],
                                    "cognitive_band": interaction_policy.effective_band,
                                    "effective_body_chars": _effective_body_chars,
                                },
                            )

                    asyncio.create_task(asyncio.to_thread(_emit_turn_beta_telemetry))
                except Exception:  # noqa: BLE001
                    logger.debug("Turn beta telemetry skipped", exc_info=True)
                # Round 65 P0.3 + Round 66 P0.2 + Round 67 P0.2: Spawn post-turn guard/draft BEFORE
                # awaiting session title generation so title LLM latency never delays learning state!
                if (
                    (capability_name or "")
                    in {
                        "",
                        "chat",
                        "immersive_reading",
                        "deep_question",
                        "video_lesson",
                        "mastery_path",
                    }
                    and getattr(self.store, "db_path", None)
                    and (
                        _is_problem_turn
                        or _can_check_followup
                        or len(assistant_content.strip()) >= 120
                    )
                ):
                    try:
                        from deeptutor.services.practice.closed_loop_engine import (
                            auto_draft_staged_cards_from_turn,
                        )
                        from deeptutor.services.practice.tutor_guard import (
                            evaluate_student_followup_attempt,
                            finalize_turn_tutor_guard,
                        )

                        _vp_post = _normalize_reading_viewport(payload.get("reading_viewport"))
                        _loc_post = int(
                            (_vp_post.get("locator") or _vp_post.get("page") or 0)
                            if isinstance(_vp_post, dict)
                            else 0
                        )
                        _post_db = Path(self.store.db_path)
                        _post_mat_id = str(
                            _reading_material_id(payload.get("reading_material_id")) or ""
                        )
                        _post_msg_id = int(assistant_message_id) if assistant_message_id else None

                        async def _run_post_turn_guard_and_draft() -> None:
                            from deeptutor.runtime.resource_guard import MemoryCriticalError
                            from deeptutor.services.llm.local_concurrency import (
                                local_background_slot,
                            )

                            try:
                                async with local_background_slot(
                                    binding=getattr(llm_config, "provider_name", None)
                                    or getattr(llm_config, "binding", None),
                                    base_url=getattr(llm_config, "effective_url", None)
                                    or getattr(llm_config, "base_url", None),
                                    skip_on_pressure=True,
                                    wait_timeout_s=15.0,
                                ):
                                    ref_sol = _inline_ref_sol
                                    if _is_problem_turn and not _guard_finalized_inline:
                                        try:
                                            if reference_task is not None:
                                                ref_sol = await reference_task
                                            elif defer_local_reference and ref_sol is None:
                                                ref_sol = await solve_reference_solution(
                                                    raw_user_content,
                                                    language=turn_lang,
                                                    image_data_url=_first_img_data_url,
                                                    extracted_text=_attachment_extracted_text,
                                                )
                                            guard_out = await finalize_turn_tutor_guard(
                                                _post_db,
                                                turn_id=turn_id,
                                                session_id=session_id,
                                                assistant_message_id=_post_msg_id,
                                                user_prompt=raw_user_content,
                                                assistant_answer=assistant_content,
                                                pedagogy_mode=_effective_pedagogy_for_guard,
                                                is_first_turn=_is_first_problem_turn,
                                                ref_sol=ref_sol,
                                                material_id=_post_mat_id,
                                                language=turn_lang,
                                                allow_llm_judge=False,
                                                forced_fold_offset=(
                                                    _spoiler_gate.trip_offset
                                                    if (
                                                        _spoiler_gate is not None
                                                        and _spoiler_gate.tripped
                                                    )
                                                    else None
                                                ),
                                                guidance_policy=effective_guidance_policy,
                                                requested_step=_reply_scope == "hint",
                                            )
                                            ref_sol = guard_out.get("reference_solution")
                                        except Exception:  # noqa: BLE001
                                            logger.debug(
                                                "Post-turn runtime tutor guard failed",
                                                exc_info=True,
                                            )
                                    # WP-11 LLM Call Budget Gate: disable implicit per-turn
                                    # flashcard auto-drafting by default so ordinary chat
                                    # turns stay within 1-2 LLM calls. Users still draft
                                    # cards explicitly via UI actions or by opting into
                                    # DEEPTUTOR_AUTO_DRAFT_PER_TURN=1.
                                    _auto_draft_opt_in = os.getenv(
                                        "DEEPTUTOR_AUTO_DRAFT_PER_TURN", ""
                                    ).strip().lower() in {"1", "true", "yes", "on"}
                                    if (
                                        _auto_draft_opt_in
                                        and len((assistant_content or "").strip()) >= 120
                                    ):
                                        try:
                                            await auto_draft_staged_cards_from_turn(
                                                _post_db,
                                                user_prompt=raw_user_content,
                                                assistant_answer=assistant_content,
                                                session_id=session_id,
                                                turn_id=turn_id,
                                                material_id=_post_mat_id,
                                                locator=_loc_post,
                                                language=turn_lang,
                                                reference_solution=ref_sol,
                                            )
                                        except Exception:  # noqa: BLE001
                                            logger.debug(
                                                "Post-turn staged card auto-draft skipped",
                                                exc_info=True,
                                            )
                                    if _can_check_followup and isinstance(new_user_message_id, int):
                                        try:
                                            await evaluate_student_followup_attempt(
                                                self.store,
                                                session_id=session_id,
                                                user_message_id=new_user_message_id,
                                                student_text=raw_user_content,
                                                turn_id=turn_id,
                                                language=turn_lang,
                                            )
                                        except Exception:  # noqa: BLE001
                                            logger.debug(
                                                "Student follow-up attempt grading skipped",
                                                exc_info=True,
                                            )
                            except (MemoryCriticalError, TimeoutError, asyncio.TimeoutError):
                                logger.debug(
                                    "Post-turn guard/draft deferred due to local memory pressure or slot timeout"
                                )

                        asyncio.create_task(_run_post_turn_guard_and_draft())
                        reference_handed_off = True
                    except Exception:  # noqa: BLE001
                        logger.debug("Post-turn learning pipeline skipped", exc_info=True)
                # Title generation is post-turn metadata. Keep it after DONE
                # so the composer and duration clock stop as soon as the
                # assistant answer is saved; the frontend keeps this socket
                # open briefly so the later ``session_meta`` title update can
                # still arrive.
                try:
                    current_usage.reset(usage_token)
                    usage_token = None
                    from deeptutor.runtime.resource_guard import MemoryCriticalError
                    from deeptutor.services.llm.local_concurrency import local_background_slot

                    try:
                        async with local_background_slot(
                            binding=getattr(llm_config, "provider_name", None)
                            or getattr(llm_config, "binding", None),
                            base_url=getattr(llm_config, "effective_url", None)
                            or getattr(llm_config, "base_url", None),
                            skip_on_pressure=True,
                            wait_timeout_s=3.0,
                        ):
                            await self._maybe_generate_session_title(
                                execution=execution,
                                session_id=session_id,
                                ui_language=turn_lang,
                            )
                    except (MemoryCriticalError, TimeoutError, asyncio.TimeoutError):
                        # Never hold the session lease hostage under memory pressure or background contention;
                        # immediately apply the zero-LLM heuristic title fallback so the next turn can proceed.
                        await self._maybe_generate_session_title(
                            execution=execution,
                            session_id=session_id,
                            ui_language=turn_lang,
                            allow_llm=False,
                        )
                except Exception:
                    # Not debug: this step is the only thing that names a
                    # conversation, and it has no other error surface. Hiding
                    # its failures below the default log level is what let a
                    # broken title path go unnoticed.
                    logger.warning(
                        "Session title generation failed for turn %s", turn_id, exc_info=True
                    )
            # Flush once every terminal/post-turn event (DONE, and the title
            # ``session_meta`` above) has been published, not before: a
            # client that reconnects after this task's ``finally`` pops
            # ``execution`` from ``_executions`` falls back entirely to this
            # persisted backlog, and ``subscribe_turn`` synthesises an
            # id-less DONE when it finds none there -- permanently orphaning
            # the just-persisted assistant reply from that client's
            # reconcile path (it can still see the message after a full
            # session reload, since the row itself is fine; only the
            # targeted in-place swap is unreachable).
            await self._flush_buffered_events(execution)
        except asyncio.CancelledError:
            if execution.lease_lost:
                # The owner can no longer prove it holds the fencing token.
                # Do not publish or persist anything else; leader recovery
                # preserves the shared stream and writes worker_lost.
                raise
            terminal_status = "failed" if execution.shutdown_requested else "cancelled"
            failure_code = "server_shutdown" if execution.shutdown_requested else ""
            retryable = execution.shutdown_requested
            partial_content = _visible_prefix()
            stop_fields = {
                "status": terminal_status,
                "error_code": failure_code,
                "retryable": retryable,
            }
            if partial_content:
                stop_fields["partial_response"] = True
            terminal_error = failure_text(turn_lang, stop_fields)
            if not stream_done_sent:
                await self._publish_live_event(
                    execution,
                    StreamEvent(
                        type=StreamEventType.ERROR,
                        source=capability_name,
                        content=terminal_error,
                        metadata={"turn_terminal": True, **stop_fields},
                    ),
                )
            with contextlib.suppress(Exception):
                await self._flush_buffered_events(execution)
            # Best-effort: persist what the turn already produced (streamed
            # answer text, trace events, generated files) so cancelling a
            # turn does not erase visible work — files the model created are
            # on disk either way and must stay reachable. Shielded because
            # we are already unwinding a cancellation. Every step is
            # suppressed separately so the status update below always runs —
            # a turn left "running" gets mislabelled as a restart orphan.
            if (
                not stream_done_sent
                and assistant_message_id is None
                and (partial_content or generated_attachments or assistant_events)
            ):
                with contextlib.suppress(Exception):
                    assistant_message_id = await asyncio.shield(
                        _commit_assistant(
                            content=partial_content,
                            metadata=(
                                {
                                    **(
                                        {"provider_response_state": provider_response_state}
                                        if provider_response_state
                                        else {}
                                    ),
                                    **(
                                        {"model_turn": context.runtime.model_turn}
                                        if context and context.runtime.model_turn
                                        else {}
                                    ),
                                }
                                or None
                            ),
                        )
                    )
            transitioned = False
            with contextlib.suppress(Exception):
                transitioned = await self._transition_execution(
                    execution,
                    terminal_status,
                    terminal_error,
                    failure_code=failure_code,
                    retryable=retryable,
                )
            if not stream_done_sent and transitioned:
                await self._publish_live_event(
                    execution,
                    StreamEvent(
                        type=StreamEventType.DONE,
                        source=capability_name,
                        metadata=stop_fields,
                    ),
                )
                stream_done_sent = True
                with contextlib.suppress(Exception):
                    await self._flush_buffered_events(execution)
            raise
        except Exception as exc:
            fields = exception_fields(exc)
            failure_code = fields.get("error_code")
            resolved_failure_code = failure_code or "internal_error"
            resolved_retryable = fields.get("retryable", not failure_code)
            fields.update(
                status="failed", error_code=resolved_failure_code, retryable=resolved_retryable
            )
            prefix = _visible_prefix() if not assistant_commit_started else ""
            if prefix:
                fields["partial_response"] = True
            terminal_error = failure_text(turn_lang, fields)
            logger.error(
                "Turn %s failed (%s, code=%s, status=%s, done=%s)",
                turn_id,
                type(exc).__name__,
                resolved_failure_code,
                fields.get("http_status"),
                stream_done_sent,
            )
            if stream_done_sent:
                # Suppress each step separately: a flush failure must not
                # also skip the status update, or the turn stays "running"
                # forever and gets mislabelled as a server-restart orphan.
                with contextlib.suppress(Exception):
                    await self._flush_buffered_events(execution)
                with contextlib.suppress(Exception):
                    await self._transition_execution(
                        execution,
                        "failed",
                        terminal_error,
                        failure_code=resolved_failure_code,
                        retryable=resolved_retryable,
                    )
            else:
                await self._publish_live_event(
                    execution,
                    StreamEvent(
                        type=StreamEventType.ERROR,
                        source=capability_name,
                        content=terminal_error,
                        metadata={"turn_terminal": True, **fields},
                    ),
                )
                with contextlib.suppress(Exception):
                    await self._flush_buffered_events(execution)
                # A custom engine can raise after emitting a visible prefix.
                # Never repeat a failed commit, or persist withheld drafts.
                if prefix:
                    with contextlib.suppress(Exception):
                        assistant_message_id = await _commit_assistant(prefix, None)
                # As with cancellation, a subscriber may resubmit immediately
                # on DONE. Make the fenced terminal row observable first.
                transitioned = await self._transition_execution(
                    execution,
                    "failed",
                    terminal_error,
                    failure_code=resolved_failure_code,
                    retryable=resolved_retryable,
                )
                if transitioned:
                    await self._publish_live_event(
                        execution,
                        StreamEvent(
                            type=StreamEventType.DONE,
                            source=capability_name,
                            metadata=fields,
                        ),
                    )
        finally:
            if reference_task is not None and not reference_handed_off:
                reference_task.cancel()
                await asyncio.gather(reference_task, return_exceptions=True)
            try:
                resource_scope.close()
            finally:
                if usage_token is not None:
                    current_usage.reset(usage_token)
            if execution.flush_task is not None:
                execution.flush_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await execution.flush_task
            # Drop the reply queue first — any in-flight ``submit_user_reply``
            # that finds the queue gone will return ``False`` rather than
            # accumulating on a dead turn.
            self._reply_queues.pop(turn_id, None)
            self._inboxes.pop(turn_id, None)
            if bool(payload.get("mastery_path_lease_managed")):
                from deeptutor.learning.storage import LearningStore

                # By turn, not by the path the turn started on: mastery_switch
                # can move a turn onto a different path mid-flight, and freeing
                # the original id would release someone else's lease while
                # leaking the one this turn actually holds.
                with contextlib.suppress(Exception):
                    await asyncio.shield(
                        asyncio.to_thread(LearningStore().release_leases_for_turn, turn_id)
                    )
            async with self._lock:
                current = self._executions.get(turn_id)
                if current is not None:
                    for subscriber in current.subscribers:
                        with contextlib.suppress(asyncio.QueueFull):
                            subscriber.queue.put_nowait(None)
                    self._executions.pop(turn_id, None)
            coordination_task = execution.coordination_task
            if (
                coordination_task is not None
                and coordination_task is not asyncio.current_task()
                and not coordination_task.done()
            ):
                coordination_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await coordination_task
            if execution.lease is not None and self.coordinator is not None:
                with contextlib.suppress(Exception):
                    await self.coordinator.release_turn(execution.lease)
            # Release turn-owned references here and let Python's generational
            # GC manage ordinary chat allocations. A full gc.collect() in a
            # worker thread still holds the GIL and delays this turn's DONE
            # frame and unrelated streams. Allocation-heavy workers retain
            # their explicit memory-reclamation boundary.


_THEOREM_WORDS_ZH = ("定理", "证明", "命题", "推论", "充分必要", "适用条件", "引理")
_THEOREM_WORDS_EN = ("theorem", "prove", "proof", "lemma", "corollary")


def _format_answer_bands(
    *,
    has_material: bool,
    user_text: str,
    language: str,
    enable_details_fold: bool = True,
    suppress_all: bool = False,
    resolved_reply_scope: str | None = None,
    strict_lock: bool = False,
) -> str:
    """Deterministic per-turn instruction for T12 (原文 / 推导 / 补充 三分).

    Two failures this prevents, both seen in real answers:

    * a textbook quotation, the model's own derivation and general background
      ended up in one undifferentiated block, so a learner could not tell which
      sentence was the book's and which was invented;
    * applying a result hid its assumptions or treated an unstated assumption
      as false. Mentioning a proof is only a cue for this guidance, not a request
      to derive it: the user may be locating a proof or proofreading a passage.

    The markers are plain line-leading tags, so the renderer can band them
    deterministically instead of guessing from prose. A model that ignores the
    instruction degrades to today's output (markers absent = no bands).
    """
    if suppress_all:
        return ""
    text = str(user_text or "")
    lowered = text.lower()
    theorem = any(word in text for word in _THEOREM_WORDS_ZH) or any(
        word in lowered for word in _THEOREM_WORDS_EN
    )
    zh = not str(language or "en").lower().startswith("en")
    from deeptutor.services.cognition.response_scope import solution_with_check, turn_reply_scope

    scope = turn_reply_scope(text) if resolved_reply_scope is None else resolved_reply_scope
    if scope == "hint" and not strict_lock:
        if has_material:
            return (
                "使用题中条件时随句保留真实页码。只有逐字引文才标 [原文]，用自己的话给提示即可。"
                if zh
                else "Keep the page citation with the relevant detail. Reserve [原文] for exact quotations. "
                "Give the hint in your own words."
            )
        return (
            "直接用给出的题目，无需说明教材状态。不要编造 [原文] 标签或页码。"
            if zh
            else "Use the supplied problem without a source-status preamble. Never invent [原文] or page citations."
        )
    if not has_material and not theorem:
        check_solution = solution_with_check(text)
        if scope or check_solution:
            no_book = (
                "未挂载教材时不要编造 [原文] 标签或页码。"
                if zh
                else "Never invent [原文] excerpts or page citations without a book."
            )
            if strict_lock or scope in {"hint", "quiz_only", "brief"} or not check_solution:
                return no_book
            return no_book + (
                "只解这一题。按题设单位推算，代回原条件验算后结束。同一过程只写一次。"
                if zh
                else " Solve only this problem. Preserve the given units. Show the work once, "
                "verify it against the original conditions and stop."
            )
        if not enable_details_fold:
            return (
                "自然短段直接讲解（每段 2–3 句），关键公式用独立 `$$ ... $$` 块并紧随一句白话解释；"
                "未挂载教材时不要编造 `[原文]` 标签或页码。"
                if zh
                else "Explain in natural short paragraphs (2–3 sentences each), placing key equations in standalone `$$ ... $$` blocks with a quick plain-language note. "
                "Never fabricate `[原文]` excerpts or page citations without attached materials."
            )
        return (
            "用自然口语短段直接把核心直觉和结论讲清（每段 2–3 句，不硬塞小标题或套话）；"
            "关键公式用独立 `$$ ... $$` 块配一句白话释义，未挂载教材时不要编造 `[原文]` 标签或页码。"
            "若涉及多步推导或可验证的练习，可把详细演算收进可点开的分步折叠块 "
            "`<details><summary>展开逐步推导</summary>分步过程</details>`，让正文清爽好读。"
            if zh
            else "Lead directly with natural short paragraphs (2–3 sentences each, no boilerplate headings or filler); "
            "put key equations in standalone `$$ ... $$` blocks with a one-line plain note. Never fabricate `[原文]` tags or page citations without attached materials. "
            "When a multi-step derivation or quick self-check helps, tuck the detailed steps into an expandable block "
            "`<details><summary>Show step-by-step walkthrough</summary>step-by-step work</details>` so the main prose stays clean."
        )
    parts: list[str] = []
    if has_material:
        parts.append(
            "回答里如果同时出现三种内容，请分开写：行首标记 [原文] 引出教材原话（保留页码引用）、"
            "[推导] 引出你自己的推导、[补充] 引出背景补充。每个标记单独起一段，标记后直接写内容，"
            "不要为标记单独占一行。同一种内容可以按要点分成多个短段并重复标记，不要为了合并标记堆成长段。"
            "先直接回应所问，需要应用结论时交代与本问对应的适用假设；长回答用少量简短小标题，"
            "每段只讲一个要点，通常不超过三句。"
            "定义式与主要计算式用独立的 $$ 公式块，不要挤在长段中；保留紧邻论断的页码引用。"
            if zh
            else "When an answer mixes three kinds of content, separate them: a paragraph "
            "starting with [原文] for the book's own words (keep the page citation), [推导] "
            "for your derivation, [补充] for background. One marker per paragraph, marker "
            "directly followed by its content. Repeat a marker across short paragraphs when needed; "
            "never force one kind of content into a long paragraph. Answer the actual question first; "
            "when applying a result, state its relevant assumptions. Use a few descriptive headings for longer answers and keep "
            "each paragraph to one idea, normally up to three sentences. Put defining equations "
            "in separate $$ blocks. Keep page citations next to the claims they support."
        )
    if theorem:
        parts.append(
            "按用户实际请求决定讲解范围：只问证明的位置、是否给出或仅作文字校对时，不另加条件清单或推导；"
            "需要解释或证明时，保留回答所需的适用假设与关键步骤。对需要应用的结论，将题设与所引假设对应，"
            "区分已成立、已不成立、尚未核实；未说明不等于不成立，也不能由前提未满足断定结论为假。"
            if zh
            else "Let the user's actual request determine the scope. Locating a proof, checking whether one "
            "is present, or proofreading does not by itself request a conditions list or derivation. "
            "For an explanation or proof request, retain the assumptions and steps needed to answer it. "
            "Match applicable assumptions to the facts supplied: established, contradicted, or unverified. "
            "An unstated premise remains unverified unless other evidence establishes its status; "
            "failure to apply an implication does not establish that its conclusion is false."
        )
    return "\n".join(parts)


def _format_search_scope(scope: Any) -> str:
    """Deterministic per-turn instruction for the T2 retrieval scope."""
    if not isinstance(scope, dict):
        return ""
    kind = str(scope.get("scope") or "").strip().lower()
    page_from = scope.get("page_from")
    page_to = scope.get("page_to")
    if kind == "section" and page_from and page_to:
        # Bounds specify retrieval locations, not section boundaries or how
        # much of the requested answer the visible source can establish.
        pages = str(page_from) if page_from == page_to else f"{page_from}–{page_to}"
        return (
            f"本轮检索范围为 PDF 物理第 {pages} 页。"
            "按实际可见正文判断依据是否充分，缺少回答所需内容时说明具体缺口。"
            f'调用 rag 工具时必须传 scope="section", page_from={page_from}, page_to={page_to}；'
            "除非学习者明确要求扩大范围，否则不要检索其它页；本轮也不要用 web_search 上网补充。"
        )
    if kind == "section":
        return (
            "本轮检索范围：仅当前小节，但请求里没有页码。"
            "调用 rag 时若无法确定页码范围，先向学习者确认小节或页码，不要默认检索整本书；"
            "本轮也不要用 web_search 上网补充。"
        )
    if kind == "selected":
        return (
            "本轮检索范围：只查本轮挂载的知识库与资料，不要扩展到其它书；"
            "挂载内容里没有的就说没有，不要用 web_search 上网补。"
        )
    if kind == "web":
        return (
            "本轮允许联网：需要最新或外部信息时直接调用 web_search，不要只凭记忆作答，"
            "并在回答里标注哪些来自网络。"
            "如果 web_search 失败、被拦截或没有结果，必须在回答开头明确写一句"
            "「本轮允许联网，但外部检索失败/无结果，以下只基于教材」，"
            "然后只用教材内容作答；不要静默给出空答案，也不要假装联网成功。"
        )
    if kind == "book":
        return "本轮检索范围：整本已选教材；本轮也不要用 web_search 上网补充。"
    return ""


WEB_TOOL = "web_search"
"""Built-in tool id that reaches outside the mounted corpus."""


def _tools_for_search_scope(tools: Any, scope: Any) -> Any:
    """Resolve the online tool from the scope the learner picked.

    The scope chip is a promise. 「仅本节 / 本书 / 已选资料」 mean the answer comes
    from what was mounted, so a page-restricted question must not quietly go to
    the web; 「允许联网」 is the learner explicitly asking for that reach, so the
    tool is offered for this turn even when the conversation left it off.

    Keeping this in the executor — next to the scope hint — makes it
    deterministic instead of depending on the model reading prose.
    """
    if not isinstance(scope, dict):
        return tools
    kind = str(scope.get("scope") or "").strip().lower()
    if kind == "web":
        if tools is None:
            return [WEB_TOOL]
        if not isinstance(tools, (list, tuple, set)):
            return tools
        if any(str(tool).strip().lower() == WEB_TOOL for tool in tools):
            return tools
        return [*tools, WEB_TOOL]
    if not isinstance(tools, (list, tuple, set)):
        return tools
    if kind not in {"section", "book", "selected"}:
        return tools
    return [tool for tool in tools if str(tool).strip().lower() != WEB_TOOL]


def _format_reading_reference_precedence(references: Any) -> str:
    """Tell the turn to read the mounted pages first, not re-search the book."""
    if not isinstance(references, (list, tuple)) or not references:
        return ""
    pages: list[int] = []
    for reference in references:
        if not isinstance(reference, dict):
            continue
        for locator in reference.get("locators") or []:
            with contextlib.suppress(TypeError, ValueError):
                page = int(locator)
                if page >= 1:
                    pages.append(page)
    if not pages:
        return ""
    unique = sorted(set(pages))
    shown = "、".join(str(page) for page in unique[:12])
    if len(unique) > 12:
        shown += f" 等 {len(unique)} 页"
    return (
        f"本轮已挂载精读页码（PDF 第 {shown} 页）：先用 read_source 读取这些页的原文再作答，"
        "不要再用 rag 对整本书检索；只有这些页里确实找不到时，才说明缺口并询问是否扩大范围。"
    )
