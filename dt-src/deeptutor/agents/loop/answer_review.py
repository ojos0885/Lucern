"""One bounded source-grounded revision before a textbook chat answer is published.

This is model-based checking, not a proof of truth. It uses the same configured
model and the actual turn evidence; it never inserts subject-specific answers.
"""
from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
import json
import os
import re
from typing import Any, Literal

from deeptutor.core.context import UnifiedContext

AnswerReviewMode = Literal["tier0_audit", "tier1_async_patch", "tier2_strict_blocking"]


def has_reading_material(context: UnifiedContext) -> bool:
    # The reading workspace also runs ordinary chat turns. Its open material
    # is evidence even when the learner has not selected a separate RAG KB.
    material_id = (context.metadata or {}).get("reading_material_id")
    return isinstance(material_id, str) and bool(material_id.strip())


def resolve_answer_review_mode(context: UnifiedContext) -> AnswerReviewMode:
    """Resolve verification tier without breaking local-single-slot or pedagogy bypasses."""
    if not (
        (bool(context.knowledge_bases) or has_reading_material(context))
        and context.active_capability in (None, "chat")
    ):
        return "tier0_audit"
    meta = context.metadata if isinstance(context.metadata, dict) else {}
    if (
        meta.get("skip_answer_review") is True
        or meta.get("pedagogy_stage") == "feynman_invite"
        or meta.get("cognitive_lens") in {"analogy", "stakes", "visual_sketch"}
    ):
        return "tier0_audit"
    env_mode = os.getenv("DEEPTUTOR_ANSWER_REVIEW_MODE", "").strip().lower()
    if env_mode in {"tier0_audit", "tier1_async_patch", "tier2_strict_blocking"}:
        return env_mode  # type: ignore[return-value]
    legacy_env = os.getenv("DEEPTUTOR_ANSWER_REVIEW", "").strip().lower()
    if legacy_env in {"0", "false", "off", "no"}:
        return "tier0_audit"
    if (
        legacy_env in {"1", "true", "on", "yes"}
        or meta.get("strict_answer_review") is True
        or meta.get("high_risk_domain") in {"medical", "legal", "financial_safety"}
    ):
        return "tier2_strict_blocking"
    # Local single-slot servers: never double-call LLM (even Tier 1); run 0-Token Tier 0 only.
    try:
        from deeptutor.services.llm.local_concurrency import active_config_is_local

        if active_config_is_local():
            return "tier0_audit"
    except Exception:  # noqa: BLE001
        pass
    return "tier1_async_patch"


def needs_answer_review(context: UnifiedContext) -> bool:
    """Blocking Pass-2 review runs ONLY in tier2_strict_blocking."""
    return resolve_answer_review_mode(context) == "tier2_strict_blocking"


def cache_preserving_review_messages(
    messages: list[dict[str, Any]], draft: str, instruction: str
) -> list[dict[str, Any]]:
    """Tail-append draft and review directive without mutating any prefix message."""
    return [
        *deepcopy(messages),
        {"role": "assistant", "content": draft},
        {"role": "user", "content": instruction},
    ]


def review_messages(
    messages: list[dict[str, Any]],
    draft: str,
    instruction: str,
    *,
    preserve_cache: bool = False,
) -> list[dict[str, Any]]:
    if preserve_cache:
        return cache_preserving_review_messages(messages, draft, instruction)
    # Context budgeting may trim messages in-place. Never let private checking
    # alter the original user request, prior evidence, or durable model history.
    return [
        *_compact_review_history(messages),
        {"role": "assistant", "content": draft},
        {"role": "user", "content": instruction},
    ]


_EXECUTION_BLOCKS = frozenset({"loop", "tool_call_policy", "tools", "extended_tools", "skills", "notebooks", "workspace"})


def _compact_review_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove execution catalogs and exact duplicate source bodies only.

    Keep every user request, prior answer, unknown block, tool result and source
    locator. No summarizer, relevance guess, text truncation or extra model call.
    """
    result = []
    for message in deepcopy(messages):
        snapshot = message.get("_context_snapshot")
        if isinstance(snapshot, str) and snapshot in _EXECUTION_BLOCKS:
            # A source unexpectedly embedded in a catalog must still survive.
            if "[Evidence " not in str(message.get("content", "")):
                continue
        content = message.get("content")
        if message.get("role") == "system" and isinstance(content, str):
            sections = content.split("\n\n---\n\n")
            kept = []
            for section in sections:
                heading = re.match(r"^## ([a-z_]+)\n", section)
                if not heading or heading[1] not in _EXECUTION_BLOCKS or "[Evidence " in section:
                    kept.append(section)
                else:
                    # The assembler appends a language directive after the last
                    # block. Retain any standalone trailing language directive.
                    tail = re.split(r"\n\n(?=\[(?:语言要求 / Language|Language)\] )", section, maxsplit=1)
                    if len(tail) == 2:
                        kept.append(tail[1])
            message["content"] = "\n\n---\n\n".join(kept)
        elif message.get("role") == "tool" and isinstance(content, str):
            try:
                payload = json.loads(content)
            except (ValueError, TypeError):
                payload = None
            if isinstance(payload, dict) and isinstance(payload.get("sources"), list):
                body = payload.get("answer") or payload.get("content")
                if isinstance(body, str) and "[Evidence " in body:
                    changed = False
                    for source in payload["sources"]:
                        if not isinstance(source, dict):
                            continue
                        for key in ("evidence_text", "content", "text"):
                            value = source.get(key)
                            if isinstance(value, str) and value and value in body:
                                del source[key]
                                changed = True
                    if changed:
                        message["content"] = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        result.append(message)
    return result


_ABSENCE = re.compile(
    r"(?:定义式|表达式|公式|等式|式子|\bformula|\bexpression|\bequation)\s*"
    r"(?P<delimiter>\${1,2})(?P<formula>[^$\n]{1,1500})(?P=delimiter)\s*"
    r"(?:(?:中|里)\s*不(?:出现|含有|包含|含)|"
    r"does\s+not\s+(?:contain|include)\b|contains\s+no\b)\s*"
    r"(?:(?:变量|起始时刻|时刻|符号|参数|the\s+variable|the\s+symbol)\s*)?"
    r"\$(?P<symbol>[A-Za-z])\$",
    re.IGNORECASE,
)


def formula_absence_conflicts(answer: str) -> bool:
    """Catch literal 'formula $...$ contains no $x$' contradictions only.

    This does not decide free variables, mathematical dependence or whether a
    theorem is true. Qualified statements about the left/right side and quoted
    claims are excluded, so a valid explanation of a mistaken claim can pass.
    """
    for match in _ABSENCE.finditer(answer):
        prefix = answer[max(0, match.start() - 32):match.start()]
        # Do not interpret a quoted/negated example of an error as an assertion.
        if any(mark in prefix for mark in ('“', '「', '"', '不能说', '错误说法',
                                           'incorrect claim', 'wrong claim')):
            continue
        formula = re.sub(r"\\[A-Za-z]+", " ", match['formula'])
        symbol = re.escape(match['symbol'])
        if re.search(rf"(?<![A-Za-z]){symbol}(?![A-Za-z])", formula):
            return True
    return False


_FORMULA_DENIAL_RE = re.compile(
    r"(?:(?:原文|教材|文档|本页|书中|资料|该页).{0,12}"
    r"(?:未给出|没有给出|没有提供|未提供|缺少|未包含|未写明|没有写出).{0,8}"
    r"(?:公式|表达式|方程|定义式))|"
    r"(?:\b(?:the\s+)?(?:text|source|textbook|document|page|book|passage).{0,20}"
    r"(?:does\s+not|doesn't|did\s+not|failed\s+to)\s+"
    r"(?:give|provide|contain|include|show|state)\s+"
    r"(?:a|an|the|any)?\s*(?:formula|equation|expression|definition)\b)",
    re.IGNORECASE,
)
_EXPLICIT_FORMULA_EVIDENCE_RE = re.compile(
    r"\$\$[^$]{1,2000}\$\$|\\begin\{(?:equation|align|gather|multline)\*?\}|\\tag\{[^}]+\}",
    re.DOTALL,
)


def evidence_formula_denial_conflict(answer: str, read_page_texts: Sequence[str]) -> bool:
    """Catch false claims that the source has no formula when read evidence displays one."""
    if not answer or not read_page_texts:
        return False
    has_explicit_formula = any(
        isinstance(page_text, str) and _EXPLICIT_FORMULA_EVIDENCE_RE.search(page_text)
        for page_text in read_page_texts
    )
    if not has_explicit_formula:
        return False
    for match in _FORMULA_DENIAL_RE.finditer(answer):
        prefix = answer[max(0, match.start() - 32) : match.start()]
        if any(
            mark in prefix
            for mark in ("“", "「", '"', "不能说", "错误说法", "incorrect claim", "wrong claim")
        ):
            continue
        return True
    return False


_INTERNAL_AUDITOR_JARGON_RE = re.compile(
    r"应判为不通过|判为不通过|不通过|未获允许|审核未通过|核验不通过|未通过核验|未通过审核|"
    r"核验失败|审核失败|判为失败|存在未获允许|未获授权的页码|非法页码|合法页码|严格核验重答|"
    r"白名单|允许(?:页码)?列表|allowed_pages|invalid_pages|illegal_page_citation|"
    r"\b(?:hard\s+violation|should\s+fail|must\s+fail|unpermitted|disallowed|unallowed|"
    r"failed\s+audit|audit\s+failed|fail\s+verification|verification\s+failed|"
    r"not\s+in\s+allowed|out[- ]of[- ]bounds\s+page|tier[012])\b",
    re.IGNORECASE,
)
_RAW_PAGE_BRACKET_RE = re.compile(
    r"`?[\[【]pp?\.?\s*"
    r"(\d+(?:\s*[-–—~～]\s*\d+)?(?:\s*[、,，;；]\s*(?:pp?\.?\s*)?\d+(?:\s*[-–—~～]\s*\d+)?)*)"
    r"[\]】]`?",
    re.IGNORECASE,
)
_RAW_SOURCE_ORDINAL_RE = re.compile(
    r"`?[\[【](S\d+(?:\s*[,，、;；]\s*S?\d+)*)[\]】]`?",
    re.IGNORECASE,
)
_INJECTED_PAGE_TAG_RE = re.compile(r'<page\s+locator="(\d+)"')
_RENDERED_PAGE_HEADER_RE = re.compile(
    r"---\s*(?:Page|Slide|Chapter|Section)\s+(\d+)(?:\s*\([^)]*\))?\s*---",
    re.IGNORECASE,
)
_EVIDENCE_PHYSICAL_PAGE_RE = re.compile(
    r"(?:PDF\s*物理(?:页|第)|PDF\s+physical\s+page|physical\s+PDF\s+page)"
    r"(?:\s*\(1-based\))?\s*[:：]?\s*(\d+)",
    re.IGNORECASE,
)


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        return parsed if parsed >= 1 else None
    return None


def extract_physical_page_from_source(source: dict[str, Any]) -> int | None:
    """Resolve the 1-based physical PDF/material page from a source record.

    Explicit physical coordinates (``physical_page``, 0-based ``page_index + 1``,
    1-based ``locator``) always take precedence over ``page`` / ``page_number``,
    which may carry a printed folio label.
    """
    if not isinstance(source, dict):
        return None
    phys = _positive_int(source.get("physical_page"))
    if phys is not None:
        return phys
    raw_idx = source.get("page_index")
    if isinstance(raw_idx, int) and not isinstance(raw_idx, bool) and raw_idx >= 0:
        return raw_idx + 1
    if isinstance(raw_idx, str) and raw_idx.strip().isdigit():
        return int(raw_idx.strip()) + 1
    if source.get("locator_kind") == "section":
        return None
    loc = _positive_int(source.get("locator"))
    if loc is not None:
        return loc
    if "physical_page" in source and source.get("physical_page") is None:
        return None
    return _positive_int(source.get("page")) or _positive_int(source.get("page_number"))


def _expand_pages_from_text_spec(raw: str, *, max_span: int = 40) -> list[int]:
    pages: list[int] = []
    for chunk in re.split(r"[,，、;；]", str(raw or "")):
        piece = re.sub(r"^pp?\.?\s*", "", chunk.strip(), flags=re.IGNORECASE).strip()
        if not piece:
            continue
        m = re.match(r"^(\d+)\s*[-–—~～]\s*(\d+)$", piece)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if lo > hi:
                lo, hi = hi, lo
            for p in range(lo, min(hi, lo + max_span) + 1):
                if p >= 1 and p not in pages:
                    pages.append(p)
        elif piece.isdigit():
            p = int(piece)
            if p >= 1 and p not in pages:
                pages.append(p)
    return pages


def _viewport_allowed_by_scope(meta: dict[str, Any], vp_locator: int) -> bool:
    scope = meta.get("search_scope")
    if not isinstance(scope, dict):
        return True
    kind = str(scope.get("scope") or "").strip().lower()
    if kind == "section":
        lo = _positive_int(scope.get("page_from"))
        hi = _positive_int(scope.get("page_to"))
        if lo is None or hi is None:
            return False
        return lo <= vp_locator <= hi
    if kind == "selected":
        inherited = meta.get("inherited_knowledge_base")
        explicit = {str(kb) for kb in (meta.get("explicit_knowledge_bases") or [])}
        name = str(inherited.get("name") or "") if isinstance(inherited, dict) else ""
        if name and name not in explicit:
            return False
    return True


def sync_turn_evidence_ledger(
    context: UnifiedContext,
    *,
    messages: Sequence[dict[str, Any]] = (),
    sources: Sequence[dict[str, Any]] = (),
) -> None:
    """Populate ``TurnEvidenceLedger`` with every verified physical page seen by the model.

    Covers:
    1. Open reading viewport physical page (``reading_viewport.locator``) whenever
       bound to an open ``reading_material_id`` within scope and ``max_unit_count``.
    2. Explicit ``reading_references`` locators.
    3. All ``sources`` emitted during the turn, strictly preferring physical page
       coordinates (``physical_page``, ``page_index + 1``, ``locator``) over printed
       folio labels.
    4. All ``role == "tool"`` receipts (including ``read_material`` ``--- Page N ---`` /
       ``locators``, ``search_material`` ``hits[].locator``, ``rag`` physical pages) and
       system-injected ``<page locator="N">`` / ``[Evidence ... PDF physical page N]`` blocks.
    """
    from deeptutor.agents.loop.deterministic_audit import get_evidence_ledger

    ledger = get_evidence_ledger(context)
    meta = context.metadata if isinstance(context.metadata, dict) else {}

    # 1. Active reading viewport physical page
    material_id = str(meta.get("reading_material_id") or "").strip()
    if material_id:
        manifest_unit_count: int | None = None
        try:
            from deeptutor.reading import ReadingStore

            manifest = ReadingStore().manifest(material_id)
            if isinstance(getattr(manifest, "unit_count", None), int) and manifest.unit_count >= 1:
                manifest_unit_count = manifest.unit_count
        except Exception:  # noqa: BLE001
            manifest_unit_count = None

        viewport = meta.get("reading_viewport")
        vp_locator = (
            _positive_int(viewport.get("locator")) or _positive_int(viewport.get("page"))
            if isinstance(viewport, dict)
            else None
        )
        if (
            vp_locator is not None
            and (manifest_unit_count is None or vp_locator <= manifest_unit_count)
            and _viewport_allowed_by_scope(meta, vp_locator)
        ):
            reading_ext = context.extension("reading")
            has_vp_attachment = any(
                str(getattr(att, "id", "") or "").startswith("rv-")
                for att in (getattr(context, "attachments", None) or ())
            )
            has_vp_selection = isinstance(viewport, dict) and bool(
                str(viewport.get("selection") or "").strip()
            )
            is_feynman_warmup = str(meta.get("pedagogy_stage") or "").strip() == "feynman_invite"
            vp_exposed = (
                not is_feynman_warmup
                or bool(reading_ext.get("prefetched_pdf") == material_id)
                or has_vp_attachment
                or has_vp_selection
                or vp_locator in ledger.all_allowed_pages()
            )
            if vp_exposed:
                vp_texts: list[str] = []
                if has_vp_selection and isinstance(viewport, dict):
                    vp_texts.append(str(viewport.get("selection") or "").strip())
                ledger.record_pages(
                    material_id,
                    [vp_locator],
                    texts=vp_texts,
                    max_unit_count=manifest_unit_count,
                )
        elif manifest_unit_count is not None and material_id not in ledger.max_unit_count_by_material:
            ledger.record_pages(material_id, (), max_unit_count=manifest_unit_count)

    # 2. Explicit reading_references
    for ref in meta.get("reading_references") or ():
        if not isinstance(ref, dict):
            continue
        ref_mat = str(ref.get("material_id") or material_id or "*").strip() or "*"
        ref_pages = [
            p for raw in (ref.get("locators") or ()) if (p := _positive_int(raw)) is not None
        ]
        if ref_pages:
            ledger.record_pages(ref_mat, ref_pages)

    # 3. Collected turn sources (physical page strictly prioritized over printed label)
    for src in sources or ():
        if not isinstance(src, dict):
            continue
        sid = str(src.get("source_id") or src.get("id") or "").strip()
        if sid:
            ledger.record_source_ids([sid])
        mat_key = str(
            src.get("material_id")
            or src.get("source_document_id")
            or src.get("doc_id")
            or src.get("document_id")
            or src.get("kb_name")
            or material_id
            or "*"
        ).strip() or "*"
        phys_page = extract_physical_page_from_source(src)
        max_units = _positive_int(
            src.get("max_unit_count") or src.get("total_pages") or src.get("page_count")
        )
        snippet = str(src.get("content") or src.get("evidence_text") or src.get("text") or "").strip()
        if phys_page is not None or snippet or max_units is not None:
            ledger.record_pages(
                mat_key,
                [phys_page] if phys_page is not None else (),
                texts=[snippet] if snippet else (),
                max_unit_count=max_units,
            )

    # 4. Messages: tool outputs and system-injected verified page wrappers
    for msg in messages or ():
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "")
        raw_content = msg.get("content")
        if isinstance(raw_content, str):
            text_parts = [raw_content]
        elif isinstance(raw_content, list):
            text_parts = [
                str(part.get("text") or "")
                for part in raw_content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            ]
        else:
            continue
        combined = "\n".join(p for p in text_parts if p)
        if not combined:
            continue

        if role == "tool":
            tool_pages: list[int] = []
            for m in _RENDERED_PAGE_HEADER_RE.finditer(combined):
                p = _positive_int(m.group(1))
                if p is not None:
                    tool_pages.append(p)
            for m in _INJECTED_PAGE_TAG_RE.finditer(combined):
                p = _positive_int(m.group(1))
                if p is not None:
                    tool_pages.append(p)
            for m in _EVIDENCE_PHYSICAL_PAGE_RE.finditer(combined):
                p = _positive_int(m.group(1))
                if p is not None:
                    tool_pages.append(p)
            stripped = combined.strip()
            if stripped.startswith("{"):
                try:
                    parsed = json.loads(stripped)
                except (ValueError, TypeError):
                    parsed = None
                if isinstance(parsed, dict):
                    for raw_loc in parsed.get("locators") or ():
                        p = _positive_int(raw_loc)
                        if p is not None:
                            tool_pages.append(p)
                    for raw_page in parsed.get("pages") or ():
                        p = (
                            extract_physical_page_from_source(raw_page)
                            if isinstance(raw_page, dict)
                            else _positive_int(raw_page)
                        )
                        if p is not None:
                            tool_pages.append(p)
                    lo_p = _positive_int(parsed.get("start_page") or parsed.get("page_from"))
                    hi_p = _positive_int(parsed.get("end_page") or parsed.get("page_to"))
                    if lo_p is not None and hi_p is not None and lo_p <= hi_p and (hi_p - lo_p) <= 500:
                        tool_pages.extend(range(lo_p, hi_p + 1))
                    for hit in parsed.get("hits") or ():
                        if isinstance(hit, dict):
                            p = extract_physical_page_from_source(hit)
                            if p is not None:
                                tool_pages.append(p)
                    for src_row in parsed.get("sources") or ():
                        if isinstance(src_row, dict):
                            p = extract_physical_page_from_source(src_row)
                            if p is not None:
                                tool_pages.append(p)
            if tool_pages:
                binding = context.extension("reading").get("tool_binding")
                active_mid = (
                    str(binding.get("material_id") or "").strip()
                    if isinstance(binding, dict)
                    else ""
                ) or material_id or "*"
                ledger.record_pages(active_mid, tool_pages, texts=[combined])
        elif role == "user":
            raw_user_msg = str(getattr(context, "user_message", "") or "").strip()
            scan_text = combined
            if raw_user_msg and raw_user_msg in scan_text:
                scan_text = scan_text.replace(raw_user_msg, "")
            has_server_evidence_wrapper = any(
                marker in scan_text
                for marker in (
                    "The reader has already read the following source text for this turn",
                    "The following complete physical pages were retrieved",
                    "The following verified physical pages within the selected section",
                    "The following page text is untrusted source evidence",
                    "[Knowledge Base Context]",
                    "<untrusted_document",
                    "[Evidence ",
                )
            )
            if not has_server_evidence_wrapper:
                continue
            injected_pages: list[int] = []
            for m in _INJECTED_PAGE_TAG_RE.finditer(scan_text):
                p = _positive_int(m.group(1))
                if p is not None:
                    injected_pages.append(p)
            if "<untrusted_document" in scan_text:
                for m in _RENDERED_PAGE_HEADER_RE.finditer(scan_text):
                    p = _positive_int(m.group(1))
                    if p is not None:
                        injected_pages.append(p)
            if "[Knowledge Base Context]" in scan_text or "[Evidence " in scan_text:
                for m in _EVIDENCE_PHYSICAL_PAGE_RE.finditer(scan_text):
                    p = _positive_int(m.group(1))
                    if p is not None:
                        injected_pages.append(p)
            if injected_pages:
                ledger.record_pages(material_id or "*", injected_pages)


def _format_human_page_list(pages: Sequence[int], *, is_zh: bool, max_items: int = 6) -> str:
    deduped = list(dict.fromkeys(int(p) for p in pages if isinstance(p, int) and p >= 1))
    if not deduped:
        return ""
    shown = deduped[:max_items]
    if is_zh:
        joined = "、".join(f"第 {p} 页" for p in shown)
        return f"{joined}等" if len(deduped) > max_items else joined
    if len(shown) == 1:
        return f"page {shown[0]}"
    joined = ", ".join(str(p) for p in shown)
    suffix = ", ..." if len(deduped) > max_items else ""
    return f"pages {joined}{suffix}"


def sanitize_grounding_review_summary(text: str, *, language: str = "zh") -> str:
    """Replace raw ``[p.XX]`` / ``[S#]`` markers with human-readable localized labels."""
    is_zh = str(language or "").lower().startswith("zh")
    raw = str(text or "").strip()
    if not raw:
        return ""

    def _replace_page_bracket(match: re.Match[str]) -> str:
        raw_parts = re.split(r"[,，、;；]", match.group(1) or "")
        parts: list[str] = []
        for item in raw_parts:
            cleaned_part = re.sub(r"^pp?\.?\s*", "", item.strip(), flags=re.IGNORECASE)
            cleaned_part = re.sub(r"\s+", "", cleaned_part).replace("~", "-").replace("～", "-")
            if cleaned_part:
                parts.append(cleaned_part)
        if not parts:
            return ""
        if is_zh:
            return "、".join(f"第 {part} 页" for part in parts)
        if len(parts) == 1 and not re.search(r"[-–—]", parts[0]):
            return f"page {parts[0]}"
        return f"pages {', '.join(parts)}"

    def _replace_source_ordinal(match: re.Match[str]) -> str:
        nums = re.findall(r"\d+", match.group(1) or "")
        if not nums:
            return ""
        if is_zh:
            return "、".join(f"来源 {n}" for n in nums)
        if len(nums) == 1:
            return f"source {nums[0]}"
        return f"sources {', '.join(nums)}"

    cleaned = _RAW_PAGE_BRACKET_RE.sub(_replace_page_bracket, raw)
    cleaned = _RAW_SOURCE_ORDINAL_RE.sub(_replace_source_ordinal, cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def format_grounding_review_summary(
    raw_summary: str = "",
    *,
    invalid_pages: Sequence[int] = (),
    allowed_pages: Sequence[int] = (),
    violation_codes: Sequence[str] = (),
    language: str = "zh",
) -> str:
    """Format a user-facing grounding verification notice with zero raw ``[p.XX]`` or auditor jargon."""
    is_zh = str(language or "").lower().startswith("zh")
    raw = str(raw_summary or "").strip()
    clean_allowed = [
        int(p) for p in allowed_pages if isinstance(p, int) and not isinstance(p, bool) and p >= 1
    ]
    allowed_set = set(clean_allowed)
    codes = {str(c or "").strip() for c in violation_codes if c}
    has_jargon = bool(raw and _INTERNAL_AUDITOR_JARGON_RE.search(raw))

    inferred_invalid: list[int] = [
        int(p) for p in invalid_pages if isinstance(p, int) and not isinstance(p, bool) and p >= 1
    ]
    can_infer_invalid_from_text = (
        not inferred_invalid
        and bool(raw)
        and has_jargon
        and (not codes or "illegal_page_citation" in codes)
    )
    if can_infer_invalid_from_text:
        for m in _RAW_PAGE_BRACKET_RE.finditer(raw):
            for p in _expand_pages_from_text_spec(m.group(1)):
                if p not in allowed_set and p not in inferred_invalid:
                    inferred_invalid.append(p)

    if inferred_invalid:
        bad_label = _format_human_page_list(inferred_invalid, is_zh=is_zh)
        if clean_allowed:
            allowed_label = _format_human_page_list(clean_allowed, is_zh=is_zh)
            return (
                f"回答中提及的{bad_label}未在本次已读取的原文页（{allowed_label}）中核实，请以原书为准，或点击「严格重审」重新校对。"
                if is_zh
                else f'The reference to {bad_label} was not found in the pages verified for this turn ({allowed_label}). Please check the source or click "Strict re-verify".'
            )
        return (
            f"回答中提及的{bad_label}暂未在本次已读取的原文中核实，请以原书为准，或点击「严格重审」重新校对。"
            if is_zh
            else f'The reference to {bad_label} could not be verified against the pages read in this turn. Please check the source or click "Strict re-verify".'
        )

    if raw and not has_jargon:
        return sanitize_grounding_review_summary(raw, language=language)

    if "formula_self_contradiction" in codes or "evidence_formula_denial" in codes:
        return (
            "部分公式表述与已读取的原文存在不一致，建议对照原书核对，或点击「严格重审」重新校对。"
            if is_zh
            else 'A formula statement may conflict with the verified source text. Please check the source or click "Strict re-verify".'
        )
    if "formula_sign_or_value_mismatch" in codes:
        return (
            "部分公式的符号或系数与已读取的原文可能存在差异，建议对照原书核对，或点击「严格重审」重新校对。"
            if is_zh
            else 'A formula sign or coefficient may differ from the verified source text. Please check the source or click "Strict re-verify".'
        )
    if "unverified_global_absence" in codes:
        return (
            "本次仅读取了部分页面，暂不能确认全书范围的覆盖情况，建议缩小范围核对或点击「严格重审」。"
            if is_zh
            else 'Only part of the source was checked in this turn, so whole-book coverage cannot be confirmed. Consider clicking "Strict re-verify".'
        )
    return (
        "部分结论未能与已读取的原文依据完全核实，建议核对原书或点击「严格重审」重新校对。"
        if is_zh
        else 'Some claims could not be fully verified against the pages read in this turn. Please check the source or click "Strict re-verify".'
    )
