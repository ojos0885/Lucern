"""Zero-key Web-AI Relay service for the headless Personal Wiki engine.

SECURITY & HONEST MASTERY INVARIANT:
- Strictly headless core: free of web framework, desktop shell, or API router imports.
- Read/staging firewall: never writes to mastery projections or FSRS review state;
  every import response returns ``mutates_verified_mastered: False`` and
  ``mutates_fsrs: False``.
- Inbound text is scanned via ``scan_wiki_prompt_injection`` before any parsing or
  storage; injection hits are logged with ``injection_blocked=1`` and hard-blocked
  from Wiki, notebook explanations, and Card Inbox staging.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.notes.blocks import safe_link
from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard
from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.onboarding.zero_key_onboarding import parse_web_ai_reply_with_meta
from deeptutor.services.practice.card_quality import audit_card_candidate
from deeptutor.services.practice.closed_loop_engine.pedagogy import (
    ensure_closed_loop_tables,
)
from deeptutor.services.storage.store_registry import record_store_version
from deeptutor.services.wiki.compiler import compile_page_deterministic
from deeptutor.services.wiki.ingest import ingest_external_clip
from deeptutor.services.wiki.paths import book_folder_slug, validate_page_key
from deeptutor.services.wiki.sanitizer import (
    sanitize_markdown_links,
    scan_wiki_prompt_injection,
    strip_control_chars_preserving_newlines,
)

WEB_AI_RELAY_SCHEMA_FEATURE = "mistake_triage_v1"
WEB_AI_RELAY_SCHEMA_VERSION = 1

VALID_RELAY_STRATEGIES: frozenset[str] = frozenset(
    {"hint_first", "full_analysis", "mistake_diagnosis"}
)
SUGGESTED_WEB_AI_PROVIDERS: tuple[str, ...] = ("ChatGPT", "DeepSeek", "Claude", "Kimi")
MAX_STAGED_CARDS_PER_IMPORT = 5

_JSON_FENCE_RE = re.compile(r"```(?:json\b)?\s*([\s\S]*?)\s*```", re.IGNORECASE)
_MD_SECTION_RE = re.compile(
    r"(?:^|\n)(?:#{1,6}\s+\S|(?:[-*]|\d+\.)\s+\*\*[^*\n]+\*\*)",
    re.MULTILINE,
)

_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS web_ai_relay_imports (
        relay_id             TEXT PRIMARY KEY,
        user_id              TEXT NOT NULL DEFAULT 'local',
        workspace_id         TEXT NOT NULL DEFAULT 'default',
        entry_id             INTEGER,
        kc_id                TEXT NOT NULL DEFAULT '',
        material_id          TEXT NOT NULL DEFAULT '',
        locator              INTEGER CHECK (locator IS NULL OR locator >= 1),
        strategy             TEXT NOT NULL DEFAULT 'hint_first' CHECK (strategy IN (
                                 'hint_first',
                                 'full_analysis',
                                 'mistake_diagnosis'
                             )),
        prompt_digest        TEXT NOT NULL,
        raw_reply            TEXT NOT NULL,
        parsed_json          TEXT NOT NULL DEFAULT '{}',
        injection_blocked    INTEGER NOT NULL DEFAULT 0 CHECK (injection_blocked IN (0, 1)),
        blocked_reason       TEXT NOT NULL DEFAULT '',
        wiki_ingest_id       TEXT NOT NULL DEFAULT '',
        staged_card_ids_json TEXT NOT NULL DEFAULT '[]',
        applied_to_mistake   INTEGER NOT NULL DEFAULT 0 CHECK (applied_to_mistake IN (0, 1)),
        created_at           REAL NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_web_ai_relay_entry
        ON web_ai_relay_imports(user_id, workspace_id, entry_id, created_at DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_web_ai_relay_kc
        ON web_ai_relay_imports(user_id, workspace_id, kc_id, created_at DESC)
    """,
)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def _index_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='index' AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def ensure_web_ai_relay_schema(conn: sqlite3.Connection) -> None:
    """Idempotently create ``web_ai_relay_imports`` + indexes and record shared store version."""
    has_table = _table_exists(conn, "web_ai_relay_imports")
    has_entry_idx = _index_exists(conn, "idx_web_ai_relay_entry")
    has_kc_idx = _index_exists(conn, "idx_web_ai_relay_kc")
    if has_table and has_entry_idx and has_kc_idx:
        try:
            ver_row = conn.execute(
                "SELECT version FROM lucern_store_versions WHERE feature = ?",
                (WEB_AI_RELAY_SCHEMA_FEATURE,),
            ).fetchone()
            if ver_row is not None and int(ver_row[0]) >= WEB_AI_RELAY_SCHEMA_VERSION:
                return
        except sqlite3.OperationalError:
            pass

    for stmt in _DDL_STATEMENTS:
        conn.execute(stmt)
    record_store_version(conn, WEB_AI_RELAY_SCHEMA_FEATURE, WEB_AI_RELAY_SCHEMA_VERSION)


def _resolve_target_page_key(kc_id: str, material_id: str) -> str:
    clean_kc = str(kc_id or "").strip()
    if clean_kc and "." in clean_kc:
        sid = clean_kc.split(".", 1)[0]
        candidate = f"subjects/{sid}/{clean_kc}"
        try:
            validate_page_key(candidate)
            return candidate
        except ValueError:
            pass
    clean_mid = str(material_id or "").strip()
    if clean_mid:
        title = clean_mid
        try:
            from deeptutor.reading.store import ReadingStore

            rstore = ReadingStore()
            if rstore.exists(clean_mid):
                manifest = rstore.manifest(clean_mid)
                title = manifest.title or manifest.filename or clean_mid
        except Exception:
            pass
        candidate = f"books/{book_folder_slug(title, clean_mid)}/_book"
        try:
            validate_page_key(candidate)
            return candidate
        except ValueError:
            pass
    return ""


def load_notebook_entry_for_relay(conn: sqlite3.Connection, entry_id: int) -> dict[str, Any]:
    """Fetch a ``notebook_entries`` row for ACL & context hydration; raise ``KeyError`` if absent."""
    if not _table_exists(conn, "notebook_entries"):
        raise KeyError(f"Notebook entry {entry_id} not found")
    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT * FROM notebook_entries WHERE id = ?",
            (int(entry_id),),
        ).fetchone()
        if row is None:
            raise KeyError(f"Notebook entry {entry_id} not found")
        data = dict(row)
    finally:
        conn.row_factory = prev_rf

    mid = str(data.get("material_id") or "").strip()
    if not mid and str(data.get("origin_type") or "").strip().lower() in {
        "reading",
        "material",
        "immersive_reading",
    }:
        mid = str(data.get("origin_ref") or "").strip()
    data["resolved_material_id"] = mid

    raw_sec = str(data.get("section_id") or "").strip()
    locator: int | None = None
    if raw_sec.isdigit():
        sec_val = int(raw_sec)
        if sec_val >= 1:
            locator = sec_val
    data["locator"] = locator
    return data


def build_web_ai_relay_prompt(
    *,
    strategy: str = "hint_first",
    kc_id: str = "",
    material_id: str = "",
    locator: int | None = None,
    question: str = "",
    user_answer: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """Build a copy-ready anti-spoiler or diagnostic prompt for an external Web-AI."""
    clean_strategy = str(strategy or "hint_first").strip()
    if clean_strategy not in VALID_RELAY_STRATEGIES:
        raise ValueError(f"Unsupported relay strategy: {strategy!r}")
    if locator is not None and int(locator) < 1:
        raise ValueError("locator must be >= 1")

    lang_en = str(language or "zh").strip().lower().startswith("en")
    clean_kc = str(kc_id or "").strip()
    clean_mid = str(material_id or "").strip()
    clean_q = str(question or "").strip()
    clean_ans = str(user_answer or "").strip()
    target_page_key = _resolve_target_page_key(clean_kc, clean_mid)

    context_lines: list[str] = []
    if clean_kc:
        context_lines.append(
            f"- Knowledge Point: {clean_kc}" if lang_en else f"- 知识点：{clean_kc}"
        )
    if clean_mid:
        loc_suffix = f" p.{int(locator)}" if locator is not None else ""
        context_lines.append(
            f"- Material: {clean_mid}{loc_suffix}"
            if lang_en
            else f"- 教材出处：{clean_mid}{loc_suffix}"
        )
    elif locator is not None:
        context_lines.append(
            f"- Page: p.{int(locator)}" if lang_en else f"- 页码：p.{int(locator)}"
        )
    if clean_q:
        context_lines.append(f"- Question:\n{clean_q}" if lang_en else f"- 题目内容：\n{clean_q}")
    if clean_ans:
        context_lines.append(
            f"- My Current Attempt:\n{clean_ans}" if lang_en else f"- 我的作答：\n{clean_ans}"
        )
    context_block = (
        "\n".join(context_lines)
        if context_lines
        else (
            "- (No additional question excerpt attached)"
            if lang_en
            else "- （未附带额外题干，请结合上下文引导）"
        )
    )

    if lang_en:
        if clean_strategy == "hint_first":
            goal = (
                "Act as a Socratic STEM tutor. DO NOT give away the final answer directly.\n"
                "1. Give at most 2 progressive hints and pinpoint the first premise or theorem to check.\n"
                "2. Ask 1 short self-check question for me to try next.\n"
                "3. At the end, optionally append 1-2 atomic review cards formatted as `Q: ...` and `A: ...`."
            )
        elif clean_strategy == "mistake_diagnosis":
            goal = (
                "Diagnose why my attempt went wrong without fluff.\n"
                "1. Pinpoint the exact step or premise where the reasoning diverged.\n"
                "2. Classify the gap (formula/theorem gap, reasoning derailment, or calculation slip).\n"
                "3. Provide the corrected derivation and 1-2 `Q: ...` / `A: ...` flashcards targeting the trap."
            )
        else:
            goal = (
                "Provide a concise, rigorous step-by-step analysis.\n"
                "1. List prerequisites and key formulas (use standard LaTeX `$...$`).\n"
                "2. Show the clean derivation and highlight common traps.\n"
                "3. Append 1-3 atomic `Q: ...` / `A: ...` flashcards for spaced review."
            )
        prompt_text = (
            f"{goal}\n\n"
            f"Context:\n{context_block}\n\n"
            "Output in clean Markdown (or JSON with `summary` and `cards: [{question, answer}]`)."
        )
    else:
        if clean_strategy == "hint_first":
            goal = (
                "请作为苏格拉底式助教引导我思考，【不要直接剧透最终答案】。\n"
                "1. 先给出 1～2 条渐进式提示，指出应先核对哪个定理、定义或前提边界；\n"
                "2. 给出一道简短的自我检验小问，让我自己补全关键一步；\n"
                "3. 最后可附 1～2 组 `Q: ...` / `A: ...` 格式的原子记忆卡片。"
            )
        elif clean_strategy == "mistake_diagnosis":
            goal = (
                "请帮我做精准错因诊断：\n"
                "1. 指出我的作答具体从哪一步开始偏离、遗漏了什么前提条件；\n"
                "2. 归因属于哪类失误（公式定理缺口 / 第 k 步推理脱轨 / 计算笔误）；\n"
                "3. 给出修正后的关键推导，并附 1～2 组 `Q: ...` / `A: ...` 易错点卡片。"
            )
        else:
            goal = (
                "请给出结构清晰、严谨的分步解析：\n"
                "1. 先列出核心前提条件与关键公式（公式请使用标准 LaTeX `$...$`）；\n"
                "2. 分步推导并标出常见陷阱与边界条件；\n"
                "3. 文末附 1～3 组 `Q: ...` / `A: ...` 原子复习卡片。"
            )
        prompt_text = (
            f"{goal}\n\n"
            f"题目与上下文：\n{context_block}\n\n"
            '请使用清晰 Markdown（或 JSON：`{"summary": "...", "cards": [{"question": "...", "answer": "..."}]}`）输出。'
        )

    prompt_digest = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()[:16]
    return {
        "strategy": clean_strategy,
        "prompt_text": prompt_text,
        "prompt_digest": prompt_digest,
        "target_page_key": target_page_key,
        "suggested_providers": list(SUGGESTED_WEB_AI_PROVIDERS),
    }


def _sanitize_text_and_collect_urls(
    text: str,
    *,
    workspace_id: str,
    dropped_urls: list[str],
) -> str:
    cleaned, dropped = sanitize_markdown_links(str(text or "").strip(), workspace_id=workspace_id)
    for url in dropped:
        if url not in dropped_urls:
            dropped_urls.append(url)
    return cleaned


def _extract_json_payload(clean_text: str) -> Any | None:
    stripped = clean_text.strip()
    candidates: list[str] = []
    if stripped.startswith("{") or stripped.startswith("["):
        candidates.append(stripped)
    for match in _JSON_FENCE_RE.finditer(clean_text):
        body = match.group(1).strip()
        if body:
            candidates.append(body)
    for raw in candidates:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if isinstance(parsed, (dict, list)):
            return parsed
    return None


def _extract_cards_from_items(
    raw_items: Any,
    *,
    workspace_id: str,
    dropped_urls: list[str],
) -> list[dict[str, str]]:
    if not isinstance(raw_items, list):
        return []
    cards: list[dict[str, str]] = []
    seen_q: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        q_raw = str(item.get("question") or item.get("q") or item.get("front") or "").strip()
        a_raw = str(item.get("answer") or item.get("a") or item.get("back") or "").strip()
        expl_raw = str(item.get("explanation") or "").strip()
        for url_key in ("url", "href", "link"):
            u_val = str(item.get(url_key) or "").strip()
            if u_val and not safe_link(u_val) and u_val not in dropped_urls:
                dropped_urls.append(u_val)
        q_clean = _sanitize_text_and_collect_urls(
            q_raw, workspace_id=workspace_id, dropped_urls=dropped_urls
        )
        a_clean = _sanitize_text_and_collect_urls(
            a_raw, workspace_id=workspace_id, dropped_urls=dropped_urls
        )
        expl_clean = _sanitize_text_and_collect_urls(
            expl_raw, workspace_id=workspace_id, dropped_urls=dropped_urls
        )
        if len(q_clean) < 2 or not a_clean:
            continue
        q_key = q_clean.casefold()
        if q_key in seen_q:
            continue
        seen_q.add(q_key)
        cards.append(
            {
                "question": q_clean[:500],
                "answer": a_clean[:1200],
                "explanation": expl_clean[:1500],
            }
        )
        if len(cards) >= 12:
            break
    return cards


def _is_url_field_key(key_name: str) -> bool:
    lowered = str(key_name or "").strip().lower()
    return lowered in {"url", "href", "link"} or lowered.endswith(("_url", "_href", "_link"))


def _sanitize_json_value(
    value: Any,
    *,
    workspace_id: str,
    dropped_urls: list[str],
    key_name: str = "",
) -> Any:
    if isinstance(value, dict):
        return {
            k: _sanitize_json_value(
                v,
                workspace_id=workspace_id,
                dropped_urls=dropped_urls,
                key_name=str(k),
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [
            _sanitize_json_value(
                item,
                workspace_id=workspace_id,
                dropped_urls=dropped_urls,
            )
            for item in value
        ]
    if isinstance(value, str):
        stripped = value.strip()
        if _is_url_field_key(key_name):
            if stripped and not safe_link(stripped):
                if stripped not in dropped_urls:
                    dropped_urls.append(stripped)
                return ""
            return stripped
        return _sanitize_text_and_collect_urls(
            value,
            workspace_id=workspace_id,
            dropped_urls=dropped_urls,
        )
    return value


def _parse_json_obj(
    raw_json_obj: Any,
    *,
    workspace_id: str,
    dropped_urls: list[str],
) -> tuple[str, str, list[dict[str, str]]] | None:
    json_obj = _sanitize_json_value(
        raw_json_obj,
        workspace_id=workspace_id,
        dropped_urls=dropped_urls,
    )
    if isinstance(json_obj, dict):
        cards: list[dict[str, str]] = []
        for card_key in ("cards", "flashcards", "qa_cards", "qa"):
            if card_key in json_obj:
                cards = _extract_cards_from_items(
                    json_obj.get(card_key),
                    workspace_id=workspace_id,
                    dropped_urls=dropped_urls,
                )
                if cards:
                    break
        if not cards and (json_obj.get("question") or json_obj.get("q")):
            cards = _extract_cards_from_items(
                [json_obj],
                workspace_id=workspace_id,
                dropped_urls=dropped_urls,
            )

        summary_parts: list[str] = []
        for text_key in (
            "summary_markdown",
            "summary",
            "diagnosis",
            "analysis",
            "explanation",
            "hint",
        ):
            val = json_obj.get(text_key)
            if isinstance(val, str) and val.strip():
                cleaned_part = _sanitize_text_and_collect_urls(
                    val, workspace_id=workspace_id, dropped_urls=dropped_urls
                )
                if cleaned_part and cleaned_part not in summary_parts:
                    summary_parts.append(cleaned_part)
        for list_key in ("hints", "key_points"):
            val = json_obj.get(list_key)
            if isinstance(val, list):
                bullets = [
                    "- "
                    + _sanitize_text_and_collect_urls(
                        str(x), workspace_id=workspace_id, dropped_urls=dropped_urls
                    )
                    for x in val
                    if str(x or "").strip()
                ]
                if bullets:
                    summary_parts.append("\n".join(bullets))

        if summary_parts or cards:
            summary_md = "\n\n".join(summary_parts).strip()
            if not summary_md and cards:
                summary_md = "\n".join(f"- **{c['question']}**: {c['answer']}" for c in cards)
            summary_md = _sanitize_text_and_collect_urls(
                summary_md,
                workspace_id=workspace_id,
                dropped_urls=dropped_urls,
            )
            return "json", summary_md, cards

    if isinstance(json_obj, list):
        cards = _extract_cards_from_items(
            json_obj,
            workspace_id=workspace_id,
            dropped_urls=dropped_urls,
        )
        if cards:
            summary_md = "\n".join(f"- **{c['question']}**: {c['answer']}" for c in cards)
            summary_md = _sanitize_text_and_collect_urls(
                summary_md,
                workspace_id=workspace_id,
                dropped_urls=dropped_urls,
            )
            return "json", summary_md, cards

    return None


def _parse_clean_reply(
    clean_text: str,
    *,
    raw_stripped_text: str = "",
    material_id: str,
    locator: int | None,
    workspace_id: str,
    dropped_urls: list[str],
) -> tuple[str, str, list[dict[str, str]]]:
    """3-tier fallback parser: ``json`` -> ``qa_cards`` / ``markdown_sections`` -> ``plain_text``."""
    raw_json_candidate = raw_stripped_text or clean_text
    raw_json_obj = _extract_json_payload(raw_json_candidate)
    if raw_json_obj is not None:
        json_dropped: list[str] = []
        parsed_json = _parse_json_obj(
            raw_json_obj,
            workspace_id=workspace_id,
            dropped_urls=json_dropped,
        )
        if parsed_json is not None:
            dropped_urls[:] = json_dropped
            return parsed_json

    qa_meta = parse_web_ai_reply_with_meta(
        clean_text,
        source_title=material_id,
        page=locator,
        limit=12,
    )
    qa_cards_raw = list(qa_meta.get("cards") or [])
    if qa_cards_raw:
        cards = _extract_cards_from_items(
            qa_cards_raw,
            workspace_id=workspace_id,
            dropped_urls=dropped_urls,
        )
        if cards:
            return "qa_cards", clean_text.strip(), cards

    if _MD_SECTION_RE.search(clean_text):
        return "markdown_sections", clean_text.strip(), []

    return "plain_text", clean_text.strip(), []


def _resolve_material_title(material_id: str) -> str:
    clean_mid = str(material_id or "").strip()
    if not clean_mid:
        return ""
    try:
        from deeptutor.reading.store import ReadingStore

        rstore = ReadingStore()
        if rstore.exists(clean_mid):
            manifest = rstore.manifest(clean_mid)
            return str(manifest.title or manifest.filename or clean_mid)[:240]
    except Exception:
        pass
    return ""


def _stage_relay_cards_to_inbox(
    conn: sqlite3.Connection,
    *,
    cards: list[dict[str, str]],
    material_id: str,
    locator: int | None,
    kc_id: str,
    summary_excerpt: str,
    source_kind: str,
    now: float,
) -> list[str]:
    staged_ids: list[str] = []
    mat_title = _resolve_material_title(material_id)
    loc_val = max(0, int(locator or 0))
    kc_clean = str(kc_id or "").strip()[:120]

    for card in cards[:MAX_STAGED_CARDS_PER_IMPORT]:
        q_clean = str(card.get("question") or "").strip()[:2000]
        a_clean = str(card.get("answer") or "").strip()[:600]
        if not q_clean or not a_clean:
            continue
        expl = str(card.get("explanation") or "").strip()[:3000]
        audit = audit_card_candidate(
            question=q_clean,
            correct_answer=a_clean,
            source_excerpt=summary_excerpt[:1500],
        )
        quality_score = int(audit.get("score") or 80)
        quality_issues = list(audit.get("issues") or [])
        fp_question = re.sub(r"\\s+", " ", q_clean.casefold())[:240]
        fp_answer = re.sub(r"\\s+", " ", a_clean.casefold())[:160]
        fp_raw = f"{source_kind}|{material_id.strip().casefold()}|{fp_question}|{fp_answer}"
        fp = hashlib.sha256(fp_raw.encode("utf-8")).hexdigest()[:24]

        existing = conn.execute(
            """SELECT draft_id FROM practice_staged_cards
               WHERE fingerprint = ? AND status IN ('pending', 'accepted', 'auto_enqueued')
               ORDER BY created_at DESC LIMIT 1""",
            (fp,),
        ).fetchone()
        if existing is not None:
            staged_ids.append(str(existing[0]))
            continue

        draft_id = f"inbox_{uuid.uuid4().hex[:14]}"
        conn.execute(
            """INSERT INTO practice_staged_cards(
                draft_id, session_id, turn_id, material_id, material_title, locator,
                knowledge_point_id, question, question_type, correct_answer,
                explanation, source_excerpt, status, committed_entry_id, created_at, decided_at,
                source_kind, quality_score, quality_issues_json, occlusion_json, fingerprint
            ) VALUES (?, 'web_ai_relay', '', ?, ?, ?, ?, ?, 'short_answer', ?, ?, ?, 'pending', NULL, ?, NULL, ?, ?, ?, '', ?)""",
            (
                draft_id,
                material_id.strip(),
                mat_title,
                loc_val,
                kc_clean,
                q_clean,
                a_clean,
                expl,
                summary_excerpt[:2000],
                now,
                source_kind,
                quality_score,
                json.dumps(quality_issues, ensure_ascii=False),
                fp,
            ),
        )
        staged_ids.append(draft_id)
    return staged_ids


def import_web_ai_relay_reply(
    conn: sqlite3.Connection,
    *,
    raw_reply: str,
    prompt_digest: str = "",
    strategy: str = "hint_first",
    entry_id: int | None = None,
    kc_id: str = "",
    material_id: str = "",
    locator: int | None = None,
    apply_to_wiki: bool = True,
    apply_to_mistake: bool = False,
    stage_flashcard: bool = False,
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Sanitize, parse, audit, and route a pasted Web-AI reply without touching mastery/FSRS."""
    ensure_web_ai_relay_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)

    clean_strategy = str(strategy or "hint_first").strip()
    if clean_strategy not in VALID_RELAY_STRATEGIES:
        raise ValueError(f"Unsupported relay strategy: {strategy!r}")
    if locator is not None and int(locator) < 1:
        raise ValueError("locator must be >= 1")
    raw_text = str(raw_reply or "")
    if not raw_text.strip():
        raise ValueError("raw_reply is required")

    explicit_mid = str(material_id or "").strip()
    if (
        explicit_mid
        and allowed_material_ids is not None
        and explicit_mid not in allowed_material_ids
    ):
        raise PermissionError("This reading material is not assigned to this learning account.")

    entry_row: dict[str, Any] | None = None
    if entry_id is not None:
        entry_row = load_notebook_entry_for_relay(conn, int(entry_id))
        entry_mid = str(entry_row.get("resolved_material_id") or "").strip()
        if entry_mid and allowed_material_ids is not None and entry_mid not in allowed_material_ids:
            raise PermissionError("This reading material is not assigned to this learning account.")
    else:
        entry_mid = ""

    eff_kc_id = str(kc_id or "").strip() or (
        str(entry_row.get("knowledge_point_id") or "").strip() if entry_row else ""
    )
    eff_material_id = explicit_mid or entry_mid
    eff_locator = (
        int(locator)
        if locator is not None
        else (
            int(entry_row["locator"])
            if entry_row and entry_row.get("locator") is not None
            else None
        )
    )

    relay_id = f"wrel_{uuid.uuid4().hex[:16]}"
    clean_digest = str(prompt_digest or "").strip()
    now = time.time()

    # 1. Prompt injection & dangerous URL scan first (before any writes).
    san = scan_wiki_prompt_injection(raw_text, workspace_id=ws)
    dropped_urls: list[str] = list(san.dropped_urls)

    if san.injection_detected:
        blocked_reason = ",".join(san.matched_rules)
        parsed_meta_json = json.dumps(
            {
                "blocked": True,
                "matched_rules": list(san.matched_rules),
                "dropped_urls": dropped_urls,
            },
            ensure_ascii=False,
        )
        conn.execute(
            """INSERT INTO web_ai_relay_imports (
                   relay_id, user_id, workspace_id, entry_id, kc_id, material_id, locator,
                   strategy, prompt_digest, raw_reply, parsed_json, injection_blocked,
                   blocked_reason, wiki_ingest_id, staged_card_ids_json, applied_to_mistake,
                   created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, '', '[]', 0, ?)""",
            (
                relay_id,
                uid,
                ws,
                int(entry_id) if entry_id is not None else None,
                eff_kc_id,
                eff_material_id,
                eff_locator,
                clean_strategy,
                clean_digest,
                raw_text,
                parsed_meta_json,
                blocked_reason,
                now,
            ),
        )
        return {
            "relay_id": relay_id,
            "injection_blocked": True,
            "blocked_reason": blocked_reason,
            "dropped_urls": dropped_urls,
            "parse_mode": "plain_text",
            "summary_markdown": "",
            "parsed_cards_count": 0,
            "wiki_ingest_id": "",
            "target_page_key": "",
            "applied_to_mistake": False,
            "staged_card_ids": [],
            "paper_guard_applied": False,
            "mutates_verified_mastered": False,
            "mutates_fsrs": False,
        }

    raw_stripped = strip_control_chars_preserving_newlines(raw_text)
    if not san.clean_text.strip() and not raw_stripped.strip():
        raise ValueError("raw_reply contains no usable content after sanitization")

    # 2. 3-tier parsing + per-field link sanitization (try JSON before markdown link regex spans array brackets).
    parse_mode, summary_markdown, parsed_cards = _parse_clean_reply(
        san.clean_text,
        raw_stripped_text=raw_stripped,
        material_id=eff_material_id,
        locator=eff_locator,
        workspace_id=ws,
        dropped_urls=dropped_urls,
    )

    # Ensure Card Inbox schema exists before transactional writes if staging is requested.
    paper_guard_applied = False
    staged_card_ids: list[str] = []
    if stage_flashcard:
        ensure_closed_loop_tables(conn)
        decision = enforce_paper_fsrs_guard(
            eff_material_id,
            explicit_opt_in=True,
            source="web_ai_relay",
        )
        paper_guard_applied = decision.material_kind == "paper"
        if decision.allowed and parsed_cards:
            card_source_kind = "paper" if paper_guard_applied else "web_ai_relay"
            staged_card_ids = _stage_relay_cards_to_inbox(
                conn,
                cards=parsed_cards,
                material_id=eff_material_id,
                locator=eff_locator,
                kc_id=eff_kc_id,
                summary_excerpt=summary_markdown or san.clean_text,
                source_kind=card_source_kind,
                now=now,
            )

    wiki_ingest_id = ""
    target_page_key = ""
    if apply_to_wiki:
        ingest_body = summary_markdown or san.clean_text.strip()
        ingest_res = ingest_external_clip(
            conn,
            {
                "source_kind": "web_ai_relay",
                "idempotency_key": f"relay:{relay_id}",
                "target_kc_id": eff_kc_id,
                "material_id": eff_material_id,
                "page_1based": eff_locator,
                "title": f"Web-AI Relay ({clean_strategy})",
                "excerpt_markdown": ingest_body,
                "metadata": {
                    "relay_id": relay_id,
                    "strategy": clean_strategy,
                    "parse_mode": parse_mode,
                    "prompt_digest": clean_digest,
                },
            },
            user_id=uid,
            workspace_id=ws,
            wiki_root=wiki_root,
        )
        wiki_ingest_id = str(ingest_res.get("ingest_id") or "")
        target_page_key = str(ingest_res.get("target_page_key") or "")
        if target_page_key:
            compile_page_deterministic(
                conn,
                target_page_key,
                user_id=uid,
                workspace_id=ws,
                wiki_root=wiki_root,
                trigger_kind="external_ingest",
                allowed_material_ids=allowed_material_ids,
            )

    applied_to_mistake = False
    if apply_to_mistake and entry_row is not None and entry_id is not None:
        existing_expl = str(entry_row.get("explanation") or "")
        relay_body = (summary_markdown or san.clean_text).strip()
        relay_block = f"[外部 AI 接力解析]\n{relay_body}"
        new_expl = (
            f"{existing_expl.rstrip()}\n\n{relay_block}" if existing_expl.strip() else relay_block
        )
        conn.execute(
            "UPDATE notebook_entries SET explanation = ?, updated_at = ? WHERE id = ?",
            (new_expl, now, int(entry_id)),
        )
        applied_to_mistake = True

    parsed_payload_json = json.dumps(
        {
            "parse_mode": parse_mode,
            "summary_markdown": summary_markdown,
            "cards": parsed_cards,
            "dropped_urls": dropped_urls,
        },
        ensure_ascii=False,
    )
    conn.execute(
        """INSERT INTO web_ai_relay_imports (
               relay_id, user_id, workspace_id, entry_id, kc_id, material_id, locator,
               strategy, prompt_digest, raw_reply, parsed_json, injection_blocked,
               blocked_reason, wiki_ingest_id, staged_card_ids_json, applied_to_mistake,
               created_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', ?, ?, ?, ?)""",
        (
            relay_id,
            uid,
            ws,
            int(entry_id) if entry_id is not None else None,
            eff_kc_id,
            eff_material_id,
            eff_locator,
            clean_strategy,
            clean_digest,
            raw_text,
            parsed_payload_json,
            wiki_ingest_id,
            json.dumps(staged_card_ids, ensure_ascii=False),
            1 if applied_to_mistake else 0,
            now,
        ),
    )

    return {
        "relay_id": relay_id,
        "injection_blocked": False,
        "blocked_reason": "",
        "dropped_urls": dropped_urls,
        "parse_mode": parse_mode,
        "summary_markdown": summary_markdown,
        "parsed_cards_count": len(parsed_cards),
        "wiki_ingest_id": wiki_ingest_id,
        "target_page_key": target_page_key,
        "applied_to_mistake": applied_to_mistake,
        "staged_card_ids": staged_card_ids,
        "paper_guard_applied": paper_guard_applied,
        "mutates_verified_mastered": False,
        "mutates_fsrs": False,
    }


__all__ = [
    "MAX_STAGED_CARDS_PER_IMPORT",
    "SUGGESTED_WEB_AI_PROVIDERS",
    "VALID_RELAY_STRATEGIES",
    "WEB_AI_RELAY_SCHEMA_FEATURE",
    "WEB_AI_RELAY_SCHEMA_VERSION",
    "build_web_ai_relay_prompt",
    "ensure_web_ai_relay_schema",
    "import_web_ai_relay_reply",
    "load_notebook_entry_for_relay",
]
