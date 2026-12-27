"""Turn assembly for the exploring-loop agent.

This is the loop's *host*: it owns everything :class:`~deeptutor.agents.loop.agent_loop.AgentLoop`
needs to run a turn — the LLM client, the round and token budgets, the tool
surface, the message list, tool dispatch and kwargs injection, the capability
hooks — and none of what makes a turn a *chat* turn.

What a specific loop owns is stated as three class attributes
(:attr:`~AgenticLoopPipeline.prompt_module`, :attr:`~AgenticLoopPipeline.prompt_agent`,
:attr:`~AgenticLoopPipeline.prompt_assembler_class`): which prompt pack to load
and how to assemble it into a system prompt. Chat is the default profile
because chat is what the base blocks describe; a loop with its own protocol —
mastery tutoring — subclasses and swaps the profile instead of adding a
correction block on top of chat's.

Tool composition is deliberately *not* one of those seams. A specialised loop
gets the same surface a chat turn would (the user's composer toggles, the same
auto-mount rules) plus its capability's own tools, so switching modes never
silently takes a tool away. A loop that wants a narrower surface overrides
:meth:`~AgenticLoopPipeline._compose_enabled_tools`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from copy import deepcopy
import logging
from pathlib import Path
import re
from typing import Any

from deeptutor.agents._shared.tool_composition import (
    ToolMountFlags,
    compose_enabled_tools,
    default_optional_tools,
    edugraph_tools_available,
    partner_can_record_questions,
    user_has_mastery_topics,
    user_has_memory,
    user_has_notebooks,
    user_has_question_bank,
)
from deeptutor.agents._shared.tool_runtime import (
    bind_workspace_tool_runtime,
    drop_unconfigured_generation_tools,
)
from deeptutor.agents.loop.context_budget import LLMRequestSnapshot, build_context_budget
from deeptutor.agents.loop.deterministic_audit import get_evidence_ledger
from deeptutor.agents.loop.prompt_blocks import LoopPromptAssembler
from deeptutor.capabilities import (
    LoopExtension,
    PromptBlock,
    active_loop_capabilities,
    any_exclusive_capability_active,
)
from deeptutor.capabilities.protocol import END_LOOP
from deeptutor.core import grounding
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.core.tool_protocol import ToolLookup
from deeptutor.core.trace import (
    build_trace_metadata,
    derive_trace_metadata,
    merge_trace_metadata,
    new_call_id,
)
from deeptutor.knowledge.manifest import KbManifest, render_manifest_note
from deeptutor.runtime.agentic import (
    DispatchOutcome,
    LLMClientConfig,
    UsageTracker,
    build_completion_kwargs,
    build_openai_client,
    can_use_native_tool_calling,
    dispatch_tool_calls,
)
from deeptutor.runtime.agentic.tool_dispatch import (
    MAX_PARALLEL_TOOL_CALLS,
    tool_error_message_factory,
)
from deeptutor.runtime.providers import ToolScope
from deeptutor.runtime.providers.view import ProviderToolView, build_tool_view
from deeptutor.runtime.registry.deferred_tools import DeferredToolLoader
from deeptutor.runtime.registry.tool_registry import get_tool_registry
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.config import get_chat_params
from deeptutor.services.llm import (
    get_llm_config,
    get_token_limit_kwargs,  # noqa: F401  (re-exported for tests)
    prepare_multimodal_messages,
    supports_tools,  # noqa: F401  (re-exported for tests)
)
from deeptutor.services.llm.context_window import resolve_effective_context_window
from deeptutor.services.llm.local_concurrency import is_local_llm_target
from deeptutor.services.llm.query_think_policy import (
    classify_query_think_class,
    resolve_auto_reasoning_effort,
)
from deeptutor.services.prompt import get_prompt_manager, normalize_language
from deeptutor.services.prompt.lookup import prompt_text as _prompt_text
from deeptutor.tools.builtin import PARTNER_BUILTIN_TOOL_NAMES

logger = logging.getLogger(__name__)

# Chat memory tools a partner turn replaces with the partner_* variants.
_PARTNER_SUPPRESSED_TOOLS: tuple[str, ...] = ("read_memory", "write_memory")


LOOP_EXCLUDED_TOOLS: set[str] = set()
LOOP_OPTIONAL_TOOLS = default_optional_tools(excluded=LOOP_EXCLUDED_TOOLS)

KB_SEED_MAX_KBS = 3
_DEFAULT_KB_SEED_CHARS_PER_KB = 4000
KB_SEED_CHARS_PER_KB = _DEFAULT_KB_SEED_CHARS_PER_KB
_RAG_PLAIN_WORDS = re.compile(r"[A-Za-z]+(?:\s+[A-Za-z]+)+")
_RAG_SENSITIVE_WORDS = frozenset(
    "no not never without except exclude excluding neither nor only unless before after from to "
    "between versus vs minus plus less greater than over under pages page figure table section".split()
)
_SNIP_TEMPLATE_RE = re.compile(
    r"(?:请结合第\s*\d+\s*页的?框选截图|"
    r"请对第\s*\d+\s*页的?框选区域进行学术翻译|"
    r"请直接解析.{0,20}截图|"
    r"based\s+on\s+this\s+cropped\s+excerpt\s+from\s+page|"
    r"explain\s+this\s+cropped\s+excerpt|"
    r"provide\s+a\s+faithful\s+academic\s+translation|"
    r"框选截图|框选区域)",
    re.IGNORECASE,
)
_CROSS_CHAPTER_LOOKUP_RE = re.compile(
    r"(?:上一章|下一章|全书|整本书|前面第|前文第|前面章节|"
    r"\b(?:previous|earlier)\s+chapter\b|\belsewhere\s+in\s+the\s+book\b|\bwhole\s+book\b)",
    re.IGNORECASE,
)
_SNIP_FAST_SOLVE_CONSTRAINTS_ZH = (
    "[框选识题快解约束]\n"
    "1. 优先直接基于高清框选截图作答；除非题目显式引用前文定理或公式编号，否则禁止为凑页码编号反复翻查 read_material/search_material。\n"
    "2. 若确有个别符号或下标不清，至多允许调用 1 次 rag(region=...) 局部放大。\n"
    "3. 简单初等分数、比例或四则运算直接心算化简，勿再多绕一轮 exec。\n"
    "4. 必须给出逐步代入推导过程，严禁用省略主语与代入过程的跳步简写三列表格替代，且严禁输出未渲染的裸 [!WARN] 文本标签。"
)
_SNIP_FAST_SOLVE_CONSTRAINTS_EN = (
    "[Snip Fast-Solve Constraints]\n"
    "1. Base the explanation directly on the high-resolution cropped image first; do NOT repeatedly call read_material/search_material merely to hunt for page numbers unless the excerpt explicitly cites an earlier theorem or equation.\n"
    "2. Only if an individual symbol or subscript is genuinely illegible may you invoke at most ONE rag(region=...) zoom call.\n"
    "3. Do NOT spend an extra exec tool turn on trivial elementary fraction or arithmetic operations.\n"
    "4. Show step-by-step substitution derivations instead of subjectless shorthand 3-column summary tables, and NEVER emit unrendered raw [!WARN] text tags."
)


def _is_generic_reading_snip_turn(context: UnifiedContext) -> bool:
    meta = context.metadata if isinstance(context.metadata, dict) else {}
    if not bool(meta.get("auto_reading_action")):
        return False
    has_image = any(
        getattr(att, "type", "") == "image"
        and not str(getattr(att, "id", "") or "").startswith("rv-")
        for att in (getattr(context, "attachments", None) or ())
    )
    if not has_image:
        return False
    user_text = str(getattr(context, "user_message", "") or "").strip()
    if not user_text:
        return False
    if _CROSS_CHAPTER_LOOKUP_RE.search(user_text):
        return False
    return bool(_SNIP_TEMPLATE_RE.search(user_text))


# Exploring-loop budget: max LLM rounds in one turn's loop. A round without
# tool calls ends the loop early — that is the normal exit.
DEFAULT_MAX_ROUNDS = 8
CONTEXT_WINDOW_GUARD_RATIO = 0.9
# Provider image token accounting varies by model and resolution. Reserve a
# conservative amount for each image instead of treating source pixels as free.
IMAGE_TOKEN_GUARD_RESERVE = 4096
_DispatchOutcome = DispatchOutcome


def _rag_query_tokens(query: str) -> tuple[str, ...]:
    # Only reorder plain words. Numbers, formulae, quoted phrases and CJK text
    # all keep their exact ordering, as do direction and negation terms.
    if not _RAG_PLAIN_WORDS.fullmatch(query):
        return ()
    words = query.lower().split()
    if len(words) < 3 or _RAG_SENSITIVE_WORDS.intersection(words):
        return ()
    return tuple(sorted(words))


def _rag_cache_bucket_key(kwargs: dict[str, Any]) -> tuple[Any, ...]:
    """Include every selector by default, including future tool arguments."""

    def freeze(value):
        if isinstance(value, dict):
            return ("dict", tuple(sorted((k, freeze(v)) for k, v in value.items())))
        if isinstance(value, (list, tuple)):
            return ("sequence", tuple(map(freeze, value)))
        if isinstance(value, (set, frozenset)):
            return ("set", frozenset(map(freeze, value)))
        return (type(value).__name__, repr(value))

    return tuple(
        sorted((k, freeze(v)) for k, v in kwargs.items() if k not in {"query", "event_sink"})
    )


def _rag_reorder_key(query, kwargs):
    if kwargs.get("mode", "hybrid") not in ("hybrid", "semantic", "auto"):
        return ()
    if kwargs.get("scope") not in (None, "", "book", "all") or kwargs.get("_turn_page_window"):
        return ()
    if any(
        k not in {"query", "mode", "scope", "kb_name", "event_sink"} and not k.startswith("_")
        for k, value in kwargs.items()
        if value is not None
    ):
        return ()
    return _rag_query_tokens(query)


def _lookup_rag_turn_cache(context: UnifiedContext | None, kwargs: dict[str, Any]) -> Any | None:
    if context is None:
        return None
    query = str(kwargs.get("query") or "").strip()
    if not query:
        return None
    cache = context.extension("rag_turn_cache")
    buckets = cache.get("buckets")
    if not isinstance(buckets, dict):
        return None
    entries = buckets.get(_rag_cache_bucket_key(kwargs))
    if not isinstance(entries, list):
        return None
    tokens = _rag_reorder_key(query, kwargs)
    for prev_query, prev_tokens, prev_result in entries:
        if query == prev_query or (tokens and tokens == prev_tokens):
            cache["hits"] = int(cache.get("hits", 0)) + 1
            return deepcopy(prev_result)
    return None


def _store_rag_turn_cache(
    context: UnifiedContext | None, kwargs: dict[str, Any], result: Any
) -> None:
    if context is None:
        return
    query = str(kwargs.get("query") or "").strip()
    if not query:
        return
    cache = context.extension("rag_turn_cache")
    buckets = cache.setdefault("buckets", {})
    key = _rag_cache_bucket_key(kwargs)
    entries = buckets.setdefault(key, [])
    entries.append((query, _rag_reorder_key(query, kwargs), deepcopy(result)))


class _TurnRagCachedRegistry:
    """Thin ToolLookup wrapper deduplicating same-turn RAG calls within an identical selection."""

    def __init__(self, inner: ToolLookup, context: UnifiedContext) -> None:
        self._inner = inner
        self._context = context

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def execute(self, tool_name: str, **kwargs: Any) -> Any:
        if tool_name == "rag":
            cached = _lookup_rag_turn_cache(self._context, kwargs)
            if cached is not None:
                return cached
        result = await self._inner.execute(tool_name, **kwargs)
        if tool_name == "rag" and getattr(result, "success", False):
            meta = getattr(result, "metadata", None) or {}
            rejected = any(
                meta.get(k)
                for k in (
                    "error_type",
                    "needs_reindex",
                    "abstained",
                    "abstain_hint",
                    "refused",
                    "short_circuited",
                    "scan_pending",
                    "scanned_redirect",
                    "fallback_reason",
                )
            )
            status = meta.get("evidence_status")
            evidence = (
                meta.get("sources") if "sources" in meta else str(meta.get("content") or "").strip()
            )
            if (
                evidence
                and not rejected
                and status in (None, "matched", "grounded", "supported", "verified")
            ):
                _store_rag_turn_cache(self._context, kwargs, result)
        return result


def _parse_int_page(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    if isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
        return num if num >= 1 else None
    return None


_SCANNED_VISUAL_QUERY_RE = re.compile(
    r"(?:图|圖|表|曲线|波形|示意|插图|框图|电路图|相图|坐标图|"
    r"\b(?:fig(?:ure)?|diagram|chart|plot|graph|table|curve|illustration)\b)",
    re.IGNORECASE,
)

_FOLLOWUP_DIRECT_EXPLAIN_RE = re.compile(
    r"^(?:请)?(?:直接(?:讲解|讲|告诉我|说|回答|给出|展开)|"
    r"不用问了|别问了|跳过|一次讲完|继续(?:讲|说|吧)?|往下讲|展开讲(?:讲)?|"
    r"explain\s+directly|just\s+explain|tell\s+me\s+directly|go\s+ahead|continue|skip(?:\s+warm-?up|\s+check)?)"
    r"[\s。！!？?.，,]*$",
    re.IGNORECASE,
)


def _extract_plain_message_text(content: Any) -> str:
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


def _resolve_followup_seed_query(query: str, context: UnifiedContext) -> str:
    """When the learner replies '请直接讲解。' (or clicks skip_direct) after feynman_invite,
    recover the full prior topic question."""
    origin = str((context.metadata or {}).get("feynman_origin_question") or "").strip()
    if origin:
        return origin
    clean = (query or "").strip()
    if not clean or len(clean) > 32 or not _FOLLOWUP_DIRECT_EXPLAIN_RE.match(clean):
        return clean
    histories: list[list[dict[str, Any]]] = []
    if context.conversation_history:
        histories.append(list(context.conversation_history))
    if context.runtime.model_history:
        histories.append(list(context.runtime.model_history))
    for hist in histories:
        for item in reversed(hist):
            if item.get("role") != "user":
                continue
            text = _extract_plain_message_text(item.get("content"))
            if not text or text == clean or len(text) < 3:
                continue
            if text.startswith("[Runtime context:") or text.startswith("[Knowledge Base Context]"):
                continue
            if len(text) <= 32 and _FOLLOWUP_DIRECT_EXPLAIN_RE.match(text):
                continue
            return text
    return clean


def _resolve_scope_page_window(
    scope_args: dict[str, Any],
    context: UnifiedContext | None,
) -> tuple[int | None, int | None]:
    """Return inclusive ``(lo, hi)`` physical page window if the turn scoped retrieval."""
    lo = _parse_int_page(scope_args.get("page_from"))
    hi = _parse_int_page(scope_args.get("page_to"))
    if lo is None:
        lo = _parse_int_page(scope_args.get("start_page"))
    if hi is None:
        hi = _parse_int_page(scope_args.get("end_page"))
    single = _parse_int_page(scope_args.get("page"))
    if single is not None:
        lo = single if lo is None else max(lo, single)
        hi = single if hi is None else min(hi, single)
    pw = scope_args.get("page_window")
    if pw is None and context is not None:
        meta = context.metadata or {}
        pw = meta.get("page_window")
        if pw is None and isinstance(meta.get("search_scope"), dict):
            sc = meta["search_scope"]
            pw = sc.get("page_window")
            if lo is None:
                lo = _parse_int_page(sc.get("page_from"))
            if hi is None:
                hi = _parse_int_page(sc.get("page_to"))
    if isinstance(pw, dict):
        p_lo = _parse_int_page(
            pw.get("start_page") or pw.get("page_from") or pw.get("start") or pw.get("from")
        )
        p_hi = _parse_int_page(
            pw.get("end_page") or pw.get("page_to") or pw.get("end") or pw.get("to")
        )
        if p_lo is not None:
            lo = p_lo if lo is None else max(lo, p_lo)
        if p_hi is not None:
            hi = p_hi if hi is None else min(hi, p_hi)
    elif isinstance(pw, (list, tuple)) and len(pw) == 2:
        p_lo = _parse_int_page(pw[0])
        p_hi = _parse_int_page(pw[1])
        if p_lo is not None:
            lo = p_lo if lo is None else max(lo, p_lo)
        if p_hi is not None:
            hi = p_hi if hi is None else min(hi, p_hi)
    return lo, hi


def _pipeline_supports_vision(pipeline: Any) -> bool:
    """Return True when the active pipeline model (or default chat LLM) supports vision."""
    llm_cfg = getattr(pipeline, "llm_config", None)
    meta = getattr(llm_cfg, "metadata", None)
    caps = meta.get("capabilities") if isinstance(meta, dict) else None
    declared = (
        caps.get("vision")
        if isinstance(caps, dict) and isinstance(caps.get("vision"), bool)
        else None
    )
    binding = str(getattr(pipeline, "binding", "") or "")
    model = getattr(pipeline, "model", None)
    if declared is None and llm_cfg is not None:
        try:
            from deeptutor.services.config import model_catalog as model_catalog_mod
            from deeptutor.services.llm.adaptive_vision import _option_meta_for_config
            from deeptutor.services.model_selection.llm import list_llm_options

            if getattr(llm_cfg, "profile_id", None) and getattr(llm_cfg, "model_id", None):
                catalog = model_catalog_mod.get_model_catalog_service().load()
                listing = list_llm_options(catalog)
                matched_opt = _option_meta_for_config(
                    catalog, list(listing.get("options") or []), llm_cfg
                )
                if matched_opt is not None and isinstance(matched_opt.get("declared_vision"), bool):
                    declared = matched_opt["declared_vision"]
        except Exception:  # noqa: BLE001
            pass
    if binding or model:
        from deeptutor.services.llm.adaptive_vision import model_accepts_vision

        return model_accepts_vision(binding, model, declared_vision=declared)
    from deeptutor.services.llm.vision_bridge import primary_llm_supports_vision

    return primary_llm_supports_vision()


async def _prefetch_scanned_redirect_pages(
    pipeline: Any,
    *,
    kb_name: str,
    query: str,
    redirect: dict[str, Any],
    scope_args: dict[str, Any],
    context: UnifiedContext | None,
) -> tuple[str, list[dict[str, Any]]] | None:
    """Prefetch the first 2 TOC-matched scanned PDF pages directly during pre-seed.

    Eliminates an extra Round-1 tool-echo LLM call when a single scanned KB has
    a deterministic TOC match and an executable ``kb_files(read_pages)`` redirect.
    Prefers cached Vision OCR text (zero image tokens) when all prefetched pages
    are already OCR'd and no diagram/figure pixels are requested; otherwise
    attaches compact JPEG page images via transient request-local messages so
    base64 pixels are never persisted into durable turn history.
    """
    if context is None or redirect.get("toc_status") != "matched":
        return None
    call = redirect.get("next_tool_call")
    if not isinstance(call, dict):
        return None
    if (
        call.get("tool") != "kb_files"
        or call.get("action") != "read_pages"
        or call.get("kb_name") != kb_name
        or not call.get("include_page_images")
    ):
        return None
    source_path = str(call.get("source_path") or "").strip()
    start_page = call.get("start_page")
    end_page = call.get("end_page")
    if (
        not source_path
        or not source_path.lower().endswith(".pdf")
        or type(start_page) is not int
        or type(end_page) is not int
        or start_page < 1
        or end_page < start_page
    ):
        return None
    if not _pipeline_supports_vision(pipeline):
        return None

    # Enforce explicit page_window / search_scope physical bounds before prefetching.
    scope_lo, scope_hi = _resolve_scope_page_window(scope_args, context)
    if scope_lo is not None:
        start_page = max(start_page, scope_lo)
    if scope_hi is not None:
        end_page = min(end_page, scope_hi)
    if end_page < start_page:
        return None

    meta = context.metadata or {}
    overrides = getattr(context, "config_overrides", None) or {}
    pedagogy_stage = str(meta.get("pedagogy_stage") or "").strip()
    data_saver = bool(
        meta.get("data_saver_mode")
        or overrides.get("data_saver_mode")
        or meta.get("skip_scanned_prefetch")
    )
    allow_raw_page_images = (pedagogy_stage != "feynman_invite") and (not data_saver)

    prefetch_end = min(end_page, start_page + 1)
    try:
        from deeptutor.multi_user.knowledge_access import resolve_for_rag
        from deeptutor.services.rag.kb_paths import resolve_kb_dir
        from deeptutor.tools.builtin import _kb_read_pages

        resource = await asyncio.to_thread(resolve_for_rag, kb_name)
        kb_dir = resolve_kb_dir(resource.base_dir, resource.name)
        wants_pixels = allow_raw_page_images and bool(_SCANNED_VISUAL_QUERY_RE.search(query or ""))
        info, model_message = await asyncio.to_thread(
            _kb_read_pages,
            kb_dir,
            source_path,
            start_page=start_page,
            end_page=prefetch_end,
            include_page_images=allow_raw_page_images,
            vision_supported=allow_raw_page_images,
            prefer_compact_jpeg=True,
            skip_images_if_ocr_cached=not wants_pixels,
        )
    except Exception:
        logger.debug("Scanned-PDF pre-seed prefetch degraded to redirect hint", exc_info=True)
        return None

    pages = list(info.get("pages") or [])
    attached_pages = [int(p) for p in info.get("attached_page_images") or ()]
    has_usable_text = any(str(row.get("text") or "").strip() for row in pages)
    if not attached_pages and not has_usable_text:
        return None

    total_pages = int(info.get("total_pages") or 0)
    actual_start = int(info.get("start_page") or start_page)
    actual_end = int(info.get("end_page") or prefetch_end)
    source_digest = str(info.get("source_digest") or "")
    doc_title = Path(source_path).stem or source_path
    attached_set = set(attached_pages)

    kb_sources: list[dict[str, Any]] = []
    text_blocks: list[str] = []
    for row in pages:
        pno = int(row["page"])
        page_text = str(row.get("text") or "").strip()
        text_source = str(row.get("text_source") or "pdf_text")
        has_img = pno in attached_set
        kb_sources.append(
            {
                "doc_id": source_digest[:16] if source_digest else "",
                "document_key": source_path,
                "source": source_path,
                "source_path": source_path,
                "source_document_id": source_digest,
                "source_digest": source_digest,
                "kb_name": kb_name,
                "title": doc_title,
                "locator": pno,
                "physical_page": pno,
                "page": pno,
                "page_number": pno,
                "content": (
                    page_text[:800]
                    if page_text
                    else f"[Prefetched scanned page image: {source_path}, p.{pno}]"
                ),
                "view": "vision_ocr_cache" if text_source == "vision_ocr_cache" else "visual_page",
                "has_image": has_img,
            }
        )
        if page_text:
            tag = " (OCR cache)" if text_source == "vision_ocr_cache" else ""
            text_blocks.append(f"--- Page {pno}{tag} ---\n{page_text}")

    zh = str(getattr(pipeline, "language", "en") or "en").lower().startswith("zh")
    span_label = f"{actual_start}" if actual_start == actual_end else f"{actual_start}–{actual_end}"
    remaining_hint = ""
    if actual_end < end_page and allow_raw_page_images:
        rem_call = {
            "tool": "kb_files",
            "action": "read_pages",
            "kb_name": kb_name,
            "source_path": source_path,
            "start_page": actual_end + 1,
            "end_page": end_page,
            "include_page_images": True,
        }
        import json

        rem_json = json.dumps(rem_call, ensure_ascii=False)
        remaining_hint = (
            f" 仅当内容延续至后续页码需要补充时，再调用 {rem_json}。"
            if zh
            else f" Only call {rem_json} if the content continues onto later pages."
        )

    if model_message is not None and attached_pages:
        context.extension("kb_lookup").setdefault("transient_model_messages", []).append(
            {
                "role": "user",
                "content": model_message["content"],
                "_after_turn_seed": True,
            }
        )
        header = (
            f"扫描教材目录已命中，已自动预取并附上「{source_path}」第 {span_label} 页（共 {total_pages} 页）的页面图像供直接阅读。"
            f"请直接基于已附上的页面内容作答，无需重复调用 kb_files 读取第 {span_label} 页，也不要重试文本检索。{remaining_hint}"
            if zh
            else (
                f"Scanned book TOC matched. Pages {span_label} of '{source_path}' ({total_pages} pages total) "
                f"are ALREADY prefetched and attached as page images for direct reading. "
                f"Answer directly from these attached pages without re-calling kb_files for pages {span_label} "
                f"and do NOT retry text search.{remaining_hint}"
            )
        )
    else:
        header = (
            f"扫描教材目录已命中，已直接载入「{source_path}」第 {span_label} 页（共 {total_pages} 页）的缓存 OCR 正文。"
            f"请直接基于以下正文作答，无需重复调用 kb_files 读取第 {span_label} 页，也不要重试文本检索。{remaining_hint}"
            if zh
            else (
                f"Scanned book TOC matched. Cached Vision OCR text for pages {span_label} of '{source_path}' "
                f"({total_pages} pages total) is ALREADY provided below. "
                f"Answer directly without re-calling kb_files for pages {span_label} "
                f"and do NOT retry text search.{remaining_hint}"
            )
        )

    seed_text = "\n\n".join([header, *text_blocks]) if text_blocks else header
    _record_seed_evidence(
        context,
        kb_name,
        {"metadata": {"total_pages": total_pages}, "sources": kb_sources},
        scope_args,
        seed_text,
    )
    return seed_text, kb_sources


def _record_seed_evidence(
    context: UnifiedContext | None,
    kb_name: str,
    result: dict[str, Any],
    scope_args: dict[str, Any],
    text: str,
) -> None:
    if context is None:
        return
    from deeptutor.agents.loop.answer_review import extract_physical_page_from_source

    ledger = get_evidence_ledger(context)
    metadata = result.get("metadata") or {}
    sources = list(result.get("sources") or [])
    src_ids: list[str] = []
    pages_by_mat: dict[str, set[int]] = {}
    texts_by_mat: dict[str, list[str]] = {}
    max_units = _parse_int_page(
        metadata.get("max_unit_count") or metadata.get("total_pages") or metadata.get("page_count")
    )
    for src in sources:
        if not isinstance(src, dict):
            continue
        sid = str(src.get("source_id") or src.get("id") or "").strip()
        if sid:
            src_ids.append(sid)
        mat_id = (
            str(
                src.get("material_id") or src.get("document_id") or src.get("kb_name") or kb_name
            ).strip()
            or kb_name
        )
        page = extract_physical_page_from_source(src)
        if page is not None:
            pages_by_mat.setdefault(mat_id, set()).add(page)
        src_max = _parse_int_page(
            src.get("max_unit_count") or src.get("total_pages") or src.get("page_count")
        )
        if src_max is not None and (max_units is None or src_max > max_units):
            max_units = src_max
        snippet = str(
            src.get("content")
            or src.get("evidence_text")
            or src.get("text")
            or src.get("snippet")
            or ""
        ).strip()
        if snippet:
            texts_by_mat.setdefault(mat_id, []).append(snippet)
        score = src.get("score")
        if isinstance(score, (int, float)):
            ledger.update_confidence(float(score))
    if src_ids:
        ledger.record_source_ids(src_ids)
    for mat_id, pages in pages_by_mat.items():
        ledger.record_pages(
            mat_id,
            sorted(pages),
            texts=texts_by_mat.get(mat_id, ()),
            max_unit_count=max_units,
        )
    lo, hi = scope_args.get("page_from"), scope_args.get("page_to")
    if (
        scope_args.get("scope") == "section"
        and isinstance(lo, int)
        and isinstance(hi, int)
        and 1 <= lo <= hi
    ):
        ledger.record_pages(
            kb_name,
            range(lo, hi + 1),
            texts=[text] if text else (),
            max_unit_count=max_units,
        )
    elif text and kb_name not in pages_by_mat:
        ledger.record_pages(kb_name, (), texts=[text], max_unit_count=max_units)


def _read_int(cfg: Any, *, key: str, default: int) -> int:
    if isinstance(cfg, dict):
        value = cfg.get(key, default)
    else:
        value = default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _normalise_user_reply(raw: Any) -> tuple[str, list[dict[str, str]] | None]:
    if isinstance(raw, str):
        return raw, None
    if isinstance(raw, dict):
        text = str(raw.get("text") or "")
        answers_raw = raw.get("answers")
        if isinstance(answers_raw, list) and answers_raw:
            answers: list[dict[str, str]] = []
            for entry in answers_raw:
                if not isinstance(entry, dict):
                    continue
                qid = str(entry.get("questionId") or entry.get("id") or "").strip()
                if qid:
                    answers.append({"questionId": qid, "text": str(entry.get("text") or "")})
            return text, answers or None
        return text, None
    return str(raw or ""), None


def _format_user_reply_body(
    text: str,
    answers: list[dict[str, str]] | None,
    ask_user_payload: dict[str, Any],
    *,
    prompts: dict[str, Any] | None = None,
) -> str:
    prompt_map = prompts or {}
    empty = _prompt_text(prompt_map, ("empty", "empty_reply"), "(empty reply)")
    skipped = _prompt_text(prompt_map, ("empty", "skipped_reply"), "(skipped)")
    question_fallback = _prompt_text(prompt_map, ("empty", "question_fallback"), "(question)")
    user_answered = _prompt_text(prompt_map, ("empty", "user_answered"), "User answered:")
    if answers:
        prompts_by_id: dict[str, str] = {}
        for q in ask_user_payload.get("questions") or []:
            if isinstance(q, dict):
                qid = str(q.get("id") or "")
                prompts_by_id[qid] = str(q.get("prompt") or qid)
        lines = [user_answered]
        for entry in answers:
            qid = entry.get("questionId", "")
            prompt = prompts_by_id.get(qid) or qid or question_fallback
            value = (entry.get("text") or "").strip() or skipped
            lines.append(f"- {prompt}\n  -> {value}")
        return "\n".join(lines)
    flat = (text or "").strip() or empty
    return f"{user_answered} {flat}"


def _merge_prompt_packs(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Overlay *override* onto *base*, one nesting level at a time.

    Recursive because a pack's sections are dicts (``loop``, ``notices``): a
    loop that restates ``loop.system`` must not thereby drop ``loop.user`` and
    every notice its engine still emits.
    """
    merged = dict(base)
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = _merge_prompt_packs(current, value)
        else:
            merged[key] = value
    return merged


def _format_ask_user_prompt(ask_user_payload: dict[str, Any]) -> str:
    """Render the ask_user payload as a prompt event-stream clients can show."""
    intro = str(ask_user_payload.get("intro") or "").strip()
    lines: list[str] = []
    for index, question in enumerate(ask_user_payload.get("questions") or [], 1):
        if not isinstance(question, dict):
            continue
        header = str(question.get("header") or "").strip()
        prompt = str(question.get("prompt") or "").strip()
        lines.append(f"{index}. {header + ': ' if header else ''}{prompt}")
    body = "\n".join(lines)
    if intro and body:
        return f"{intro}\n\n{body}"
    return body or intro or _flatten_ask_user_summary(ask_user_payload)


def _flatten_ask_user_summary(ask_user_payload: dict[str, Any]) -> str:
    questions = ask_user_payload.get("questions") or []
    if isinstance(questions, list) and questions:
        prompts = [str(q.get("prompt") or "") for q in questions if isinstance(q, dict)]
        prompts = [p for p in prompts if p]
        if prompts:
            return " | ".join(prompts)
    return str(ask_user_payload.get("question") or "")


def _seed_scope_args(context: UnifiedContext) -> dict[str, Any]:
    """The ``rag`` arguments that carry this turn's retrieval window.

    The knowledge-base seed search runs before the model has chosen anything, so
    it has to read the window the turn itself was asked for. Without this a
    "only this section" question still received whole-book passages in its
    prompt — the tool call would respect the range while the automatic
    pre-retrieval quietly ignored it.
    """
    scope = (context.metadata or {}).get("search_scope")
    if not isinstance(scope, dict):
        return {}
    kind = str(scope.get("scope") or "").strip().lower()
    if not kind:
        return {}
    args: dict[str, Any] = {"scope": kind}
    for key in ("page_from", "page_to"):
        value = scope.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            args[key] = value
    return args


class AgenticLoopPipeline:
    """Run one turn as a single exploring agent loop.

    Subclass to build a loop that is not chat: point the three profile
    attributes below at your own prompt pack and assembler. Everything else —
    the tool surface, dispatch, budgets, capability hooks — is inherited as-is.
    """

    #: Prompt pack this loop reads its copy from, resolved by the prompt
    #: manager as ``<module>/<agent>`` per language.
    prompt_module: str = "chat"
    prompt_agent: str = "agentic_chat"
    #: Optional pack loaded *underneath* the one above, key by key. Most of a
    #: pack is engine copy — tool-call labels, retry notices, the snip marker —
    #: which belongs to the loop machinery rather than to any one loop. A
    #: specialised pack states only what makes it that loop and inherits the
    #: rest from here, so a new notice added to the engine reaches every loop
    #: instead of silently falling back to an English default in all but one.
    prompt_base_module: str | None = None
    prompt_base_agent: str | None = None
    #: Assembler that turns the turn's fragments into the system prompt. The
    #: base one describes chat; a loop with its own protocol supplies its own
    #: (see :meth:`LoopPromptAssembler.foundation_blocks`).
    prompt_assembler_class: type[LoopPromptAssembler] = LoopPromptAssembler
    #: Namespace for the turn's on-disk scratch directory. Deliberately shared
    #: with chat across every loop: ``PathService.is_public_output_path`` keys
    #: the ``/files/outputs`` download route off it, so a per-loop namespace
    #: would make generated files unreachable rather than merely tidier.
    workspace_namespace: str = "chat"

    def __init__(
        self,
        language: str = "en",
        *,
        max_rounds: int | None = None,
        temperature: float | None = None,
        omit_temperature: bool = False,
        reasoning_effort: str | None = None,
        max_tokens: int | None = None,
        initial_tool_choice: str | None = None,
        event_source: str = "chat",
        event_stage: str = "responding",
        emit_result: bool = True,
    ) -> None:
        # Prompt resources fall back to English; the requested output language
        # must still reach the assembler's final language directive.
        self.language = normalize_language(language)
        self.llm_config = get_llm_config()
        self.binding = getattr(self.llm_config, "binding", None) or "openai"
        self.model = getattr(self.llm_config, "model", None)
        self.api_key = getattr(self.llm_config, "api_key", None)
        self.base_url = getattr(self.llm_config, "base_url", None)
        self.api_version = getattr(self.llm_config, "api_version", None)
        self.extra_headers = getattr(self.llm_config, "extra_headers", None) or {}
        self.reasoning_effort = (
            reasoning_effort
            if reasoning_effort is not None
            else getattr(self.llm_config, "reasoning_effort", None)
        )
        # Process-wide registry. Stays the base for the whole turn; the
        # per-turn scoped view lives on ``_tool_view`` (see ``tool_lookup``).
        self.registry: ToolLookup = get_tool_registry()
        self._usage = UsageTracker(model=self.model)
        self._tool_view: ProviderToolView | None = None
        self._deferred_loader: DeferredToolLoader | None = None
        self._deferred_pool: list[Any] = []
        self._exec_enabled = False
        self._kb_manifests: list[KbManifest] = []
        # A selected capability may require one specific tool on the first
        # internal loop round. Later rounds return to model-directed selection.
        self.initial_tool_choice = (initial_tool_choice or "").strip() or None
        # The blocks the turn's system prompt was rendered from, kept for the
        # context-budget breakdown (see ``measure_context_budget``).
        self._last_prompt_blocks: list[PromptBlock] = []
        # The loop engine is capability-neutral. Chat keeps these defaults;
        # capabilities such as visualize can reuse the exact loop while owning
        # their stream namespace and final result envelope.
        self.event_source = str(event_source or "chat")
        self.event_stage = str(event_stage or "responding")
        self.emit_result = bool(emit_result)
        self.last_result: dict[str, Any] | None = None

        try:
            chat_cfg = get_chat_params()
        except Exception as exc:
            logger.warning("Failed to load chat params, using defaults: %s", exc)
            chat_cfg = {}
        try:
            self._chat_temperature = float(chat_cfg.get("temperature", 0.2))
        except (TypeError, ValueError):
            self._chat_temperature = 0.2
        self._max_rounds = _read_int(chat_cfg, key="max_rounds", default=DEFAULT_MAX_ROUNDS)
        self._exploring_max_tokens = _read_int(
            chat_cfg.get("exploring"), key="max_tokens", default=1600
        )
        self._respond_max_tokens = _read_int(
            chat_cfg.get("responding"), key="max_tokens", default=8000
        )
        # Per-capability overrides (e.g. deep solve forwards its own round
        # budget / temperature / answer-token cap, read from the solve
        # settings). Chat itself passes none and keeps the chat_cfg values.
        if max_rounds is not None:
            self._max_rounds = max(1, int(max_rounds))
        if temperature is not None:
            self._chat_temperature = float(temperature)
        self._omit_temperature = bool(omit_temperature)
        if max_tokens is not None:
            self._respond_max_tokens = max(256, int(max_tokens))

        from .reasoning_recovery import ReasoningBudgetRecovery

        self.reasoning_budget_recovery = ReasoningBudgetRecovery.from_config(
            chat_cfg.get("reasoning_budget_recovery"), base_max_tokens=self.loop_max_tokens
        )

        self._prompts: dict[str, Any] = self._load_prompt_pack()
        self._prompt_assembler = self.prompt_assembler_class(
            prompts=self._prompts,
            language=self.language,
        )
        self._client_config = LLMClientConfig(
            linked_provider_id=getattr(self.llm_config, "linked_provider_id", None),
            max_concurrency=getattr(self.llm_config, "max_concurrency", 20),
            requests_per_minute=getattr(self.llm_config, "requests_per_minute", 600),
            llm_network=getattr(self.llm_config, "llm_network", None),
            profile_id=getattr(self.llm_config, "profile_id", None),
            model_id=getattr(self.llm_config, "model_id", None),
            service_name=getattr(self.llm_config, "service_name", None),
            binding=self.binding,
            model=self.model,
            api_key=self.api_key,
            base_url=self.base_url,
            api_version=self.api_version,
            extra_headers=self.extra_headers or None,
            reasoning_effort=self.reasoning_effort,
            wire_api=getattr(self.llm_config, "wire_api", None) or "auto",
            api_format=getattr(self.llm_config, "api_format", None) or "auto",
            context_window=getattr(self.llm_config, "context_window", None),
            capabilities=getattr(self.llm_config, "capabilities", None),
            fallback_configs=getattr(self.llm_config, "fallback_configs", ()) or (),
        )

    def _load_prompt_pack(self) -> dict[str, Any]:
        """This loop's copy, with :attr:`prompt_base_module` merged underneath."""
        pack = self._read_prompt_pack(self.prompt_module, self.prompt_agent)
        if not self.prompt_base_module or not self.prompt_base_agent:
            return pack
        base = self._read_prompt_pack(self.prompt_base_module, self.prompt_base_agent)
        return _merge_prompt_packs(base, pack)

    def _read_prompt_pack(self, module_name: str, agent_name: str) -> dict[str, Any]:
        try:
            return (
                get_prompt_manager().load_prompts(
                    module_name=module_name,
                    agent_name=agent_name,
                    language=self.language,
                )
                or {}
            )
        except Exception as exc:
            logger.warning("Failed to load %s/%s prompts: %s", module_name, agent_name, exc)
            return {}

    @property
    def usage(self) -> UsageTracker:
        return self._usage

    @property
    def tool_lookup(self) -> ToolLookup:
        """Registry to use for this turn.

        The scoped view once ``_prepare_deferred_tools`` has resolved it —
        which is what refuses provider tools the caller is not authorised for
        at dispatch time — and the process registry before that.

        ``getattr`` because tests construct partially-initialised pipelines
        via ``__new__`` (the same reason the mount flags read that way).
        """
        view = getattr(self, "_tool_view", None)
        return view.registry if view is not None else self.registry

    @property
    def max_rounds(self) -> int:
        return max(1, self._max_rounds)

    def effective_max_rounds(self, context: UnifiedContext) -> int:
        """Round budget for this turn, lifted to satisfy any capability minimum.

        A capability that needs guaranteed loop headroom — the subagent
        capability, which must allow its full consult budget plus a finishing
        round — sets ``context.runtime.min_loop_rounds``; the loop honours
        the larger of that and the configured budget. A generic seam (like
        solve's ``solve_max_replans``) so the loop stays capability-agnostic.
        """
        try:
            floor = int(context.runtime.min_loop_rounds or 0)
        except (TypeError, ValueError):
            floor = 0
        return max(self.max_rounds, floor)

    @property
    def exploring_max_tokens(self) -> int:
        return max(128, self._exploring_max_tokens)

    @property
    def respond_max_tokens(self) -> int:
        return max(256, self._respond_max_tokens)

    @property
    def loop_max_tokens(self) -> int:
        """Single per-round token budget for the merged loop.

        The loop has no separate exploring/respond split, so every round —
        including the round that writes the final answer — uses one budget.
        It must be large enough for a full answer; the responding budget is
        that ceiling (tool-only rounds rarely approach it).
        """
        return self.respond_max_tokens

    async def run(self, context: UnifiedContext, stream: StreamBus) -> dict[str, Any]:
        self._bind_reply_language(context)
        if context.runtime.workspace is None:
            from deeptutor.services.workspace import get_content_workspace_service

            context.runtime.workspace = get_content_workspace_service().create_runtime_context(
                capability=context.active_capability or self.workspace_namespace,
                session_id=context.session_id or "direct",
                turn_id=context.runtime.turn_id or self._workspace_key(context),
            )
        _, _, self._exec_enabled, client = await asyncio.gather(
            self._prepare_deferred_tools(context),
            self._prepare_kb_manifests(context),
            self._exec_allowed(context),
            asyncio.to_thread(self._build_openai_client),
        )
        enabled_tools = self._compose_enabled_tools(context)
        use_native_tools = bool(enabled_tools) and self._can_use_native_tool_calling()
        tool_schemas = (
            self._build_llm_tool_schemas(enabled_tools, context) if use_native_tools else None
        )
        from deeptutor.core.response_languages import reply_language_scope
        from deeptutor.services.llm.prompt_cache import cache_turn, tool_name

        core_tools = sorted(tool_name(schema) for schema in (tool_schemas or []))
        if tool_schemas is not None and self._tool_view is not None:
            self._tool_view.attach(tool_schemas)
        if tool_schemas:
            # Reuse the last admitted order, including deferred tools loaded
            # during that turn. Removed/unauthorized tools stay removed.
            prior = (context.runtime.previous_model_turn or {}).get("tools") or []
            order = {item["function"]["name"]: i for i, item in enumerate(prior)}
            core_names = set(core_tools)
            tool_schemas.sort(
                key=lambda item: (
                    tool_name(item) not in core_names,
                    order.get(tool_name(item), len(order))
                    if tool_name(item) not in core_names
                    else 0,
                    tool_name(item),
                )
            )

        from deeptutor.agents.loop.agent_loop import AgentLoop

        loop = AgentLoop(
            pipeline=self,
            context=context,
            stream=stream,
            client=client,
            enabled_tools=enabled_tools if use_native_tools else [],
            tool_schemas=tool_schemas,
        )
        with reply_language_scope(self.language), cache_turn(context, core_tools):
            self.last_result = await loop.run()
        return self.last_result

    # ---- prompt assembly -------------------------------------------------

    def _bind_reply_language(self, context: UnifiedContext) -> None:
        """Use the admitted language even if a fallback constructed a default pipeline."""
        language = context.metadata.get("reply_language")
        if not language and context.metadata.get("reply_language_fixed"):
            language = context.language
        if language and language != self.language:
            self.language = language
            self._prompts = self._load_prompt_pack()
            self._prompt_assembler = self.prompt_assembler_class(
                prompts=self._prompts,
                language=language,
            )

    def _prepare_microcards_runtime_prompt(self, context: UnifiedContext) -> None:
        """Lazily attach optional on-demand microcard guidance into Zone B/C runtime snapshots."""
        meta = context.metadata if isinstance(context.metadata, dict) else None
        if meta is None or "teaching_microcards_prompt" in meta:
            return
        if meta.get("companion_strip_tools") or meta.get("companion_mode") == "companion_life":
            return
        try:
            from deeptutor.services.cognition.microcard_gating import (
                build_microcards_runtime_hint,
                resolve_microcards_gate,
            )

            decision = resolve_microcards_gate(
                context,
                binding=str(getattr(self, "binding", "") or ""),
                model=str(getattr(self, "model", "") or ""),
                base_url=getattr(self, "base_url", None),
            )
            meta["_microcard_gate"] = decision.to_metadata()
            if decision.enabled:
                meta["teaching_microcards_prompt"] = build_microcards_runtime_hint(
                    self.language, decision
                )
        except Exception:
            logger.debug("microcards gate failed; keeping plain prose", exc_info=True)

    def _build_system_prompt(
        self,
        enabled_tools: list[str],
        context: UnifiedContext,
        *,
        include_tool_manifest: bool = True,
    ) -> str:
        self._bind_reply_language(context)
        self._prepare_microcards_runtime_prompt(context)
        # Assemble once, then render: the context-budget breakdown is measured
        # from these very blocks, so a second ``blocks()`` call could drift from
        # the prompt actually sent.
        self._last_prompt_blocks = self._prompt_assembler.blocks(
            context=context,
            tool_manifest=self._tool_manifest(enabled_tools),
            kb_note=self._kb_system_note(context),
            deferred_tools_manifest=(
                self._deferred_tools_manifest() if include_tool_manifest else ""
            ),
            notebook_manifest=self._build_notebook_manifest(),
            workspace_note=self._workspace_system_note(context),
            capability_blocks=self._capability_system_blocks(context),
            include_tool_manifest=include_tool_manifest,
        )
        stable_blocks, self._runtime_snapshots = self._prompt_assembler.split_for_replay(
            self._last_prompt_blocks
        )
        return self._prompt_assembler.render(
            stable_blocks,
            allow_user_override=not bool(context.metadata.get("reply_language_fixed")),
        )

    def _build_loop_messages(
        self,
        *,
        context: UnifiedContext,
        enabled_tools: list[str],
        kb_seed: str = "",
        include_tool_manifest: bool = True,
    ) -> list[dict[str, Any]]:
        """Build the turn's ONE conversation.

        The loop appends each round (assistant + ``role=tool`` results) to
        this list, so the system prompt stays byte-stable for the whole turn
        and the KB cache prefix is preserved. The KB seed rides inside the
        trailing user message, not the system prompt.
        """
        system_prompt = self._build_system_prompt(
            enabled_tools,
            context,
            include_tool_manifest=include_tool_manifest,
        )
        user_content = self._prompt_assembler.user_message(
            context=context,
            kb_seed=kb_seed,
        )
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        history = context.runtime.model_history
        if history is not None:
            from copy import deepcopy

            messages.extend(deepcopy(history))
            # Replayed tool evidence enters this turn's prompt too. Approval
            # remains scoped to the new TurnTrust, never the recorded nonce.
            from deeptutor.runtime.agentic.tool_dispatch import (
                is_trusted_internal_output_tool,
            )

            if any(
                item.get("role") == "tool"
                and not is_trusted_internal_output_tool(str(item.get("name") or ""))
                for item in history
            ):
                context.runtime.trust.turn_tainted_by_untrusted_data = True
        for item in context.conversation_history if history is None else []:
            role = item.get("role")
            content = item.get("content")
            if role in {"user", "assistant"} and isinstance(content, (str, list)):
                message: dict[str, Any] = {"role": role, "content": content}
                if role == "assistant" and isinstance(item.get("_provider_response_state"), dict):
                    message["_provider_response_state"] = item["_provider_response_state"]
                messages.append(message)
            elif role == "system" and isinstance(content, str) and content.strip():
                # ContextBuilder emits the compressed-history summary as a
                # leading system message; deliver it right after the system
                # prompt so compacted turns stay visible to the model.
                header = _prompt_text(
                    self._prompts,
                    ("notices", "conversation_summary_header"),
                    "[Conversation summary]",
                )
                messages.append({"role": "system", "content": f"{header}\n{content}"})
        previous_snapshots = {
            item["_context_snapshot"]: item.get("content")
            for item in messages
            if isinstance(item.get("_context_snapshot"), str)
        }
        snapshots = dict(self._runtime_snapshots)
        # The rolling summary is a runtime fact like any other: it is rewritten
        # when compaction runs, so it must reach the model as a *trailing*
        # snapshot rather than a leading system message. Appended last, a
        # rewrite (and the compaction that causes it) only ever adds bytes after
        # everything the previous request already sent, keeping that request a
        # prompt-cache hit; the snapshot tag makes the unchanged case a no-op on
        # later turns instead of re-appending a fresh copy every turn.
        from deeptutor.services.session.model_history import (
            SUMMARY_SNAPSHOT_NAME,
            summary_snapshot,
        )

        metadata = context.metadata if isinstance(context.metadata, dict) else {}
        summary_row = summary_snapshot(str(metadata.get("conversation_summary") or ""))
        if summary_row is not None:
            snapshots[SUMMARY_SNAPSHOT_NAME] = summary_row["content"]
        # Stage-2 page_lookup arbitration (strictly AFTER pre_loop() sets brief_page_answer).
        if bool(context.extension("reading").get("brief_page_answer")):
            from deeptutor.services.cognition.pedagogy_policy import compile_turn_delta

            page_delta = compile_turn_delta(
                language=str(context.language or self.language or "en"),
                is_page_lookup=True,
            )
            metadata["turn_pedagogy_snapshot"] = page_delta
            metadata["effective_pedagogy"] = "direct"
            metadata["pedagogy_stage"] = "direct"
            metadata["skip_answer_review"] = True
            if isinstance(metadata.get("turn_pedagogy_meta"), dict):
                tpm = dict(metadata["turn_pedagogy_meta"])
                tpm["stage"] = "direct"
                tpm["feynman_skippable"] = False
                tpm["one_bite_has_more"] = False
                tpm["suppress_micro_check_bar"] = True
                metadata["turn_pedagogy_meta"] = tpm
        pedagogy_snap = str(metadata.get("turn_pedagogy_snapshot") or "").strip()
        sidebar = snapshots.pop("sidebar_tutor_context", "")
        previous_snapshots.pop("sidebar_tutor_context", None)
        previous_snapshots.pop("pedagogy_guidance", None)
        for name in sorted(previous_snapshots.keys() - snapshots.keys()):
            snapshots[name] = (
                f"[Runtime context: {name}]\nThis section is now empty; earlier values no longer apply."
            )
        # Already-sent snapshots belong to the cache prefix; append their updates.
        self._model_turn_start = len(messages)
        for name, snapshot in snapshots.items():
            if previous_snapshots.get(name) != snapshot:
                messages.append({"role": "user", "content": snapshot, "_context_snapshot": name})
        companion_tail = str(metadata.get("companion_ephemeral_tail") or "").strip()
        snip_constraints = ""
        breakdown = metadata.get("reading_breakdown")
        if breakdown in ("selection", "unit"):
            selected = breakdown == "selection"
            if self.language.startswith("zh"):
                scope = "本次选区中的文字或截图" if selected else "本页或本节中的第一道题"
                snip_constraints = (
                    f"只看{scope}。题干不全只问缺哪一处，不从其他位置拼题。"
                    "用两三句话说明第一步的依据和一个易错点，最后只问一个学生能动笔回答的问题。"
                    "留给学生算，先不说答案。"
                )
            else:
                scope = (
                    "the selected text or crop"
                    if selected
                    else "the first problem on this page or in this section"
                )
                snip_constraints = (
                    f"Use only {scope}. Ask for missing details instead of filling gaps from elsewhere. "
                    "Explain a first move and a specific pitfall. End with one unanswered question. "
                    "Leave the calculation and answer to the learner."
                )
        elif _is_generic_reading_snip_turn(context):
            snip_constraints = (
                _SNIP_FAST_SOLVE_CONSTRAINTS_ZH
                if self.language == "zh"
                else _SNIP_FAST_SOLVE_CONSTRAINTS_EN
            )
        prefix_parts = [p for p in (companion_tail, snip_constraints) if p]
        effective_user_content = (
            f"{chr(10).join(prefix_parts)}\n\n{user_content}" if prefix_parts else user_content
        )
        if sidebar:
            messages.append({"role": "user", "content": sidebar, "_ephemeral_turn": True})
        if pedagogy_snap:
            if self._prompt_assembler._is_peer_persona_active(context):
                pedagogy_snap = self._prompt_assembler._adapt_policy_base_for_peer(pedagogy_snap)
            messages.append(
                {
                    "role": "user",
                    "content": f"[Runtime context: pedagogy_guidance]\n{pedagogy_snap}",
                    "_ephemeral_turn": True,
                }
            )
        messages.append({"role": "user", "content": effective_user_content})
        return self._prepare_messages_with_attachments(messages, context)

    def _finish_exhausted_instruction(self) -> str:
        return self._prompt_assembler.finish_exhausted_instruction()

    def _settle_exhausted_instruction(self) -> str:
        return self._prompt_assembler.settle_exhausted_instruction()

    def _tool_manifest(self, enabled_tools: list[str], *, concise: bool = False) -> str:
        names = list(enabled_tools)
        if self._deferred_loader is not None:
            for name in sorted(self._deferred_loader.loaded_names):
                if name not in names:
                    names.append(name)
        try:
            return self.tool_lookup.build_prompt_text(
                names,
                format="list" if concise else "list_with_usage",
                language=self.language,
            )
        except TypeError:
            return self.tool_lookup.build_prompt_text(names)
        except Exception:
            logger.warning("failed to build tool prompt text", exc_info=True)
            return ""

    def _tool_result_snip_marker(self) -> str:
        return self._t(
            "notices.tool_result_snipped",
            default=(
                "[earlier tool result snipped to stay within context window; "
                "call the same tool again if the content is still needed]"
            ),
        )

    def _prepare_messages_with_attachments(
        self,
        messages: list[dict[str, Any]],
        context: UnifiedContext,
    ) -> list[dict[str, Any]]:
        return prepare_multimodal_messages(
            messages,
            context.attachments,
            binding=self.binding,
            model=self.model,
        ).messages

    # ---- deferred tools / tool composition ------------------------------

    @staticmethod
    def _is_partner_turn(context: UnifiedContext) -> bool:
        """Whether this turn runs under a partner's synthetic scope.

        A partner turn executes as a synthetic non-admin user but acts as the
        admin owner's extension. Authorization for these turns travels through
        context metadata (the owner-scoped ``mcp_tools_filter`` / exec gate),
        not the synthetic user's grant file — so callers must bypass real-user
        grant resolution and defer to that metadata whitelist instead.
        """
        return str((context.metadata or {}).get("source") or "") == "partner"

    async def _prepare_deferred_tools(self, context: UnifiedContext) -> None:
        """Resolve this turn's external-provider (MCP / CLI) tool surface.

        The policy — grant intersection, resource-derived grants, filtering,
        the progressive-disclosure loader, the manifest — lives in
        ``runtime.providers``. All the pipeline owns is translating the turn's
        context into a :class:`ToolScope`.
        """
        self._pageindex_providers: set[str] = set()
        self._pageindex_oss_instructions = ""
        pageindex_tools: list[Any] = []
        try:
            for kb, bundle in await self._pageindex_sdk_tool_bundles(context):
                self._pageindex_providers.add(bundle.provider)
                if bundle.provider == "pageindex-oss":
                    self._pageindex_oss_instructions += bundle.instructions + "\n"
                pageindex_tools.extend(bundle.tools)
        except Exception:
            logger.warning("PageIndex SDK tool preparation failed", exc_info=True)
        try:
            view = await build_tool_view(
                base_registry=self.registry,
                scope=self._tool_scope(context),
                language=self.language,
                refusal_message=self._t(
                    "notices.tool_not_available",
                    default=(
                        "This tool is not available in this conversation. Only "
                        "the tools listed in the prompt can be called."
                    ),
                ),
                overlay_tools=pageindex_tools,
                preloaded_names=[tool.name for tool in pageindex_tools],
            )
        except Exception:
            # ``build_tool_view`` is contractually non-raising; this is defence
            # in depth because it is the turn's first await — a failure here
            # would kill the turn before a single stream event is emitted.
            logger.warning("deferred-tool preparation failed", exc_info=True)
            view = ProviderToolView.empty(self.registry)
        self._tool_view = view
        self._deferred_loader = view.loader
        # Kept as a plain list: the context-budget chip counts the provider
        # tools whose schemas never entered the window.
        self._deferred_pool = list(view.pool)

    def _tool_scope(self, context: UnifiedContext) -> ToolScope:
        """Per-turn policy inputs for the provider layer."""
        from deeptutor.services.workspace.resources import current_resources

        selected_mcp = current_resources().mcp
        raw_filter = context.metadata.get("mcp_tools_filter")
        return ToolScope(
            owner_id=self._current_owner_id(),
            workspace_mcp=frozenset(selected_mcp) if selected_mcp is not None else None,
            is_partner=self._is_partner_turn(context),
            session_id=context.session_id,
            caller_whitelist=(
                frozenset(str(name) for name in raw_filter)
                if isinstance(raw_filter, list)
                else None
            ),
            exclusive_capability=self._exclusive_capability_active(context),
        )

    async def _pageindex_sdk_tool_bundles(self, context: UnifiedContext):
        if not self._selected_kbs(context):
            return []
        from deeptutor.services.rag.document_tools import selected_document_bundles

        return await selected_document_bundles(self._selected_kbs(context))

    def _deferred_tools_manifest(self) -> str:
        view = getattr(self, "_tool_view", None)
        return view.manifest if view is not None else ""

    async def _exec_allowed(self, context: UnifiedContext) -> bool:
        try:
            from deeptutor.core.request_context import get_lan_companion_device
            from deeptutor.multi_user.context import get_current_user
            from deeptutor.multi_user.tool_access import exec_override
            from deeptutor.services.sandbox import IsolationLevel, get_sandbox_service

            if get_lan_companion_device() is not None or exec_override() is False:
                return False
            level = await get_sandbox_service().isolation_level()
            if level is IsolationLevel.SYSTEM:
                return True
            if level is IsolationLevel.APPLICATION:
                return bool(get_current_user().is_admin)
            # IsolationLevel.OFF (e.g. default Windows desktop without Docker/bwrap):
            # expose `exec` strictly in read-only pure-math mode so SymPy/math
            # verification works out-of-the-box while shell, C/C++, and host I/O
            # remain fail-closed in ExecTool and tool_dispatch.
            if level is IsolationLevel.OFF:
                if not bool(get_current_user().is_admin):
                    return False
                if isinstance(context.metadata, dict):
                    context.metadata["_exec_pure_math_only"] = True
                return True
            return False
        except Exception:
            logger.warning("exec policy gate failed; disabling exec", exc_info=True)
            return False

    def _inline_visuals_available(self, context: UnifiedContext) -> bool:
        try:
            from deeptutor.modules.catalog import contribution_enabled

            if not (
                contribution_enabled("tools", "visualize_guide")
                and contribution_enabled("tools", "show_inline_visual")
            ):
                return False
            from deeptutor.visualizers.inline_gating import resolve_inline_visuals_gate

            decision = resolve_inline_visuals_gate(
                context,
                binding=str(getattr(self, "binding", "") or ""),
                model=str(getattr(self, "model", "") or ""),
                base_url=getattr(self, "base_url", None),
            )
            if isinstance(context.metadata, dict):
                context.metadata["_inline_visual_gate"] = decision.to_metadata()
            if decision.enabled:
                return True
            if decision.reason == "disabled_feynman_invite":
                # Keep `visualize_guide` + `show_inline_visual` in the canonical
                # tool schema list on Turn 1 whenever Turn 2 (`direct`) would mount
                # them, preserving KV prompt-cache prefix parity across Turn 1 -> Turn 2
                # while `loop_host` enforces `tool_choice="none"` on Turn 1.
                probe_meta = dict(context.metadata or {})
                probe_meta["pedagogy_stage"] = "direct"
                probe_ctx = UnifiedContext(
                    session_id=context.session_id,
                    user_message=context.user_message,
                    knowledge_bases=list(context.knowledge_bases or ()),
                    enabled_tools=list(context.enabled_tools or ()),
                    active_capability=context.active_capability,
                    language=context.language,
                    metadata=probe_meta,
                )
                probe_decision = resolve_inline_visuals_gate(
                    probe_ctx,
                    binding=str(getattr(self, "binding", "") or ""),
                    model=str(getattr(self, "model", "") or ""),
                    base_url=getattr(self, "base_url", None),
                )
                return probe_decision.enabled
            return False
        except Exception:
            logger.debug("inline visuals gate failed; disabling", exc_info=True)
            return False

    def _compose_enabled_tools(self, context: UnifiedContext) -> list[str]:
        # The reader supplies the crop, selected text or current unit for
        # this turn. Additional lookups could pull in a different exercise.
        if (context.metadata or {}).get("reading_breakdown") in ("selection", "unit"):
            return []
        is_partner = self._is_partner_turn(context)
        scientific = False

        # Deterministic no-KB gate (``core/grounding``). A textbook / page
        # question in a conversation with nothing mounted must not be handed
        # ``exec`` and the workspace surface: that is how "cite page 21 of the
        # book" became `workspace_list` → `pip list` → an environment-variable
        # scan, 8 tool calls and 129 s, answered from a stray screenshot. The
        # learner is told to mount the book instead (the notice rides in the
        # sidebar system context); this removes the alternative the model kept
        # choosing. Partner turns and turns whose message explicitly asks for
        # the local machine are untouched.
        # Selected-text tutoring is exempt, exactly as it is for the executor's
        # prompt notice: the learner's highlighted passage is its own ground
        # truth, so an empty ``knowledge_bases`` there is not a missing book.
        # R80: Daily companion friend chat detaches heavy tutoring tool schemas
        # (saves ~2,000 tool tokens/turn & prevents educational workflow hijacking).
        if (context.metadata or {}).get("companion_strip_tools"):
            return []
        # Note: Keep the canonical tool list intact on `feynman_invite` turns so
        # Turn 1 and Turn 2 share the exact same `(system + tools + runtime_ctx)`
        # KV prompt-cache prefix; `loop_host` enforces `tool_choice="none"` on
        # `feynman_invite` turns so zero tool calls execute while cache hit rate
        # stays high (~75-92% instead of collapsing to ~11%).

        selection_tutor = bool((context.metadata or {}).get("selection_tutor_context"))
        withhold_local_tools = (
            not is_partner
            and not selection_tutor
            and grounding.should_withhold_local_tools(
                knowledge_bases=context.knowledge_bases,
                book_references=(context.metadata or {}).get("book_references"),
                reading_references=(context.metadata or {}).get("reading_references"),
                reading_material_id=(context.metadata or {}).get("reading_material_id"),
                user_text=context.user_message,
            )
        )
        # A limited tutoring reply must not become a blocking quiz through
        # the model's generic clarification tool. Runtime consent and
        # capability-owned approval flows are independent of this tool.
        quiet_chat = (
            not is_partner
            and (context.active_capability or "chat") == "chat"
            and (context.metadata or {}).get("reply_scope")
            in {"hint", "explain_only", "brief", "quiz_only"}
        )
        suppressed: tuple[str, ...] = (
            (_PARTNER_SUPPRESSED_TOOLS if is_partner else ())
            + (grounding.WITHHELD_TOOL_NAMES if withhold_local_tools else ())
            + (("ask_user",) if quiet_chat else ())
        )

        def has_book_authoring():
            return False

        from deeptutor.capabilities.explore_context.capability import (
            classify_explore_strategy,
        )

        explore_plan = classify_explore_strategy(context)
        composed = compose_enabled_tools(
            registry=self.tool_lookup,
            requested_tools=context.enabled_tools,
            optional_whitelist=LOOP_OPTIONAL_TOOLS,
            mount_flags=ToolMountFlags(
                has_scientific_research=scientific,
                # PageIndex KBs are read via the preloaded MCP tools, not rag —
                # a conversation with only PageIndex KBs doesn't mount rag at all.
                # Excludes KBs owned by an exclusive capability (an Obsidian vault
                # is read via its own tools, never rag) so a pure-vault turn still
                # doesn't mount rag, while co-selected LlamaIndex KBs do (#650).
                has_kb=bool(self._coexisting_rag_kbs(context)),
                # Bucket 0/1/2 non-transcript sources expose read_source for
                # on-demand fallback; Bucket 3 (hs-*/pg-* transcripts or macro)
                # keeps physical isolation with has_sources=False.
                has_sources=explore_plan.has_sources,
                has_book_authoring=has_book_authoring(),
                has_memory=user_has_memory(),
                has_notebooks=user_has_notebooks(),
                # A partner turn mounts the bank even when it is still empty:
                # the tool's record action must be available to file the FIRST
                # wrong question the learner owns up to (#1244). Product chat
                # keeps the entries-exist gate.
                has_question_bank=user_has_question_bank() or partner_can_record_questions(),
                has_skills=bool(context.skills_manifest),
                has_deferred_tools=getattr(self, "_deferred_loader", None) is not None,
                has_exec=getattr(self, "_exec_enabled", False),
                # Reaching a mastery topic is a chat-wide affordance, not part
                # of any capability: the learner names what they are studying
                # and gets a card that opens the real study screen. Only the
                # atlas listing is withheld from a mastery turn, which reads
                # its own through ``mastery_paths``.
                has_mastery_nav=self._mastery_nav_available(context),
                has_mastery_topics=(
                    self._mastery_nav_available(context)
                    and not context.metadata.get("mastery_mode")
                ),
                has_edugraph=(not withhold_local_tools and edugraph_tools_available()),
                has_inline_visuals=(
                    not withhold_local_tools and self._inline_visuals_available(context)
                ),
            ),
            capability_owned=self._capability_owned_tools(context),
            exclusive=self._exclusive_capability_active(context),
            builtin_whitelist=(
                set(context.allowed_builtin_tools)
                if context.allowed_builtin_tools is not None
                else None
            ),
            # Partners get the partner_* memory/history tools force-mounted and
            # chat's read_memory/write_memory suppressed — the split-memory model
            # (own workspace writable, owner's memory read-only) lives in those
            # tools, not in chat's.
            forced=PARTNER_BUILTIN_TOOL_NAMES if is_partner else (),
            suppressed=suppressed,
        )
        composed = drop_unconfigured_generation_tools(composed)
        lookup_get = getattr(self.tool_lookup, "get", None)
        if (
            not withhold_local_tools
            and callable(lookup_get)
            and lookup_get("workspace_export") is not None
        ):
            composed.append("workspace_export")
        return list(dict.fromkeys(composed))

    def _mastery_nav_available(self, context: UnifiedContext) -> bool:
        """Whether this turn should be able to point at a mastery topic.

        Resolved once per turn and cached on the context: the gate opens a
        SQLite connection, and the two flags derived from it are read
        independently.
        """
        cached = context.metadata.get("_mastery_nav_available")
        if isinstance(cached, bool):
            return cached
        available = user_has_mastery_topics()
        context.metadata["_mastery_nav_available"] = available
        return available

    def _active_loop_capabilities(self, context: UnifiedContext) -> tuple[LoopExtension, ...]:
        return active_loop_capabilities(context)

    @staticmethod
    def _exclusive_capability_active(context: UnifiedContext) -> bool:
        """True when a knowledge capability owns the turn (replaces the surface).

        The capability's own tools replace chat's built-ins. rag scaffolding
        (mount / KB seed / kb note) is still provided for any co-selected KBs the
        capability does NOT own — see ``_coexisting_rag_kbs`` (issue #650).
        """
        return any_exclusive_capability_active(context)

    def _capability_owned_tools(self, context: UnifiedContext) -> tuple[str, ...]:
        """The active capabilities' own tools — added on top of chat's full surface."""
        names: list[str] = []
        for cap in self._active_loop_capabilities(context):
            names.extend(cap.owned_tools)
        return tuple(names)

    def _capability_rebinding_tools(self, context: UnifiedContext) -> frozenset[str]:
        """Tools that repoint the rest of the round at a different target.

        Optional, like ``pre_loop``: a capability declares the tools whose
        effect the round's other calls must see (``mastery_switch`` moves the
        turn onto another path), and the dispatcher runs them first and
        re-binds the rest against the result.
        """
        names: list[str] = []
        for cap in self._active_loop_capabilities(context):
            names.extend(getattr(cap, "rebinding_tools", ()) or ())
        return frozenset(names)

    def _capability_system_blocks(self, context: UnifiedContext):
        blocks = []
        for cap in self._active_loop_capabilities(context):
            static = getattr(cap, "static_system_block", None)
            providers = (
                (static, cap.runtime_state_block) if callable(static) else (cap.system_block,)
            )
            for provide in providers:
                block = provide(context, language=self.language, prompts=self._prompts)
                if block is not None:
                    blocks.append(block)
        return blocks

    def _capability_pre_loop_seed(self, context: UnifiedContext) -> str:
        seeds = [
            seed.strip()
            for cap in self._active_loop_capabilities(context)
            if (seed := cap.pre_loop_seed(context))
        ]
        return "\n\n".join(seed for seed in seeds if seed)

    def _capability_skips_kb_seed(self, context: UnifiedContext) -> bool:
        """Let an active capability say this turn's message is not a query.

        The KB seed searches the raw user message. That is right for a
        question, and wrong for a quiz pick like "A": the search has no
        context and short-query backends reject it (#1624). The KBs stay
        mounted, so the model can still retrieve with a real query.
        """
        for cap in self._active_loop_capabilities(context):
            hook = getattr(cap, "skip_kb_seed", None)
            if not callable(hook):
                continue
            try:
                if hook(context):
                    return True
            except Exception:
                logger.warning(
                    "kb seed hook failed for capability %s",
                    getattr(cap, "name", "?"),
                    exc_info=True,
                )
        return False

    def _capability_settlement_recovery(
        self,
        context: UnifiedContext,
    ) -> tuple[str, tuple[str, ...]] | None:
        """Ask for a receipt-backed, restricted final tool action after settlement."""
        for cap in self._active_loop_capabilities(context):
            hook = getattr(cap, "settlement_recovery", None)
            if not callable(hook):
                continue
            try:
                recovery = hook(context)
            except Exception:
                logger.warning("Settlement recovery failed for %s", cap.name, exc_info=True)
                continue
            if recovery is not None:
                return recovery
        return None

    def _capability_finish_instruction(self, context: UnifiedContext, final_text: str) -> str:
        """Let an active capability reject a narrow tool-less finish once.

        This is a protocol guard, not a content generator: capabilities return
        a short instruction only when their own state proves that required tool
        work remains. A guard failure must not sink the learner's answer.
        """
        for cap in self._active_loop_capabilities(context):
            hook = getattr(cap, "finish_instruction", None)
            if not callable(hook):
                continue
            try:
                instruction = hook(context, final_text)
            except Exception:
                logger.warning(
                    "finish guard failed for capability %s",
                    getattr(cap, "name", "?"),
                    exc_info=True,
                )
                continue
            content = str(instruction or "").strip()
            if content:
                return content
        return ""

    def _capability_tool_round_output_policy(
        self,
        context: UnifiedContext,
        final_text: str,
        tool_names: tuple[str, ...],
    ) -> str:
        """Let a finish-guard capability classify a tool round's prose."""
        for cap in self._active_loop_capabilities(context):
            hook = getattr(cap, "tool_round_output_policy", None)
            if not callable(hook):
                continue
            try:
                policy = str(hook(context, final_text, tool_names) or "").strip()
            except Exception:
                logger.warning(
                    "tool-round policy failed for capability %s",
                    getattr(cap, "name", "?"),
                    exc_info=True,
                )
                continue
            if policy in {"publish", "discard"}:
                return policy
        return ""

    def _capability_final_text_override(
        self,
        context: UnifiedContext,
        final_text: str,
    ) -> str | None:
        """Return a capability-owned canonical answer after private protocol work."""
        for cap in self._active_loop_capabilities(context):
            hook = getattr(cap, "final_text_override", None)
            if not callable(hook):
                continue
            try:
                override = hook(context, final_text)
            except Exception:
                logger.warning(
                    "final-text override failed for capability %s",
                    getattr(cap, "name", "?"),
                    exc_info=True,
                )
                continue
            if override is not None:
                return str(override).strip()
        return None

    def _has_capability_finish_guard(self, context: UnifiedContext) -> bool:
        """Whether a capability may need to inspect a tool-less finish first."""
        return any(
            callable(getattr(cap, "finish_instruction", None))
            for cap in self._active_loop_capabilities(context)
        )

    def _capability_buffers_visible_output(self, context: UnifiedContext) -> bool:
        """Whether an active capability must see a round before the user does.

        Buffering a round costs the turn its streaming: nothing reaches the
        reader until the round is complete and its protocol has ruled. That is
        the right trade only for a capability whose rounds are *protocol
        artefacts* — a visualization payload, a private invoke/no-invoke
        decision — where the prose either never belongs to the reader or is
        republished verbatim by ``final_text_override`` and would otherwise
        appear twice.

        Ordinary tutoring and authoring prose streams immediately. Finish
        checks may request more tool work, but cannot withdraw public text.

        Declared explicitly rather than inferred, because the two groups are
        indistinguishable from their hooks: both define ``finish_instruction``.
        """
        return any(
            bool(getattr(cap, "buffers_visible_output", False))
            for cap in self._active_loop_capabilities(context)
        )

    async def _capability_pre_loop_briefings(
        self,
        context: UnifiedContext,
        stream: StreamBus,
        *,
        include_names: set[str] | None = None,
        exclude_names: set[str] | None = None,
    ) -> str:
        """Run each active capability's optional async ``pre_loop`` hook and
        join their returned blocks into one seed fragment.

        The hook is optional (read via ``getattr`` so plain capabilities are
        unaffected) and runs once before the answer loop's first LLM call —
        see the ``pre_loop`` note on :class:`LoopExtension`. Failures are
        swallowed: a pre-pass is best-effort grounding and must never sink the
        turn.
        """
        blocks: list[str] = []
        for cap in self._active_loop_capabilities(context):
            cap_name = str(getattr(cap, "name", "") or "")
            if include_names is not None and cap_name not in include_names:
                continue
            if exclude_names is not None and cap_name in exclude_names:
                continue
            hook = getattr(cap, "pre_loop", None)
            if not callable(hook):
                continue
            try:
                block = await hook(context, stream, usage=self._usage)
            except Exception:
                logger.warning(
                    "pre_loop hook failed for capability %s",
                    getattr(cap, "name", "?"),
                    exc_info=True,
                )
                continue
            content = (getattr(block, "content", "") or "").strip()
            if content:
                blocks.append(content)
        return "\n\n".join(blocks)

    def _build_llm_tool_schemas(
        self,
        enabled_tools: list[str],
        context: UnifiedContext,
    ) -> list[dict[str, Any]]:
        schemas = self.tool_lookup.build_openai_schemas(enabled_tools)
        for schema in schemas:
            function = schema.get("function") if isinstance(schema, dict) else None
            if not isinstance(function, dict):
                continue
            parameters = function.get("parameters")
            if not isinstance(parameters, dict):
                continue
            properties = parameters.get("properties") or {}
            if function.get("name") == "rag" and isinstance(properties, dict):
                if isinstance(properties.get("query"), dict):
                    properties["query"].setdefault("minLength", 1)
            if function.get("name") == "geogebra_analysis" and isinstance(properties, dict):
                properties.pop("image_base64", None)
                required = parameters.get("required")
                if isinstance(required, list):
                    parameters["required"] = [n for n in required if n != "image_base64"]
            if (
                function.get("name") == "exec"
                and bool((context.metadata or {}).get("_exec_pure_math_only"))
                and isinstance(properties, dict)
            ):
                function["description"] = (
                    "Run read-only pure-math Python verification (sympy, math, fractions, "
                    "decimal, cmath, statistics, itertools) inside the built-in zero-secret "
                    "pure-math sandbox to verify integrals, derivatives, limits, equations, "
                    "and numerical calculations. Put Python source in `code`; shell, C/C++, "
                    "file I/O, and network access are disabled."
                )
                if isinstance(properties.get("language"), dict):
                    properties["language"]["enum"] = ["python"]
                    properties["language"]["description"] = (
                        "Execution language (read-only pure-math Python only in this session)."
                    )
            parameters["additionalProperties"] = False
        return schemas

    # ---- notebook / context helpers -------------------------------------

    def _build_notebook_manifest(self) -> str:
        choices = self._notebook_choices_full()
        if not choices:
            return ""
        capped = choices[:30]
        lines = [
            "[用户的收藏夹列表]" if self.language == "zh" else "[User's favorites collections]"
        ]
        for entry in capped:
            nid = entry.get("id", "")
            name = entry.get("name", nid)
            count = entry.get("record_count", 0)
            lines.append(f"- `{nid}` - {name} ({count} records)")
        if len(choices) > len(capped):
            lines.append(
                f"... (+{len(choices) - len(capped)} more; call `list_favorites` to see the rest)"
            )
        return "\n".join(lines)

    @staticmethod
    def _notebook_choices_full() -> list[dict[str, Any]]:
        try:
            from deeptutor.services.notebook import get_notebook_manager

            notebooks = get_notebook_manager().list_notebooks() or []
        except Exception:
            return []
        rows: list[dict[str, Any]] = []
        for nb in notebooks:
            nid = str(nb.get("id") or "").strip()
            if not nid:
                continue
            name = str(nb.get("name") or nb.get("title") or nid).strip() or nid
            try:
                count = int(nb.get("record_count") or 0)
            except (TypeError, ValueError):
                count = 0
            rows.append({"id": nid, "name": name, "record_count": count})
        return rows

    @staticmethod
    def _notebook_choices() -> list[dict[str, str]]:
        return [
            {"id": str(row["id"]), "name": str(row["name"])}
            for row in AgenticLoopPipeline._notebook_choices_full()
        ]

    # ---- tool execution --------------------------------------------------

    async def _execute_tool_call(
        self,
        tool_name: str,
        tool_args: dict[str, Any],
        *,
        stream: StreamBus | None = None,
        retrieve_meta: dict[str, Any] | None = None,
        context: UnifiedContext | None = None,
        canonical_name: str | None = None,
    ) -> dict[str, Any]:
        from deeptutor.runtime.agentic import execute_tool_call

        stream = stream or StreamBus()
        registry = (
            _TurnRagCachedRegistry(self.tool_lookup, context)
            if context is not None
            else self.tool_lookup
        )
        return await execute_tool_call(
            registry=registry,
            tool_name=tool_name,
            tool_args=tool_args,
            search_context=context if (canonical_name or tool_name) == "web_search" else None,
            stream=stream,
            source=self.event_source,
            stage=self.event_stage,
            retrieve_meta=retrieve_meta,
            empty_tool_result_message=self._t("notices.empty_tool_result"),
            start_retrieval_message=self._t(
                "notices.start_retrieval", default="Starting retrieval"
            ),
            retrieve_label=self._t("labels.retrieve", default="Retrieve"),
            tool_error_message_factory=tool_error_message_factory(self._t),
        )

    async def _dispatch_tool_calls(
        self,
        *,
        tool_calls: list[dict[str, Any]],
        context: UnifiedContext,
        stream: StreamBus,
        iteration_index: int,
        stage: str = "exploring",
    ) -> DispatchOutcome:
        # Capabilities may bind records to text the turn has actually published.
        # Model messages also contain discarded/private prose and are not proof
        # of delivery. The callback reads the existing bus; it adds no ledger.
        context.extension("published_assistant_content")["snapshot"] = lambda: (
            stream.public_content_snapshot(source=self.event_source, stage=stage)
        )
        too_many = None
        if len(tool_calls) > MAX_PARALLEL_TOOL_CALLS:
            too_many = self._t(
                "notices.too_many_tool_calls",
                requested=len(tool_calls),
                limit=MAX_PARALLEL_TOOL_CALLS,
            )
        outcome = await dispatch_tool_calls(
            tool_calls=tool_calls,
            context=context,
            stream=stream,
            source=self.event_source,
            stage=stage,
            iteration_index=iteration_index,
            registry=_TurnRagCachedRegistry(self.tool_lookup, context),
            kwarg_augmenter=self._augment_tool_kwargs,
            rebinding_tools=self._capability_rebinding_tools(context),
            retrieve_meta_factory=lambda meta, tn, ta: self._retrieve_trace_metadata(
                meta, context=context, tool_name=tn, tool_args=ta
            ),
            tool_call_label=self._t("labels.tool_call", default="Tool call"),
            retrieve_label=self._t("labels.retrieve", default="Retrieve"),
            empty_tool_result_message=self._t("notices.empty_tool_result"),
            start_retrieval_message=self._t(
                "notices.start_retrieval", default="Starting retrieval"
            ),
            too_many_tool_calls_message=too_many,
            tool_error_message_factory=tool_error_message_factory(self._t),
            trace_id_prefix=f"{self.event_source}-loop",
        )
        for tool_meta in (outcome.tool_metadata_by_id or {}).values():
            if not isinstance(tool_meta, dict):
                continue
            mat_id = str(tool_meta.get("material_id") or "").strip()
            render_mode = str(tool_meta.get("render_mode") or "").strip().lower()
            if mat_id and render_mode:
                context.extension("reading").setdefault("material_render_modes", {})[mat_id] = (
                    render_mode
                )
        return outcome

    async def _notify_pause_hooks(
        self,
        context: UnifiedContext,
        hook_name: str,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        """Tell the active loop capabilities about an ``ask_user`` boundary.

        These hooks record side state (a mastery path commits the question's
        awaiting/answered transitions here) — they do not produce the reply.
        So one failing is a bookkeeping problem, not a reason to throw away a
        turn the learner is in the middle of: log it and keep the conversation
        alive, rather than surfacing a traceback where a question should be.
        """
        for capability in self._active_loop_capabilities(context):
            hook = getattr(capability, hook_name, None)
            if not callable(hook):
                continue
            try:
                await hook(*args, **kwargs)
            except Exception:
                logger.warning(
                    "Loop capability %s failed in %s",
                    getattr(capability, "name", type(capability).__name__),
                    hook_name,
                    exc_info=True,
                )

    async def _await_user_reply_and_resolve(
        self,
        *,
        context: UnifiedContext,
        stream: StreamBus,
        dispatch: DispatchOutcome,
    ) -> bool:
        ask_user = (dispatch.pause_payload or {}).get("ask_user") or {}
        await self._notify_pause_hooks(context, "on_user_pause", context, ask_user)
        waiter = context.runtime.wait_for_user_reply
        if not callable(waiter):
            await self._emit_terminator_final_response(
                stream,
                {
                    "tool_name": (dispatch.pause_payload or {}).get("tool_name", "ask_user"),
                    "content": _flatten_ask_user_summary(ask_user),
                    "metadata": {"ask_user": ask_user},
                },
            )
            return False

        # The turn is about to park in ``waiting_input`` until the reply queue
        # yields. Executor-side state is not visible to clients that only read
        # the event stream, so announce the pause here: without it such clients
        # see no events at all and cannot tell a pending question from a hang.
        async def _emit_wait_for_input() -> None:
            await stream.emit(
                StreamEvent(
                    type=StreamEventType.WAIT_FOR_INPUT,
                    source=self.event_source,
                    stage=self.event_stage,
                    content=_format_ask_user_prompt(ask_user),
                    metadata={
                        "ask_user": ask_user,
                        "tool_call_id": dispatch.pause_tool_call_id,
                    },
                )
            )

        if getattr(waiter, "_supports_on_ready", False):
            raw_reply = await waiter(on_ready=_emit_wait_for_input)
        else:
            await _emit_wait_for_input()
            raw_reply = await waiter()
        if raw_reply is None:
            return False
        reply_text, answers = _normalise_user_reply(raw_reply)
        context.runtime.trust.decide(ask_user, answers)
        await self._notify_pause_hooks(
            context,
            "on_user_resume",
            context,
            ask_user,
            reply_text=reply_text,
            answers=answers,
        )
        # The reply happened, so it belongs in the transcript whether or not the
        # loop goes on — emit the trace before deciding to stop.
        meta: dict[str, Any] = {
            "trace_kind": "user_reply",
            "ask_user_resolved": True,
            "ask_user_tool_call_id": dispatch.pause_tool_call_id,
            "reply_preview": (reply_text or "")[:200],
        }
        if answers:
            meta["answers"] = list(answers)
        await stream.progress(
            "",
            source=self.event_source,
            stage=self.event_stage,
            metadata=meta,
        )

        # Neutral stop signal for loop plugins (e.g. a crisis redirect): the
        # outer capability owns the final message, so skip further LLM rounds.
        # Everything below only exists to feed the answer back to the model.
        if context.interaction.end_loop or context.metadata.get(END_LOOP):
            return False

        workspace_export_message = await self._resolve_workspace_export(
            context=context,
            dispatch=dispatch,
            reply_text=reply_text,
            answers=answers,
        )

        # If the pause was a TurnTrust tool-approval gate, execute the exact
        # approved call once at the pause boundary (no redundant LLM retry and
        # zero risk of argument drift triggering a second prompt).
        approved_exec = context.runtime.trust.consume_approved_exec(
            getattr(context.runtime.workspace, "workspace_id", "")
        )
        is_tool_approval = any(
            isinstance(q, dict) and isinstance(q.get("approval"), dict)
            for q in (ask_user.get("questions") or [])
        )
        if approved_exec is not None:
            exec_res = await self._execute_tool_call(
                approved_exec["tool_name"],
                approved_exec["exec_args"],
                stream=stream,
                context=context if approved_exec.get("canonical") == "web_search" else None,
                canonical_name=approved_exec.get("canonical"),
            )
            exec_sources = exec_res.get("sources") or []
            if exec_sources:
                dispatch.sources.extend(exec_sources)
            exec_body = str(exec_res.get("result_text") or "").strip() or "(empty result)"
            for tm in dispatch.tool_messages:
                if tm.get("tool_call_id") == dispatch.pause_tool_call_id:
                    tm["content"] = exec_body
                    tm["_untrusted_nonce"] = context.runtime.trust.nonce
                    break
            return True
        if is_tool_approval:
            declined_tool = (
                next(
                    (
                        str((q.get("approval") or {}).get("tool_name") or "")
                        for q in (ask_user.get("questions") or [])
                        if isinstance(q, dict) and isinstance(q.get("approval"), dict)
                    ),
                    "tool",
                )
                or "tool"
            )
            for tm in dispatch.tool_messages:
                if tm.get("tool_call_id") == dispatch.pause_tool_call_id:
                    tm["content"] = (
                        f"[User declined the proposed '{declined_tool}' action. "
                        "Do not retry this tool with the same arguments; continue answering "
                        "using the context you already have.]"
                    )
                    break
            return True

        body_text = _format_user_reply_body(
            reply_text,
            answers,
            ask_user,
            prompts=self._prompts,
        )
        continue_directive = self._t(
            "notices.ask_user_resolved_directive",
            default=(
                "[ask_user resolved. Continue the user's original request using these answers. "
                "Do not stop with an acknowledgement.]"
            ),
        )
        directive = f"{body_text}\n\n{continue_directive}"
        if workspace_export_message:
            directive = f"{workspace_export_message}\n\n{directive}"
        for tm in dispatch.tool_messages:
            if tm.get("tool_call_id") == dispatch.pause_tool_call_id:
                tm["content"] = directive
                break
        return True

    @staticmethod
    async def _resolve_workspace_export(
        *,
        context: UnifiedContext,
        dispatch: DispatchOutcome,
        reply_text: str,
        answers: list[dict[str, str]] | None,
    ) -> str:
        """Execute an approved export exactly once at the pause boundary."""
        if (dispatch.pause_payload or {}).get("tool_name") != "workspace_export":
            return ""
        call_id = dispatch.pause_tool_call_id or ""
        metadata = dispatch.tool_metadata_by_id.get(call_id) or {}
        request = metadata.get("workspace_export")
        if not isinstance(request, dict):
            return "[workspace export failed: authorization metadata was unavailable]"
        question_id = str(request.get("question_id") or "")
        allow_label = str(request.get("allow_label") or "")
        response_values = [reply_text]
        response_values.extend(
            str(answer.get("text") or "")
            for answer in answers or []
            if not question_id or answer.get("questionId") == question_id
        )
        approved = any(
            value.strip().casefold() == allow_label.casefold()
            for value in response_values
            if value.strip()
        )
        if not approved:
            return "[workspace export denied; no file was written]"
        workspace = context.runtime.workspace
        if workspace is None or str(request.get("workspace_id") or "") != workspace.workspace_id:
            return "[workspace export failed: the workspace binding changed]"
        try:
            from deeptutor.services.workspace import get_content_workspace_service

            service = get_content_workspace_service()
            binding = service.binding_by_id(workspace.workspace_id)
            completed = await asyncio.to_thread(
                service.export_once,
                binding,
                source_path=str(request.get("source_path") or ""),
                destination_path=str(request.get("destination_path") or ""),
                overwrite=bool(request.get("overwrite", False)),
                expected_sha256=str(request.get("sha256") or ""),
            )
        except (OSError, ValueError) as exc:
            return f"[workspace export failed: {exc}]"
        return (
            "[workspace export authorized once and completed: "
            f"{completed['source_path']} -> {completed['destination_path']}]"
        )

    def _augment_tool_kwargs(
        self,
        tool_name: str,
        args: dict[str, Any],
        context: UnifiedContext,
    ) -> dict[str, Any]:
        runtime_workspace = context.runtime.workspace
        if runtime_workspace is not None:
            task_dir = None
        else:
            # Compatibility for tests and third-party direct callers that
            # invoke the kwargs seam without first calling run(). Real turns
            # are initialized at run() and never enter this branch.
            from deeptutor.services.path_service import get_path_service

            workspace_key = self._workspace_key(context)
            task_dir = (
                get_path_service().get_task_workspace(self.workspace_namespace, workspace_key)
                if workspace_key
                else None
            )
        kwargs = bind_workspace_tool_runtime(
            tool_name,
            args,
            context,
            fallback_task_dir=task_dir,
            sandbox_user_id=self._current_user_id(),
        )
        if tool_name == "read_memory":
            kwargs["_memory_references"] = (context.metadata or {}).get("memory_references") or []
        task_dir = Path(runtime_workspace.output_dir) if runtime_workspace is not None else task_dir
        if tool_name in {"rag", "preprint"}:
            if tool_name == "rag":
                kwargs.setdefault("mode", "hybrid")
            from deeptutor.services.llm.capabilities import supports_vision

            kwargs["_vision_supported"] = supports_vision(
                getattr(self, "binding", ""), getattr(self, "model", None)
            )
            # "已选资料" must not read a book that arrived by inheritance; the
            # tool needs the turn's provenance to say so instead of searching.
            meta = context.metadata or {}
            kwargs["_explicit_knowledge_bases"] = (
                list(meta.get("explicit_knowledge_bases") or [])
                if "explicit_knowledge_bases" in meta
                else None
            )
            kwargs["_inherited_knowledge_base"] = meta.get("inherited_knowledge_base") or {}
            # The turn's own scope is authoritative: a model that forgets the
            # ``scope`` argument must not silently escape "已选资料".
            turn_scope = _seed_scope_args(context)
            kwargs["_turn_scope_kind"] = turn_scope.get("scope", "")
            if tool_name == "rag" and turn_scope.get("scope") == "section":
                kwargs["_turn_page_window"] = (
                    turn_scope.get("page_from"),
                    turn_scope.get("page_to"),
                )
        elif tool_name in {
            "search_material",
            "read_material",
            "material_outline",
            "view_figure",
        }:
            # Same provenance the rag guard reads: "已选资料" must not pull the
            # inherited book out of the open reader tab either.
            meta = context.metadata or {}
            kwargs["_turn_scope_kind"] = (
                str(((meta.get("search_scope") or {}) or {}).get("scope") or "").strip().lower()
                if isinstance(meta.get("search_scope"), dict)
                else ""
            )
            kwargs["_inherited_knowledge_base"] = meta.get("inherited_knowledge_base") or {}
            kwargs["_explicit_knowledge_bases"] = list(meta.get("explicit_knowledge_bases") or [])
        elif tool_name == "kb_files":
            # The report is read by the user as much as by the model, so it is
            # written in the turn's language. Injected server-side; the tool
            # exposes no ``language`` parameter for the model to get wrong.
            from deeptutor.services.llm.capabilities import supports_vision

            meta = context.metadata or {}
            overrides = getattr(context, "config_overrides", None) or {}
            suppress_page_images = str(
                meta.get("pedagogy_stage") or ""
            ).strip() == "feynman_invite" or bool(
                meta.get("data_saver_mode")
                or overrides.get("data_saver_mode")
                or meta.get("skip_scanned_prefetch")
            )
            kwargs["language"] = context.language or "en"
            kwargs["_vision_supported"] = (
                False
                if suppress_page_images
                else supports_vision(getattr(self, "binding", ""), getattr(self, "model", None))
            )
            if suppress_page_images:
                kwargs["include_page_images"] = False
                kwargs["_data_saver_mode"] = True
            if isinstance(context.metadata, dict):
                turn_tool_state = context.metadata.setdefault("_turn_tool_state", {})
                if isinstance(turn_tool_state, dict):
                    kwargs["_turn_tool_state"] = turn_tool_state
        elif tool_name == "load_tools":
            kwargs["_tool_loader"] = self._deferred_loader
        elif tool_name in {"visualize_guide", "show_inline_visual"}:
            from deeptutor.visualizers.registry import get_visualizer_registry

            kwargs["_visualize_context"] = context
            kwargs["_visualizer_registry"] = get_visualizer_registry()
            kwargs["_language"] = context.language or getattr(self, "language", "en") or "en"
            gate_meta = (context.metadata or {}).get("_inline_visual_gate")
            if isinstance(gate_meta, dict) and gate_meta.get("allowed_visualizers"):
                kwargs["_allowed_visualizers"] = list(gate_meta["allowed_visualizers"])
        elif tool_name == "cron":
            # Owner routing is supplied server-side — the model never picks
            # where a scheduled task's output lands.
            meta = context.metadata or {}
            cron_job_id = str(meta.get("cron_job_id") or meta.get("_cron_job_id") or "")
            kwargs["_cron_in_context"] = bool(
                cron_job_id or str(meta.get("source") or "") == "cron"
            )
            if self._is_partner_turn(context):
                channel_meta = meta.get("channel_metadata")
                kwargs["_cron_owner"] = {
                    "kind": "partner",
                    "partner_id": str(meta.get("partner_id") or ""),
                    "channel": str(meta.get("channel") or ""),
                    "chat_id": str(meta.get("chat_id") or ""),
                    "session_key": str(meta.get("session_key") or ""),
                    "channel_meta": dict(channel_meta) if isinstance(channel_meta, dict) else {},
                    "language": context.language or "en",
                }
            else:
                from deeptutor.multi_user.context import get_current_user
                from deeptutor.services.workspace.context import current_workspace_id

                user = get_current_user()
                kwargs["_cron_owner"] = {
                    "kind": "chat",
                    "user_id": user.id,
                    "is_admin": user.is_admin,
                    "session_id": context.session_id,
                    "workspace_id": current_workspace_id(),
                    "language": context.language or "en",
                }
        elif tool_name in {"reason", "brainstorm"}:
            kwargs.setdefault("context", context.user_message)
        elif tool_name == "paper_search":
            kwargs.setdefault("max_results", 3)
            kwargs.setdefault("years_limit", 3)
            kwargs.setdefault("sort_by", "relevance")
        elif tool_name == "web_search":
            kwargs.setdefault("query", context.user_message)
            if task_dir is not None:
                kwargs.setdefault("output_dir", str(task_dir / "web_search"))
        elif tool_name == "save_favorite":
            kwargs["conversation_history"] = list(context.conversation_history or [])
            kwargs["current_user_message"] = context.user_message or ""
        elif tool_name == "geogebra_analysis":
            first_image = next(
                (
                    att
                    for att in (context.attachments or [])
                    if getattr(att, "type", "") == "image" and getattr(att, "base64", "")
                ),
                None,
            )
            if first_image is not None:
                raw_b64 = first_image.base64
                if raw_b64.startswith("data:"):
                    kwargs["image_base64"] = raw_b64
                else:
                    mime = getattr(first_image, "mime_type", "") or "image/png"
                    kwargs["image_base64"] = f"data:{mime};base64,{raw_b64}"
            kwargs["language"] = context.language or "zh"
        for cap in self._active_loop_capabilities(context):
            kwargs = cap.augment_kwargs(tool_name, kwargs, context)
        return kwargs

    def _retrieve_trace_metadata(
        self,
        tool_meta: dict[str, Any],
        *,
        context: UnifiedContext,
        tool_name: str,
        tool_args: dict[str, Any],
    ) -> dict[str, Any] | None:
        _ = context
        if tool_name == "rag":
            return derive_trace_metadata(
                tool_meta,
                label=self._t("labels.retrieve", default="Retrieve"),
                call_kind="rag_retrieval",
                trace_role="retrieve",
                trace_group="retrieve",
                query=str(tool_args.get("query", "") or ""),
            )
        # The remaining entries are pure label/call_kind customisation: every
        # tool now gets an event_sink and a call_state unconditionally
        # (``execute_tool_call``), so a long-running tool no longer has to pose
        # as a retrieval to stream its progress. What it still needs from here
        # is the call_kind the frontend renders it by.
        if tool_name in ("imagegen", "videogen"):
            return derive_trace_metadata(
                tool_meta,
                label=self._t("labels.tool_call", default="Tool call"),
                call_kind="media_generation",
                query=str(tool_args.get("prompt", "") or ""),
            )
        # consult_subagent drives a live local agent; the frontend keys its
        # in-place transcript row off this call_kind.
        if tool_name == "consult_subagent":
            return derive_trace_metadata(
                tool_meta,
                label=self._t("labels.consult_subagent", default="Consult agent"),
                call_kind="subagent_consult",
                query=str(tool_args.get("question", "") or ""),
            )
        return None

    # ---- KB seed ---------------------------------------------------------

    def _is_only_sync_grounded_inherited_reading_kb(
        self,
        context: UnifiedContext,
        kbs: list[str],
        deferred_kbs: list[str],
    ) -> bool:
        """True when searched KB(s) only cover the open reading book already sync-grounded this turn."""
        sync_mat = str(context.extension("reading").get("sync_grounded_material") or "").strip()
        if not sync_mat or deferred_kbs:
            return False
        meta = context.metadata or {}
        if meta.get("explicit_knowledge_bases"):
            return False
        inherited = meta.get("inherited_knowledge_base")
        if not isinstance(inherited, dict):
            return False
        if (
            inherited.get("source") not in {"reading_material", "workspace_default"}
            or str(inherited.get("material_id") or "").strip() != sync_mat
        ):
            return False
        inherited_name = str(inherited.get("name") or "").strip()
        if not inherited_name:
            return False
        return kbs == [inherited_name] and self._selected_kbs(context) == [inherited_name]

    async def _retrieve_kb_seed_block(
        self,
        context: UnifiedContext,
        stream: StreamBus,
    ) -> str:
        # Only traditional RAG KBs are pre-seeded. PageIndex and capability-owned
        # KBs are read with their tools inside the reasoning loop.
        kbs = self._coexisting_rag_kbs(context)
        raw_user_query = (context.user_message or "").strip()
        query = _resolve_followup_seed_query(raw_user_query, context)
        lookup = context.extension("kb_lookup")
        lookup.pop("term", None)
        lookup.pop("page_references", None)
        lookup.pop("brief_lookup", None)
        lookup.pop("transient_model_messages", None)
        if not query:
            return ""
        if _is_generic_reading_snip_turn(context):
            lookup["skipped_reason"] = "reading_snip_fastpath"
            return ""
        if str((context.metadata or {}).get("pedagogy_stage") or "").strip() == "feynman_invite":
            lookup["skipped_reason"] = "feynman_invite_fastpath"
            return ""
        single_selected = len(self._selected_kbs(context)) == 1
        brief_query = (
            grounding.brief_book_lookup_query(query)
            if single_selected and context.active_capability in (None, "chat")
            else None
        )
        if brief_query:
            lookup["brief_lookup"] = self._t("knowledge_base_seed.brief_lookup")
        if kbs and self._capability_skips_kb_seed(context):
            kbs = []
        scope_args = _seed_scope_args(context)
        if str(scope_args.get("scope") or "") == "selected":
            # Pre-retrieval honours the scope too: under "已选资料" only the
            # libraries the learner mounted by hand are searched, never the
            # inherited book (which the scope prompt already tells it to skip).
            explicit = {
                str(kb) for kb in (context.metadata or {}).get("explicit_knowledge_bases") or []
            }
            if "explicit_knowledge_bases" in (context.metadata or {}):
                kbs = [kb for kb in kbs if kb in explicit]
            else:
                inherited = (context.metadata or {}).get("inherited_knowledge_base") or {}
                if isinstance(inherited, dict):
                    kbs = [kb for kb in kbs if kb != inherited.get("name")]
        if not kbs:
            if brief_query:
                return self._t("knowledge_base_seed.not_searched") + "\n" + lookup["brief_lookup"]
            return ""
        single_kb = len(kbs) == 1 and single_selected
        deferred_kbs = kbs[KB_SEED_MAX_KBS:]
        kbs = kbs[:KB_SEED_MAX_KBS]
        if context.active_capability in (None, "chat"):
            query = brief_query or grounding.seed_lookup_query(query)
        # Its own stage, with the libraries it will search as metadata: the
        # stage bar measures this time separately from 「作答」 (the answer
        # loop only opens after this returns), and a reader of the turn can
        # tell how much of the wait was corpus lookup.
        async with stream.stage(
            "retrieval",
            source=self.event_source,
            metadata={"kbs": list(kbs)},
        ):
            results = await asyncio.gather(
                *(
                    self._seed_search_one_kb(
                        kb,
                        query,
                        stream,
                        scope_args,
                        single_kb=single_kb,
                        context=context,
                    )
                    for kb in kbs
                )
            )
        sections: list[str] = []
        sources: list[dict[str, Any]] = []
        for kb, result in zip(kbs, results, strict=False):
            if result is None:
                continue
            text, kb_sources = result
            sections.append(f"## {kb}\n{text}")
            sources.extend(kb_sources)
        if (
            not sources
            and not brief_query
            and self._is_only_sync_grounded_inherited_reading_kb(context, kbs, deferred_kbs)
        ):
            return ""
        if query != (context.user_message or "").strip():
            if sections:
                lookup["term"] = query
            unchecked = [
                kb for kb, result in zip(kbs, results, strict=True) if result is None
            ] + deferred_kbs
            if unchecked:
                sections.append(
                    self._t(
                        "knowledge_base_seed.unchecked",
                        default="No verified search result yet for {books}. Search them before reporting their coverage.",
                        books=", ".join(unchecked),
                    )
                )
        if not sections:
            return ""
        if sources:
            await stream.sources(
                sources,
                source=self.event_source,
                stage=self.event_stage,
                metadata={"trace_kind": "sources"},
            )
        header = (
            "[Knowledge Base Context]"
            if brief_query
            else self._t(
                "knowledge_base_seed.header",
                default=(
                    "[Knowledge Base Context]\n"
                    "Passages retrieved from attached knowledge bases for the current question."
                ),
            )
        )
        passages = "\n\n".join(sections)
        if (
            single_kb
            and sources
            and not brief_query
            and context.active_capability in (None, "chat")
        ):
            max_score = max(
                (
                    float(s.get("score"))
                    for s in sources
                    if isinstance(s, dict) and isinstance(s.get("score"), (int, float))
                ),
                default=0.0,
            )
            if scope_args.get("scope") == "section" or max_score >= 0.75:
                confident = self._t("knowledge_base_seed.confident_header", default="")
                if confident and not confident.startswith("knowledge_base_seed."):
                    header = confident
        if single_kb and sources and context.active_capability in (None, "chat"):
            from deeptutor.services.rag.pipelines.native.source_context import (
                passage_references,
                visible_formula_locator,
            )

            lookup["page_references"] = passage_references(
                passages,
                sources,
                complete_pages=scope_args.get("scope") == "section",
            )
            locator = visible_formula_locator(passages, sources)
            if locator is not None:
                from deeptutor.services.rag.pipelines.native.formula_lookup import (
                    asks_for_derivation,
                )

                page, number = locator
                key = (
                    "derivation_header"
                    if asks_for_derivation(context.user_message)
                    else "formula_header"
                )
                header = self._t(
                    f"knowledge_base_seed.{key}",
                    default=header,
                    page=page,
                    equation_number=f" ({number})" if number else "",
                )
        if brief_query:
            header += "\n" + lookup["brief_lookup"]
        return header + "\n\n" + passages

    def _effective_kb_seed_chars_per_kb(self) -> int:
        if KB_SEED_CHARS_PER_KB != _DEFAULT_KB_SEED_CHARS_PER_KB:
            return KB_SEED_CHARS_PER_KB
        llm_cfg = getattr(self, "llm_config", None)
        context_window = resolve_effective_context_window(
            context_window=getattr(llm_cfg, "context_window", None),
            model=self.model,
            max_tokens=getattr(llm_cfg, "max_tokens", None),
        )
        base_url = getattr(llm_cfg, "effective_url", None) or getattr(llm_cfg, "base_url", None)
        if is_local_llm_target(binding=getattr(self, "binding", None), base_url=base_url) or (
            context_window and context_window <= 16384
        ):
            return 3200
        return 6000

    async def _seed_search_one_kb(
        self,
        kb_name: str,
        query: str,
        stream: StreamBus,
        scope_args: dict[str, Any] | None = None,
        *,
        single_kb: bool = False,
        context: UnifiedContext | None = None,
    ) -> tuple[str, list[dict[str, Any]]] | None:
        scope_args = dict(scope_args or {})
        call_id = new_call_id(f"{self.event_source}-kb-seed")
        retrieve_meta = build_trace_metadata(
            call_id=call_id,
            phase=self.event_stage,
            label=self._t("labels.retrieve", default="Retrieve"),
            call_kind="rag_retrieval",
            trace_id=call_id,
            trace_role="retrieve",
            trace_group="retrieve",
            query=query,
            **({"scope": dict(scope_args)} if scope_args else {}),
        )
        result = await self._execute_tool_call(
            "rag",
            {"query": query, "kb_name": kb_name, "mode": "hybrid", **scope_args},
            stream=stream,
            retrieve_meta=retrieve_meta,
            context=context,
        )
        metadata = result.get("metadata") or {}
        if scope_args.get("scope") == "section" and metadata.get("error_type") in {
            "page_scope_unsupported",
            "page_scope_unavailable",
            "invalid_page_scope",
        }:
            notice = self._t(
                "knowledge_base_seed.scope_unavailable",
                default="The requested physical pages could not be searched. No passage was verified.",
            )
            reason = str(metadata.get("answer") or "").strip()
            return "\n".join(part for part in (notice, reason) if part), []
        if not result.get("success"):
            return None
        if metadata.get("error_type") or metadata.get("needs_reindex"):
            return None
        redirect = metadata.get("scanned_redirect") or (
            metadata.get("empty_shell_short_circuit") or {}
        ).get("scanned_redirect")
        if redirect or metadata.get("evidence_status") == "scanned_redirect":
            import json

            redirect = redirect if isinstance(redirect, dict) else {}
            if single_kb:
                prefetched = await _prefetch_scanned_redirect_pages(
                    self,
                    kb_name=kb_name,
                    query=query,
                    redirect=redirect,
                    scope_args=scope_args,
                    context=context,
                )
                if prefetched is not None:
                    return prefetched
            zh = self.language.lower().startswith("zh")
            ctx_meta = (context.metadata or {}) if context is not None else {}
            ctx_overrides = (
                (getattr(context, "config_overrides", None) or {}) if context is not None else {}
            )
            is_feynman_warmup = (
                str(ctx_meta.get("pedagogy_stage") or "").strip() == "feynman_invite"
            )
            is_data_saver = bool(
                ctx_meta.get("data_saver_mode")
                or ctx_overrides.get("data_saver_mode")
                or ctx_meta.get("skip_scanned_prefetch")
            )
            state = {
                "matched": ("目录已命中", "A TOC section matched"),
                "unmatched": ("已有目录但未命中", "The TOC contains no matching section"),
                "absent": ("暂无可用目录", "No indexed TOC is available"),
            }.get(redirect.get("toc_status"), ("目录状态未知", "TOC status is unknown"))
            if is_feynman_warmup:
                notice = (
                    f"扫描教材文字稀少，{state[0]}。当前为费曼热身阶段，请勿附带或读取扫描页原图，也不要一次性倒出完整公式与正文；先抛出 1 个简短的直觉热身问题邀请学习者先说想法。"
                    if zh
                    else f"Scanned book. {state[1]}. This is a Feynman warm-up turn: do NOT inspect raw scanned page images or dump full formulas/textbook derivations yet; ask one brief intuition question first."
                )
                return notice, []
            if is_data_saver:
                call = redirect.get("next_tool_call")
                page_hint = ""
                if (
                    isinstance(call, dict)
                    and call.get("kb_name") == kb_name
                    and call.get("start_page")
                ):
                    sp = call.get("start_page")
                    ep = call.get("end_page") or sp
                    page_hint = (
                        f"（命中「{call.get('source_path', '')}」第 {sp}–{ep} 页）"
                        if zh
                        else f" (matched '{call.get('source_path', '')}' pp. {sp}-{ep})"
                    )
                notice = (
                    f"扫描教材文字稀少，{state[0]}{page_hint}。省流模式已开启：已停用扫描页原图自动预取，请勿附带扫描页原图，也不要重复文本检索；请结合已知概念清晰讲解，并说明如需核对扫描原页可关闭省流模式。"
                    if zh
                    else f"Scanned book. {state[1]}{page_hint}. Data saver mode is enabled: automatic scanned page image prefetch is disabled. Do NOT attach raw page images or retry text search; explain clearly from text/concepts and note the learner can disable data saver mode to inspect scanned pages."
                )
                return notice, []
            notice = (
                f"扫描教材文字稀少，{state[0]}。未核实正文，请勿重复文本检索。"
                if zh
                else f"Scanned book. {state[1]}. No passage verified. Do NOT retry text search."
            )
            call = redirect.get("next_tool_call")
            if call and call.get("kb_name") == kb_name:
                notice += (
                    "可按范围读取原页 " if zh else " Inspect the selected pages with "
                ) + json.dumps(call, ensure_ascii=False)
            else:
                notice += (
                    "请确认选定范围内的文档和页码。"
                    if zh
                    else " Confirm an in-scope document and page."
                )
            return notice, []
        if metadata.get("evidence_status") == "no_match":
            message = self._t(
                "knowledge_base_seed.no_match",
                default="This search returned no supporting passage for {query}. This is not a whole-book finding.",
                query=query,
            )
            if (
                scope_args.get("scope") == "section"
                and "page_from" in scope_args
                and "page_to" in scope_args
            ):
                message += self._t(
                    "knowledge_base_seed.page_window",
                    default=" Physical PDF pages {lo}–{hi} were searched.",
                    lo=scope_args["page_from"],
                    hi=scope_args["page_to"],
                )
            return message, []
        text = str(metadata.get("content") or metadata.get("answer") or "").strip()
        if not text:
            return None
        seed_cap = self._effective_kb_seed_chars_per_kb()
        lo, hi = scope_args.get("page_from"), scope_args.get("page_to")
        # Complete short pages need the same coverage cue as expanded previews.
        # Only verified text reassembled below earns it; page count alone does not.
        if (
            single_kb
            and scope_args.get("scope") == "section"
            and type(lo) is int
            and type(hi) is int
        ):
            from deeptutor.services.rag.pipelines.native.source_context import (
                complete_scoped_text,
            )

            context_window = resolve_effective_context_window(
                context_window=getattr(self.llm_config, "context_window", None),
                model=self.model,
                max_tokens=getattr(self.llm_config, "max_tokens", None),
            )
            pages = complete_scoped_text(
                metadata,
                lo,
                hi,
                max_chars=3 * seed_cap,
                max_tokens=min(context_window // 4, 6000),
            )
            if pages:
                note = self._t(
                    "knowledge_base_seed.complete_pdf_pages",
                    default="All indexed text on physical pages {lo}–{hi} of this PDF is supplied above.",
                    lo=lo,
                    hi=hi,
                )
                combined = pages + "\n\n" + note
                _record_seed_evidence(context, kb_name, result, scope_args, combined)
                return combined, list(result.get("sources") or [])
        if len(text) > seed_cap:
            text = text[:seed_cap].rstrip() + "\n...[truncated]"
        _record_seed_evidence(context, kb_name, result, scope_args, text)
        return text, list(result.get("sources") or [])

    # ---- emissions / context guard --------------------------------------

    async def _emit_final_text(
        self,
        stream: StreamBus,
        text: str,
        final_meta: dict[str, Any],
    ) -> None:
        if not text:
            return
        await stream.content(
            text,
            source=self.event_source,
            stage=self.event_stage,
            metadata=merge_trace_metadata(final_meta, {"trace_kind": "llm_output"}),
        )

    async def _emit_protocol_fallback_final_response(
        self,
        stream: StreamBus,
        content: str,
    ) -> None:
        final_meta = build_trace_metadata(
            call_id=new_call_id(f"{self.event_source}-final-response"),
            phase=self.event_stage,
            label=self._t("labels.final_response", default="Final response"),
            call_kind="llm_final_response",
            trace_id=f"{self.event_source}-final-response",
            trace_role="response",
            trace_group="stage",
            fallback=True,
        )
        await self._emit_final_text(stream, content, final_meta)

    async def _emit_terminator_final_response(
        self,
        stream: StreamBus,
        payload: dict[str, Any] | None,
    ) -> None:
        if not payload:
            return
        content = str(payload.get("content") or "").strip()
        if not content:
            return
        final_meta = build_trace_metadata(
            call_id=new_call_id(f"{self.event_source}-final-response"),
            phase=self.event_stage,
            label=self._t("labels.final_response", default="Final response"),
            call_kind="llm_final_response",
            trace_id=f"{self.event_source}-final-response",
            trace_role="response",
            trace_group="stage",
            terminator_tool=str(payload.get("tool_name") or ""),
        )
        merged: dict[str, Any] = {"trace_kind": "llm_output"}
        tool_metadata = payload.get("metadata") or {}
        if isinstance(tool_metadata, dict) and tool_metadata:
            merged["tool_metadata"] = dict(tool_metadata)
        await stream.content(
            content,
            source=self.event_source,
            stage=self.event_stage,
            metadata=merge_trace_metadata(final_meta, merged),
        )

    async def _guard_context_window(
        self,
        messages: list[dict[str, Any]],
        stream: StreamBus,
        tool_schemas: list[dict[str, Any]] | None = None,
        *,
        max_tokens: int | None = None,
        project: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
    ) -> int:
        """Fit the actual projection. Never cut a tool group or the current question."""
        from deeptutor.agents.loop.context_budget import historical_exchanges
        from deeptutor.services.session.context_builder import fit_request_output, request_window

        window = request_window(self.llm_config, str(self.model or ""))
        requested = max_tokens or self.loop_max_tokens
        hard_budget = window - min(requested, 256)
        budget = min(int(window * CONTEXT_WINDOW_GUARD_RATIO), hard_budget)
        schemas = self._tool_schema_tokens(tool_schemas)
        original = [dict(m) for m in messages]
        omitted: set[int] = set()

        def measure() -> tuple[list[int], int]:
            # Reproject after removing an anchor: a repeated image or passage
            # may have to become the first verbatim copy in the shorter prefix.
            indices = [i for i in range(len(original)) if i not in omitted]
            retained = [original[i] for i in indices]
            messages[:] = project(retained) if project else retained
            counts = [0] * len(original)
            for index, message in zip(indices, messages, strict=True):
                counts[index] = self._request_message_tokens(message)
            return counts, sum(counts) + schemas

        counts, total = measure()
        changed = False
        if total > budget:
            marker = self._tool_result_snip_marker()
            for index, msg in enumerate(original):
                if msg.get("role") != "tool" or msg.get("content") == marker:
                    continue
                after = self._request_message_tokens({**msg, "content": marker})
                if after >= counts[index]:
                    continue
                msg["content"] = marker
                changed = True
                total += after - counts[index]
                if total <= budget:
                    counts, total = measure()
                    if total <= budget:
                        break
            if changed and total > budget:
                counts, total = measure()

        if total > hard_budget:
            # The boundary excludes fresh supplemental input, reviews and
            # in-turn tool calls. Keep snapshots even in the older prefix.
            boundary = getattr(self, "_model_turn_start", 0)
            for group in historical_exchanges(original, boundary):
                omitted.update(group)
                total -= sum(counts[i] for i in group)
                if total <= hard_budget:
                    counts, total = measure()
                    if total <= hard_budget:
                        break
            if omitted:
                if total > hard_budget:
                    _, total = measure()
                changed = True

        cap = fit_request_output(window, total, requested, self.language)
        if changed:
            await stream.progress(
                self._t("notices.context_window_guard"),
                source=self.event_source,
                stage=self.event_stage,
                metadata={"trace_kind": "warning"},
            )
        return cap

    def measure_context_budget(self, request: LLMRequestSnapshot) -> dict[str, Any] | None:
        """Break the turn's last real request down for the composer's chip.

        Measured after the fact from what was actually sent — never a dry run.
        Returns ``None`` when the measurement fails, so the turn is unaffected.
        """
        loaded = self._deferred_loader.loaded_names if self._deferred_loader is not None else set()
        return build_context_budget(
            blocks=self._last_prompt_blocks,
            request=request,
            model=str(self.model or ""),
            context_window=getattr(self.llm_config, "context_window", None),
            max_tokens=getattr(self.llm_config, "max_tokens", None),
            loaded_deferred_names=loaded,
            deferred_tool_count=self._unloaded_deferred_tool_count(loaded),
        )

    def _unloaded_deferred_tool_count(self, loaded: set[str]) -> int:
        """Extended tools whose full schemas never entered the window.

        They cost only their manifest line (the ``extended_tools`` block), so
        they are reported as a scalar rather than as a segment.
        """
        try:
            pool = getattr(self, "_deferred_pool", None) or []
            return sum(1 for tool in pool if tool.get_definition().name not in loaded)
        except Exception:
            logger.debug("deferred-tool count probe failed", exc_info=True)
            return 0

    @staticmethod
    def _request_message_tokens(message: dict[str, Any]) -> int:
        """Tokens one message costs in the request, counted as history planning counts it."""
        from deeptutor.services.session.context_builder import _count_model_context_tokens

        # ``_call_llm`` strips this bookkeeping key before the provider sees the message.
        sent = {key: value for key, value in message.items() if key != "_context_snapshot"}
        return _count_model_context_tokens(sent)

    @staticmethod
    def _tool_schema_tokens(tool_schemas: list[dict[str, Any]] | None) -> int:
        """Tokens the ``tools`` payload costs when the request carries it."""
        if not tool_schemas:
            return 0
        from deeptutor.services.session.context_builder import _count_model_context_tokens

        return _count_model_context_tokens(tool_schemas)

    @staticmethod
    def _estimate_messages_tokens(messages: list[dict[str, Any]]) -> int:
        return sum(AgenticLoopPipeline._request_message_tokens(msg) for msg in messages)

    # ---- LLM client ------------------------------------------------------

    def _build_openai_client(self):
        return build_openai_client(self._client_config)

    def _completion_kwargs(
        self, max_tokens: int, *, context: UnifiedContext | None = None
    ) -> dict[str, Any]:
        effort = self.reasoning_effort
        if context is not None:
            meta = context.metadata if isinstance(context.metadata, dict) else None
            has_sources = bool(
                getattr(context, "knowledge_bases", None)
                or getattr(context, "attachments", None)
                or (meta or {}).get("knowledge_bases")
                or (meta or {}).get("reading_materials")
                or (meta or {}).get("uploaded_files")
            )
            think_class = classify_query_think_class(
                context.user_message or "",
                metadata=meta,
                has_sources=has_sources,
            )
            lat = context.extension("turn_latency")
            lat.setdefault("schema", "lucern.turn_latency.v1")
            lat["query_class"] = think_class
            normalized_explicit = str(effort).strip().lower() if effort is not None else ""
            if effort is None or normalized_explicit in ("", "auto"):
                llm_cfg = getattr(self, "llm_config", None)
                model_meta = getattr(llm_cfg, "metadata", None)
                effort = resolve_auto_reasoning_effort(
                    context.user_message or "",
                    binding=self.binding,
                    model=self.model,
                    explicit_effort=effort,
                    metadata=meta,
                    model_metadata=model_meta if isinstance(model_meta, dict) else None,
                    has_sources=has_sources,
                )
        return build_completion_kwargs(
            temperature=None
            if getattr(self, "_omit_temperature", False)
            else self._chat_temperature,
            model=self.model,
            max_tokens=max_tokens,
            binding=self.binding,
            reasoning_effort=effort,
        )

    def _can_use_native_tool_calling(self) -> bool:
        return can_use_native_tool_calling(binding=self.binding, model=self.model)

    # ---- small helpers ---------------------------------------------------

    @staticmethod
    def _current_user_id() -> str:
        try:
            from deeptutor.multi_user.context import get_current_user

            return str(get_current_user().id or "anonymous")
        except Exception:
            return "anonymous"

    @staticmethod
    def _current_owner_id() -> str:
        """Id of the owning account — NOT the same as ``_current_user_id``.

        A partner resolves to the person who owns it and an administrator to the
        deployment id, which is how owner-keyed state (a caller's own MCP
        servers and their credentials) is addressed everywhere else. Using the
        raw current-user id here would have an admin's self-configured servers
        written under one name and read under another.
        """
        try:
            from deeptutor.multi_user.paths import current_owner_id

            return current_owner_id()
        except Exception:
            logger.debug("owner id resolution failed", exc_info=True)
            return ""

    @staticmethod
    def _selected_kbs(context: UnifiedContext) -> list[str]:
        return [str(kb).strip() for kb in context.knowledge_bases if str(kb).strip()]

    def _rag_kbs(self, context: UnifiedContext) -> list[str]:
        """Attached KBs served by rag; PageIndex KBs use their SDK tools."""
        if not self._selected_kbs(context):
            return []
        from deeptutor.services.rag.pipelines.pageindex import is_pageindex_kb

        return [kb for kb in self._selected_kbs(context) if not is_pageindex_kb(kb)]

    def _capability_owned_kbs(self, context: UnifiedContext) -> set[str]:
        """Selected KBs consumed by an active capability's own tools (not rag).

        An exclusive knowledge capability (Obsidian) reads its vault through its
        own tools; those KB refs must be excluded from the rag surface. Read via
        ``getattr`` so plain capabilities without the seam are unaffected.
        """
        owned: set[str] = set()
        for cap in self._active_loop_capabilities(context):
            hook = getattr(cap, "owned_kbs", None)
            if callable(hook):
                owned |= set(hook(context))
        return owned

    def _coexisting_rag_kbs(self, context: UnifiedContext) -> list[str]:
        """rag-served KBs that coexist with an exclusive knowledge capability.

        When an Obsidian vault owns the turn, co-selected LlamaIndex KBs would
        otherwise be silently dropped (issue #650). These stay reachable via
        rag; vault KBs (which have no rag index) are excluded. Equals
        ``_rag_kbs`` for a plain chat turn (no capability owns any KB).
        """
        owned = self._capability_owned_kbs(context)
        return [kb for kb in self._rag_kbs(context) if kb not in owned]

    @staticmethod
    def _workspace_key(context: UnifiedContext) -> str:
        raw = str(
            context.metadata.get("turn_id")
            or context.session_id
            or context.metadata.get("message_id")
            or "direct"
        )
        cleaned = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in raw)
        return cleaned.strip("_") or "direct"

    def _kb_system_note(self, context: UnifiedContext) -> str:
        if not self._selected_kbs(context):
            return ""
        rag_note = ""
        # Coexisting rag KBs only: when an Obsidian vault owns the turn, its own
        # system block covers the vault, and this note tells the model the
        # co-selected LlamaIndex KBs are reachable via rag (issue #650). A
        # pure-vault turn yields no coexisting KBs, so the note stays empty.
        rag_kbs = self._coexisting_rag_kbs(context)
        if rag_kbs:
            joined = ", ".join(rag_kbs)
            rag_note = (
                f"用户已挂载知识库：{joined}。调用 rag 时，kb_name 必须从其中选一个。"
                if self.language == "zh"
                else (
                    f"Attached knowledge bases: {joined}. When calling rag, kb_name "
                    "must be one of these names."
                )
            )
        return rag_note + self._kb_manifest_system_note() + self._pageindex_system_note()

    async def _prepare_kb_manifests(self, context: UnifiedContext) -> None:
        """Read the attached KBs' document inventories once per turn.

        Retrieval cannot answer "how many files are in here" — the passages it
        returns say nothing about the size of the collection they came from. The
        inventory is read here instead (off the event loop: a directory walk per
        local KB, and a cached browse call for a connected library that exposes
        one) and rendered into a runtime snapshot, which is appended again only
        when its contents change and makes counts answerable without a tool
        round-trip.

        PageIndex KBs are excluded: ``_pageindex_system_note`` already lists
        their documents for the SDK tools. Fails soft — a KB
        whose files cannot be read costs the manifest, not the turn.
        """
        self._kb_manifests = []
        kbs = self._rag_kbs(context)
        if not kbs:
            return
        try:
            self._kb_manifests = await asyncio.to_thread(self._collect_kb_manifests, kbs)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Failed to build knowledge base manifests: %s", exc)

    @staticmethod
    def _collect_kb_manifests(kbs: list[str]) -> list[KbManifest]:
        from deeptutor.multi_user.knowledge_access import resolve_kb_manifest

        manifests: list[KbManifest] = []
        for kb in kbs:
            try:
                manifest = resolve_kb_manifest(kb)
            except Exception as exc:
                logger.warning("Failed to read documents of knowledge base '%s': %s", kb, exc)
                continue
            if manifest is not None:
                manifests.append(manifest)
        return manifests

    def _kb_manifest_system_note(self) -> str:
        """What the attached KBs contain, from :meth:`_prepare_kb_manifests`."""
        if not self._kb_manifests:
            return ""
        note = render_manifest_note(self._kb_manifests, language=self.language)
        return f"\n{note}" if note else ""

    def _pageindex_system_note(self) -> str:
        """Retrieval instructions for attached PageIndex KBs.

        Populated by ``_prepare_deferred_tools`` once per turn and included in
        the independently updated tool-context snapshot.
        """
        providers = getattr(self, "_pageindex_providers", None) or set()
        if not providers:
            return ""

        instructions = str(getattr(self, "_pageindex_oss_instructions", "") or "").strip()
        if "pageindex-oss" not in providers or not instructions:
            return ""
        heading = "文档检索工具" if self.language == "zh" else "Document retrieval tools"
        return f"\n{heading}\n{instructions}\n"

    def _workspace_system_note(self, context: UnifiedContext) -> str:
        runtime = getattr(context, "runtime", None)
        workspace = getattr(runtime, "workspace", None)
        if workspace is None:
            # Prompt-only/direct callers have no turn workspace to describe.
            # Never invent a physical fallback path or teach a second shell-
            # based execution protocol; the exec schema is the sole contract.
            return ""
        from deeptutor.agents._shared.workspace_prompt import workspace_system_note

        return workspace_system_note(
            context,
            language=self.language,
            allow_export=True,
        )

    def _t(self, key: str, default: str = "", **kwargs: Any) -> str:
        value: Any = self._prompts
        for part in key.split("."):
            if not isinstance(value, dict) or part not in value:
                value = default
                break
            value = value[part]
        if not isinstance(value, str):
            value = default
        if kwargs:
            try:
                return value.format(**kwargs)
            except (KeyError, IndexError, ValueError):
                return value
        return value


__all__ = [
    "AgenticLoopPipeline",
    "LOOP_OPTIONAL_TOOLS",
    "KB_SEED_CHARS_PER_KB",
    "KB_SEED_MAX_KBS",
    "_DispatchOutcome",
    "_read_int",
]
