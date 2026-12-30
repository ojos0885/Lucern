"""Teaching Fast-Path: <50 ms offline prebaked fallback & <1,200 tok direct stream.

Hooked in ``TurnExecutor._run_turn()`` after Stage P0 and pedagogy /
``_is_vague_study_goal`` evaluation, strictly BEFORE Stage P2
``store.add_message(user)`` and ``AgentLoop``.

Invariants:
- NEVER intercepts ``capability_name == "mastery_path"``.
- Never bypasses a monkeypatched ``deeptutor.services.llm.stream``.
- Defers ``store.add_message(user)`` until Entry 3 hit or first visible chunk so
  any fallback to ``AgentLoop`` before the first token creates ZERO duplicate rows.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import logging
import re
import time
from typing import Any

from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.runtime.agentic.think_stream import InlineThinkFilter
import deeptutor.services.llm as _llm_module
from deeptutor.services.llm.exceptions import LLMConfigError
from deeptutor.services.llm.local_concurrency import local_foreground_scope
from deeptutor.services.session._turn_runtime_shared import (
    _VIEWPORT_VISUAL_QUERY_RE,
    PaceMetaStreamFilter,
    _clip_text,
    _repair_chinese_emphasis_for_persistence,
    strip_pace_meta_tags,
)
from deeptutor.services.session.workspace_preferences import WORKSPACE_MODE_READING

logger = logging.getLogger(__name__)

# Captured at import time so monkeypatching `deeptutor.services.llm.stream` in
# tests is never bypassed by offline fallbacks.
_ORIGINAL_STREAM = _llm_module.stream

_FALLBACK_PREBAKED_INTENT_RE = re.compile(
    r"为什么这一步|为什么这么做|干嘛做这步|思路是什么|"
    r"换.*类比|生活类比|通俗解释|举个例子|大白话|"
    r"常见坑|误区|易错|踩坑|直觉|30秒|看懂|"
    r"边界|反例|什么时候不成立|失效|为什么发明|为什么引入|动机|由来|"
    r"\b(?:why\s+this\s+step|analogy|example|why\s+invent|counterexample|boundary|pitfall|mistake|intuition)\b",
    re.IGNORECASE,
)

_DISALLOWED_TOOL_INTENT_RE = re.compile(
    r"web_search|联网|搜索|运行代码|执行代码|\bpython\b|\bshell\b|画图|图表|生成文件|"
    r"跨章|全书|整本书|"
    r"\b(?:run\s+code|execute|plot\s+chart|generate\s+file|web\s+search)\b",
    re.IGNORECASE,
)

_FROZEN_SYSTEM_PREFIX_ZH = (
    "你是 Lucern（澄灯），专注严密推导与直觉内化的个人导师。\n"
    "5 招讲解策略：explain（先用自然大白话点破直觉+1个小数字或生活类比，若类比易误解再顺手补一句日常适用范围+扣回严格定义）、"
    "why_invent（先展示旧工具在何处失效再逼出新概念动机）、distinguish（最小差异正反例对比）、"
    "misconception（零羞耻指出诱人错觉再桥接纠偏）、lookup（极简直答）。\n"
    "格式铁律：行内公式用 `$...$`，独立推导用 `$$...$$`；禁止反引号包公式或装饰性 emoji；"
    "聚焦当前题面或当前页上下文简明作答，不编造未给出的数据或引用。"
)

_FROZEN_SYSTEM_PREFIX_EN = (
    "You are Lucern, a focused tutor for rigorous derivation and intuitive mastery.\n"
    "5-move playbook: explain (plain intuition + 1 small-number/everyday analogy + "
    "one everyday scope note only if the analogy could mislead + formal definition), why_invent (show where prior tool fails first), "
    "distinguish (minimal-difference positive/counterexample pair), misconception (zero-shame refutation + bridge), "
    "lookup (concise direct answer).\n"
    "Format rules: strictly `$...$` inline and `$$...$$` display math; never put math in backticks or use decorative emojis; "
    "stay grounded in the active problem or single-page context without fabricating facts or citations."
)


def _has_configured_llm(llm_config: Any = None) -> bool:
    """Lightweight check whether a usable LLM endpoint/model is configured."""
    cfg = llm_config
    if cfg is None:
        try:
            from deeptutor.services.llm.config import get_llm_config

            cfg = get_llm_config()
        except Exception:
            return False
    if cfg is None:
        return False
    model = str(getattr(cfg, "model", "") or "").strip()
    if not model:
        return False
    binding = (
        str(getattr(cfg, "provider_name", "") or getattr(cfg, "binding", "") or "").strip().lower()
    )
    base_url = str(getattr(cfg, "effective_url", "") or getattr(cfg, "base_url", "") or "").strip()
    if binding in {"ollama", "lm_studio", "llama_cpp", "vllm", "lemonade", "ovms"} or (
        base_url and ("localhost" in base_url or "127.0.0.1" in base_url)
    ):
        return True
    api_key = getattr(cfg, "api_key", None)
    if isinstance(api_key, list):
        return any(bool(str(k or "").strip()) for k in api_key)
    return bool(str(api_key or "").strip())


def _positive_viewport_locator(reading_viewport: Any) -> int:
    if not isinstance(reading_viewport, dict):
        return 0
    raw = reading_viewport.get("locator") or reading_viewport.get("page") or 0
    try:
        locator = int(raw)
    except (TypeError, ValueError):
        return 0
    return locator if locator > 0 else 0


def is_fast_path_eligible(
    *,
    capability_name: str,
    workspace_mode: str,
    strict_answer_review: bool,
    visualize: bool,
    is_regenerate: bool,
    is_vague_study_goal: bool,
    attachments: list[Any] | None,
    attachment_records: list[dict[str, Any]] | None,
    document_texts: list[str] | None,
    prior_images: list[dict[str, Any]] | None,
    notebook_references: list[Any] | None,
    history_references: list[Any] | None,
    book_references: list[Any] | None,
    partner_group_references: list[Any] | None,
    question_notebook_references: list[Any] | None,
    explicit_kbs: list[str] | None,
    cognitive_lens: str | None,
    followup_question_context: dict[str, Any] | None,
    side_chat_context: dict[str, Any] | None,
    reading_material_id: str,
    reading_viewport: Any,
    viewport_has_render: bool,
    user_query: str,
) -> bool:
    """Strict eligibility gate; returns False -> 100% fallback to AgentLoop."""
    cap = str(capability_name or "").strip()
    # Hard lock: NEVER intercept mastery_path.
    if cap == "mastery_path" or cap not in {"", "chat", "immersive_reading"}:
        return False
    if strict_answer_review or visualize or is_regenerate or is_vague_study_goal:
        return False
    if attachments or attachment_records or document_texts or prior_images:
        return False
    if (
        notebook_references
        or history_references
        or book_references
        or partner_group_references
        or question_notebook_references
        or explicit_kbs
    ):
        return False
    if cognitive_lens in {"steelman", "visual_sketch"}:
        return False

    query = str(user_query or "").strip()
    if not query or _DISALLOWED_TOOL_INTENT_RE.search(query):
        return False

    has_followup_or_side = bool(followup_question_context or side_chat_context)
    if has_followup_or_side:
        return True

    if workspace_mode == WORKSPACE_MODE_READING and str(reading_material_id or "").strip():
        from deeptutor.services.llm.model_tier import _MACRO_RE

        locator = _positive_viewport_locator(reading_viewport)
        if locator <= 0:
            return False
        if _MACRO_RE.search(query):
            return False
        if viewport_has_render and _VIEWPORT_VISUAL_QUERY_RE.search(query):
            return False
        return True

    return False


def _load_single_page_excerpt(material_id: str, locator: int, *, max_chars: int = 1500) -> str:
    if not material_id or locator <= 0:
        return ""
    try:
        from deeptutor.reading import ReadingStore

        text = ReadingStore().unit_text(material_id, locator) or ""
        return _clip_text(text.strip(), limit=max_chars)
    except Exception:
        return ""


def _estimate_tokens(text: str) -> int:
    try:
        from deeptutor.runtime.chat_tokenizer import chat_encoding

        enc = chat_encoding(text)
        return len(enc.encode(text))
    except Exception:
        return max(1, (len(text) + 1) // 2)


def _format_recent_turns_compact(history: list[dict[str, Any]], *, max_chars: int = 700) -> str:
    if not history:
        return ""
    recent = [
        m
        for m in history[-6:]
        if str(m.get("role") or "") in {"user", "assistant"} and str(m.get("content") or "").strip()
    ]
    if not recent:
        return ""
    lines: list[str] = []
    spent = 0
    for msg in recent:
        role = "U" if msg.get("role") == "user" else "A"
        snippet = _clip_text(" ".join(str(msg.get("content") or "").split()), limit=180)
        line = f"{role}: {snippet}"
        if spent + len(line) > max_chars and lines:
            break
        lines.append(line)
        spent += len(line) + 1
    return "\n".join(lines)


def build_fast_path_messages(
    *,
    language: str,
    user_query: str,
    followup_question_context: dict[str, Any] | None = None,
    side_chat_context: dict[str, Any] | None = None,
    reading_material_id: str = "",
    reading_viewport: Any = None,
    page_excerpt: str | None = None,
    conversation_history: list[dict[str, Any]] | None = None,
    topic_mastery_level: str = "intermediate",
    effective_band: str = "undergrad_exam",
    explanation_prompt_block: str = "",
) -> list[dict[str, str]]:
    """Assemble <=1,200 tok (frozen ~380 tok system + <=800 tok tail) messages."""
    zh = str(language or "zh").lower().startswith("zh")
    system_prompt = _FROZEN_SYSTEM_PREFIX_ZH if zh else _FROZEN_SYSTEM_PREFIX_EN

    tail_parts: list[str] = []
    cognition = f"[Learner] band={effective_band}; mastery={topic_mastery_level}"[:120]
    tail_parts.append(cognition)
    if explanation_prompt_block:
        tail_parts.append(_clip_text(explanation_prompt_block.strip(), limit=280))

    if followup_question_context:
        q_stem = _clip_text(str(followup_question_context.get("question") or "").strip(), limit=500)
        opts = followup_question_context.get("options") or {}
        opt_str = ""
        if isinstance(opts, dict) and opts:
            opt_str = " | ".join(f"{k}.{v}" for k, v in list(opts.items())[:6] if v)
            opt_str = _clip_text(opt_str, limit=260)
        u_ans = str(followup_question_context.get("user_answer") or "").strip()
        block = f"[Problem]\n{q_stem}"
        if opt_str:
            block += f"\nOptions: {opt_str}"
        if u_ans:
            block += f"\nLearner answer: {u_ans[:120]}"
        tail_parts.append(block)
    elif side_chat_context:
        selected = str(side_chat_context.get("selected_text") or "").strip()
        if selected:
            tail_parts.append(f"[Selected Passage]\n{_clip_text(selected, limit=700)}")
        else:
            conv = side_chat_context.get("conversation_messages") or []
            if conv:
                summary = _format_recent_turns_compact(conv, max_chars=700)
                if summary:
                    tail_parts.append(f"[Parent Context]\n{summary}")
    else:
        locator = _positive_viewport_locator(reading_viewport)
        excerpt = (
            _clip_text(page_excerpt.strip(), limit=1500)
            if page_excerpt is not None
            else _load_single_page_excerpt(reading_material_id, locator, max_chars=1500)
        )
        if excerpt:
            tail_parts.append(f"[Page p.{locator}]\n{excerpt}")

    history_block = _format_recent_turns_compact(conversation_history or [], max_chars=480)
    if history_block:
        tail_parts.append(f"[Recent Turns]\n{history_block}")

    tail_parts.append(f"[User Question]\n{_clip_text(str(user_query or '').strip(), limit=450)}")
    user_payload = "\n\n".join(tail_parts)

    # Enforce <= 1,200 tokens total (~800 tok tail budget) deterministically.
    max_total_tokens = 1200
    sys_tokens = _estimate_tokens(system_prompt)
    tail_budget = max(250, max_total_tokens - sys_tokens)
    while _estimate_tokens(user_payload) > tail_budget and len(user_payload) > 300:
        cut_ratio = max(0.55, (tail_budget * 0.92) / max(1, _estimate_tokens(user_payload)))
        new_len = max(260, int(len(user_payload) * cut_ratio))
        if new_len >= len(user_payload):
            new_len = len(user_payload) - 80
        # Keep the trailing User Question intact when trimming context.
        q_marker = "\n\n[User Question]\n"
        if q_marker in user_payload:
            ctx_part, q_part = user_payload.rsplit(q_marker, 1)
            keep_ctx = max(0, new_len - len(q_part) - len(q_marker))
            user_payload = (
                f"{ctx_part[:keep_ctx].rstrip()}{q_marker}{q_part}"
                if keep_ctx > 40
                else f"[User Question]\n{q_part}"
            )
        else:
            user_payload = user_payload[:new_len]

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_payload},
    ]


def _try_offline_prebaked_reply(
    followup_question_context: dict[str, Any] | None,
    *,
    user_query: str,
    allow_generic_fallback: bool,
) -> dict[str, str] | None:
    if not isinstance(followup_question_context, dict):
        return None
    atlas_kc_id = str(followup_question_context.get("atlas_kc_id") or "").strip()
    if not atlas_kc_id:
        return None
    step_id = str(followup_question_context.get("step_id") or "").strip() or None
    misconception_code = (
        str(followup_question_context.get("misconception_code") or "").strip() or None
    )

    try:
        from deeptutor.learning.atlas import offline_tutor_store
    except ImportError:
        return None

    intent_re = getattr(offline_tutor_store, "PREBAKED_INTENT_RE", _FALLBACK_PREBAKED_INTENT_RE)
    if misconception_code or intent_re.search(user_query or ""):
        hit = offline_tutor_store.match_prebaked_reply(
            atlas_kc_id,
            step_id=step_id,
            user_query=user_query or "",
            misconception_code=misconception_code,
        )
        if hit and str(hit.get("text") or "").strip():
            return hit

    if allow_generic_fallback:
        card = offline_tutor_store.get_feynman_card(atlas_kc_id)
        if isinstance(card, dict):
            intuition = str(card.get("intuition_30s_zh") or "").strip()
            if intuition:
                return {
                    "kind": "feynman_intuition",
                    "text": intuition,
                    "kc_id": atlas_kc_id,
                    "step_id": step_id or "",
                }
        hit = offline_tutor_store.match_prebaked_reply(
            atlas_kc_id,
            step_id=step_id,
            user_query="直觉",
            misconception_code=None,
        )
        if hit and str(hit.get("text") or "").strip():
            return hit
    return None


async def _finalize_fast_path_turn(
    *,
    store: Any,
    execution: Any,
    session_id: str,
    turn_id: str,
    capability_name: str,
    language: str,
    user_message_id: int | str | None,
    branch_parent_explicit: bool,
    branch_parent_id: int | None,
    raw_content: str,
    fast_path_kind: str,
    source_label: str | None,
    turn_started_at: float,
    prep_ms: int,
    first_visible_token_at: float | None,
    publish_event: Callable[[Any, StreamEvent], Awaitable[dict[str, Any]]],
    flush_events: Callable[[Any], Awaitable[None]],
    transition_execution: Callable[..., Awaitable[bool]],
    turn_pedagogy_meta: dict[str, Any] | None = None,
    trust_posture_meta: dict[str, Any] | None = None,
    side_chat_context: dict[str, Any] | None = None,
    turn_guard: dict[str, Any] | None = None,
    redact_spoiler: bool = False,
) -> None:
    from deeptutor.services.llm.utils import clean_thinking_tags

    cleaned_raw = clean_thinking_tags(raw_content)
    clean_text, _ = strip_pace_meta_tags(cleaned_raw)
    if redact_spoiler:
        assistant_content = clean_text.strip()
    else:
        assistant_content = _repair_chinese_emphasis_for_persistence(
            clean_text, str(language or "en")
        )
    visible_ttft_ms = (
        max(1, int(round((first_visible_token_at - turn_started_at) * 1000.0)))
        if first_visible_token_at is not None
        else max(1, int(round((time.perf_counter() - turn_started_at) * 1000.0)))
    )
    total_ms = max(0, int(round((time.perf_counter() - turn_started_at) * 1000.0)))
    turn_latency: dict[str, Any] = {
        "schema": "lucern.turn_latency.v1",
        "prep_ms": prep_ms,
        "visible_ttft_ms": visible_ttft_ms,
        "total_ms": total_ms,
        "fast_path": fast_path_kind,
    }
    assistant_meta: dict[str, Any] = {
        "turn_latency": turn_latency,
        **({"turn_pedagogy_meta": turn_pedagogy_meta} if turn_pedagogy_meta else {}),
        **({"trust_posture_meta": trust_posture_meta} if trust_posture_meta else {}),
        **({"source": source_label} if source_label else {}),
    }
    if side_chat_context:
        src_msg_id = side_chat_context.get("quoted_message_id")
        if src_msg_id is None and side_chat_context.get("selected_text"):
            src_msg_id = side_chat_context.get("source_message_id")
        if src_msg_id is not None:
            from deeptutor.services.session.model_history import SOURCE_MESSAGE_METADATA_KEY

            assistant_meta[SOURCE_MESSAGE_METADATA_KEY] = {
                "message_id": src_msg_id,
                "role": str(side_chat_context.get("source_message_role") or ""),
            }

    add_kwargs: dict[str, Any] = {}
    if user_message_id is not None:
        add_kwargs["parent_message_id"] = user_message_id
    elif branch_parent_explicit:
        add_kwargs["parent_message_id"] = branch_parent_id

    assistant_message_id = await store.add_message(
        session_id=session_id,
        role="assistant",
        content=assistant_content,
        capability=capability_name,
        events=[],
        attachments=None,
        metadata=assistant_meta or None,
        **add_kwargs,
    )
    await store.link_turn_message(turn_id, assistant_message_id)

    await flush_events(execution)
    transitioned = await transition_execution(execution, "completed", "")
    if not transitioned:
        execution.lease_lost = True
        raise asyncio.CancelledError
    execution.settling_usage = True

    done_meta: dict[str, Any] = {
        "status": "completed",
        "assistant_message_id": assistant_message_id,
        "turn_latency": turn_latency,
        **({"user_message_id": user_message_id} if user_message_id else {}),
        **({"turn_pedagogy_meta": turn_pedagogy_meta} if turn_pedagogy_meta else {}),
        **({"trust_posture_meta": trust_posture_meta} if trust_posture_meta else {}),
        **({"turn_guard": turn_guard} if turn_guard else {}),
    }
    await publish_event(
        execution,
        StreamEvent(type=StreamEventType.DONE, source=capability_name, metadata=done_meta),
    )
    await flush_events(execution)


async def try_entry3_offline_fast_path(
    *,
    store: Any,
    execution: Any,
    session_id: str,
    turn_id: str,
    capability_name: str,
    language: str,
    raw_user_content: str,
    llm_config: Any,
    persist_user_fn: Callable[[], Awaitable[int | str | None]],
    branch_parent_explicit: bool,
    branch_parent_id: int | None,
    publish_event: Callable[[Any, StreamEvent], Awaitable[dict[str, Any]]],
    flush_events: Callable[[Any], Awaitable[None]],
    transition_execution: Callable[..., Awaitable[bool]],
    turn_started_at: float,
    followup_question_context: dict[str, Any] | None,
) -> bool:
    """Zero-overhead Entry 3 (<50 ms) offline prebaked short-circuit."""
    if not isinstance(followup_question_context, dict):
        return False
    if not str(followup_question_context.get("atlas_kc_id") or "").strip():
        return False
    stream_is_unpatched = _llm_module.stream is _ORIGINAL_STREAM
    has_llm = _has_configured_llm(llm_config)
    prebaked = _try_offline_prebaked_reply(
        followup_question_context,
        user_query=raw_user_content,
        allow_generic_fallback=bool(stream_is_unpatched and not has_llm),
    )
    if prebaked is None:
        return False

    from deeptutor.services.session._turn_runtime_shared import _format_followup_question_context

    existing_messages = await store.get_messages_for_context(
        session_id, leaf_message_id=branch_parent_id
    )
    if not existing_messages:
        await store.add_message(
            session_id=session_id,
            role="system",
            content=_format_followup_question_context(
                followup_question_context,
                language=str(language or "en"),
            ),
            capability=capability_name or "chat",
        )
    prep_ms = max(0, int(round((time.perf_counter() - turn_started_at) * 1000.0)))
    user_message_id = await persist_user_fn()
    first_visible_at = time.perf_counter()
    await publish_event(
        execution,
        StreamEvent(
            type=StreamEventType.CONTENT,
            content=prebaked["text"],
            source=capability_name or "chat",
            metadata={
                "call_kind": "llm_final_response",
                "source": "prebaked_offline",
                "fast_path": "offline_prebaked",
            },
        ),
    )
    await _finalize_fast_path_turn(
        store=store,
        execution=execution,
        session_id=session_id,
        turn_id=turn_id,
        capability_name=capability_name,
        language=language,
        user_message_id=user_message_id,
        branch_parent_explicit=branch_parent_explicit,
        branch_parent_id=branch_parent_id,
        raw_content=prebaked["text"],
        fast_path_kind="offline_prebaked",
        source_label="prebaked_offline",
        turn_started_at=turn_started_at,
        prep_ms=prep_ms,
        first_visible_token_at=first_visible_at,
        publish_event=publish_event,
        flush_events=flush_events,
        transition_execution=transition_execution,
    )
    return True


async def try_run_teaching_fast_path(
    *,
    store: Any,
    execution: Any,
    session_id: str,
    turn_id: str,
    capability_name: str,
    workspace_mode: str,
    language: str,
    turn_lang: str,
    raw_user_content: str,
    llm_config: Any,
    persist_user_fn: Callable[[], Awaitable[int | str | None]],
    branch_parent_explicit: bool,
    branch_parent_id: int | None,
    publish_event: Callable[[Any, StreamEvent], Awaitable[dict[str, Any]]],
    flush_events: Callable[[Any], Awaitable[None]],
    transition_execution: Callable[..., Awaitable[bool]],
    turn_started_at: float,
    prep_ms: int,
    followup_question_context: dict[str, Any] | None = None,
    side_chat_context: dict[str, Any] | None = None,
    reading_material_id: str = "",
    reading_viewport: Any = None,
    conversation_history: list[dict[str, Any]] | None = None,
    topic_mastery_level: str = "intermediate",
    effective_band: str = "undergrad_exam",
    explanation_prompt_block: str = "",
    spoiler_gate: Any = None,
    expected_answer: str = "",
    effective_pedagogy_for_guard: str = "direct",
    is_first_problem_turn: bool = True,
    is_problem_turn: bool = False,
    had_sources: bool = False,
    turn_pedagogy_meta: dict[str, Any] | None = None,
    trust_posture_meta: dict[str, Any] | None = None,
) -> bool:
    """Attempt Entry 3 offline prebaked hit or <1,200 tok direct LLM stream.

    Returns ``True`` only after the turn is fully streamed, persisted, linked,
    and DONE emitted. Returns ``False`` (with zero user-row inserts) if the
    turn falls back to ``AgentLoop``.
    """
    stream_fn = _llm_module.stream
    stream_is_unpatched = stream_fn is _ORIGINAL_STREAM
    has_llm = _has_configured_llm(llm_config)

    # 1) Entry 3: Offline prebaked check (<50 ms)
    prebaked = _try_offline_prebaked_reply(
        followup_question_context,
        user_query=raw_user_content,
        allow_generic_fallback=bool(stream_is_unpatched and not has_llm),
    )
    if prebaked is not None:
        user_message_id = await persist_user_fn()
        first_visible_at = time.perf_counter()
        content_meta: dict[str, Any] = {
            "call_kind": "llm_final_response",
            "source": "prebaked_offline",
            "fast_path": "offline_prebaked",
        }
        await publish_event(
            execution,
            StreamEvent(
                type=StreamEventType.CONTENT,
                content=prebaked["text"],
                source=capability_name or "chat",
                metadata=content_meta,
            ),
        )
        await _finalize_fast_path_turn(
            store=store,
            execution=execution,
            session_id=session_id,
            turn_id=turn_id,
            capability_name=capability_name,
            language=language,
            user_message_id=user_message_id,
            branch_parent_explicit=branch_parent_explicit,
            branch_parent_id=branch_parent_id,
            raw_content=prebaked["text"],
            fast_path_kind="offline_prebaked",
            source_label="prebaked_offline",
            turn_started_at=turn_started_at,
            prep_ms=prep_ms,
            first_visible_token_at=first_visible_at,
            publish_event=publish_event,
            flush_events=flush_events,
            transition_execution=transition_execution,
            turn_pedagogy_meta=turn_pedagogy_meta,
            trust_posture_meta=trust_posture_meta,
            side_chat_context=side_chat_context,
        )
        return True

    # If no LLM is configured and `stream` is not monkeypatched, fall back cleanly
    # to AgentLoop (preserving test doubles that patch ChatOrchestrator).
    if stream_is_unpatched and not has_llm:
        return False

    # 2) Direct Stream (<1,200 tok)
    page_excerpt = (
        _load_single_page_excerpt(
            reading_material_id,
            _positive_viewport_locator(reading_viewport),
            max_chars=1500,
        )
        if (
            workspace_mode == WORKSPACE_MODE_READING
            and not followup_question_context
            and not side_chat_context
        )
        else None
    )
    messages = build_fast_path_messages(
        language=turn_lang,
        user_query=raw_user_content,
        followup_question_context=followup_question_context,
        side_chat_context=side_chat_context,
        reading_material_id=reading_material_id,
        reading_viewport=reading_viewport,
        page_excerpt=page_excerpt,
        conversation_history=conversation_history,
        topic_mastery_level=topic_mastery_level,
        effective_band=effective_band,
        explanation_prompt_block=explanation_prompt_block,
    )

    from deeptutor.services.llm.model_tier import ThinkBudgetPolicy

    binding = getattr(llm_config, "provider_name", None) or getattr(llm_config, "binding", None)
    model_name = str(getattr(llm_config, "model", "") or "")
    base_url = getattr(llm_config, "effective_url", None) or getattr(llm_config, "base_url", None)
    effort = ThinkBudgetPolicy.lowest_non_thinking_effort(binding, model_name) or "none"

    user_message_id: int | str | None = None
    visible_emitted = False
    first_visible_at: float | None = None
    raw_chunks: list[str] = []
    think_filter = InlineThinkFilter(orphan_close_holdback=0) if spoiler_gate is None else None
    pace_filter = PaceMetaStreamFilter(hold_chars=160)

    async def _emit_visible(text_chunk: str, *, bypass_filter: bool = False) -> None:
        nonlocal user_message_id, visible_emitted, first_visible_at
        if not text_chunk:
            return
        cleaned_chunk = text_chunk if bypass_filter else pace_filter.feed(text_chunk)
        if not cleaned_chunk:
            return
        if not visible_emitted:
            visible_emitted = True
            if user_message_id is None:
                user_message_id = await persist_user_fn()
        if first_visible_at is None and cleaned_chunk.strip():
            first_visible_at = time.perf_counter()
        await publish_event(
            execution,
            StreamEvent(
                type=StreamEventType.CONTENT,
                content=cleaned_chunk,
                source=capability_name or "chat",
                metadata={"call_kind": "llm_final_response", "fast_path": "direct_stream"},
            ),
        )

    stream_called = False
    try:
        async with local_foreground_scope(binding=binding, base_url=base_url):
            stream_called = True
            async for chunk in stream_fn(
                prompt=messages[-1]["content"],
                messages=messages,
                tools=None,
                reasoning_effort=effort,
            ):
                if (
                    execution.cancel_requested
                    or execution.shutdown_requested
                    or execution.lease_lost
                ):
                    raise asyncio.CancelledError
                if not chunk:
                    continue
                raw_chunks.append(chunk)
                if spoiler_gate is not None:
                    safe = spoiler_gate.feed(chunk, expected_answer=expected_answer)
                    if safe:
                        await _emit_visible(safe)
                else:
                    assert think_filter is not None
                    for seg_kind, seg_text in think_filter.feed(chunk):
                        if seg_kind == "content" and seg_text:
                            await _emit_visible(seg_text)
    except LLMConfigError:
        if visible_emitted or raw_chunks:
            raise
        rescue = _try_offline_prebaked_reply(
            followup_question_context,
            user_query=raw_user_content,
            allow_generic_fallback=True,
        )
        if rescue is not None:
            user_message_id = await persist_user_fn()
            first_visible_at = time.perf_counter()
            await publish_event(
                execution,
                StreamEvent(
                    type=StreamEventType.CONTENT,
                    content=rescue["text"],
                    source=capability_name or "chat",
                    metadata={
                        "call_kind": "llm_final_response",
                        "source": "prebaked_offline",
                        "fast_path": "offline_prebaked",
                    },
                ),
            )
            await _finalize_fast_path_turn(
                store=store,
                execution=execution,
                session_id=session_id,
                turn_id=turn_id,
                capability_name=capability_name,
                language=language,
                user_message_id=user_message_id,
                branch_parent_explicit=branch_parent_explicit,
                branch_parent_id=branch_parent_id,
                raw_content=rescue["text"],
                fast_path_kind="offline_prebaked",
                source_label="prebaked_offline",
                turn_started_at=turn_started_at,
                prep_ms=prep_ms,
                first_visible_token_at=first_visible_at,
                publish_event=publish_event,
                flush_events=flush_events,
                transition_execution=transition_execution,
                turn_pedagogy_meta=turn_pedagogy_meta,
                trust_posture_meta=trust_posture_meta,
                side_chat_context=side_chat_context,
            )
            return True
        return False
    except asyncio.CancelledError:
        raise
    except Exception:
        if not stream_called and not visible_emitted and not raw_chunks:
            logger.debug(
                "Fast-path direct stream fell back to AgentLoop before provider call", exc_info=True
            )
            return False
        raise

    if spoiler_gate is not None:
        tail = spoiler_gate.flush(expected_answer=expected_answer)
        if tail:
            await _emit_visible(tail)
    elif think_filter is not None:
        for seg_kind, seg_text in think_filter.flush():
            if seg_kind == "content" and seg_text:
                await _emit_visible(seg_text)
    pace_tail = pace_filter.flush()
    if pace_tail:
        await _emit_visible(pace_tail, bypass_filter=True)

    full_raw = "".join(raw_chunks)
    spoiler_tripped = bool(spoiler_gate is not None and spoiler_gate.tripped)
    if not visible_emitted and not spoiler_tripped:
        return False

    from deeptutor.services.llm.utils import clean_thinking_tags

    persisted_raw = full_raw
    turn_guard_meta: dict[str, Any] | None = None
    final_trust_meta = (
        dict(trust_posture_meta) if isinstance(trust_posture_meta, dict) else trust_posture_meta
    )
    redact_spoiler = False

    if spoiler_tripped:
        from deeptutor.services.practice.tutor_guard import (
            build_socratic_followup_from_reference,
            finalize_turn_tutor_guard,
        )

        redact_spoiler = True
        if user_message_id is None:
            user_message_id = await persist_user_fn()
        cleaned_answer = strip_pace_meta_tags(clean_thinking_tags(full_raw))[0]
        trip_off = max(0, int(spoiler_gate.trip_offset or 0))
        safe_prefix = cleaned_answer[:trip_off].rstrip()
        ref_sol = {"final_answer": expected_answer} if expected_answer else {}
        guard_lang = (
            "zh"
            if any("\u4e00" <= ch <= "\u9fff" for ch in (raw_user_content or ""))
            else str(language or "zh")
        )
        followup_q = build_socratic_followup_from_reference(ref_sol, language=guard_lang)
        db_path = getattr(store, "db_path", None)
        if db_path and (
            is_problem_turn
            or expected_answer
            or effective_pedagogy_for_guard in ("try_first", "coach", "scratchpad_check")
        ):
            try:
                from pathlib import Path

                inline_guard = await finalize_turn_tutor_guard(
                    Path(db_path),
                    turn_id=turn_id,
                    session_id=session_id,
                    assistant_message_id=None,
                    user_prompt=raw_user_content,
                    assistant_answer=cleaned_answer,
                    pedagogy_mode=effective_pedagogy_for_guard,
                    is_first_turn=is_first_problem_turn,
                    ref_sol=ref_sol,
                    material_id=reading_material_id,
                    language=guard_lang,
                    allow_llm_judge=False,
                    forced_fold_offset=trip_off,
                )
                followup_q = str(inline_guard.get("followup_question") or followup_q)
                consistency = str(inline_guard.get("tutor_consistency") or "unchecked")
                turn_guard_meta = {
                    "turn_id": turn_id,
                    "session_id": session_id,
                    "assistant_message_id": None,
                    "pedagogy_mode": inline_guard["pedagogy_mode"],
                    "is_first_turn": inline_guard["is_first_turn"],
                    "student_tried_first": False,
                    "leaked": bool(inline_guard["leaked"]),
                    "leak_fold_char_offset": inline_guard["leak_fold_char_offset"],
                    "followup_question": followup_q,
                    "tutor_consistency": consistency,
                    "student_attempt_graded": False,
                    "student_attempt_correct": None,
                    "knowledge_point": str(
                        (inline_guard.get("reference_solution") or {}).get("knowledge_point") or ""
                    ),
                }
            except Exception:
                logger.debug("Fast-path tutor_guard persistence skipped", exc_info=True)
        if turn_guard_meta is None:
            turn_guard_meta = {
                "turn_id": turn_id,
                "session_id": session_id,
                "assistant_message_id": None,
                "pedagogy_mode": effective_pedagogy_for_guard,
                "is_first_turn": is_first_problem_turn,
                "student_tried_first": False,
                "leaked": True,
                "leak_fold_char_offset": trip_off,
                "followup_question": followup_q,
                "tutor_consistency": "unchecked",
                "student_attempt_graded": False,
                "student_attempt_correct": None,
                "knowledge_point": "",
            }
        if isinstance(final_trust_meta, dict):
            final_trust_meta["tutor_consistency"] = turn_guard_meta["tutor_consistency"]
        if not visible_emitted and followup_q:
            clean_followup, _ = strip_pace_meta_tags(followup_q)
            if clean_followup:
                await _emit_visible(clean_followup, bypass_filter=True)
        persisted_raw = f"{safe_prefix}\n\n{followup_q}".strip() if safe_prefix else followup_q

    await _finalize_fast_path_turn(
        store=store,
        execution=execution,
        session_id=session_id,
        turn_id=turn_id,
        capability_name=capability_name,
        language=language,
        user_message_id=user_message_id,
        branch_parent_explicit=branch_parent_explicit,
        branch_parent_id=branch_parent_id,
        raw_content=persisted_raw,
        fast_path_kind="direct_stream",
        source_label=None,
        turn_started_at=turn_started_at,
        prep_ms=prep_ms,
        first_visible_token_at=first_visible_at,
        publish_event=publish_event,
        flush_events=flush_events,
        transition_execution=transition_execution,
        turn_pedagogy_meta=turn_pedagogy_meta,
        trust_posture_meta=final_trust_meta,
        side_chat_context=side_chat_context,
        turn_guard=turn_guard_meta,
        redact_spoiler=redact_spoiler,
    )
    return True


__all__ = [
    "build_fast_path_messages",
    "is_fast_path_eligible",
    "try_entry3_offline_fast_path",
    "try_run_teaching_fast_path",
]
