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
