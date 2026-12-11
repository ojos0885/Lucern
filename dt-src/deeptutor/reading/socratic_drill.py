"""SocraticDrill 3-question sequential open-recall FSM & track-split blindspot router (M2-02)."""

from __future__ import annotations

import asyncio
from contextlib import closing
import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal
import uuid

from deeptutor.reading.models import MaterialNotFound, ReadingError
from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard, resolve_material_kind
from deeptutor.reading.socratic_drill_models import (
    SOCRATIC_DRILLS_TABLE_SQL,
    DrillAnswerResponse,
    DrillOptInMemoryResponse,
    DrillRouteDest,
    DrillTrack,
    DrillVerdict,
    SocraticDrillItemServer,
    SocraticDrillPublicView,
    SocraticDrillSessionServer,
    project_drill_public_view,
)
from deeptutor.reading.store import ReadingStore
from deeptutor.services.practice.card_inbox import DAILY_SOFT_CAP
from deeptutor.services.practice.card_quality import audit_card_candidate
from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables
from deeptutor.services.practice.scheduler import DAY
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import get_sqlite_session_store
from deeptutor.services.storage.sqlite_conn import connect_sqlite
from deeptutor.utils.json_parser import parse_json_response

logger = logging.getLogger(__name__)

_SKIP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*(?:skip|pass|idk|i\s+don'?t\s+know|don'?t\s+know|no\s+idea)\b", re.I),
    re.compile(r"\bskip\s+this\s+question\b", re.I),
    re.compile(r"^\s*(?:不知道|不会|跳过|完全没思路|没思路|略过|记不清了)[。！!\s]*$"),
)

_VALID_VERDICTS: set[str] = {"solid", "partial", "misconception", "slip", "unclear"}


def _is_explicit_skip(answer_text: str) -> bool:
    text = (answer_text or "").strip()
    if not text:
        return True
    return any(pat.search(text) for pat in _SKIP_PATTERNS)


def _extract_json_dict(raw: str) -> dict[str, Any] | None:
    parsed = parse_json_response(str(raw or ""), fallback=None)
    return parsed if isinstance(parsed, dict) else None


def _resolve_drill_tier() -> tuple[str, bool, bool]:
    """Return ``(tier, is_reasoning, supports_hybrid_thinking_toggle)`` safely."""
    try:
        from deeptutor.services.llm.config import get_llm_config
        from deeptutor.services.llm.model_tier import resolve_model_tier

        cfg = get_llm_config()
        profile = resolve_model_tier(
            str(getattr(cfg, "binding", "") or "openai"),
            str(getattr(cfg, "model", "") or ""),
            base_url=getattr(cfg, "base_url", None),
        )
        return (
            str(profile.tier),
            bool(profile.is_reasoning),
            bool(getattr(profile, "supports_hybrid_thinking_toggle", False)),
        )
    except Exception:
        return "frontier", False, False


def _tokenize(text: str) -> set[str]:
    cleaned = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", " ", (text or "").casefold())
    tokens: set[str] = set()
    for part in cleaned.split():
        if re.match(r"^[\u4e00-\u9fff]+$", part):
            if len(part) <= 2:
                tokens.add(part)
            else:
                for idx in range(len(part) - 1):
                    tokens.add(part[idx : idx + 2])
        elif len(part) >= 1:
            tokens.add(part)
    return tokens


def _concept_overlap(answer: str, expected_key_points: list[str], evidence_quote: str) -> float:
    ref_tokens = _tokenize(" ".join(expected_key_points) + " " + evidence_quote)
    ans_tokens = _tokenize(answer)
    if not ref_tokens or not ans_tokens:
        return 0.0
    return len(ref_tokens & ans_tokens) / max(1, min(len(ref_tokens), 8))


def _split_sentences(text: str) -> list[str]:
    parts = [
        re.sub(r"\s+", " ", seg).strip()
        for seg in re.split(r"(?<=[。！？.!?\n])\s+", text or "")
        if len(seg.strip()) >= 12
    ]
    return parts


def _ensure_drill_table(conn: sqlite3.Connection) -> None:
    conn.executescript(SOCRATIC_DRILLS_TABLE_SQL)


class SocraticDrillService:
    """Service managing SocraticDrill FSM persistence, grading, and track-split routing."""

    def __init__(
        self,
        *,
        reading_store: ReadingStore | None = None,
        db_path: Path | None = None,
        workbench_cache: Any = None,
    ) -> None:
        self._reading_store = reading_store
        self._db_path_override = Path(db_path) if db_path is not None else None
        self._workbench_cache = workbench_cache

    def _store(self) -> ReadingStore:
        return self._reading_store or ReadingStore()

    def _db_path(self) -> Path:
        if self._db_path_override is not None:
            return self._db_path_override
        return Path(get_sqlite_session_store().db_path)

    def _wb_cache(self) -> Any:
        return self._workbench_cache

    def _connect(self) -> sqlite3.Connection:
        db = self._db_path()
        db.parent.mkdir(parents=True, exist_ok=True)
        conn = connect_sqlite(db, timeout=15.0, row_factory=sqlite3.Row)
        _ensure_drill_table(conn)
        return conn

    def _save_session(self, session: SocraticDrillSessionServer) -> None:
        payload = session.model_dump_json()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO reading_socratic_drills (
                    drill_id, material_id, material_revision, track,
                    page_from, page_to, status, current_index,
                    session_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(drill_id) DO UPDATE SET
                    status = excluded.status,
                    current_index = excluded.current_index,
                    session_json = excluded.session_json,
                    updated_at = excluded.updated_at
                """,
                (
                    session.drill_id,
                    session.material_id,
                    session.material_revision,
                    session.track,
                    session.page_from,
                    session.page_to,
                    session.status,
                    session.current_index,
                    payload,
                    session.created_at,
                    session.updated_at,
                ),
            )

    def _load_session(self, drill_id: str) -> SocraticDrillSessionServer:
        did = str(drill_id or "").strip()
        if not did:
            raise MaterialNotFound("Drill not found.")
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT session_json FROM reading_socratic_drills WHERE drill_id = ?",
                (did,),
            ).fetchone()
        if row is None:
            raise MaterialNotFound(f"Socratic drill not found: {did}")
        return SocraticDrillSessionServer.model_validate_json(str(row["session_json"]))

    def get_drill_material_id(self, drill_id: str) -> str:
        return self._load_session(drill_id).material_id

    def get_drill(self, drill_id: str) -> SocraticDrillPublicView:
        session = self._load_session(drill_id)
        return project_drill_public_view(session)

    async def _call_llm_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1000,
        schema: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        tier, is_reasoning, _hybrid = _resolve_drill_tier()
        eff_timeout = (
            (60.0 if is_reasoning else 45.0)
            if tier == "local_7b_14b"
            else (35.0 if tier == "mid" else 25.0)
        )
        try:
            import deeptutor.services.llm as llm_mod
            from deeptutor.services.llm.factory import complete as _factory_complete

            complete_fn = llm_mod.complete
            if complete_fn is _factory_complete:
                try:
                    from deeptutor.services.llm.config import get_llm_config
                    from deeptutor.services.llm.structured_output import generate_structured_json

                    cfg = get_llm_config()
                    res = await generate_structured_json(
                        user_prompt,
                        schema=schema or {"type": "object"},
                        binding=str(getattr(cfg, "binding", None) or "openai"),
                        model=str(getattr(cfg, "model", None) or "") or None,
                        base_url=getattr(cfg, "base_url", None),
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        timeout=eff_timeout,
                        temperature=0.25,
                        purpose="socratic_drill",
                        max_repairs=1,
                    )
                    parsed = getattr(res, "data", None)
                    if isinstance(parsed, dict):
                        return parsed
                    raw_text = str(getattr(res, "raw_text", "") or "")
                    return _extract_json_dict(raw_text) if raw_text else None
                except ImportError:
                    pass

            raw = await asyncio.wait_for(
                complete_fn(
                    user_prompt,
                    system_prompt=system_prompt,
                    temperature=0.25,
                    max_tokens=max_tokens,
                ),
                timeout=eff_timeout,
            )
            return _extract_json_dict(str(raw or ""))
        except Exception as exc:  # noqa: BLE001
            logger.debug("SocraticDrill LLM call fell back offline: %s", type(exc).__name__)
            return None

    def _generate_items_offline(
        self,
        *,
        title: str,
        track: DrillTrack,
        pages: list[tuple[int, str]],
        language: Literal["zh", "en"],
    ) -> list[SocraticDrillItemServer]:
        zh = language == "zh"
        sentences: list[tuple[int, str]] = []
        for loc, text in pages:
            for sent in _split_sentences(text):
                sentences.append((loc, sent))
        if not sentences:
            first_loc = pages[0][0]
            fallback_text = (pages[0][1] or title).strip() or title
            sentences = [(first_loc, fallback_text[:240])]

        items: list[SocraticDrillItemServer] = []
        templates_paper_zh = [
            "不看原文，请用自己的话说明本段核心机制或方法是如何解决关键瓶颈的？",
            "该方法成立依赖哪些关键前提或假设？在什么实验场景下可能失效？",
            "如果要对本节实验或论证提出一条最强的审稿质疑，你会聚焦哪个环节？",
        ]
        templates_paper_en = [
            "Without looking at the text, explain the core mechanism and why it resolves the bottleneck.",
            "What key assumptions or boundary conditions does this method depend on?",
            "Which experimental or theoretical link is most vulnerable to a reviewer critique?",
        ]
        templates_book_zh = [
            "不看原文，请用自己的话复述该核心概念的定义与成立机制。",
            "该结论或公式成立的关键边界条件是什么？忽略它会造成什么错误？",
            "请结合本节内容，解释不同变量或条件变化时结果会如何改变。",
        ]
        templates_book_en = [
            "Without looking at the text, explain this core concept and its underlying mechanism in your own words.",
            "What boundary condition or assumption is required for this definition or theorem to hold?",
            "How does the outcome change when the key parameter or condition varies?",
        ]
        prompts = (
            (templates_paper_zh if track == "paper" else templates_book_zh)
            if zh
            else (templates_paper_en if track == "paper" else templates_book_en)
        )
        for idx in range(3):
            loc, quote = sentences[idx % len(sentences)]
            clean_quote = quote[:320].strip() or title
            items.append(
                SocraticDrillItemServer(
                    item_id=f"item_{idx}_{uuid.uuid4().hex[:8]}",
                    index=idx,
                    question=f"[p.{loc}] {prompts[idx]}"[:600],
                    locator=loc,
                    expected_key_points=[clean_quote[:160]],
                    evidence_quote=clean_quote,
                    common_misconception=(
                        "仅停留在表面术语复述，忽略关键前提与因果链。"
                        if zh
                        else "Restating surface terms without stating the mechanism or boundary condition."
                    ),
                )
            )
        return items

    async def _generate_items(
        self,
        *,
        title: str,
        track: DrillTrack,
        pages: list[tuple[int, str]],
        page_from: int,
        page_to: int,
        language: Literal["zh", "en"],
    ) -> list[SocraticDrillItemServer]:
        zh = language == "zh"
        track_focus = (
            "Focus on 5-C method intuition, key assumptions, experimental limitations, and critique."
            if track == "paper"
            else "Focus on core definitions, derivations, boundary conditions, and common misconceptions."
        )
        sys_prompt = (
            "You are a Socratic learning assessor. Generate exactly 3 open-ended questions (no multiple-choice options) "
            "grounded strictly in the provided excerpt. Return ONLY valid JSON with key 'items', where each item has: "
            "question, locator (integer page), expected_key_points (list of 1-4 concise strings), evidence_quote (verbatim quote), "
            "and common_misconception. "
            f"{track_focus} Respond in {'Chinese (zh)' if zh else 'English (en)'}."
        )
        tier, is_reasoning, supports_hybrid = _resolve_drill_tier()
        excerpt_limit = 2800 if tier == "local_7b_14b" else (4500 if tier == "mid" else 7000)
        gen_max_tokens = (
            (2048 if (is_reasoning and not supports_hybrid) else 1024)
            if tier == "local_7b_14b"
            else (1200 if tier == "mid" else 1600)
        )
        excerpt = "\n\n".join(f"[Page {loc}]\n{txt[:2000]}" for loc, txt in pages)[:excerpt_limit]
        user_prompt = (
            f"Material: {title}\nTrack: {track}\nPages: {page_from}-{page_to}\n\n"
            f"Source Excerpt:\n{excerpt}\n\n"
            "Generate 3 open questions with expected_key_points, evidence_quote, and common_misconception."
        )
        gen_schema: dict[str, Any] = {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "question": {"type": "string"},
                            "locator": {"type": "integer"},
                            "expected_key_points": {"type": "array", "items": {"type": "string"}},
                            "evidence_quote": {"type": "string"},
                            "common_misconception": {"type": "string"},
                        },
                        "required": ["question", "locator", "expected_key_points"],
                    },
                }
            },
            "required": ["items"],
        }
        raw = await self._call_llm_json(
            system_prompt=sys_prompt,
            user_prompt=user_prompt,
            max_tokens=gen_max_tokens,
            schema=gen_schema,
        )
        offline_items = self._generate_items_offline(
            title=title,
            track=track,
            pages=pages,
            language=language,
        )
        if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
            return offline_items

        parsed: list[SocraticDrillItemServer] = []
        for idx, entry in enumerate(raw["items"][:3]):
            if not isinstance(entry, dict):
                continue
            fallback = offline_items[idx % len(offline_items)]
            question = str(entry.get("question") or "").strip()[:600] or fallback.question
            try:
                loc = int(entry.get("locator") or fallback.locator)
            except (TypeError, ValueError):
                loc = fallback.locator
            loc = max(page_from, min(page_to, loc))
            raw_kps = entry.get("expected_key_points")
            if isinstance(raw_kps, list):
                kps = [str(k).strip()[:200] for k in raw_kps if str(k).strip()][:4]
            else:
                kps = []
            if not kps:
                kps = fallback.expected_key_points
            quote = str(entry.get("evidence_quote") or "").strip()[:600] or fallback.evidence_quote
            misconception = str(entry.get("common_misconception") or "").strip()[:300]
            parsed.append(
                SocraticDrillItemServer(
                    item_id=f"item_{len(parsed)}_{uuid.uuid4().hex[:8]}",
                    index=len(parsed),
                    question=question,
                    locator=loc,
                    expected_key_points=kps,
                    evidence_quote=quote,
                    common_misconception=misconception,
                )
            )
        while len(parsed) < 3:
            extra = offline_items[len(parsed) % len(offline_items)]
            parsed.append(
                extra.model_copy(
                    update={
                        "item_id": f"item_{len(parsed)}_{uuid.uuid4().hex[:8]}",
                        "index": len(parsed),
                    }
                )
            )
        return parsed[:3]

    async def start_drill(
        self,
        material_id: str,
        *,
        page_from: int,
        page_to: int,
        language: Literal["zh", "en"] = "zh",
        session_id: str = "",
    ) -> SocraticDrillPublicView:
        store = self._store()
        if not store.exists(material_id):
            raise MaterialNotFound(f"Material not found: {material_id}")
        manifest = store.manifest(material_id)
        if manifest.unit_count <= 0:
            raise ReadingError("Material has no readable pages or sections yet.")
        if page_from < 1 or page_from > page_to or page_to > manifest.unit_count:
            raise ReadingError(
                f"Page range {page_from}-{page_to} is outside 1..{manifest.unit_count}."
            )

        kind = resolve_material_kind(material_id, reading_store=store)
        track: DrillTrack = "paper" if kind == "paper" else "textbook"
        pages = [
            (loc, str(store.unit_text(material_id, loc) or ""))
            for loc in range(page_from, min(page_to, page_from + 7) + 1)
        ]
        items = await self._generate_items(
            title=str(manifest.title or material_id),
            track=track,
            pages=pages,
            page_from=page_from,
            page_to=page_to,
            language=language,
        )
        now = time.time()
        session = SocraticDrillSessionServer(
            drill_id=f"drill_{uuid.uuid4().hex[:14]}",
            material_id=material_id,
            material_revision=max(1, int(manifest.revision or 1)),
            track=track,
            page_from=page_from,
            page_to=page_to,
            language=language,
            session_id=str(session_id or "").strip(),
            status="active",
            current_index=0,
            items=items,
            created_at=now,
            updated_at=now,
        )
        self._save_session(session)
        return project_drill_public_view(session)

    def _grade_answer_offline(
        self,
        session: SocraticDrillSessionServer,
        item: SocraticDrillItemServer,
        answer_text: str,
    ) -> dict[str, Any]:
        zh = session.language == "zh"
        overlap = _concept_overlap(answer_text, item.expected_key_points, item.evidence_quote)
        is_second_round = item.followup_count >= item.max_followups
        if is_second_round:
            if overlap >= 0.25 or len(answer_text.strip()) >= 28:
                return {
                    "verdict": "slip",
                    "what_is_solid": (
                        "追问后已能自行修正并覆盖核心机制。"
                        if zh
                        else "Self-corrected on follow-up without needing choices."
                    ),
                    "misalignment": "",
                    "missing_link": "",
                    "needs_followup": False,
                    "followup_prompt": "",
                    "blindspot_summary": "",
                }
            return {
                "verdict": "misconception",
                "what_is_solid": "",
                "misalignment": (
                    item.common_misconception or "追问后仍未命中关键机制与前提条件。"
                    if zh
                    else item.common_misconception or "Core mechanism and boundary remain missing after follow-up."
                ),
                "missing_link": "; ".join(item.expected_key_points),
                "needs_followup": False,
                "followup_prompt": "",
                "blindspot_summary": (
                    f"盲区定位（p.{item.locator}）：{'; '.join(item.expected_key_points)}"
                    if zh
                    else f"Blindspot (p.{item.locator}): {'; '.join(item.expected_key_points)}"
                )[:400],
            }

        if overlap >= 0.45:
            return {
                "verdict": "solid",
                "what_is_solid": (
                    "准确抓住了核心机制与关键依据。"
                    if zh
                    else "Accurately captures the core mechanism and source condition."
                ),
                "misalignment": "",
                "missing_link": "",
                "needs_followup": False,
                "followup_prompt": "",
                "blindspot_summary": "",
            }
        if overlap >= 0.15:
            return {
                "verdict": "partial",
                "what_is_solid": (
                    "提到了部分关键词，方向基本正确。"
                    if zh
                    else "Mentions relevant terms on the right track."
                ),
                "misalignment": "",
                "missing_link": "; ".join(item.expected_key_points),
                "needs_followup": True,
                "followup_prompt": (
                    f"再追问一步：请明确说明其中的关键条件（围绕 {item.expected_key_points[0][:40]}）？"
                    if zh
                    else f"One follow-up: state the exact condition or link behind {item.expected_key_points[0][:60]}."
                ),
                "blindspot_summary": "",
            }
        return {
            "verdict": "misconception",
            "what_is_solid": "",
            "misalignment": (
                item.common_misconception or "回答偏离了核心机制。"
                if zh
                else item.common_misconception or "Response misses the core mechanism."
            ),
            "missing_link": "; ".join(item.expected_key_points),
            "needs_followup": False,
            "followup_prompt": "",
            "blindspot_summary": (
                f"需要补齐：{'; '.join(item.expected_key_points)}"
                if zh
                else f"Review key link: {'; '.join(item.expected_key_points)}"
            )[:400],
        }

    async def _grade_answer(
        self,
        session: SocraticDrillSessionServer,
        item: SocraticDrillItemServer,
        answer_text: str,
        input_mode: str,
    ) -> dict[str, Any]:
        zh = session.language == "zh"
        if _is_explicit_skip(answer_text):
            return {
                "verdict": "misconception",
                "what_is_solid": "",
                "misalignment": (
                    "学习者主动跳过本题，存在待补齐概念盲区。"
                    if zh
                    else "Explicit skip or unknown response; recorded as a blindspot to review."
                ),
                "missing_link": "; ".join(item.expected_key_points),
                "needs_followup": False,
                "followup_prompt": "",
                "blindspot_summary": "; ".join(item.expected_key_points)[:400],
            }

        sys_prompt = (
            "You grade one open-ended SocraticDrill answer against the hidden rubric. "
            "Output ONLY valid JSON with keys: verdict ('solid'|'partial'|'misconception'|'slip'|'unclear'), "
            "what_is_solid, misalignment, missing_link, needs_followup (bool), followup_prompt, blindspot_summary. "
            "If followup_count >= max_followups, set needs_followup=false and resolve as 'solid', 'slip', or 'misconception'. "
            f"Respond in {'Chinese (zh)' if zh else 'English (en)'}."
        )
        user_prompt = (
            f"Track: {session.track}\n"
            f"Question (p.{item.locator}): {item.question}\n"
            f"Expected Key Points: {json.dumps(item.expected_key_points, ensure_ascii=False)}\n"
            f"Evidence Quote: {item.evidence_quote}\n"
            f"Common Misconception: {item.common_misconception}\n"
            f"followup_count: {item.followup_count}, max_followups: {item.max_followups}\n"
            f"Input Mode: {input_mode}\n"
            f"Previous Attempts: {json.dumps(item.attempts, ensure_ascii=False)}\n"
            f"Learner Answer: {answer_text}\n"
        )
        tier, is_reasoning, supports_hybrid = _resolve_drill_tier()
        grade_max_tokens = (
            (2048 if (is_reasoning and not supports_hybrid) else 1024)
            if tier == "local_7b_14b"
            else (700 if tier == "mid" else 800)
        )
        grade_schema: dict[str, Any] = {
            "type": "object",
            "properties": {
                "verdict": {
                    "type": "string",
                    "enum": ["solid", "partial", "misconception", "slip", "unclear"],
                },
                "what_is_solid": {"type": "string"},
                "misalignment": {"type": "string"},
                "missing_link": {"type": "string"},
                "needs_followup": {"type": "boolean"},
                "followup_prompt": {"type": "string"},
                "blindspot_summary": {"type": "string"},
            },
            "required": (
                ["verdict", "what_is_solid", "missing_link"]
                if tier == "local_7b_14b"
                else ["verdict", "what_is_solid", "misalignment", "missing_link", "needs_followup"]
            ),
        }
        raw = await self._call_llm_json(
            system_prompt=sys_prompt,
            user_prompt=user_prompt,
            max_tokens=grade_max_tokens,
            schema=grade_schema,
        )
        if not isinstance(raw, dict):
            return self._grade_answer_offline(session, item, answer_text)

        raw_verdict = str(raw.get("verdict") or "").strip().lower()
        verdict: DrillVerdict = raw_verdict if raw_verdict in _VALID_VERDICTS else "partial"  # type: ignore[assignment]
        return {
            "verdict": verdict,
            "what_is_solid": str(raw.get("what_is_solid") or "").strip(),
            "misalignment": str(raw.get("misalignment") or "").strip(),
            "missing_link": str(raw.get("missing_link") or "").strip(),
            "needs_followup": bool(raw.get("needs_followup", False)),
            "followup_prompt": str(raw.get("followup_prompt") or "").strip(),
            "blindspot_summary": str(raw.get("blindspot_summary") or "").strip()[:400],
        }

    def _build_atomic_card_payload(
        self,
        session: SocraticDrillSessionServer,
        item: SocraticDrillItemServer,
    ) -> tuple[str, str, str, int]:
        zh = session.language == "zh"
        answer = (
            item.expected_key_points[0]
            if item.expected_key_points
            else item.blindspot_summary or item.evidence_quote
        ).strip()[:120]
        question = item.question.strip()
        audit = audit_card_candidate(
            question=question,
            correct_answer=answer,
            source_excerpt=item.evidence_quote,
        )
        if not audit["passed"] or int(audit["score"]) < 80:
            if "answer_leaked_in_stem" in audit["issues"]:
                question = (
                    f"【错因核验 · p.{item.locator}】请用自己的话阐述本页核心结论与约束条件。"
                    if zh
                    else f"[Concept Check · p.{item.locator}] State the core rule and boundary condition from this passage."
                )
                audit = audit_card_candidate(
                    question=question,
                    correct_answer=answer,
                    source_excerpt=item.evidence_quote,
                )
        score = max(80, int(audit.get("score") or 80)) if audit.get("passed") else int(audit.get("score") or 70)
        explanation = (item.blindspot_summary or item.evidence_quote).strip()[:1500]
        return question[:1200], answer[:400], explanation, score

    def _route_textbook_misconception(
        self,
        session: SocraticDrillSessionServer,
        item: SocraticDrillItemServer,
    ) -> tuple[DrillRouteDest, str]:
        store = self._store()
        manifest = store.manifest(session.material_id)
        material_title = str(manifest.title or session.material_id)
        question, correct_answer, explanation, quality_score = self._build_atomic_card_payload(
            session, item
        )
        now = time.time()
        day_start = now - DAY
        draft_id = f"drill_{uuid.uuid4().hex[:14]}"
        fp_raw = f"drill|{session.material_id}|{item.locator}|{question.casefold()}"
        fp = hashlib.sha256(fp_raw.encode("utf-8")).hexdigest()[:24]
        target_sess = session.session_id or "socratic_drill_auto"
        qid = item.item_id
        origin_ref = f"socratic_drill:{session.drill_id}"

        db_path = self._db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row)) as conn, conn:
            initialize_practice(conn)
            ensure_closed_loop_tables(conn)

            accepted_today = int(
                conn.execute(
                    "SELECT COUNT(*) FROM practice_staged_cards "
                    "WHERE status IN ('accepted', 'auto_enqueued') "
                    "AND COALESCE(decided_at, created_at) >= ?",
                    (day_start,),
                ).fetchone()[0]
                or 0
            )
            can_auto_enqueue = quality_score >= 80 and accepted_today < DAILY_SOFT_CAP
            committed_entry_id: int | None = None
            status_val = "pending"
            decided_at_val: float | None = None

            if can_auto_enqueue:
                sess_row = conn.execute(
                    "SELECT deleted_at FROM sessions WHERE id = ?",
                    (target_sess,),
                ).fetchone()
                if sess_row is not None and sess_row[0] is not None:
                    target_sess = "socratic_drill_auto"
                    sess_row = conn.execute(
                        "SELECT deleted_at FROM sessions WHERE id = ?",
                        (target_sess,),
                    ).fetchone()
                if sess_row is None:
                    conn.execute(
                        "INSERT OR IGNORE INTO sessions(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                        (target_sess, (material_title or "SocraticDrill Review")[:100], now, now),
                    )
                conn.execute(
                    """
                    INSERT INTO notebook_entries (
                        session_id, origin_type, origin_ref, turn_id, question_id,
                        question, question_type, options_json, correct_answer, explanation,
                        difficulty, user_answer, source, material_id, material_title,
                        section_id, section_title, score_trend, assessment_type, result,
                        mastery_path_id, knowledge_point_id, attempt_count, hints_used,
                        is_correct, resolved, bookmarked, followup_session_id,
                        suppress_fsrs, created_at, updated_at
                    ) VALUES (?, 'document_analysis', ?, '', ?, ?, 'short_answer', '{}', ?, ?,
                              'medium', '', 'immersive_reading', ?, ?, ?, ?, 'new', 'review', 'incorrect',
                              '', '', 1, 0, 0, 0, 0, '', 0, ?, ?)
                    ON CONFLICT(origin_type, origin_ref, turn_id, question_id) DO UPDATE SET
                        question = excluded.question,
                        correct_answer = excluded.correct_answer,
                        explanation = excluded.explanation,
                        is_correct = 0,
                        result = 'incorrect',
                        suppress_fsrs = 0,
                        updated_at = excluded.updated_at
                    """,
                    (
                        target_sess,
                        origin_ref,
                        qid,
                        question,
                        correct_answer,
                        explanation,
                        session.material_id,
                        material_title,
                        str(item.locator),
                        f"p.{item.locator}",
                        now,
                        now,
                    ),
                )
                erow = conn.execute(
                    "SELECT id FROM notebook_entries "
                    "WHERE origin_type = 'document_analysis' AND origin_ref = ? AND turn_id = '' AND question_id = ?",
                    (origin_ref, qid),
                ).fetchone()
                if erow is not None:
                    committed_entry_id = int(erow["id"])
                    conn.execute(
                        """INSERT OR IGNORE INTO practice_review_state(
                            entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                            ease, streak, lapses, review_count, last_review_at, version
                        ) VALUES (?, 1, ?, ?, 1.0, 2.5, 0, 0, 0, NULL, 1)""",
                        (committed_entry_id, now, now + DAY),
                    )
                    status_val = "auto_enqueued"
                    decided_at_val = now

            conn.execute(
                """INSERT INTO practice_staged_cards(
                    draft_id, session_id, turn_id, material_id, material_title, locator,
                    knowledge_point_id, question, question_type, correct_answer,
                    explanation, source_excerpt, status, committed_entry_id, created_at, decided_at,
                    source_kind, quality_score, quality_issues_json, occlusion_json, fingerprint
                ) VALUES (?, ?, '', ?, ?, ?, '', ?, 'short_answer', ?, ?, ?, ?, ?, ?, ?, 'reading', ?, '[]', '', ?)""",
                (
                    draft_id,
                    target_sess,
                    session.material_id,
                    material_title[:240],
                    int(item.locator),
                    question,
                    correct_answer,
                    explanation,
                    item.evidence_quote[:1500],
                    status_val,
                    committed_entry_id,
                    now,
                    decided_at_val,
                    quality_score,
                    fp,
                ),
            )
        return "fsrs_staged", draft_id

    def _route_paper_misconception(
        self,
        session: SocraticDrillSessionServer,
        item: SocraticDrillItemServer,
    ) -> tuple[DrillRouteDest, str]:
        cache = self._wb_cache()
        if cache is not None and hasattr(cache, "append_drill_reflection"):
            cache.append_drill_reflection(
                session.material_id,
                {
                    "drill_id": session.drill_id,
                    "item_id": item.item_id,
                    "locator": item.locator,
                    "question": item.question,
                    "blindspot_summary": item.blindspot_summary,
                    "evidence_quote": item.evidence_quote,
                    "verdict": "misconception",
                    "created_at": time.time(),
                },
            )
        return "paper_note", f"paper_note:{session.drill_id}:{item.item_id}"

    async def submit_answer(
        self,
        drill_id: str,
        *,
        item_id: str,
        answer_text: str,
        input_mode: Literal["text", "voice", "math"] = "text",
    ) -> DrillAnswerResponse:
        session = self._load_session(drill_id)
        if session.status != "active":
            raise ReadingError("This SocraticDrill session is already completed.")

        target_item = next((it for it in session.items if it.item_id == item_id), None)
        if target_item is None:
            raise MaterialNotFound(f"Drill item not found: {item_id}")
        if target_item.index > session.current_index:
            raise ReadingError("This item is locked until earlier items are resolved.")
        if target_item.resolved:
            raise ReadingError("This drill item is already resolved.")

        target_item.attempts.append(
            {
                "answer_text": answer_text,
                "input_mode": input_mode,
                "attempt_no": str(len(target_item.attempts) + 1),
            }
        )
        grade = await self._grade_answer(session, target_item, answer_text, input_mode)
        verdict: DrillVerdict = grade["verdict"]
        needs_followup = bool(grade["needs_followup"]) or verdict in {"partial", "unclear"}

        # Enforce strict max_followups = 1 cap
        if target_item.followup_count >= target_item.max_followups:
            needs_followup = False
            if verdict in {"partial", "unclear"}:
                overlap = _concept_overlap(
                    answer_text, target_item.expected_key_points, target_item.evidence_quote
                )
                verdict = "slip" if (not grade["misalignment"] and overlap >= 0.25) else "misconception"

        if needs_followup:
            target_item.followup_count += 1
            followup_prompt = grade["followup_prompt"] or (
                f"追问一轮：请补充说明与「{target_item.expected_key_points[0][:40]}」相关的关键依据。"
                if session.language == "zh"
                else f"Follow-up: clarify the exact mechanism or boundary condition behind '{target_item.expected_key_points[0][:60]}'."
            )
            target_item.active_followup_prompt = followup_prompt[:600]
            session.updated_at = time.time()
            self._save_session(session)
            return DrillAnswerResponse(
                item_id=target_item.item_id,
                verdict=verdict,
                what_is_solid=grade["what_is_solid"],
                misalignment=grade["misalignment"],
                missing_link=grade["missing_link"],
                needs_followup=True,
                followup_prompt=target_item.active_followup_prompt,
                unlocked_next=False,
                routed_destination="none",
                routed_ref_id="",
                session=project_drill_public_view(session),
            )

        # Resolve current item
        target_item.resolved = True
        target_item.active_followup_prompt = ""
        target_item.final_verdict = verdict
        if verdict == "misconception":
            target_item.blindspot_summary = (
                grade["blindspot_summary"]
                or grade["misalignment"]
                or grade["missing_link"]
                or target_item.common_misconception
                or "; ".join(target_item.expected_key_points)
            )[:400]
            if session.track == "textbook":
                dest, ref_id = self._route_textbook_misconception(session, target_item)
            else:
                dest, ref_id = self._route_paper_misconception(session, target_item)
            target_item.routed_destination = dest
            target_item.routed_ref_id = ref_id
        else:
            target_item.blindspot_summary = ""
            target_item.routed_destination = "none"
            target_item.routed_ref_id = ""

        # Advance FSM index or complete
        if session.current_index + 1 < len(session.items):
            session.current_index += 1
        else:
            session.status = "completed"
        session.updated_at = time.time()
        self._save_session(session)

        return DrillAnswerResponse(
            item_id=target_item.item_id,
            verdict=verdict,
            what_is_solid=grade["what_is_solid"],
            misalignment=grade["misalignment"],
            missing_link=grade["missing_link"],
            needs_followup=False,
            followup_prompt="",
            unlocked_next=True,
            routed_destination=target_item.routed_destination,
            routed_ref_id=target_item.routed_ref_id,
            session=project_drill_public_view(session),
        )

    def opt_in_memory(
        self,
        drill_id: str,
        *,
        item_ids: list[str],
    ) -> DrillOptInMemoryResponse:
        session = self._load_session(drill_id)
        store = self._store()
        guard = enforce_paper_fsrs_guard(
            session.material_id,
            explicit_opt_in=True,
            reading_store=store,
            source="socratic_drill_opt_in",
        )
        if not guard.allowed:
            raise ReadingError("Memory opt-in was blocked by policy.")

        manifest = store.manifest(session.material_id)
        material_title = str(manifest.title or session.material_id)
        by_id = {it.item_id: it for it in session.items}
        selected: list[SocraticDrillItemServer] = []
        for iid in dict.fromkeys(item_ids):
            found = by_id.get(iid)
            if found is None:
                raise MaterialNotFound(f"Drill item not found: {iid}")
            if not found.resolved:
                raise ReadingError(f"Drill item must be resolved before memory opt-in: {iid}")
            selected.append(found)

        now = time.time()
        origin_ref = f"socratic_drill:{session.drill_id}"
        target_sess = session.session_id or None
        db_path = self._db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        entry_ids: list[int] = []

        with closing(connect_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row)) as conn, conn:
            initialize_practice(conn)
            if target_sess:
                srow = conn.execute(
                    "SELECT deleted_at FROM sessions WHERE id = ?",
                    (target_sess,),
                ).fetchone()
                if srow is None or srow[0] is not None:
                    target_sess = None
            for item in selected:
                question, correct_answer, explanation, _ = self._build_atomic_card_payload(
                    session, item
                )
                conn.execute(
                    """
                    INSERT INTO notebook_entries (
                        session_id, origin_type, origin_ref, turn_id, question_id,
                        question, question_type, options_json, correct_answer, explanation,
                        difficulty, user_answer, source, material_id, material_title,
                        section_id, section_title, score_trend, assessment_type, result,
                        mastery_path_id, knowledge_point_id, attempt_count, hints_used,
                        is_correct, resolved, bookmarked, followup_session_id,
                        suppress_fsrs, created_at, updated_at
                    ) VALUES (?, 'document_analysis', ?, '', ?, ?, 'short_answer', '{}', ?, ?,
                              'medium', '', 'immersive_reading', ?, ?, ?, ?, 'new', 'review', 'incorrect',
                              '', '', 1, 0, 0, 0, 0, '', 0, ?, ?)
                    ON CONFLICT(origin_type, origin_ref, turn_id, question_id) DO UPDATE SET
                        question = excluded.question,
                        correct_answer = excluded.correct_answer,
                        explanation = excluded.explanation,
                        is_correct = 0,
                        result = 'incorrect',
                        suppress_fsrs = 0,
                        updated_at = excluded.updated_at
                    """,
                    (
                        target_sess,
                        origin_ref,
                        item.item_id,
                        question,
                        correct_answer,
                        explanation,
                        session.material_id,
                        material_title,
                        str(item.locator),
                        f"p.{item.locator}",
                        now,
                        now,
                    ),
                )
                erow = conn.execute(
                    "SELECT id FROM notebook_entries "
                    "WHERE origin_type = 'document_analysis' AND origin_ref = ? AND turn_id = '' AND question_id = ?",
                    (origin_ref, item.item_id),
                ).fetchone()
                if erow is not None:
                    eid = int(erow["id"])
                    conn.execute(
                        """INSERT OR IGNORE INTO practice_review_state(
                            entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                            ease, streak, lapses, review_count, last_review_at, version
                        ) VALUES (?, 1, ?, ?, 1.0, 2.5, 0, 0, 0, NULL, 1)""",
                        (eid, now, now + DAY),
                    )
                    entry_ids.append(eid)
                    item.routed_destination = "fsrs_opt_in"
                    item.routed_ref_id = str(eid)

        session.updated_at = time.time()
        self._save_session(session)
        return DrillOptInMemoryResponse(committed_count=len(entry_ids), entry_ids=entry_ids)
