"""Staged card listing, decision, batch decision, and auto-enqueue undo helpers."""

from __future__ import annotations

import asyncio
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import time
from typing import Any, Literal
import uuid

from deeptutor.learning.pending import (
    call_with_supported_kwargs,
    derive_subject_id,
    is_chem_subject,
)
from deeptutor.services.practice.material_scope import assert_staged_access, staged_predicate
from deeptutor.services.storage.sqlite_conn import connect_sqlite, open_sqlite

from .diagnostics import _build_extractive_cloze_from_text
from .llm_helpers import _call_llm_json, _clean_snippet
from .pedagogy import classify_learning_intent, ensure_closed_loop_tables


def list_staged_cards(
    db_path: Path,
    *,
    status: str = "pending",
    limit: int = 20,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    if not db_path.exists():
        return {
            "items": [],
            "auto_enqueued_items": [],
            "auto_enqueued_count": 0,
            "pending_count": 0,
            "accepted_count": 0,
            "discarded_count": 0,
            "acceptance_rate_pct": None,
        }
    with open_sqlite(db_path, timeout=6) as conn:
        conn.row_factory = sqlite3.Row
        ensure_closed_loop_tables(conn)
        scope, params = staged_predicate(allowed_material_ids, connection=conn)
        rows = conn.execute(
            f"""SELECT c.* FROM practice_staged_cards c
            WHERE status = ? AND {scope}
            ORDER BY created_at DESC LIMIT ?""",
            (status, *params, max(1, min(100, int(limit)))),
        ).fetchall()
        auto_rows = conn.execute(
            f"""SELECT c.* FROM practice_staged_cards c
            WHERE status = 'auto_enqueued' AND {scope}
            ORDER BY created_at DESC LIMIT 8""",
            params,
        ).fetchall()
        counts = dict(
            conn.execute(
                f"SELECT status, COUNT(*) FROM practice_staged_cards c WHERE {scope} GROUP BY status",
                params,
            ).fetchall()
        )
    pending_n = int(counts.get("pending") or 0)
    accepted_n = int(counts.get("accepted") or 0)
    auto_n = int(counts.get("auto_enqueued") or 0)
    discarded_n = int(counts.get("discarded") or 0)
    decided_n = accepted_n + auto_n + discarded_n
    return {
        "items": [dict(r) for r in rows],
        "auto_enqueued_items": [dict(r) for r in auto_rows],
        "auto_enqueued_count": auto_n,
        "pending_count": pending_n,
        "accepted_count": accepted_n,
        "discarded_count": discarded_n,
        "acceptance_rate_pct": round(((accepted_n + auto_n) / decided_n) * 100.0, 1)
        if decided_n > 0
        else None,
    }


def undo_auto_enqueued_card(db_path: Path, draft_id: str) -> dict[str, Any]:
    """Round 68 P0.3 (Q6): 1-click remove/undo an auto-enqueued deterministic card from FSRS queue."""
    from deeptutor.services.practice.storage import initialize_practice

    now = time.time()
    with open_sqlite(db_path, timeout=6) as conn:
        conn.row_factory = sqlite3.Row
        ensure_closed_loop_tables(conn)
        initialize_practice(conn)
        conn.execute("BEGIN IMMEDIATE")
        assert_staged_access(conn, [draft_id])
        row = conn.execute(
            "SELECT draft_id, status, committed_entry_id FROM practice_staged_cards WHERE draft_id = ?",
            (draft_id,),
        ).fetchone()
        if row is None:
            raise LookupError(f"Staged card not found: {draft_id}")
        eid = row["committed_entry_id"]
        if eid is None or row["status"] not in {"auto_enqueued", "discarded"}:
            raise LookupError(f"Auto-enqueued card not found: {draft_id}")
        if row["status"] == "auto_enqueued":
            conn.execute(
                "UPDATE practice_staged_cards SET status = 'discarded', decided_at = ? WHERE draft_id = ?",
                (now, draft_id),
            )
            conn.execute(
                "UPDATE practice_review_state SET suspended = 1, version = version + 1 WHERE entry_id = ? AND suspended = 0",
                (int(eid),),
            )
    return {
        "draft_id": draft_id,
        "status": "discarded",
        "suspended_entry_id": int(eid),
    }


async def decide_staged_card(
    store: Any,
    draft_id: str,
    action: Literal["accept", "discard"],
    *,
    edited_question: str | None = None,
    edited_answer: str | None = None,
) -> dict[str, Any]:
    if action not in {"accept", "discard"}:
        raise ValueError("action must be accept or discard")
    return await store.decide_staged_card(
        draft_id,
        action,
        edited_question=edited_question,
        edited_answer=edited_answer,
    )


async def batch_decide_staged_cards(
    store: Any,
    draft_ids: list[str],
    action: Literal["accept", "discard"],
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []

    def preflight() -> None:
        with open_sqlite(store.db_path, timeout=6) as conn:
            ensure_closed_loop_tables(conn)
            assert_staged_access(conn, draft_ids[:50])

    await asyncio.to_thread(preflight)
    for did in draft_ids[:50]:
        try:
            res = await decide_staged_card(store, did, action)
            results.append(res)
        except KeyError:
            continue
    return {"action": action, "count": len(results), "results": results}


def _turn_already_staged(conn: sqlite3.Connection, turn_id: str) -> bool:
    # A duplicate of a reading card records the chat turn only in provenance.
    return bool(turn_id) and conn.execute(
        """SELECT 1 FROM practice_staged_cards WHERE turn_id=?
           UNION ALL SELECT 1 FROM practice_staged_card_sources
           WHERE source_kind='chat' AND turn_id=? LIMIT 1""",
        (turn_id, turn_id),
    ).fetchone() is not None


async def auto_draft_staged_cards_from_turn(
    db_path: Path,
    *,
    user_prompt: str,
    assistant_answer: str,
    session_id: str = "",
    turn_id: str = "",
    material_id: str = "",
    material_title: str = "",
    locator: int = 0,
    language: str = "zh",
    reference_solution: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Background post-turn atomic card drafter into `practice_staged_cards`.

    Runs strictly after `DONE` is flushed so chat stays zero-latency.
    Skips short chit-chat or pure factual lookups, deduplicates by `turn_id`,
    and falls back to grounded extractive cloze when LLM is unavailable.
    """
    u_text = (user_prompt or "").strip()
    a_text = (assistant_answer or "").strip()
    if len(a_text) < 120:
        return []
    intent = classify_learning_intent(u_text)
    if intent == "factual_lookup" and len(a_text) < 260:
        return []

    with open_sqlite(db_path, timeout=6) as conn:
        conn.row_factory = sqlite3.Row
        ensure_closed_loop_tables(conn)
        if _turn_already_staged(conn, turn_id):
            return []

    zh = language.lower().startswith("zh")
    sys_p = (
        "你是遵循「最小信息原则」的间隔重复制卡助手（借鉴 anki-llm / Orbit）。"
        "请从刚完成的教学对话中提炼 **1～2 张原子化、带明确依据的主动回忆复习卡**（每张卡只考 1 个清晰公式/前提/关键步，答案简短可验证）。\n"
        "严格只输出 JSON："
        '{"cards":[{"knowledge_point":"4到14字考点标签","question":"简短精准的回忆题干（公式用 $...$）",'
        '"correct_answer":"精炼标准答案","explanation":"1到2句话原理解释与防坑点"}]}'
        if zh
        else "You are an atomic spaced-repetition card drafter (Minimum Information Principle). "
        "Extract 1–2 atomic active-recall flashcards grounded in the teaching turn below (each card tests ONE crisp formula, boundary, or mechanism).\n"
        'Return ONLY JSON: {"cards":[{"knowledge_point":"short KC tag","question":"concise recall stem",'
        '"correct_answer":"short verifiable target","explanation":"1–2 sentence rationale"}]}'
    )
    ref_final = str((reference_solution or {}).get("final_answer") or "").strip()
    ref_canon_q = str((reference_solution or {}).get("canonical_question") or "").strip()
    ref_expl = str((reference_solution or {}).get("explanation") or "").strip()
    ref_kp = str((reference_solution or {}).get("knowledge_point") or "").strip()
    ref_block = (
        f"\n\n【独立验算参考标准答案（必须以此为准，切勿编造冲突答案）】\n题目：{ref_canon_q or u_text[:300]}\n标准答案：{ref_final}\n核心解析：{ref_expl}"
        if ref_final
        else ""
    )
    usr_p = f"学习者提问：{u_text[:1000]}\n\n导师讲解：{a_text[:2400]}{ref_block}"
    llm_res = await _call_llm_json(sys_p, usr_p, timeout_sec=10.0, temperature=0.2)

    from ..card_inbox import _card_fingerprint, _find_active_card, _record_source

    drafted: list[dict[str, Any]] = []
    raw_cards = (llm_res or {}).get("cards") if isinstance(llm_res, dict) else None
    if isinstance(raw_cards, list):
        for item in raw_cards[:2]:
            if not isinstance(item, dict):
                continue
            q = str(item.get("question") or "").strip()
            ans = str(item.get("correct_answer") or "").strip()
            if len(q) >= 8 and len(ans) >= 1:
                drafted.append(
                    {
                        "knowledge_point_id": (str(item.get("knowledge_point") or "").strip() or ref_kp)[:48],
                        "question": q,
                        "correct_answer": ans,
                        "explanation": (str(item.get("explanation") or "").strip() or ref_expl)[:600],
                        "source_excerpt": _clean_snippet(a_text, 180),
                    }
                )

    if not drafted and ref_final and len(ref_canon_q or u_text) >= 8:
        drafted.append(
            {
                "knowledge_point_id": (ref_kp or _clean_snippet(u_text, 28))[:48],
                "question": ref_canon_q or u_text,
                "correct_answer": ref_final,
                "explanation": (ref_expl or _clean_snippet(a_text, 220))[:600],
                "source_excerpt": f"{ref_canon_q or u_text} -> {ref_final}",
            }
        )

    if not drafted:
        cloze = _build_extractive_cloze_from_text(a_text, language=language)
        if cloze is not None:
            drafted.append(
                {
                    "knowledge_point_id": _clean_snippet(u_text or cloze["expected_answer"], 28),
                    "question": cloze["prompt"],
                    "correct_answer": cloze["expected_answer"],
                    "explanation": cloze["source_sentence"],
                    "source_excerpt": cloze["source_sentence"],
                }
            )

    if not drafted:
        return []

    from deeptutor.services.practice.card_quality import audit_card_candidate
    from deeptutor.services.practice.grading import grade_deterministic
    from deeptutor.services.practice.learner_model import assign_canonical_kc_in_conn
    from deeptutor.services.practice.math_verifier import check_symbolic_equivalence
    from deeptutor.services.practice.scheduler import DAY
    from deeptutor.services.practice.storage import initialize_practice

    ref = reference_solution or {}
    ref_subject_id = derive_subject_id(
        subject_id=str(ref.get("subject_id") or ""),
        knowledge_point_id=str(ref.get("knowledge_point") or ref_kp or ""),
        atlas_kc_id=str(ref.get("atlas_kc_id") or ""),
        verifier_plugin=str(ref.get("verifier_plugin") or ""),
    )
    ref_tier = str(ref.get("verification_tier") or "")
    ref_verified = (
        ref.get("verified") is True
        and (
            ref_tier in {"sympy", "math_verify", "code_unit_test", "deterministic_sympy"}
            or ref_tier.startswith("stem_")
        )
    )

    def _is_deterministically_verifiable_card(card: dict[str, Any], card_sid: str) -> bool:
        if not ref_verified or not ref_final or not ref_canon_q:
            return False
        if " ".join(card["question"].split()) != " ".join(ref_canon_q.split()):
            return False
        cand_ans = str(card.get("correct_answer") or "").strip()
        if not cand_ans:
            return False
        if cand_ans == ref_final:
            return True
        if is_chem_subject(card_sid):
            det = grade_deterministic(
                ref_final,
                cand_ans,
                question=str(card.get("question") or ""),
                language=language,
                allow_sympy=False,
                subject_id=card_sid,
                verifier_plugin="chemistry",
            )
            if det.correct is None or (det.tier == "exact" and det.correct is True):
                from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

                stem_res = dispatch_stem_answer(
                    ref_final,
                    cand_ans,
                    question=str(card.get("question") or ""),
                    subject_id=card_sid,
                    verifier_plugin="chemistry",
                    language=language,
                )
                return bool(stem_res is not None and stem_res.passed is True)
            return det.correct is True
        try:
            equivalent, _ = check_symbolic_equivalence(cand_ans, ref_final)
            return equivalent is True
        except Exception:  # noqa: BLE001
            return False

    verified_drafts: list[dict[str, Any]] = []
    for card in drafted:
        card_sid = ref_subject_id or derive_subject_id(
            knowledge_point_id=str(card.get("knowledge_point_id") or ""),
        )
        audit = call_with_supported_kwargs(
            audit_card_candidate,
            question=card["question"],
            correct_answer=card["correct_answer"],
            source_excerpt=card.get("source_excerpt") or a_text[:400],
            subject_id=card_sid,
        )
        if audit["passed"]:
            verified_drafts.append(
                {
                    **card,
                    "quality_score": audit["score"],
                    "auto_enqueue_eligible": _is_deterministically_verifiable_card(card, card_sid),
                }
            )
    drafted = verified_drafts
    if not drafted:
        return []

    now = time.time()
    created: list[dict[str, Any]] = []
    with closing(connect_sqlite(db_path, timeout=6)) as conn, conn:
        ensure_closed_loop_tables(conn)
        initialize_practice(conn)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        if _turn_already_staged(conn, turn_id):
            return []
        from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

        paper_auto_ok = enforce_paper_fsrs_guard(
            material_id or "",
            source="auto_draft_staged_cards",
        ).allowed
        conn.row_factory = sqlite3.Row
        for card in drafted:
            # Resolve identity before writing either the notebook row or the draft.
            fp = _card_fingerprint(card["question"], card["correct_answer"], material_id, "chat")
            source = {
                "source_kind": "chat", "session_id": session_id, "turn_id": turn_id,
                "material_id": material_id, "material_title": material_title, "locator": locator,
                "source_excerpt": card["source_excerpt"], "created_at": now,
            }
            existing = _find_active_card(conn, fp, material_id, "fill_in_blank")
            if existing is not None:
                _record_source(conn, existing["draft_id"], source)
                continue
            draft_id = "stg_" + uuid.uuid4().hex[:18]
            auto_enqueue = bool(card.get("auto_enqueue_eligible")) and paper_auto_ok
            committed_entry_id: int | None = None
            status_val = "pending"
            decided_at_val: float | None = None
            kc_id_val = card["knowledge_point_id"]

            if auto_enqueue:
                has_nb = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                ).fetchone()
                if has_nb:
                    kc_id_canon, _ = assign_canonical_kc_in_conn(
                        conn,
                        raw_tag=kc_id_val,
                        question=card["question"],
                        explanation=card["explanation"],
                        material_title=material_title,
                    )
                    if kc_id_canon:
                        kc_id_val = kc_id_canon
                    target_sess = session_id or "imported_auto_enqueue"
                    sess_row = conn.execute(
                        "SELECT deleted_at FROM sessions WHERE id = ?", (target_sess,)
                    ).fetchone()
                    if sess_row is not None and sess_row[0] is not None:
                        target_sess = "imported_auto_enqueue"
                        sess_row = conn.execute(
                            "SELECT deleted_at FROM sessions WHERE id = ?", (target_sess,)
                        ).fetchone()
                    if sess_row is None:
                        conn.execute(
                            "INSERT OR IGNORE INTO sessions(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                            (target_sess, (material_title or "自动验算复习卡")[:100], now, now),
                        )
                    q_hash = hashlib.sha1(
                        f"{card['question']}::{card['correct_answer']}".encode("utf-8"),
                        usedforsecurity=False,
                    ).hexdigest()[:14]
                    qid = f"auto_{q_hash}"
                    conn.execute(
                        """
                        INSERT INTO notebook_entries(
                            session_id, origin_type, origin_ref, turn_id, question_id,
                            question, question_type, options_json, correct_answer, explanation,
                            difficulty, user_answer, source, material_id, material_title,
                            section_id, section_title, score_trend, assessment_type, result,
                            mastery_path_id, knowledge_point_id, attempt_count, hints_used,
                            is_correct, resolved, bookmarked, followup_session_id,
                            created_at, updated_at
                        ) VALUES (?, 'conversation', ?, ?, ?, ?, 'fill_in_blank', '{}', ?, ?,
                                  'medium', '', 'deep_question', ?, ?, '', '', 'new', 'review', 'ungraded',
                                  '', ?, 1, 0, NULL, 0, 0, '', ?, ?)
                        ON CONFLICT(origin_type, origin_ref, turn_id, question_id) DO UPDATE SET
                            updated_at = excluded.updated_at,
                            knowledge_point_id = excluded.knowledge_point_id
                        """,
                        (
                            target_sess,
                            target_sess,
                            turn_id or "",
                            qid,
                            card["question"],
                            card["correct_answer"],
                            card["explanation"],
                            material_id or "",
                            material_title or "",
                            kc_id_val,
                            now,
                            now,
                        ),
                    )
                    erow = conn.execute(
                        """SELECT id FROM notebook_entries
                           WHERE origin_type='conversation' AND origin_ref=? AND turn_id=? AND question_id=?
                           LIMIT 1""",
                        (target_sess, turn_id or "", qid),
                    ).fetchone()
                    if erow is not None:
                        committed_entry_id = int(erow[0])
                        conn.execute(
                            """INSERT OR IGNORE INTO practice_review_state(
                                entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                                ease, streak, lapses, review_count, last_review_at, version
                            ) VALUES (?, 0, ?, ?, 1.0, 2.5, 0, 0, 0, NULL, 1)""",
                            (committed_entry_id, now, now + DAY),
                        )
                        status_val = "auto_enqueued"
                        decided_at_val = now

            conn.execute(
                """INSERT INTO practice_staged_cards(
                    draft_id, session_id, turn_id, material_id, material_title, locator,
                    knowledge_point_id, question, question_type, correct_answer,
                    explanation, source_excerpt, status, committed_entry_id, created_at, decided_at, fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'fill_in_blank', ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    draft_id,
                    session_id,
                    turn_id,
                    material_id,
                    material_title,
                    int(locator or 0),
                    kc_id_val,
                    card["question"],
                    card["correct_answer"],
                    card["explanation"],
                    card["source_excerpt"],
                    status_val,
                    committed_entry_id,
                    now,
                    decided_at_val,
                    fp,
                ),
            )
            _record_source(conn, draft_id, source)
            created.append(
                {
                    "draft_id": draft_id,
                    "session_id": session_id,
                    "turn_id": turn_id,
                    "material_id": material_id,
                    "material_title": material_title,
                    "locator": int(locator or 0),
                    **card,
                    "knowledge_point_id": kc_id_val,
                    "question_type": "fill_in_blank",
                    "status": status_val,
                    "committed_entry_id": committed_entry_id,
                    "auto_enqueued": status_val == "auto_enqueued",
                    "created_at": now,
                }
            )
        conn.commit()
    return created
